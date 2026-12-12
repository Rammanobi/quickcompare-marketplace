from decimal import Decimal

from app.models import Commission, Inventory, Role, VendorStatus
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"
ADDR = "12 MG Road, Bengaluru 560001"


def stock_of(db, product):
    db.expire_all()
    return db.query(Inventory).filter_by(product_id=product.id).one().stock


def add(client, user, product, qty):
    return client.post(f"{API}/cart/items", headers=auth(user),
                       json={"product_id": product.id, "qty": qty})


def world(db):
    """Worked example from the brief: vendor A (category rates), vendor B (7% override)."""
    _, va = make_vendor(db, "a@x.com", name="VendorA")
    _, vb = make_vendor(db, "b@x.com", name="VendorB")
    vb.commission_rate = Decimal("7.00")
    db.commit()
    staples = make_category(db, "Staples", "8.00")
    oils = make_category(db, "Edible Oils", "6.00")
    dairy = make_category(db, "Dairy", "5.00")
    snacks = make_category(db, "Snacks", "10.00")
    p = {
        "atta": make_product(db, va, staples, "Atta", "260", stock=20),
        "salt": make_product(db, va, staples, "Salt", "27", stock=20),
        "oil": make_product(db, va, oils, "Oil", "146", stock=20),
        "milk": make_product(db, vb, dairy, "Milk", "33", stock=20),
        "maggi": make_product(db, vb, snacks, "Maggi", "14", stock=20),
    }
    cust = make_user(db, "cust@x.com", Role.customer)
    return va, vb, p, cust


def test_cart_add_merge_update_delete(client, db):
    _, _, p, cust = world(db)
    r = client.get(f"{API}/cart", headers=auth(cust))
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["items_total"] == "0.00"

    assert add(client, cust, p["atta"], 2).status_code == 200
    r = add(client, cust, p["atta"], 3)  # merges
    body = r.json()
    assert len(body["items"]) == 1 and body["items"][0]["qty"] == 5
    assert body["items"][0]["line_total"] == "1300.00"
    assert body["item_count"] == 5

    add(client, cust, p["salt"], 1)
    item_id = body["items"][0]["id"]
    r = client.patch(f"{API}/cart/items/{item_id}", headers=auth(cust), json={"qty": 1})
    assert r.json()["items"][0]["qty"] == 1
    assert r.json()["items_total"] == "287.00"
    assert client.patch(f"{API}/cart/items/{item_id}", headers=auth(cust),
                        json={"qty": 0}).status_code == 422
    assert add(client, cust, p["atta"], 60).status_code == 422

    r = client.delete(f"{API}/cart/items/{item_id}", headers=auth(cust))
    assert [i["product"]["name"] for i in r.json()["items"]] == ["Salt"]
    assert client.delete(f"{API}/cart/items/{item_id}", headers=auth(cust)).status_code == 404


def test_cart_other_users_item_is_404(client, db):
    _, _, p, cust = world(db)
    other = make_user(db, "o@x.com", Role.customer)
    item_id = add(client, cust, p["atta"], 1).json()["items"][0]["id"]
    assert client.patch(f"{API}/cart/items/{item_id}", headers=auth(other),
                        json={"qty": 2}).status_code == 404


def test_checkout_commission_worked_example(client, db):
    _, _, p, cust = world(db)
    for key, qty in [("atta", 2), ("salt", 4), ("oil", 1), ("milk", 6), ("maggi", 12)]:
        assert add(client, cust, p[key], qty).status_code == 200

    r = client.post(f"{API}/checkout", headers=auth(cust),
                    json={"shipping_address": ADDR, "payment_method": "mock"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "placed"
    assert o["items_total"] == "1140.00" and o["grand_total"] == "1140.00"
    assert o["payment"]["provider"] == "mock" and o["payment"]["status"] == "captured"
    assert o["payment"]["amount"] == "1140.00"
    assert o["payment"]["provider_ref"].startswith("mock_")
    assert len(o["vendor_orders"]) == 2

    by_name = {vo["vendor"]["business_name"]: vo for vo in o["vendor_orders"]}
    a, b = by_name["VendorA"], by_name["VendorB"]
    assert (a["subtotal"], a["commission_total"], a["gst_on_commission"],
            a["payout_amount"]) == ("774.00", "59.00", "10.62", "704.38")
    assert (b["subtotal"], b["commission_total"], b["gst_on_commission"],
            b["payout_amount"]) == ("366.00", "25.62", "4.61", "335.77")
    assert a["status"] == "pending" and a["settlement_status"] == "unsettled"
    assert {i["product_name"]: i["line_total"] for i in a["items"]} == {
        "Atta": "520.00", "Salt": "108.00", "Oil": "146.00"}

    comm = {c.base_amount: (c.commission_amount, c.rate_source) for c in db.query(Commission)}
    assert comm[Decimal("520.00")] == (Decimal("41.60"), "category")
    assert comm[Decimal("108.00")] == (Decimal("8.64"), "category")
    assert comm[Decimal("146.00")] == (Decimal("8.76"), "category")
    assert comm[Decimal("198.00")] == (Decimal("13.86"), "vendor")
    assert comm[Decimal("168.00")] == (Decimal("11.76"), "vendor")

    assert stock_of(db, p["atta"]) == 18 and stock_of(db, p["maggi"]) == 8
    assert client.get(f"{API}/cart", headers=auth(cust)).json()["items"] == []

    # customer can read it, others cannot
    assert client.get(f"{API}/orders/{o['id']}", headers=auth(cust)).json()["id"] == o["id"]
    listing = client.get(f"{API}/orders", headers=auth(cust)).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == o["id"]
    other = make_user(db, "o@x.com", Role.customer)
    assert client.get(f"{API}/orders/{o['id']}", headers=auth(other)).status_code == 404


def test_out_of_stock_leaves_stock_untouched(client, db):
    _, _, p, cust = world(db)
    add(client, cust, p["atta"], 2)
    add(client, cust, p["milk"], 5)
    inv = db.query(Inventory).filter_by(product_id=p["milk"].id).one()
    inv.stock = 2
    db.commit()
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "OUT_OF_STOCK"
    assert err["details"]["available"] == 2 and err["details"]["requested"] == 5
    assert stock_of(db, p["atta"]) == 20 and stock_of(db, p["milk"]) == 2
    assert len(client.get(f"{API}/cart", headers=auth(cust)).json()["items"]) == 2
    assert client.get(f"{API}/orders", headers=auth(cust)).json()["total"] == 0


def test_checkout_empty_cart_and_validation(client, db):
    _, _, _, cust = world(db)
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 400 and r.json()["error"]["code"] == "CART_EMPTY"
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": "short"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert err["details"][0]["field"] == "shipping_address"


def test_unavailable_product_rejected(client, db):
    va, _, p, cust = world(db)
    add(client, cust, p["atta"], 1)
    va.status = VendorStatus.suspended
    db.commit()
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCT_UNAVAILABLE"
    assert stock_of(db, p["atta"]) == 20
    # adding a product of a non-approved vendor is refused up front
    assert add(client, cust, p["salt"], 1).status_code == 404


def test_inactive_product_rejected(client, db):
    _, _, p, cust = world(db)
    add(client, cust, p["milk"], 1)
    p["milk"].is_active = False
    db.commit()
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCT_UNAVAILABLE"
