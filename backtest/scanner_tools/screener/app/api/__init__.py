"""API routers — exposes a ``routers`` list consumed by ``main.py``."""

from __future__ import annotations

from .run import router as run_router
from .screener import router as screener_router
from .setups import router as setups_router
from .stock import router as stock_router
from .universe import router as universe_router

routers = [
    screener_router,
    stock_router,
    setups_router,
    universe_router,
    run_router,
]

__all__ = [
    "routers",
    "screener_router",
    "stock_router",
    "setups_router",
    "universe_router",
    "run_router",
]
