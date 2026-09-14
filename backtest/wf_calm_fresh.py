#!/usr/bin/env python3
"""Calm-Momentum with a FRESH top-N book, walked forward on the shared protocol.

    python3 wf_calm_fresh.py --out outputs/wf_calm_fresh

THE QUESTION
------------
``wf_rotate3`` runs the controlled-momentum score behind a keep-winners book
rule: hold on to incumbents that are still ranked well, refill the rest. That
run's headline (18.48% CAGR / 0.97 Sharpe blind) bundles two hypotheses — the
score, and the keep rule — and cannot separate them.

This module removes the keep rule. Same frozen score, but each rebalance simply
buys the current top ``n``, equal weight, with no memory of what was held. The
difference between the two runs is what the keep-winners rule is worth. If this
run matches or beats ``wf_rotate3``, the keep rule is turnover-saving machinery
that earns nothing; if it lags, the rule is real.

The second knob asks whether the score's most restrictive gate leg is load
bearing. The strict gate is

    close > EMA200  AND  126d return >= 0  AND  close >= 0.70 * 52w high

``gate_strict=False`` drops the third leg, letting the book buy names that have
trend and positive momentum but have fallen well off their highs. That leg is
the one that makes this a "calm" rather than a "cheap" momentum book, so it is
the interesting one to test.

WHAT IS FROZEN
--------------
Everything inside the score. It is imported from ``wf_rotate3`` rather than
copied — the same ``_ema`` / ``_wilder`` / ``_rsi`` / ``_weekly_rsi`` /
``_below_pctile`` helpers and the same TAIL/MIN session windows — so the two
families cannot silently drift apart. ``--verify-rotate3`` (on by default)
checks on sampled dates that the strict variant reproduces
``wf_rotate3::rotate3_score`` name-for-name and value-for-value.

One structural note: in ``rotate3_score`` the ``3.0 * gate`` term is added and
then the whole series is filtered by that same gate, so every surviving name
carries exactly +3.0. It is a constant across survivors and therefore cannot
affect the ranking — only *which* names survive. That is why the two gate
variants can share one cached score body.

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
from wf_rotate3 import (  # noqa: E402
    MIN_SESSIONS,
    TAIL_SESSIONS,
    _YEAR,
    _below_pctile,
    _ema,
    _weekly_rsi,
    _wilder,
    rotate3_score,
)

AXES: Final[tuple[str, ...]] = ("n", "gate_strict")
HIGH_FRACTION: Final[float] = 0.70
VERIFY_DATES: Final[int] = 6


@dataclass(frozen=True)
class CalmParams:
    """Book width, and whether the 52-week-high leg of the gate is enforced."""

    n: int
    gate_strict: bool

    def __post_init__(self) -> None:
        if self.n < 1:
            raise ValueError("n must be >= 1")

    @property
    def label(self) -> str:
        return f"n{self.n}_{'strict' if self.gate_strict else 'loose'}"

    def as_dict(self) -> dict[str, int | bool]:
        return {"n": int(self.n), "gate_strict": bool(self.gate_strict)}


def parse_grid(text: str) -> list[CalmParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [
        CalmParams(n=int(n), gate_strict=wf_family.parse_bool(g))
        for n, g in itertools.product(axes["n"], axes["gate_strict"])
    ]


# --------------------------------------------------------------------------- #
# the frozen score, split so both gate variants share one computation
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CalmSection:
    """One date's score body plus the two gate variants over it."""

    body: pd.Series
    gate_strict: pd.Series
    gate_loose: pd.Series
    eligible: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.body.empty

    def ranked(self, strict: bool) -> pd.Series:
        if self.body.empty:
            return pd.Series(dtype=float)
        gate = self.gate_strict if strict else self.gate_loose
        return self.body.where(gate).dropna().sort_values(ascending=False)


def _empty_section(eligible: tuple[str, ...]) -> CalmSection:
    blank = pd.Series(dtype=float)
    return CalmSection(blank, pd.Series(dtype=bool), pd.Series(dtype=bool), eligible)


def calm_section(view: MarketView, eligible: tuple[str, ...]) -> CalmSection:
    """``rotate3_score``'s body and both gates, as of ``view.as_of``.

    Line for line the same arithmetic as ``wf_rotate3::rotate3_score``; the only
    change is that the gate is built twice (with and without the 52-week-high
    leg) and the ``3.0 * gate`` constant is kept in the body for fidelity.
    """
    close_all = view.panel("close")
    if len(close_all) < MIN_SESSIONS:
        return _empty_section(eligible)

    window = slice(-TAIL_SESSIONS, None)
    close = close_all.iloc[window]
    high = view.panel("high").iloc[window]
    low = view.panel("low").iloc[window]
    open_ = view.panel("open").iloc[window]
    volume = view.panel("volume").iloc[window]

    members = pd.Series(False, index=close.columns)
    members.loc[[s for s in eligible if s in members.index]] = True

    ema200 = _ema(close, 200).iloc[-1]
    last = close.iloc[-1]
    ret126 = close.iloc[-1] / close.iloc[-127] - 1.0
    ret63 = close.iloc[-1] / close.iloc[-64] - 1.0
    high252 = close.tail(_YEAR).max()

    resolved = ema200.notna() & ret126.notna() & high252.notna() & members
    gate_loose = (last > ema200) & (ret126 >= 0.0) & resolved
    gate_strict = gate_loose & (last >= HIGH_FRACTION * high252)

    returns = close.ffill().pct_change(fill_method=None)
    vol21 = returns.tail(21).std()

    prev_close = close.shift(1)
    true_range = np.maximum(
        high - low, np.maximum((high - prev_close).abs(), (prev_close - low).abs())
    )
    atr14 = _wilder(true_range, 14).iloc[-1]
    atr_ratio = atr14 / last

    std20 = close.tail(20).std()
    bb_width = (4.0 * std20) / last

    ema20_frame = _ema(close, 20)
    ema20 = ema20_frame.iloc[-1]
    dema_slope = ema20 - ema20_frame.iloc[-21]

    turnover20 = (close * volume).tail(20).mean()
    upper_wick = ((high - np.maximum(open_, close)) / close).tail(5).mean()

    wrsi = _weekly_rsi(close).reindex(close.columns)
    rsi_band = (wrsi >= 50.0) & (wrsi <= 70.0)

    rank126 = ret126.where(members).rank(pct=True)
    rank63 = ret63.where(members).rank(pct=True)

    body = (
        3.0
        + _below_pctile(vol21, members, 0.80)
        + _below_pctile(atr_ratio, members, 0.80)
        + _below_pctile(bb_width, members, 0.80)
        + _below_pctile(dema_slope, members, 0.90)
        + _below_pctile(turnover20, members, 0.80)
        + (upper_wick < 0.02).astype(float)
        + (last <= 1.05 * ema20).astype(float)
        + rsi_band.astype(float)
        + rank126.fillna(0.0)
        + 0.5 * rank63.fillna(0.0)
    )
    return CalmSection(
        body=body,
        gate_strict=gate_strict.fillna(False).astype(bool),
        gate_loose=gate_loose.fillna(False).astype(bool),
        eligible=eligible,
    )


class SectionCache:
    """Memoises the score body and gates by date, across combos and folds.

    Neither the body nor either gate depends on ``n`` or ``gate_strict``; the
    eligibility check makes that assumption fail loudly rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, CalmSection] = {}
        self.hits = 0
        self.misses = 0

    def section(self, view: MarketView) -> CalmSection:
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
        computed = calm_section(view, eligible)
        self._by_date[view.as_of] = computed
        return computed


def calm_fresh_weight_fn(params: CalmParams, cache: SectionCache):
    """Buy the current top ``n``, equal weight. No memory of the previous book.

    A short book leaves the balance in cash rather than concentrating, matching
    ``wf_ram15``'s reading of a trend gate: when few names qualify, the gate is
    supposed to cost something.
    """

    def weight_fn(view: MarketView) -> pd.Series:
        ranked = cache.section(view).ranked(params.gate_strict)
        if ranked.empty:
            return pd.Series(dtype=float)
        picks = list(ranked.index[: params.n])
        return pd.Series(1.0 / params.n, index=picks, dtype=float)

    return weight_fn


# --------------------------------------------------------------------------- #
# fidelity check against the module this score came from
# --------------------------------------------------------------------------- #
def verify_against_rotate3(ctx: wf_family.Context, n_dates: int = VERIFY_DATES) -> None:
    """Assert the strict variant reproduces ``rotate3_score`` on sampled dates."""
    from engine import rebalance_dates

    dates = rebalance_dates(ctx.sessions, "monthly")
    picks = [dates[i] for i in np.linspace(len(dates) // 4, len(dates) - 2, n_dates).astype(int)]
    calendar = ctx.store.calendar()
    panel_cache: dict[str, pd.DataFrame] = {}
    for date in picks:
        eligible = ctx.universe.eligible_on(date)
        view = MarketView(ctx.store, date, eligible, calendar=calendar, panel_cache=panel_cache)
        theirs = rotate3_score(view, tuple(eligible))
        ours = calm_section(view, tuple(eligible)).ranked(strict=True)
        if list(theirs.index) != list(ours.index):
            raise AssertionError(f"{date.date()}: ranking differs from rotate3_score")
        if not np.allclose(theirs.to_numpy(), ours.to_numpy(), rtol=0.0, atol=1e-12):
            raise AssertionError(f"{date.date()}: scores differ from rotate3_score")
    print(f"  verified against wf_rotate3::rotate3_score on {len(picks)} sampled dates")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(p, default_grid="n=10,20,30;gate_strict=true,false")
    p.set_defaults(min_history_days=MIN_SESSIONS)
    p.add_argument("--verify-rotate3", action=argparse.BooleanOptionalAction, default=True,
                   help="check the strict variant against wf_rotate3 on sampled dates")
    args = p.parse_args()

    combos = parse_grid(args.grid)
    ctx = wf_family.build_context(args)
    if args.verify_rotate3:
        verify_against_rotate3(ctx)
    cache = SectionCache()

    def run(params: CalmParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"calm_fresh_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=calm_fresh_weight_fn(params, cache),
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
            item.params: calm_fresh_weight_fn(item.params, cache)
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
            strategy="calm_fresh_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.n for item in schedule),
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
        strategy="calm_fresh_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={"n": lambda c: c.n, "gate_strict": lambda c: c.gate_strict},
        # Ties break toward the wider book: it is the less concentrated bet.
        tie_break=lambda c: float(c.n),
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
