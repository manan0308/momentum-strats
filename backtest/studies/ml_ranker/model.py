#!/usr/bin/env python3
"""Expanding-window walk-forward learning-to-rank.

One retrain per January. Fold ``Y`` trains on every weekly cross-section whose
*label window has already closed* by 31 December ``Y-1``, then predicts the
twelve monthly decision dates of year ``Y`` and is never updated again inside
that year.

PURGING -- the detail that decides whether the study is honest
--------------------------------------------------------------
A sample dated 2016-12-09 carries a label built from returns through roughly
2017-01-10. Training on it and then testing on January 2017 hands the model the
answer to part of its own test. Folds are therefore cut on the label's *end*
date, not the sample's date, which silently discards the last 21 sessions of
every training window. ``tests.py`` asserts no training sample in any fold has
a label reaching into or past that fold's test window.

Two model families are fitted on identical folds and identical features:

  hgb    HistGradientBoostingRegressor -- the workhorse. Handles NaN natively,
         so a name missing its 252-day return is routed rather than dropped.
  ridge  a linear reference. If the gradient booster cannot beat a penalised
         linear model on the same inputs, its extra capacity is not earning
         anything, and that is worth knowing.

Both are averaged over several seeds. The allocator study that preceded this
one showed single-seed results moving by 0.29 Sharpe; one run is not a result.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

MODEL_KINDS: Final[tuple[str, ...]] = ("hgb", "ridge")
DEFAULT_SEEDS: Final[tuple[int, ...]] = (0, 1, 2)


def make_model(kind: str, seed: int) -> Any:
    """A fresh estimator. Hyper-parameters are fixed once, never tuned per fold."""
    if kind == "hgb":
        return HistGradientBoostingRegressor(
            loss="squared_error",
            max_iter=300,
            learning_rate=0.05,
            max_leaf_nodes=31,
            min_samples_leaf=200,
            l2_regularization=1.0,
            max_features=0.7,
            early_stopping=False,
            random_state=seed,
        )
    if kind == "ridge":
        return Ridge(alpha=100.0, random_state=seed)
    raise ValueError(f"unknown model kind {kind!r}; expected one of {MODEL_KINDS}")


def _design(table: pd.DataFrame, kind: str) -> np.ndarray:
    """Feature matrix. Ridge cannot take NaN; zero *is* the within-date mean."""
    values = table.to_numpy(np.float64)
    if kind == "ridge":
        values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    return values


@dataclass
class Fold:
    """One retrain: what it learned from, what it was then asked to predict."""

    year: int
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    train_dates: list[pd.Timestamp]
    test_dates: list[pd.Timestamp]
    n_train_rows: int
    last_train_label_end: pd.Timestamp | None
    models: list[Any] = field(default_factory=list)

    def as_row(self) -> dict[str, object]:
        return {
            "fold": self.year,
            "train_start": str(self.train_dates[0].date()) if self.train_dates else None,
            "train_end": str(self.train_end.date()),
            "last_train_label_end": (
                str(self.last_train_label_end.date()) if self.last_train_label_end else None
            ),
            "n_train_dates": len(self.train_dates),
            "n_train_rows": self.n_train_rows,
            "test_start": str(self.test_start.date()),
            "test_end": str(self.test_end.date()),
            "n_test_dates": len(self.test_dates),
        }


@dataclass
class WalkForward:
    """Predictions the portfolio may act on, plus the audit trail behind them."""

    kind: str
    seeds: tuple[int, ...]
    folds: list[Fold]
    predictions: dict[pd.Timestamp, pd.Series]
    #: decision date -> the last date any of its training labels could observe.
    trained_through: dict[pd.Timestamp, pd.Timestamp]

    def assert_causal(self) -> None:
        """No prediction may rest on information dated on or after its own date."""
        for date, through in self.trained_through.items():
            if through >= date:
                raise AssertionError(
                    f"prediction for {date.date()} used labels observing "
                    f"{through.date()} -- that is lookahead"
                )


def per_seed_predictions(
    table: pd.DataFrame, walk: WalkForward
) -> dict[int, dict[pd.Timestamp, pd.Series]]:
    """Re-read each seed's own predictions out of the already-fitted folds.

    The headline book is a seed ensemble. If a single seed's curve swings
    wildly around it, the ensemble is averaging noise and the study is a
    coin-flip dressed up as a finding -- which is exactly how the preceding
    allocator study's LSTM looked. Free to compute: the models are already fit.
    """
    dates = table.index.get_level_values("date")
    out: dict[int, dict[pd.Timestamp, pd.Series]] = {s: {} for s in walk.seeds}
    for fold in walk.folds:
        frame = table[dates.isin(pd.DatetimeIndex(fold.test_dates))]
        if frame.empty:
            continue
        design = _design(frame, walk.kind)
        for seed, estimator in zip(walk.seeds, fold.models):
            scored = pd.Series(estimator.predict(design), index=frame.index)
            for date, group in scored.groupby(level="date"):
                out[seed][pd.Timestamp(date)] = group.droplevel("date")
    return out


def build_folds(
    train_dates_all: Sequence[pd.Timestamp],
    test_dates_all: Sequence[pd.Timestamp],
    label_end: dict[pd.Timestamp, pd.Timestamp],
    first_test_year: int,
    train_start: pd.Timestamp,
) -> list[Fold]:
    """One fold per calendar year from ``first_test_year`` onward, train expanding."""
    train_idx = pd.DatetimeIndex(sorted(train_dates_all))
    test_idx = pd.DatetimeIndex(sorted(test_dates_all))
    years = sorted({int(d.year) for d in test_idx if d.year >= first_test_year})

    folds: list[Fold] = []
    for year in years:
        train_end = pd.Timestamp(year=year - 1, month=12, day=31)
        chosen = [
            d for d in train_idx
            if d >= train_start and label_end.get(d, d) <= train_end
        ]
        tests = [d for d in test_idx if d.year == year]
        if len(chosen) < 20 or not tests:
            continue
        folds.append(Fold(
            year=year,
            train_end=train_end,
            test_start=tests[0],
            test_end=tests[-1],
            train_dates=chosen,
            test_dates=tests,
            n_train_rows=0,
            last_train_label_end=max(label_end.get(d, d) for d in chosen),
        ))
    if not folds:
        raise ValueError("no fold had enough training cross-sections")
    return folds


def run_walk_forward(
    table: pd.DataFrame,
    labels: pd.Series,
    folds: list[Fold],
    kind: str,
    seeds: Sequence[int] = DEFAULT_SEEDS,
    verbose: bool = True,
) -> WalkForward:
    """Fit each fold, predict its test dates, keep the models for diagnostics."""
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

        design = _design(x_train, kind)
        target = y_train.to_numpy(np.float64)
        fold.models = []
        for seed in seeds:
            estimator = make_model(kind, seed)
            estimator.fit(design, target)
            fold.models.append(estimator)

        test_mask = dates.isin(pd.DatetimeIndex(fold.test_dates))
        x_test = table[test_mask]
        if len(x_test):
            preds = np.mean(
                [m.predict(_design(x_test, kind)) for m in fold.models], axis=0
            )
            scored = pd.Series(preds, index=x_test.index, name="pred")
            for date, group in scored.groupby(level="date"):
                stamp = pd.Timestamp(date)
                predictions[stamp] = group.droplevel("date")
                trained_through[stamp] = fold.last_train_label_end or fold.train_end
        if verbose:
            print(f"  [{kind}] {fold.year}: train {len(fold.train_dates)} dates / "
                  f"{fold.n_train_rows:,} rows through {fold.train_end.date()} "
                  f"-> {len(fold.test_dates)} decisions")

    result = WalkForward(kind=kind, seeds=seeds, folds=folds,
                         predictions=predictions, trained_through=trained_through)
    result.assert_causal()
    return result
