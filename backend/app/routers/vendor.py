from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import AppError, not_found
from app.db import get_db
from app.deps import get_current_vendor, require_approved_vendor
from app.models import (
    Category,
    Inventory,
    Order,
    Product,
    SettlementStatus,
    Vendor,
    VendorOrder,
    VendorOrderStatus,
)
from app.routers.catalog import PRODUCT_OPTS, paginate_products, search_filter, unique_slug
from app.schemas.marketplace import (
    InventoryIn,
    Page,
    ProductCreateIn,
    ProductOut,
    ProductPatchIn,
    StatusIn,
    VendorOrderListOut,
    VendorOut,
    VendorSummaryOut,
    product_out,
    vendor_order_list_out,
    vendor_out,
)
from app.services.orders import change_vendor_order_status

router = APIRouter()
ZERO = Decimal("0")


def _validation(field: str, message: str) -> AppError:
    return AppError(422, "VALIDATION_ERROR", "Invalid input",
                    [{"field": field, "message": message}])


def _own_product(db: Session, vendor: Vendor, product_id: int) -> Product:
    p = db.scalars(
        select(Product)
        .where(Product.id == product_id, Product.vendor_id == vendor.id,
               Product.deleted_at.is_(None))
        .options(*PRODUCT_OPTS)
    ).unique().one_or_none()
    if p is None:
        raise not_found("Product")
    return p


def _check_category(db: Session, category_id: int) -> None:
    if db.get(Category, category_id) is None:
        raise _validation("category_id", "Category does not exist")


@router.get("/me", response_model=VendorOut)
def vendor_me(vendor: Vendor = Depends(get_current_vendor)):
    return vendor_out(vendor)


@router.get("/products", response_model=Page[ProductOut])
def list_products(q: str | None = None, page: int = Query(1, ge=1),
                  page_size: int = Query(20, ge=1, le=100),
                  vendor: Vendor = Depends(require_approved_vendor),
                  db: Session = Depends(get_db)):
    stmt = select(Product).where(Product.vendor_id == vendor.id, Product.deleted_at.is_(None))
    if q and q.strip():
        stmt = stmt.where(search_filter(q))
    return paginate_products(db, stmt.order_by(Product.id.desc()), page, page_size)


@router.post("/products", status_code=201, response_model=ProductOut)
def create_product(body: ProductCreateIn, vendor: Vendor = Depends(require_approved_vendor),
                   db: Session = Depends(get_db)):
    _check_category(db, body.category_id)
    p = Product(
        vendor_id=vendor.id, category_id=body.category_id, name=body.name,
        slug=unique_slug(db, Product, f"{body.name}-{vendor.slug}"),
        description=body.description, brand=body.brand, unit_label=body.unit_label,
        image_url=body.image_url, price=body.price, mrp=body.mrp,
    )
    db.add(p)
    db.flush()
    db.add(Inventory(product_id=p.id, stock=body.stock))
    db.commit()
    return product_out(_own_product(db, vendor, p.id))


@router.patch("/products/{product_id}", response_model=ProductOut)
def patch_product(product_id: int, body: ProductPatchIn,
                  vendor: Vendor = Depends(require_approved_vendor),
                  db: Session = Depends(get_db)):
    p = _own_product(db, vendor, product_id)
    data = body.model_dump(exclude_unset=True)
    for non_null in ("name", "price", "mrp", "category_id", "is_active"):
        if non_null in data and data[non_null] is None:
            raise _validation(non_null, "Cannot be null")
    if "category_id" in data:
        _check_category(db, data["category_id"])
    if data.get("price", p.price) > data.get("mrp", p.mrp):
        raise _validation("price", "price must not exceed mrp")
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    return product_out(_own_product(db, vendor, p.id))


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: int, vendor: Vendor = Depends(require_approved_vendor),
                   db: Session = Depends(get_db)):
    p = _own_product(db, vendor, product_id)
    p.deleted_at = datetime.now(UTC)
    p.is_active = False
    db.commit()
    return Response(status_code=204)


@router.put("/products/{product_id}/inventory", response_model=ProductOut)
def set_inventory(product_id: int, body: InventoryIn,
                  vendor: Vendor = Depends(require_approved_vendor),
                  db: Session = Depends(get_db)):
    p = _own_product(db, vendor, product_id)
    inv = db.scalars(
        select(Inventory).where(Inventory.product_id == p.id).with_for_update()
    ).one_or_none()
    if inv is None:
        inv = Inventory(product_id=p.id, stock=body.stock)
        db.add(inv)
    else:
        inv.stock = body.stock
    db.commit()
    return product_out(_own_product(db, vendor, p.id))


def _own_vendor_order(db: Session, vendor: Vendor, vo_id: int) -> VendorOrder:
    vo = db.scalars(
        select(VendorOrder)
        .where(VendorOrder.id == vo_id, VendorOrder.vendor_id == vendor.id)
        .options(*_VO_OPTS)
    ).unique().one_or_none()
    if vo is None:
        raise not_found("Order")
    return vo


_VO_OPTS = (
    joinedload(VendorOrder.vendor),
    selectinload(VendorOrder.items),
    joinedload(VendorOrder.order).joinedload(Order.user),
)


@router.get("/orders", response_model=Page[VendorOrderListOut])
def list_orders(status: VendorOrderStatus | None = None, page: int = Query(1, ge=1),
                page_size: int = Query(20, ge=1, le=100),
                vendor: Vendor = Depends(require_approved_vendor),
                db: Session = Depends(get_db)):
    where = [VendorOrder.vendor_id == vendor.id]
    if status is not None:
        where.append(VendorOrder.status == status)
    total = db.scalar(select(func.count()).select_from(VendorOrder).where(*where)) or 0
    rows = db.scalars(
        select(VendorOrder).where(*where).options(*_VO_OPTS)
        .order_by(VendorOrder.id.desc()).limit(page_size).offset((page - 1) * page_size)
    ).unique().all()
    return Page[VendorOrderListOut](items=[vendor_order_list_out(v) for v in rows],
                                    total=total, page=page, page_size=page_size)


@router.patch("/orders/{vendor_order_id}/status", response_model=VendorOrderListOut)
def update_order_status(vendor_order_id: int, body: StatusIn,
                        vendor: Vendor = Depends(require_approved_vendor),
                        db: Session = Depends(get_db)):
    vo = _own_vendor_order(db, vendor, vendor_order_id)
    change_vendor_order_status(db, vo, VendorOrderStatus(body.status))
    db.expire_all()
    return vendor_order_list_out(_own_vendor_order(db, vendor, vendor_order_id))


@router.get("/summary", response_model=VendorSummaryOut)
def summary(vendor: Vendor = Depends(require_approved_vendor), db: Session = Depends(get_db)):
    vo = VendorOrder
    live = vo.status != VendorOrderStatus.cancelled
    delivered = vo.status == VendorOrderStatus.delivered

    def total(col, *cond):
        return db.scalar(
            select(func.coalesce(func.sum(col), 0)).where(vo.vendor_id == vendor.id, *cond)
        )

    orders_count = db.scalar(
        select(func.count()).select_from(vo).where(vo.vendor_id == vendor.id, live)
    ) or 0
    products_count = db.scalar(
        select(func.count()).select_from(Product)
        .where(Product.vendor_id == vendor.id, Product.deleted_at.is_(None))
    ) or 0
    low_stock = db.scalar(
        select(func.count()).select_from(Inventory)
        .join(Product, Product.id == Inventory.product_id)
        .where(Product.vendor_id == vendor.id, Product.deleted_at.is_(None),
               Inventory.stock <= Inventory.low_stock_threshold)
    ) or 0
    return VendorSummaryOut(
        gross_sales=total(vo.subtotal, live),
        commission=total(vo.commission_total, live),
        gst_on_commission=total(vo.gst_on_commission, live),
        payout_due=total(vo.payout_amount, delivered,
                         vo.settlement_status == SettlementStatus.unsettled),
        payout_settled=total(vo.payout_amount, delivered,
                             vo.settlement_status == SettlementStatus.settled),
        orders_count=orders_count, products_count=products_count, low_stock_count=low_stock,
    )
