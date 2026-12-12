"""One price-refresh cycle, run from the command line:

    uv run python -m app.jobs.refresh

Used by the GitHub Actions schedule (.github/workflows/refresh-prices.yml) every 15 minutes,
so the deployed demo keeps fresh prices even while the free-tier API is asleep.
Exit code 1 only when every platform failed, so a red run in GitHub means "look at this".
"""

import logging
import sys

from app.comparator.pipeline import run_refresh_cycle
from app.db import SessionLocal
from app.models import ScrapeRun, ScrapeStatus

log = logging.getLogger("refresh")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_ids = run_refresh_cycle(session_factory=SessionLocal)
    with SessionLocal() as db:
        runs = [db.get(ScrapeRun, rid) for rid in run_ids]
    for r in runs:
        log.info("platform_id=%s mode=%s status=%s items=%s failed_units=%s reason=%s",
                 r.platform_id, r.mode, r.status.value, r.items_seen, r.units_failed,
                 r.stop_reason or "-")
    bad = {ScrapeStatus.failed, ScrapeStatus.blocked}
    if runs and all(r.status in bad for r in runs):
        log.error("every platform failed this cycle")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
