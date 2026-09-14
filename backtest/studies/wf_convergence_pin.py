#!/usr/bin/env python3
"""The convergence-pin protocol on ``mom_lowvol``, declared before it was run.

    python3 studies/wf_convergence_pin.py --out outputs/wf_convergence_pin

THE RULE, STATED BEFORE THE RUN
-------------------------------
``results/reports/ALPHA_SLEEVES_REPORT.md`` records that the searched ``mom_lowvol``
book returns 28.89% blind while the same book *pinned* at ``top_n=8,
vol_split=median`` returns 30.83% -- and that the 30.83% is not a blind number,
because the cell was chosen knowing the folds converged on it.

This file asks whether a rule that notices the convergence **using only folds
that have already closed** can capture any of that 1.94 points. The rule, fixed
here before the first run and not modified afterwards:

    Walk forward exactly as the house protocol does -- expanding train from
    2014-01-01, twelve-month blind folds from 2017-01-01, the cell chosen by
    train Sharpe with ties broken toward the wider book. Track the sequence of
    cells the search has chosen. Once the search has chosen the SAME cell in
    ``k`` consecutive folds, lock that cell for every remaining fold and stop
    searching.

``k`` is run at 2, 3 and 4. All three are reported. Nothing is selected from
among them: the point of running three is that picking the best would be the
exact sin the rule is meant to avoid.

Why this is blind: the pin fires on fold ``j+1`` using only the choices made in
folds ``j-k+1 .. j``, and each of those was itself made on training data that
closed before its own fold opened. No out-of-sample return enters the decision
at any point. A live investor running this protocol from 2017 would have held
exactly the books reported here.

What it cannot do, also stated in advance: the pin needs ``k`` folds of history
before it can fire, so the first ``k`` folds are always the searched book. If
the searched book's loss against the pinned one is concentrated in its opening
folds, this protocol cannot recover it, and the honest report of that is the
finding rather than a disappointment.

TOP-5, THE SECOND QUESTION
--------------------------
``wf_csmom_variants.FAMILIES['mom_lowvol'].default_grid`` is
``top_n=8,15,25;vol_split=median,tercile``. **``top_n=5`` has never been in it.**
The champion's own width was the narrowest cell the search was ever offered, so
"the search likes narrow books" has never been tested against a book narrower
than eight names. This file therefore runs the grid twice:

    narrow  = the published grid, ``top_n=8,15,25`` -- must reproduce 28.89%
    wide    = the same grid extended with ``top_n=5``

and additionally runs the pinned ``top_n=5, median`` book with no search at all,
as the like-for-like partner of the pinned ``top_n=8, median`` 30.83% row.

MECHANICS
---------
Every train and blind window for every cell is computed once and cached, then
each protocol is a different way of reading that same matrix. The protocols
therefore cannot differ by anything except which cell they hold: identical
prices, identical costs, identical fold edges, identical scorer. The searched
row is run as a control and must match ``outputs/wf_mom_lowvol/summary.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

import wf_csmom_variants as csmom  # noqa: E402
import wf_family  # noqa: E402
from engine import MarketView, PortfolioConfig, performance_metrics, run_portfolio_backtest  # noqa: E402
from wf_ram15 import _round_metrics, stitch  # noqa: E402

NARROW_GRID: Final[str] = "top_n=8,15,25;vol_split=median,tercile"
WIDE_GRID: Final[str] = "top_n=5,8,15,25;vol_split=median,tercile"
PIN_LENGTHS: Final[tuple[int, ...]] = (2, 3, 4)
SELECT_BY: Final[str] = "sharpe"


# --------------------------------------------------------------------------- #
# selection
# --------------------------------------------------------------------------- #
def score(nav: pd.Series) -> float:
    """Train Sharpe, with a non-finite score treated as unselectable."""
    if len(nav) < 2:
        return -1e9
    value = float(performance_metrics(nav).get(SELECT_BY, float("nan")))
    return value if np.isfinite(value) else -1e9


def search_choice(labels: Sequence[str], scores: dict[str, float],
                  widths: dict[str, float]) -> str:
    """The house selector: max train Sharpe, ties broken toward the wider book."""
    return max(labels, key=lambda lab: (scores[lab], widths[lab]))


def convergence_path(votes: Sequence[str], k: int) -> list[str]:
    """The declared rule applied to a sequence of per-fold search verdicts.

    ``votes[i]`` is what the unconstrained search would have chosen for fold
    ``i``. The pin fires the first time ``k`` consecutive votes agree, and from
    the fold *after* that run it holds the agreed cell forever. Everything the
    rule reads is strictly to the left of the fold it is deciding.
    """
    if k < 1:
        raise ValueError("k must be at least 1")
    held: list[str] = []
    locked: str | None = None
    for i, vote in enumerate(votes):
        if locked is not None:
            held.append(locked)
            continue
        held.append(vote)
        window = held[max(0, i - k + 1): i + 1]
        if len(window) == k and len(set(window)) == 1:
            locked = window[0]
    return held


# --------------------------------------------------------------------------- #
# the run matrix
# --------------------------------------------------------------------------- #
@dataclass
class Matrix:
    """Every train and blind NAV, for every cell, for every fold."""

    labels: list[str]
    params: dict[str, Any]
    widths: dict[str, float]
    folds: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]]
    train_score: list[dict[str, float]]
    oos_nav: list[dict[str, pd.Series]]
    full_nav: dict[str, pd.Series]

    def votes(self, labels: Sequence[str]) -> list[str]:
        return [search_choice(labels, s, self.widths) for s in self.train_score]

    def curve(self, held: Sequence[str]) -> pd.Series:
        return stitch([self.oos_nav[i][lab] for i, lab in enumerate(held)])


def build_matrix(ctx: wf_family.Context, args: argparse.Namespace) -> Matrix:
    family = csmom.FAMILIES["mom_lowvol"]
    combos = family.build(wf_family.parse_axes(WIDE_GRID, family.axes))
    for params in combos:
        csmom.validate(params)
    cache = csmom.FeatureCache()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"mom_lowvol_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )

        def weight_fn(view: MarketView) -> pd.Series:
            features = cache.features(view)
            if features.empty:
                return pd.Series(dtype=float)
            return family.weights(features, params)

        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=weight_fn, universe=ctx.universe, universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    labels = [p.label for p in combos]
    matrix = Matrix(
        labels=labels,
        params={p.label: p for p in combos},
        widths={p.label: float(p.top_n) for p in combos},
        folds=ctx.folds,
        train_score=[],
        oos_nav=[],
        full_nav={},
    )

    for i, (train_start, test_start, test_end) in enumerate(ctx.folds, 1):
        train_end = test_start - pd.Timedelta(days=1)
        scores = {p.label: score(run(p, train_start, train_end)) for p in combos}
        oos = {p.label: run(p, test_start, test_end) for p in combos}
        matrix.train_score.append(scores)
        matrix.oos_nav.append(oos)
        best = search_choice(labels, scores, matrix.widths)
        print(f"  fold {i}/{len(ctx.folds)} [{test_start.date()}..{test_end.date()}] "
              f"search -> {best} (train sharpe {scores[best]:.3f})")

    print("full-period curves (pinned books and the hindsight reference)")
    for p in combos:
        matrix.full_nav[p.label] = run(p, ctx.sessions[0], ctx.sessions[-1])
    print(f"  cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return matrix


# --------------------------------------------------------------------------- #
# protocols
# --------------------------------------------------------------------------- #
def protocol_rows(matrix: Matrix) -> list[dict[str, Any]]:
    """Every protocol this file declares, on both grids, in a fixed order."""
    grids = {
        "narrow": [lab for lab in matrix.labels if not lab.startswith("n5_")],
        "wide": list(matrix.labels),
    }
    rows: list[dict[str, Any]] = []
    for grid_name, labels in grids.items():
        votes = matrix.votes(labels)
        held_by_protocol: dict[str, list[str]] = {"searched": list(votes)}
        for k in PIN_LENGTHS:
            held_by_protocol[f"pin{k}"] = convergence_path(votes, k)
        for protocol, held in held_by_protocol.items():
            rows.append(_row(matrix, f"{grid_name}_{protocol}", held,
                             grid=grid_name, protocol=protocol, blind=True))

    # Pinned books: no search anywhere, the cell named in advance. Not blind --
    # the name is chosen knowing how the folds came out -- and labelled as such.
    for label in ("n5_median", "n8_median"):
        rows.append(_row(matrix, f"pinned_{label}", [label] * len(matrix.folds),
                         grid="-", protocol=f"pinned {label}", blind=False))
    return rows


def _row(matrix: Matrix, name: str, held: Sequence[str], *,
         grid: str, protocol: str, blind: bool) -> dict[str, Any]:
    curve = matrix.curve(held)
    fold_returns = [
        round(float(matrix.oos_nav[i][lab].iloc[-1] / matrix.oos_nav[i][lab].iloc[0] - 1.0) * 100.0, 2)
        for i, lab in enumerate(held)
    ]
    return {
        "name": name,
        "grid": grid,
        "protocol": protocol,
        "blind": blind,
        "held_by_fold": list(held),
        "distinct_cells": len(set(held)),
        "oos_fold_returns_pct": fold_returns,
        "folds_up": int(sum(1 for r in fold_returns if r > 0.0)),
        **_round_metrics(curve),
        "_curve": curve,
    }


def paired_t(a: Sequence[float], b: Sequence[float]) -> tuple[float, float]:
    """Mean difference in percentage points and its paired t, ``a - b``."""
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    if len(d) < 2 or d.std(ddof=1) == 0.0:
        return float(d.mean()), float("nan")
    return float(d.mean()), float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(p, default_grid=WIDE_GRID)
    args = p.parse_args()
    args.grid = WIDE_GRID
    args.full_reference = False   # the matrix already holds every full-period curve

    started = time.time()
    ctx = wf_family.build_context(args)
    matrix = build_matrix(ctx, args)
    rows = protocol_rows(matrix)

    args.out.mkdir(parents=True, exist_ok=True)
    baseline = next(r for r in rows if r["name"] == "narrow_searched")
    table: list[dict[str, Any]] = []
    for row in rows:
        curve: pd.Series = row.pop("_curve")
        out = args.out / row["name"]
        out.mkdir(parents=True, exist_ok=True)
        frame = curve.rename_axis("date").reset_index()
        frame.columns = ["date", "nav"]
        frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
        frame.to_csv(out / "equity_curve.csv", index=False)
        mean_diff, t = paired_t(row["oos_fold_returns_pct"], baseline["oos_fold_returns_pct"])
        row["mean_fold_diff_vs_searched_pp"] = round(mean_diff, 2)
        row["t_vs_searched"] = None if not np.isfinite(t) else round(t, 2)
        (out / "summary.json").write_text(json.dumps(row, indent=2))
        table.append(row)
        print(f"{row['name']:<24} CAGR {row['cagr_pct']:>6.2f}%  Sharpe {row['sharpe']:>5.2f}  "
              f"MaxDD {row['max_drawdown_pct']:>7.2f}%  cells {row['distinct_cells']}")

    full_dir = args.out / "full_period_curves"
    full_dir.mkdir(parents=True, exist_ok=True)
    for label, nav in matrix.full_nav.items():
        frame = nav.rename_axis("date").reset_index()
        frame.columns = ["date", "nav"]
        frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
        frame.to_csv(full_dir / f"{label}.csv", index=False)

    hindsight = max(
        ((lab, performance_metrics(nav)) for lab, nav in matrix.full_nav.items()),
        key=lambda item: item[1]["sharpe"],
    )
    manifest = {
        "declared_rule": __doc__.split("THE RULE, STATED BEFORE THE RUN")[1].split("TOP-5")[0].strip(),
        "narrow_grid": NARROW_GRID,
        "wide_grid": WIDE_GRID,
        "pin_lengths": list(PIN_LENGTHS),
        "select_by": SELECT_BY,
        "folds": [[str(a.date()), str(b.date()), str(c.date())] for a, b, c in matrix.folds],
        "train_sharpe_by_fold": [
            {lab: round(s[lab], 4) for lab in matrix.labels} for s in matrix.train_score
        ],
        "full_period_metrics": {
            lab: _round_metrics(nav) for lab, nav in matrix.full_nav.items()
        },
        # The three years the blind window never sees. A cell that wins only
        # inside 2017-2026 and loses over 2014-2016 is a period artefact, and
        # this is where that shows up.
        "pre_blind_2014_2016_metrics": {
            lab: _round_metrics(nav.loc[:"2016-12-31"]) for lab, nav in matrix.full_nav.items()
        },
        "hindsight_best_by_train_sharpe": {"cell": hindsight[0],
                                           **{k: round(v, 4) for k, v in hindsight[1].items()}},
        "protocols": table,
        "runtime_seconds": round(time.time() - started, 1),
    }
    (args.out / "protocols.json").write_text(json.dumps(manifest, indent=2, default=str))
    pd.DataFrame([
        {k: (";".join(map(str, v)) if isinstance(v, list) else v)
         for k, v in row.items()} for row in table
    ]).to_csv(args.out / "protocols.csv", index=False)
    print(f"\nwrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
