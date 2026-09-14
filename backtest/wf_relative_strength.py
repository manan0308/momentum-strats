#!/usr/bin/env python3
"""Cross-sectional relative strength (CSMOM), walked forward on the shared protocol.

    python3 wf_relative_strength.py --out outputs/wf_relative_strength

WHAT THIS IS A MODEL OF
-----------------------
``strategies/columbia/code/sleeves.py::csmom_rank`` — the sleeve that is the
backbone of the columbia live book and, as its own docstring says, conceptually
what the NIFTY500 Momentum 50 index does:

    mom   = close.shift(skip) / close.shift(lookback) - 1     [_mom_12_1]
    book  = top ``top_n`` members by mom, equal weight, monthly rebalance

``skip`` drops the most recent month so the score is not contaminated by
short-term reversal; ``lookback=252, skip=21`` is the classic Jegadeesh-Titman
12-1. The grid tests whether that skip earns its place and whether the
half-year horizon does better than the full year.

HOW THIS DIFFERS FROM ``wf_momentum_pit``
-----------------------------------------
Both rank on a trailing return, so the two families overlap at ``skip=0``. Two
things are genuinely different and they are the point of running this at all:

1. **No positive-return filter.** ``builtin_strategies::momentum_rank_fn`` drops
   every name whose trailing return is negative, which turns the book into cash
   in a broad drawdown. ``csmom_rank`` does not — it holds the top ``top_n``
   whatever the sign, exactly as a long-only momentum *index* must. That makes
   this the honest test of relative strength as such, without a trend gate
   smuggled in.
2. **Wider books.** ``top_n ∈ {25, 50}`` rather than {10, 15, 25}. A 50-name
   book is the size the index sleeve actually trades.

Deliberate simplification: ``csmom_rank`` is fed to columbia's vol-targeting
engine, which scales gross exposure. Here the book is equal-weight and fully
invested, matching every other family on this leaderboard. Vol targeting is a
position-sizing overlay, not part of the selection hypothesis, and adding it
would make this row incomparable with the rest of the table.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership (including delisted names).
"""
from __future__ import annotations

import argparse
import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402

# Longest score needs lookback + skip + 1 bars; the tail is that plus slack so a
# name with a few missing sessions still resolves.
TAIL_SESSIONS: Final[int] = 340
FFILL_LIMIT: Final[int] = 5
AXES: Final[tuple[str, ...]] = ("lookback", "skip_recent", "top_n")


@dataclass(frozen=True)
class CsmomParams:
    """Trailing-return window, reversal skip, and book width."""

    lookback: int
    skip_recent: int
    top_n: int

    def __post_init__(self) -> None:
        if self.lookback < 2:
            raise ValueError("lookback must be >= 2")
        if self.skip_recent < 0:
            raise ValueError("skip_recent must be >= 0")
        if self.skip_recent >= self.lookback:
            raise ValueError("skip_recent must be < lookback, else the window is empty")
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")

    @property
    def horizon(self) -> tuple[int, int]:
        """The two knobs the momentum series depends on — the cache key."""
        return (self.lookback, self.skip_recent)

    @property
    def label(self) -> str:
        return f"lb{self.lookback}_skip{self.skip_recent}_n{self.top_n}"

    def as_dict(self) -> dict[str, int]:
        return {
            "lookback": int(self.lookback),
            "skip_recent": int(self.skip_recent),
            "top_n": int(self.top_n),
        }


def parse_grid(text: str) -> list[CsmomParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [
        CsmomParams(lookback=int(lb), skip_recent=int(sk), top_n=int(n))
        for lb, sk, n in itertools.product(axes["lookback"], axes["skip_recent"], axes["top_n"])
    ]


# --------------------------------------------------------------------------- #
# the score
# --------------------------------------------------------------------------- #
class MomentumCache:
    """Memoises the trailing-return cross-section by (date, horizon).

    The score depends only on prices up to the rebalance date, on that date's
    eligible set, and on ``(lookback, skip_recent)`` — never on ``top_n``, which
    is applied afterwards. The eligibility check makes the assumption fail loudly
    rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, tuple[tuple[str, ...], dict[tuple[int, int], pd.Series]]]
        self._by_date = {}
        self.hits = 0
        self.misses = 0

    def momentum(self, view: MarketView, horizon: tuple[int, int]) -> pd.Series:
        eligible = tuple(view.eligible)
        entry = self._by_date.get(view.as_of)
        if entry is None:
            entry = (eligible, {})
            self._by_date[view.as_of] = entry
        elif entry[0] != eligible:
            raise RuntimeError(
                f"eligible set changed for {view.as_of.date()} "
                f"({len(entry[0])} -> {len(eligible)}); the cache would lie"
            )
        cached = entry[1].get(horizon)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        computed = trailing_return(view, eligible, *horizon)
        entry[1][horizon] = computed
        return computed


def trailing_return(
    view: MarketView, eligible: tuple[str, ...], lookback: int, skip_recent: int
) -> pd.Series:
    """``close[t - skip] / close[t - lookback] - 1`` for the eligible names.

    This is ``sleeves.py::_mom_12_1`` evaluated at ``view.as_of``, so nothing
    here can see past the rebalance date.
    """
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if not names or len(panel) <= lookback:
        return pd.Series(dtype=float)
    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) <= lookback:
        return pd.Series(dtype=float)
    recent = window.iloc[-1 - skip_recent]
    past = window.iloc[-1 - lookback]
    return (recent / past - 1.0).replace([np.inf, -np.inf], np.nan).dropna()


def csmom_weight_fn(params: CsmomParams, cache: MomentumCache):
    """Top ``top_n`` by trailing return, equal weight. Sign of the return is not
    a filter — a book of the least-bad names is what a long-only momentum index
    holds in a bear market, and pretending otherwise would hide the drawdown."""

    def weight_fn(view: MarketView) -> pd.Series:
        scores = cache.momentum(view, params.horizon)
        if scores.empty:
            return pd.Series(dtype=float)
        picks = list(scores.sort_values(ascending=False).index[: params.top_n])
        return pd.Series(1.0 / len(picks), index=picks, dtype=float)

    return weight_fn


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(
        p, default_grid="lookback=126,252;skip_recent=0,21;top_n=25,50"
    )
    p.set_defaults(min_history_days=253)
    args = p.parse_args()

    combos = parse_grid(args.grid)
    ctx = wf_family.build_context(args)
    cache = MomentumCache()

    def run(params: CsmomParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"csmom_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=csmom_weight_fn(params, cache),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Run the locked fold parameters as one uninterrupted OOS portfolio."""
        if not schedule:
            raise ValueError("empty OOS parameter schedule")
        callbacks = {
            item.params: csmom_weight_fn(item.params, cache)
            for item in schedule
        }

        def scheduled_weight_fn(view: MarketView) -> pd.Series:
            item = next(
                (
                    item
                    for item in schedule
                    if item.active_start <= view.as_of <= item.active_end
                ),
                None,
            )
            if item is None:
                raise RuntimeError(
                    f"no locked parameters cover decision date {view.as_of.date()}"
                )
            return callbacks[item.params](view)

        cfg = PortfolioConfig(
            strategy="csmom_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.top_n for item in schedule),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=scheduled_weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    wf_family.walk_forward(
        ctx, args,
        strategy="relative_strength_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "lookback": lambda c: c.lookback,
            "skip_recent": lambda c: c.skip_recent,
            "top_n": lambda c: c.top_n,
        },
        # Ties break toward the wider book: it is the less concentrated bet.
        tie_break=lambda c: float(c.top_n),
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
