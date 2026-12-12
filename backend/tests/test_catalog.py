from datetime import UTC, datetime

from app.models import VendorStatus
from tests.conftest import make_category, make_product, make_vendor

API = "/api/v1"


def setup_catalog(db):
    _, v1 = make_vendor(db, "a@x.com", name="Alpha")
    _, v2 = make_vendor(db, "b@x.com", name="Beta")
    _, vp = make_vendor(db, "p@x.com", VendorStatus.pending, name="Pend")
    staples = make_category(db, "Staples")
    dairy = make_category(db, "Dairy", "5.00")
    atta = make_product(db, v1, staples, "Atta 5kg", "260", "300", stock=10)
    salt = make_product(db, v1, staples, "Salt 1kg", "27", "28", stock=0)
    milk = make_product(db, v2, dairy, "Amul Milk 500ml", "33", "34", stock=5)
    hidden = make_product(db, vp, dairy, "Pending Milk", "30")
    return atta, salt, milk, hidden


def names(r):
    return [i["name"] for i in r.json()["items"]]


def test_list_only_visible(client, db):
    atta, salt, milk, hidden = setup_catalog(db)
    inactive = make_product(db, atta.vendor, atta.category, "Inactive", "10")
    inactive.is_active = False
    gone = make_product(db, atta.vendor, atta.category, "Gone", "10")
    gone.deleted_at = datetime.now(UTC)
    db.commit()
    r = client.get(f"{API}/products")
    body = r.json()
    assert r.status_code == 200
    assert body["total"] == 3 and body["page"] == 1 and body["page_size"] == 20
    assert set(names(r)) == {"Atta 5kg", "Salt 1kg", "Amul Milk 500ml"}
    item = next(i for i in body["items"] if i["name"] == "Atta 5kg")
    assert item["price"] == "260.00" and item["mrp"] == "300.00"
    assert item["discount_pct"] == 13 and item["in_stock"] is True and item["stock"] == 10
    assert client.get(f"{API}/products/{hidden.slug}").status_code == 404
    assert client.get(f"{API}/products/{atta.slug}").json()["vendor"]["slug"] == "alpha"


def test_filters_and_search(client, db):
    setup_catalog(db)
    assert names(client.get(f"{API}/products", params={"q": "milk"})) == ["Amul Milk 500ml"]
    assert names(client.get(f"{API}/products", params={"q": "amul"})) == ["Amul Milk 500ml"]
    assert set(names(client.get(f"{API}/products", params={"category": "staples"}))) == {
        "Atta 5kg", "Salt 1kg"}
    assert set(names(client.get(f"{API}/products", params={"vendor": "beta"}))) == {
        "Amul Milk 500ml"}
    prices = {"min_price": "30", "max_price": "100"}
    assert set(names(client.get(f"{API}/products", params=prices))) == {"Amul Milk 500ml"}
    assert set(names(client.get(f"{API}/products", params={"in_stock": "true"}))) == {
        "Atta 5kg", "Amul Milk 500ml"}
    assert names(client.get(f"{API}/products", params={"in_stock": "false"})) == ["Salt 1kg"]


def test_sort_and_pagination(client, db):
    setup_catalog(db)
    assert names(client.get(f"{API}/products", params={"sort": "price_asc"})) == [
        "Salt 1kg", "Amul Milk 500ml", "Atta 5kg"]
    assert names(client.get(f"{API}/products", params={"sort": "price_desc"}))[0] == "Atta 5kg"
    assert names(client.get(f"{API}/products", params={"sort": "discount"}))[0] == "Atta 5kg"
    assert names(client.get(f"{API}/products", params={"sort": "newest"}))[0] == "Amul Milk 500ml"
    r = client.get(f"{API}/products", params={"page_size": 2, "page": 2, "sort": "price_asc"})
    assert names(r) == ["Atta 5kg"] and r.json()["total"] == 3
    assert client.get(f"{API}/products", params={"page_size": 101}).status_code == 422
    assert client.get(f"{API}/products", params={"sort": "bogus"}).status_code == 422


def test_categories(client, db):
    setup_catalog(db)
    r = client.get(f"{API}/categories")
    assert [c["name"] for c in r.json()] == ["Dairy", "Staples"]
    assert r.json()[0]["commission_rate"] == "5.00"
