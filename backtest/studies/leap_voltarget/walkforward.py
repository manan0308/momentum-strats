"""Expanding-window, blind selection of one knob: ``sigma_target``.

One knob, four values, ten years. Fold ``k`` trains on **everything from
2017-01-01 to the December before its test year** and applies the winner to that
year alone. The blind window runs 2020-01-01 to the end of the data; 2017-2019
exist only as the first fold's training set.

SELECTED BY CALMAR, NOT SHARPE
------------------------------
The rest of this repo selects on Sharpe (``wf_rotate3``'s folds all did). This
program's objective is CAGR subject to drawdown staying survivable, and Calmar
-- CAGR over max drawdown -- is the ratio that says exactly that. Sharpe would
reward the low targets for being quiet; Calmar makes them earn it.

Ties break to the **lower** target. When two settings score the same in training
the one carrying less borrowed money is the one an investor would take, and
pre-committing the tie-break stops it becoming a free parameter.

...EXCEPT CALMAR DOES NOT SAY THAT
----------------------------------
Run it and the Calmar rule picks the smallest target on the grid in every single
fold, and if the grid is widened it walks straight to the new lower edge. That
is not a bug, it is what maximising a *ratio* does: dividing CAGR by drawdown
prices the two symmetrically, so shrinking exposure is always available as a way
to improve the score, right down to holding cash. A ratio cannot express "as
much CAGR as possible **subject to** a drawdown bound" -- it has no bound in it.

So a second selector is implemented and reported beside the first:

* ``calmar``    -- as briefed. Maximise training Calmar.
* ``cagr_capped`` -- maximise training **CAGR** among the targets whose training
  max drawdown is no worse than the *unlevered book's own* max drawdown over the
  same training window. The bound is not a chosen number; it is the risk the
  investor is already taking. If no target qualifies, take the shallowest.

Neither is post-hoc: both rules are fixed here, both run over every fold, and
both are published whatever they say.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "backtest" / "combine"))
import blend_metrics  # noqa: E402  formulas shared with the rest of the repo

from voltarget import (  # noqa: E402
    FINANCING,
    LEVERAGE_CAP,
    LEVERAGE_FLOOR,
    SIGMA_TARGET_GRID,
    lever,
    leverage_path,
)

BLIND_START = pd.Timestamp("2020-01-01")
TRAIN_START = pd.Timestamp("2017-01-01")


@dataclass(frozen=True)
class Fold:
    fold: int
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    chosen_sigma_target: float
    train_calmar: float
    train_cagr_pct: float
    train_max_dd_pct: float
    train_dd_budget_pct: float
    test_return_pct: float
    test_max_dd_pct: float
    mean_leverage: float
    grid_train_calmar: dict[float, float]


def _nav_from_returns(returns: pd.Series) -> pd.Series:
    return (1.0 + returns).cumprod()


def _score(returns: pd.Series) -> dict[str, float]:
    if len(returns) < 30:
        raise ValueError(f"refusing to score {len(returns)} sessions")
    return blend_metrics.performance_metrics(_nav_from_returns(returns))


def fold_windows(calendar: pd.DatetimeIndex,
                 blind_start: pd.Timestamp = BLIND_START) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """One (test_start, test_end) per calendar year of the blind window."""
    last = calendar[-1]
    years = range(blind_start.year, last.year + 1)
    out = []
    for y in years:
        start = pd.Timestamp(year=y, month=1, day=1)
        end = min(pd.Timestamp(year=y, month=12, day=31), last)
        if len(calendar[(calendar >= start) & (calendar <= end)]) >= 20:
            out.append((start, end))
    return out


def run_walkforward(
    blend_returns: pd.Series,
    sigma_hat: pd.Series,
    financing_model: str,
    decision_dates: pd.DatetimeIndex | None,
    roll_dates: pd.DatetimeIndex | None,
    grid: tuple[float, ...] = SIGMA_TARGET_GRID,
    blind_start: pd.Timestamp = BLIND_START,
    overlay_returns: pd.Series | None = None,
    select_by: str = "calmar",
) -> tuple[pd.Series, list[Fold]]:
    """Pick sigma_target per year on training data only; return the blind sigma path.

    The returned series is defined over the blind window only. It is a *series*
    rather than a number because it steps at each January, and the levered book
    is then simulated once over the whole blind window with that stepping path,
    so the exposure carried across a year boundary is continuous.
    """
    if financing_model not in FINANCING:
        raise KeyError(f"unknown financing model {financing_model!r}")
    if select_by not in ("calmar", "cagr_capped"):
        raise ValueError(f"unknown select_by {select_by!r}; expected 'calmar' or 'cagr_capped'")

    calendar = pd.DatetimeIndex(blend_returns.index)
    windows = fold_windows(calendar, blind_start)
    if not windows:
        raise ValueError("no blind folds -- check the calendar and blind_start")

    chosen = pd.Series(np.nan, index=calendar[calendar >= blind_start], name="sigma_target")
    folds: list[Fold] = []

    for k, (test_start, test_end) in enumerate(windows, start=1):
        train_mask = (calendar >= TRAIN_START) & (calendar < test_start)
        train_dates = calendar[train_mask]
        if len(train_dates) < 250:
            raise ValueError(f"fold {k}: only {len(train_dates)} training sessions")

        grid_calmar: dict[float, float] = {}
        grid_stats: dict[float, dict[str, float]] = {}
        for target in grid:
            lev = leverage_path(sigma_hat, target, decision_dates=decision_dates)
            res = lever(blend_returns, lev, financing_model,
                        roll_dates=roll_dates, overlay_returns=overlay_returns)
            stats = _score(res.returns.loc[train_dates])
            grid_stats[target] = stats
            grid_calmar[target] = stats["calmar"]

        # The drawdown the investor is already living with, measured on the same
        # training window with no leverage at all.
        dd_budget = _score(blend_returns.loc[train_dates])["max_drawdown_pct"]

        if select_by == "calmar":
            # argmax on Calmar, ties to the lower target.
            best = max(grid, key=lambda t: (grid_calmar[t] if np.isfinite(grid_calmar[t])
                                            else -np.inf, -t))
        else:
            eligible = [t for t in grid
                        if grid_stats[t]["max_drawdown_pct"] >= dd_budget - 1e-12]
            if eligible:
                best = max(eligible, key=lambda t: (grid_stats[t]["cagr_pct"], -t))
            else:
                best = max(grid, key=lambda t: (grid_stats[t]["max_drawdown_pct"], -t))

        chosen.loc[(chosen.index >= test_start) & (chosen.index <= test_end)] = best

        # Fold diagnostics: the single-target book restricted to the test year.
        lev_best = leverage_path(sigma_hat, best, decision_dates=decision_dates)
        res_best = lever(blend_returns, lev_best, financing_model,
                         roll_dates=roll_dates, overlay_returns=overlay_returns)
        test_rets = res_best.returns.loc[test_start:test_end]
        test_nav = _nav_from_returns(test_rets)

        folds.append(Fold(
            fold=k,
            train_start=train_dates[0],
            train_end=train_dates[-1],
            test_start=test_rets.index[0],
            test_end=test_rets.index[-1],
            chosen_sigma_target=float(best),
            train_calmar=float(grid_stats[best]["calmar"]),
            train_cagr_pct=float(grid_stats[best]["cagr_pct"]),
            train_max_dd_pct=float(grid_stats[best]["max_drawdown_pct"]),
            train_dd_budget_pct=float(dd_budget),
            test_return_pct=float(test_nav.iloc[-1] - 1.0) * 100.0,
            test_max_dd_pct=float((test_nav / test_nav.cummax() - 1.0).min()) * 100.0,
            mean_leverage=float(res_best.leverage.loc[test_start:test_end].mean()),
            grid_train_calmar={float(t): float(grid_calmar[t]) for t in grid},
        ))

    if chosen.isna().any():
        raise ValueError("the blind window has sessions no fold covers")
    return chosen, folds


def blind_leverage(
    sigma_hat: pd.Series,
    sigma_target_path: pd.Series,
    decision_dates: pd.DatetimeIndex | None,
) -> pd.Series:
    """The walk-forward exposure path over the blind window.

    Built from the full-history ``sigma_hat`` so the estimate carried into
    2020-01-01 is the one an investor standing there would have had, then
    restricted to the blind sessions.
    """
    blind = pd.DatetimeIndex(sigma_target_path.index)
    full_target = pd.Series(np.nan, index=sigma_hat.index)
    full_target.loc[blind] = sigma_target_path.to_numpy()
    full_target = full_target.bfill().ffill()   # pre-blind value is never used
    lev = leverage_path(sigma_hat, full_target, decision_dates=decision_dates)
    out = lev.loc[blind]
    if (out < LEVERAGE_FLOOR - 1e-12).any() or (out > LEVERAGE_CAP + 1e-12).any():
        raise ValueError("clip violated in the blind leverage path")
    return out
