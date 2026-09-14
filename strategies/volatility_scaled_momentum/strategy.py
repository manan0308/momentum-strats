"""Vol-scaled cross-sectional momentum: top-N by 12-1 momentum, weighted 1/vol.

THE RULE
--------
At each month end, over the names eligible that day:

    1. 12-1 momentum:  close[t-21] / close[t-252] - 1
    2. 63-day realised volatility of daily returns
    3. take the top ``top_n`` by momentum
    4. weight them proportional to 1 / vol, normalised to sum to one and capped
       at 15% in any single name (the cap binds at top_n = 15, where an
       uncapped inverse-vol tilt can put a fifth of the book in one calm name)

A short book stays under-invested rather than concentrating.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The scorer and the weighting are imported, not restated:

    backtest/wf_csmom_variants.py::compute_features        -> the features
    backtest/wf_csmom_variants.py::csmom_volscaled_weights -> the book

That is deliberate. The published number
(``backtest/outputs/wf_csmom_volscaled/``, 23.20% fold-causal,
research-selected walk-forward CAGR) came out of those
two functions, and a re-implementation here could drift from them without
anything failing. Importing them makes drift impossible.

    python3 backtest/pipeline/run.py \\
        strategies/volatility_scaled_momentum/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_csmom_variants import (  # the rule, imported rather than restated
    VolScaledParams,
    compute_features,
    csmom_volscaled_weights,
)

META = {
    "name": "csmom_volscaled",
    "mode": "portfolio",
    "kind": "weight",
    # wf_csmom_variants' own default grid for this family.
    "grid": {"top_n": [15, 25, 50]},
    # The middle of the grid, not the best point: the full-period run is
    # in-sample and should not be flattered by hindsight.
    "default_params": {"top_n": 25},
    "rebalance": "monthly",
    "min_history": 280,  # shared 12-1 momentum/volatility feature floor
    "description": "Top-N by 12-1 momentum, inverse-volatility weighted, 15% cap.",
}

# Features depend only on prices through the decision date and on that date's
# eligible set -- never on top_n. Keying the cache on the eligible set as well
# as the date matters because one `--universe all` invocation runs four
# universes in the same process.
_CACHE: dict[tuple[pd.Timestamp, int], object] = {}


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    eligible = tuple(view.eligible)
    key = (view.as_of, hash(eligible))
    features = _CACHE.get(key)
    if features is None:
        features = compute_features(view, eligible)
        _CACHE[key] = features
    return csmom_volscaled_weights(features, VolScaledParams(top_n=int(params["top_n"])))
