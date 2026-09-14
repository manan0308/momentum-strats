#!/usr/bin/env python3
"""Donchian breakout (event mode) as a walk-forward family.

Every other row in this study is a monthly-rebalanced book. This one is not: it
is the engine's event-driven reference strategy — a fresh 20-day high above the
200-day SMA, entered the next session, exited on a stop, a target or a time
limit, with a fixed number of concurrent slots. It is included because a
breakout system is the one strategy shape whose relationship with universe width
is genuinely unknown a priori: more names means more breakouts competing for the
same ten slots, which could mean better selection or just more noise.

    from wf_donchian import DonchianWfParams, SignalCache, run_fold

WHAT IS TUNED, AND WHY THESE THREE AXES
---------------------------------------
``lookback``   the breakout window: how new the high has to be.
``trend_ma``   the regime filter the breakout must clear.
``target_r``   the profit target in units of initial risk — the exit rule.

The first two change *which* signals exist and so are cached together; the third
is pure execution and re-uses the same signal list, which is why it is free to
add. ``stop_lookback`` (10) and ``score_lookback`` (126) are frozen at the
engine's defaults: they are the strategy's definition, not knobs this study has
an opinion about. Slots stay at 10, matching ``outputs/demo_donchian20_pit``, so
a wider universe shows up as more competition for the same capital rather than
as a bigger book.

COST OF THE ADAPTATION
----------------------
``build_donchian_signals`` is vectorised over the whole store and depends only on
the two signal axes, so it runs once per axis pair and is sliced by window by
``run_event_backtest`` itself. That is what makes an event-mode walk-forward
affordable here at all.
"""
from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from builtin_strategies import DonchianParams, build_donchian_signals  # noqa: E402
from data_api import OhlcvStore  # noqa: E402
from engine import EventConfig, run_event_backtest  # noqa: E402

AXES: Final[tuple[str, ...]] = ("lookback", "trend_ma", "target_r")
SLOTS: Final[int] = 10


@dataclass(frozen=True)
class DonchianWfParams:
    """Breakout window, regime filter, and the profit target in R."""

    lookback: int
    trend_ma: int
    target_r: float

    def __post_init__(self) -> None:
        if self.lookback < 2:
            raise ValueError("lookback must be >= 2")
        if self.trend_ma < 2:
            raise ValueError("trend_ma must be >= 2")
        if self.target_r <= 0.0:
            raise ValueError("target_r must be > 0")

    @property
    def signal_key(self) -> tuple[int, int]:
        """The two axes the signal list depends on — the cache key."""
        return (self.lookback, self.trend_ma)

    @property
    def label(self) -> str:
        return f"d{self.lookback}_ma{self.trend_ma}_r{self.target_r:g}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "lookback": int(self.lookback),
            "trend_ma": int(self.trend_ma),
            "target_r": float(self.target_r),
        }


def parse_grid(text: str) -> list[DonchianWfParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [
        DonchianWfParams(lookback=int(lb), trend_ma=int(ma), target_r=float(r))
        for lb, ma, r in itertools.product(
            axes["lookback"], axes["trend_ma"], axes["target_r"]
        )
    ]


class SignalCache:
    """One signal list per ``(lookback, trend_ma)``, built over the whole panel.

    The list is window-independent: ``run_event_backtest`` filters it to the
    fold. Building it once is the whole reason this family is affordable, and it
    is safe because a signal's inputs all end on its own ``signal_date``.
    """

    def __init__(self, store: OhlcvStore, sessions: pd.DatetimeIndex, universe: Any) -> None:
        self._store = store
        self._sessions = sessions
        self._universe = universe
        self._by_key: dict[tuple[int, int], pd.DataFrame] = {}
        self.hits = 0
        self.misses = 0

    def signals(self, params: DonchianWfParams) -> pd.DataFrame:
        key = params.signal_key
        cached = self._by_key.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        built = build_donchian_signals(
            self._store,
            self._sessions,
            self._universe,
            DonchianParams(lookback=params.lookback, trend_ma=params.trend_ma),
        )
        self._by_key[key] = built
        return built

    def signal_counts(self) -> dict[str, int]:
        return {f"d{lb}_ma{ma}": int(len(df)) for (lb, ma), df in self._by_key.items()}


def donchian_runner(cache: SignalCache, store: OhlcvStore, universe: Any, settings: Any):
    """``run(params, start, end) -> nav`` for :func:`wf_family.walk_forward`."""

    def run(params: DonchianWfParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = EventConfig(
            strategy=f"donchian_{params.label}",
            target_r=params.target_r,
            cost_model=settings.cost_model,
            cost_bps=settings.cost_bps,
            capital=settings.capital,
            slippage_bps=settings.slippage_bps,
            max_participation_pct=settings.max_participation_pct,
            impact_coefficient_bps=settings.impact_coefficient_bps,
            impact_cap_bps=settings.impact_cap_bps,
            adv_window=settings.adv_window,
            slots=SLOTS,
        )
        result = run_event_backtest(
            store, cache.signals(params), cfg, start, end,
            universe, getattr(universe, "label", ""),
        )
        return pd.Series(result.nav)

    return run


__all__ = [
    "AXES",
    "SLOTS",
    "DonchianWfParams",
    "SignalCache",
    "donchian_runner",
    "parse_grid",
]
