"""Public price comparison endpoints (/api/v1/compare)."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.comparator.freshness import data_freshness
from app.comparator.normalise import Quantity, format_unit_price, parse_quantity, unit_price_per_100
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.db import get_db
from app.models import CanonicalProduct, Platform, PlatformProduct, ProductPrice
from app.schemas.compare import (
    CompareProductOut,
    CompareResult,
    CompareSearchOut,
    HistoryPoint,
    OfferOut,
    PincodesOut,
    PlatformOut,
    PlatformRef,
)

router = APIRouter()
PINCODE = Query(None, pattern=r"^\d{6}$")
TWO = Decimal("0.01")


def _latest_prices(pincode: str):
    """Latest snapshot per platform listing for a pincode (DISTINCT ON)."""
    sub = (
        select(ProductPrice)
        .where(ProductPrice.pincode == pincode)
        .distinct(ProductPrice.platform_product_id)
        .order_by(ProductPrice.platform_product_id, ProductPrice.scraped_at.desc(),
                  ProductPrice.id.desc())
        .subquery()
    )
    return aliased(ProductPrice, sub)


def _build_results(db: Session, products: list[CanonicalProduct], pincode: str,
                   in_stock_only: bool = False, platform_codes: set[str] | None = None
                   ) -> list[tuple[CompareResult, Decimal | None]]:
    """CompareResult per canonical product, plus its lowest unit price (for sorting)."""
    if not products:
        return []
    latest = _latest_prices(pincode)
    stmt = (
        select(latest, PlatformProduct, Platform)
        .join(PlatformProduct, PlatformProduct.id == latest.platform_product_id)
        .join(Platform, Platform.id == PlatformProduct.platform_id)
        .where(PlatformProduct.canonical_product_id.in_([p.id for p in products]),
               Platform.is_active.is_(True))
    )
    if platform_codes:
        stmt = stmt.where(Platform.code.in_(platform_codes))
    if in_stock_only:
        stmt = stmt.where(latest.in_stock.is_(True))

    stale_after = timedelta(minutes=get_settings().price_stale_after_minutes)
    now = datetime.now(UTC)
    grouped: dict[int, list] = defaultdict(list)
    for price, pp, platform in db.execute(stmt).all():
        grouped[pp.canonical_product_id].append((price, pp, platform))

    out = []
    for prod in products:
        rows = grouped.get(prod.id, [])
        if not rows:
            continue
        canon_qty = (Quantity(prod.quantity_value, prod.quantity_unit)
                     if prod.quantity_value is not None and prod.quantity_unit else None)
        rows.sort(key=lambda r: (not r[0].in_stock, r[0].price, r[2].code))
        in_stock_prices = [r[0].price for r in rows if r[0].in_stock]
        lowest = min(in_stock_prices) if in_stock_prices else None
        highest = max(in_stock_prices) if in_stock_prices else None
        savings = (highest - lowest) if lowest is not None else Decimal("0")
        savings_pct = (float((savings / highest * 100).quantize(Decimal("0.1"), ROUND_HALF_UP))
                       if highest else 0.0)
        offers, unit_prices = [], []
        for price, pp, platform in rows:
            qty = parse_quantity(pp.quantity_text) or canon_qty
            if price.in_stock and (u := unit_price_per_100(price.price, qty)) is not None:
                unit_prices.append(u)
            mrp = price.mrp
            discount = (int(((mrp - price.price) / mrp * 100).quantize(Decimal("1"), ROUND_HALF_UP))
                        if mrp and mrp > price.price else 0)
            offers.append(OfferOut(
                platform=PlatformRef(code=platform.code, name=platform.name),
                title=pp.title, price=price.price, mrp=mrp, discount_pct=discount,
                in_stock=price.in_stock, eta_minutes=price.eta_minutes,
                unit_price=format_unit_price(price.price, qty),
                last_updated=price.scraped_at,
                is_stale=(now - price.scraped_at) > stale_after,
                is_lowest=bool(price.in_stock and price.price == lowest),
            ))
        lowest_offer = next((o for o in offers if o.is_lowest), None)
        result = CompareResult(
            canonical_product_id=prod.id, name=prod.name, brand=prod.brand,
            quantity=str(canon_qty) if canon_qty else None, image_url=prod.image_url,
            lowest_price=lowest,
            lowest_platform=lowest_offer.platform.code if lowest_offer else None,
            savings=savings.quantize(TWO), savings_pct=savings_pct, offers=offers,
        )
        out.append((result, min(unit_prices) if unit_prices else None))
    return out


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/platforms", response_model=list[PlatformOut])
def list_platforms(db: Session = Depends(get_db)):
    return [PlatformOut(code=p.code, name=p.name, is_active=p.is_active)
            for p in db.scalars(select(Platform).order_by(Platform.id))]


@router.get("/pincodes", response_model=PincodesOut)
def list_pincodes():
    s = get_settings()
    return PincodesOut(default=s.default_pincode, pincodes=s.tracked_pincode_list)


@router.get("/search", response_model=CompareSearchOut)
def search(
    q: str = Query(..., min_length=2),
    pincode: str | None = PINCODE,
    sort: Literal["price", "unit_price", "savings"] = "price",
    in_stock_only: bool = False,
    platforms: str | None = None,
    db: Session = Depends(get_db),
):
    if len(q.strip()) < 2:  # "  " passes min_length but would match every product
        raise AppError(422, "VALIDATION_ERROR", "Invalid input",
                       [{"field": "q", "message": "String should have at least 2 characters"}])
    pincode = pincode or get_settings().default_pincode
    codes = {c.strip().lower() for c in platforms.split(",") if c.strip()} if platforms else None
    terms = q.lower().split()
    stmt = select(CanonicalProduct)
    for t in terms:
        like = f"%{_escape_like(t)}%"
        stmt = stmt.where(or_(CanonicalProduct.name.ilike(like, escape="\\"),
                              and_(CanonicalProduct.brand.is_not(None),
                                   CanonicalProduct.brand.ilike(like, escape="\\"))))
    products = list(db.scalars(stmt.order_by(CanonicalProduct.name).limit(200)))
    built = _build_results(db, products, pincode, in_stock_only, codes)

    inf = Decimal("1e12")
    if sort == "price":
        built.sort(key=lambda r: (r[0].lowest_price is None, r[0].lowest_price or inf, r[0].name))
    elif sort == "savings":
        built.sort(key=lambda r: (-r[0].savings, r[0].name))
    else:
        built.sort(key=lambda r: (r[1] is None, r[1] or inf, r[0].name))
    return CompareSearchOut(query=q, pincode=pincode, data_freshness=data_freshness(db),
                            results=[r for r, _ in built])


@router.get("/products/{canonical_id}", response_model=CompareProductOut)
def product_detail(canonical_id: int, pincode: str | None = PINCODE,
                   db: Session = Depends(get_db)):
    prod = db.get(CanonicalProduct, canonical_id)
    if prod is None:
        raise not_found("Product")
    pincode = pincode or get_settings().default_pincode
    built = _build_results(db, [prod], pincode)
    if built:
        result = built[0][0]
    else:  # known product, nothing scraped for this pincode
        qty = (Quantity(prod.quantity_value, prod.quantity_unit)
               if prod.quantity_value is not None and prod.quantity_unit else None)
        result = CompareResult(
            canonical_product_id=prod.id, name=prod.name, brand=prod.brand,
            quantity=str(qty) if qty else None, image_url=prod.image_url, lowest_price=None,
            lowest_platform=None, savings=Decimal("0.00"), savings_pct=0.0, offers=[])
    since = datetime.now(UTC) - timedelta(hours=24)
    rows = db.execute(
        select(Platform.code, ProductPrice.price, ProductPrice.scraped_at)
        .join(PlatformProduct, PlatformProduct.id == ProductPrice.platform_product_id)
        .join(Platform, Platform.id == PlatformProduct.platform_id)
        .where(PlatformProduct.canonical_product_id == canonical_id,
               ProductPrice.pincode == pincode, ProductPrice.scraped_at >= since)
        .order_by(ProductPrice.scraped_at, ProductPrice.id)
    ).all()
    history = [HistoryPoint(platform=c, price=p, scraped_at=t) for c, p, t in rows]
    return CompareProductOut(**result.model_dump(), history=history)
