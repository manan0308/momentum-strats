"""FastAPI app entrypoint.

Run with: ``uvicorn app.main:app --reload --port 8000``
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import ALLOWED_ORIGINS
from app.db import init_schema

logger = logging.getLogger(__name__)


def _start_scheduler() -> object | None:
    """Delegate to :func:`app.jobs.scheduler.start_scheduler`."""
    try:
        from app.jobs.scheduler import start_scheduler
    except ImportError as exc:
        logger.warning(f"app.jobs.scheduler not importable — skipping: {exc}")
        return None
    try:
        return start_scheduler()
    except Exception as exc:
        logger.error(f"Failed to start scheduler: {exc}")
        return None


_ROUTER_MODULES: tuple[str, ...] = (
    "app.api.screener",
    "app.api.stock",
    "app.api.setups",
    "app.api.universe",
    "app.api.run",
)


def _mount_routers(app: FastAPI) -> None:
    """Stub-import per-feature routers from ``app.api.*`` modules.

    Each module is expected to export ``router`` (an :class:`APIRouter`).
    Modules that don't yet exist (owned by the API agent) are skipped with a
    warning so the backend keeps booting through the data-layer phase.
    """
    import importlib

    for mod_name in _ROUTER_MODULES:
        try:
            mod = importlib.import_module(mod_name)
        except ImportError as exc:
            logger.info(
                f"router module {mod_name} not available yet — skipping ({exc})"
            )
            continue
        router = getattr(mod, "router", None)
        if router is None:
            logger.warning(f"{mod_name} has no `router` attribute — skipping")
            continue
        try:
            app.include_router(router)
            logger.info(f"mounted router from {mod_name}")
        except Exception as exc:
            logger.error(f"failed to mount router from {mod_name}: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup / shutdown hooks."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    logger.info("Starting Nifty 500 screener backend")
    try:
        init_schema()
        logger.info("DuckDB schema initialized")
    except Exception as exc:
        logger.error(f"init_schema failed: {exc}")

    scheduler = _start_scheduler()
    app.state.scheduler = scheduler

    yield

    logger.info("Shutting down Nifty 500 screener backend")
    if scheduler is not None:
        try:
            scheduler.shutdown(wait=False)  # type: ignore[attr-defined]
        except Exception as exc:
            logger.warning(f"Scheduler shutdown error: {exc}")


app = FastAPI(
    title="Nifty 500 Technical Screener",
    version="0.1.0",
    description="Backend for the Nifty 500 technical screener.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


# Mount routers after app + middleware are configured.
_mount_routers(app)
