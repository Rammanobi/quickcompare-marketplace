from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import require_roles
from app.models import Role, User
from app.routers.orders import get_order
from app.schemas.marketplace import CheckoutIn, OrderOut, order_out
from app.services.checkout import place_order

router = APIRouter()


@router.post("/checkout", status_code=201, response_model=OrderOut)
def checkout(body: CheckoutIn, user: User = Depends(require_roles(Role.customer)),
             db: Session = Depends(get_db)):
    order = place_order(db, user, body.shipping_address)
    db.expire_all()
    return order_out(get_order(db, order.id))
