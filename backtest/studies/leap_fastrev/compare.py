#!/usr/bin/env python3
"""Collate the leap_fastrev walk-forward runs into one comparison table.

    python3 compare.py --root ../../outputs/wf_leap_fastrev

Reads each run's ``summary.json`` plus the repo's existing monthly baselines and
prints the markdown the report is built from. Nothing is recomputed here: this
only reads what the walk-forwards already wrote, so the table cannot disagree
with the runs it summarises.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

BASELINES: dict[str, tuple[str, str]] = {
    "rotation (monthly, repo baseline)": ("wf_rotate3", "monthly"),
    "naive momentum (monthly, repo baseline)": ("wf_momentum_pit", "monthly"),
    "RAM-15 (monthly, repo baseline)": ("wf_ram15", "monthly"),
}

RUNS: list[tuple[str, str]] = [
    ("WEEKLY reversion sleeve alone", "rev"),
    ("WEEKLY rotation alone, frozen 40/5/10", "rot"),
    ("WEEKLY rotation alone, keep-all 40/10/10", "rot_keep10"),
    ("WEEKLY static blend w_rev in {.2,.4}, frozen slow", "blend_static"),
    ("WEEKLY static blend w_rev in {0,.2,.4}, frozen slow", "blend_static_free"),
    ("WEEKLY CPD-gated blend, frozen slow", "blend_cpd"),
    ("WEEKLY static blend w_rev in {0,.2,.4}, keep-all slow", "blend_static_keep10"),
    ("WEEKLY CPD-gated blend, keep-all slow", "blend_cpd_keep10"),
    ("MONTHLY reversion sleeve alone", "rev_monthly"),
    ("MONTHLY static blend w_rev in {0,.2,.4}", "blend_static_monthly"),
    ("MONTHLY CPD-gated blend", "blend_cpd_monthly"),
]

COLUMNS: list[str] = [
    "strategy", "cagr_pct", "sharpe", "max_drawdown_pct", "calmar",
    "cagr_gross_pct", "cost_drag_pct_per_year", "turnover_annual_oos_mean",
    "hit_rate_pct", "n_trades", "win_rate_pct", "avg_win_pct", "avg_loss_pct",
    "profit_factor", "avg_hold_sessions",
]


def _row(label: str, summary: dict[str, Any]) -> dict[str, Any]:
    trades = summary.get("trade_diagnosis") or {}
    return {
        "strategy": label,
        "cagr_pct": summary.get("cagr_pct"),
        "sharpe": summary.get("sharpe"),
        "max_drawdown_pct": summary.get("max_drawdown_pct"),
        "calmar": summary.get("calmar"),
        "cagr_gross_pct": summary.get("cagr_gross_pct"),
        "cost_drag_pct_per_year": summary.get("cost_drag_pct_per_year"),
        "turnover_annual_oos_mean": summary.get("turnover_annual_oos_mean"),
        "hit_rate_pct": summary.get("oos_fold_hit_rate_pct"),
        "n_trades": trades.get("n_trades"),
        "win_rate_pct": trades.get("win_rate_pct"),
        "avg_win_pct": trades.get("avg_win_pct"),
        "avg_loss_pct": trades.get("avg_loss_pct"),
        "profit_factor": trades.get("profit_factor"),
        "avg_hold_sessions": trades.get("avg_hold_sessions"),
    }


def collect(root: Path, outputs: Path) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for label, (name, _cadence) in BASELINES.items():
        path = outputs / name / "summary.json"
        if path.exists():
            rows.append(_row(label, json.loads(path.read_text())))
    for label, name in RUNS:
        path = root / name / "summary.json"
        if not path.exists():
            print(f"  (missing: {name})")
            continue
        rows.append(_row(label, json.loads(path.read_text())))
    return pd.DataFrame(rows, columns=COLUMNS)


def fold_choices(root: Path, name: str) -> pd.DataFrame | None:
    path = root / name / "folds.csv"
    if not path.exists():
        return None
    keep = [
        "fold", "test_start", "n_rev", "max_hold", "w_rev", "cpd_lookback",
        "cpd_quantile", "oos_return_pct", "oos_max_drawdown_pct", "oos_turnover_annual",
    ]
    folds = pd.read_csv(path)
    return folds.loc[:, [c for c in keep if c in folds.columns]]


def cpd_firing(root: Path, name: str) -> pd.DataFrame | None:
    """Calendar-year firing rate of each changepoint gate the folds actually chose."""
    path = root / name / "cpd_trace.csv"
    if not path.exists():
        return None
    trace = pd.read_csv(path, parse_dates=["date"])
    trace["year"] = trace["date"].dt.year
    grouped = (
        trace.groupby(["cpd_lookback", "cpd_quantile", "year"])["fired"]
        .mean()
        .mul(100.0)
        .round(1)
        .reset_index()
    )
    return grouped.pivot(
        index=["cpd_lookback", "cpd_quantile"], columns="year", values="fired"
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", type=Path, default=Path("../../outputs/wf_leap_fastrev"))
    p.add_argument("--outputs", type=Path, default=Path("../../outputs"))
    args = p.parse_args()

    table = collect(args.root, args.outputs)
    print("\n## Stitched blind OOS 2017-01-02 -> 2026-07-24\n")
    print(table.to_markdown(index=False))

    for name in ("rev", "blend_static_free", "blend_cpd", "blend_static_keep10",
                 "blend_cpd_keep10", "rev_monthly", "blend_static_monthly",
                 "blend_cpd_monthly"):
        folds = fold_choices(args.root, name)
        if folds is not None:
            print(f"\n## Per-fold choices: {name}\n")
            print(folds.to_markdown(index=False))

    for name in ("blend_cpd", "blend_cpd_keep10", "blend_cpd_monthly"):
        firing = cpd_firing(args.root, name)
        if firing is not None:
            print(f"\n## CPD gate: % of OOS sessions in the high-reversion state, {name}\n")
            print(firing.to_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
