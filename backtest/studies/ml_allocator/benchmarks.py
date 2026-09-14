"""The bar the ML allocator has to clear, all on the identical blind window.

Four static or rule-based allocators, each run through the same simulator, with
the same weekly cadence, the same execution lag and the same switching cost, so
nothing in the comparison differs except the weighting rule:

* ``equal_weight_strategies``  -- 1/6 across the six strategy sleeves
* ``equal_weight_all``         -- 1/N across every risky sleeve available that day
* ``best_single_trailing_2y``  -- the honest dynamic pick: hold whichever single
  sleeve had the best trailing two-year Sharpe at the decision date
* ``static_60_40``             -- 60% rotate3 / 40% gold, rebalanced weekly

plus ``gold_overlay_champion``, which is not re-simulated at all: it is the
existing ``wf_gold_overlay_ext`` walk-forward curve, sliced to the same window.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from portfolio import PortfolioResult, simulate
from sleeves import CASH_SLEEVE, OUTPUTS, SleevePanel

TRAILING_SHARPE_WINDOW = 504  # two years of sessions


def _weight_frame(panel: SleevePanel) -> np.ndarray:
    return np.zeros(panel.returns.shape)


def equal_weight_strategies(panel: SleevePanel) -> np.ndarray:
    w = _weight_frame(panel)
    cols = [panel.names.index(n) for n in panel.names[:6]]
    avail = panel.available.to_numpy()[:, cols]
    w[:, cols] = avail / np.clip(avail.sum(axis=1, keepdims=True), 1, None)
    return w


def equal_weight_all(panel: SleevePanel) -> np.ndarray:
    """1/N over every risky sleeve that is tradable that day (cash excluded)."""
    w = _weight_frame(panel)
    risky = [i for i, n in enumerate(panel.names) if n != CASH_SLEEVE]
    avail = panel.available.to_numpy()[:, risky]
    w[:, risky] = avail / np.clip(avail.sum(axis=1, keepdims=True), 1, None)
    return w


def best_single_trailing_2y(panel: SleevePanel) -> np.ndarray:
    """Hold the single sleeve with the best trailing 2y Sharpe as of each date.

    Strictly causal: the ranking window ends at ``t`` and the weight is executed
    on the usual lag, so this is a dynamic pick a live allocator could have made
    -- not the best sleeve chosen with hindsight.
    """
    rets = panel.returns
    mean = rets.rolling(TRAILING_SHARPE_WINDOW).mean()
    sd = rets.rolling(TRAILING_SHARPE_WINDOW).std()
    trailing = (mean / sd.replace(0.0, np.nan)) * np.sqrt(252)
    trailing = trailing.where(panel.available)
    # Cash has zero vol; give it a Sharpe of 0 so it can win only when every
    # risky sleeve has a negative trailing Sharpe.
    trailing[CASH_SLEEVE] = 0.0

    w = _weight_frame(panel)
    pick = trailing.to_numpy()
    valid = np.isfinite(pick).any(axis=1)
    best = np.full(len(rets), panel.names.index(CASH_SLEEVE))
    best[valid] = np.nanargmax(np.where(np.isfinite(pick), pick, -np.inf)[valid], axis=1)
    w[np.arange(len(rets)), best] = 1.0
    return w


def static_60_40(panel: SleevePanel) -> np.ndarray:
    w = _weight_frame(panel)
    i_rot = panel.names.index("rotate3")
    i_gold = panel.names.index("gold")
    w[:, i_rot] = 0.6
    w[:, i_gold] = 0.4
    return w


BENCHMARK_BUILDERS = {
    "equal_weight_strategies": equal_weight_strategies,
    "equal_weight_all": equal_weight_all,
    "best_single_trailing_2y": best_single_trailing_2y,
    "static_60_40_rotate3_gold": static_60_40,
}


def run_benchmarks(
    panel: SleevePanel,
    decision_idx: np.ndarray,
    cost_bps: float,
) -> dict[str, PortfolioResult]:
    rets = panel.returns.to_numpy()
    out = {}
    for name, builder in BENCHMARK_BUILDERS.items():
        out[name] = simulate(builder(panel), rets, panel.dates, decision_idx, cost_bps)
    return out


def gold_overlay_curve(panel: SleevePanel) -> pd.Series:
    """The existing walk-forward gold-overlay champion, on the panel calendar."""
    path = OUTPUTS / "wf_gold_overlay_ext" / "equity_curve.csv"
    df = pd.read_csv(path, parse_dates=["date"])
    nav = df.set_index("date")["nav"].astype(float).sort_index()
    return nav.reindex(panel.dates).ffill()


def slice_returns(nav: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Daily returns of a NAV curve over a window, rebased to start at the window."""
    window = nav.loc[start:end]
    return window.pct_change().dropna()
