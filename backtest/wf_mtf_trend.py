#!/usr/bin/env python3
"""Multi-timeframe trend alignment (swing method S6) as a portfolio, walked forward.

    python3 wf_mtf_trend.py --out outputs/wf_mtf_trend

WHAT THIS IS A MODEL OF
-----------------------
The S6 "multi-timeframe alignment" rule from the swing-methods study: only trade
a name when the daily, weekly and (optionally) monthly trends all point the same
way. The classic statement is Stan Weinstein's stage-2 filter dressed in three
timeframes:

    daily     close > SMA50 > SMA200        (short trend above long, both rising
                                             in the ordering sense)
    weekly    weekly close > 30-week SMA    (Weinstein's stage-2 line)
    monthly   monthly close > 10-month SMA  (optional; ``require_monthly_up``)

The swing study evaluated this as a per-name entry/exit signal. Here it is
turned into a *portfolio*: at each monthly rebalance, take the names that
qualify, rank them by 126-session total return, hold the top ``top_n`` equal
weight. That makes it directly comparable with every other row on this
leaderboard rather than with a per-trade hit-rate table.

The rank is deliberately the plainest possible momentum — the hypothesis under
test is the *filter*, not the ranker. If three-timeframe alignment is worth
anything, it must show up as a better book than ranking the same universe by the
same 126-day return without the filter, which is what ``wf_momentum_pit`` and
``wf_relative_strength`` already measure.

The two knobs are the book width and whether the monthly leg is enforced. Adding
the monthly leg makes the filter slower and the book smaller; ``False`` lets the
walk-forward reject it.

DELIBERATE CHOICES
------------------
1. **Partial periods count.** At a month-end rebalance the running week and
   month are incomplete, and the resample's final bucket is the price *so far*.
   That is what a live trader sees on the screen, so it is what is used. The
   alternative — waiting for the bucket to close — would delay every signal by
   up to a week and could not be traded on the rebalance date anyway.
2. **A short book holds cash.** When fewer than ``top_n`` names qualify, each
   survivor still gets ``1 / top_n`` and the remainder sits in cash. This is a
   trend filter; it is supposed to cost something in a chop, and concentrating
   into the few survivors would hide exactly that.
3. **Simple moving averages throughout**, matching how the rule is stated in the
   swing literature. ``wf_rotate3``/``wf_ram15`` use EMAs because the strategies
   they model do.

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

TAIL_SESSIONS: Final[int] = 400  # ~19 monthly buckets, ~80 weekly, 400 daily
MIN_SESSIONS: Final[int] = 230  # enough for a 10-month SMA to resolve
FFILL_LIMIT: Final[int] = 5
SMA_FAST: Final[int] = 50
SMA_SLOW: Final[int] = 200
WEEKLY_SMA: Final[int] = 30
MONTHLY_SMA: Final[int] = 10
MOM_LOOKBACK: Final[int] = 126
AXES: Final[tuple[str, ...]] = ("top_n", "require_monthly_up")


@dataclass(frozen=True)
class MtfParams:
    """Book width, and whether the monthly timeframe must agree too."""

    top_n: int
    require_monthly_up: bool

    def __post_init__(self) -> None:
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")

    @property
    def label(self) -> str:
        return f"n{self.top_n}_{'dwm' if self.require_monthly_up else 'dw'}"

    def as_dict(self) -> dict[str, int | bool]:
        return {
            "top_n": int(self.top_n),
            "require_monthly_up": bool(self.require_monthly_up),
        }


def parse_grid(text: str) -> list[MtfParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [
        MtfParams(top_n=int(n), require_monthly_up=wf_family.parse_bool(m))
        for n, m in itertools.product(axes["top_n"], axes["require_monthly_up"])
    ]


# --------------------------------------------------------------------------- #
# the filter
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TrendSection:
    """One date's qualifier masks and the momentum used to rank them."""

    momentum: pd.Series
    qualifies_dw: pd.Series
    qualifies_dwm: pd.Series
    eligible: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.momentum.empty

    def ranked(self, require_monthly_up: bool) -> pd.Series:
        if self.momentum.empty:
            return pd.Series(dtype=float)
        mask = self.qualifies_dwm if require_monthly_up else self.qualifies_dw
        return self.momentum.where(mask).dropna().sort_values(ascending=False)


def _empty_section(eligible: tuple[str, ...]) -> TrendSection:
    blank = pd.Series(dtype=float)
    return TrendSection(blank, pd.Series(dtype=bool), pd.Series(dtype=bool), eligible)


def _last_resampled_above(close: pd.DataFrame, rule: str, window: int) -> pd.Series:
    """Is the latest resampled close above its own ``window``-period SMA?

    The final bucket is the running (incomplete) period, which is what a trader
    sees on the rebalance date.
    """
    bars = close.resample(rule).last().dropna(how="all")
    if len(bars) < window:
        return pd.Series(False, index=close.columns)
    sma = bars.rolling(window, min_periods=window).mean().iloc[-1]
    return ((bars.iloc[-1] > sma) & sma.notna()).fillna(False).astype(bool)


def trend_section(view: MarketView, eligible: tuple[str, ...]) -> TrendSection:
    """Daily/weekly/monthly alignment and 126d momentum, as of ``view.as_of``.

    Every input is a trailing window of the truncated panel, so nothing here can
    see past the rebalance date.
    """
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _empty_section(eligible)

    close = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(close) < MIN_SESSIONS:
        return _empty_section(eligible)

    last = close.iloc[-1]
    sma50 = close.rolling(SMA_FAST, min_periods=SMA_FAST).mean().iloc[-1]
    sma200 = close.rolling(SMA_SLOW, min_periods=SMA_SLOW).mean().iloc[-1]
    daily = ((last > sma50) & (sma50 > sma200) & sma200.notna()).fillna(False).astype(bool)

    weekly = _last_resampled_above(close, "W-FRI", WEEKLY_SMA).reindex(
        close.columns, fill_value=False
    )
    monthly = _last_resampled_above(close, "ME", MONTHLY_SMA).reindex(
        close.columns, fill_value=False
    )

    momentum = (
        (close.iloc[-1] / close.iloc[-1 - MOM_LOOKBACK] - 1.0)
        .replace([np.inf, -np.inf], np.nan)
    )
    qualifies_dw = daily & weekly
    return TrendSection(
        momentum=momentum,
        qualifies_dw=qualifies_dw,
        qualifies_dwm=qualifies_dw & monthly,
        eligible=eligible,
    )


class TrendCache:
    """Memoises the qualifier masks and momentum by date, across combos and folds.

    Nothing cached depends on ``top_n`` or ``require_monthly_up`` — the former is
    applied when slicing the ranking, the latter picks between two precomputed
    masks. The eligibility check makes that fail loudly rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, TrendSection] = {}
        self.hits = 0
        self.misses = 0

    def section(self, view: MarketView) -> TrendSection:
        eligible = tuple(view.eligible)
        cached = self._by_date.get(view.as_of)
        if cached is not None:
            if cached.eligible != eligible:
                raise RuntimeError(
                    f"eligible set changed for {view.as_of.date()} "
                    f"({len(cached.eligible)} -> {len(eligible)}); the cache would lie"
                )
            self.hits += 1
            return cached
        self.misses += 1
        computed = trend_section(view, eligible)
        self._by_date[view.as_of] = computed
        return computed

    def sections(self) -> list[TrendSection]:
        return [s for s in self._by_date.values() if not s.empty]


def mtf_weight_fn(params: MtfParams, cache: TrendCache):
    """Top ``top_n`` qualifiers by 126d momentum; a short book leaves cash."""

    def weight_fn(view: MarketView) -> pd.Series:
        ranked = cache.section(view).ranked(params.require_monthly_up)
        if ranked.empty:
            return pd.Series(dtype=float)
        picks = list(ranked.index[: params.top_n])
        return pd.Series(1.0 / params.top_n, index=picks, dtype=float)

    return weight_fn


def filter_breadth(cache: TrendCache) -> dict[str, float]:
    """How many names each leg admits, and how much the monthly leg adds.

    Worth recording because ``close > SMA200`` spans ~9.5 months, so it very
    nearly implies ``monthly close > 10-month SMA``. If the monthly leg turns out
    never to bind, the ``require_monthly_up`` axis is not a real degree of
    freedom and the run should say so rather than claim a four-point grid.
    """
    sections = cache.sections()
    if not sections:
        return {}
    dw = np.array([int(s.qualifies_dw.sum()) for s in sections])
    dwm = np.array([int(s.qualifies_dwm.sum()) for s in sections])
    removed = dw - dwm
    return {
        "n_dates": int(len(sections)),
        "dw_min": int(dw.min()),
        "dw_median": int(np.median(dw)),
        "dw_max": int(dw.max()),
        "monthly_removes_median": int(np.median(removed)),
        "monthly_removes_max": int(removed.max()),
        "dates_monthly_binds_pct": round(float((removed > 0).mean() * 100.0), 1),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(p, default_grid="top_n=20,40;require_monthly_up=true,false")
    p.set_defaults(min_history_days=MIN_SESSIONS)
    args = p.parse_args()

    combos = parse_grid(args.grid)
    ctx = wf_family.build_context(args)
    cache = TrendCache()

    def run(params: MtfParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"mtf_trend_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=mtf_weight_fn(params, cache),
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
            item.params: mtf_weight_fn(item.params, cache)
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
            strategy="mtf_trend_continuous_walkforward",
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

    summary = wf_family.walk_forward(
        ctx, args,
        strategy="mtf_trend_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "top_n": lambda c: c.top_n,
            "require_monthly_up": lambda c: c.require_monthly_up,
        },
        # Ties break toward the wider book: it is the less concentrated bet.
        tie_break=lambda c: float(c.top_n),
        # Deferred: the cache is empty until the fold loop has run.
        extra_summary=lambda: {"filter_breadth": filter_breadth(cache)},
    )
    breadth = summary["filter_breadth"]
    print(f"names passing daily+weekly: min {breadth['dw_min']} "
          f"median {breadth['dw_median']} max {breadth['dw_max']}")
    print(f"the monthly leg removes {breadth['monthly_removes_median']} names at the median "
          f"({breadth['monthly_removes_max']} at most, "
          f"{breadth['dates_monthly_binds_pct']}% of dates it binds at all)")
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
