"""Edge cases for /compare, /readyz and the refresh pipeline."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.comparator import seed_data
from app.comparator.adapters.base import ParseError, RawPage, SourceAdapter
from app.comparator.adapters.seed import SeedAdapter
from app.comparator.pipeline import run_refresh_cycle
from app.comparator.ratelimit import CircuitBreaker, RateLimiter
from app.db import SessionLocal
from app.models import PlatformProduct, ProductPrice, ScrapeRun, ScrapeStatus
from app.routers import compare as compare_router
from tests.test_compare_api import add_offer, make_canon, make_platforms

BASE = "/api/v1/compare"


def search(client, **params):
    params.setdefault("q", "milk")
    r = client.get(f"{BASE}/search", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def envelope(r):
    body = r.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message", "details"}
    return body["error"]


@pytest.fixture
def milk(db):
    pl = make_platforms(db)
    c = make_canon(db)
    return pl, c


@pytest.mark.parametrize("q", ["a", "", " ", "  ", " a "])
def test_q_too_short_is_422(client, milk, q):
    r = client.get(f"{BASE}/search", params={"q": q})
    assert r.status_code == 422 and envelope(r)["code"] == "VALIDATION_ERROR"


def test_q_missing_is_422(client):
    assert client.get(f"{BASE}/search").status_code == 422


def test_q_no_results(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34")
    body = search(client, q="zzzz-nothing")
    assert body["results"] == [] and body["query"] == "zzzz-nothing"


@pytest.mark.parametrize("q", ["%%", "__", "' OR 1=1 --", "🥛🥛", "दूध", "x" * 3000,
                               "milk\x00", "\\\\"])
def test_weird_q_never_500(client, db, milk, q):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34")
    r = client.get(f"{BASE}/search", params={"q": q})
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert r.json()["results"] == []
    else:
        envelope(r)


def test_unknown_and_malformed_pincode(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34")
    assert search(client, pincode="999999")["results"] == []
    for bad in ("12345", "1234567", "abcdef", "56000a", " 560001"):
        r = client.get(f"{BASE}/search", params={"q": "milk", "pincode": bad})
        assert r.status_code == 422, bad
        envelope(r)


def test_platforms_filter_unknown_and_mixed(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34")
    add_offer(db, pl, c, "zepto", "33")
    assert search(client, platforms="foo")["results"] == []
    r = search(client, platforms="foo,ZEPTO, ,")
    assert [o["platform"]["code"] for o in r["results"][0]["offers"]] == ["zepto"]
    r = search(client, platforms=",,,")
    assert len(r["results"][0]["offers"]) == 2


def test_inactive_platform_hidden(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "30")
    add_offer(db, pl, c, "zepto", "33")
    pl["blinkit"].is_active = False
    db.commit()
    r = search(client)
    assert [o["platform"]["code"] for o in r["results"][0]["offers"]] == ["zepto"]


@pytest.mark.parametrize("sort", ["bogus", "PRICE", "", "price;"])
def test_invalid_sort(client, sort):
    r = client.get(f"{BASE}/search", params={"q": "milk", "sort": sort})
    assert r.status_code == 422


def test_in_stock_only_bad_value(client):
    assert client.get(f"{BASE}/search",
                      params={"q": "milk", "in_stock_only": "perhaps"}).status_code == 422


def test_all_out_of_stock(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34", in_stock=False)
    add_offer(db, pl, c, "zepto", "30", in_stock=False)
    assert search(client, in_stock_only="true")["results"] == []
    res = search(client)["results"][0]
    assert not any(o["is_lowest"] for o in res["offers"])
    assert res["lowest_price"] is None and res["lowest_platform"] is None
    assert res["savings"] == "0.00" and res["savings_pct"] == 0.0
    for sort in ("price", "unit_price", "savings"):
        assert search(client, sort=sort)["results"][0]["canonical_product_id"] == c.id


def test_tie_at_lowest_price(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "zepto", "30")
    add_offer(db, pl, c, "blinkit", "30")
    add_offer(db, pl, c, "instamart", "35")
    res = search(client)["results"][0]
    lowest = [o["platform"]["code"] for o in res["offers"] if o["is_lowest"]]
    assert lowest == ["blinkit", "zepto"]  # every offer at the lowest price; stable order
    assert res["lowest_platform"] == "blinkit" and res["lowest_price"] == "30.00"
    assert res["savings"] == "5.00"


def test_single_offer_has_no_savings(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "zepto", "30")
    res = search(client)["results"][0]
    assert res["savings"] == "0.00" and res["offers"][0]["is_lowest"] is True


def test_offer_without_mrp_or_mrp_below_price(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "zepto", "30")
    add_offer(db, pl, c, "blinkit", "40", mrp="35")
    offers = {o["platform"]["code"]: o for o in search(client)["results"][0]["offers"]}
    assert offers["zepto"]["mrp"] is None and offers["zepto"]["discount_pct"] == 0
    assert offers["blinkit"]["discount_pct"] == 0


class _FixedNow(datetime):
    fixed: datetime

    @classmethod
    def now(cls, tz=None):
        return cls.fixed


def test_stale_flag_exactly_at_threshold(client, db, milk, monkeypatch):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34")
    scraped = db.scalar(select(ProductPrice.scraped_at))
    monkeypatch.setattr(compare_router, "datetime", _FixedNow)
    _FixedNow.fixed = scraped + timedelta(minutes=30)
    assert search(client)["results"][0]["offers"][0]["is_stale"] is False  # not *older* yet
    _FixedNow.fixed = scraped + timedelta(minutes=30, microseconds=1)
    assert search(client)["results"][0]["offers"][0]["is_stale"] is True
    _FixedNow.fixed = scraped + timedelta(minutes=29, seconds=59)
    assert search(client)["results"][0]["offers"][0]["is_stale"] is False


@pytest.mark.parametrize("cid", ["999999", "0", "-1"])
def test_compare_product_unknown_id_404(client, cid):
    r = client.get(f"{BASE}/products/{cid}")
    assert r.status_code == 404 and envelope(r)["code"] == "NOT_FOUND"


@pytest.mark.parametrize("cid", ["abc", "1.5", str(2**70)])
def test_compare_product_bad_id_clean_error(client, cid):
    r = client.get(f"{BASE}/products/{cid}")
    assert r.status_code in (404, 422)
    envelope(r)


def test_compare_product_bad_pincode(client, milk):
    _, c = milk
    assert client.get(f"{BASE}/products/{c.id}", params={"pincode": "x"}).status_code == 422


def test_history_limited_to_24h_and_pincode(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "50", age_minutes=24 * 60 + 1)  # just outside
    add_offer(db, pl, c, "blinkit", "40", age_minutes=24 * 60 - 1)  # just inside
    add_offer(db, pl, c, "zepto", "38", age_minutes=10)
    add_offer(db, pl, c, "zepto", "99", age_minutes=5, pincode="560103")
    r = client.get(f"{BASE}/products/{c.id}").json()
    assert [(h["platform"], h["price"]) for h in r["history"]] == [
        ("blinkit", "40.00"), ("zepto", "38.00")]
    # current offers use the latest snapshot even if it is older than 24 h
    assert {o["platform"]["code"] for o in r["offers"]} == {"blinkit", "zepto"}


def test_detail_with_no_scraped_data_has_empty_history(client, milk):
    _, c = milk
    r = client.get(f"{BASE}/products/{c.id}").json()
    assert r["offers"] == [] and r["history"] == [] and r["lowest_price"] is None


def test_search_freshness_without_data(client, milk):
    body = search(client)
    assert body["data_freshness"] == {"last_scraped_at": None, "age_minutes": None,
                                      "is_stale": True}


def test_readyz_without_data_is_stale(client):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "data_freshness": {
        "last_scraped_at": None, "age_minutes": None, "is_stale": True}}


def test_readyz_old_data_is_stale(client, db, milk):
    pl, c = milk
    add_offer(db, pl, c, "blinkit", "34", age_minutes=45)
    fr = client.get("/readyz").json()["data_freshness"]
    assert fr["is_stale"] is True and fr["age_minutes"] >= 45


# ------------------------------------------------------------------- pipeline --------------


def _cycle(**kw):
    kw.setdefault("limiter", RateLimiter(enabled=False))
    kw.setdefault("breaker", CircuitBreaker())
    return run_refresh_cycle(session_factory=SessionLocal, **kw)


def _count(db, model):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model))


def test_pipeline_twice_appends_and_does_not_duplicate_listings(db):
    adapters = [SeedAdapter(c, jitter=False) for c in seed_data.PLATFORMS]
    _cycle(adapters=adapters, pincodes=["560001"], terms=["milk", "salt"])
    prices, listings = _count(db, ProductPrice), _count(db, PlatformProduct)
    assert prices > 0
    _cycle(adapters=adapters, pincodes=["560001"], terms=["milk", "salt"])
    assert _count(db, ProductPrice) == 2 * prices
    assert _count(db, PlatformProduct) == listings
    dupes = db.execute(
        select(PlatformProduct.platform_id, PlatformProduct.external_id, func.count())
        .group_by(PlatformProduct.platform_id, PlatformProduct.external_id)
        .having(func.count() > 1)).all()
    assert dupes == []


class FlakyParse(SeedAdapter):
    """Seed data, but parsing the "salt" page fails."""

    def parse(self, raw: RawPage):
        if raw.term == "salt":
            raise ParseError("bad page", payload="<html>broken</html>")
        return super().parse(raw)


class AlwaysParseError(SourceAdapter):
    mode = "seed"

    def __init__(self, code):
        self.platform_code = code

    def fetch(self, term, pincode, page=1):
        return RawPage(platform_code=self.platform_code, term=term, pincode=pincode, payload="x")

    def parse(self, raw):
        raise ParseError("nope", payload=raw.payload)


def test_parse_error_on_one_adapter_partial_other_ok(db, tmp_path):
    ids = _cycle(adapters=[FlakyParse("blinkit", jitter=False),
                           SeedAdapter("zepto", jitter=False),
                           AlwaysParseError("instamart")],
                 pincodes=["560001"], terms=["milk", "salt"], samples_dir=tmp_path)
    db.expire_all()
    runs = [db.get(ScrapeRun, i) for i in ids]
    assert [r.status for r in runs] == [ScrapeStatus.partial, ScrapeStatus.ok,
                                        ScrapeStatus.failed]
    assert runs[0].units_failed == 1 and runs[0].items_seen > 0
    assert runs[0].stop_reason and "1 of" in runs[0].stop_reason
    assert all(r.finished_at is not None for r in runs)
    assert len(list(tmp_path.glob("*.txt"))) == 3  # one failed sample + two from instamart


def test_unknown_adapter_platform_is_skipped_silently(db):
    class Ghost(SeedAdapter):
        pass

    ad = Ghost("blinkit", jitter=False)
    ad.platform_code = "nonexistent"
    assert _cycle(adapters=[ad], pincodes=["560001"], terms=["milk"]) == []


def test_pipeline_price_snapshot_values(db):
    _cycle(adapters=[SeedAdapter("zepto", jitter=False)], pincodes=["560001"], terms=["salt"])
    db.expire_all()
    prices = db.scalars(select(ProductPrice)).all()
    assert prices and all(p.price > Decimal("0") for p in prices)
