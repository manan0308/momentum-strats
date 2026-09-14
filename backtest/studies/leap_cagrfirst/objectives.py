"""Selection objectives for the walk-forward fold loop.

``wf_family.metric_selector`` already covers "maximise one train metric", which
is what every study so far has used with ``sharpe``. This module adds the
objective the CAGR-first question actually needs: **maximise train CAGR subject
to the book staying sane**, where sane means the train drawdown is no worse than
a cap and the train Sharpe clears a floor.

WHY A GUARD RATHER THAN RAW CAGR
--------------------------------
Selecting on raw train CAGR would pick whichever combo happened to hold the
decade's biggest winner, with no reference to how it got there — a 5-name book
that rode one multi-bagger through a 70% drawdown outranks everything. The guard
is not a risk preference smuggled back in; it is the statement that a book a
human could not have held is not a candidate. The two thresholds are declared
once, before any run, and never tuned: a 45% train drawdown is roughly the worst
NIFTY500 buy-and-hold experienced in the train era, and a 0.7 train Sharpe is
below every family in the leaderboard except the one that failed.

WHEN NOTHING PASSES
-------------------
A live trader still has to trade that fold. The fallback is the highest train
**Sharpe** combo — the incumbent objective — and the fold row records
``guard_fallback = True`` so any result leaning on those folds is visible rather
than buried. Falling back to the highest-CAGR combo instead would quietly
delete the guard in exactly the folds the guard exists for.
"""

from __future__ import annotations

from typing import Any, Callable, Final, Sequence

import numpy as np
import pandas as pd

import wf_family
from wf_family import Choice, Params, Selector, metric

# Declared once, never tuned. See the module docstring for the reasoning.
MAX_TRAIN_DRAWDOWN_PCT: Final[float] = -45.0
MIN_TRAIN_SHARPE: Final[float] = 0.7

OBJECTIVES: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_guard")


def _finite(value: float) -> float:
    return value if np.isfinite(value) else -1e9


def cagr_guard_selector(
    tie_break: Callable[[Params], float] = lambda _params: 0.0,
    *,
    max_drawdown_pct: float = MAX_TRAIN_DRAWDOWN_PCT,
    min_sharpe: float = MIN_TRAIN_SHARPE,
) -> Selector:
    """Maximise train CAGR among combos whose train DD and Sharpe clear the guard."""

    def select(candidates: Sequence[tuple[Params, pd.Series]]) -> Choice:
        rows: list[tuple[Params, float, float, float]] = []
        for params, nav in candidates:
            rows.append(
                (
                    params,
                    _finite(metric(nav, "cagr_pct")),
                    _finite(metric(nav, "max_drawdown_pct")),
                    _finite(metric(nav, "sharpe")),
                )
            )
        passing = [
            (params, cagr)
            for params, cagr, drawdown, sharpe in rows
            if drawdown >= max_drawdown_pct and sharpe > min_sharpe
        ]
        notes: dict[str, Any] = {"n_passing_guard": len(passing)}
        if passing:
            best, value = max(passing, key=lambda item: (item[1], tie_break(item[0])))
            notes["guard_fallback"] = False
            spread = [c for _, c in passing]
        else:
            # Nobody cleared the guard; trade the fold on the incumbent objective.
            best, value = max(
                ((params, sharpe) for params, _, _, sharpe in rows),
                key=lambda item: (item[1], tie_break(item[0])),
            )
            notes["guard_fallback"] = True
            spread = [s for _, _, _, s in rows]
        notes["train_worst"] = round(min(spread), 3) if spread else None
        return Choice(best, value, notes)

    return select


def build_selector(
    objective: str,
    tie_break: Callable[[Params], float] = lambda _params: 0.0,
    *,
    max_drawdown_pct: float = MAX_TRAIN_DRAWDOWN_PCT,
    min_sharpe: float = MIN_TRAIN_SHARPE,
) -> Selector:
    """``objective`` -> the selector the fold loop should use."""
    if objective == "cagr_guard":
        return cagr_guard_selector(
            tie_break, max_drawdown_pct=max_drawdown_pct, min_sharpe=min_sharpe
        )
    if objective in ("sharpe", "calmar"):
        return wf_family.metric_selector(objective, tie_break)
    raise ValueError(f"unknown objective {objective!r}; expected one of {list(OBJECTIVES)}")
