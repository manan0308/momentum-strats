"""RAM-15: risk-adjusted momentum behind a trend gate. The walk-forward FABLE-15 analogue.

THE RULE
--------
At each month end, for every eligible name:

    1. 3-month and 6-month returns, each divided by 63-day annualised realised
       volatility floored at 10% -- risk-adjusted momentum, not raw momentum;
    2. both cross-sectionally z-scored and clipped at +-3;
    3. blended ``w6m`` / ``1 - w6m``, renormalised over whichever horizons
       actually resolved, so a young name is not penalised for a missing one;
    4. a trend gate: the name must be above its 200-day EMA *and* its 126-day
       return must be positive;
    5. hold the top ``n_hold`` survivors, equal weight at ``1 / n_hold``, so a
       gate that leaves few names standing costs exposure rather than silently
       concentrating the book.

THIS IS NOT FABLE-15 ITSELF
---------------------------
It is this repo's fold-causal port of it, and deliberately a simplified subset: no
sector RRG bonus, no ATR sizing, no crash-exposure overlay, monthly rather than
weekly. FABLE-15's own headline (42.7% full-period) is in-sample on a different
panel; its own out-of-sample split returned 12.1% and lost to its 14.9%
equal-weight benchmark. The number below is a research-selected walk-forward
estimate, not an untouched holdout.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The cross-section and the book are imported, not restated:

    backtest/wf_ram15.py::compute_cross_section -> z-scores and the trend gate
    backtest/wf_ram15.py::ram15_weight_fn       -> the book

Those two produced ``backtest/outputs/wf_ram15/`` (19.05% fold-causal,
research-selected walk-forward estimate).

    python3 backtest/pipeline/run.py \\
        strategies/fable15_regime_momentum/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_ram15 import Ram15Params, compute_cross_section, ram15_weight_fn  # the rule

META = {
    "name": "ram15",
    "mode": "portfolio",
    "kind": "weight",
    # wf_ram15's own default grid, in its own declaration order.
    "grid": {"w6m": [0.5, 0.7, 0.9], "n_hold": [10, 15, 20]},
    "default_params": {"w6m": 0.7, "n_hold": 15},
    "rebalance": "monthly",
    "min_history": 130,  # canonical RAM-15 feature floor
    # n_hold, not top_n, is the width axis here.
    "tie_break": "n_hold",
    "description": "Risk-adjusted 3m/6m momentum z-scores behind a 200-EMA trend gate.",
}


class _Cache:
    """``wf_ram15.CrossSectionCache``, minus its single-universe assumption.

    The study's cache raises when the eligible set changes for a date it has
    already computed. That is right for one universe per process and wrong for
    ``--universe all``, which runs four in one process; keying on the eligible
    set rather than asserting against it is the only difference.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[pd.Timestamp, int], object] = {}

    def cross_section(self, view):
        eligible = tuple(view.eligible)
        key = (view.as_of, hash(eligible))
        cached = self._by_key.get(key)
        if cached is None:
            cached = compute_cross_section(view, eligible)
            self._by_key[key] = cached
        return cached


_CACHE = _Cache()


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    combo = Ram15Params(w6m=float(params["w6m"]), n_hold=int(params["n_hold"]))
    return ram15_weight_fn(combo, _CACHE)(view)
