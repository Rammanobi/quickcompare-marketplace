"""Checkout: cart -> order, in a single transaction.

Locks inventory rows (ordered by product_id, so concurrent checkouts cannot deadlock),
validates availability, decrements stock, splits the order per vendor, takes a mock
payment and books the platform commission.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import AppError, bad_request, conflict
from app.models import (
    Cart,
    CartItem,
    Commission,
    Inventory,
    Order,
    OrderItem,
    Payment,
    PaymentStatus,
    Product,
    User,
    VendorOrder,
    VendorStatus,
)
from app.services.commission import commission_amount, gst_on_commission, resolve_rate


def place_order(db: Session, user: User, shipping_address: str) -> Order:
    try:
        order = _place_order(db, user, shipping_address)
        db.commit()
        return order
    except BaseException:
        db.rollback()
        raise


def _place_order(db: Session, user: User, shipping_address: str) -> Order:
    # Lock the cart row first: two concurrent checkouts of the same cart (a double click)
    # serialise here, and the second one then sees the emptied cart instead of ordering twice.
    db.execute(select(Cart.id).where(Cart.user_id == user.id).with_for_update())
    cart = db.scalars(
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(
            selectinload(Cart.items)
            .joinedload(CartItem.product)
            .options(joinedload(Product.vendor), joinedload(Product.category))
        )
    ).one_or_none()
    if cart is None or not cart.items:
        raise bad_request("CART_EMPTY", "Your cart is empty")

    lines = sorted(cart.items, key=lambda i: i.product_id)
    product_ids = [i.product_id for i in lines]

    # 1. Lock inventory rows in a stable order.
    inventory = {
        inv.product_id: inv
        for inv in db.scalars(
            select(Inventory)
            .where(Inventory.product_id.in_(product_ids))
            .order_by(Inventory.product_id)
            .with_for_update()
        )
    }

    # 2. Validate everything before touching stock.
    for line in lines:
        p = line.product
        if p.deleted_at is not None or not p.is_active or p.vendor.status != VendorStatus.approved:
            raise conflict(
                "PRODUCT_UNAVAILABLE",
                f"{p.name} is no longer available",
                {"product_id": p.id, "name": p.name},
            )
        available = inventory[p.id].stock if p.id in inventory else 0
        if available < line.qty:
            raise AppError(
                409, "OUT_OF_STOCK", f"Only {available} left of {p.name}",
                {"product_id": p.id, "name": p.name, "requested": line.qty,
                 "available": available},
            )

    # 3. Decrement stock, group by vendor.
    by_vendor = defaultdict(list)
    for line in lines:
        inventory[line.product_id].stock -= line.qty
        by_vendor[line.product.vendor_id].append(line)

    grand_total = sum((ln.product.price * ln.qty for ln in lines), Decimal("0"))
    order = Order(user_id=user.id, items_total=grand_total, grand_total=grand_total,
                  shipping_address=shipping_address)
    db.add(order)
    db.flush()

    for vendor_id in sorted(by_vendor):
        vlines = by_vendor[vendor_id]
        vendor = vlines[0].product.vendor
        subtotal = sum((ln.product.price * ln.qty for ln in vlines), Decimal("0"))
        vo = VendorOrder(order_id=order.id, vendor_id=vendor_id, subtotal=subtotal)
        db.add(vo)
        db.flush()

        commission_total = Decimal("0")
        for ln in vlines:
            p = ln.product
            line_total = p.price * ln.qty
            item = OrderItem(order_id=order.id, vendor_order_id=vo.id, product_id=p.id,
                             product_name=p.name, unit_price=p.price, qty=ln.qty,
                             line_total=line_total)
            db.add(item)
            db.flush()
            rate, source = resolve_rate(vendor, p.category)
            amount = commission_amount(line_total, rate)
            commission_total += amount
            db.add(Commission(order_item_id=item.id, vendor_order_id=vo.id, vendor_id=vendor_id,
                              base_amount=line_total, rate_pct=rate, rate_source=source,
                              commission_amount=amount))

        gst = gst_on_commission(commission_total)
        vo.commission_total = commission_total
        vo.gst_on_commission = gst
        vo.payout_amount = subtotal - commission_total - gst

    db.add(Payment(order_id=order.id, provider="mock",
                   provider_ref=f"mock_{uuid.uuid4().hex[:8]}", amount=grand_total,
                   status=PaymentStatus.captured))

    for ln in list(cart.items):
        db.delete(ln)
    db.flush()
    db.refresh(order)
    return order
