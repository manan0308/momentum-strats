"""Changepoint-lite momentum: 12-1 momentum, standing aside from names in a break.

THE RULE
--------
At each month end, over the names eligible that day:

    1. 12-1 momentum:  close[t-21] / close[t-252] - 1
    2. a 63-day changepoint severity score -- a tanh of how far the recent mean
       daily return has moved from the older one, in pooled standard deviations
    3. drop every name whose severity sits above the cross-sectional
       ``cpd_quantile``
    4. hold the top ``top_n`` of what is left by momentum, equal weight

The threshold is cross-sectional rather than a fixed number because the tanh
score's scale moves with the volatility regime: a constant cut chosen on
2014-2016 would fire on a different fraction of 2021 by construction.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The severity score and the book are imported, not restated:

    backtest/wf_csmom_variants.py::compute_features    -> momentum and the score
    backtest/wf_csmom_variants.py::cpd_lite_weights    -> the book

The published number (``backtest/outputs/wf_cpd_lite/``, 21.69% fold-causal,
research-selected walk-forward CAGR)
came out of those two functions. Importing them is what stops this file from
quietly becoming a different strategy with the same name.

    python3 backtest/pipeline/run.py \\
        strategies/changepoint_momentum/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_csmom_variants import (  # the rule, imported rather than restated
    CpdLiteParams,
    compute_features,
    cpd_lite_weights,
)

META = {
    "name": "cpd_lite",
    "mode": "portfolio",
    "kind": "weight",
    # wf_csmom_variants' own default grid for this family.
    "grid": {"cpd_quantile": [0.7, 0.85], "top_n": [15, 25]},
    "default_params": {"cpd_quantile": 0.7, "top_n": 15},
    "rebalance": "monthly",
    "min_history": 280,  # 252-session momentum plus bounded-gap/CPD warm-up
    "description": "12-1 momentum with the names in a 63-day regime break stood aside from.",
}

# Cached per (date, eligible set): the features never depend on the parameters,
# and one `--universe all` run carries four different eligible sets per date.
_CACHE: dict[tuple[pd.Timestamp, int], object] = {}


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    eligible = tuple(view.eligible)
    key = (view.as_of, hash(eligible))
    features = _CACHE.get(key)
    if features is None:
        features = compute_features(view, eligible)
        _CACHE[key] = features
    return cpd_lite_weights(
        features,
        CpdLiteParams(cpd_quantile=float(params["cpd_quantile"]), top_n=int(params["top_n"])),
    )
