#!/usr/bin/env python3
"""Top-of-book training objectives for the v2 stock ranker.

WHY THIS FILE EXISTS
--------------------
``backtest/studies/ml_ranker`` trained ``HistGradientBoostingRegressor`` with a squared
error loss on the cross-sectional rank of the next-21-session return. That
objective spends its capacity where the density is -- the middle of a 460-name
cross-section -- and the report's §4.3 measured the consequence exactly: the
model's whole-cross-section decile spread beat plain 12-1 momentum (1.663 vs
1.403 points/month) while its **top-20 bucket was a dead heat** (2.594% vs
2.573%). A top-20 book lives in the extreme 4% of the cross-section, so the loss
was being minimised somewhere the portfolio never trades.

Three objectives are fitted here on identical folds, identical features and
identical seeds, so the only thing that varies between them is what the loss
cares about:

``reg``   the v1 objective, refitted inside this run rather than quoted from
          the v1 artefacts. Every v2-vs-v1 number in the report is therefore a
          same-run comparison, not a cross-run one.

``clf``   ``HistGradientBoostingClassifier`` on a binary label -- "does this
          name finish the next 21 sessions in the top decile of its own
          cross-section". Ranked by ``P(top decile)``. Log-loss on a 10%-prior
          binary target puts its gradient on the boundary between the top decile
          and everything else, which is roughly where the top-20 cut sits.

``rank``  ``lightgbm.LGBMRanker`` with the LambdaRank objective, one query group
          per date, NDCG truncated at 20. LambdaRank weights each pairwise swap
          by how much it would move NDCG@20, so a swap inside the top twenty
          counts for orders of magnitude more than a swap at rank 300. This is
          the objective that most literally matches the portfolio. It is skipped
          with a note if ``lightgbm`` is not importable.

THE TRAP BOTH OF THOSE FALL INTO, AND THE TWO REPAIRS
-----------------------------------------------------
``clf`` and ``rank`` share a defect that only shows up once you look at what
they buy. **P(top decile) is not E[return].** The names most likely to finish in
the top decile of a cross-section are the most volatile ones -- and they are
equally likely to finish in the bottom decile, which neither objective is told
about. A top-decile classifier and an NDCG@20 ranker both maximise a
right-tail hit rate, and the cheapest way to raise a right-tail hit rate is to
buy variance. This run measures it: both books land above the 85th percentile of
63-day volatility with a slightly *negative* momentum tilt, and both have a
negative out-of-sample IC.

So two more objectives are fitted, each attacking that specific defect:

``clf_tb``  the same classifier trained only on the **top and bottom** 20% of
            each cross-section, discarding the middle. Volatile names populate
            both classes, so variance no longer separates them and the model has
            to find something that distinguishes a winner from a loser rather
            than an extreme from an average. The middle is dropped by returning
            NaN, which the fold loop already filters.

``reg_w``   v1's squared-error on the centred rank, with **sample weights
            concentrated in both tails** (``1 + 4 * (2|rank|)^2``: 5x at either
            extreme, 1x at the median). This is the third repair v1's §9 listed.
            It keeps a symmetric, continuous target -- so it cannot buy variance
            -- while still spending most of its capacity where the book trades.

WHAT IS UNCHANGED FROM v1
-------------------------
The panel, the universe, the nineteen raw features and their thirty-eight
within-date views, the weekly training cadence, the monthly trading cadence, the
expanding-window annual retrain, and -- most importantly -- the purge on the
label's **end** date. All of that is imported from ``backtest/studies/ml_ranker`` rather
than copied, so it cannot drift.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

V1_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "ml_ranker"
sys.path.insert(0, str(V1_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from model import Fold, WalkForward, _design  # noqa: E402  (v1 module)

try:  # LambdaRank is optional; the study reports its absence rather than dying.
    import lightgbm as lgb

    HAVE_LIGHTGBM: Final[bool] = True
    LIGHTGBM_VERSION: Final[str] = str(lgb.__version__)
except ImportError:  # pragma: no cover - exercised only on a machine without it
    lgb = None  # type: ignore[assignment]
    HAVE_LIGHTGBM = False
    LIGHTGBM_VERSION = ""

#: Fraction of each cross-section the classifier calls "positive".
TOP_DECILE_Q: Final[float] = 0.90

#: Relevance grades for LambdaRank, as (quantile floor, grade). Deliberately
#: front-loaded: the top 5% of the cross-section is worth 15x the 60-80% band
#: under the default ``2**grade - 1`` gain, which is the point of using this
#: objective at all.
RANK_GRADES: Final[tuple[tuple[float, int], ...]] = (
    (0.95, 4), (0.90, 3), (0.80, 2), (0.60, 1), (0.00, 0),
)

#: NDCG truncation. The book holds 20 names, so swaps below rank 20 should not
#: drive the gradient; 30 leaves a little room for the buffer's exit zone.
NDCG_AT: Final[int] = 20
LAMBDA_TRUNCATION: Final[int] = 30

#: ``clf_tb`` keeps this fraction at each end of the cross-section and discards
#: the middle. 20% a side leaves 40% of the rows -- enough to train on, wide
#: enough that the two classes are not both dominated by the same volatile names.
TAIL_Q: Final[float] = 0.20

#: ``reg_w`` weight at the extremes of the cross-section, relative to the median.
TAIL_WEIGHT: Final[float] = 4.0

KINDS: Final[tuple[str, ...]] = ("reg", "clf", "rank", "clf_tb", "reg_w")

#: Objectives scored through ``predict_proba`` rather than ``predict``.
PROBABILITY_KINDS: Final[frozenset[str]] = frozenset({"clf", "clf_tb"})


# --------------------------------------------------------------------------- #
# labels
# --------------------------------------------------------------------------- #
def _by_date_pct(fwd: pd.DataFrame, index: pd.MultiIndex) -> pd.Series:
    """Forward return as a within-date percentile in ``[0, 1]``, NaN preserved.

    Shared by both new labels so they cannot disagree about what "top decile"
    means. The percentile is taken over exactly the names present in ``index``
    for that date -- i.e. the eligible cross-section, the same set the portfolio
    could have bought and the same set the features were standardised over.
    """
    dates = index.get_level_values("date")
    syms = index.get_level_values("symbol")
    row = fwd.index.get_indexer(pd.DatetimeIndex(dates))
    col = pd.Index(fwd.columns).get_indexer(syms)
    raw = np.full(len(index), np.nan)
    ok = (row >= 0) & (col >= 0)
    raw[ok] = fwd.to_numpy(np.float64)[row[ok], col[ok]]
    series = pd.Series(raw, index=index, name="fwd_ret")
    by_date = series.groupby(level="date")
    counts = by_date.transform("count").replace(0, np.nan)
    return ((by_date.rank() - 0.5) / counts).rename("pct")


def label_top_decile(fwd: pd.DataFrame, index: pd.MultiIndex,
                     q: float = TOP_DECILE_Q) -> pd.Series:
    """1 if the name finishes the horizon in the top ``1 - q`` of its own date.

    A cross-sectional definition, not an absolute one: in a month when every
    name fell, the least-bad decile is still the positive class. That is what a
    long-only book that must be fully invested actually needs to know.
    """
    pct = _by_date_pct(fwd, index)
    out = pd.Series(np.nan, index=index, name="label_top")
    live = pct.notna()
    out[live] = (pct[live] >= q).astype(float)
    return out


def label_grades(fwd: pd.DataFrame, index: pd.MultiIndex) -> pd.Series:
    """Integer relevance grades for LambdaRank, per ``RANK_GRADES``."""
    pct = _by_date_pct(fwd, index)
    out = pd.Series(np.nan, index=index, name="grade")
    live = pct.notna()
    grade = np.zeros(int(live.sum()), dtype=np.float64)
    values = pct[live].to_numpy(np.float64)
    for floor, g in RANK_GRADES:
        grade = np.where(values >= floor, np.maximum(grade, float(g)), grade)
    out[live] = grade
    return out


def label_top_vs_bottom(fwd: pd.DataFrame, index: pd.MultiIndex,
                        q: float = TAIL_Q) -> pd.Series:
    """1 for the best ``q``, 0 for the worst ``q``, NaN for the middle.

    Returning NaN for the middle is not a convenience -- it is the mechanism.
    ``run_walk_forward`` already drops rows whose label is NaN, so those samples
    never reach the model, and the classifier is asked to separate winners from
    losers rather than extremes from averages.
    """
    pct = _by_date_pct(fwd, index)
    out = pd.Series(np.nan, index=index, name="label_tb")
    out[pct >= 1.0 - q] = 1.0
    out[pct <= q] = 0.0
    return out


def sample_weights(kind: str, target: np.ndarray) -> np.ndarray | None:
    """Tail-concentrated weights for ``reg_w``; ``None`` (i.e. uniform) elsewhere.

    The target is a rank centred on zero in ``[-0.5, 0.5]``, so ``2 * |target|``
    is 0 at the median name and 1 at either extreme. Squaring it keeps the
    middle of the cross-section almost unweighted instead of merely
    under-weighted, which is the point: v1's loss was dominated by names the
    book will never hold in either direction.
    """
    if kind != "reg_w":
        return None
    return 1.0 + TAIL_WEIGHT * np.square(2.0 * np.abs(target))


def labels_for(kind: str, fwd: pd.DataFrame, index: pd.MultiIndex,
               rank_labels: pd.Series) -> pd.Series:
    """The target each objective trains on, all built from the same forward panel."""
    if kind in ("reg", "reg_w"):
        return rank_labels
    if kind == "clf":
        return label_top_decile(fwd, index)
    if kind == "clf_tb":
        return label_top_vs_bottom(fwd, index)
    if kind == "rank":
        return label_grades(fwd, index)
    raise ValueError(f"unknown objective {kind!r}; expected one of {KINDS}")


# --------------------------------------------------------------------------- #
# estimators
# --------------------------------------------------------------------------- #
def make_model(kind: str, seed: int) -> Any:
    """A fresh estimator. Capacity is held fixed across objectives on purpose.

    300 iterations, learning rate 0.05, 31 leaves, 200 samples per leaf, L2 1.0,
    70% of features per split -- identical to v1's regressor, and mapped onto
    LightGBM's names for the ranker. If v2 wins, it must be the loss function
    that won, not a bigger model.
    """
    if kind in ("reg", "reg_w"):
        return HistGradientBoostingRegressor(
            loss="squared_error", max_iter=300, learning_rate=0.05,
            max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
            max_features=0.7, early_stopping=False, random_state=seed,
        )
    if kind in PROBABILITY_KINDS:
        return HistGradientBoostingClassifier(
            loss="log_loss", max_iter=300, learning_rate=0.05,
            max_leaf_nodes=31, min_samples_leaf=200, l2_regularization=1.0,
            max_features=0.7, early_stopping=False, random_state=seed,
        )
    if kind == "rank":
        if not HAVE_LIGHTGBM:
            raise RuntimeError("lightgbm is not installed; the 'rank' objective is unavailable")
        return lgb.LGBMRanker(
            objective="lambdarank", n_estimators=300, learning_rate=0.05,
            num_leaves=31, min_child_samples=200, reg_lambda=1.0,
            colsample_bytree=0.7, subsample=1.0, random_state=seed,
            eval_at=[NDCG_AT], lambdarank_truncation_level=LAMBDA_TRUNCATION,
            n_jobs=-1, verbose=-1,
        )
    raise ValueError(f"unknown objective {kind!r}; expected one of {KINDS}")


def score(estimator: Any, kind: str, design: np.ndarray) -> np.ndarray:
    """The number the portfolio sorts on. Higher is better for every objective."""
    if kind in PROBABILITY_KINDS:
        return np.asarray(estimator.predict_proba(design)[:, 1], dtype=np.float64)
    return np.asarray(estimator.predict(design), dtype=np.float64)


def _group_sizes(frame: pd.DataFrame) -> np.ndarray:
    """Query-group sizes for LambdaRank: one group per decision date.

    ``build_sample_table`` emits rows date-block by date-block in ascending date
    order and every downstream filter preserves row order, so consecutive runs
    of the date level *are* the groups. Asserted rather than assumed, because a
    silently mis-aligned group array trains a ranker on nonsense that still
    produces a plausible-looking curve.
    """
    dates = frame.index.get_level_values("date").to_numpy()
    if len(dates) == 0:
        return np.zeros(0, dtype=np.int64)
    boundaries = np.flatnonzero(dates[1:] != dates[:-1]) + 1
    sizes = np.diff(np.concatenate([[0], boundaries, [len(dates)]]))
    starts = np.concatenate([[0], boundaries])
    if len(np.unique(dates[starts])) != len(starts):
        raise AssertionError(
            "sample table is not blocked by date -- LambdaRank groups would be wrong"
        )
    return sizes.astype(np.int64)


def _fit(estimator: Any, kind: str, frame: pd.DataFrame, target: np.ndarray) -> None:
    design = _design(frame, kind)
    if kind == "rank":
        estimator.fit(design, target.astype(int), group=_group_sizes(frame))
        return
    weights = sample_weights(kind, target)
    if weights is None:
        estimator.fit(design, target)
    else:
        estimator.fit(design, target, sample_weight=weights)


# --------------------------------------------------------------------------- #
# the fold loop
# --------------------------------------------------------------------------- #
def run_walk_forward(
    table: pd.DataFrame,
    labels: pd.Series,
    folds: list[Fold],
    kind: str,
    seeds: Sequence[int],
    verbose: bool = True,
) -> WalkForward:
    """Fit each fold, predict its own test dates, keep the models.

    Structurally identical to ``ml_ranker/model.py::run_walk_forward``; it exists
    separately only because a classifier is scored through ``predict_proba`` and
    a ranker needs a group array. The fold objects, the purge and the causality
    assertion are the v1 ones.
    """
    dates = table.index.get_level_values("date")
    predictions: dict[pd.Timestamp, pd.Series] = {}
    trained_through: dict[pd.Timestamp, pd.Timestamp] = {}
    seeds = tuple(seeds)

    for fold in folds:
        train_mask = dates.isin(pd.DatetimeIndex(fold.train_dates))
        x_train = table[train_mask]
        y_train = labels.reindex(x_train.index)
        keep = y_train.notna().to_numpy()
        x_train, y_train = x_train[keep], y_train[keep]
        fold.n_train_rows = int(len(x_train))

        target = y_train.to_numpy(np.float64)
        fold.models = []
        for seed in seeds:
            estimator = make_model(kind, seed)
            _fit(estimator, kind, x_train, target)
            fold.models.append(estimator)

        test_mask = dates.isin(pd.DatetimeIndex(fold.test_dates))
        x_test = table[test_mask]
        if len(x_test):
            design = _design(x_test, kind)
            # Averaging raw scores across seeds is only meaningful on a common
            # scale. Probabilities and rank scores from identically-configured
            # models on identical data share one; ranks would too, but averaging
            # scores keeps this identical to v1's ensembling.
            preds = np.mean([score(m, kind, design) for m in fold.models], axis=0)
            scored = pd.Series(preds, index=x_test.index, name="pred")
            for date, group in scored.groupby(level="date"):
                stamp = pd.Timestamp(date)
                predictions[stamp] = group.droplevel("date")
                trained_through[stamp] = fold.last_train_label_end or fold.train_end
        if verbose:
            pos = ""
            if kind in PROBABILITY_KINDS:
                pos = f", {float(np.nanmean(target)) * 100:.1f}% positive"
            print(f"  [{kind}] {fold.year}: train {len(fold.train_dates)} dates / "
                  f"{fold.n_train_rows:,} rows through {fold.train_end.date()}{pos} "
                  f"-> {len(fold.test_dates)} decisions", flush=True)

    result = WalkForward(kind=kind, seeds=seeds, folds=folds,
                         predictions=predictions, trained_through=trained_through)
    result.assert_causal()
    return result


def permutation_importance(
    table: pd.DataFrame,
    folds: Sequence[Fold],
    forward: pd.DataFrame,
    columns: Sequence[str],
    kind: str,
    n_repeats: int = 1,
    seed: int = 0,
) -> pd.DataFrame:
    """IC lost when each feature is scrambled *within its own date*.

    ``ml_ranker/diagnostics.py`` has this function already, but it scores through
    ``estimator.predict``, which for a classifier returns hard 0/1 class labels
    and would collapse the IC to noise for reasons that have nothing to do with
    the feature. This version routes through :func:`score`.

    Shuffling within date preserves the feature's cross-sectional distribution
    and destroys only which name holds which value, so the drop measures the
    feature's content rather than a distribution shift.
    """
    import diagnostics as D  # v1 module; local import keeps the import graph flat

    dates_all = table.index.get_level_values("date")
    rng = np.random.default_rng(seed)

    def scores_from(frame: pd.DataFrame, fold: Fold) -> dict[pd.Timestamp, pd.Series]:
        design = _design(frame, kind)
        preds = np.mean([score(m, kind, design) for m in fold.models], axis=0)
        series = pd.Series(preds, index=frame.index)
        return {pd.Timestamp(d): g.droplevel("date") for d, g in series.groupby(level="date")}

    baseline: dict[pd.Timestamp, pd.Series] = {}
    fold_frames: list[tuple[Fold, pd.DataFrame]] = []
    for fold in folds:
        frame = table[dates_all.isin(pd.DatetimeIndex(fold.test_dates))]
        if frame.empty:
            continue
        fold_frames.append((fold, frame))
        baseline.update(scores_from(frame, fold))
    base_ic = float(D.ic_series(baseline, forward).mean())

    rows: list[dict[str, object]] = []
    for column in columns:
        drops: list[float] = []
        for _ in range(n_repeats):
            shuffled: dict[pd.Timestamp, pd.Series] = {}
            for fold, frame in fold_frames:
                perturbed = frame.copy()
                values = perturbed[column].to_numpy(np.float64)
                positions = perturbed.index.get_level_values("date").to_numpy()
                for date in np.unique(positions):
                    rows_at = positions == date
                    block = values[rows_at]
                    values[rows_at] = block[rng.permutation(len(block))]
                perturbed[column] = values
                shuffled.update(scores_from(perturbed, fold))
            drops.append(base_ic - float(D.ic_series(shuffled, forward).mean()))
        rows.append({"feature": column, "mean_ic_drop": round(float(np.mean(drops)), 5)})
    out = pd.DataFrame(rows).sort_values("mean_ic_drop", ascending=False).reset_index(drop=True)
    out.attrs["baseline_ic"] = base_ic
    return out


def per_seed_predictions(
    table: pd.DataFrame, walk: WalkForward
) -> dict[int, dict[pd.Timestamp, pd.Series]]:
    """Each seed's own predictions, re-read out of the already-fitted folds."""
    dates = table.index.get_level_values("date")
    out: dict[int, dict[pd.Timestamp, pd.Series]] = {s: {} for s in walk.seeds}
    for fold in walk.folds:
        frame = table[dates.isin(pd.DatetimeIndex(fold.test_dates))]
        if frame.empty:
            continue
        design = _design(frame, walk.kind)
        for seed, estimator in zip(walk.seeds, fold.models):
            scored = pd.Series(score(estimator, walk.kind, design), index=frame.index)
            for date, group in scored.groupby(level="date"):
                out[seed][pd.Timestamp(date)] = group.droplevel("date")
    return out
