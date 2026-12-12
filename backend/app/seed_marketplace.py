"""Demo data for the marketplace: users, vendors, categories, products. Idempotent."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Category, Inventory, Product, Role, User, Vendor, VendorStatus
from app.routers.catalog import slugify

CATEGORIES = [("Staples", "8.00"), ("Edible Oils", "6.00"), ("Dairy", "5.00"),
              ("Snacks", "10.00"), ("Beverages", "9.00")]

# (vendor key, category, name, brand, unit, price, mrp, stock)
PRODUCTS = [
    ("fm", "Staples", "Aashirvaad Atta 5kg", "Aashirvaad", "5 kg", "262", "285", 60),
    ("fm", "Staples", "Tata Salt 1kg", "Tata", "1 kg", "27", "28", 100),
    ("fm", "Edible Oils", "Fortune Sunlite Refined Sunflower Oil 1L", "Fortune", "1 L",
     "148", "165", 40),
    ("fm", "Dairy", "Amul Taaza Toned Milk 500ml", "Amul", "500 ml", "33", "34", 80),
    ("fm", "Snacks", "Maggi 2-Minute Noodles 70g", "Maggi", "70 g", "14", "15", 100),
    ("fm", "Beverages", "Tata Tea Gold 250g", "Tata", "250 g", "145", "160", 3),
    ("dn", "Staples", "Aashirvaad Atta 5kg (Value Pack)", "Aashirvaad", "5 kg", "259",
     "285", 30),
    ("dn", "Staples", "Tata Sampann Toor Dal 1kg", "Tata Sampann", "1 kg", "168", "185", 45),
    ("dn", "Edible Oils", "Saffola Gold Oil 1L", "Saffola", "1 L", "189", "205", 25),
    ("dn", "Dairy", "Amul Butter 100g", "Amul", "100 g", "58", "60", 50),
    ("dn", "Snacks", "Parle-G Gold Biscuits 250g", "Parle", "250 g", "30", "32", 70),
    ("dn", "Beverages", "Real Fruit Power Mixed Fruit Juice 1L", "Real", "1 L", "110", "120", 5),
]


def _user(db: Session, email: str, name: str, password: str, role: Role) -> User:
    u = User(email=email, password_hash=hash_password(password), full_name=name, role=role)
    db.add(u)
    db.flush()
    return u


def seed_marketplace(db: Session) -> None:
    if db.scalar(select(User.id).where(User.email == "admin@demo.local")) is not None:
        return

    _user(db, "admin@demo.local", "Admin", "Admin@123", Role.admin)
    _user(db, "customer@demo.local", "Demo Customer", "Customer@123", Role.customer)

    vendors = {}
    for key, email, name, status, rate in [
        ("fm", "freshmart@demo.local", "FreshMart", VendorStatus.approved, None),
        ("dn", "dailyneeds@demo.local", "DailyNeeds", VendorStatus.approved, Decimal("7.00")),
        ("gb", "greenbasket@demo.local", "GreenBasket", VendorStatus.pending, None),
    ]:
        u = _user(db, email, name, "Vendor@123", Role.vendor)
        v = Vendor(user_id=u.id, business_name=name, slug=slugify(name), status=status,
                   commission_rate=rate, phone="9800000000")
        db.add(v)
        db.flush()
        vendors[key] = v

    cats = {}
    for name, rate in CATEGORIES:
        c = Category(name=name, slug=slugify(name), commission_rate=Decimal(rate))
        db.add(c)
        db.flush()
        cats[name] = c

    for vkey, cat, name, brand, unit, price, mrp, stock in PRODUCTS:
        v = vendors[vkey]
        p = Product(vendor_id=v.id, category_id=cats[cat].id, name=name,
                    slug=f"{slugify(name)}-{v.slug}", brand=brand, unit_label=unit,
                    price=Decimal(price), mrp=Decimal(mrp), image_url=None,
                    description=f"{name} from {v.business_name}.")
        db.add(p)
        db.flush()
        db.add(Inventory(product_id=p.id, stock=stock))
    db.commit()
