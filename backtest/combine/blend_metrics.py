"""Compatibility imports for the shared backtest metric implementation.

New code should import :mod:`metrics_contract` directly.  This module remains so
older scripts using ``from blend_metrics import ...`` do not break.
"""

from __future__ import annotations

import sys
from pathlib import Path

_BACKTEST = Path(__file__).resolve().parent.parent
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

from metrics_contract import (  # noqa: E402,F401
    CALENDAR_DAYS_PER_YEAR,
    TRADING_DAYS,
    downside_deviation,
    json_safe,
    performance_metrics,
    sortino_ratio,
    yearly_returns,
)

__all__ = (
    "CALENDAR_DAYS_PER_YEAR",
    "TRADING_DAYS",
    "downside_deviation",
    "json_safe",
    "performance_metrics",
    "sortino_ratio",
    "yearly_returns",
)
