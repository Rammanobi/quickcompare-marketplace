from decimal import Decimal

from app.models import Inventory, Role
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"
ADDR = "12 MG Road, Bengaluru 560001"


def setup(db):
    ua, va = make_vendor(db, "a@x.com", name="VendorA")
    ub, vb = make_vendor(db, "b@x.com", name="VendorB")
    cat = make_category(db, "Staples")
    pa = make_product(db, va, cat, "Atta", "260", "300", stock=10)
    pb = make_product(db, vb, cat, "Rice", "80", stock=10)
    cust = make_user(db, "cust@x.com", Role.customer)
    return ua, ub, cat, pa, pb, cust


def order_both(client, cust, pa, pb, qa=2, qb=3):
    for p, q in ((pa, qa), (pb, qb)):
        client.post(f"{API}/cart/items", headers=auth(cust), json={"product_id": p.id, "qty": q})
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 201, r.text
    return r.json()


def stock(db, p):
    db.expire_all()
    return db.query(Inventory).filter_by(product_id=p.id).one().stock


def test_vendor_product_crud(client, db):
    ua, _, cat, _, _, _ = setup(db)
    h = auth(ua)
    assert client.get(f"{API}/vendor/me", headers=h).json()["business_name"] == "VendorA"
    r = client.post(f"{API}/vendor/products", headers=h, json={
        "name": "Sugar 1kg", "category_id": cat.id, "price": "45", "mrp": "50", "stock": 7,
        "brand": "Uttam", "unit_label": "1 kg"})
    assert r.status_code == 201, r.text
    prod = r.json()
    assert prod["price"] == "45.00" and prod["stock"] == 7 and prod["discount_pct"] == 10

    r = client.patch(f"{API}/vendor/products/{prod['id']}", headers=h,
                     json={"price": "46", "is_active": False})
    assert r.json()["price"] == "46.00" and r.json()["is_active"] is False
    # inactive stays in the vendor's own list but not in the public catalogue
    assert client.get(f"{API}/vendor/products", headers=h).json()["total"] == 2
    assert client.get(f"{API}/products", params={"q": "sugar"}).json()["total"] == 0
    own = client.get(f"{API}/vendor/products", headers=h, params={"q": "sug"})
    assert own.json()["total"] == 1

    assert client.patch(f"{API}/vendor/products/{prod['id']}", headers=h,
                        json={"price": "99"}).status_code == 422  # price > mrp

    r = client.put(f"{API}/vendor/products/{prod['id']}/inventory", headers=h,
                   json={"stock": 0})
    assert r.json()["stock"] == 0 and r.json()["in_stock"] is False
    assert client.put(f"{API}/vendor/products/{prod['id']}/inventory", headers=h,
                      json={"stock": -1}).status_code == 422

    assert client.delete(f"{API}/vendor/products/{prod['id']}", headers=h).status_code == 204
    assert client.get(f"{API}/vendor/products", headers=h).json()["total"] == 1
    assert client.delete(f"{API}/vendor/products/{prod['id']}", headers=h).status_code == 404


def test_other_vendors_product_is_404(client, db):
    ua, _, _, _, pb, _ = setup(db)
    h = auth(ua)
    assert client.patch(f"{API}/vendor/products/{pb.id}", headers=h,
                        json={"name": "Hacked"}).status_code == 404
    assert client.delete(f"{API}/vendor/products/{pb.id}", headers=h).status_code == 404
    assert client.put(f"{API}/vendor/products/{pb.id}/inventory", headers=h,
                      json={"stock": 1}).status_code == 404


def test_vendor_sees_only_own_orders(client, db):
    ua, ub, _, pa, pb, cust = setup(db)
    o = order_both(client, cust, pa, pb)
    a = client.get(f"{API}/vendor/orders", headers=auth(ua)).json()
    assert a["total"] == 1
    item = a["items"][0]
    assert item["vendor"]["business_name"] == "VendorA"
    assert item["order_id"] == o["id"] and item["customer_name"] == "cust"
    assert item["shipping_address"] == ADDR
    assert [i["product_name"] for i in item["items"]] == ["Atta"]
    b = client.get(f"{API}/vendor/orders", headers=auth(ub)).json()
    assert b["items"][0]["vendor"]["business_name"] == "VendorB"
    # B cannot touch A's sub-order
    r = client.patch(f"{API}/vendor/orders/{item['id']}/status", headers=auth(ub),
                     json={"status": "accepted"})
    assert r.status_code == 404
    assert client.get(f"{API}/vendor/orders", headers=auth(ua),
                      params={"status": "shipped"}).json()["total"] == 0


def test_status_flow_and_parent_status(client, db):
    ua, ub, _, pa, pb, cust = setup(db)
    o = order_both(client, cust, pa, pb)
    voa = next(v for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorA")
    vob = next(v for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorB")

    def move(user, vo, status):
        return client.patch(f"{API}/vendor/orders/{vo['id']}/status", headers=auth(user),
                            json={"status": status})

    def parent():
        return client.get(f"{API}/orders/{o['id']}", headers=auth(cust)).json()["status"]

    # invalid transitions
    r = move(ua, voa, "shipped")
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_TRANSITION"
    assert move(ua, voa, "delivered").status_code == 409
    assert move(ua, voa, "bogus").status_code == 422

    assert move(ua, voa, "accepted").json()["status"] == "accepted"
    assert parent() == "placed"
    assert move(ua, voa, "shipped").status_code == 200
    assert parent() == "partially_shipped"
    assert move(ua, voa, "delivered").json()["status"] == "delivered"
    assert parent() == "partially_shipped"
    assert move(ua, voa, "cancelled").status_code == 409  # delivered is final

    move(ub, vob, "accepted")
    move(ub, vob, "shipped")
    move(ub, vob, "delivered")
    assert parent() == "completed"


def test_cancel_restores_stock_and_parent_cancelled(client, db):
    ua, ub, _, pa, pb, cust = setup(db)
    o = order_both(client, cust, pa, pb, qa=4, qb=3)
    assert stock(db, pa) == 6 and stock(db, pb) == 7
    voa = next(v for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorA")
    vob = next(v for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorB")

    r = client.patch(f"{API}/vendor/orders/{voa['id']}/status", headers=auth(ua),
                     json={"status": "cancelled"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert stock(db, pa) == 10 and stock(db, pb) == 7
    parent = client.get(f"{API}/orders/{o['id']}", headers=auth(cust)).json()["status"]
    assert parent == "placed"
    # cancelled is final
    assert client.patch(f"{API}/vendor/orders/{voa['id']}/status", headers=auth(ua),
                        json={"status": "accepted"}).status_code == 409

    client.patch(f"{API}/vendor/orders/{vob['id']}/status", headers=auth(ub),
                 json={"status": "cancelled"})
    assert stock(db, pb) == 10
    assert client.get(f"{API}/orders/{o['id']}", headers=auth(cust)).json()["status"] == "cancelled"


def test_vendor_summary(client, db):
    ua, _, _, pa, pb, cust = setup(db)
    o = order_both(client, cust, pa, pb, qa=2, qb=1)  # A subtotal 520
    voa = next(v for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorA")
    s = client.get(f"{API}/vendor/summary", headers=auth(ua)).json()
    assert s["gross_sales"] == "520.00" and s["orders_count"] == 1
    assert s["payout_due"] == "0.00" and s["products_count"] == 1
    for st in ("accepted", "shipped", "delivered"):
        client.patch(f"{API}/vendor/orders/{voa['id']}/status", headers=auth(ua),
                     json={"status": st})
    s = client.get(f"{API}/vendor/summary", headers=auth(ua)).json()
    assert Decimal(s["payout_due"]) == Decimal(voa["payout_amount"])
    assert s["payout_settled"] == "0.00"
