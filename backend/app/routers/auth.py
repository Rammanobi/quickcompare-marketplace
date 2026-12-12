from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, conflict
from app.core.security import create_access_token, hash_password, verify_password
from app.db import get_db
from app.deps import get_current_user
from app.models import Role, User, Vendor, VendorStatus
from app.routers.catalog import unique_slug
from app.schemas.marketplace import (
    LoginIn,
    MeOut,
    RegisterIn,
    RegisterVendorIn,
    TokenOut,
    user_out,
    vendor_out,
)

router = APIRouter()


def _token(user: User) -> TokenOut:
    return TokenOut(access_token=create_access_token(user.id, user.role.value),
                    user=user_out(user))


def _ensure_email_free(db: Session, email: str) -> None:
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise conflict("EMAIL_TAKEN", "An account with this email already exists")


@router.post("/register", status_code=201, response_model=TokenOut)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    _ensure_email_free(db, body.email)
    user = User(email=body.email, password_hash=hash_password(body.password),
                full_name=body.full_name, role=Role.customer)
    db.add(user)
    db.commit()
    return _token(user)


@router.post("/register-vendor", status_code=201, response_model=TokenOut)
def register_vendor(body: RegisterVendorIn, db: Session = Depends(get_db)):
    _ensure_email_free(db, body.email)
    user = User(email=body.email, password_hash=hash_password(body.password),
                full_name=body.full_name, role=Role.vendor)
    db.add(user)
    db.flush()
    db.add(Vendor(user_id=user.id, business_name=body.business_name,
                  slug=unique_slug(db, Vendor, body.business_name), phone=body.phone,
                  gstin=body.gstin, status=VendorStatus.pending))
    db.commit()
    return _token(user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    if (user is None or not user.is_active
            or not verify_password(body.password, user.password_hash)):
        raise AppError(401, "INVALID_CREDENTIALS", "Wrong email or password")
    return _token(user)


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(get_current_user)):
    base = user_out(user).model_dump()
    vendor = user.vendor
    return MeOut(**base, vendor=vendor_out(vendor) if vendor else None)
