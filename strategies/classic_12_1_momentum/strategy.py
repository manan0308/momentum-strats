"""The plainest rule in the repo: buy the biggest trailing gainers, equal weight.

THE RULE
--------
At each month end, over the names eligible that day, score every name by its
trailing total return over ``lookback`` sessions::

    close[t] / close[t - lookback] - 1

Names whose score is not strictly positive are dropped -- a long-only momentum
book does not buy things that have fallen -- and the engine holds the top
``top_n`` of the rest, equal weight.

No skip month, no volatility screen, no trend gate. It is here because it
clears the index in the fold-causal, research-selected walk-forward estimate
(21.10% against NIFTY500's 13.21%) and because it is the
reference every embellishment in this repo has to beat.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The scorer is imported, not restated:

    backtest/builtin_strategies.py::momentum_rank_fn

which is the same callable ``backtest/wf_momentum_pit.py`` hands the engine to
produce ``backtest/outputs/wf_momentum_pit/``. ``kind="rank"`` means this file
returns scores and the engine does the top-N cut and the equal weighting, which
is exactly what the study does through ``PortfolioConfig(top_n=...)``.

    python3 backtest/pipeline/run.py \\
        strategies/classic_12_1_momentum/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from builtin_strategies import momentum_rank_fn  # the rule, imported

META = {
    "name": "momentum_pit",
    "mode": "portfolio",
    # "rank": build() returns scores; the engine takes top_n and equal-weights.
    # That is how wf_momentum_pit runs it, via PortfolioConfig(top_n=...).
    "kind": "rank",
    # wf_momentum_pit's own default grid.
    "grid": {"lookback": [63, 126, 252], "top_n": [10, 15, 25]},
    "default_params": {"lookback": 126, "top_n": 15},
    "rebalance": "monthly",
    "min_history": 253,  # longest grid lookback (252) plus the decision close
    "description": "Top-N by trailing total return over `lookback` sessions, equal weight.",
}

# momentum_rank_fn(lookback) builds a closure; one per lookback is enough and
# they are cheap, but caching keeps the walk-forward from rebuilding it on every
# rebalance date of every fold.
_RANKERS: dict[int, object] = {}


def build(view, params: dict) -> pd.Series:
    """Trailing-return scores for the eligible names; the engine cuts to top_n."""
    lookback = int(params["lookback"])
    ranker = _RANKERS.get(lookback)
    if ranker is None:
        ranker = momentum_rank_fn(lookback)
        _RANKERS[lookback] = ranker
    return ranker(view)
