"""Admin: list scrape runs, trigger a refresh cycle (mounted under /api/v1/admin)."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.comparator.pipeline import run_refresh_cycle
from app.db import get_db
from app.deps import require_roles
from app.models import Platform, ScrapeRun
from app.schemas.compare import ScrapeRunOut, ScrapeRunPage

router = APIRouter()


@router.get("/scrape-runs", response_model=ScrapeRunPage,
            dependencies=[Depends(require_roles("admin"))])
def list_scrape_runs(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                     db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(ScrapeRun.id))) or 0
    rows = db.execute(
        select(ScrapeRun, Platform.code).join(Platform, Platform.id == ScrapeRun.platform_id)
        .order_by(ScrapeRun.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    items = [ScrapeRunOut(
        id=r.id, platform=code, mode=r.mode, status=r.status.value, units_total=r.units_total,
        units_failed=r.units_failed, items_seen=r.items_seen, stop_reason=r.stop_reason,
        started_at=r.started_at, finished_at=r.finished_at) for r, code in rows]
    return ScrapeRunPage(items=items, total=total, page=page, page_size=page_size)


@router.post("/scrape-runs", status_code=202, dependencies=[Depends(require_roles("admin"))])
def trigger_scrape(background: BackgroundTasks):
    background.add_task(run_refresh_cycle)
    return {"started": True}
