"""Edge cases for /vendor and /admin."""

import threading
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Inventory, Role, Vendor, VendorOrder, VendorStatus
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"
ADDR = "12 MG Road, Bengaluru 560001"


def envelope(r):
    body = r.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message", "details"}
    return body["error"]


def stock(db, p):
    db.expire_all()
    return db.scalar(select(Inventory.stock).where(Inventory.product_id == p.id))


@pytest.fixture
def w(db):
    ua, va = make_vendor(db, "a@x.io", name="VendorA")
    ub, vb = make_vendor(db, "b@x.io", name="VendorB")
    cat = make_category(db, "Staples")
    pa = make_product(db, va, cat, "Atta", "260", "300", stock=10)
    pb = make_product(db, vb, cat, "Rice", "80", stock=10)
    cust = make_user(db, "c@x.io")
    adm = make_user(db, "admin@x.io", Role.admin)
    return dict(ua=ua, va=va, ub=ub, vb=vb, cat=cat, pa=pa, pb=pb, cust=cust, adm=adm)


def order(client, cust, *lines):
    for p, q in lines:
        r = client.post(f"{API}/cart/items", headers=auth(cust),
                        json={"product_id": p.id, "qty": q})
        assert r.status_code == 200, r.text
    r = client.post(f"{API}/checkout", headers=auth(cust), json={"shipping_address": ADDR})
    assert r.status_code == 201, r.text
    return r.json()


def move(client, user, vo_id, status):
    return client.patch(f"{API}/vendor/orders/{vo_id}/status", headers=auth(user),
                        json={"status": status})


def product_body(cat_id, **kw):
    body = {"name": "Sugar 1kg", "category_id": cat_id, "price": "45", "mrp": "50", "stock": 5}
    body.update(kw)
    return body


# ------------------------------------------------------------ vendor approval gate --------


@pytest.mark.parametrize("status", [VendorStatus.pending, VendorStatus.rejected,
                                    VendorStatus.suspended])
def test_unapproved_vendor_blocked_but_me_works(client, db, w, status):
    u, v = make_vendor(db, f"{status.value}@x.io", status, name=f"V {status.value}")
    h = auth(u)
    me = client.get(f"{API}/vendor/me", headers=h)
    assert me.status_code == 200 and me.json()["status"] == status.value
    calls = [
        client.get(f"{API}/vendor/products", headers=h),
        client.post(f"{API}/vendor/products", headers=h, json=product_body(w["cat"].id)),
        client.patch(f"{API}/vendor/products/1", headers=h, json={"name": "x"}),
        client.delete(f"{API}/vendor/products/1", headers=h),
        client.put(f"{API}/vendor/products/1/inventory", headers=h, json={"stock": 1}),
        client.get(f"{API}/vendor/orders", headers=h),
        client.patch(f"{API}/vendor/orders/1/status", headers=h, json={"status": "accepted"}),
        client.get(f"{API}/vendor/summary", headers=h),
    ]
    for r in calls:
        assert r.status_code == 403, r.request.url
        assert envelope(r)["code"] == "VENDOR_NOT_APPROVED"


def test_vendor_endpoints_need_vendor_role(client, w):
    for who in ("cust", "adm"):
        assert client.get(f"{API}/vendor/me", headers=auth(w[who])).status_code == 403
        assert client.get(f"{API}/vendor/products", headers=auth(w[who])).status_code == 403
    assert client.get(f"{API}/vendor/me").status_code == 401


def test_vendor_role_without_profile_is_403(client, db):
    u = make_user(db, "orphan@x.io", Role.vendor)
    r = client.get(f"{API}/vendor/me", headers=auth(u))
    assert r.status_code == 403


# --------------------------------------------------------------- product validation ------


@pytest.mark.parametrize("override,field", [
    ({"price": "60", "mrp": "50"}, None),           # price > mrp
    ({"price": "0"}, "price"),
    ({"price": "-1"}, "price"),
    ({"price": "10.999"}, "price"),
    ({"mrp": "0"}, "mrp"),
    ({"price": "abc"}, "price"),
    ({"price": "NaN"}, "price"),
    ({"price": "Infinity"}, "price"),
    ({"stock": -1}, "stock"),
    ({"stock": 1.5}, "stock"),
    ({"stock": 2**31}, "stock"),
    ({"name": "x"}, "name"),
    ({"name": ""}, "name"),
    ({"name": "   "}, "name"),
    ({"category_id": "abc"}, "category_id"),
    ({"brand": "b" * 81}, "brand"),
    ({"price": "99999999999", "mrp": "99999999999"}, "price"),
])
def test_product_create_validation(client, db, w, override, field):
    r = client.post(f"{API}/vendor/products", headers=auth(w["ua"]),
                    json=product_body(w["cat"].id, **override))
    assert r.status_code == 422, (override, r.text)
    err = envelope(r)
    assert err["code"] == "VALIDATION_ERROR"
    if field:
        assert any(d["field"].startswith(field) for d in err["details"]), err


def test_product_create_unknown_category(client, w):
    r = client.post(f"{API}/vendor/products", headers=auth(w["ua"]),
                    json=product_body(999999))
    assert r.status_code == 422 and envelope(r)["details"][0]["field"] == "category_id"


def test_product_create_missing_fields(client, w):
    r = client.post(f"{API}/vendor/products", headers=auth(w["ua"]), json={"name": "Thing"})
    fields = {d["field"] for d in envelope(r)["details"]}
    assert {"category_id", "price", "mrp", "stock"} <= fields


def test_product_create_price_equals_mrp_and_two_decimals(client, w):
    r = client.post(f"{API}/vendor/products", headers=auth(w["ua"]),
                    json=product_body(w["cat"].id, price="49.99", mrp="49.99"))
    assert r.status_code == 201 and r.json()["discount_pct"] == 0


def test_product_create_extra_fields_ignored(client, w):
    r = client.post(f"{API}/vendor/products", headers=auth(w["ua"]),
                    json=product_body(w["cat"].id, vendor_id=w["vb"].id, is_active=False,
                                      id=12345, slug="evil"))
    assert r.status_code == 201
    body = r.json()
    assert body["vendor"]["id"] == w["va"].id and body["id"] != 12345 and body["slug"] != "evil"


def test_product_create_same_name_twice_unique_slug(client, w):
    h = auth(w["ua"])
    a = client.post(f"{API}/vendor/products", headers=h, json=product_body(w["cat"].id)).json()
    b = client.post(f"{API}/vendor/products", headers=h, json=product_body(w["cat"].id)).json()
    assert a["slug"] != b["slug"]


def test_patch_price_above_existing_mrp_and_mrp_below_existing_price(client, w):
    h, pid = auth(w["ua"]), w["pa"].id  # price 260, mrp 300
    r = client.patch(f"{API}/vendor/products/{pid}", headers=h, json={"price": "301"})
    assert r.status_code == 422
    r = client.patch(f"{API}/vendor/products/{pid}", headers=h, json={"mrp": "259"})
    assert r.status_code == 422
    r = client.patch(f"{API}/vendor/products/{pid}", headers=h, json={"price": "350", "mrp": "400"})
    assert r.status_code == 200 and r.json()["price"] == "350.00"


@pytest.mark.parametrize("body", [
    {"price": None}, {"mrp": None}, {"name": None}, {"category_id": None}, {"is_active": None},
    {"price": "0"}, {"price": "1.001"}, {"category_id": 999999}, {"is_active": "maybe"},
    {"name": "x"},
])
def test_patch_validation(client, w, body):
    r = client.patch(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]), json=body)
    assert r.status_code == 422, body
    envelope(r)


def test_patch_stock_is_ignored(client, w):
    r = client.patch(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]),
                     json={"stock": 999})
    assert r.status_code == 200 and r.json()["stock"] == 10


def test_patch_empty_body_is_noop(client, w):
    r = client.patch(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]), json={})
    assert r.status_code == 200 and r.json()["price"] == "260.00"


def test_other_vendor_product_404_and_delete_twice(client, w):
    ha, pid = auth(w["ua"]), w["pb"].id
    assert client.patch(f"{API}/vendor/products/{pid}", headers=ha,
                        json={"price": "1"}).status_code == 404
    assert client.delete(f"{API}/vendor/products/{pid}", headers=ha).status_code == 404
    assert client.put(f"{API}/vendor/products/{pid}/inventory", headers=ha,
                      json={"stock": 0}).status_code == 404
    own = w["pa"].id
    assert client.delete(f"{API}/vendor/products/{own}", headers=ha).status_code == 204
    assert client.delete(f"{API}/vendor/products/{own}", headers=ha).status_code == 404
    assert client.patch(f"{API}/vendor/products/{own}", headers=ha,
                        json={"is_active": True}).status_code == 404
    assert client.put(f"{API}/vendor/products/{own}/inventory", headers=ha,
                      json={"stock": 3}).status_code == 404


@pytest.mark.parametrize("stock_val", [-1, "x", None, 1.5, 2**31])
def test_inventory_validation(client, w, stock_val):
    r = client.put(f"{API}/vendor/products/{w['pa'].id}/inventory", headers=auth(w["ua"]),
                   json={"stock": stock_val})
    assert r.status_code == 422
    envelope(r)


def test_deleted_product_hidden_but_order_snapshot_kept(client, db, w):
    o = order(client, w["cust"], (w["pa"], 2))
    client.delete(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]))
    assert client.get(f"{API}/products/{w['pa'].slug}").status_code == 404
    assert w["pa"].name not in {i["name"] for i in client.get(f"{API}/products").json()["items"]}
    vo = client.get(f"{API}/vendor/orders", headers=auth(w["ua"])).json()["items"][0]
    assert vo["items"][0]["product_name"] == "Atta" and vo["items"][0]["unit_price"] == "260.00"
    mine = client.get(f"{API}/orders/{o['id']}", headers=auth(w["cust"])).json()
    assert mine["vendor_orders"][0]["items"][0]["product_name"] == "Atta"
    # products_count no longer counts it
    assert client.get(f"{API}/vendor/summary", headers=auth(w["ua"])).json()[
        "products_count"] == 0


# --------------------------------------------------------------- status transitions -------


INVALID = [
    ([], "pending"), ([], "shipped"), ([], "delivered"),
    (["accepted"], "accepted"), (["accepted"], "pending"), (["accepted"], "delivered"),
    (["accepted", "shipped"], "cancelled"), (["accepted", "shipped"], "accepted"),
    (["accepted", "shipped"], "pending"), (["accepted", "shipped"], "shipped"),
    (["accepted", "shipped", "delivered"], "pending"),
    (["accepted", "shipped", "delivered"], "cancelled"),
    (["accepted", "shipped", "delivered"], "shipped"),
    (["accepted", "shipped", "delivered"], "delivered"),
    (["cancelled"], "accepted"), (["cancelled"], "pending"), (["cancelled"], "cancelled"),
    (["cancelled"], "shipped"), (["cancelled"], "delivered"),
    (["accepted", "cancelled"], "shipped"),
]


@pytest.mark.parametrize("path,bad", INVALID)
def test_invalid_transitions(client, db, w, path, bad):
    o = order(client, w["cust"], (w["pa"], 1))
    vo_id = o["vendor_orders"][0]["id"]
    for st in path:
        assert move(client, w["ua"], vo_id, st).status_code == 200
    before = stock(db, w["pa"])
    r = move(client, w["ua"], vo_id, bad)
    assert r.status_code == 409 and envelope(r)["code"] == "INVALID_TRANSITION"
    assert stock(db, w["pa"]) == before


@pytest.mark.parametrize("bad", ["bogus", "", None, "PENDING", 1])
def test_unknown_status_value(client, w, bad):
    o = order(client, w["cust"], (w["pa"], 1))
    r = move(client, w["ua"], o["vendor_orders"][0]["id"], bad)
    assert r.status_code == 422


def test_cancel_restores_stock_once_and_twice_is_409(client, db, w):
    o = order(client, w["cust"], (w["pa"], 4))
    assert stock(db, w["pa"]) == 6
    vo_id = o["vendor_orders"][0]["id"]
    assert move(client, w["ua"], vo_id, "accepted").status_code == 200
    assert move(client, w["ua"], vo_id, "cancelled").status_code == 200
    assert stock(db, w["pa"]) == 10
    assert move(client, w["ua"], vo_id, "cancelled").status_code == 409
    assert stock(db, w["pa"]) == 10


def test_cancel_after_product_deleted_still_restores(client, db, w):
    o = order(client, w["cust"], (w["pa"], 3))
    client.delete(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]))
    assert move(client, w["ua"], o["vendor_orders"][0]["id"], "cancelled").status_code == 200
    assert stock(db, w["pa"]) == 10


def test_concurrent_cancel_restores_stock_once(db, w):
    with TestClient(app) as c:
        o = order(c, w["cust"], (w["pa"], 4))
    vo_id = o["vendor_orders"][0]["id"]
    barrier = threading.Barrier(2)
    results: list[int] = []

    def go():
        with TestClient(app) as c:
            barrier.wait()
            results.append(move(c, w["ua"], vo_id, "cancelled").status_code)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(results) == [200, 409]
    assert stock(db, w["pa"]) == 10


def test_parent_status_mixed_outcomes(client, db, w):
    _, vc = make_vendor(db, "cc@x.io", name="VendorC")
    uc = vc.user
    pc = make_product(db, vc, w["cat"], "Dal", "100", stock=10)
    o = order(client, w["cust"], (w["pa"], 1), (w["pb"], 1), (pc, 1))
    vos = {vo["vendor"]["business_name"]: vo["id"] for vo in o["vendor_orders"]}

    def parent():
        return client.get(f"{API}/orders/{o['id']}", headers=auth(w["cust"])).json()["status"]

    assert parent() == "placed"
    move(client, w["ua"], vos["VendorA"], "cancelled")
    assert parent() == "placed"                      # one cancelled, rest pending
    move(client, w["ub"], vos["VendorB"], "accepted")
    assert parent() == "placed"
    move(client, w["ub"], vos["VendorB"], "shipped")
    assert parent() == "partially_shipped"
    move(client, w["ub"], vos["VendorB"], "delivered")
    assert parent() == "partially_shipped"           # C still pending
    move(client, uc, vos["VendorC"], "cancelled")
    # cancelled + delivered: nothing left to ship -> completed (judgement call, see report)
    assert parent() == "completed"


def test_vendor_cannot_touch_or_see_other_vendors_suborder(client, w):
    o = order(client, w["cust"], (w["pa"], 1), (w["pb"], 1))
    vo_a = next(v["id"] for v in o["vendor_orders"] if v["vendor"]["business_name"] == "VendorA")
    r = move(client, w["ub"], vo_a, "cancelled")
    assert r.status_code == 404 and envelope(r)["code"] == "NOT_FOUND"
    ids = [i["id"] for i in client.get(f"{API}/vendor/orders",
                                       headers=auth(w["ub"])).json()["items"]]
    assert vo_a not in ids
    assert move(client, w["ua"], 999999, "accepted").status_code == 404


def test_vendor_orders_filters(client, w):
    order(client, w["cust"], (w["pa"], 1))
    h = auth(w["ua"])
    assert client.get(f"{API}/vendor/orders", headers=h,
                      params={"status": "bogus"}).status_code == 422
    assert client.get(f"{API}/vendor/orders", headers=h,
                      params={"status": "pending"}).json()["total"] == 1
    assert client.get(f"{API}/vendor/orders", headers=h, params={"page": 0}).status_code == 422


def test_vendor_summary_excludes_cancelled(client, w):
    o = order(client, w["cust"], (w["pa"], 1))
    move(client, w["ua"], o["vendor_orders"][0]["id"], "cancelled")
    s = client.get(f"{API}/vendor/summary", headers=auth(w["ua"])).json()
    assert s["gross_sales"] == "0.00" and s["orders_count"] == 0 and s["payout_due"] == "0.00"


# ----------------------------------------------------------------------- admin ------------


ADMIN_CALLS = [
    ("get", "/admin/vendors", None), ("post", "/admin/vendors/1/approve", None),
    ("post", "/admin/vendors/1/reject", {"reason": "nope nope"}),
    ("get", "/admin/categories", None),
    ("post", "/admin/categories", {"name": "Xyz", "commission_rate": "5"}),
    ("patch", "/admin/categories/1", {"name": "Xyz"}), ("delete", "/admin/categories/1", None),
    ("get", "/admin/products", None), ("patch", "/admin/products/1", {"is_active": False}),
    ("delete", "/admin/products/1", None), ("get", "/admin/orders", None),
    ("get", "/admin/settlements", None), ("post", "/admin/settlements/1/mark-paid", None),
    ("get", "/admin/scrape-runs", None), ("post", "/admin/scrape-runs", None),
]


@pytest.mark.parametrize("method,path,body", ADMIN_CALLS)
def test_admin_endpoints_forbid_customer_and_vendor(client, w, method, path, body):
    for who in ("cust", "ua"):
        kw = {"headers": auth(w[who])}
        if body is not None:
            kw["json"] = body
        r = getattr(client, method)(f"{API}{path}", **kw)
        assert r.status_code == 403, (who, path)
        assert envelope(r)["code"] == "FORBIDDEN"
    kw = {"json": body} if body is not None else {}
    assert getattr(client, method)(f"{API}{path}", **kw).status_code == 401


def test_approve_twice_and_unknown(client, db, w):
    h = auth(w["adm"])
    u, v = make_vendor(db, "p@x.io", VendorStatus.pending, name="Pend")
    assert client.post(f"{API}/admin/vendors/{v.id}/approve", headers=h).json()[
        "status"] == "approved"
    r = client.post(f"{API}/admin/vendors/{v.id}/approve", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert client.post(f"{API}/admin/vendors/999999/approve", headers=h).status_code == 404
    assert client.post(f"{API}/admin/vendors/abc/approve", headers=h).status_code == 422


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "no"}, {"reason": None},
                                  {"reason": "x" * 501}, {"reason": 123}])
def test_reject_needs_reason(client, db, w, body):
    u, v = make_vendor(db, "p@x.io", VendorStatus.pending, name="Pend")
    r = client.post(f"{API}/admin/vendors/{v.id}/reject", headers=auth(w["adm"]), json=body)
    assert r.status_code == 422
    db.expire_all()
    assert db.get(Vendor, v.id).status == VendorStatus.pending


def test_reject_then_approve_clears_reason_and_reject_unknown(client, db, w):
    h = auth(w["adm"])
    u, v = make_vendor(db, "p@x.io", VendorStatus.pending, name="Pend")
    r = client.post(f"{API}/admin/vendors/{v.id}/reject", headers=h, json={"reason": "Bad"})
    assert r.json()["rejection_reason"] == "Bad" and r.json()["status"] == "rejected"
    r = client.post(f"{API}/admin/vendors/{v.id}/approve", headers=h)
    assert r.json()["rejection_reason"] is None
    assert client.post(f"{API}/admin/vendors/999999/reject", headers=h,
                       json={"reason": "whatever"}).status_code == 404


def test_rejecting_approved_vendor_hides_their_products(client, w):
    h = auth(w["adm"])
    client.post(f"{API}/admin/vendors/{w['va'].id}/reject", headers=h, json={"reason": "fraud"})
    assert client.get(f"{API}/products/{w['pa'].slug}").status_code == 404
    r = client.get(f"{API}/vendor/products", headers=auth(w["ua"]))
    assert r.status_code == 403


def test_admin_vendor_list_bad_status(client, w):
    h = auth(w["adm"])
    assert client.get(f"{API}/admin/vendors", headers=h, params={"status": "x"}).status_code == 422
    assert client.get(f"{API}/admin/vendors", headers=h,
                      params={"status": "approved"}).json()["total"] == 2


@pytest.mark.parametrize("rate", ["-1", "50.01", "51", "abc", "5.555", None])
def test_category_bad_commission_rate(client, w, rate):
    r = client.post(f"{API}/admin/categories", headers=auth(w["adm"]),
                    json={"name": "Spices", "commission_rate": rate})
    assert r.status_code == 422
    envelope(r)


@pytest.mark.parametrize("rate", ["-1", "51"])
def test_category_patch_bad_rate(client, w, rate):
    r = client.patch(f"{API}/admin/categories/{w['cat'].id}", headers=auth(w["adm"]),
                     json={"commission_rate": rate})
    assert r.status_code == 422


def test_category_rate_bounds_ok(client, w):
    h = auth(w["adm"])
    assert client.post(f"{API}/admin/categories", headers=h,
                       json={"name": "Zero", "commission_rate": "0"}).status_code == 201
    assert client.post(f"{API}/admin/categories", headers=h,
                       json={"name": "Fifty", "commission_rate": "50"}).status_code == 201


def test_category_duplicate_name_is_409(client, w):
    """Safer behaviour (contract silent): two categories called "Staples" confuse everyone."""
    h = auth(w["adm"])
    for name in ("Staples", "staples", "  STAPLES "):
        r = client.post(f"{API}/admin/categories", headers=h,
                        json={"name": name, "commission_rate": "5"})
        assert r.status_code == 409, name
        assert envelope(r)["code"] == "CATEGORY_EXISTS"
    other = client.post(f"{API}/admin/categories", headers=h,
                        json={"name": "Dairy", "commission_rate": "5"}).json()
    r = client.patch(f"{API}/admin/categories/{other['id']}", headers=h, json={"name": "Staples"})
    assert r.status_code == 409
    # renaming to its own name is fine
    r = client.patch(f"{API}/admin/categories/{other['id']}", headers=h, json={"name": "Dairy"})
    assert r.status_code == 200


def test_category_same_slug_different_name_gets_unique_slug(client, w):
    h = auth(w["adm"])
    r = client.post(f"{API}/admin/categories", headers=h,
                    json={"name": "Staples!", "commission_rate": "5"})
    assert r.status_code == 201 and r.json()["slug"] != "staples"


def test_category_unknown_parent_and_unknown_id(client, w):
    h = auth(w["adm"])
    r = client.post(f"{API}/admin/categories", headers=h,
                    json={"name": "Child", "commission_rate": "5", "parent_id": 999999})
    assert r.status_code in (404, 422)
    assert client.patch(f"{API}/admin/categories/999999", headers=h,
                        json={"name": "Abc"}).status_code == 404
    assert client.delete(f"{API}/admin/categories/999999", headers=h).status_code == 404


def test_delete_category_in_use_even_by_deleted_product(client, w):
    h = auth(w["adm"])
    r = client.delete(f"{API}/admin/categories/{w['cat'].id}", headers=h)
    assert r.status_code == 409 and envelope(r)["code"] == "CATEGORY_IN_USE"
    client.delete(f"{API}/vendor/products/{w['pa'].id}", headers=auth(w["ua"]))
    client.delete(f"{API}/vendor/products/{w['pb'].id}", headers=auth(w["ub"]))
    # soft-deleted products still reference it (past orders): still in use
    assert client.delete(f"{API}/admin/categories/{w['cat'].id}", headers=h).status_code == 409


def test_delete_empty_category_and_parent(client, w):
    h = auth(w["adm"])
    parent = client.post(f"{API}/admin/categories", headers=h,
                         json={"name": "Parent", "commission_rate": "5"}).json()
    child = client.post(f"{API}/admin/categories", headers=h,
                        json={"name": "Child", "commission_rate": "5",
                              "parent_id": parent["id"]}).json()
    assert client.delete(f"{API}/admin/categories/{parent['id']}", headers=h).status_code == 204
    cats = {c["id"]: c for c in client.get(f"{API}/admin/categories", headers=h).json()}
    assert cats[child["id"]]["parent_id"] is None
    assert client.delete(f"{API}/admin/categories/{parent['id']}", headers=h).status_code == 404


def test_admin_product_patch_and_delete_edges(client, w):
    h = auth(w["adm"])
    pid = w["pa"].id
    assert client.patch(f"{API}/admin/products/{pid}", headers=h, json={}).status_code == 422
    assert client.patch(f"{API}/admin/products/{pid}", headers=h,
                        json={"is_active": None}).status_code == 422
    assert client.patch(f"{API}/admin/products/999999", headers=h,
                        json={"is_active": False}).status_code == 404
    assert client.delete(f"{API}/admin/products/{pid}", headers=h).status_code == 204
    assert client.delete(f"{API}/admin/products/{pid}", headers=h).status_code == 404
    assert client.patch(f"{API}/admin/products/{pid}", headers=h,
                        json={"is_active": True}).status_code == 404


def test_admin_orders_bad_status(client, w):
    h = auth(w["adm"])
    assert client.get(f"{API}/admin/orders", headers=h, params={"status": "x"}).status_code == 422
    order(client, w["cust"], (w["pa"], 1))
    body = client.get(f"{API}/admin/orders", headers=h).json()
    assert body["total"] == 1 and body["items"][0]["customer_email"] == "c@x.io"


# ------------------------------------------------------------------ settlements -----------


def test_settlements_lifecycle(client, db, w):
    h = auth(w["adm"])
    o1 = order(client, w["cust"], (w["pa"], 1), (w["pb"], 1))
    o2 = order(client, w["cust"], (w["pa"], 2))
    a1 = next(v for v in o1["vendor_orders"] if v["vendor"]["business_name"] == "VendorA")
    a2 = o2["vendor_orders"][0]
    # nothing due until delivered (accepted / shipped do not count)
    move(client, w["ua"], a1["id"], "accepted")
    move(client, w["ua"], a1["id"], "shipped")
    assert client.get(f"{API}/admin/settlements", headers=h).json() == []
    r = client.post(f"{API}/admin/settlements/{w['va'].id}/mark-paid", headers=h)
    assert r.json() == {"settled_count": 0, "amount": "0.00"}
    move(client, w["ua"], a1["id"], "delivered")
    move(client, w["ua"], a2["id"], "cancelled")  # cancelled never becomes due
    rows = client.get(f"{API}/admin/settlements", headers=h).json()
    assert len(rows) == 1 and rows[0]["orders"] == 1
    assert rows[0]["payout_due"] == a1["payout_amount"]
    r = client.post(f"{API}/admin/settlements/{w['va'].id}/mark-paid", headers=h).json()
    assert r == {"settled_count": 1, "amount": a1["payout_amount"]}
    r = client.post(f"{API}/admin/settlements/{w['va'].id}/mark-paid", headers=h).json()
    assert r == {"settled_count": 0, "amount": "0.00"}
    row = client.get(f"{API}/admin/settlements", headers=h).json()[0]
    assert row["payout_due"] == "0.00" and row["payout_settled"] == a1["payout_amount"]
    summary = client.get(f"{API}/vendor/summary", headers=auth(w["ua"])).json()
    assert summary["payout_due"] == "0.00" and summary["payout_settled"] == a1["payout_amount"]
    # vendor B never delivered: still not listed, and its mark-paid is a no-op
    r = client.post(f"{API}/admin/settlements/{w['vb'].id}/mark-paid", headers=h).json()
    assert r == {"settled_count": 0, "amount": "0.00"}
    db.expire_all()
    vo = db.get(VendorOrder, a1["id"])
    assert vo.settled_at is not None
    assert Decimal(vo.payout_amount) == Decimal(a1["payout_amount"])


def test_mark_paid_bad_vendor_id(client, w):
    h = auth(w["adm"])
    assert client.post(f"{API}/admin/settlements/999999/mark-paid", headers=h).status_code == 404
    assert client.post(f"{API}/admin/settlements/abc/mark-paid", headers=h).status_code == 422
