"""Refresh cycle: for each platform, for each pincode x term x page:
policy gate -> rate limit -> fetch -> parse -> normalise -> match -> upsert listing -> append price.

Errors: Blocked opens the circuit and stops that platform (status "blocked"); ParseError saves
the raw payload under backend/var/samples/ and counts the unit as failed; the run continues.
"""

import json
import logging
import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.comparator import policy, seed_data
from app.comparator.adapters.base import (
    Blocked,
    ParseError,
    RawListing,
    SourceAdapter,
    TransientError,
)
from app.comparator.adapters.seed import SeedAdapter
from app.comparator.matcher import match_listing
from app.comparator.normalise import normalise_title
from app.comparator.ratelimit import CircuitBreaker, RateLimiter, circuit_breaker, rate_limiter
from app.core.config import get_settings
from app.db import SessionLocal
from app.models import Platform, PlatformProduct, ProductPrice, ScrapeRun, ScrapeStatus

log = logging.getLogger(__name__)

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "var" / "samples"
_cycle_lock = threading.Lock()
# Cross-process guard: the API's scheduler and the GitHub Actions job may both fire.
# A Postgres advisory lock lets only one cycle run at a time across every process.
_ADVISORY_KEY = 7_401_015


def default_adapters() -> list[SourceAdapter]:
    return [SeedAdapter(code) for code in seed_data.PLATFORMS]


def ensure_platforms(db: Session) -> dict[str, Platform]:
    existing = {p.code: p for p in db.scalars(select(Platform))}
    for code, name in policy.PLATFORM_NAMES.items():
        if code not in existing:
            p = Platform(code=code, name=name, is_active=True,
                         allowed_modes=",".join(policy.POLICY[code]["allowed_modes"]))
            db.add(p)
            existing[code] = p
    db.commit()
    return existing


def _save_sample(samples_dir: Path, code: str, term: str, pincode: str, page: int,
                 payload) -> Path:
    samples_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
    safe = re.sub(r"[^a-z0-9]+", "-", f"{code}-{term}-{pincode}-p{page}".lower())
    path = samples_dir / f"{safe}-{stamp}.txt"
    body = payload if isinstance(payload, str) else json.dumps(payload, default=str, indent=2)
    path.write_text(body or "", encoding="utf-8")
    return path


def _store(db: Session, platform: Platform, run: ScrapeRun, pincode: str,
           listings: list[RawListing]) -> None:
    now = datetime.now(UTC)
    for item in listings:
        pp = db.scalar(select(PlatformProduct).where(
            PlatformProduct.platform_id == platform.id,
            PlatformProduct.external_id == item.external_id))
        if pp is None or pp.match_method is None:
            norm = normalise_title(item.title, item.brand, item.quantity_text)
            result = match_listing(db, norm, item.image_url)
            if pp is None:
                pp = PlatformProduct(platform_id=platform.id, external_id=item.external_id,
                                     title=item.title)
                db.add(pp)
            pp.canonical_product_id = result.canonical.id if result.canonical else None
            pp.match_score = round(result.score, 3)
            pp.match_method = result.method
        pp.title, pp.brand = item.title, item.brand
        pp.quantity_text, pp.image_url, pp.url = item.quantity_text, item.image_url, item.url
        db.flush()
        db.add(ProductPrice(
            platform_product_id=pp.id, scrape_run_id=run.id, pincode=pincode, price=item.price,
            mrp=item.mrp, in_stock=item.in_stock, eta_minutes=item.eta_minutes, scraped_at=now))
    run.items_seen += len(listings)


def _run_platform(db: Session, adapter: SourceAdapter, platform: Platform, pincodes: list[str],
                  terms: list[str], limiter: RateLimiter, breaker: CircuitBreaker,
                  samples_dir: Path) -> ScrapeRun:
    code = adapter.platform_code
    run = ScrapeRun(platform_id=platform.id, mode=adapter.mode, status=ScrapeStatus.running,
                    units_total=0, units_failed=0, items_seen=0)
    db.add(run)
    db.commit()

    skip = None
    if not platform.is_active or not policy.allows(code, adapter.mode):
        skip = f"platform disabled or mode '{adapter.mode}' not allowed by policy"
    elif breaker.is_open(code):
        skip = "circuit open after an earlier block"
    if skip:
        run.status, run.stop_reason = ScrapeStatus.skipped, skip
        run.finished_at = datetime.now(UTC)
        db.commit()
        return run

    pages_cap = policy.max_pages(code)
    blocked = False
    total = failed = 0  # kept locally: a rollback would undo uncommitted changes on `run`

    def record_failure() -> None:
        nonlocal failed
        db.rollback()
        failed += 1
        run.units_total, run.units_failed = total, failed
        db.commit()

    for pincode in pincodes:
        for term in terms:
            page = 1
            while page <= pages_cap:
                total += 1
                try:
                    if adapter.mode in policy.NETWORK_MODES:
                        limiter.acquire(code)
                    raw = adapter.fetch(term, pincode, page)
                    listings = adapter.parse(raw)
                    run.units_total, run.units_failed = total, failed
                    _store(db, platform, run, pincode, listings)
                    db.commit()
                except Blocked as e:
                    db.rollback()
                    breaker.open(code)
                    run.units_total, run.units_failed = total, failed
                    run.status = ScrapeStatus.blocked
                    run.stop_reason = f"blocked: {e}"
                    db.commit()
                    blocked = True
                    break
                except ParseError as e:
                    record_failure()
                    path = _save_sample(samples_dir, code, term, pincode, page, e.payload)
                    log.warning("parse error %s/%s/%s p%s: %s (sample %s)",
                                code, pincode, term, page, e, path)
                    break  # next term
                except TransientError as e:
                    record_failure()
                    log.warning("transient error %s/%s/%s: %s", code, pincode, term, e)
                    break
                except Exception:  # keep the cycle alive; the run records the failure
                    record_failure()
                    log.exception("unexpected error %s/%s/%s p%s", code, pincode, term, page)
                    break
                if not raw.has_next:
                    break
                page += 1
            if blocked:
                break
        if blocked:
            break

    if not blocked:
        if failed == 0:
            run.status = ScrapeStatus.ok
        elif failed >= total:
            run.status = ScrapeStatus.failed
            run.stop_reason = "every unit failed"
        else:
            run.status = ScrapeStatus.partial
            run.stop_reason = f"{failed} of {total} units failed"
    run.finished_at = datetime.now(UTC)
    db.commit()
    return run


def run_refresh_cycle(
    session_factory: Callable[[], Session] = SessionLocal,
    adapters: list[SourceAdapter] | None = None,
    pincodes: list[str] | None = None,
    terms: list[str] | None = None,
    *,
    limiter: RateLimiter | None = None,
    breaker: CircuitBreaker | None = None,
    samples_dir: Path | None = None,
) -> list[int]:
    """One collection pass over every platform. Returns the scrape_run ids."""
    settings = get_settings()
    pincodes = list(pincodes) if pincodes else settings.tracked_pincode_list
    if terms is None:
        terms = list(dict.fromkeys([*settings.tracked_term_list, *seed_data.EXTRA_TERMS]))
    adapters = adapters if adapters is not None else default_adapters()
    limiter, breaker = limiter or rate_limiter, breaker or circuit_breaker
    samples_dir = samples_dir or SAMPLES_DIR

    if not _cycle_lock.acquire(blocking=False):
        log.info("a refresh cycle is already running; skipping")
        return []
    lock_conn = None
    try:
        with session_factory() as probe:
            bind = probe.get_bind()
        if bind.dialect.name == "postgresql":
            lock_conn = bind.connect()
            got = lock_conn.execute(text("select pg_try_advisory_lock(:k)"),
                                    {"k": _ADVISORY_KEY}).scalar()
            if not got:
                log.info("another process is running a refresh cycle; skipping")
                return []
        run_ids: list[int] = []
        with session_factory() as db:
            platforms = ensure_platforms(db)
            for adapter in adapters:
                platform = platforms.get(adapter.platform_code)
                if platform is None:
                    continue
                run = _run_platform(db, adapter, platform, pincodes, terms, limiter, breaker,
                                    samples_dir)
                run_ids.append(run.id)
        return run_ids
    finally:
        if lock_conn is not None:
            try:
                lock_conn.execute(text("select pg_advisory_unlock(:k)"), {"k": _ADVISORY_KEY})
            finally:
                lock_conn.close()
        _cycle_lock.release()
