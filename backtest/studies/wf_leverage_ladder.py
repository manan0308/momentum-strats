#!/usr/bin/env python3
"""Constant leverage on the momentum book, with the borrowing modelled honestly.

    python3 studies/wf_leverage_ladder.py --out outputs/wf_leverage_ladder

WHY CONSTANT, AFTER `leap_voltarget` KILLED THE DYNAMIC VERSION
--------------------------------------------------------------
``results/reports/LEAP_VOLTARGET_REPORT.md`` ran ``L_t = sigma_target / sigma_hat_t`` on
the champion mix and it lost on every axis: 22.30% / -23.73% became 19.58% /
-26.40%. The failure was diagnosed precisely, and it was a failure of the
*estimator*, not of borrowing. Going into COVID the blend's measured volatility
was 7.07% because equity and gold were uncorrelated right up until they weren't,
so the rule levered 1.61x into the crash and hit its floor eleven days after the
bottom. It sold low and bought high, by construction.

A constant ladder cannot make that mistake, because it has no estimator to be
wrong. It also cannot claim the benefit the dynamic rule was sold on: it will
carry full exposure into every crash, and this file's job is to price that
rather than hide it. Three things the voltarget study established are inherited
rather than re-litigated:

  * financing is charged **only on the borrowed slice**, ``(L-1) x NAV``;
  * MTF resizes real stock and therefore pays the engine's real 15 bps
    (10 cost + 5 slippage), not a futures overlay's 2 bps;
  * reset cadence is a first-order decision, not a detail, so both are run.

WHAT "RESET" MEANS HERE, AND WHY IT MATTERS MORE THAN IT LOOKS
---------------------------------------------------------------
A levered book is a rupee amount of stock financed by a *fixed rupee* loan. The
loan does not shrink when the book falls, so between resets the effective
leverage moves on its own::

    assets_t = assets_{t-1} x (1 + r_t)
    debt_t   = debt_{t-1}   x (1 + f / 252)
    NAV_t    = assets_t - debt_t
    L_eff,t  = assets_t / NAV_t          # rises as the book falls

**monthly** resets ``assets := L x NAV`` at the book's own rebalance, executed
one session after the month-end close, which is the leap convention. Between
resets leverage drifts *up* in a drawdown -- the dangerous direction -- and the
reset itself then sells into the weakness.

**daily** resets every session, so ``L_eff`` is pinned at ``L`` and the NAV
return is exactly ``L x r - (L-1) x f/252``, identical to
``leap_voltarget.voltarget.lever`` at constant exposure. It never lets leverage
run, and it pays 21x the resize bill to do it. Both are reported for every cell;
neither is selected.

MARGIN CALLS
------------
Every cell tracks the **equity cushion**, ``NAV / assets``. Two lines are drawn,
and both are assumptions rather than measurements:

  * **25%** -- the forced-deleveraging line this study was briefed to assume.
  * **50%** -- SEBI's minimum margin for Group-I securities under the MTF
    framework, which is where a real broker starts calling rather than where the
    position becomes unrecoverable. This is the binding one in practice and is
    reported alongside.

For each cell the file reports the minimum cushion reached, the number of
sessions spent within 10 percentage points of each line, and whether either was
breached. A breach is fatal to the cell's reported CAGR, because a forced
liquidation at the bottom is not something a backtest that keeps compounding can
represent.

NO GRID SEARCH
--------------
Every cell of ``L x financing rate x reset cadence x input curve`` is reported.
Nothing is selected, ranked into a winner, or carried forward as "the" answer.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

from engine import performance_metrics, rebalance_dates  # noqa: E402

TRADING_DAYS: Final[int] = 252

LEVERAGE_LADDER: Final[tuple[float, ...]] = (1.0, 1.15, 1.25, 1.40)
# 9.5% is the best MTF quote available to a retail account in 2026; 12% is what
# the voltarget study used and what most brokers actually charge.
FINANCING_RATES: Final[dict[str, float]] = {"mtf_best": 0.095, "mtf_typical": 0.12}
RESIZE_BPS: Final[float] = 15.0        # real stock: 10 bps cost + 5 bps slippage
FORCED_DELEVER_CUSHION: Final[float] = 0.25
BROKER_CALL_CUSHION: Final[float] = 0.50
NEAR_MISS_BAND: Final[float] = 0.10


@dataclass(frozen=True)
class LeveredPath:
    """One (curve, L, rate, cadence) cell, session by session."""

    nav: pd.Series
    effective_leverage: pd.Series
    cushion: pd.Series            # NAV / assets, 1.0 when unlevered
    financing_paid: pd.Series     # rupees per unit of starting NAV
    resize_cost: pd.Series
    reset_sessions: pd.DatetimeIndex


def reset_schedule(index: pd.DatetimeIndex, cadence: str) -> pd.DatetimeIndex:
    """Sessions on which the borrowed amount is reset to ``(L-1) x NAV``.

    ``daily`` resets on every session. ``monthly`` resets one session after each
    month-end close: the size is decided at the close that ends the month and
    executed at the next close, which is the lag ``leap_voltarget`` uses and the
    same lag the book's own rebalance pays.
    """
    idx = pd.DatetimeIndex(index)
    if cadence == "daily":
        return idx
    if cadence != "monthly":
        raise ValueError(f"cadence must be 'monthly' or 'daily', got {cadence!r}")
    month_ends = rebalance_dates(idx, "monthly")
    positions = idx.get_indexer(pd.DatetimeIndex(month_ends)) + 1
    return idx[positions[positions < len(idx)]]


def lever_constant(
    returns: pd.Series,
    leverage: float,
    annual_rate: float,
    cadence: str = "monthly",
    resize_bps: float = RESIZE_BPS,
) -> LeveredPath:
    """Hold ``leverage`` x the book, financed at ``annual_rate``, reset on ``cadence``.

    ``returns`` are the unlevered book's daily net returns; its own trading costs
    are already inside them and scale with the position, which is what
    multiplying by the asset base does. The only cost added here is the resize:
    the stock bought or sold to move the asset base back to ``L x NAV``.
    """
    if leverage < 1.0:
        raise ValueError("this ladder only levers up; L must be >= 1")
    if annual_rate < 0.0:
        raise ValueError("annual_rate must be non-negative")
    index = pd.DatetimeIndex(returns.index)
    resets = set(reset_schedule(index, cadence))
    daily_rate = annual_rate / TRADING_DAYS
    resize_rate = resize_bps / 1e4

    nav = 1.0
    opening_cost = (leverage - 1.0) * nav * resize_rate    # buying the borrowed slice
    nav -= opening_cost
    assets = leverage * nav
    debt = (leverage - 1.0) * nav

    navs, levs, cushions, fin, resize = [], [], [], [], []
    for date, r in zip(index, returns.to_numpy(dtype=float)):
        assets *= 1.0 + r
        interest = debt * daily_rate
        debt += interest
        nav = assets - debt
        if nav <= 0.0:
            # A wiped-out account cannot keep compounding; the caller must see this.
            raise RuntimeError(f"NAV went non-positive on {date.date()} at L={leverage}")
        cost = 0.0
        if date in resets:
            target = leverage * nav
            cost = abs(target - assets) * resize_rate
            nav -= cost
            assets = leverage * nav
            debt = (leverage - 1.0) * nav
        navs.append(nav)
        levs.append(assets / nav if nav > 0 else np.nan)
        cushions.append(nav / assets if assets > 0 else np.nan)
        # As a fraction of the NAV that actually paid it, so the series can be
        # summed into a comparable "% of capital" over a compounding window.
        fin.append(interest / nav)
        resize.append(cost / nav)

    return LeveredPath(
        nav=pd.Series(navs, index=index, name="nav"),
        effective_leverage=pd.Series(levs, index=index, name="l_eff"),
        cushion=pd.Series(cushions, index=index, name="cushion"),
        financing_paid=pd.Series(fin, index=index, name="financing"),
        resize_cost=pd.Series(resize, index=index, name="resize_cost"),
        reset_sessions=pd.DatetimeIndex(sorted(resets)),
    )


# --------------------------------------------------------------------------- #
# reporting
# --------------------------------------------------------------------------- #
def calendar_year_returns(nav: pd.Series) -> pd.Series:
    """Net return within each calendar year, in percent."""
    yearly = nav.groupby(nav.index.year).agg(["first", "last"])
    return ((yearly["last"] / yearly["first"] - 1.0) * 100.0).round(2)


def loss_to_breach(leverage: float, cushion: float) -> float:
    """The book loss since the last reset that drives the cushion down to ``cushion``.

    The loan is fixed between resets, so with ``x`` the cumulative book return
    since the reset, ``NAV/assets = 1 - (L-1) / (L(1+x))``. Setting that to the
    target and solving gives the loss the book has to take *inside a single
    reset period* -- not peak to trough over months, which is the number people
    reach for and the one that does not govern a margin call.
    """
    if leverage <= 1.0:
        return float("-inf")
    return (leverage - 1.0) / (leverage * (1.0 - cushion)) - 1.0


def worst_intra_reset_loss(returns: pd.Series, cadence: str) -> float:
    """Deepest cumulative book return between two consecutive resets, in percent."""
    index = pd.DatetimeIndex(returns.index)
    resets = reset_schedule(index, cadence)
    marks = np.zeros(len(index), dtype=bool)
    marks[index.get_indexer(resets)] = True
    worst = 0.0
    running = 1.0
    for is_reset, r in zip(marks, returns.to_numpy(dtype=float)):
        running *= 1.0 + r
        worst = min(worst, running - 1.0)
        if is_reset:
            running = 1.0
    return round(worst * 100.0, 2)


def cushion_stats(path: LeveredPath) -> dict[str, float | int | bool]:
    c = path.cushion.dropna()
    return {
        "min_cushion_pct": round(float(c.min()) * 100.0, 2),
        "max_effective_leverage": round(float(path.effective_leverage.max()), 3),
        "days_within_10pp_of_25pct_line": int((c < FORCED_DELEVER_CUSHION + NEAR_MISS_BAND).sum()),
        "days_within_10pp_of_50pct_line": int((c < BROKER_CALL_CUSHION + NEAR_MISS_BAND).sum()),
        "breached_25pct_line": bool((c < FORCED_DELEVER_CUSHION).any()),
        "breached_50pct_line": bool((c < BROKER_CALL_CUSHION).any()),
    }


def cell(
    name: str, returns: pd.Series, leverage: float, rate_name: str, cadence: str
) -> dict:
    """One reported row: performance, financing drag, and margin exposure."""
    rate = FINANCING_RATES[rate_name]
    path = lever_constant(returns, leverage, rate, cadence)
    free = lever_constant(returns, leverage, 0.0, cadence)
    metrics = performance_metrics(path.nav)
    years = (path.nav.index[-1] - path.nav.index[0]).days / 365.25
    yearly = calendar_year_returns(path.nav)
    return {
        "curve": name,
        "leverage": leverage,
        "rate": rate_name,
        "rate_pct": round(rate * 100.0, 2),
        "cadence": cadence,
        "cagr_pct": round(metrics["cagr_pct"], 2),
        "sharpe": round(metrics["sharpe"], 3),
        "max_drawdown_pct": round(metrics["max_drawdown_pct"], 2),
        "calmar": round(metrics["calmar"], 3),
        "worst_year_pct": float(yearly.min()),
        "worst_year": int(yearly.idxmin()),
        "financing_drag_pp_per_yr": round(
            performance_metrics(free.nav)["cagr_pct"] - metrics["cagr_pct"], 2
        ),
        "financing_paid_pct_of_nav": round(float(path.financing_paid.sum()) * 100.0, 2),
        "resize_cost_pct_of_nav": round(float(path.resize_cost.sum()) * 100.0, 2),
        "mean_effective_leverage": round(float(path.effective_leverage.mean()), 3),
        "terminal_multiple": round(float(path.nav.iloc[-1] / path.nav.iloc[0]), 2),
        "worst_intra_reset_book_loss_pct": worst_intra_reset_loss(returns, cadence),
        "book_loss_to_reach_50pct_cushion": round(
            loss_to_breach(leverage, BROKER_CALL_CUSHION) * 100.0, 2
        ) if leverage > 1.0 else None,
        "book_loss_to_reach_25pct_cushion": round(
            loss_to_breach(leverage, FORCED_DELEVER_CUSHION) * 100.0, 2
        ) if leverage > 1.0 else None,
        **cushion_stats(path),
        "_yearly": yearly.to_dict(),
    }


def load_curve(path: Path) -> pd.Series:
    frame = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    return frame["nav"].astype(float).sort_index()


DEFAULT_CURVES: Final[dict[str, str]] = {
    "blind_searched_28.89": "outputs/wf_mom_lowvol/equity_curve.csv",
    "pinned_n8_median_30.83": "outputs/wf_alpha_lowvol_control/fixed_n8_median/equity_curve.csv",
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--curve", action="append", default=[],
                   help="name=path/to/equity_curve.csv; repeatable, adds to the defaults")
    p.add_argument("--ladder", default=",".join(str(x) for x in LEVERAGE_LADDER))
    args = p.parse_args()

    here = _bootstrap.BACKTEST
    curves: dict[str, pd.Series] = {}
    for name, rel in DEFAULT_CURVES.items():
        curves[name] = load_curve(here / rel)
    for spec in args.curve:
        name, _, rel = spec.partition("=")
        curves[name] = load_curve(Path(rel) if Path(rel).is_absolute() else here / rel)

    ladder = [float(x) for x in args.ladder.split(",")]
    rows: list[dict] = []
    for name, nav in curves.items():
        # The first session carries a zero return so the levered curve spans the
        # same dates as the input; without it L=1.0 would report a CAGR over a
        # window one session shorter than the book it is supposed to reproduce.
        returns = nav.pct_change().fillna(0.0)
        base = performance_metrics(nav)
        print(f"{name}: {len(nav)} sessions {nav.index[0].date()}..{nav.index[-1].date()}  "
              f"CAGR {base['cagr_pct']:.2f}%  Sharpe {base['sharpe']:.2f}  "
              f"MaxDD {base['max_drawdown_pct']:.2f}%")
        for L in ladder:
            for rate_name in FINANCING_RATES:
                for cadence in ("monthly", "daily"):
                    if L == 1.0 and (rate_name != "mtf_best" or cadence != "monthly"):
                        continue        # unlevered is identical in every financing world
                    row = cell(name, returns, L, rate_name, cadence)
                    rows.append(row)
                    print(f"  L={L:<5} {rate_name:<12} {cadence:<8} "
                          f"CAGR {row['cagr_pct']:>6.2f}%  Sharpe {row['sharpe']:>5.2f}  "
                          f"MaxDD {row['max_drawdown_pct']:>7.2f}%  "
                          f"min cushion {row['min_cushion_pct']:>5.1f}%")

    args.out.mkdir(parents=True, exist_ok=True)
    yearly = {f"{r['curve']}|L{r['leverage']}|{r['rate']}|{r['cadence']}": r.pop("_yearly")
              for r in rows}
    pd.DataFrame(rows).to_csv(args.out / "ladder.csv", index=False)
    (args.out / "ladder.json").write_text(json.dumps({
        "curves": {k: {"start": str(v.index[0].date()), "end": str(v.index[-1].date()),
                       **{m: round(float(x), 4) for m, x in performance_metrics(v).items()}}
                   for k, v in curves.items()},
        "ladder": ladder,
        "financing_rates": FINANCING_RATES,
        "resize_bps": RESIZE_BPS,
        "forced_delever_cushion": FORCED_DELEVER_CUSHION,
        "broker_call_cushion": BROKER_CALL_CUSHION,
        "cells": rows,
        "calendar_year_returns_pct": yearly,
    }, indent=2, default=str))
    print(f"\nwrote {args.out}  ({len(rows)} cells)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
