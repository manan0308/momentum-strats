"""The bar the no-gold ML allocator has to clear, on the identical blind window.

Same construction as the parent module -- every bar runs through the same
simulator, weekly cadence, execution lag and switching cost, so nothing differs
except the weighting rule -- but the two gold-dependent bars are gone, because
gold is not in this universe:

* ``equal_weight_strategies``  -- 1/6 across the six strategy sleeves. **The bar
  that matters**: it is what you get for free without any allocator at all.
* ``best_single_trailing_2y``  -- the honest dynamic pick: hold whichever single
  sleeve had the best trailing two-year Sharpe at the decision date
* ``best_single_hindsight``    -- 100% of the sleeve that turned out best on the
  blind window. Not achievable live; it is the ceiling on single-sleeve picking,
  and the allocator has no excuse for losing to a *dynamic* rule while also
  losing to this.
* ``rotation_100``             -- 100% rotate3, held throughout

``equal_weight_all`` is dropped: with the ETFs removed it is identical to
``equal_weight_strategies``, and reporting the same curve twice is noise.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from portfolio import PortfolioResult, simulate
from sleeves import CASH_SLEEVE, SleevePanel

TRAILING_SHARPE_WINDOW = 504  # two years of sessions


def _weight_frame(panel: SleevePanel) -> np.ndarray:
    return np.zeros(panel.returns.shape)


def equal_weight_strategies(panel: SleevePanel) -> np.ndarray:
    w = _weight_frame(panel)
    cols = [panel.names.index(n) for n in panel.names[:6]]
    avail = panel.available.to_numpy()[:, cols]
    w[:, cols] = avail / np.clip(avail.sum(axis=1, keepdims=True), 1, None)
    return w


def hold_single(panel: SleevePanel, sleeve: str) -> np.ndarray:
    """100% of one named sleeve, held for the whole window."""
    w = _weight_frame(panel)
    w[:, panel.names.index(sleeve)] = 1.0
    return w


def hindsight_best_sleeve(
    panel: SleevePanel, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[str, float]:
    """The risky sleeve with the highest Sharpe *over the blind window itself*.

    Cheating by construction -- it is chosen after seeing the answer -- and is
    reported only as the ceiling a perfect single-sleeve picker could have hit.
    """
    rets = panel.returns.loc[start:end]
    best, best_sharpe = None, -np.inf
    for name in panel.names:
        if name == CASH_SLEEVE:
            continue
        r = rets[name]
        sd = float(r.std())
        s = float(np.sqrt(252.0) * r.mean() / sd) if sd > 0 else -np.inf
        if s > best_sharpe:
            best, best_sharpe = name, s
    return str(best), float(best_sharpe)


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


BENCHMARK_BUILDERS = {
    "equal_weight_strategies": equal_weight_strategies,
    "best_single_trailing_2y": best_single_trailing_2y,
    "rotation_100": lambda panel: hold_single(panel, "rotate3"),
}


def run_benchmarks(
    panel: SleevePanel,
    decision_idx: np.ndarray,
    cost_bps: float,
    window: tuple[pd.Timestamp, pd.Timestamp] | None = None,
) -> dict[str, PortfolioResult]:
    """Simulate every bar. ``window`` enables the hindsight single-sleeve pick."""
    rets = panel.returns.to_numpy()
    builders = dict(BENCHMARK_BUILDERS)
    if window is not None:
        best, _ = hindsight_best_sleeve(panel, *window)
        builders[f"best_single_hindsight_{best}"] = lambda panel: hold_single(panel, best)
    out = {}
    for name, builder in builders.items():
        out[name] = simulate(builder(panel), rets, panel.dates, decision_idx, cost_bps)
    return out


def slice_returns(nav: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Daily returns of a NAV curve over a window, rebased to start at the window."""
    window = nav.loc[start:end]
    return window.pct_change().dropna()
