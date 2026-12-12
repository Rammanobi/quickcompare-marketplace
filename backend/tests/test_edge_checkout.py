"""Edge cases for POST /checkout and the orders it creates."""

import threading
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import (
    CartItem,
    Commission,
    Inventory,
    Order,
    OrderItem,
    Payment,
    Product,
    VendorOrder,
    VendorStatus,
)
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"
ADDR = "12 MG Road, Bengaluru 560001"


def stock(db, p):
    db.expire_all()
    return db.scalar(select(Inventory.stock).where(Inventory.product_id == p.id))


def count(db, model):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model))


def add(client, user, p, qty):
    r = client.post(f"{API}/cart/items", headers=auth(user),
                    json={"product_id": p.id, "qty": qty})
    assert r.status_code == 200, r.text
    return r


def checkout(client, user, **body):
    body.setdefault("shipping_address", ADDR)
    return client.post(f"{API}/checkout", headers=auth(user), json=body)


def nothing_created(db):
    for model in (Order, VendorOrder, OrderItem, Payment, Commission):
        assert count(db, model) == 0, model.__name__


@pytest.fixture
def base(db):
    _, va = make_vendor(db, "a@x.io", name="Alpha")
    cat = make_category(db, "Staples", "8.00")
    cust = make_user(db, "c@x.io")
    return va, cat, cust


def test_empty_cart_never_created(client, base):
    _, _, cust = base
    r = checkout(client, cust)
    assert r.status_code == 400 and r.json()["error"]["code"] == "CART_EMPTY"


def test_empty_cart_after_removing_items(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    item = add(client, cust, p, 1).json()["items"][0]["id"]
    client.delete(f"{API}/cart/items/{item}", headers=auth(cust))
    assert checkout(client, cust).status_code == 400
    nothing_created(db)


def test_stock_exactly_equal_to_qty(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10", stock=3)
    add(client, cust, p, 3)
    r = checkout(client, cust)
    assert r.status_code == 201
    assert stock(db, p) == 0
    assert client.get(f"{API}/cart", headers=auth(cust)).json()["items"] == []


def test_one_more_than_stock(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10", stock=3)
    add(client, cust, p, 4)
    r = checkout(client, cust)
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "OUT_OF_STOCK"
    assert err["details"]["available"] == 3 and err["details"]["requested"] == 4
    assert stock(db, p) == 3
    nothing_created(db)
    assert count(db, CartItem) == 1


def test_zero_stock_product(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10", stock=0)
    add(client, cust, p, 1)
    assert checkout(client, cust).status_code == 409
    nothing_created(db)


def test_mixed_cart_one_line_fails_rolls_back_everything(client, db, base):
    va, cat, cust = base
    _, vb = make_vendor(db, "b@x.io", name="Beta")
    ok1 = make_product(db, va, cat, "Atta", "10", stock=10)
    ok2 = make_product(db, vb, cat, "Rice", "20", stock=10)
    bad = make_product(db, vb, cat, "Ghee", "30", stock=1)
    add(client, cust, ok1, 2)
    add(client, cust, ok2, 2)
    add(client, cust, bad, 2)
    r = checkout(client, cust)
    assert r.status_code == 409 and r.json()["error"]["details"]["product_id"] == bad.id
    assert (stock(db, ok1), stock(db, ok2), stock(db, bad)) == (10, 10, 1)
    nothing_created(db)
    cart = client.get(f"{API}/cart", headers=auth(cust)).json()
    assert sorted(i["qty"] for i in cart["items"]) == [2, 2, 2]


def test_product_deactivated_after_adding(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    other = make_product(db, va, cat, "Rice", "10")
    add(client, cust, p, 1)
    add(client, cust, other, 1)
    p.is_active = False
    db.commit()
    r = checkout(client, cust)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCT_UNAVAILABLE"
    assert stock(db, other) == 10
    nothing_created(db)


def test_product_soft_deleted_after_adding(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    vendor_user = va.user
    r = client.delete(f"{API}/vendor/products/{p.id}", headers=auth(vendor_user))
    assert r.status_code == 204
    r = checkout(client, cust)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCT_UNAVAILABLE"
    nothing_created(db)


@pytest.mark.parametrize("status", [VendorStatus.suspended, VendorStatus.rejected,
                                    VendorStatus.pending])
def test_vendor_suspended_after_adding(client, db, base, status):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    va.status = status
    db.commit()
    r = checkout(client, cust)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCT_UNAVAILABLE"
    assert stock(db, p) == 10
    nothing_created(db)


def test_price_change_after_adding_uses_current_price_and_snapshot_is_fixed(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "100", "200")
    add(client, cust, p, 2)
    p.price = Decimal("120")
    db.commit()
    r = checkout(client, cust)
    assert r.status_code == 201
    order = r.json()
    item = order["vendor_orders"][0]["items"][0]
    assert item["unit_price"] == "120.00" and item["line_total"] == "240.00"
    assert order["grand_total"] == "240.00" and order["payment"]["amount"] == "240.00"
    p.price, p.name = Decimal("150"), "Atta renamed"
    db.commit()
    again = client.get(f"{API}/orders/{order['id']}", headers=auth(cust)).json()
    item = again["vendor_orders"][0]["items"][0]
    assert item["unit_price"] == "120.00" and item["product_name"] == "Atta"
    assert again["grand_total"] == "240.00"


def test_concurrent_checkout_of_last_unit(db, base):
    va, cat, _ = base
    p = make_product(db, va, cat, "Last One", "10", stock=1)
    users = [make_user(db, f"race{i}@x.io") for i in range(2)]
    with TestClient(app) as c:
        for u in users:
            add(c, u, p, 1)
    barrier = threading.Barrier(2)
    results: list[int] = []

    def go(u):
        with TestClient(app) as c:
            barrier.wait()
            results.append(checkout(c, u).status_code)

    threads = [threading.Thread(target=go, args=(u,)) for u in users]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(results) == [201, 409]
    assert stock(db, p) == 0
    assert count(db, Order) == 1


def test_concurrent_double_checkout_same_cart_creates_one_order(db, base):
    """Double-click on "Place order": the same cart must not become two orders."""
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10", stock=10)
    with TestClient(app) as c:
        add(c, cust, p, 1)
    barrier = threading.Barrier(2)
    results: list[int] = []

    def go():
        with TestClient(app) as c:
            barrier.wait()
            results.append(checkout(c, cust).status_code)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(results) == [201, 400]
    assert count(db, Order) == 1
    assert stock(db, p) == 9


def test_concurrent_checkouts_never_go_negative(db, base):
    va, cat, _ = base
    p = make_product(db, va, cat, "Hot Item", "10", stock=3)
    users = [make_user(db, f"many{i}@x.io") for i in range(5)]
    with TestClient(app) as c:
        for u in users:
            add(c, u, p, 1)
    barrier = threading.Barrier(len(users))
    results: list[int] = []

    def go(u):
        with TestClient(app) as c:
            barrier.wait()
            results.append(checkout(c, u).status_code)

    threads = [threading.Thread(target=go, args=(u,)) for u in users]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(results) == [201, 201, 201, 409, 409]
    assert stock(db, p) == 0


@pytest.mark.parametrize("body", [
    {"shipping_address": "short"},
    {"shipping_address": "123456789"},          # 9 chars
    {"shipping_address": ""},
    {"shipping_address": None},
    {"shipping_address": "x" * 1001},
    {"shipping_address": 12345678901},
    {},
])
def test_bad_shipping_address(client, db, base, body):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    r = client.post(f"{API}/checkout", headers=auth(cust), json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert stock(db, p) == 10
    nothing_created(db)


def test_shipping_address_whitespace_only_rejected(client, db, base):
    """Safer behaviour (contract silent): 10 spaces is not an address."""
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    r = client.post(f"{API}/checkout", headers=auth(cust),
                    json={"shipping_address": " " * 20})
    assert r.status_code == 422
    nothing_created(db)


def test_shipping_address_exactly_10_chars_ok(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    assert checkout(client, cust, shipping_address="1234567890").status_code == 201


@pytest.mark.parametrize("method", ["card", "razorpay", "", None, 1, "MOCK"])
def test_payment_method_other_than_mock(client, db, base, method):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    r = checkout(client, cust, payment_method=method)
    assert r.status_code == 422
    nothing_created(db)


def test_payment_is_mock_captured(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    pay = checkout(client, cust).json()["payment"]
    assert pay["provider"] == "mock" and pay["status"] == "captured"
    assert pay["amount"] == "10.00" and pay["provider_ref"].startswith("mock_")


# ------------------------------------------------------------------- money --------------


def _vo_money_adds_up(order):
    for vo in order["vendor_orders"]:
        total = (Decimal(vo["payout_amount"]) + Decimal(vo["commission_total"])
                 + Decimal(vo["gst_on_commission"]))
        assert total == Decimal(vo["subtotal"]), vo
        assert sum(Decimal(i["line_total"]) for i in vo["items"]) == Decimal(vo["subtotal"])
    assert sum(Decimal(v["subtotal"]) for v in order["vendor_orders"]) == Decimal(
        order["grand_total"])


@pytest.mark.parametrize("price,qty,rate,commission,gst", [
    ("0.05", 1, "8.00", "0.00", "0.00"),     # 0.004 -> 0.00
    ("33.33", 3, "7.00", "7.00", "1.26"),    # 99.99 * 7% = 6.9993 -> 7.00
    ("1.50", 1, "7.00", "0.11", "0.02"),     # 0.105 -> 0.11 (half-up, not half-even)
    ("2.50", 1, "10.00", "0.25", "0.05"),    # gst 0.045 -> 0.05
    ("0.01", 50, "50.00", "0.25", "0.05"),
    ("999999.99", 1, "0.00", "0.00", "0.00"),
    ("6.25", 1, "8.00", "0.50", "0.09"),     # gst 0.09 exactly
])
def test_commission_rounding(client, db, base, price, qty, rate, commission, gst):
    va, _, cust = base
    cat = make_category(db, f"Cat {rate}", rate)
    p = make_product(db, va, cat, "Thing", price, stock=100)
    add(client, cust, p, qty)
    r = checkout(client, cust)
    assert r.status_code == 201, r.text
    vo = r.json()["vendor_orders"][0]
    assert vo["commission_total"] == commission and vo["gst_on_commission"] == gst
    _vo_money_adds_up(r.json())


def test_gst_rounded_once_per_vendor_order_not_per_line(client, db, base):
    """Two lines with commission 0.25 each: per-line GST would be 0.05+0.05, once is 0.09."""
    va, _, cust = base
    cat = make_category(db, "Ten", "10.00")
    a = make_product(db, va, cat, "A", "2.50")
    b = make_product(db, va, cat, "B", "2.50", )
    b.slug = "b-unique"
    db.commit()
    add(client, cust, a, 1)
    add(client, cust, b, 1)
    vo = checkout(client, cust).json()["vendor_orders"][0]
    assert vo["commission_total"] == "0.50" and vo["gst_on_commission"] == "0.09"
    assert vo["payout_amount"] == "4.41"


def test_vendor_override_rate_and_zero_override(client, db, base):
    va, cat, cust = base
    va.commission_rate = Decimal("0")
    db.commit()
    p = make_product(db, va, cat, "Atta", "100")
    add(client, cust, p, 1)
    vo = checkout(client, cust).json()["vendor_orders"][0]
    assert vo["commission_total"] == "0.00" and vo["payout_amount"] == "100.00"
    db.expire_all()
    c = db.scalars(select(Commission)).one()
    assert c.rate_source == "vendor" and c.rate_pct == Decimal("0")


def test_awkward_multi_vendor_amounts_add_up(client, db, base):
    va, _, cust = base
    vendors = [va] + [make_vendor(db, f"v{i}@x.io", name=f"V{i}")[1] for i in range(2)]
    rates = ["7.00", "8.50", "12.33"]
    prices = ["33.33", "0.07", "19.99"]
    for i, v in enumerate(vendors):
        cat = make_category(db, f"Cat{i}", rates[i])
        for j, pr in enumerate(prices):
            add(client, cust, make_product(db, v, cat, f"P{i}{j}", pr), j + 1)
    r = checkout(client, cust)
    assert r.status_code == 201
    _vo_money_adds_up(r.json())


def test_one_vendor_one_suborder_three_vendors_three(client, db, base):
    va, cat, cust = base
    p1 = make_product(db, va, cat, "A1", "10")
    p2 = make_product(db, va, cat, "A2", "10")
    add(client, cust, p1, 1)
    add(client, cust, p2, 2)
    r = checkout(client, cust).json()
    assert len(r["vendor_orders"]) == 1 and len(r["vendor_orders"][0]["items"]) == 2

    others = [make_vendor(db, f"o{i}@x.io", name=f"Other{i}")[1] for i in range(2)]
    for v in (va, *others):
        add(client, cust, make_product(db, v, cat, f"X{v.id}", "5"), 1)
    r = checkout(client, cust).json()
    assert len(r["vendor_orders"]) == 3
    assert len({vo["vendor"]["id"] for vo in r["vendor_orders"]}) == 3
    assert r["status"] == "placed"
    assert all(vo["status"] == "pending" and vo["settlement_status"] == "unsettled"
               for vo in r["vendor_orders"])


def test_orders_other_customer_404_and_pagination(client, db, base):
    va, cat, cust = base
    other = make_user(db, "o@x.io")
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    oid = checkout(client, cust).json()["id"]
    assert client.get(f"{API}/orders/{oid}", headers=auth(other)).status_code == 404
    assert client.get(f"{API}/orders/999999", headers=auth(cust)).status_code == 404
    assert client.get(f"{API}/orders", headers=auth(other)).json()["total"] == 0
    assert client.get(f"{API}/orders", params={"page": 0}, headers=auth(cust)).status_code == 422
    assert client.get(f"{API}/orders", params={"page_size": 101},
                      headers=auth(cust)).status_code == 422


def test_orders_newest_first(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    ids = []
    for _ in range(3):
        add(client, cust, p, 1)
        ids.append(checkout(client, cust).json()["id"])
    listed = [o["id"] for o in client.get(f"{API}/orders", headers=auth(cust)).json()["items"]]
    assert listed == ids[::-1]


def test_deleted_product_still_in_past_order(client, db, base):
    va, cat, cust = base
    p = make_product(db, va, cat, "Atta", "10")
    add(client, cust, p, 1)
    oid = checkout(client, cust).json()["id"]
    assert client.delete(f"{API}/vendor/products/{p.id}", headers=auth(va.user)).status_code == 204
    assert client.get(f"{API}/products/{p.slug}").status_code == 404
    order = client.get(f"{API}/orders/{oid}", headers=auth(cust)).json()
    assert order["vendor_orders"][0]["items"][0]["product_name"] == "Atta"
    db.expire_all()
    assert db.get(Product, p.id).deleted_at is not None
