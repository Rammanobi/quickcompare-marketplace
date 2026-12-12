from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.comparator.pipeline import run_refresh_cycle
from app.comparator.ratelimit import CircuitBreaker, RateLimiter
from app.db import SessionLocal
from app.models import (
    CanonicalProduct,
    Platform,
    PlatformProduct,
    ProductPrice,
    Role,
    ScrapeRun,
)
from app.seed_comparator import seed_comparator
from tests.conftest import auth, make_user

BASE = "/api/v1/compare"


def make_platforms(db):
    out = {}
    for code, name in (("blinkit", "Blinkit"), ("zepto", "Zepto"), ("instamart", "Instamart")):
        p = Platform(code=code, name=name)
        db.add(p)
        out[code] = p
    db.commit()
    return out


def add_offer(db, platforms, canon, code, price, in_stock=True, pincode="560001",
              mrp=None, age_minutes=1, qty="500 ml", title=None):
    pp = db.query(PlatformProduct).filter_by(
        platform_id=platforms[code].id, canonical_product_id=canon.id).one_or_none()
    if pp is None:
        pp = PlatformProduct(platform_id=platforms[code].id, canonical_product_id=canon.id,
                             external_id=f"{code}-{canon.id}",
                             title=title or f"{canon.name} ({code})",
                             quantity_text=qty, match_method="auto")
        db.add(pp)
        db.flush()
    db.add(ProductPrice(platform_product_id=pp.id, pincode=pincode, price=Decimal(price),
                        mrp=Decimal(mrp) if mrp else None, in_stock=in_stock, eta_minutes=10,
                        scraped_at=datetime.now(UTC) - timedelta(minutes=age_minutes)))
    db.commit()


def make_canon(db, name="Amul Taaza Toned Milk 500 ml", brand="amul"):
    c = CanonicalProduct(name=name, brand=brand, quantity_value=Decimal(500), quantity_unit="ml")
    db.add(c)
    db.commit()
    return c


def test_platforms_and_pincodes(client, db):
    make_platforms(db)
    assert [p["code"] for p in client.get(f"{BASE}/platforms").json()] == [
        "blinkit", "zepto", "instamart"]
    body = client.get(f"{BASE}/pincodes").json()
    assert body == {"default": "560001", "pincodes": ["560001", "560103"]}


def test_lowest_is_cheapest_in_stock_and_oos_never_lowest(client, db):
    pl = make_platforms(db)
    c = make_canon(db)
    add_offer(db, pl, c, "blinkit", "34", mrp="36")
    add_offer(db, pl, c, "zepto", "30", in_stock=False)  # cheaper but out of stock
    add_offer(db, pl, c, "instamart", "33")
    r = client.get(f"{BASE}/search", params={"q": "milk"}).json()
    assert r["pincode"] == "560001" and len(r["results"]) == 1
    res = r["results"][0]
    offers = {o["platform"]["code"]: o for o in res["offers"]}
    assert offers["instamart"]["is_lowest"] is True
    assert offers["zepto"]["is_lowest"] is False and offers["blinkit"]["is_lowest"] is False
    assert [o["platform"]["code"] for o in res["offers"]] == ["instamart", "blinkit", "zepto"]
    assert res["lowest_price"] == "33.00" and res["lowest_platform"] == "instamart"
    assert res["savings"] == "1.00"
    assert offers["blinkit"]["price"] == "34.00" and offers["blinkit"]["discount_pct"] == 6
    assert offers["blinkit"]["unit_price"] == "₹6.80 / 100 ml"
    assert res["quantity"] == "500 ml"
    assert "last_updated" in offers["blinkit"]
    assert r["data_freshness"]["is_stale"] is False


def test_pincode_filter(client, db):
    pl = make_platforms(db)
    c = make_canon(db)
    add_offer(db, pl, c, "blinkit", "34", pincode="560001")
    add_offer(db, pl, c, "blinkit", "36", pincode="560103")
    a = client.get(f"{BASE}/search", params={"q": "milk", "pincode": "560103"}).json()
    assert a["results"][0]["offers"][0]["price"] == "36.00"
    b = client.get(f"{BASE}/search", params={"q": "milk"}).json()
    assert b["results"][0]["offers"][0]["price"] == "34.00"
    assert client.get(f"{BASE}/search", params={"q": "milk", "pincode": "999999"}).json()[
        "results"] == []
    assert client.get(f"{BASE}/search", params={"q": "milk", "pincode": "abc"}).status_code == 422


def test_latest_snapshot_wins(client, db):
    pl = make_platforms(db)
    c = make_canon(db)
    add_offer(db, pl, c, "blinkit", "40", age_minutes=20)
    add_offer(db, pl, c, "blinkit", "35", age_minutes=2)
    res = client.get(f"{BASE}/search", params={"q": "milk"}).json()["results"][0]
    assert [o["price"] for o in res["offers"]] == ["35.00"]


def test_stale_flag(client, db):
    pl = make_platforms(db)
    c = make_canon(db)
    add_offer(db, pl, c, "blinkit", "34", age_minutes=90)
    add_offer(db, pl, c, "zepto", "32", age_minutes=2)
    r = client.get(f"{BASE}/search", params={"q": "milk"}).json()
    offers = {o["platform"]["code"]: o for o in r["results"][0]["offers"]}
    assert offers["blinkit"]["is_stale"] is True and offers["zepto"]["is_stale"] is False


def test_filters_and_sorts(client, db):
    pl = make_platforms(db)
    milk = make_canon(db)
    atta = make_canon(db, "Aashirvaad Atta 5 kg", "aashirvaad")
    atta.quantity_value, atta.quantity_unit = Decimal(5000), "g"
    db.commit()
    add_offer(db, pl, milk, "blinkit", "34")
    add_offer(db, pl, milk, "zepto", "32", in_stock=False)
    add_offer(db, pl, atta, "blinkit", "265", qty="5 kg")
    add_offer(db, pl, atta, "zepto", "259", qty="5 kg")
    assert client.get(f"{BASE}/search", params={"q": "a"}).status_code == 422
    r = client.get(f"{BASE}/search", params={"q": "aashirvaad", "platforms": "zepto"}).json()
    assert [o["platform"]["code"] for o in r["results"][0]["offers"]] == ["zepto"]
    r = client.get(f"{BASE}/search", params={"q": "milk", "in_stock_only": "true"}).json()
    assert [o["platform"]["code"] for o in r["results"][0]["offers"]] == ["blinkit"]
    for sort in ("price", "unit_price", "savings"):
        r = client.get(f"{BASE}/search", params={"q": "am", "sort": sort})
        assert r.status_code == 200
    r = client.get(f"{BASE}/search", params={"q": "toned", "sort": "price"}).json()
    assert [x["name"] for x in r["results"]] == ["Amul Taaza Toned Milk 500 ml"]
    assert client.get(f"{BASE}/search", params={"q": "milk", "sort": "bogus"}).status_code == 422


def test_product_detail_with_history_and_404(client, db):
    pl = make_platforms(db)
    c = make_canon(db)
    add_offer(db, pl, c, "blinkit", "36", age_minutes=300)
    add_offer(db, pl, c, "blinkit", "34", age_minutes=5)
    add_offer(db, pl, c, "blinkit", "50", age_minutes=60 * 30)  # older than 24 h
    r = client.get(f"{BASE}/products/{c.id}").json()
    assert r["canonical_product_id"] == c.id and r["offers"][0]["price"] == "34.00"
    assert [h["price"] for h in r["history"]] == ["36.00", "34.00"]
    assert r["history"][0]["platform"] == "blinkit"
    assert client.get(f"{BASE}/products/9999").status_code == 404
    empty = client.get(f"{BASE}/products/{c.id}", params={"pincode": "560103"}).json()
    assert empty["offers"] == [] and empty["lowest_price"] is None


def test_search_over_seeded_data(client, db):
    seed_comparator(db)
    r = client.get(f"{BASE}/search", params={"q": "atta"}).json()
    assert len(r["results"]) == 1
    res = r["results"][0]
    assert {o["platform"]["code"] for o in res["offers"]} == {"blinkit", "zepto", "instamart"}
    assert sum(o["is_lowest"] for o in res["offers"]) == 1
    # milk 500 ml and 1 L are different products; blinkit milk is out of stock at 560103
    milk = client.get(f"{BASE}/search", params={"q": "milk", "pincode": "560103"}).json()
    assert len(milk["results"]) == 2
    m500 = next(x for x in milk["results"] if x["quantity"] == "500 ml")
    bl = next(o for o in m500["offers"] if o["platform"]["code"] == "blinkit")
    assert bl["in_stock"] is False and bl["is_lowest"] is False
    assert m500["offers"][-1]["platform"]["code"] == "blinkit"  # out of stock last


# ---- admin ---------------------------------------------------------------------------------


def test_scrape_runs_forbidden_for_customer_and_anonymous(client, db):
    cust = make_user(db, "c@x.io", Role.customer)
    assert client.get("/api/v1/admin/scrape-runs").status_code == 401
    assert client.get("/api/v1/admin/scrape-runs", headers=auth(cust)).status_code == 403
    assert client.post("/api/v1/admin/scrape-runs", headers=auth(cust)).status_code == 403


def test_scrape_runs_admin_can_trigger_and_list(client, db):
    admin = make_user(db, "a@x.io", Role.admin)
    r = client.post("/api/v1/admin/scrape-runs", headers=auth(admin))
    assert r.status_code == 202 and r.json() == {"started": True}
    page = client.get("/api/v1/admin/scrape-runs", headers=auth(admin)).json()
    assert page["total"] == 3 and page["page"] == 1 and page["page_size"] == 20
    assert {i["platform"] for i in page["items"]} == {"blinkit", "zepto", "instamart"}
    item = page["items"][0]
    assert item["mode"] == "seed" and item["status"] == "ok" and item["items_seen"] > 0
    assert set(item) == {"id", "platform", "mode", "status", "units_total", "units_failed",
                         "items_seen", "stop_reason", "started_at", "finished_at"}
    assert db.query(ScrapeRun).count() == 3


def test_readyz_fresh_after_cycle(client, db):
    run_refresh_cycle(session_factory=SessionLocal, limiter=RateLimiter(enabled=False),
                      breaker=CircuitBreaker())
    body = client.get("/readyz").json()
    assert body["data_freshness"]["is_stale"] is False
