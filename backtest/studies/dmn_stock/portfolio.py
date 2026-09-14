#!/usr/bin/env python3
"""Turning a set of weights into a traded book through the shared engine.

Every row in the report -- the network, the three sizing controls and the
``mom_lowvol`` harness check -- goes through this one function. They differ in
the weights they hand over and in nothing else: same panel, same eligibility,
same monthly cadence, same decide-at-close-of-``t`` / execute-at-close-of-``t+1``
rule, same Groww itemised costs plus 5 bps slippage on ₹10 lakh.

That is what makes the headline comparison mean something. When the report says
the network beat (or lost to) equal-weighting by X, X cannot be an artefact of a
different execution assumption, because there is only one.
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
from universe import Candidates, cap_weights  # noqa: E402

CAPITAL: Final[float] = 1_000_000.0
UNIVERSE_LABEL: Final[str] = "pit_nifty500_wf"
WEIGHT_CAP: Final[float] = 0.15
#: The engine validates gross exposure <= 1 + 1e-6; float error in a 30-way
#: softmax can land on the wrong side of that, so books are scaled a hair under.
BUDGET: Final[float] = 1.0 - 1e-9


@dataclass
class WeightBook:
    """Per-decision-date target weights plus the provenance that makes them legal."""

    weights: dict[pd.Timestamp, pd.Series]
    #: last session whose information the weights for that date were allowed to use
    knowledge_through: dict[pd.Timestamp, pd.Timestamp]
    #: last session the *model* that produced them was trained on (NaT for rules)
    trained_through: dict[pd.Timestamp, pd.Timestamp] = field(default_factory=dict)
    held: dict[pd.Timestamp, pd.Series] = field(default_factory=dict)
    calls: list[pd.Timestamp] = field(default_factory=list)

    def check(self, date: pd.Timestamp) -> None:
        through = self.knowledge_through.get(date)
        if through is None:
            raise AssertionError(f"no provenance recorded for decision date {date.date()}")
        if through >= date:
            raise AssertionError(f"weights for {date.date()} saw data through {through.date()}")
        trained = self.trained_through.get(date)
        if trained is not None and trained >= date:
            raise AssertionError(
                f"weights for {date.date()} came from a model trained through "
                f"{pd.Timestamp(trained).date()}"
            )


def book_from_weights(cands: Candidates, weights_by_pos: dict[int, np.ndarray],
                      sessions: pd.DatetimeIndex,
                      trained_through: dict[int, pd.Timestamp] | None = None,
                      cap: float = WEIGHT_CAP, width: int | None = None) -> WeightBook:
    """Candidate-aligned weight vectors -> a symbol-indexed, capped book.

    ``knowledge_through`` is the session before the decision date. A trailing
    feature read at the close of ``t`` knows nothing dated after ``t``, and the
    assertion above is a strict inequality, so the honest statement to record is
    the previous session.

    ``width`` is the book's intended breadth. When the gated pool cannot fill it
    the balance stays in cash at ``1 / width`` per surviving name -- the
    convention ``wf_ram15`` and ``wf_csmom_variants`` both use, and the reason a
    trend gate that empties the pool in a crash is worth anything. Weight
    vectors that already sum to one (a softmax, an inverse-vol book) are scaled
    down to that invested fraction here; equal-weight books arrive with it
    already applied and pass ``width=None``.
    """
    out: dict[pd.Timestamp, pd.Series] = {}
    knowledge: dict[pd.Timestamp, pd.Timestamp] = {}
    trained: dict[pd.Timestamp, pd.Timestamp] = {}
    for pos, raw in weights_by_pos.items():
        mask = cands.mask[pos]
        values = np.asarray(raw, dtype=np.float64)[: len(mask)]
        values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
        # Slots the caller zeroed (an equal-weight book over a wider candidate
        # array) are not holdings, and must not count towards the book's width:
        # keeping them would make every diagnostic that counts names or measures
        # dispersion report the candidate set's width instead of the book's, and
        # would tell the cash rule below that the book is full when it is not.
        live = mask & (values > 1e-9)
        names = [cands.symbols[i] for i in cands.index[pos][live]]
        if not names:
            continue
        date = pd.Timestamp(sessions[pos])
        invested = min(len(names) / width, 1.0) if width else 1.0
        out[date] = pd.Series(cap_weights(values[live], cap) * invested * BUDGET,
                              index=names, dtype=float)
        knowledge[date] = pd.Timestamp(sessions[max(pos - 1, 0)])
        if trained_through is not None and pos in trained_through:
            trained[date] = pd.Timestamp(trained_through[pos])
    return WeightBook(weights=out, knowledge_through=knowledge, trained_through=trained)


def equal_weight_book(cands: Candidates, positions: list[int], sessions: pd.DatetimeIndex,
                      top_n: int | None = None) -> WeightBook:
    """Equal weight over a candidate set, or over its first ``top_n`` names.

    A short cross-section leaves the balance in cash at ``1 / top_n`` per
    survivor rather than concentrating -- the convention ``wf_ram15`` and
    ``wf_csmom_variants`` both use, so the control is comparable to their rows.
    """
    width = top_n or cands.top_k
    weights: dict[int, np.ndarray] = {}
    for pos in positions:
        mask = cands.mask[pos]
        take = np.zeros(cands.top_k, dtype=np.float64)
        chosen = np.flatnonzero(mask)[:width]
        if not len(chosen):
            continue
        take[chosen] = 1.0 / width
        weights[pos] = take
    return book_from_weights(cands, weights, sessions, cap=1.0, width=width)


def inverse_vol_book(cands: Candidates, positions: list[int], sessions: pd.DatetimeIndex,
                     vol: np.ndarray, top_n: int | None = None,
                     cap: float = WEIGHT_CAP) -> WeightBook:
    """1/volatility over the candidate set -- the weighting ``csmom_volscaled`` uses."""
    width = top_n or cands.top_k
    weights: dict[int, np.ndarray] = {}
    for pos in positions:
        mask = cands.mask[pos]
        chosen = np.flatnonzero(mask)[:width]
        if not len(chosen):
            continue
        names = cands.index[pos][chosen]
        inv = 1.0 / np.clip(vol[pos, names], 1e-6, None)
        take = np.zeros(cands.top_k, dtype=np.float64)
        take[chosen] = inv / inv.sum()
        weights[pos] = take
    return book_from_weights(cands, weights, sessions, cap=cap, width=width)


def weight_fn_from_book(book: WeightBook) -> Callable[[MarketView], pd.Series]:
    """The engine callback. Re-checks eligibility even though the book respected it."""

    def weight_fn(view: MarketView) -> pd.Series:
        date = pd.Timestamp(view.as_of)
        book.calls.append(date)
        target = book.weights.get(date)
        if target is None or target.empty:
            return pd.Series(dtype=float)
        book.check(date)
        live = [s for s in target.index if s in set(view.eligible)]
        held = target.reindex(live).dropna()
        if held.empty:
            return pd.Series(dtype=float)
        book.held[date] = held
        return held

    return weight_fn


def run_book(store: OhlcvStore, universe: Universe, book: WeightBook, label: str,
             start: pd.Timestamp | str, end: pd.Timestamp | str,
             cost_model: str = "groww", cost_bps: float = 10.0,
             slippage_bps: float = 5.0, rebalance: str = "monthly") -> BacktestResult:
    """One weight book through the engine under the leaderboard's protocol."""
    cfg = PortfolioConfig(
        strategy=label, rebalance=rebalance, top_n=max(1, int(np.median(
            [len(w) for w in book.weights.values()]) if book.weights else 1)),
        cost_model=cost_model, cost_bps=cost_bps, capital=CAPITAL,
        slippage_bps=slippage_bps, max_weight=1.0,
    )
    return run_portfolio_backtest(
        store, cfg, start, end, weight_fn=weight_fn_from_book(book),
        universe=universe, universe_label=UNIVERSE_LABEL,
    )
