"""Relative-strength rotation: hold the strongest names in the cross-section.

THE RULE
--------
At each month end, score every eligible name by its trailing return with the
most recent stretch skipped::

    close[t - skip_recent] / close[t - lookback] - 1

Hold the top ``top_n`` by that score, equal weight. ``skip_recent = 21`` is the
classic skip-a-month convention (short-horizon reversal contaminates the last
month); ``skip_recent = 0`` is the raw trailing return, and the walk-forward is
allowed to choose between them.

"Relative strength" here means relative to the rest of the universe, not to an
index level: the score is a plain trailing return and the *ranking* is what
makes it relative. The sign of the return is deliberately not a filter -- a book
of the least-bad names is what a long-only momentum index holds in a bear
market, and screening on sign would hide the drawdown rather than avoid it.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The scorer and the book are imported, not restated:

    backtest/wf_relative_strength.py::trailing_return   -> the score
    backtest/wf_relative_strength.py::csmom_weight_fn   -> the book

Those two produced ``backtest/outputs/wf_relative_strength/`` (19.18% fold-causal,
research-selected walk-forward estimate).

    python3 backtest/pipeline/run.py \\
        strategies/relative_strength_vs_index/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_relative_strength import CsmomParams, csmom_weight_fn  # the rule, imported
from wf_relative_strength import trailing_return

META = {
    "name": "relative_strength",
    "mode": "portfolio",
    "kind": "weight",
    # wf_relative_strength's own default grid, in its own declaration order.
    "grid": {"lookback": [126, 252], "skip_recent": [0, 21], "top_n": [25, 50]},
    "default_params": {"lookback": 252, "skip_recent": 21, "top_n": 50},
    "rebalance": "monthly",
    "min_history": 253,  # longest grid lookback (252) plus the decision close
    "description": "Top-N by trailing return with a reversal skip, equal weight.",
}


class _Cache:
    """The study's ``MomentumCache``, minus its single-universe assumption.

    ``wf_relative_strength.MomentumCache`` raises when the eligible set changes
    for a date it has already seen -- correct there, where one process runs one
    universe, but wrong here, because ``--universe all`` runs four universes in
    the same process and the same date carries a different eligible set in each.
    Keying on the eligible set instead of asserting against it is the only
    difference.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[pd.Timestamp, int, int, int], pd.Series] = {}

    def momentum(self, view, horizon: tuple[int, int]) -> pd.Series:
        eligible = tuple(view.eligible)
        key = (view.as_of, hash(eligible), horizon[0], horizon[1])
        cached = self._by_key.get(key)
        if cached is None:
            cached = trailing_return(view, eligible, *horizon)
            self._by_key[key] = cached
        return cached


_CACHE = _Cache()


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    combo = CsmomParams(
        lookback=int(params["lookback"]),
        skip_recent=int(params["skip_recent"]),
        top_n=int(params["top_n"]),
    )
    return csmom_weight_fn(combo, _CACHE)(view)
