from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import bad_request, not_found
from app.db import get_db
from app.deps import require_roles
from app.models import Cart, CartItem, Product, Role, User, Vendor, VendorStatus
from app.schemas.marketplace import CartAddIn, CartOut, CartQtyIn, cart_out

router = APIRouter()
customer = require_roles(Role.customer)


def load_cart(db: Session, user: User) -> Cart:
    cart = db.scalars(
        select(Cart).where(Cart.user_id == user.id).options(
            selectinload(Cart.items).joinedload(CartItem.product).options(
                joinedload(Product.inventory), joinedload(Product.vendor),
                joinedload(Product.category),
            )
        )
    ).one_or_none()
    if cart is None:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.commit()
        db.refresh(cart, ["items"])
    return cart


def _fresh(db: Session, user: User) -> CartOut:
    db.expire_all()
    return cart_out(load_cart(db, user))


@router.get("", response_model=CartOut)
def get_cart(user: User = Depends(customer), db: Session = Depends(get_db)):
    return cart_out(load_cart(db, user))


@router.post("/items", response_model=CartOut)
def add_item(body: CartAddIn, user: User = Depends(customer), db: Session = Depends(get_db)):
    product = db.get(Product, body.product_id)
    vendor = db.get(Vendor, product.vendor_id) if product else None
    if (product is None or product.deleted_at is not None or not product.is_active
            or vendor.status != VendorStatus.approved):
        raise not_found("Product")
    cart = load_cart(db, user)
    existing = next((i for i in cart.items if i.product_id == product.id), None)
    if existing:
        if existing.qty + body.qty > 50:
            raise bad_request("QTY_LIMIT", "You can add at most 50 of one product")
        existing.qty += body.qty
    else:
        db.add(CartItem(cart_id=cart.id, product_id=product.id, qty=body.qty))
    db.commit()
    return _fresh(db, user)


def _own_item(db: Session, user: User, item_id: int) -> CartItem:
    item = db.scalars(
        select(CartItem).join(Cart, Cart.id == CartItem.cart_id)
        .where(CartItem.id == item_id, Cart.user_id == user.id)
    ).one_or_none()
    if item is None:
        raise not_found("Cart item")
    return item


@router.patch("/items/{item_id}", response_model=CartOut)
def update_item(item_id: int, body: CartQtyIn, user: User = Depends(customer),
                db: Session = Depends(get_db)):
    item = _own_item(db, user, item_id)
    item.qty = body.qty
    db.commit()
    return _fresh(db, user)


@router.delete("/items/{item_id}", response_model=CartOut)
def delete_item(item_id: int, user: User = Depends(customer), db: Session = Depends(get_db)):
    db.delete(_own_item(db, user, item_id))
    db.commit()
    return _fresh(db, user)
