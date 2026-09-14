#!/usr/bin/env python3
"""Does the ranker rank? Information coefficients, decay, and what drives them.

A backtest curve answers "did this make money on this path". These answer "is
there signal", which is the question that generalises. Three measurements:

IC          Spearman correlation between the predicted ordering on a decision
            date and the ordering the next 21 sessions actually delivered. One
            number per decision date, aggregated per year with a t-statistic so
            a positive mean can be told apart from a positive accident.

IC decay    the same correlation against 5-, 10-, 21-, 42- and 63-session
            forward returns. A signal that peaks at its training horizon and
            fades smoothly is a signal; one that is flat across horizons is
            usually a slow-moving factor exposure wearing a costume.

Permutation Shuffle one feature *within each date* -- preserving its
importance  cross-sectional distribution but destroying which name holds which
            value -- re-predict, and see how much IC is lost. Shuffling within
            date rather than globally is what keeps the test honest: a global
            shuffle would also destroy the date-level distribution, and the
            model would lose IC for a reason that has nothing to do with the
            feature's content.
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import stats

IC_HORIZONS: tuple[int, ...] = (5, 10, 21, 42, 63)


def spearman_ic(scores: pd.Series, realised: pd.Series) -> float:
    """Rank correlation over one cross-section, NaN-safe."""
    joined = pd.concat([scores.rename("s"), realised.rename("r")], axis=1).dropna()
    if len(joined) < 20 or joined["s"].nunique() < 2 or joined["r"].nunique() < 2:
        return float("nan")
    return float(stats.spearmanr(joined["s"], joined["r"]).statistic)


def ic_series(
    scores: dict[pd.Timestamp, pd.Series],
    forward: pd.DataFrame,
) -> pd.Series:
    """One IC per decision date."""
    out: dict[pd.Timestamp, float] = {}
    for date, score in scores.items():
        if date not in forward.index:
            continue
        realised = forward.loc[date].reindex(score.index)
        out[date] = spearman_ic(score, realised)
    return pd.Series(out, name="ic").sort_index().dropna()


def ic_table(ic: pd.Series) -> pd.DataFrame:
    """Per-year mean IC, dispersion, hit rate and a t-statistic."""
    rows: list[dict[str, object]] = []
    for year, group in ic.groupby(ic.index.year):
        n = len(group)
        mean = float(group.mean())
        sd = float(group.std(ddof=1)) if n > 1 else float("nan")
        tstat = mean / (sd / np.sqrt(n)) if n > 1 and sd > 0 else float("nan")
        rows.append({
            "year": int(year), "n_dates": n,
            "mean_ic": round(mean, 4), "std_ic": round(sd, 4),
            "t_stat": round(tstat, 2) if np.isfinite(tstat) else None,
            "pct_positive": round(float((group > 0).mean() * 100.0), 1),
        })
    n = len(ic)
    mean = float(ic.mean())
    sd = float(ic.std(ddof=1))
    rows.append({
        "year": "ALL", "n_dates": n,
        "mean_ic": round(mean, 4), "std_ic": round(sd, 4),
        "t_stat": round(mean / (sd / np.sqrt(n)), 2) if sd > 0 else None,
        "pct_positive": round(float((ic > 0).mean() * 100.0), 1),
    })
    return pd.DataFrame(rows)


def ic_decay(
    scores: dict[pd.Timestamp, pd.Series],
    forwards: dict[int, pd.DataFrame],
) -> pd.DataFrame:
    """Mean IC against each forward horizon."""
    rows: list[dict[str, object]] = []
    for horizon in sorted(forwards):
        ic = ic_series(scores, forwards[horizon])
        n = len(ic)
        sd = float(ic.std(ddof=1)) if n > 1 else float("nan")
        rows.append({
            "horizon_sessions": horizon,
            "n_dates": n,
            "mean_ic": round(float(ic.mean()), 4),
            "t_stat": (round(float(ic.mean()) / (sd / np.sqrt(n)), 2)
                       if n > 1 and sd > 0 else None),
        })
    return pd.DataFrame(rows)


def feature_ic(
    table: pd.DataFrame,
    forward: pd.DataFrame,
    columns: Sequence[str],
    dates: Sequence[pd.Timestamp],
) -> pd.DataFrame:
    """Standalone IC of each input feature over the same decision dates."""
    wanted = pd.DatetimeIndex(sorted(dates))
    sub = table[table.index.get_level_values("date").isin(wanted)]
    rows: list[dict[str, object]] = []
    for column in columns:
        scores = {
            pd.Timestamp(date): group.droplevel("date")
            for date, group in sub[column].groupby(level="date")
        }
        ic = ic_series(scores, forward)
        n = len(ic)
        sd = float(ic.std(ddof=1)) if n > 1 else float("nan")
        rows.append({
            "feature": column,
            "mean_ic": round(float(ic.mean()), 4),
            "t_stat": (round(float(ic.mean()) / (sd / np.sqrt(n)), 2)
                       if n > 1 and sd > 0 else None),
        })
    return pd.DataFrame(rows).sort_values("mean_ic", ascending=False).reset_index(drop=True)


def decile_table(
    scores: dict[pd.Timestamp, pd.Series],
    forward: pd.DataFrame,
    n_buckets: int = 10,
    top_n: int = 20,
) -> pd.DataFrame:
    """Mean forward return by predicted decile, plus the slice actually traded.

    IC is a whole-cross-section statistic; a top-20 book lives in the extreme
    4% of it. A model can rank 460 names well on average and still have a bad
    top bucket, which is exactly the failure a portfolio would feel and an IC
    would hide. This table separates the two.
    """
    buckets: dict[int, list[float]] = {i: [] for i in range(n_buckets)}
    traded: list[float] = []
    for date, score in scores.items():
        if date not in forward.index:
            continue
        realised = forward.loc[date].reindex(score.index)
        joined = pd.concat([score.rename("s"), realised.rename("r")], axis=1).dropna()
        if len(joined) < n_buckets * 3:
            continue
        order = joined.sort_values("s", ascending=False)
        traded.append(float(order["r"].iloc[:top_n].mean()))
        labels = pd.qcut(order["s"].rank(method="first"), n_buckets,
                         labels=list(range(n_buckets))[::-1])
        for bucket, group in order.groupby(labels, observed=True):
            buckets[int(bucket)].append(float(group["r"].mean()))

    rows = [{
        "bucket": f"D{i + 1}" + (" (best)" if i == 0 else " (worst)" if i == n_buckets - 1 else ""),
        "n_dates": len(buckets[i]),
        "mean_fwd_21d_pct": round(float(np.mean(buckets[i])) * 100.0, 3) if buckets[i] else None,
    } for i in range(n_buckets)]
    rows.append({
        "bucket": f"top {top_n} (the book)",
        "n_dates": len(traded),
        "mean_fwd_21d_pct": round(float(np.mean(traded)) * 100.0, 3) if traded else None,
    })
    return pd.DataFrame(rows)


def pick_profile(
    picks: dict[pd.Timestamp, list[str]],
    table: pd.DataFrame,
    columns: Sequence[str],
) -> pd.DataFrame:
    """What kind of stock the book actually bought, in within-date rank terms.

    Every value is a centred cross-sectional rank, so 0 is the median name of
    that date and +0.5 is the top of the cross-section. Reading two models'
    profiles side by side says what the learning changed about the selection.
    """
    wanted = [(pd.Timestamp(d), s) for d, names in picks.items() for s in names]
    if not wanted:
        return pd.DataFrame(columns=["feature", "mean_rank_of_picks"])
    index = pd.MultiIndex.from_tuples(wanted, names=["date", "symbol"])
    held = table.reindex(index)[list(columns)]
    # The dispersion matters as much as the mean: a book averaging the median
    # rank could be genuinely mid-pack, or a barbell of extremes cancelling out.
    return pd.DataFrame({
        "feature": [c.removesuffix("_r") for c in columns],
        "mean_rank_of_picks": [round(float(held[c].mean()), 4) for c in columns],
        "std_rank_of_picks": [round(float(held[c].std()), 4) for c in columns],
    }).sort_values("mean_rank_of_picks", ascending=False).reset_index(drop=True)


def _predict(models: Sequence[Any], design: np.ndarray) -> np.ndarray:
    return np.mean([m.predict(design) for m in models], axis=0)


def permutation_importance(
    table: pd.DataFrame,
    folds: Sequence[Any],
    forward: pd.DataFrame,
    columns: Sequence[str],
    kind: str,
    n_repeats: int = 3,
    seed: int = 0,
) -> pd.DataFrame:
    """IC lost when each feature is scrambled within its own date."""
    from model import _design  # local import keeps the module import graph flat

    dates_all = table.index.get_level_values("date")
    rng = np.random.default_rng(seed)

    def scores_from(frame: pd.DataFrame, fold: Any) -> dict[pd.Timestamp, pd.Series]:
        preds = _predict(fold.models, _design(frame, kind))
        series = pd.Series(preds, index=frame.index)
        return {pd.Timestamp(d): g.droplevel("date") for d, g in series.groupby(level="date")}

    baseline: dict[pd.Timestamp, pd.Series] = {}
    fold_frames: list[tuple[Any, pd.DataFrame]] = []
    for fold in folds:
        frame = table[dates_all.isin(pd.DatetimeIndex(fold.test_dates))]
        if frame.empty:
            continue
        fold_frames.append((fold, frame))
        baseline.update(scores_from(frame, fold))
    base_ic = float(ic_series(baseline, forward).mean())

    rows: list[dict[str, object]] = []
    for i, column in enumerate(columns, 1):
        print(f"    permuting {i}/{len(columns)}: {column}", flush=True)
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
            drops.append(base_ic - float(ic_series(shuffled, forward).mean()))
        rows.append({
            "feature": column,
            "mean_ic_drop": round(float(np.mean(drops)), 5),
            "std_ic_drop": round(float(np.std(drops)), 5),
        })
    out = pd.DataFrame(rows).sort_values("mean_ic_drop", ascending=False).reset_index(drop=True)
    out.attrs["baseline_ic"] = base_ic
    return out
