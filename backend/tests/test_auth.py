from app.models import Role, VendorStatus
from tests.conftest import auth, make_user, make_vendor

API = "/api/v1"


def reg(client, email="Alice@Example.com", pw="secret123"):
    return client.post(f"{API}/auth/register",
                       json={"email": email, "password": pw, "full_name": "Alice"})


def test_register_login_me(client):
    r = reg(client)
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["role"] == "customer"

    r = client.post(f"{API}/auth/login",
                    json={"email": "ALICE@example.com", "password": "secret123"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"
    assert me.json()["vendor"] is None


def test_duplicate_email_and_short_password(client):
    assert reg(client).status_code == 201
    r = reg(client, email="alice@example.com")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "EMAIL_TAKEN"
    r = reg(client, email="bob@example.com", pw="short")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert r.json()["error"]["details"][0]["field"] == "password"


def test_bad_login(client):
    reg(client)
    r = client.post(f"{API}/auth/login",
                    json={"email": "alice@example.com", "password": "nope-nope"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
    r = client.post(f"{API}/auth/login",
                    json={"email": "ghost@example.com", "password": "nope-nope"})
    assert r.status_code == 401


def test_me_requires_token(client):
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHORIZED"
    r = client.get(f"{API}/auth/me", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


def test_register_vendor(client):
    payload = {"email": "shop@example.com", "password": "secret123", "full_name": "Sam",
               "business_name": "Fresh Mart", "phone": "9999999999"}
    r = client.post(f"{API}/auth/register-vendor", json=payload)
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "vendor"
    token = r.json()["access_token"]
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["vendor"]["status"] == "pending"
    assert me["vendor"]["slug"] == "fresh-mart"
    # same business name, different account: slug made unique
    payload["email"] = "shop2@example.com"
    r2 = client.post(f"{API}/auth/register-vendor", json=payload)
    token2 = r2.json()["access_token"]
    me2 = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token2}"}).json()
    assert me2["vendor"]["slug"] == "fresh-mart-2"


def test_role_checks(client, db):
    cust = make_user(db, "c@x.com", Role.customer)
    _, pending = make_vendor(db, "pv@x.com", VendorStatus.pending)
    pu = pending.user
    assert client.get(f"{API}/vendor/me", headers=auth(cust)).status_code == 403
    assert client.get(f"{API}/vendor/products").status_code == 401
    assert client.get(f"{API}/admin/vendors", headers=auth(cust)).status_code == 403
    assert client.get(f"{API}/cart", headers=auth(pu)).status_code == 403
    # pending vendor may read /vendor/me but cannot create products
    assert client.get(f"{API}/vendor/me", headers=auth(pu)).status_code == 200
    r = client.post(f"{API}/vendor/products", headers=auth(pu),
                    json={"name": "Thing", "category_id": 1, "price": "5", "mrp": "5",
                          "stock": 1})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "VENDOR_NOT_APPROVED"
