"""Commission maths. All money is Decimal, rounded half-up to 2 places."""

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import get_settings
from app.models import Category, Vendor

CENT = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def resolve_rate(vendor: Vendor, category: Category) -> tuple[Decimal, str]:
    """Vendor override first, then the category rate, then the platform default."""
    if vendor.commission_rate is not None:
        return Decimal(vendor.commission_rate), "vendor"
    if category.commission_rate is not None:
        return Decimal(category.commission_rate), "category"
    return Decimal(str(get_settings().default_commission_pct)), "default"


def commission_amount(base: Decimal, rate_pct: Decimal) -> Decimal:
    return money(base * rate_pct / Decimal(100))


def gst_on_commission(commission_total: Decimal) -> Decimal:
    """GST on the whole sub-order commission, rounded once (not per line)."""
    pct = Decimal(str(get_settings().gst_on_commission_pct))
    return money(commission_total * pct / Decimal(100))
