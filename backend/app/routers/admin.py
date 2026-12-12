from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import conflict, not_found
from app.db import get_db
from app.deps import require_roles
from app.models import (
    Category,
    Order,
    OrderStatus,
    Product,
    Role,
    SettlementStatus,
    Vendor,
    VendorOrder,
    VendorOrderStatus,
    VendorStatus,
)
from app.routers.catalog import PRODUCT_OPTS, paginate_products, search_filter, unique_slug
from app.routers.orders import ORDER_OPTS
from app.schemas.marketplace import (
    AdminOrderOut,
    AdminProductPatchIn,
    CategoryCreateIn,
    CategoryOut,
    CategoryPatchIn,
    MarkPaidOut,
    Page,
    ProductOut,
    RejectIn,
    SettlementOut,
    VendorOut,
    VendorRefName,
    admin_order_out,
    product_out,
    vendor_out,
)

router = APIRouter(dependencies=[Depends(require_roles(Role.admin))])


# ------------------------------------------------------------- vendors ---------------------------


def _vendor(db: Session, vendor_id: int) -> Vendor:
    v = db.get(Vendor, vendor_id)
    if v is None:
        raise not_found("Vendor")
    return v


@router.get("/vendors", response_model=Page[VendorOut])
def list_vendors(status: VendorStatus | None = None, page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    where = [Vendor.status == status] if status else []
    total = db.scalar(select(func.count()).select_from(Vendor).where(*where)) or 0
    rows = db.scalars(select(Vendor).where(*where).order_by(Vendor.id)
                      .limit(page_size).offset((page - 1) * page_size)).all()
    return Page[VendorOut](items=[vendor_out(v) for v in rows], total=total, page=page,
                           page_size=page_size)


@router.post("/vendors/{vendor_id}/approve", response_model=VendorOut)
def approve_vendor(vendor_id: int, db: Session = Depends(get_db)):
    v = _vendor(db, vendor_id)
    v.status = VendorStatus.approved
    v.rejection_reason = None
    v.reviewed_at = datetime.now(UTC)
    db.commit()
    return vendor_out(v)


@router.post("/vendors/{vendor_id}/reject", response_model=VendorOut)
def reject_vendor(vendor_id: int, body: RejectIn, db: Session = Depends(get_db)):
    v = _vendor(db, vendor_id)
    v.status = VendorStatus.rejected
    v.rejection_reason = body.reason
    v.reviewed_at = datetime.now(UTC)
    db.commit()
    return vendor_out(v)


# ---------------------------------------------------------- categories ---------------------------


def _category(db: Session, category_id: int) -> Category:
    c = db.get(Category, category_id)
    if c is None:
        raise not_found("Category")
    return c


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    return db.scalars(select(Category).order_by(Category.name)).all()


def _ensure_category_name_free(db: Session, name: str, exclude_id: int | None = None) -> None:
    stmt = select(Category.id).where(func.lower(Category.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    if db.scalar(stmt) is not None:
        raise conflict("CATEGORY_EXISTS", "A category with this name already exists")


@router.post("/categories", status_code=201, response_model=CategoryOut)
def create_category(body: CategoryCreateIn, db: Session = Depends(get_db)):
    _ensure_category_name_free(db, body.name)
    if body.parent_id is not None:
        _category(db, body.parent_id)
    c = Category(name=body.name, slug=unique_slug(db, Category, body.name),
                 parent_id=body.parent_id, commission_rate=body.commission_rate)
    db.add(c)
    db.commit()
    return c


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def patch_category(category_id: int, body: CategoryPatchIn, db: Session = Depends(get_db)):
    c = _category(db, category_id)
    if body.name is not None:
        _ensure_category_name_free(db, body.name, exclude_id=c.id)
        c.name = body.name
    if body.commission_rate is not None:
        c.commission_rate = body.commission_rate
    db.commit()
    return c


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, db: Session = Depends(get_db)):
    c = _category(db, category_id)
    used = db.scalar(select(func.count()).select_from(Product).where(Product.category_id == c.id))
    if used:
        raise conflict("CATEGORY_IN_USE", "Category still has products",
                       {"product_count": used})
    db.delete(c)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------ products ---------------------------


def _product(db: Session, product_id: int) -> Product:
    p = db.scalars(
        select(Product).where(Product.id == product_id, Product.deleted_at.is_(None))
        .options(*PRODUCT_OPTS)
    ).unique().one_or_none()
    if p is None:
        raise not_found("Product")
    return p


@router.get("/products", response_model=Page[ProductOut])
def list_products(q: str | None = None, vendor_id: int | None = None,
                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                  db: Session = Depends(get_db)):
    stmt = select(Product).where(Product.deleted_at.is_(None))
    if q and q.strip():
        stmt = stmt.where(search_filter(q))
    if vendor_id is not None:
        stmt = stmt.where(Product.vendor_id == vendor_id)
    return paginate_products(db, stmt.order_by(Product.id.desc()), page, page_size)


@router.patch("/products/{product_id}", response_model=ProductOut)
def patch_product(product_id: int, body: AdminProductPatchIn, db: Session = Depends(get_db)):
    p = _product(db, product_id)
    p.is_active = body.is_active
    db.commit()
    return product_out(_product(db, product_id))


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: int, db: Session = Depends(get_db)):
    p = _product(db, product_id)
    p.deleted_at = datetime.now(UTC)
    p.is_active = False
    db.commit()
    return Response(status_code=204)


# -------------------------------------------------------------- orders ---------------------------


@router.get("/orders", response_model=Page[AdminOrderOut])
def list_orders(status: OrderStatus | None = None, page: int = Query(1, ge=1),
                page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    where = [Order.status == status] if status else []
    total = db.scalar(select(func.count()).select_from(Order).where(*where)) or 0
    rows = db.scalars(
        select(Order).where(*where).options(*ORDER_OPTS)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(page_size).offset((page - 1) * page_size)
    ).unique().all()
    return Page[AdminOrderOut](items=[admin_order_out(o) for o in rows], total=total,
                               page=page, page_size=page_size)


# --------------------------------------------------------- settlements ---------------------------


@router.get("/settlements", response_model=list[SettlementOut])
def settlements(db: Session = Depends(get_db)):
    vo = VendorOrder
    delivered = vo.status == VendorOrderStatus.delivered
    unsettled = vo.settlement_status == SettlementStatus.unsettled
    settled = vo.settlement_status == SettlementStatus.settled

    def due(col, extra=None):
        cond = delivered if extra is None else (delivered & extra)
        return func.coalesce(func.sum(col).filter(cond), 0)

    rows = db.execute(
        select(
            Vendor.id, Vendor.business_name,
            func.count().filter(delivered),
            due(vo.subtotal), due(vo.commission_total), due(vo.gst_on_commission),
            due(vo.payout_amount, unsettled), due(vo.payout_amount, settled),
        )
        .join(vo, vo.vendor_id == Vendor.id)
        .group_by(Vendor.id, Vendor.business_name)
        .having(func.count().filter(delivered) > 0)
        .order_by(Vendor.id)
    ).all()
    return [
        SettlementOut(vendor=VendorRefName(id=r[0], business_name=r[1]), orders=r[2],
                      gross_sales=r[3], commission=r[4], gst_on_commission=r[5],
                      payout_due=r[6], payout_settled=r[7])
        for r in rows
    ]


@router.post("/settlements/{vendor_id}/mark-paid", response_model=MarkPaidOut)
def mark_paid(vendor_id: int, db: Session = Depends(get_db)):
    _vendor(db, vendor_id)
    rows = db.scalars(
        select(VendorOrder).where(
            VendorOrder.vendor_id == vendor_id,
            VendorOrder.status == VendorOrderStatus.delivered,
            VendorOrder.settlement_status == SettlementStatus.unsettled,
        ).with_for_update()
    ).all()
    now = datetime.now(UTC)
    amount = Decimal("0")
    for r in rows:
        r.settlement_status = SettlementStatus.settled
        r.settled_at = now
        amount += r.payout_amount
    db.commit()
    return MarkPaidOut(settled_count=len(rows), amount=amount)
