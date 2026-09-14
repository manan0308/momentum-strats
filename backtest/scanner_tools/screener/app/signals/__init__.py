"""Signals package: per-stock base rates, setup templates, and classifier."""

from __future__ import annotations

from app.signals.setups import (
    ALL_SETUPS,
    SETUP_CATALOG,
    SETUP_NAMES,
    SETUP_REGISTRY,
    SetupContext,
    SetupMatch,
)

__all__ = [
    "ALL_SETUPS",
    "SETUP_CATALOG",
    "SETUP_NAMES",
    "SETUP_REGISTRY",
    "SetupContext",
    "SetupMatch",
]
