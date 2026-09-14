"""Calm-and-fresh momentum: the rotation score with no memory of last month's book.

THE RULE
--------
At each month end every eligible name is scored by the same composite the
keep-winners rotation uses -- trend, RSI and nearness to the 52-week high --
and the top ``n`` are bought outright, equal weight. There is no incumbency:
whatever was held last month has no claim on this month's book.

``gate_strict`` switches the 52-week-high leg of the qualifying gate on or off.
Strict is the variant that reproduces ``rotate3_score`` exactly (the study
asserts that on sampled dates); loose lets a name in on trend and strength
alone.

A short book leaves the balance in cash rather than concentrating, matching
this repo's reading of a trend gate: when few names qualify, the gate is
supposed to cost something.

THE HONEST NOTE
---------------
This rule was rank-1 in four consecutive financial-year holdouts. Its fold-causal,
research-selected walk-forward estimate is 16.45% against NIFTY500's 13.21% -- it clears the index by three points
and loses to plain 12-1 momentum by five. The holdout ranking did not survive.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The score and the book are imported, not restated:

    backtest/wf_calm_fresh.py::calm_section          -> the scored cross-section
    backtest/wf_calm_fresh.py::calm_fresh_weight_fn  -> the book

Those two produced ``backtest/outputs/wf_calm_fresh_rerun3/`` (16.47% fold-causal,
research-selected walk-forward estimate).

    python3 backtest/pipeline/run.py \\
        strategies/calm_and_fresh_momentum/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_calm_fresh import CalmParams, calm_fresh_weight_fn, calm_section  # the rule

META = {
    "name": "calm_fresh",
    "mode": "portfolio",
    "kind": "weight",
    # wf_calm_fresh's own default grid, in its own declaration order.
    "grid": {"n": [10, 20, 30], "gate_strict": [True, False]},
    "default_params": {"n": 20, "gate_strict": True},
    "rebalance": "monthly",
    "min_history": 260,  # 252-session high plus the score's spare-week warm-up
    # n, not top_n, is the width axis here.
    "tie_break": "n",
    "description": "Top-N by the rotation score, bought fresh every month, equal weight.",
}


class _Cache:
    """``wf_calm_fresh.SectionCache``, minus its single-universe assumption.

    The study's cache raises when the eligible set changes for a date it has
    already scored -- right for one universe per process, wrong for
    ``--universe all``, which runs four in one. Keying on the eligible set
    rather than asserting against it is the only difference.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[pd.Timestamp, int], object] = {}

    def section(self, view):
        eligible = tuple(view.eligible)
        key = (view.as_of, hash(eligible))
        cached = self._by_key.get(key)
        if cached is None:
            cached = calm_section(view, eligible)
            self._by_key[key] = cached
        return cached


_CACHE = _Cache()


def build(view, params: dict) -> pd.Series:
    """Weights for the next session."""
    combo = CalmParams(n=int(params["n"]), gate_strict=bool(params["gate_strict"]))
    return calm_fresh_weight_fn(combo, _CACHE)(view)
