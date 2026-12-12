"""Response shapes for /compare and /admin/scrape-runs. Money is a string with 2 decimals."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, PlainSerializer

Money = Annotated[Decimal, PlainSerializer(lambda d: f"{d:.2f}", return_type=str,
                                           when_used="json")]


class PlatformOut(BaseModel):
    code: str
    name: str
    is_active: bool


class PincodesOut(BaseModel):
    default: str
    pincodes: list[str]


class PlatformRef(BaseModel):
    code: str
    name: str


class OfferOut(BaseModel):
    platform: PlatformRef
    title: str
    price: Money
    mrp: Money | None
    discount_pct: int
    in_stock: bool
    eta_minutes: int | None
    unit_price: str | None
    last_updated: datetime
    is_stale: bool
    is_lowest: bool


class CompareResult(BaseModel):
    canonical_product_id: int
    name: str
    brand: str | None
    quantity: str | None
    image_url: str | None
    lowest_price: Money | None
    lowest_platform: str | None
    savings: Money
    savings_pct: float
    offers: list[OfferOut]


class DataFreshness(BaseModel):
    last_scraped_at: str | None
    age_minutes: float | None
    is_stale: bool


class CompareSearchOut(BaseModel):
    query: str
    pincode: str
    data_freshness: DataFreshness
    results: list[CompareResult]


class HistoryPoint(BaseModel):
    platform: str
    price: Money
    scraped_at: datetime


class CompareProductOut(CompareResult):
    history: list[HistoryPoint]


class ScrapeRunOut(BaseModel):
    id: int
    platform: str
    mode: str
    status: str
    units_total: int
    units_failed: int
    items_seen: int
    stop_reason: str | None
    started_at: datetime
    finished_at: datetime | None


class ScrapeRunPage(BaseModel):
    items: list[ScrapeRunOut]
    total: int
    page: int
    page_size: int
