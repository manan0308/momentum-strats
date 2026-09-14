"""Keep-winners rotation: hold a winner while it stays a winner, refill the rest.

THE RULE
--------
At each month end every eligible name gets the composite rotation score from
``backtest/wf_rotate3.py::rotate3_score`` (trend, RSI and 52-week-high legs),
and the book is rebuilt path-dependently rather than from scratch:

    1. an incumbent is KEPT if it is still ranked inside the top ``keep_rank``;
    2. at most ``max_keep`` incumbents are kept, the best-ranked first;
    3. the book is refilled to ``book`` names from the top of the ranking;
    4. equal weight across whatever is held.

That is the whole idea: churn is expensive, so a name that is merely still good
(inside ``keep_rank``, which is much wider than ``book``) is not sold to buy a
name that is marginally better. It is the only rule in this repo that wins in
both the 2000-2016 and the 2017-2026 eras.

WHERE THE RULE COMES FROM
-------------------------
This file is glue. The score is imported, and the keep/refill rule is mirrored
against the engine's explicit live book:

    backtest/wf_rotate3.py::rotate3_score      -> the ranking
    backtest/wf_rotate3.py::rotate3_weight_fn  -> the original keep/refill rule

Those two produced ``backtest/outputs/wf_rotate3/`` (18.48% fold-causal,
research-selected walk-forward estimate). This adapter
uses the same eight-line keep/refill rule with the live book supplied by the
engine, rather than hiding that book inside a Python closure.

WHERE THE STATE LIVES
---------------------
The book depends on what was held last month. ``MarketView.current_weights`` is
the engine-owned live book at the decision close, so ``build()`` is deterministic
from explicit run state plus today's data. A fresh run starts with empty weights;
a continuous walk-forward keeps its actual holdings even when the selected
parameter combo changes at a fold boundary. There is no process-global state,
recyclable ``id()`` run key, or stale per-parameter book to resurrect later.

    python3 backtest/pipeline/run.py \\
        strategies/keep_winners_rotation/strategy.py --universe nifty500
"""
from __future__ import annotations

import pandas as pd

from wf_rotate3 import Rotate3Params, rotate3_score  # the score and parameter contract

META = {
    "name": "rotate3",
    "mode": "portfolio",
    "kind": "weight",
    # wf_rotate3's own default grid, in its own declaration order.
    "grid": {"keep_rank": [15, 25, 40], "max_keep": [5, 7], "book": [10, 15]},
    "default_params": {"keep_rank": 25, "max_keep": 5, "book": 10},
    "rebalance": "monthly",
    "min_history": 260,  # 252-session high plus the score's spare-week warm-up
    # book, not top_n, is the width axis here.
    "tie_break": "book",
    "description": "Keep top-ranked incumbents, refill the rest from the top of the score.",
}


class _ScoreCache:
    """``wf_rotate3.ScoreCache``, minus its single-universe assumption.

    The study's cache raises when the eligible set changes for a date it has
    already scored -- correct there, where one process runs one universe, but
    wrong here: ``--universe all`` runs four universes in one process and the
    same date carries a different eligible set in each. Keying on the eligible
    set rather than asserting against it is the only difference.
    """

    def __init__(self) -> None:
        self._by_key: dict[tuple[pd.Timestamp, tuple[str, ...]], pd.Series] = {}

    def ranked(self, view) -> pd.Series:
        eligible = tuple(view.eligible)
        key = (view.as_of, eligible)
        cached = self._by_key.get(key)
        if cached is None:
            cached = rotate3_score(view, eligible)
            self._by_key[key] = cached
        return cached


_CACHE = _ScoreCache()


def build(view, params: dict) -> pd.Series:
    """Weights for next session from the engine-owned book at decision close."""
    combo = Rotate3Params(
        keep_rank=int(params["keep_rank"]),
        max_keep=int(params["max_keep"]),
        book=int(params["book"]),
    )
    try:
        live = pd.Series(view.current_weights, dtype=float)
    except AttributeError as exc:
        raise RuntimeError(
            "keep-winners requires MarketView.current_weights for deterministic run state"
        ) from exc

    ranked = _CACHE.ranked(view)
    if ranked.empty:
        return pd.Series(dtype=float)
    rank_pos = {symbol: i + 1 for i, symbol in enumerate(ranked.index)}
    incumbents = [str(symbol) for symbol, weight in live.items() if float(weight) > 0.0]
    keepers = [
        symbol for symbol in incumbents
        if rank_pos.get(symbol, 10**9) <= combo.keep_rank
    ]
    keepers = sorted(keepers, key=lambda symbol: rank_pos[symbol])[: combo.max_keep]
    fillers = [symbol for symbol in ranked.index if symbol not in keepers][
        : combo.book - len(keepers)
    ]
    held = keepers + fillers
    if not held:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / len(held), index=held, dtype=float)
