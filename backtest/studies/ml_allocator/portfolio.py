"""Weekly-rebalanced, drift-aware portfolio over the sleeves.

Timing convention matches ``backtest/README.md`` §1 (PORTFOLIO mode): a target
is computed at the close of a decision date ``t`` and **executed at the next
session's close** (``t+1``), so the new weights first earn a return on ``t+2``.
Between rebalances the weights drift with the sleeves.

The key structural fact that makes both the fast simulator and the training
loss cheap: within a rebalance segment the portfolio's growth is

    G(t) = sum_i w_i * gross_i(t)

where ``gross_i(t)`` is sleeve i's cumulative growth since the segment started.
``gross`` is pure data -- it does not depend on the weights -- so it is
precomputed once and ``G`` is *linear* in the weights. The torch loss therefore
needs no sequential loop and backprop stays shallow.

``simulate_reference`` is a deliberately slow, obvious, day-by-day loop; the
tests assert the vectorised path reproduces it to 1e-12 on real data.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

try:  # torch is only needed for the training loss, not for benchmarks
    import torch
except ImportError:  # pragma: no cover
    torch = None  # type: ignore

# Sessions from the decision close to the close at which the trade prints.
# The new weights therefore earn their first return on session t + EXEC_LAG + 1.
EXEC_LAG = 1


@dataclass
class PortfolioResult:
    nav: pd.Series
    returns: pd.Series
    weights: pd.DataFrame  # target weights, forward-filled to daily
    turnover: pd.Series  # one-way sum |dw| charged on each execution day
    cost_paid: pd.Series  # fractional NAV drag per day


def weekly_decision_days(dates: pd.DatetimeIndex) -> np.ndarray:
    """Index positions of the last session of each ISO week."""
    s = pd.Series(np.arange(len(dates)), index=dates)
    weekly = s.groupby([dates.isocalendar().year, dates.isocalendar().week]).max()
    return np.sort(weekly.to_numpy())


def execution_days(decision_idx: np.ndarray, n_days: int, lag: int = EXEC_LAG) -> np.ndarray:
    """Map decision positions to execution positions, dropping any past the end."""
    exec_idx = decision_idx + lag
    return exec_idx[exec_idx < n_days]


def segment_layout(n_days: int, exec_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For every day, which rebalance segment it belongs to and where that began.

    Day ``t`` belongs to segment ``k`` when ``exec_idx[k] < t <= exec_idx[k+1]``.
    An execution day is the *last* day of the segment it closes (it still earns
    that segment's weights) and the *first* day of the next. Days before the
    first execution are marked -1 and are not part of the traded window.
    """
    seg_id = np.searchsorted(exec_idx, np.arange(n_days), side="left") - 1
    seg_id = np.where(np.arange(n_days) <= exec_idx[0], -1, seg_id)
    seg_id[exec_idx[0]] = -1
    seg_start = np.where(seg_id >= 0, exec_idx[np.clip(seg_id, 0, None)], -1)
    return seg_id, seg_start


def segment_growth(returns: np.ndarray, seg_start: np.ndarray) -> np.ndarray:
    """``gross_i(t)`` = cumulative growth of sleeve i since its segment began."""
    log1p = np.log1p(returns)
    cum = np.cumsum(log1p, axis=0)
    cum = np.vstack([np.zeros((1, returns.shape[1])), cum])  # cum[t] = sum of r[:t]
    valid = seg_start >= 0
    idx = np.clip(seg_start, 0, None)
    # growth over (seg_start, t] = exp(cum[t+1] - cum[seg_start+1])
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
    """Run the weekly-rebalanced book. ``weights[d]`` is the target decided at ``d``.

    Only the rows of ``weights`` at ``decision_idx`` are read.
    """
    n_days, n_sleeves = returns.shape
    exec_idx = execution_days(decision_idx, n_days, lag)
    if exec_idx.size < 2:
        raise ValueError("need at least two execution days to simulate")
    used_decisions = decision_idx[: exec_idx.size]
    targets = weights[used_decisions]  # (K, N)

    seg_id, seg_start = segment_layout(n_days, exec_idx)
    gross = segment_growth(returns, seg_start)

    traded = seg_id >= 0
    w_seg = np.zeros((n_days, n_sleeves))
    w_seg[traded] = targets[seg_id[traded]]

    # Portfolio growth since the current segment's start.
    g = np.ones(n_days)
    g[traded] = (w_seg[traded] * gross[traded]).sum(axis=1)

    # Daily return: G(t)/G(t-1) - 1, resetting to 1.0 at each segment start.
    g_prev = np.ones(n_days)
    prev_same_seg = np.zeros(n_days, dtype=bool)
    prev_same_seg[1:] = traded[1:] & (seg_id[1:] == seg_id[:-1])
    g_prev[prev_same_seg] = g[np.flatnonzero(prev_same_seg) - 1]
    daily = np.zeros(n_days)
    daily[traded] = g[traded] / g_prev[traded] - 1.0

    # Drifted weights on the day each segment closes, to price the next trade.
    drifted = np.zeros((n_days, n_sleeves))
    drifted[traded] = w_seg[traded] * gross[traded] / g[traded][:, None]

    turnover = np.zeros(n_days)
    for k in range(1, exec_idx.size):
        e = exec_idx[k]
        turnover[e] = np.abs(targets[k] - drifted[e]).sum()
    # The first execution buys the whole book from cash.
    turnover[exec_idx[0]] = np.abs(targets[0]).sum()

    cost = turnover * (cost_bps / 1e4)
    nav_steps = (1.0 + daily) * (1.0 - cost)
    nav = np.ones(n_days)
    start = exec_idx[0]
    nav[start:] = np.cumprod(nav_steps[start:])
    nav[:start] = 1.0
    # nav_steps at `start` includes that day's cost but no return, which is right:
    # the book is bought at the close of the first execution day.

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
    n_days, n_sleeves = returns.shape
    exec_idx = execution_days(decision_idx, n_days, lag)
    targets = {int(e): weights[d] for e, d in zip(exec_idx, decision_idx[: exec_idx.size])}

    nav = np.ones(n_days)
    w = np.zeros(n_sleeves)
    started = False
    value = 1.0
    for t in range(n_days):
        if started:
            grown = w * (1.0 + returns[t])
            new_value = grown.sum()
            w = grown / new_value
            value = value * new_value
        if t in targets:
            tgt = targets[int(t)]
            value *= 1.0 - (np.abs(tgt - w).sum() * cost_bps / 1e4)
            w = tgt.copy()
            started = True
        nav[t] = value
    return pd.Series(nav, index=dates, name="nav")


# ---------------------------------------------------------------------------
# Torch side: the differentiable Sharpe objective
# ---------------------------------------------------------------------------
def torch_segment_tensors(
    returns: np.ndarray, exec_idx: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Precompute the weight-independent pieces the training loss needs."""
    n_days = returns.shape[0]
    seg_id, seg_start = segment_layout(n_days, exec_idx)
    gross = segment_growth(returns, seg_start)
    return seg_id, seg_start, gross


def sharpe_loss(
    port_returns: "torch.Tensor", eps: float = 1e-8
) -> "torch.Tensor":
    """Negative annualised Sharpe -- equation (2) of the deck, p.8."""
    mean = port_returns.mean()
    std = port_returns.std(unbiased=False)
    return -(mean / (std + eps)) * np.sqrt(252.0)


if __name__ == "__main__":
    from sleeves import load_sleeve_panel

    panel = load_sleeve_panel()
    rets = panel.returns.to_numpy()
    dates = panel.dates
    dec = weekly_decision_days(dates)
    dec = dec[dec >= 260]

    rng = np.random.default_rng(0)
    raw = rng.random((len(dates), rets.shape[1]))
    raw = raw * panel.available.to_numpy()
    w = raw / raw.sum(axis=1, keepdims=True)

    for bps in (0.0, 10.0, 50.0):
        fast = simulate(w, rets, dates, dec, bps)
        slow = simulate_reference(w, rets, dates, dec, bps)
        err = float(np.abs(fast.nav.to_numpy() - slow.to_numpy()).max())
        print(f"cost={bps:5.1f}bps  max|fast-slow| = {err:.3e}  final nav={fast.nav.iloc[-1]:.4f}")
        assert err < 1e-10, "vectorised simulator disagrees with the reference"

    # Equal weight across the six strategy sleeves as a smoke check.
    ew = np.zeros_like(w)
    ew[:, :6] = 1 / 6
    res = simulate(ew, rets, dates, dec, 10.0)
    ann = res.returns.iloc[dec[0] :].mean() * 252
    vol = res.returns.iloc[dec[0] :].std() * np.sqrt(252)
    print(f"EW(6 strategies): nav={res.nav.iloc[-1]:.3f} ann={ann:.2%} vol={vol:.2%} sharpe={ann/vol:.3f}")
    print(f"  avg weekly turnover = {res.turnover[res.turnover > 0].mean():.4f}")
