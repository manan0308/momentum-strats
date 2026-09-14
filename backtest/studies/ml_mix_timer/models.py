"""The dataset, and the three small models that turn it into a tilt.

DATASET SHAPE
-------------
One row per ``(month, asset)`` pair -- *pooled*, with no asset identifier among
the features. Pooling triples the sample and, more importantly, stops the model
learning "gold is the good one" from the level of gold's returns in the training
window; it can only learn relationships between an asset's *state* and its
*relative* next-month outcome.

An asset contributes a row only if it is tradable at the decision date and still
tradable at the end of the label window, so gilt supplies no rows before
2019-11 and is pinned to zero weight there.

LABELS
------
The label window is execution-aligned: from the close *after* the decision to
the close *after* the next decision, which is exactly the window the tilt earns.

* classifier: ``1`` if the asset beat the equal-weighted average of the assets
  tradable that month
* ridge: the signed difference from that average

MAPPING A PREDICTION TO A TILT
------------------------------
Both gains below are fixed a priori and never tuned:

* ``GAIN_CLS = 0.6`` -- a 25-percentage-point probability edge over the
  cross-asset average saturates the 15pp clip.
* ``GAIN_RIDGE = 5.0`` -- a predicted 3% monthly relative edge saturates it.

The projection in ``tilts.apply_tilt`` then enforces sum-zero, the clip and
non-negativity, so a saturating prediction is capped rather than rejected.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression, Ridge

from assets import ASSETS, AssetPanel
from features import FEATURE_NAMES

GAIN_CLS = 0.6
GAIN_RIDGE = 5.0

MODEL_NAMES: tuple[str, ...] = ("logistic", "histgb", "ridge")
# Designated before any result was seen: the simplest regularized member of the
# brief's variant (a). Everything else is reported alongside it, not instead.
PRIMARY_MODEL = "logistic"
STOCHASTIC_MODELS: frozenset[str] = frozenset({"histgb"})


@dataclass
class Dataset:
    """Pooled ``(month, asset)`` rows plus everything needed to place them back."""

    x: np.ndarray  # (R, F) raw features
    y_cls: np.ndarray  # (R,) 1 if the asset beat the cross-asset average
    y_diff: np.ndarray  # (R,) signed excess over that average
    month: np.ndarray  # (R,) index into decision_idx
    asset: np.ndarray  # (R,) index into ASSETS
    decision_idx: np.ndarray  # (M,) row positions of the decision sessions
    dates: pd.DatetimeIndex  # (M,) decision dates


def build_dataset(
    panel: AssetPanel, cube: np.ndarray, decision_idx: np.ndarray, lag: int = 1
) -> Dataset:
    """Assemble pooled rows for every decision that has a full label window."""
    navs = (1.0 + panel.returns).cumprod().to_numpy()
    avail = panel.available.to_numpy()
    n_days = len(panel.dates)

    xs, ycs, yds, months, assets = [], [], [], [], []
    for m in range(len(decision_idx) - 1):
        d, d_next = int(decision_idx[m]), int(decision_idx[m + 1])
        start, end = d + lag, d_next + lag
        if end >= n_days:
            break
        live = [
            a
            for a in range(len(ASSETS))
            if avail[d, a] and avail[end, a] and np.isfinite(cube[d, a]).all()
        ]
        if len(live) < 2:
            continue
        fwd = np.array([navs[end, a] / navs[start, a] - 1.0 for a in live])
        centre = fwd.mean()
        for k, a in enumerate(live):
            xs.append(cube[d, a])
            yds.append(fwd[k] - centre)
            ycs.append(1 if fwd[k] > centre else 0)
            months.append(m)
            assets.append(a)

    return Dataset(
        x=np.asarray(xs, dtype=np.float64),
        y_cls=np.asarray(ycs, dtype=int),
        y_diff=np.asarray(yds, dtype=np.float64),
        month=np.asarray(months, dtype=int),
        asset=np.asarray(assets, dtype=int),
        decision_idx=decision_idx,
        dates=panel.dates[decision_idx],
    )


def standardise(train_x: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Z-score using **training rows only** -- the statistic must not see the test."""
    mu = train_x.mean(axis=0)
    sd = train_x.std(axis=0)
    sd = np.where(sd < 1e-12, 1.0, sd)
    return (x - mu) / sd


def make_model(name: str, seed: int):
    if name == "logistic":
        # Heavy L2. With ~200 rows and 15 features, anything looser fits noise.
        return LogisticRegression(C=0.05, max_iter=5000, solver="lbfgs")
    if name == "histgb":
        # ``max_features`` subsamples the candidate splits, which regularises a
        # boosted tree on 200 rows and -- the reason it is here rather than left
        # at 1.0 -- is the only stochastic element in this estimator. Without it
        # the three "seeds" would fit byte-identical models and the seed spread
        # would be a vacuous zero.
        return HistGradientBoostingClassifier(
            max_depth=3,
            max_iter=120,
            learning_rate=0.05,
            min_samples_leaf=10,
            l2_regularization=1.0,
            max_features=0.7,
            random_state=seed,
        )
    if name == "ridge":
        return Ridge(alpha=10.0)
    raise KeyError(f"unknown model {name!r}")


def fit_fold(
    name: str,
    seed: int,
    train_x: np.ndarray,
    train_y_cls: np.ndarray,
    train_y_diff: np.ndarray,
):
    """Fit once per fold. ``None`` marks a degenerate fold with no signal to fit.

    ``errstate`` silences spurious divide/overflow flags raised by the macOS
    Accelerate BLAS inside lbfgs's line search. The inputs are standardised and
    bounded (|x| < 7), lbfgs converges in ~10 iterations and the fitted
    coefficients are all under 0.3, so the flags do not describe the arithmetic
    that actually happened. ``metrics.alpha_beta`` suppresses the same class of
    noise for the same reason.
    """
    model = make_model(name, seed)
    with np.errstate(all="ignore"):
        if name == "ridge":
            model.fit(train_x, train_y_diff)
            return model
        if len(np.unique(train_y_cls)) < 2:
            return None
        model.fit(train_x, train_y_cls)
    return model


def predict_scores(name: str, model, test_x: np.ndarray) -> np.ndarray:
    """Per-row score: probability for classifiers, predicted excess for ridge."""
    if model is None:
        # No discriminative signal was available, so the model says nothing and
        # the tilt comes out zero -- i.e. the anchor.
        return np.full(len(test_x), 0.5)
    with np.errstate(all="ignore"):
        if name == "ridge":
            return model.predict(test_x)
        return model.predict_proba(test_x)[:, 1]


def scores_to_raw_tilt(name: str, scores: np.ndarray, live: np.ndarray) -> np.ndarray:
    """Map per-asset scores to an unprojected tilt vector over all four assets."""
    raw = np.zeros(len(ASSETS))
    if name == "ridge":
        centred = scores - scores.mean()
        raw[live] = GAIN_RIDGE * centred
    else:
        centred = scores - scores.mean()
        raw[live] = GAIN_CLS * centred
    return raw
