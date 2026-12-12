from app.models import Category, Role, User, VendorStatus
from app.seed_marketplace import seed_marketplace
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"
ADDR = "12 MG Road, Bengaluru 560001"


def admin(db):
    return make_user(db, "admin@x.com", Role.admin)


def test_vendor_approve_reject(client, db):
    adm = admin(db)
    _, v = make_vendor(db, "p@x.com", VendorStatus.pending, name="Pend")
    h = auth(adm)
    r = client.get(f"{API}/admin/vendors", headers=h, params={"status": "pending"})
    assert r.json()["total"] == 1 and r.json()["items"][0]["email"] == "p@x.com"
    r = client.post(f"{API}/admin/vendors/{v.id}/approve", headers=h)
    assert r.json()["status"] == "approved"
    r = client.post(f"{API}/admin/vendors/{v.id}/reject", headers=h, json={"reason": "no"})
    assert r.status_code == 422
    r = client.post(f"{API}/admin/vendors/{v.id}/reject", headers=h,
                    json={"reason": "Bad GSTIN"})
    assert r.json()["status"] == "rejected" and r.json()["rejection_reason"] == "Bad GSTIN"
    assert client.post(f"{API}/admin/vendors/999/approve", headers=h).status_code == 404


def test_approved_vendor_can_then_create_products(client, db):
    adm = admin(db)
    u, v = make_vendor(db, "p@x.com", VendorStatus.pending, name="Pend")
    cat = make_category(db)
    body = {"name": "Thing", "category_id": cat.id, "price": "5", "mrp": "5", "stock": 1}
    assert client.post(f"{API}/vendor/products", headers=auth(u), json=body).status_code == 403
    client.post(f"{API}/admin/vendors/{v.id}/approve", headers=auth(adm))
    assert client.post(f"{API}/vendor/products", headers=auth(u), json=body).status_code == 201


def test_category_crud_and_in_use(client, db):
    h = auth(admin(db))
    r = client.post(f"{API}/admin/categories", headers=h,
                    json={"name": "Pulses", "commission_rate": "7.5"})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert r.json()["slug"] == "pulses" and r.json()["commission_rate"] == "7.50"
    r = client.patch(f"{API}/admin/categories/{cid}", headers=h, json={"commission_rate": "9"})
    assert r.json()["commission_rate"] == "9.00"
    assert client.post(f"{API}/admin/categories", headers=h,
                       json={"name": "Bad", "commission_rate": "99"}).status_code == 422
    assert len(client.get(f"{API}/admin/categories", headers=h).json()) == 1

    _, v = make_vendor(db, "a@x.com")
    make_product(db, v, db.get(Category, cid), "Dal", "100")
    r = client.delete(f"{API}/admin/categories/{cid}", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CATEGORY_IN_USE"

    empty = client.post(f"{API}/admin/categories", headers=h,
                        json={"name": "Empty", "commission_rate": "5"}).json()["id"]
    assert client.delete(f"{API}/admin/categories/{empty}", headers=h).status_code == 204
    assert client.delete(f"{API}/admin/categories/{empty}", headers=h).status_code == 404


def test_admin_products_and_orders(client, db):
    h = auth(admin(db))
    _, v = make_vendor(db, "a@x.com")
    cat = make_category(db)
    p = make_product(db, v, cat, "Atta", "260")
    r = client.patch(f"{API}/admin/products/{p.id}", headers=h, json={"is_active": False})
    assert r.json()["is_active"] is False
    assert client.get(f"{API}/admin/products", headers=h).json()["total"] == 1
    assert client.get(f"{API}/products").json()["total"] == 0
    client.patch(f"{API}/admin/products/{p.id}", headers=h, json={"is_active": True})

    cust = make_user(db, "c@x.com", Role.customer)
    client.post(f"{API}/cart/items", headers=auth(cust), json={"product_id": p.id, "qty": 1})
    client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    r = client.get(f"{API}/admin/orders", headers=h).json()
    assert r["total"] == 1 and r["items"][0]["customer_email"] == "c@x.com"
    done = client.get(f"{API}/admin/orders", headers=h, params={"status": "completed"})
    assert done.json()["total"] == 0

    assert client.delete(f"{API}/admin/products/{p.id}", headers=h).status_code == 204
    assert client.get(f"{API}/admin/products", headers=h).json()["total"] == 0


def test_settlements_due_and_mark_paid(client, db):
    h = auth(admin(db))
    ua, va = make_vendor(db, "a@x.com", name="VendorA")
    cat = make_category(db, "Staples", "8.00")
    p = make_product(db, va, cat, "Atta", "260")
    cust = make_user(db, "c@x.com", Role.customer)

    def order():
        client.post(f"{API}/cart/items", headers=auth(cust),
                    json={"product_id": p.id, "qty": 2})
        return client.post(f"{API}/checkout", headers=auth(cust),
                           json={"shipping_address": ADDR}).json()["vendor_orders"][0]

    vo1, vo2 = order(), order()
    assert client.get(f"{API}/admin/settlements", headers=h).json() == []  # nothing delivered
    for st in ("accepted", "shipped", "delivered"):
        client.patch(f"{API}/vendor/orders/{vo1['id']}/status", headers=auth(ua),
                     json={"status": st})
    # 520 gross, 41.60 commission, 7.49 gst (7.488), payout 470.91
    rows = client.get(f"{API}/admin/settlements", headers=h).json()
    assert len(rows) == 1
    row = rows[0]
    assert row["vendor"]["business_name"] == "VendorA" and row["orders"] == 1
    assert (row["gross_sales"], row["commission"], row["gst_on_commission"]) == (
        "520.00", "41.60", "7.49")
    assert row["payout_due"] == "470.91" and row["payout_settled"] == "0.00"

    r = client.post(f"{API}/admin/settlements/{va.id}/mark-paid", headers=h)
    assert r.json() == {"settled_count": 1, "amount": "470.91"}
    row = client.get(f"{API}/admin/settlements", headers=h).json()[0]
    assert row["payout_due"] == "0.00" and row["payout_settled"] == "470.91"
    # second call is a no-op; the undelivered sub-order is untouched
    r = client.post(f"{API}/admin/settlements/{va.id}/mark-paid", headers=h)
    assert r.json() == {"settled_count": 0, "amount": "0.00"}
    assert vo2["status"] == "pending"
    assert client.post(f"{API}/admin/settlements/999/mark-paid", headers=h).status_code == 404


def test_admin_requires_role(client, db):
    cust = make_user(db, "c@x.com", Role.customer)
    assert client.get(f"{API}/admin/settlements", headers=auth(cust)).status_code == 403
    assert client.get(f"{API}/admin/settlements").status_code == 401


def test_seed_marketplace_idempotent_and_logins(client, db):
    seed_marketplace(db)
    seed_marketplace(db)
    for email, pw in [("admin@demo.local", "Admin@123"), ("customer@demo.local", "Customer@123"),
                      ("freshmart@demo.local", "Vendor@123"),
                      ("greenbasket@demo.local", "Vendor@123")]:
        r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, email
    r = client.get(f"{API}/products", params={"page_size": 100}).json()
    assert r["total"] == 12
    assert all(i["image_url"] is None for i in r["items"])
    assert any(i["stock"] == 3 for i in r["items"])
    assert {c["name"] for c in client.get(f"{API}/categories").json()} == {
        "Staples", "Edible Oils", "Dairy", "Snacks", "Beverages"}
    adm = db.query(User).filter_by(email="admin@demo.local").one()
    vendors = client.get(f"{API}/admin/vendors", headers=auth(adm)).json()["items"]
    assert {v["slug"]: v["status"] for v in vendors} == {
        "freshmart": "approved", "dailyneeds": "approved", "greenbasket": "pending"}


def test_validation_error_shape(client):
    r = client.post(f"{API}/auth/register", json={"email": "not-an-email", "password": "x"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    fields = {d["field"] for d in err["details"]}
    assert {"email", "password", "full_name"} <= fields
