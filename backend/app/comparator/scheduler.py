"""APScheduler: run a refresh cycle every SCRAPE_INTERVAL_MINUTES, and once at startup."""

from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler

from app.comparator.pipeline import run_refresh_cycle
from app.core.config import get_settings


def start_scheduler() -> BackgroundScheduler:
    settings = get_settings()
    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        run_refresh_cycle,
        "interval",
        minutes=settings.scrape_interval_minutes,
        next_run_time=datetime.now(UTC),  # also run once right away
        id="refresh_cycle",
        max_instances=1,
        coalesce=True,
        # A late run (machine asleep, process paused) still runs once when it wakes up,
        # instead of being skipped; coalesce=True folds several missed runs into one.
        misfire_grace_time=None,
        replace_existing=True,
    )
    scheduler.start()
    return scheduler
