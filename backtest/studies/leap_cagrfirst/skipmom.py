"""Cross-sectional momentum with a skip-the-last-month option (classic 12-1).

WHY THIS EXISTS
---------------
``builtin_strategies.momentum_rank_fn`` ranks by trailing total return over
``lookback`` sessions ending *today*. The academic momentum literature almost
never does that: it skips the most recent month, because one-month returns
mean-revert and including them mixes a reversal signal into a trend signal. The
repo's ML-ranker study found the skipped version (``lookback=252, skip=21``,
top-20, monthly) to be the strongest single feature it tested, at 24.75% blind
CAGR — better than every grid point in this study's first pass, which could not
express it because the skip was not a parameter anywhere.

    score = close.shift(skip) / close.shift(skip + lookback) - 1

WHAT IS AND IS NOT SHARED WITH THE INCUMBENT
--------------------------------------------
At ``skip_recent = 0`` this is the incumbent ranker exactly — same window, same
positive-return filter, same absence of forward-filling — so the extended grid
strictly *nests* the published one and the old rows remain reachable inside it.
``tests/test_skipmom.py`` asserts that identity on the real panel rather than
leaving it as a claim.

Two deliberate differences from the ML-ranker study's ``mom_12_1`` feature, both
of which keep this grid internally consistent rather than matching that study:

1. **The positive-return filter stays.** The incumbent ranker drops names whose
   lookback return is negative, so a book can hold fewer than ``top_n`` names in
   a bad tape with the rest in cash. The ML-ranker control always holds its full
   top-20. Keeping the filter is what makes ``skip=0`` reduce to the published
   momentum family; dropping it would silently change every row in the sweep.
2. **No forward-fill.** The ML-ranker panel is ``ffill(limit=5)``-ed before
   features are computed; the incumbent ranker reads raw closes.

So a ``lookback=252, skip=21, top_n=20`` run here is the *same idea* as that
study's 24.75% control but not the same code path, and the two numbers are
reported side by side rather than as one.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd

from engine import MarketView


def skip_momentum_rank_fn(lookback: int = 252, skip_recent: int = 21):
    """Rank by return from ``t-(skip+lookback)`` to ``t-skip``, positives only.

    ``skip_recent = 0`` reproduces ``builtin_strategies.momentum_rank_fn``.
    """
    if lookback < 2:
        raise ValueError("lookback must be >= 2")
    if skip_recent < 0:
        raise ValueError("skip_recent must be >= 0")

    def rank_fn(view: MarketView) -> pd.Series:
        panel = view.panel("close")
        # One extra bar so the -(skip + lookback + 1) index exists.
        if len(panel) <= lookback + skip_recent:
            return pd.Series(dtype=float)
        names = [s for s in view.eligible if s in panel.columns]
        if not names:
            return pd.Series(dtype=float)
        window = panel.loc[:, names]
        recent = window.iloc[-(skip_recent + 1)]
        past = window.iloc[-(skip_recent + lookback + 1)]
        scores = (recent / past - 1.0).replace([np.inf, -np.inf], np.nan).dropna()
        return scores[scores > 0.0]

    return rank_fn


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SkipMomentumParams:
    """Lookback, how much of the recent past to skip, and the book size."""

    lookback: int
    top_n: int
    skip_recent: int = 0

    def __post_init__(self) -> None:
        if self.lookback < 2:
            raise ValueError("lookback must be >= 2")
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")
        if self.skip_recent < 0:
            raise ValueError("skip_recent must be >= 0")

    @property
    def label(self) -> str:
        # The skip is only named when it is on, so a skip-free grid keeps the
        # labels the published momentum runs already wrote.
        skip = f"_s{self.skip_recent}" if self.skip_recent else ""
        return f"lb{self.lookback}{skip}_n{self.top_n}"

    def as_dict(self) -> dict[str, int]:
        return {
            "lookback": int(self.lookback),
            "top_n": int(self.top_n),
            "skip_recent": int(self.skip_recent),
        }


AXES: Final[tuple[str, ...]] = ("lookback", "top_n", "skip_recent")


def parse_grid(text: str) -> list[SkipMomentumParams]:
    """``'lookback=126,252;skip_recent=0,21;top_n=10,20'`` -> the cartesian product.

    ``skip_recent`` is optional and defaults to ``0``, so every grid string the
    published momentum runs used still parses here and still means the same
    thing.
    """
    axes: dict[str, list[str]] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        axes[name.strip()] = [v.strip() for v in values.split(",") if v.strip()]
    unknown = set(axes) - set(AXES)
    if unknown:
        raise ValueError(f"unknown grid axes: {sorted(unknown)}")
    missing = {"lookback", "top_n"} - set(axes)
    if missing:
        raise ValueError(f"grid needs {sorted(missing)}")
    axes.setdefault("skip_recent", ["0"])
    combos = [
        SkipMomentumParams(lookback=int(lb), top_n=int(n), skip_recent=int(s))
        for lb, s, n in itertools.product(
            axes["lookback"], axes["skip_recent"], axes["top_n"]
        )
    ]
    if not combos:
        raise ValueError("empty --grid")
    return combos
