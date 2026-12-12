"""Test setup: a real Postgres test database (qcommerce_test), schema created once,
all tables truncated before each test. Helpers create users and auth headers.

Run from backend/:  uv run pytest
"""

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://qc:qc@localhost:5433/qcommerce_test"
)
os.environ["APP_ENV"] = "test"
os.environ["SCHEDULER_ENABLED"] = "false"

from decimal import Decimal  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import models  # noqa: E402,F401
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Category,
    Inventory,
    Product,
    Role,
    User,
    Vendor,
    VendorStatus,
)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean():
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def make_user(db, email: str, role: Role = Role.customer, password: str = "Passw0rd!") -> User:
    u = User(email=email, password_hash=hash_password(password), full_name=email.split("@")[0],
             role=role)
    db.add(u)
    db.commit()
    return u


def auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role.value)}"}


def make_vendor(db, email: str, status: VendorStatus = VendorStatus.approved,
                name: str | None = None) -> tuple[User, Vendor]:
    u = make_user(db, email, Role.vendor)
    name = name or email.split("@")[0].title()
    v = Vendor(user_id=u.id, business_name=name, slug=name.lower().replace(" ", "-"), status=status)
    db.add(v)
    db.commit()
    return u, v


def make_category(db, name: str = "Staples", rate: str = "8.00") -> Category:
    c = Category(name=name, slug=name.lower().replace(" ", "-"), commission_rate=Decimal(rate))
    db.add(c)
    db.commit()
    return c


def make_product(db, vendor: Vendor, category: Category, name: str, price: str,
                 mrp: str | None = None, stock: int = 10) -> Product:
    p = Product(vendor_id=vendor.id, category_id=category.id, name=name,
                slug=f"{name.lower().replace(' ', '-')}-{vendor.id}",
                price=Decimal(price), mrp=Decimal(mrp or price))
    db.add(p)
    db.flush()
    db.add(Inventory(product_id=p.id, stock=stock))
    db.commit()
    return p
