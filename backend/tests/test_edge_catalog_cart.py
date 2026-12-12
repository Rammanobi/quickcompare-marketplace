"""Edge cases for the public catalog and the customer cart."""

from datetime import UTC, datetime

import pytest

from app.models import CartItem, Role, VendorStatus
from tests.conftest import auth, make_category, make_product, make_user, make_vendor

API = "/api/v1"


@pytest.fixture
def world(db):
    _, va = make_vendor(db, "a@x.io", name="Alpha")
    staples = make_category(db, "Staples")
    p = {
        "atta": make_product(db, va, staples, "Atta 5kg", "260", "300", stock=10),
        "salt": make_product(db, va, staples, "Salt 1kg", "27", "28", stock=0),
        "pct": make_product(db, va, staples, "100% Pure Ghee", "500", stock=3),
        "under": make_product(db, va, staples, "Under_score Oil", "150", stock=3),
        "quote": make_product(db, va, staples, "Haldiram's Bhujia", "50", stock=3),
        "emoji": make_product(db, va, staples, "Mango 🥭 Juice", "40", stock=3),
        "hindi": make_product(db, va, staples, "आटा Chakki", "45", stock=3),
    }
    cust = make_user(db, "c@x.io")
    return va, staples, p, cust


def names(r):
    assert r.status_code == 200, r.text
    return {i["name"] for i in r.json()["items"]}


def envelope(r):
    body = r.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message", "details"}
    return body["error"]


# ---------------------------------------------------------------- price filters -----------


@pytest.mark.parametrize("params", [
    {"min_price": "-1"}, {"max_price": "-0.01"}, {"min_price": "abc"}, {"max_price": "1e"},
    {"min_price": "NaN"}, {"max_price": "inf"},
])
def test_bad_price_filters_are_422(client, world, params):
    r = client.get(f"{API}/products", params=params)
    assert r.status_code == 422 and envelope(r)["code"] == "VALIDATION_ERROR"


def test_min_greater_than_max_is_empty_not_error(client, world):
    r = client.get(f"{API}/products", params={"min_price": "100", "max_price": "10"})
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total"] == 0


def test_price_filter_boundaries_inclusive(client, world):
    assert names(client.get(f"{API}/products",
                            params={"min_price": "260", "max_price": "260"})) == {"Atta 5kg"}
    assert names(client.get(f"{API}/products", params={"min_price": "0"}))  # zero ok


# ---------------------------------------------------------------- pagination --------------


@pytest.mark.parametrize("params", [
    {"page": "0"}, {"page": "-1"}, {"page_size": "0"}, {"page_size": "101"},
    {"page_size": "1000"}, {"page": "x"}, {"page": "1.5"},
])
def test_bad_pagination_is_422(client, world, params):
    r = client.get(f"{API}/products", params=params)
    assert r.status_code == 422, params
    envelope(r)


def test_page_size_100_ok_and_page_past_end_empty(client, world):
    r = client.get(f"{API}/products", params={"page_size": "100"})
    assert r.status_code == 200 and r.json()["page_size"] == 100
    r = client.get(f"{API}/products", params={"page": "999"})
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total"] == 7


@pytest.mark.parametrize("page", ["99999999999", "10000000000000000000000"])
def test_huge_page_number_does_not_500(client, world, page):
    r = client.get(f"{API}/products", params={"page": page})
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert r.json()["items"] == []
    else:
        envelope(r)


# ---------------------------------------------------------------- search -------------------


def test_q_like_wildcards_are_literal(client, world):
    assert names(client.get(f"{API}/products", params={"q": "%"})) == {"100% Pure Ghee"}
    assert names(client.get(f"{API}/products", params={"q": "_"})) == {"Under_score Oil"}
    assert names(client.get(f"{API}/products", params={"q": "'"})) == {"Haldiram's Bhujia"}
    assert names(client.get(f"{API}/products", params={"q": "\\"})) == set()


@pytest.mark.parametrize("q", [
    "' OR 1=1 --", "'; DROP TABLE products; --", "\" OR \"\"=\"", "1; SELECT pg_sleep(5)",
    "%' UNION SELECT * FROM users --", "<script>alert(1)</script>",
])
def test_sql_injection_strings_are_harmless(client, world, db, q):
    r = client.get(f"{API}/products", params={"q": q})
    assert r.status_code == 200 and r.json()["total"] == 0
    # table still there
    assert client.get(f"{API}/products").json()["total"] == 7


def test_unicode_and_emoji_search(client, world):
    assert names(client.get(f"{API}/products", params={"q": "🥭"})) == {"Mango 🥭 Juice"}
    assert names(client.get(f"{API}/products", params={"q": "आटा"})) == {"आटा Chakki"}
    assert names(client.get(f"{API}/products", params={"q": "ATTA"})) == {"Atta 5kg"}


def test_blank_and_long_q(client, world):
    assert client.get(f"{API}/products", params={"q": "   "}).json()["total"] == 7
    r = client.get(f"{API}/products", params={"q": "x" * 5000})
    assert r.status_code == 200 and r.json()["total"] == 0


def test_nul_byte_in_q_is_not_500(client, world):
    r = client.get(f"{API}/products", params={"q": "at\x00ta"})
    assert r.status_code in (200, 422)
    if r.status_code == 422:
        envelope(r)


def test_unknown_category_and_vendor_slug_empty(client, world):
    assert client.get(f"{API}/products", params={"category": "nope"}).json()["total"] == 0
    assert client.get(f"{API}/products", params={"vendor": "nope"}).json()["total"] == 0
    assert client.get(f"{API}/products", params={"category": "staples"}).json()["total"] == 7


@pytest.mark.parametrize("sort", ["bogus", "PRICE_ASC", "", "price_asc;drop"])
def test_invalid_sort_is_422(client, world, sort):
    r = client.get(f"{API}/products", params={"sort": sort})
    assert r.status_code == 422 and envelope(r)["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("sort", ["relevance", "price_asc", "price_desc", "newest", "discount"])
def test_every_sort_with_q(client, world, sort):
    assert client.get(f"{API}/products", params={"sort": sort, "q": "a"}).status_code == 200


def test_in_stock_filter_bad_value(client, world):
    assert client.get(f"{API}/products", params={"in_stock": "maybe"}).status_code == 422
    assert "Salt 1kg" in names(client.get(f"{API}/products", params={"in_stock": "false"}))
    assert "Salt 1kg" not in names(client.get(f"{API}/products", params={"in_stock": "true"}))


def test_unknown_slug_detail_404(client, world):
    r = client.get(f"{API}/products/does-not-exist")
    assert r.status_code == 404 and envelope(r)["code"] == "NOT_FOUND"


# ------------------------------------------------- invisible products -----------------------


def _hidden_products(db, world):
    va, staples, _, _ = world
    out = {}
    inactive = make_product(db, va, staples, "Inactive Thing", "10")
    inactive.is_active = False
    deleted = make_product(db, va, staples, "Deleted Thing", "10")
    deleted.deleted_at = datetime.now(UTC)
    db.commit()
    out["inactive"], out["deleted"] = inactive, deleted
    for status in (VendorStatus.pending, VendorStatus.rejected, VendorStatus.suspended):
        _, v = make_vendor(db, f"{status.value}@x.io", status, name=f"V {status.value}")
        out[status.value] = make_product(db, v, staples, f"{status.value} thing", "10")
    return out


def test_hidden_products_invisible_everywhere(client, db, world):
    hidden = _hidden_products(db, world)
    cust = world[3]
    listed = names(client.get(f"{API}/products", params={"page_size": 100}))
    for key, p in hidden.items():
        assert p.name not in listed, key
        assert client.get(f"{API}/products/{p.slug}").status_code == 404, key
        r = client.post(f"{API}/cart/items", headers=auth(cust),
                        json={"product_id": p.id, "qty": 1})
        assert r.status_code == 404, key
    db.expire_all()
    assert db.query(CartItem).count() == 0


def test_vendor_slug_filter_does_not_reveal_pending_vendor(client, db, world):
    _hidden_products(db, world)
    assert client.get(f"{API}/products", params={"vendor": "v-pending"}).json()["total"] == 0


# ---------------------------------------------------------------- cart ---------------------


def add(client, user, product_id, qty):
    return client.post(f"{API}/cart/items", headers=auth(user),
                       json={"product_id": product_id, "qty": qty})


@pytest.mark.parametrize("qty", [0, -1, 51, 1.5, "abc", None, "", [], {}])
def test_cart_add_bad_qty(client, world, qty):
    _, _, p, cust = world
    r = add(client, cust, p["atta"].id, qty)
    assert r.status_code == 422, qty
    envelope(r)


def test_cart_qty_boundaries(client, world):
    _, _, p, cust = world
    assert add(client, cust, p["atta"].id, 50).status_code == 200
    r = add(client, cust, p["atta"].id, 1)  # 51 in total
    assert r.status_code == 400 and envelope(r)["code"] == "QTY_LIMIT"
    cart = client.get(f"{API}/cart", headers=auth(cust)).json()
    assert cart["items"][0]["qty"] == 50


def test_cart_add_up_to_exactly_50_in_steps(client, world):
    _, _, p, cust = world
    assert add(client, cust, p["atta"].id, 25).status_code == 200
    r = add(client, cust, p["atta"].id, 25)
    assert r.status_code == 200 and r.json()["items"][0]["qty"] == 50


def test_cart_add_out_of_stock_product_allowed_but_checkout_blocks(client, world):
    """Contract: cart does not check stock; checkout does (409)."""
    _, _, p, cust = world
    assert add(client, cust, p["salt"].id, 1).status_code == 200


@pytest.mark.parametrize("pid", [0, -5, 999999, 2**31 - 1])
def test_cart_add_unknown_product_404(client, world, pid):
    _, _, _, cust = world
    r = add(client, cust, pid, 1)
    assert r.status_code == 404 and envelope(r)["code"] == "NOT_FOUND"


@pytest.mark.parametrize("pid", [2**31, 2**63 - 1])
def test_cart_add_id_beyond_int4_is_clean_error(client, world, pid):
    """Ids are int4: a bigger number can never exist. 422 (or 404), never a 500."""
    _, _, _, cust = world
    r = add(client, cust, pid, 1)
    assert r.status_code in (404, 422)
    envelope(r)


def test_cart_add_product_id_beyond_bigint_is_clean(client, world):
    _, _, _, cust = world
    r = add(client, cust, 2**70, 1)
    assert r.status_code in (404, 422)
    envelope(r)


@pytest.mark.parametrize("qty", [0, -1, 51, 2.5, "x", None])
def test_cart_patch_bad_qty(client, world, qty):
    _, _, p, cust = world
    item_id = add(client, cust, p["atta"].id, 2).json()["items"][0]["id"]
    r = client.patch(f"{API}/cart/items/{item_id}", headers=auth(cust), json={"qty": qty})
    assert r.status_code == 422


def test_cart_patch_to_50_ok(client, world):
    _, _, p, cust = world
    item_id = add(client, cust, p["atta"].id, 2).json()["items"][0]["id"]
    r = client.patch(f"{API}/cart/items/{item_id}", headers=auth(cust), json={"qty": 50})
    assert r.status_code == 200 and r.json()["items"][0]["qty"] == 50


def test_other_users_cart_item_patch_and_delete_404(client, db, world):
    _, _, p, cust = world
    other = make_user(db, "o@x.io")
    item_id = add(client, cust, p["atta"].id, 2).json()["items"][0]["id"]
    assert client.patch(f"{API}/cart/items/{item_id}", headers=auth(other),
                        json={"qty": 5}).status_code == 404
    assert client.delete(f"{API}/cart/items/{item_id}", headers=auth(other)).status_code == 404
    cart = client.get(f"{API}/cart", headers=auth(cust)).json()
    assert cart["items"][0]["qty"] == 2


@pytest.mark.parametrize("item_id", ["999999", "0", "-1", str(2**63 - 1)])
def test_unknown_cart_item_404(client, world, item_id):
    _, _, _, cust = world
    ok = (404,) if int(item_id) < 2**31 else (404, 422)
    r = client.patch(f"{API}/cart/items/{item_id}", headers=auth(cust), json={"qty": 1})
    assert r.status_code in ok
    envelope(r)
    r = client.delete(f"{API}/cart/items/{item_id}", headers=auth(cust))
    assert r.status_code in ok
    envelope(r)


def test_non_integer_cart_item_path_is_422(client, world):
    _, _, _, cust = world
    assert client.delete(f"{API}/cart/items/abc", headers=auth(cust)).status_code == 422


def test_delete_cart_item_twice(client, world):
    _, _, p, cust = world
    item_id = add(client, cust, p["atta"].id, 2).json()["items"][0]["id"]
    assert client.delete(f"{API}/cart/items/{item_id}", headers=auth(cust)).status_code == 200
    assert client.delete(f"{API}/cart/items/{item_id}", headers=auth(cust)).status_code == 404


@pytest.mark.parametrize("role", [Role.vendor, Role.admin])
def test_cart_is_customer_only(client, db, world, role):
    _, _, p, _ = world
    u = make_user(db, f"{role.value}2@x.io", role)
    h = auth(u)
    assert client.get(f"{API}/cart", headers=h).status_code == 403
    assert client.post(f"{API}/cart/items", headers=h,
                       json={"product_id": p["atta"].id, "qty": 1}).status_code == 403
    assert client.patch(f"{API}/cart/items/1", headers=h, json={"qty": 1}).status_code == 403
    assert client.delete(f"{API}/cart/items/1", headers=h).status_code == 403
    assert client.post(f"{API}/checkout", headers=h,
                       json={"shipping_address": "12 MG Road, Bengaluru"}).status_code == 403
    assert client.get(f"{API}/orders", headers=h).status_code == 403


def test_cart_anonymous_401(client, world):
    assert client.get(f"{API}/cart").status_code == 401
    assert client.post(f"{API}/cart/items", json={"product_id": 1, "qty": 1}).status_code == 401


def test_cart_shows_line_totals_and_counts(client, world):
    _, _, p, cust = world
    add(client, cust, p["atta"].id, 3)
    r = add(client, cust, p["quote"].id, 2).json()
    assert r["items_total"] == "880.00" and r["item_count"] == 5
