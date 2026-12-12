from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import not_found
from app.db import get_db
from app.deps import require_roles
from app.models import Order, Role, User, VendorOrder
from app.schemas.marketplace import OrderOut, Page, order_out

router = APIRouter()

ORDER_OPTS = (
    selectinload(Order.payments),
    selectinload(Order.vendor_orders).options(
        joinedload(VendorOrder.vendor), selectinload(VendorOrder.items)
    ),
    joinedload(Order.user),
)


def get_order(db: Session, order_id: int, user_id: int | None = None) -> Order | None:
    stmt = select(Order).where(Order.id == order_id).options(*ORDER_OPTS)
    if user_id is not None:
        stmt = stmt.where(Order.user_id == user_id)
    return db.scalars(stmt).unique().one_or_none()


@router.get("", response_model=Page[OrderOut])
def list_orders(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                user: User = Depends(require_roles(Role.customer)),
                db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.id))
    rows = db.scalars(
        select(Order).where(Order.user_id == user.id).options(*ORDER_OPTS)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(page_size).offset((page - 1) * page_size)
    ).unique().all()
    return Page[OrderOut](items=[order_out(o) for o in rows], total=total or 0, page=page,
                          page_size=page_size)


@router.get("/{order_id}", response_model=OrderOut)
def read_order(order_id: int, user: User = Depends(require_roles(Role.customer)),
               db: Session = Depends(get_db)):
    order = get_order(db, order_id, user.id)
    if order is None:
        raise not_found("Order")
    return order_out(order)
