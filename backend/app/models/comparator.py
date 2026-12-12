"""Comparator tables: platforms, canonical_products, platform_products,
product_prices (append-only snapshots, one row per platform listing per pincode per run),
scrape_runs (audit row per collection run).

"Latest price" is not a table: it is a DISTINCT ON query over product_prices.
"""

import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

Money = Numeric(12, 2)


class ScrapeStatus(str, enum.Enum):
    running = "running"
    ok = "ok"
    partial = "partial"  # some units failed
    blocked = "blocked"  # 403 / challenge: we stopped, by policy
    failed = "failed"
    skipped = "skipped"  # platform disabled or mode not allowed


class Platform(Base):
    __tablename__ = "platforms"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)  # blinkit | zepto | instamart
    name: Mapped[str] = mapped_column(String(60))
    base_url: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(default=True)
    # Comma list of allowed collection modes: seed, fixture, feed, public_html, browser.
    allowed_modes: Mapped[str] = mapped_column(String(100), default="seed,fixture")


class CanonicalProduct(Base):
    """One real-world product ("Tata Salt 1 kg"), that listings on each platform map to."""

    __tablename__ = "canonical_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[str | None] = mapped_column(String(80), index=True)
    quantity_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # in base unit
    quantity_unit: Mapped[str | None] = mapped_column(String(10))  # g | ml | pcs
    category: Mapped[str | None] = mapped_column(String(60))
    image_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    listings: Mapped[list["PlatformProduct"]] = relationship(back_populates="canonical_product")

    __table_args__ = (
        Index("ix_canonical_name_trgm", "name", postgresql_using="gin",
              postgresql_ops={"name": "gin_trgm_ops"}),
    )


class PlatformProduct(Base):
    """A listing as it appears on one platform, and which canonical product it matched."""

    __tablename__ = "platform_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platforms.id"), index=True)
    canonical_product_id: Mapped[int | None] = mapped_column(
        ForeignKey("canonical_products.id", ondelete="SET NULL"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(100))  # platform's own product id
    title: Mapped[str] = mapped_column(String(250))
    brand: Mapped[str | None] = mapped_column(String(80))
    quantity_text: Mapped[str | None] = mapped_column(String(40))
    image_url: Mapped[str | None] = mapped_column(String(500))
    url: Mapped[str | None] = mapped_column(String(500))
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    match_method: Mapped[str | None] = mapped_column(String(20))  # auto | review | new | manual
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    platform: Mapped[Platform] = relationship()
    canonical_product: Mapped[CanonicalProduct | None] = relationship(back_populates="listings")

    __table_args__ = (UniqueConstraint("platform_id", "external_id"),)


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    platform_id: Mapped[int] = mapped_column(ForeignKey("platforms.id"), index=True)
    mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[ScrapeStatus] = mapped_column(
        Enum(ScrapeStatus, name="scrape_status", values_callable=lambda x: [m.value for m in x]),
        default=ScrapeStatus.running,
    )
    units_total: Mapped[int] = mapped_column(Integer, default=0)
    units_failed: Mapped[int] = mapped_column(Integer, default=0)
    items_seen: Mapped[int] = mapped_column(Integer, default=0)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    platform: Mapped[Platform] = relationship()


class ProductPrice(Base):
    """Append-only price snapshot: platform listing x pincode x time."""

    __tablename__ = "product_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    platform_product_id: Mapped[int] = mapped_column(
        ForeignKey("platform_products.id", ondelete="CASCADE")
    )
    scrape_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("scrape_runs.id", ondelete="SET NULL")
    )
    pincode: Mapped[str] = mapped_column(String(6))
    price: Mapped[Decimal] = mapped_column(Money)
    mrp: Mapped[Decimal | None] = mapped_column(Money)
    in_stock: Mapped[bool] = mapped_column(default=True)
    eta_minutes: Mapped[int | None] = mapped_column(Integer)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    platform_product: Mapped[PlatformProduct] = relationship()

    __table_args__ = (
        # B-tree scans backwards, so this also serves "latest first" lookups.
        Index("ix_prices_latest", "platform_product_id", "pincode", "scraped_at"),
    )
