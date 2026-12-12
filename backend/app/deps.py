"""Auth dependencies: who is calling, and are they allowed?

    current user  -> get_current_user          (401 if no/invalid token)
    role gate     -> require_roles("admin")     (403 if wrong role)
    vendor gate   -> require_approved_vendor    (403 unless vendor is approved)
"""

from collections.abc import Callable

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden
from app.core.security import decode_access_token
from app.db import get_db
from app.models import Role, User, Vendor, VendorStatus

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise AppError(401, "UNAUTHORIZED", "Missing bearer token")
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError as e:
        raise AppError(401, "TOKEN_EXPIRED", "Token expired, please log in again") from e
    except jwt.PyJWTError as e:
        raise AppError(401, "UNAUTHORIZED", "Invalid token") from e
    sub = payload.get("sub")
    user_id = int(sub) if isinstance(sub, str) and sub.isdigit() else None
    # ids are Postgres integer/bigint: anything outside that range cannot be a real user
    user = db.get(User, user_id) if user_id is not None and user_id < 2**63 else None
    if user is None or not user.is_active:
        raise AppError(401, "UNAUTHORIZED", "User not found or disabled")
    return user


def require_roles(*roles: Role | str) -> Callable[..., User]:
    allowed = {Role(r) for r in roles}

    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise forbidden()
        return user

    return _dep


def get_current_vendor(
    user: User = Depends(require_roles(Role.vendor)), db: Session = Depends(get_db)
) -> Vendor:
    """Any vendor account, whatever its approval status (for /vendor/me)."""
    vendor = db.query(Vendor).filter(Vendor.user_id == user.id).one_or_none()
    if vendor is None:
        raise forbidden("No vendor profile for this account")
    return vendor


def require_approved_vendor(vendor: Vendor = Depends(get_current_vendor)) -> Vendor:
    if vendor.status != VendorStatus.approved:
        raise AppError(403, "VENDOR_NOT_APPROVED", f"Vendor account is {vendor.status.value}")
    return vendor
