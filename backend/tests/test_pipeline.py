from decimal import Decimal

import httpx
import pytest
from sqlalchemy import func, select

from app.comparator import policy, seed_data
from app.comparator.adapters.base import (
    Blocked,
    ParseError,
    RawPage,
    SourceAdapter,
)
from app.comparator.adapters.fixture_html import FIXTURE_DIR, FixtureHtmlAdapter
from app.comparator.adapters.public_json import PublicJsonAdapter
from app.comparator.adapters.seed import SeedAdapter
from app.comparator.pipeline import run_refresh_cycle
from app.comparator.ratelimit import CircuitBreaker, RateLimiter, TokenBucket
from app.db import SessionLocal
from app.models import (
    CanonicalProduct,
    Platform,
    PlatformProduct,
    ProductPrice,
    ScrapeRun,
    ScrapeStatus,
)
from app.seed_comparator import seed_comparator

NO_LIMIT = RateLimiter(enabled=False)


def seed_adapters(**kw):
    return [SeedAdapter(c, jitter=False, **kw) for c in seed_data.PLATFORMS]


def cycle(**kw):
    kw.setdefault("limiter", NO_LIMIT)
    kw.setdefault("breaker", CircuitBreaker())
    return run_refresh_cycle(session_factory=SessionLocal, **kw)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_seed_cycle_end_to_end(db):
    ids = cycle(adapters=seed_adapters(), pincodes=["560001", "560103"])
    assert len(ids) == 3
    db.expire_all()
    runs = db.scalars(select(ScrapeRun).order_by(ScrapeRun.id)).all()
    assert [r.status for r in runs] == [ScrapeStatus.ok] * 3
    assert {p.code for p in db.scalars(select(Platform))} == {"blinkit", "zepto", "instamart"}
    # 8 products x 3 platforms, all linked to 8 canonical products
    assert count(db, CanonicalProduct) == len(seed_data.PRODUCTS)
    listings = db.scalars(select(PlatformProduct)).all()
    assert len(listings) == 3 * len(seed_data.PRODUCTS)
    assert all(pp.canonical_product_id is not None and pp.match_method in ("auto", "new")
               for pp in listings)
    assert count(db, ProductPrice) == 2 * 3 * len(seed_data.PRODUCTS)
    milk = db.scalar(select(PlatformProduct).where(PlatformProduct.external_id == "BL-1001"))
    zepto_milk = db.scalar(select(PlatformProduct).where(PlatformProduct.external_id == "ZP-2001"))
    assert milk.canonical_product_id == zepto_milk.canonical_product_id


def test_second_cycle_appends_snapshots(db):
    cycle(adapters=seed_adapters(), pincodes=["560001"])
    first = count(db, ProductPrice)
    listings = count(db, PlatformProduct)
    cycle(adapters=seed_adapters(), pincodes=["560001"])
    db.expire_all()
    assert count(db, ProductPrice) == 2 * first
    assert count(db, PlatformProduct) == listings  # upsert, no duplicates
    assert count(db, CanonicalProduct) == len(seed_data.PRODUCTS)


def test_two_pincodes_differ(db):
    cycle(adapters=seed_adapters(), pincodes=["560001", "560103"])
    bl_milk = db.scalar(select(PlatformProduct).where(PlatformProduct.external_id == "BL-1001"))
    rows = {p.pincode: p for p in db.scalars(
        select(ProductPrice).where(ProductPrice.platform_product_id == bl_milk.id))}
    assert rows["560001"].in_stock is True
    assert rows["560103"].in_stock is False  # out of stock at 560103
    salt = db.scalar(select(PlatformProduct).where(PlatformProduct.external_id == "BL-1002"))
    p = {r.pincode: r.price for r in db.scalars(
        select(ProductPrice).where(ProductPrice.platform_product_id == salt.id))}
    assert p["560001"] == Decimal("28.00") and p["560103"] == Decimal("29.00")


def test_seed_jitter_changes_prices_between_buckets():
    a = SeedAdapter("blinkit", clock=lambda: 0)
    changed = False
    for b in range(1, 6):
        other = SeedAdapter("blinkit", clock=lambda b=b: b * 900)
        for term in ("milk", "salt", "atta", "oil", "maggi"):
            if a.parse(a.fetch(term, "560001")) != other.parse(other.fetch(term, "560001")):
                changed = True
    assert changed


def test_seed_pagination_and_default_cycle_uses_extra_terms(db):
    ad = SeedAdapter("zepto", jitter=False, page_size=1)
    p1 = ad.fetch("milk", "560001", 1)
    assert p1.has_next and not ad.fetch("milk", "560001", 2).has_next
    cycle(adapters=[ad], pincodes=["560001"])  # default terms include butter + bread
    db.expire_all()
    db_ids = set(db.scalars(select(PlatformProduct.external_id)))
    assert db_ids == {i[0] for i in (p["listings"]["zepto"] for p in seed_data.PRODUCTS)}


def test_seed_comparator_is_idempotent(db):
    seed_comparator(db)
    n = count(db, ProductPrice)
    assert n > 0
    seed_comparator(db)
    assert count(db, ProductPrice) == n


# ---- fixture adapter -----------------------------------------------------------------------


def test_fixture_adapter_paginates_two_pages():
    ad = FixtureHtmlAdapter("blinkit")
    p1 = ad.fetch("milk", "560001", 1)
    assert p1.has_next
    l1 = ad.parse(p1)  # ld+json ItemList
    assert [x.external_id for x in l1] == ["FX-5001", "FX-5002"]
    assert l1[0].price == Decimal("33.00") and l1[0].in_stock and not l1[1].in_stock
    p2 = ad.fetch("milk", "560001", 2)
    assert not p2.has_next
    l2 = ad.parse(p2)  # CSS selectors on cards
    assert [x.external_id for x in l2] == ["FX-5003", "FX-5004"]
    assert l2[0].price == Decimal("66") and l2[0].mrp == Decimal("72") and l2[0].eta_minutes == 12
    assert not l2[1].in_stock


def test_fixture_adapter_malformed_raises_parse_error():
    ad = FixtureHtmlAdapter("blinkit", name_template="malformed.html")
    raw = ad.fetch("x", "560001")
    with pytest.raises(ParseError) as e:
        ad.parse(raw)
    assert "FX-9001" in e.value.payload
    with pytest.raises(ParseError):
        ad.parse(RawPage(platform_code="blinkit", term="x", pincode="560001",
                         payload="<html><body>nothing</body></html>"))


def test_fixture_pipeline_paginates_and_saves_failed_payload(db, tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    for f in FIXTURE_DIR.glob("*.html"):
        (fx / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    (fx / "search_broken_p1.html").write_text(
        (FIXTURE_DIR / "malformed.html").read_text(encoding="utf-8"), encoding="utf-8")
    ad = FixtureHtmlAdapter("zepto", fixture_dir=fx)
    ids = cycle(adapters=[ad], pincodes=["560001"], terms=["milk", "broken"],
                samples_dir=tmp_path / "samples")
    db.expire_all()
    run = db.get(ScrapeRun, ids[0])
    assert run.status == ScrapeStatus.partial
    assert (run.units_total, run.units_failed, run.items_seen) == (3, 1, 4)
    assert len(list((tmp_path / "samples").glob("*.txt"))) == 1
    assert count(db, PlatformProduct) == 4
    # "Mother Dairy Toned Milk 500 ml" must not merge with the Amul milk
    assert count(db, CanonicalProduct) >= 3


# ---- blocked / policy / circuit ------------------------------------------------------------


class BlockedAdapter(SourceAdapter):
    mode = "seed"

    def __init__(self, code="blinkit"):
        self.platform_code = code
        self.calls = 0

    def fetch(self, term, pincode, page=1):
        self.calls += 1
        raise Blocked("HTTP 403")

    def parse(self, raw):
        return []


def test_blocked_adapter_stops_platform_and_opens_circuit(db):
    breaker = CircuitBreaker()
    bad = BlockedAdapter("blinkit")
    ids = cycle(adapters=[bad, SeedAdapter("zepto", jitter=False)], pincodes=["560001"],
                breaker=breaker)
    db.expire_all()
    blinkit_run, zepto_run = (db.get(ScrapeRun, i) for i in ids)
    assert blinkit_run.status == ScrapeStatus.blocked
    assert "403" in blinkit_run.stop_reason
    assert bad.calls == 1  # stopped immediately, no retry loop
    assert breaker.is_open("blinkit") and not breaker.is_open("zepto")
    assert zepto_run.status == ScrapeStatus.ok
    # next cycle: circuit still open, platform skipped without calling it
    ids2 = cycle(adapters=[bad], pincodes=["560001"], breaker=breaker)
    db.expire_all()
    assert db.get(ScrapeRun, ids2[0]).status == ScrapeStatus.skipped
    assert bad.calls == 1


def test_mode_not_allowed_is_skipped(db):
    class FeedAdapter(BlockedAdapter):
        mode = "feed"

    ad = FeedAdapter("zepto")
    ids = cycle(adapters=[ad], pincodes=["560001"])
    db.expire_all()
    assert db.get(ScrapeRun, ids[0]).status == ScrapeStatus.skipped
    assert ad.calls == 0
    assert policy.allows("zepto", "seed") and not policy.allows("zepto", "feed")


def test_circuit_breaker_and_token_bucket_with_fake_clock():
    now = [1000.0]
    cb = CircuitBreaker(clock=lambda: now[0])
    cb.open("zepto")
    assert cb.is_open("zepto")
    now[0] += 29 * 60
    assert cb.is_open("zepto")
    now[0] += 2 * 60
    assert not cb.is_open("zepto")

    t = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        t[0] += s

    bucket = TokenBucket(0.5, clock=lambda: t[0], sleep=sleep)
    bucket.acquire()  # first token is free
    bucket.acquire()  # then 1 request / 2 s
    assert slept and sum(slept) == pytest.approx(2.0)
    rl = RateLimiter(clock=lambda: t[0], sleep=sleep)
    rl.acquire("blinkit")
    rl.acquire("blinkit")
    assert sum(slept) == pytest.approx(4.0)


# ---- public JSON adapter (disabled example) ------------------------------------------------


def make_json_adapter(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    sleeps = []
    ad = PublicJsonAdapter("zepto", "https://api.example.invalid", client=client,
                           sleep=sleeps.append, **kw)
    return ad, sleeps


def test_public_json_retries_on_429_then_parses():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json={"items": [
            {"id": 7, "name": "Amul Butter 100 g", "price": "56.00", "mrp": 62,
             "in_stock": True, "quantity": "100 g"}], "has_next": False})

    ad, sleeps = make_json_adapter(handler)
    raw = ad.fetch("butter", "560001")
    assert len(calls) == 3 and sleeps == [3.0, 3.0]  # Retry-After honoured
    assert "QuickCompareDemo" in calls[0].headers["user-agent"]
    items = ad.parse(raw)
    assert items[0].external_id == "7" and items[0].price == Decimal("56.00")


def test_public_json_blocked_on_403_and_on_exhausted_429_and_challenge():
    ad, sleeps = make_json_adapter(lambda r: httpx.Response(403))
    with pytest.raises(Blocked):
        ad.fetch("milk", "560001")
    assert sleeps == []  # no retrying a 403

    ad, sleeps = make_json_adapter(lambda r: httpx.Response(429), max_retries=2)
    with pytest.raises(Blocked):
        ad.fetch("milk", "560001")
    assert len(sleeps) == 2

    ad, _ = make_json_adapter(lambda r: httpx.Response(
        200, headers={"content-type": "text/html"}, text="<html>Please verify you are human"))
    with pytest.raises(Blocked):
        ad.fetch("milk", "560001")


def test_public_json_is_disabled_by_default():
    assert PublicJsonAdapter.enabled_by_default is False
    assert not policy.allows("zepto", PublicJsonAdapter.mode)


def test_cycle_skips_while_another_process_holds_the_lock(db):
    """The API scheduler and the GitHub Actions job must never run a cycle at the same time."""
    from sqlalchemy import text

    from app.comparator.pipeline import _ADVISORY_KEY
    from app.db import engine

    with engine.connect() as other:
        assert other.execute(text("select pg_try_advisory_lock(:k)"), {"k": _ADVISORY_KEY}).scalar()
        try:
            assert cycle() == []
        finally:
            other.execute(text("select pg_advisory_unlock(:k)"), {"k": _ADVISORY_KEY})
    assert cycle() != []  # lock released: the next cycle runs
