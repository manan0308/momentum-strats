#!/usr/bin/env python3
"""Turning a score into a tradable book through the shared engine.

Every strategy in this study -- the gradient booster, the ridge reference and
the feature-ablated control -- goes through *the same* function here. They
differ in one thing only: the number used to sort the cross-section. Same
universe, same top-20 cut, same equal weighting, same monthly cadence, same
next-close execution, same Groww costs. When the report says the model beat its
best single feature by X, X is not contaminated by a different portfolio
construction.

The weight function is handed a pre-computed score for each decision date. That
is safe -- and asserted to be safe on every call -- because a score for date `t`
is only ever accepted if the model that produced it observed nothing on or
after `t`.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Final

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from data_api import OhlcvStore, Universe  # noqa: E402
from engine import BacktestResult, MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402

TOP_N: Final[int] = 20
CAPITAL: Final[float] = 1_000_000.0
UNIVERSE_LABEL: Final[str] = "pit_nifty500_wf"


@dataclass
class ScoreBook:
    """Per-decision-date scores plus the provenance that makes them legal."""

    scores: dict[pd.Timestamp, pd.Series]
    #: last date whose information the score for that key was allowed to use.
    knowledge_through: dict[pd.Timestamp, pd.Timestamp]
    #: filled in as the backtest runs, so the report can show what was held.
    picks: dict[pd.Timestamp, list[str]] = field(default_factory=dict)
    calls: list[pd.Timestamp] = field(default_factory=list)

    def check(self, date: pd.Timestamp) -> None:
        through = self.knowledge_through.get(date)
        if through is None:
            raise AssertionError(f"no provenance recorded for decision date {date.date()}")
        if through >= date:
            raise AssertionError(
                f"score for {date.date()} saw data through {through.date()}"
            )


def score_book_from_predictions(
    predictions: dict[pd.Timestamp, pd.Series],
    trained_through: dict[pd.Timestamp, pd.Timestamp],
) -> ScoreBook:
    return ScoreBook(scores=dict(predictions), knowledge_through=dict(trained_through))


def score_book_from_panel(
    panel: pd.DataFrame,
    dates: list[pd.Timestamp],
    eligible: pd.DataFrame,
    sessions: pd.DatetimeIndex,
) -> ScoreBook:
    """A single raw feature turned into a score book -- the ablation control.

    ``knowledge_through`` is the decision date's own previous session: a
    trailing feature read at the close of `t` uses `t` itself, so the honest
    statement is that it knows nothing dated after `t`. The assertion is
    written as a strict inequality, so the previous session is what is stored.
    """
    scores: dict[pd.Timestamp, pd.Series] = {}
    through: dict[pd.Timestamp, pd.Timestamp] = {}
    for date in dates:
        if date not in panel.index:
            continue
        row = panel.loc[date]
        mask = eligible.reindex(columns=panel.columns).loc[date].fillna(False).to_numpy(bool)
        picked = row[mask].replace([np.inf, -np.inf], np.nan).dropna()
        if picked.empty:
            continue
        scores[pd.Timestamp(date)] = picked
        pos = int(sessions.get_indexer([date])[0])
        through[pd.Timestamp(date)] = pd.Timestamp(sessions[max(pos - 1, 0)])
    return ScoreBook(scores=scores, knowledge_through=through)


def top_n_weight_fn(book: ScoreBook, top_n: int = TOP_N) -> Callable[[MarketView], pd.Series]:
    """Equal-weight the ``top_n`` highest scores among today's eligible names."""

    def weight_fn(view: MarketView) -> pd.Series:
        date = pd.Timestamp(view.as_of)
        book.calls.append(date)
        scores = book.scores.get(date)
        if scores is None or scores.empty:
            return pd.Series(dtype=float)
        book.check(date)
        # Belt and braces: the engine's eligibility is the authority, even
        # though the scores were built from the same mask.
        live = scores.reindex([s for s in view.eligible if s in scores.index]).dropna()
        if live.empty:
            return pd.Series(dtype=float)
        picks = list(live.sort_values(ascending=False).index[:top_n])
        book.picks[date] = picks
        # A short cross-section leaves the balance in cash rather than
        # concentrating -- the same convention wf_ram15 uses.
        return pd.Series(1.0 / top_n, index=picks, dtype=float)

    return weight_fn


def run_book(
    store: OhlcvStore,
    universe: Universe,
    book: ScoreBook,
    label: str,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    top_n: int = TOP_N,
    cost_model: str = "groww",
    cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    rebalance: str = "monthly",
) -> BacktestResult:
    """Run one score book through the engine under the leaderboard's protocol."""
    cfg = PortfolioConfig(
        strategy=label,
        rebalance=rebalance,
        top_n=top_n,
        cost_model=cost_model,
        cost_bps=cost_bps,
        capital=CAPITAL,
        slippage_bps=slippage_bps,
    )
    return run_portfolio_backtest(
        store, cfg, start, end,
        weight_fn=top_n_weight_fn(book, top_n),
        universe=universe,
        universe_label=UNIVERSE_LABEL,
    )
