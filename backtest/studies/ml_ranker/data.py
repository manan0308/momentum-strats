#!/usr/bin/env python3
"""Price panel and universe for the stock-level ML ranker.

Thin wrapper over the loaders ``wf_ram15.py`` already uses, so this study trades
the *same* panel and the *same* eligibility rule as every walk-forward strategy
on the leaderboard. That is what makes the comparisons in the report honest:
nothing here is allowed to see a wider or cleaner universe than the benchmarks.

    prices    canonical data/db/all_market_adjusted.parquet
    universe  point-in-time Nifty 500 membership AND >= 1 cr median turnover
              over a trailing 63 sessions
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from data_api import OhlcvStore, Universe, UniverseSpec, load_pit_membership  # noqa: E402
from engine import rebalance_dates  # noqa: E402
from studies.ml_ranker.features import WARMUP_SESSIONS  # noqa: E402
from wf_ram15 import load_pit_price_store  # noqa: E402

WARMUP_START: Final[str] = "2012-01-01"
PANEL_START: Final[str] = "2014-01-01"
PANEL_END: Final[str] = "2026-07-24"
MIN_TURNOVER_CR: Final[float] = 1.0
TURNOVER_WINDOW: Final[int] = 63


@dataclass
class Panel:
    """Everything downstream needs, loaded once."""

    store: OhlcvStore
    universe: Universe
    sessions: pd.DatetimeIndex
    coverage: dict[str, int]

    @property
    def close(self) -> pd.DataFrame:
        """Close panel on the trading calendar (raw NaNs kept -- no ffill here)."""
        return self.store.panel("close").reindex(self.store.calendar())

    @property
    def volume(self) -> pd.DataFrame:
        return self.store.panel("volume").reindex(self.store.calendar())

    @property
    def eligible(self) -> pd.DataFrame:
        return self.universe.eligible_panel

    def decision_dates(self, cadence: str, start: str | pd.Timestamp,
                       end: str | pd.Timestamp) -> list[pd.Timestamp]:
        """Last session of each week/month inside ``[start, end]``.

        Uses the engine's own helper so the dates the model is trained and
        scored on are exactly the dates ``run_portfolio_backtest`` will ask the
        weight function about.
        """
        window = self.sessions[(self.sessions >= pd.Timestamp(start))
                               & (self.sessions <= pd.Timestamp(end))]
        return rebalance_dates(window, cadence)


def load_panel(start: str = PANEL_START, end: str = PANEL_END,
               warmup_start: str = WARMUP_START) -> Panel:
    """Load the spliced PIT panel and build the eligibility mask."""
    membership = load_pit_membership()
    store, coverage = load_pit_price_store(membership.symbols, warmup_start, end)
    universe = Universe(
        store,
        UniverseSpec(
            pit_nifty500=True,
            min_turnover_cr=MIN_TURNOVER_CR,
            turnover_window=TURNOVER_WINDOW,
            min_history_days=WARMUP_SESSIONS,
        ),
        membership=membership,
    )
    sessions = store.sessions(start, end)
    return Panel(store=store, universe=universe, sessions=sessions, coverage=coverage)
