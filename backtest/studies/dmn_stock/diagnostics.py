#!/usr/bin/env python3
"""The diagnostics that decide whether a win or a loss means anything.

Two studies in this repo have already produced a model that looked like it was
working and was not. ``ML_ALLOCATOR_REPORT.md`` found a network that had
collapsed to equal weight and stopped responding to its inputs -- destroying any
single feature cost it at most 1.5% of its Sharpe. ``ML_RANKER_REPORT.md`` found
real signal (IC 0.057, t = 5.76) that a 9.9x-a-year book handed straight back to
the tape.

So the question "did the network learn to size?" is asked here directly, before
any performance number is quoted, by measuring how far the book it produced sits
from the equal weight it was initialised at:

    L1-from-uniform   sum_i |w_i - 1/K|            0 = equal weight, ~2 = one name
    effective N       1 / sum_i w_i^2              K = equal weight, 1 = one name
    top-5 share       weight in the five largest positions

A model whose L1-from-uniform is 0.05 has not learned to size, whatever its
Sharpe says, and the report must say so.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def concentration_frame(book_weights: dict[pd.Timestamp, pd.Series]) -> pd.DataFrame:
    """Per-decision-date dispersion of one book's weights."""
    rows: list[dict[str, object]] = []
    for date in sorted(book_weights):
        w = np.asarray(book_weights[date], dtype=float)
        w = w[w > 0]
        if not len(w):
            continue
        w = w / w.sum()
        k = len(w)
        order = np.sort(w)[::-1]
        rows.append({
            "date": pd.Timestamp(date),
            "n_names": k,
            "l1_from_uniform": float(np.abs(w - 1.0 / k).sum()),
            "effective_n": float(1.0 / np.square(w).sum()),
            "max_weight": float(order[0]),
            "top5_share": float(order[: min(5, k)].sum()),
        })
    return pd.DataFrame(rows)


def concentration_by_year(frame: pd.DataFrame) -> pd.DataFrame:
    """The same, aggregated per calendar year -- the table the report prints."""
    if frame.empty:
        return frame
    out = frame.copy()
    out["year"] = out["date"].dt.year
    grouped = out.groupby("year").agg(
        n_dates=("date", "size"),
        mean_names=("n_names", "mean"),
        l1_from_uniform=("l1_from_uniform", "mean"),
        effective_n=("effective_n", "mean"),
        max_weight=("max_weight", "mean"),
        top5_share=("top5_share", "mean"),
    ).reset_index()
    return grouped.round(4)


def weight_turnover(book_weights: dict[pd.Timestamp, pd.Series]) -> float:
    """One-way weight turnover per year, ignoring drift between rebalances.

    Not the engine's number -- the engine measures against weights that have
    drifted with returns since the last trade, which is strictly smaller. This
    one is comparable across books whose breadth differs, and is what the
    training loss actually penalised.
    """
    dates = sorted(book_weights)
    if len(dates) < 2:
        return float("nan")
    total = 0.0
    for prev, curr in zip(dates, dates[1:]):
        a, b = book_weights[prev], book_weights[curr]
        index = a.index.union(b.index)
        total += float((b.reindex(index).fillna(0.0)
                        - a.reindex(index).fillna(0.0)).abs().sum())
    years = (dates[-1] - dates[0]).days / 365.25
    return float(total / years) if years > 0 else float("nan")


def name_turnover(book_weights: dict[pd.Timestamp, pd.Series]) -> float:
    """Fraction of the book's *names* replaced per year -- the ranker's metric."""
    dates = sorted(book_weights)
    if len(dates) < 2:
        return float("nan")
    changes = []
    for prev, curr in zip(dates, dates[1:]):
        before, after = set(book_weights[prev].index), set(book_weights[curr].index)
        changes.append(len(after - before) / max(len(before), 1))
    years = (dates[-1] - dates[0]).days / 365.25
    return float(np.sum(changes) / years) if years > 0 else float("nan")


def sizing_ic(book_weights: dict[pd.Timestamp, pd.Series],
              forward: pd.DataFrame) -> pd.Series:
    """Spearman correlation of *weights* with forward returns, within the book.

    The sharpest test of whether the sizing head is doing anything: across the
    thirty names it already holds, does the network put more money on the ones
    that go up? A book that ranks the whole market well but sizes its own
    holdings at random scores zero here.
    """
    values: dict[pd.Timestamp, float] = {}
    for date in sorted(book_weights):
        if date not in forward.index:
            continue
        w = book_weights[date]
        fwd = forward.loc[date].reindex(w.index)
        joined = pd.concat([w.rename("w"), fwd.rename("r")], axis=1).dropna()
        if len(joined) < 5 or joined["w"].nunique() < 3:
            continue
        values[date] = float(joined["w"].corr(joined["r"], method="spearman"))
    return pd.Series(values, dtype=float).sort_index()


def ic_table(ic: pd.Series) -> pd.DataFrame:
    """Mean IC and its t-statistic, by year and overall."""
    if ic.empty:
        return pd.DataFrame(columns=["year", "n", "mean_ic", "t_stat", "hit_rate_pct"])
    rows: list[dict[str, object]] = []

    def add(label: object, series: pd.Series) -> None:
        clean = series.dropna()
        n = len(clean)
        if n == 0:
            return
        sd = float(clean.std(ddof=1)) if n > 1 else float("nan")
        t = float(clean.mean() / (sd / np.sqrt(n))) if sd and sd > 0 else float("nan")
        rows.append({"year": label, "n": n, "mean_ic": round(float(clean.mean()), 4),
                     "t_stat": round(t, 2) if np.isfinite(t) else None,
                     "hit_rate_pct": round(float((clean > 0).mean() * 100.0), 1)})

    for year, chunk in ic.groupby(ic.index.year):
        add(int(year), chunk)
    add("ALL", ic)
    return pd.DataFrame(rows)


def weight_vs_momentum_rank(book_weights: dict[pd.Timestamp, pd.Series],
                            candidate_order: dict[pd.Timestamp, list[str]]) -> pd.Series:
    """Spearman of assigned weight against the name's momentum rank in the book.

    +1 means the network simply re-expressed the momentum ordering it was handed;
    0 means it sized on something else. Either answer is interesting, and it is
    the difference between "learned sizing" and "learned to agree with the sort".
    """
    values: dict[pd.Timestamp, float] = {}
    for date, w in book_weights.items():
        order = candidate_order.get(date)
        if not order:
            continue
        rank = pd.Series({name: -i for i, name in enumerate(order)}, dtype=float)
        joined = pd.concat([w.rename("w"), rank.rename("mom_rank")], axis=1).dropna()
        if len(joined) < 5 or joined["w"].nunique() < 3:
            continue
        values[date] = float(joined["w"].corr(joined["mom_rank"], method="spearman"))
    return pd.Series(values, dtype=float).sort_index()
