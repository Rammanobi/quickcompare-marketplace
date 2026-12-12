import re
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import not_found
from app.db import get_db
from app.models import Category, Inventory, Product, Vendor, VendorStatus
from app.schemas.marketplace import CategoryOut, Page, ProductOut, product_out

router = APIRouter()

PRODUCT_OPTS = (
    joinedload(Product.inventory),
    joinedload(Product.vendor),
    joinedload(Product.category),
)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "item"


def unique_slug(db: Session, model, text: str) -> str:
    base = slugify(text)
    slug, n = base, 1
    while db.scalar(select(model.id).where(model.slug == slug)) is not None:
        n += 1
        slug = f"{base}-{n}"
    return slug


def like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_filter(q: str):
    pat = f"%{like_escape(q.strip())}%"
    return or_(Product.name.ilike(pat, escape="\\"), Product.brand.ilike(pat, escape="\\"))


def paginate_products(db: Session, stmt: Select, page: int, page_size: int) -> Page[ProductOut]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = db.scalars(
        stmt.options(*PRODUCT_OPTS).limit(page_size).offset((page - 1) * page_size)
    ).unique().all()
    return Page[ProductOut](items=[product_out(p) for p in rows], total=total, page=page,
                            page_size=page_size)


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    return db.scalars(select(Category).order_by(Category.name)).all()


@router.get("/products", response_model=Page[ProductOut])
def list_products(
    q: str | None = None,
    category: str | None = None,
    vendor: str | None = None,
    min_price: Decimal | None = Query(None, ge=0),
    max_price: Decimal | None = Query(None, ge=0),
    in_stock: bool | None = None,
    sort: Literal["relevance", "price_asc", "price_desc", "newest", "discount"] = "relevance",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Product)
        .join(Vendor, Vendor.id == Product.vendor_id)
        .join(Category, Category.id == Product.category_id)
        .outerjoin(Inventory, Inventory.product_id == Product.id)
        .where(Product.is_active.is_(True), Product.deleted_at.is_(None),
               Vendor.status == VendorStatus.approved)
    )
    if q and q.strip():
        stmt = stmt.where(search_filter(q))
    if category:
        stmt = stmt.where(Category.slug == category)
    if vendor:
        stmt = stmt.where(Vendor.slug == vendor)
    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)
    if in_stock is True:
        stmt = stmt.where(Inventory.stock > 0)
    elif in_stock is False:
        stmt = stmt.where(func.coalesce(Inventory.stock, 0) == 0)

    discount = (Product.mrp - Product.price) / Product.mrp
    if sort == "price_asc":
        stmt = stmt.order_by(Product.price.asc(), Product.id)
    elif sort == "price_desc":
        stmt = stmt.order_by(Product.price.desc(), Product.id)
    elif sort == "newest":
        stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc())
    elif sort == "discount":
        stmt = stmt.order_by(discount.desc(), Product.id)
    elif q and q.strip():
        needle = like_escape(q.strip())
        rank = case(
            (Product.name.ilike(f"{needle}%", escape="\\"), 0),
            (Product.name.ilike(f"%{needle}%", escape="\\"), 1),
            else_=2,
        )
        stmt = stmt.order_by(rank, func.length(Product.name), Product.id)
    else:
        stmt = stmt.order_by(Product.id)
    return paginate_products(db, stmt, page, page_size)


@router.get("/products/{slug}", response_model=ProductOut)
def get_product(slug: str, db: Session = Depends(get_db)):
    p = db.scalars(
        select(Product)
        .join(Vendor, Vendor.id == Product.vendor_id)
        .where(Product.slug == slug, Product.is_active.is_(True), Product.deleted_at.is_(None),
               Vendor.status == VendorStatus.approved)
        .options(*PRODUCT_OPTS)
    ).unique().one_or_none()
    if p is None:
        raise not_found("Product")
    return product_out(p)
