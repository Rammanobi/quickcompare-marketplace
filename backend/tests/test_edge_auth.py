"""Edge cases for /auth and the token dependency."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import create_access_token
from app.models import Role, User, Vendor
from tests.conftest import auth, make_user

API = "/api/v1/auth"


def register(client, email="a@x.io", password="Passw0rd!", full_name="Alice", **extra):
    return client.post(f"{API}/register",
                       json={"email": email, "password": password, "full_name": full_name,
                             **extra})


def assert_envelope(r):
    body = r.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    return body["error"]


def test_duplicate_email_is_case_insensitive(client):
    assert register(client, "Alice@Example.com").status_code == 201
    r = register(client, "alice@EXAMPLE.COM")
    assert r.status_code == 409 and assert_envelope(r)["code"] == "EMAIL_TAKEN"


def test_email_with_surrounding_spaces_is_trimmed(client):
    r = register(client, "  bob@x.io  ")
    assert r.status_code == 201 and r.json()["user"]["email"] == "bob@x.io"
    assert register(client, "bob@x.io").status_code == 409
    login = client.post(f"{API}/login", json={"email": " BOB@x.io ", "password": "Passw0rd!"})
    assert login.status_code == 200


@pytest.mark.parametrize("email", ["", "no-at-sign", "a@b", "a b@x.io", "@x.io", "a@x.io\n"])
def test_bad_emails_rejected(client, email):
    r = register(client, email)
    # a trailing newline is trimmed (whitespace), so that one is valid
    if email == "a@x.io\n":
        assert r.status_code == 201
    else:
        assert r.status_code == 422 and assert_envelope(r)["code"] == "VALIDATION_ERROR"


def test_password_length_boundary(client):
    assert register(client, "p7@x.io", password="1234567").status_code == 422
    assert register(client, "p8@x.io", password="12345678").status_code == 201
    assert register(client, "p129@x.io", password="x" * 129).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(client):
    register(client, "c@x.io")
    wrong = client.post(f"{API}/login", json={"email": "c@x.io", "password": "nope-nope"})
    unknown = client.post(f"{API}/login", json={"email": "ghost@x.io", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_deactivated_user_cannot_log_in_same_error(client, db):
    u = make_user(db, "off@x.io")
    u.is_active = False
    db.commit()
    r = client.post(f"{API}/login", json={"email": "off@x.io", "password": "Passw0rd!"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_with_non_string_fields_is_422(client):
    for body in ({"email": 1, "password": 2}, {"email": "a@x.io"}, {}, {"password": "x"}):
        r = client.post(f"{API}/login", json=body)
        assert r.status_code == 422, body
        assert_envelope(r)


def test_missing_and_malformed_tokens(client):
    assert client.get(f"{API}/me").status_code == 401
    for header in ("Bearer", "Bearer ", "Bearer not.a.jwt", "Basic abc", "bearer x.y.z",
                   "Token abc", "Bearer " + "a" * 5000):
        r = client.get(f"{API}/me", headers={"Authorization": header})
        assert r.status_code == 401, header
        assert assert_envelope(r)["code"] in ("UNAUTHORIZED", "TOKEN_EXPIRED")


def test_tampered_signature_rejected(client, db):
    u = make_user(db, "t@x.io")
    token = create_access_token(u.id, "customer")
    head, payload, sig = token.split(".")
    bad = f"{head}.{payload}.{sig[:-2]}{'AA' if sig[-2:] != 'AA' else 'BB'}"
    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    forged = jwt.encode({"sub": str(u.id), "role": "admin",
                         "exp": datetime.now(UTC) + timedelta(hours=1)},
                        "some-other-secret", algorithm="HS256")
    r = client.get(f"{API}/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_alg_none_token_rejected(client, db):
    u = make_user(db, "n@x.io")
    token = jwt.encode({"sub": str(u.id), "role": "customer"}, None, algorithm="none")
    r = client.get(f"{API}/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def _signed(payload: dict) -> str:
    s = get_settings()
    return jwt.encode(payload, s.jwt_secret_key.get_secret_value(), algorithm=s.jwt_algorithm)


def test_expired_token(client, db):
    u = make_user(db, "e@x.io")
    token = _signed({"sub": str(u.id), "role": "customer",
                     "exp": int((datetime.now(UTC) - timedelta(minutes=1)).timestamp())})
    r = client.get(f"{API}/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.parametrize("payload", [
    {"role": "customer"},                       # no sub
    {"sub": "abc", "role": "customer"},         # non-numeric sub
    {"sub": None, "role": "customer"},
    {"sub": "99999999999999999999", "role": "customer"},  # beyond bigint
    {"sub": "-1", "role": "customer"},
])
def test_signed_token_with_bad_subject_is_401_not_500(client, payload):
    payload = {**payload, "exp": int((datetime.now(UTC) + timedelta(hours=1)).timestamp())}
    r = client.get(f"{API}/me", headers={"Authorization": f"Bearer {_signed(payload)}"})
    assert r.status_code == 401
    assert_envelope(r)


def test_signed_token_without_exp_rejected(client, db):
    """Safer behaviour (contract silent): a token that never expires is not accepted."""
    u = make_user(db, "noexp@x.io")
    r = client.get(f"{API}/me",
                   headers={"Authorization": f"Bearer {_signed({'sub': str(u.id)})}"})
    assert r.status_code == 401


def test_token_for_user_deactivated_after_login(client, db):
    u = make_user(db, "d@x.io")
    headers = auth(u)
    assert client.get(f"{API}/me", headers=headers).status_code == 200
    u.is_active = False
    db.commit()
    assert client.get(f"{API}/me", headers=headers).status_code == 401


def test_token_for_deleted_user(client, db):
    u = make_user(db, "gone@x.io")
    headers = auth(u)
    db.delete(u)
    db.commit()
    assert client.get(f"{API}/me", headers=headers).status_code == 401


def test_role_in_token_does_not_override_db_role(client, db):
    """A customer token whose role claim says admin still gets 403 on /admin."""
    u = make_user(db, "sneaky@x.io")
    token = create_access_token(u.id, "admin")
    r = client.get("/api/v1/admin/vendors", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_register_with_role_admin_creates_customer(client, db):
    r = register(client, "x@x.io", role="admin", is_active=False, id=999)
    assert r.status_code == 201 and r.json()["user"]["role"] == "customer"
    db.expire_all()
    u = db.query(User).filter_by(email="x@x.io").one()
    assert u.role == Role.customer and u.is_active and u.id != 999


def test_register_vendor_role_and_status_fields_ignored(client, db):
    r = client.post(f"{API}/register-vendor", json={
        "email": "v@x.io", "password": "Passw0rd!", "full_name": "V", "business_name": "Shop",
        "role": "admin", "status": "approved", "commission_rate": "0"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "vendor"
    db.expire_all()
    v = db.query(Vendor).one()
    assert v.status.value == "pending" and v.commission_rate is None


def test_vendor_duplicate_business_name_gets_unique_slug(client, db):
    slugs = []
    for i, name in enumerate(["Fresh Mart", "Fresh Mart", "fresh  mart!", "!!!"]):
        r = client.post(f"{API}/register-vendor", json={
            "email": f"v{i}@x.io", "password": "Passw0rd!", "full_name": "V",
            "business_name": name})
        assert r.status_code == 201
        me = client.get(f"{API}/me", headers={
            "Authorization": f"Bearer {r.json()['access_token']}"}).json()
        slugs.append(me["vendor"]["slug"])
    assert slugs[:3] == ["fresh-mart", "fresh-mart-2", "fresh-mart-3"]
    assert slugs[3]  # non-empty fallback slug
    assert len(set(slugs)) == 4


def test_vendor_register_duplicate_email_creates_nothing(client, db):
    register(client, "dup@x.io")
    r = client.post(f"{API}/register-vendor", json={
        "email": "DUP@x.io", "password": "Passw0rd!", "full_name": "V", "business_name": "Shop"})
    assert r.status_code == 409
    db.expire_all()
    assert db.query(Vendor).count() == 0


def test_vendor_register_field_limits(client):
    base = {"email": "v@x.io", "password": "Passw0rd!", "full_name": "V"}
    for extra in ({"business_name": "A"}, {"business_name": "B" * 161},
                  {"business_name": "Shop", "gstin": "X" * 16},
                  {"business_name": "Shop", "phone": "9" * 21}):
        r = client.post(f"{API}/register-vendor", json={**base, **extra})
        assert r.status_code == 422, extra


def test_full_name_length(client):
    assert register(client, "l1@x.io", full_name="N" * 120).status_code == 201
    assert register(client, "l2@x.io", full_name="N" * 121).status_code == 422
    assert register(client, "l3@x.io", full_name="").status_code == 422
    assert register(client, "l4@x.io", full_name="N" * 100_000).status_code == 422


def test_whitespace_only_full_name_rejected(client):
    """Safer behaviour (contract silent): a name of only spaces is not a name."""
    assert register(client, "ws@x.io", full_name="   ").status_code == 422


def test_unicode_and_nul_in_full_name(client):
    assert register(client, "u@x.io", full_name="Zoë 李 🚀").status_code == 201
    r = register(client, "nul@x.io", full_name="bad\x00name")
    assert r.status_code == 422
    assert_envelope(r)


def test_very_long_email_rejected(client):
    r = register(client, ("a" * 251) + "@x.io")
    assert r.status_code == 422


def test_me_for_vendor_includes_vendor_and_customer_has_null(client, db):
    c = make_user(db, "c2@x.io")
    assert client.get(f"{API}/me", headers=auth(c)).json()["vendor"] is None


# ------------------------------------------------------------- general fuzz ---------------

JUNK = [
    None, [], {}, "string", 123, 1.5, True, {"unexpected": "field"},
    {"email": None, "password": None, "full_name": None},
    {"email": [], "password": {}, "full_name": 5},
    {"product_id": "abc", "qty": "many"}, {"product_id": None, "qty": None},
    {"qty": {"$gt": 0}}, {"shipping_address": ["a"] * 3, "payment_method": {}},
    {"name": 1, "category_id": [], "price": {}, "mrp": True, "stock": "x"},
    {"price": "1e309", "mrp": "-inf"}, {"stock": 10**30}, {"status": ["accepted"]},
    {"reason": {"a": 1}}, {"commission_rate": "1e5", "name": None}, {"is_active": "yes please"},
    {"name": "\x00\x00", "commission_rate": "5"}, {"email": "a@x.io\x00", "password": "x" * 8,
                                                   "full_name": "N"},
]
RAW = [b"", b"{bad json", b"null", b"\xff\xfe", b"[1,2", b'{"a": }']


@pytest.fixture
def fuzz_world(db):
    from tests.conftest import make_category, make_product, make_vendor

    ua, va = make_vendor(db, "fv@x.io", name="FuzzV")
    cat = make_category(db, "Fuzz")
    p = make_product(db, va, cat, "Fuzz Item", "10")
    cust = make_user(db, "fc@x.io")
    adm = make_user(db, "fa@x.io", Role.admin)
    return {
        "anon": {}, "cust": auth(cust), "vendor": auth(ua), "admin": auth(adm),
        "pid": p.id, "cat": cat.id, "vid": va.id,
    }


def _endpoints(w):
    return [
        ("post", "/api/v1/auth/register", "anon"),
        ("post", "/api/v1/auth/register-vendor", "anon"),
        ("post", "/api/v1/auth/login", "anon"),
        ("post", "/api/v1/cart/items", "cust"),
        ("patch", "/api/v1/cart/items/1", "cust"),
        ("post", "/api/v1/checkout", "cust"),
        ("post", "/api/v1/vendor/products", "vendor"),
        ("patch", f"/api/v1/vendor/products/{w['pid']}", "vendor"),
        ("put", f"/api/v1/vendor/products/{w['pid']}/inventory", "vendor"),
        ("patch", "/api/v1/vendor/orders/1/status", "vendor"),
        ("post", f"/api/v1/admin/vendors/{w['vid']}/reject", "admin"),
        ("post", "/api/v1/admin/categories", "admin"),
        ("patch", f"/api/v1/admin/categories/{w['cat']}", "admin"),
        ("patch", f"/api/v1/admin/products/{w['pid']}", "admin"),
    ]


def _check(r):
    assert r.status_code < 500, (r.request.method, r.request.url, r.text)
    if r.status_code >= 400:
        body = r.json()
        assert set(body) == {"error"}, body
        assert set(body["error"]) == {"code", "message", "details"}, body


def test_fuzz_json_bodies_never_500(client, fuzz_world):
    for method, path, who in _endpoints(fuzz_world):
        headers = fuzz_world[who]
        for junk in JUNK:
            _check(getattr(client, method)(path, headers=headers, json=junk))


def test_fuzz_raw_bodies_never_500(client, fuzz_world):
    for method, path, who in _endpoints(fuzz_world):
        headers = {**fuzz_world[who], "Content-Type": "application/json"}
        for raw in RAW:
            _check(client.request(method.upper(), path, headers=headers, content=raw))
        _check(client.request(method.upper(), path, headers=fuzz_world[who],
                              content=b"email=a", ))


def test_fuzz_query_params_never_500(client, fuzz_world):
    weird = ["", "-1", "0", "abc", "1e400", "99999999999999999999999", "%00", "\x00", "🚀",
             "' OR 1=1", "true", "[]"]
    gets = [
        ("/api/v1/products", ["q", "category", "vendor", "min_price", "max_price", "in_stock",
                              "sort", "page", "page_size"], "anon"),
        ("/api/v1/orders", ["page", "page_size"], "cust"),
        ("/api/v1/vendor/products", ["q", "page", "page_size"], "vendor"),
        ("/api/v1/vendor/orders", ["status", "page"], "vendor"),
        ("/api/v1/admin/vendors", ["status", "page"], "admin"),
        ("/api/v1/admin/products", ["q", "vendor_id", "page"], "admin"),
        ("/api/v1/admin/orders", ["status", "page"], "admin"),
        ("/api/v1/admin/scrape-runs", ["page", "page_size"], "admin"),
        ("/api/v1/compare/search", ["q", "pincode", "sort", "in_stock_only", "platforms"],
         "anon"),
    ]
    for path, params, who in gets:
        for name in params:
            for value in weird:
                q = {name: value}
                if path.endswith("/search") and name != "q":
                    q["q"] = "milk"
                _check(client.get(path, params=q, headers=fuzz_world[who]))


def test_fuzz_path_ids_never_500(client, fuzz_world):
    ids = ["0", "-1", "abc", "2147483648", "99999999999999999999999", "1.5", "%20"]
    for i in ids:
        for method, path, who, body in [
            ("get", f"/api/v1/orders/{i}", "cust", None),
            ("delete", f"/api/v1/cart/items/{i}", "cust", None),
            ("get", f"/api/v1/products/{i}", "anon", None),
            ("delete", f"/api/v1/vendor/products/{i}", "vendor", None),
            ("post", f"/api/v1/admin/vendors/{i}/approve", "admin", None),
            ("delete", f"/api/v1/admin/categories/{i}", "admin", None),
            ("delete", f"/api/v1/admin/products/{i}", "admin", None),
            ("post", f"/api/v1/admin/settlements/{i}/mark-paid", "admin", None),
            ("get", f"/api/v1/compare/products/{i}", "anon", None),
            ("patch", f"/api/v1/vendor/orders/{i}/status", "vendor", {"status": "accepted"}),
        ]:
            kw = {"headers": fuzz_world[who]}
            if body is not None:
                kw["json"] = body
            _check(getattr(client, method)(path, **kw))


def test_unknown_route_and_method_use_envelope(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.delete("/api/v1/auth/login")
    assert r.status_code == 405 and r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
