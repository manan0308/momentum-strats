"""Indicator package: pure-math primitives + DB-aware pipeline.

Submodules
----------
core               EMA / SMA / RSI / MACD / ATR / ADX / Bollinger / Donchian / 52w extremes
multi_tf           Weekly + monthly resamples and trend alignment
volume_profile     VPVR over 90d, HVN / LVN extraction
anchored_vwap      AVWAP from 52w high, 52w low, 90 days ago
stage_analysis     Weinstein 4-stage classifier on weekly EMA(30)
relative_strength  vs Nifty + sector index, rs_quartile across the universe
volatility_regime  ATR / BB-width percentiles + regime tag
momentum_quality   Acceleration tag from 21d / 63d returns
hurst              R/S analysis Hurst exponent
volume_health      OBV / A/D / CMF(20), volume_trend and confirmation
pivots_fib         Classical pivots + Fibonacci on dominant 90d swing
pipeline           DuckDB orchestrator (only file with DB knowledge)
"""

from __future__ import annotations

from app.indicators import (
    anchored_vwap,
    core,
    hurst,
    momentum_quality,
    multi_tf,
    pivots_fib,
    relative_strength,
    stage_analysis,
    volatility_regime,
    volume_health,
    volume_profile,
)

# `patterns` is owned by another agent and may not be present yet.
try:  # pragma: no cover
    from app.indicators import patterns  # type: ignore[attr-defined]  # noqa: F401
except ImportError:  # pragma: no cover
    patterns = None  # type: ignore[assignment]

__all__ = [
    "anchored_vwap",
    "core",
    "hurst",
    "momentum_quality",
    "multi_tf",
    "patterns",
    "pivots_fib",
    "relative_strength",
    "stage_analysis",
    "volatility_regime",
    "volume_health",
    "volume_profile",
]
