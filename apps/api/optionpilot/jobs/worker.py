"""Background worker entry point: ``python -m optionpilot.jobs.worker``.

Schedules the idempotent jobs with APScheduler. ``AsyncIOScheduler.start()`` must
run inside a live asyncio event loop, so scheduling happens inside ``_serve()``
which is driven by ``asyncio.run`` and then blocks forever. Distributed locking
(Redis) would guard against duplicate runs across multiple workers in production;
Dramatiq + Redis is the documented scale-out target.
"""

from __future__ import annotations

import asyncio
from datetime import UTC

import structlog

from ..core.providers import get_providers
from ..db.session import get_sessionmaker
from .tasks import (
    check_expirations,
    daily_snapshot,
    evaluate_opportunity_outcomes,
    reconcile_positions,
    scan_opportunities,
)

log = structlog.get_logger()


async def run_once() -> None:
    """Run every job a single time (used when APScheduler is unavailable)."""
    sm = get_sessionmaker()
    providers = get_providers()
    await check_expirations(sm, providers)
    await reconcile_positions(sm, providers)
    await daily_snapshot(sm, providers)
    await scan_opportunities(sm, providers)
    await evaluate_opportunity_outcomes(sm, providers)


async def _serve() -> None:
    """Start the scheduler inside a running loop and block forever."""
    from datetime import datetime, timedelta

    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    sm = get_sessionmaker()
    providers = get_providers()
    settings = providers.settings
    scheduler = AsyncIOScheduler(timezone="UTC")
    # Pass the coroutine functions directly (with args) so APScheduler runs them
    # on the event loop via its AsyncIOExecutor. Wrapping them in a plain lambda
    # would run in a worker thread that has no running loop.
    scheduler.add_job(
        check_expirations, "interval", minutes=15, args=[sm, providers], id="expirations"
    )
    scheduler.add_job(
        reconcile_positions, "interval", minutes=10, args=[sm, providers], id="reconcile"
    )
    scheduler.add_job(
        daily_snapshot, "cron", hour=23, minute=55, args=[sm, providers], id="snapshot"
    )
    jobs = ["expirations", "reconcile", "snapshot"]
    if settings.scan_enabled:
        # Automatic opportunity discovery. First run shortly after startup so
        # the feed populates without waiting a full interval.
        scheduler.add_job(
            scan_opportunities,
            "interval",
            minutes=settings.scan_interval_minutes,
            args=[sm, providers],
            id="scan",
            next_run_time=datetime.now(UTC) + timedelta(seconds=20),
        )
        jobs.append("scan")
    if settings.learning_enabled:
        # Re-price open opportunity outcomes so the learning dataset gets labelled.
        scheduler.add_job(
            evaluate_opportunity_outcomes,
            "interval",
            hours=settings.outcome_eval_interval_hours,
            args=[sm, providers],
            id="outcomes",
            next_run_time=datetime.now(UTC) + timedelta(seconds=40),
        )
        jobs.append("outcomes")
    scheduler.start()  # safe: we are inside asyncio.run()'s running loop
    log.info("worker_started", jobs=jobs)
    await asyncio.Event().wait()  # run until the process is stopped


def main() -> None:
    try:
        import apscheduler.schedulers.asyncio  # noqa: F401
    except ImportError:  # pragma: no cover - optional locally
        log.warning("apscheduler_missing", note="running jobs once; install dev deps")
        asyncio.run(run_once())
        return
    try:
        asyncio.run(_serve())
    except (KeyboardInterrupt, SystemExit):  # pragma: no cover
        log.info("worker_stopped")


if __name__ == "__main__":
    main()
