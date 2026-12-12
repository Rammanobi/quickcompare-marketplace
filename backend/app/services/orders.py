"""Vendor sub-order status transitions and the derived parent order status."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import conflict
from app.models import (
    Inventory,
    Order,
    OrderStatus,
    VendorOrder,
    VendorOrderStatus,
)

S = VendorOrderStatus

ALLOWED: dict[S, set[S]] = {
    S.pending: {S.accepted, S.cancelled},
    S.accepted: {S.shipped, S.cancelled},
    S.shipped: {S.delivered},
    S.delivered: set(),
    S.cancelled: set(),
}


def derive_order_status(statuses: list[S]) -> OrderStatus:
    if statuses and all(s == S.cancelled for s in statuses):
        return OrderStatus.cancelled
    active = [s for s in statuses if s != S.cancelled]
    if active and all(s == S.delivered for s in active):
        return OrderStatus.completed
    if any(s in (S.shipped, S.delivered) for s in statuses):
        return OrderStatus.partially_shipped
    return OrderStatus.placed


def change_vendor_order_status(db: Session, vo: VendorOrder, new: S) -> VendorOrder:
    # Lock the sub-order and re-read its status, so two concurrent updates (e.g. a double
    # "cancel") serialise and the second sees the new status instead of restoring stock twice.
    db.execute(select(VendorOrder.id).where(VendorOrder.id == vo.id).with_for_update())
    db.refresh(vo, ["status"])
    if new not in ALLOWED[vo.status]:
        raise conflict(
            "INVALID_TRANSITION",
            f"Cannot move a sub-order from {vo.status.value} to {new.value}",
            {"from": vo.status.value, "to": new.value,
             "allowed": sorted(s.value for s in ALLOWED[vo.status])},
        )
    if new == S.cancelled:
        _restore_stock(db, vo)
    vo.status = new
    db.flush()
    order = db.get(Order, vo.order_id)
    db.refresh(order, ["vendor_orders"])
    order.status = derive_order_status([v.status for v in order.vendor_orders])
    db.commit()
    return vo


def _restore_stock(db: Session, vo: VendorOrder) -> None:
    qty_by_product: dict[int, int] = {}
    for item in vo.items:
        qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.qty
    if not qty_by_product:
        return
    rows = db.scalars(
        select(Inventory)
        .where(Inventory.product_id.in_(sorted(qty_by_product)))
        .order_by(Inventory.product_id)
        .with_for_update()
    ).all()
    for inv in rows:
        inv.stock += qty_by_product[inv.product_id]
