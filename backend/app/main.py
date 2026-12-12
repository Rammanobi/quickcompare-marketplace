"""FastAPI entry point: `uv run uvicorn app.main:app --reload` (from backend/)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.db import SessionLocal
from app.routers import (
    admin,
    admin_scrape,
    auth,
    cart,
    catalog,
    checkout,
    compare,
    orders,
    vendor,
)

API = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    scheduler = None
    if settings.scheduler_enabled and settings.app_env != "test":
        from app.comparator.scheduler import start_scheduler

        scheduler = start_scheduler()
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="QuickCompare + Marketplace API",
    version="0.1.0",
    description="Quick-commerce price comparison and a multi-vendor marketplace.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
install_error_handlers(app)

app.include_router(auth.router, prefix=f"{API}/auth", tags=["auth"])
app.include_router(catalog.router, prefix=API, tags=["catalog"])
app.include_router(cart.router, prefix=f"{API}/cart", tags=["cart"])
app.include_router(checkout.router, prefix=API, tags=["checkout"])
app.include_router(orders.router, prefix=f"{API}/orders", tags=["orders"])
app.include_router(vendor.router, prefix=f"{API}/vendor", tags=["vendor"])
app.include_router(admin.router, prefix=f"{API}/admin", tags=["admin"])
app.include_router(admin_scrape.router, prefix=f"{API}/admin", tags=["admin"])
app.include_router(compare.router, prefix=f"{API}/compare", tags=["compare"])


@app.get("/healthz", tags=["health"])
def healthz():
    return {"status": "ok"}


@app.get("/readyz", tags=["health"])
def readyz():
    """DB reachable + how fresh the comparator data is (so a dead scheduler is visible)."""
    from app.comparator.freshness import data_freshness

    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "data_freshness": data_freshness(db)}
