"""WORKED EXAMPLE (portfolio mode): momentum inside the calm half of the universe.

This is a drop-in re-statement of the rule in
``backtest/wf_csmom_variants.py::mom_lowvol_weights``, which is itself the
columbia project's ``sleeves.py::mom_lowvol`` re-expressed as a fixed-width book
(that project's code was deleted on 2026-08-02; its written record is under
``results/prior_research/``, and the port under ``backtest/`` is the only live
copy of the rule). It exists as the pipeline's acceptance test: run it and the
walk-forward must reproduce the published row in
``backtest/outputs/wf_mom_lowvol/summary.json`` -- CAGR 28.89%, Sharpe 1.44,
MaxDD -35.6% -- because the pipeline is supposed to be glue, and glue that
changes the answer is a bug.

    python3 backtest/pipeline/run.py \\
        strategies/momentum_low_volatility/strategy.py --universe nifty500 --mode both

THE RULE
--------
At each month end, over the names eligible that day:

    1. 12-1 momentum:  close[t-21] / close[t-252] - 1
       (the skip-a-month convention: the most recent 21 sessions are excluded,
       because short-horizon reversal contaminates them)
    2. 63-day realised volatility of daily returns
    3. keep the calm half (or calm third) by volatility
    4. hold the top ``top_n`` of those by momentum, equal weight at 1/top_n

Step 3 before step 4 is the one deviation from the Columbia sleeve, and it is
deliberate: the sleeve intersects "top 100 by momentum" with "below-median vol",
so its book width drifts between roughly 30 and 70 names with how much the two
sets happen to overlap. Screening first and ranking inside fixes the width at
something the walk-forward can actually tune, which is the only way the number
means anything.

Equal weight at 1/top_n rather than 1/len(picks): a short book stays
under-invested rather than silently concentrating.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

META = {
    "name": "mom_lowvol",
    "mode": "portfolio",
    "kind": "weight",
    # Declaration order is the search order. This is the grid the published run
    # used (wf_csmom_variants' default_grid for this family), so the axes and
    # their order must stay exactly this for the acceptance test to reproduce.
    "grid": {"top_n": [8, 15, 25], "vol_split": ["median", "tercile"]},
    # The full-period run is in-sample, so it gets the middle, neutral point of
    # the grid rather than the one that happens to have worked best. The
    # hindsight-best set is reported separately, and labelled as such, by the
    # walk-forward's own full_period_reference block.
    "default_params": {"top_n": 15, "vol_split": "median"},
    "rebalance": "monthly",
    "min_history": 280,  # strategy's explicit 12-1/volatility feature floor
    "description": "12-1 momentum ranked inside the low-volatility half of the universe.",
}

# Every constant below is copied from wf_csmom_variants so the reproduction is
# exact. TAIL_SESSIONS bounds the work per rebalance; MIN_SESSIONS is the hard
# floor (the 252+21+1 bars momentum needs, with room to spare).
TAIL_SESSIONS = 600
MIN_SESSIONS = 280
FFILL_LIMIT = 5
MOM_LOOKBACK = 252
MOM_SKIP = 21
VOL_WINDOW = 63
VOL_SPLITS = {"median": 0.5, "tercile": 1.0 / 3.0}


def build(view, params: dict) -> pd.Series:
    """Weights for the next session: top ``top_n`` by momentum among calm names."""
    split = str(params["vol_split"])
    if split not in VOL_SPLITS:
        raise ValueError(f"vol_split must be one of {sorted(VOL_SPLITS)}, got {split!r}")
    top_n = int(params["top_n"])

    mom, vol = _features(view)
    if mom.empty:
        return pd.Series(dtype=float)

    frame = pd.concat([mom.rename("mom"), vol.rename("vol")], axis=1).dropna()
    if frame.empty:
        return pd.Series(dtype=float)

    cut = float(frame["vol"].quantile(VOL_SPLITS[split]))
    calm = frame[frame["vol"] <= cut]
    if calm.empty:
        return pd.Series(dtype=float)

    picks = list(calm["mom"].nlargest(top_n).index)
    if not picks:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / top_n, index=picks, dtype=float)


# --------------------------------------------------------------------------- #
# feature cache
# --------------------------------------------------------------------------- #
# Momentum and volatility depend only on prices through the decision date and on
# that date's eligible set -- never on top_n or vol_split. So a date computed
# while training combo 1 is the same date while training combo 6, and the same
# date again inside a later fold. Caching it turns a walk-forward over a 6-point
# grid x 10 folds from ~7,000 cross-sections into ~150.
#
# The eligible set is part of the key rather than merely asserted, because one
# `--universe all` invocation runs four different universes in this same
# process: the same date carries a different eligible set in each, and a cache
# keyed on the date alone would hand top1000's features to the nifty500 run.
_CACHE: dict[tuple[pd.Timestamp, int], tuple[pd.Series, pd.Series]] = {}


def _features(view) -> tuple[pd.Series, pd.Series]:
    eligible = tuple(view.eligible)
    key = (view.as_of, hash(eligible))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    computed = _compute(view, eligible)
    _CACHE[key] = computed
    return computed


def _compute(view, eligible: tuple[str, ...]) -> tuple[pd.Series, pd.Series]:
    """12-1 momentum and 63-day realised vol at ``view.as_of``."""
    blank = (pd.Series(dtype=float), pd.Series(dtype=float))
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return blank

    # A gap-tolerant ffill, but a bounded one: carrying a stale price further
    # than a week would invent a flat return series for a suspended name and
    # make it look like the calmest thing in the market.
    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) < MIN_SESSIONS:
        return blank

    mom = window.iloc[-1 - MOM_SKIP] / window.iloc[-1 - MOM_LOOKBACK] - 1.0
    vol = window.pct_change(fill_method=None).iloc[-VOL_WINDOW:].std()
    return _finite(mom), _finite(vol)


def _finite(series: pd.Series) -> pd.Series:
    """A division by a zero price yields inf, which would sort to the top."""
    return series.replace([np.inf, -np.inf], np.nan)
