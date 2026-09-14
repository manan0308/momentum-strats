"""Monthly-rebalanced, drift-aware book over the four assets.

Timing follows ``backtest/README.md`` §1 (PORTFOLIO mode): the target is decided
at the close of a decision date ``t`` and executed at the **next** close, so new
weights first earn a return on ``t+2``. Between rebalances the weights drift.

The vectorised path is adapted from ``backtest/studies/ml_allocator/portfolio.py``
(weekly cadence, nine sleeves) -- copied rather than imported so the two studies
stay independent. ``simulate_reference`` is a deliberately slow day-by-day loop
and ``tests.py`` asserts the fast path reproduces it at 0, 10 and 50 bps.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Sessions from the decision close to the close at which the trade prints.
EXEC_LAG = 1


@dataclass
class PortfolioResult:
    nav: pd.Series
    returns: pd.Series
    weights: pd.DataFrame
    turnover: pd.Series
    cost_paid: pd.Series


def execution_days(decision_idx: np.ndarray, n_days: int, lag: int = EXEC_LAG) -> np.ndarray:
    exec_idx = decision_idx + lag
    return exec_idx[exec_idx < n_days]


def segment_layout(n_days: int, exec_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which rebalance segment each day belongs to, and where that segment began."""
    seg_id = np.searchsorted(exec_idx, np.arange(n_days), side="left") - 1
    seg_id = np.where(np.arange(n_days) <= exec_idx[0], -1, seg_id)
    seg_id[exec_idx[0]] = -1
    seg_start = np.where(seg_id >= 0, exec_idx[np.clip(seg_id, 0, None)], -1)
    return seg_id, seg_start


def segment_growth(returns: np.ndarray, seg_start: np.ndarray) -> np.ndarray:
    """Cumulative growth of each asset since its segment began."""
    cum = np.cumsum(np.log1p(returns), axis=0)
    cum = np.vstack([np.zeros((1, returns.shape[1])), cum])
    valid = seg_start >= 0
    idx = np.clip(seg_start, 0, None)
    out = np.exp(cum[np.arange(len(seg_start)) + 1] - cum[idx + 1])
    out[~valid] = 1.0
    return out


def simulate(
    weights: np.ndarray,
    returns: np.ndarray,
    dates: pd.DatetimeIndex,
    decision_idx: np.ndarray,
    cost_bps: float,
    lag: int = EXEC_LAG,
) -> PortfolioResult:
    """Run the book. Only the rows of ``weights`` at ``decision_idx`` are read."""
    n_days, n_assets = returns.shape
    exec_idx = execution_days(decision_idx, n_days, lag)
    if exec_idx.size < 2:
        raise ValueError("need at least two execution days to simulate")
    targets = weights[decision_idx[: exec_idx.size]]

    seg_id, seg_start = segment_layout(n_days, exec_idx)
    gross = segment_growth(returns, seg_start)

    traded = seg_id >= 0
    w_seg = np.zeros((n_days, n_assets))
    w_seg[traded] = targets[seg_id[traded]]

    g = np.ones(n_days)
    g[traded] = (w_seg[traded] * gross[traded]).sum(axis=1)

    g_prev = np.ones(n_days)
    prev_same_seg = np.zeros(n_days, dtype=bool)
    prev_same_seg[1:] = traded[1:] & (seg_id[1:] == seg_id[:-1])
    g_prev[prev_same_seg] = g[np.flatnonzero(prev_same_seg) - 1]
    daily = np.zeros(n_days)
    daily[traded] = g[traded] / g_prev[traded] - 1.0

    drifted = np.zeros((n_days, n_assets))
    drifted[traded] = w_seg[traded] * gross[traded] / g[traded][:, None]

    turnover = np.zeros(n_days)
    for k in range(1, exec_idx.size):
        e = exec_idx[k]
        turnover[e] = np.abs(targets[k] - drifted[e]).sum()
    turnover[exec_idx[0]] = np.abs(targets[0]).sum()

    cost = turnover * (cost_bps / 1e4)
    nav_steps = (1.0 + daily) * (1.0 - cost)
    nav = np.ones(n_days)
    start = exec_idx[0]
    nav[start:] = np.cumprod(nav_steps[start:])

    net_daily = np.zeros(n_days)
    net_daily[start:] = nav_steps[start:] - 1.0

    return PortfolioResult(
        nav=pd.Series(nav, index=dates, name="nav"),
        returns=pd.Series(net_daily, index=dates, name="ret"),
        weights=pd.DataFrame(w_seg, index=dates),
        turnover=pd.Series(turnover, index=dates),
        cost_paid=pd.Series(cost, index=dates),
    )


def simulate_reference(
    weights: np.ndarray,
    returns: np.ndarray,
    dates: pd.DatetimeIndex,
    decision_idx: np.ndarray,
    cost_bps: float,
    lag: int = EXEC_LAG,
) -> pd.Series:
    """Slow, obvious day-by-day version. Exists so the fast path can be trusted."""
    n_days, n_assets = returns.shape
    exec_idx = execution_days(decision_idx, n_days, lag)
    targets = {int(e): weights[d] for e, d in zip(exec_idx, decision_idx[: exec_idx.size])}

    nav = np.ones(n_days)
    w = np.zeros(n_assets)
    started = False
    value = 1.0
    for t in range(n_days):
        if started:
            grown = w * (1.0 + returns[t])
            new_value = grown.sum()
            w = grown / new_value
            value *= new_value
        if t in targets:
            tgt = targets[int(t)]
            value *= 1.0 - (np.abs(tgt - w).sum() * cost_bps / 1e4)
            w = tgt.copy()
            started = True
        nav[t] = value
    return pd.Series(nav, index=dates, name="nav")


def annual_turnover(result: PortfolioResult) -> float:
    """One-way turnover per year, over the traded window."""
    traded = result.turnover[result.turnover.index >= result.turnover.index.min()]
    years = len(result.nav) / 252.0
    return float(traded.sum() / years) if years > 0 else float("nan")
