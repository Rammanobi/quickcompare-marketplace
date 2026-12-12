"""How fresh is the comparator data? Used by /readyz and the compare responses,
so a stopped scheduler shows up instead of failing silently."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ProductPrice


def data_freshness(db: Session) -> dict:
    last = db.scalar(select(func.max(ProductPrice.scraped_at)))
    stale_after = get_settings().price_stale_after_minutes
    if last is None:
        return {"last_scraped_at": None, "age_minutes": None, "is_stale": True}
    age = (datetime.now(UTC) - last).total_seconds() / 60
    return {"last_scraped_at": last.isoformat(), "age_minutes": round(age, 1),
            "is_stale": age > stale_after}
