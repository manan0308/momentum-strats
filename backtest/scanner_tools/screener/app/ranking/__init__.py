"""Ranking package: composite score for setup matches."""

from __future__ import annotations

from app.ranking.score import (
    BULLISH_SETUPS,
    SETUP_DESCRIPTIONS,
    composite_score,
    compute_composite_score,
    historical_edge_factor,
    liquidity_filter,
    regime_filter,
)

__all__ = [
    "BULLISH_SETUPS",
    "SETUP_DESCRIPTIONS",
    "composite_score",
    "compute_composite_score",
    "historical_edge_factor",
    "liquidity_filter",
    "regime_filter",
]
