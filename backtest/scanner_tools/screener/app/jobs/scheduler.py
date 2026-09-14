"""APScheduler bootstrap for the nightly + weekly jobs.

The application calls :func:`start_scheduler` from its FastAPI lifespan hook.
This module is intentionally light: all heavy lifting lives in
``app.jobs.nightly`` and ``app.jobs.weekly``. APScheduler import errors are
swallowed (returning ``None``) so the API still serves even on a barebones
install.
"""

from __future__ import annotations

import logging
from typing import Any

from app.config import (
    IST,
    NIGHTLY_JOB_HOUR,
    NIGHTLY_JOB_MINUTE,
    WEEKLY_JOB_DAY_OF_WEEK,
    WEEKLY_JOB_HOUR,
    WEEKLY_JOB_MINUTE,
)

logger = logging.getLogger(__name__)


def start_scheduler() -> Any | None:
    """Start a :class:`BackgroundScheduler` with the nightly + weekly cron jobs.

    Schedule:
      * Nightly OHLCV + indicators + classifier @ 17:00 IST
      * Weekly base-rates + pullback profile @ Sunday 06:00 IST

    Returns the scheduler instance, or ``None`` if APScheduler / job modules
    cannot be imported (so callers can degrade gracefully).
    """
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError as exc:
        logger.warning(f"APScheduler not installed — skipping scheduler: {exc}")
        return None

    try:
        from app.jobs.nightly import run_pipeline as run_nightly_pipeline
    except ImportError as exc:
        logger.warning(f"app.jobs.nightly not importable — skipping nightly: {exc}")
        run_nightly_pipeline = None  # type: ignore[assignment]

    try:
        from app.jobs.weekly import run_pipeline as run_weekly_pipeline
    except ImportError as exc:
        logger.warning(f"app.jobs.weekly not importable — skipping weekly: {exc}")
        run_weekly_pipeline = None  # type: ignore[assignment]

    if run_nightly_pipeline is None and run_weekly_pipeline is None:
        return None

    scheduler = BackgroundScheduler(timezone=IST)

    if run_nightly_pipeline is not None:
        scheduler.add_job(
            run_nightly_pipeline,
            CronTrigger(
                hour=NIGHTLY_JOB_HOUR,
                minute=NIGHTLY_JOB_MINUTE,
                timezone=IST,
            ),
            id="nightly_update",
            name="Nightly incremental OHLCV + indicators",
            replace_existing=True,
            misfire_grace_time=3600,
        )

    if run_weekly_pipeline is not None:
        scheduler.add_job(
            run_weekly_pipeline,
            CronTrigger(
                day_of_week=WEEKLY_JOB_DAY_OF_WEEK,
                hour=WEEKLY_JOB_HOUR,
                minute=WEEKLY_JOB_MINUTE,
                timezone=IST,
            ),
            id="weekly_base_rates",
            name="Weekly base-rates + pullback profile rebuild",
            replace_existing=True,
            misfire_grace_time=3600 * 6,
        )

    scheduler.start()
    logger.info(
        f"Scheduler started: nightly @ {NIGHTLY_JOB_HOUR:02d}:{NIGHTLY_JOB_MINUTE:02d} IST, "
        f"weekly Sun @ {WEEKLY_JOB_HOUR:02d}:{WEEKLY_JOB_MINUTE:02d} IST"
    )
    return scheduler
