"""Seed comparator data: one refresh cycle (seed adapters), only if no prices exist yet."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import ProductPrice


def seed_comparator(db: Session) -> None:
    if db.scalar(select(func.count(ProductPrice.id))):
        return
    from app.comparator.pipeline import run_refresh_cycle

    factory = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    run_refresh_cycle(session_factory=factory)
