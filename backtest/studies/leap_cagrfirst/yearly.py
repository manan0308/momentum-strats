#!/usr/bin/env python3
"""Calendar-year returns for a set of Leap-3 runs, side by side.

    python3 leap_cagrfirst/yearly.py wf_rotate3 wf_leap_cagrfirst_rotconc_sharpe

A CAGR hides which years produced it. Ten annual blind folds line up exactly
with calendar years here, so a year-by-year column is the most direct way to see
whether a config compounded or whether it had one enormous 2021.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine import yearly_returns  # noqa: E402

OUTPUTS = Path(__file__).resolve().parents[2] / "outputs"


def curve(directory: str) -> pd.Series:
    path = OUTPUTS / directory / "equity_curve.csv"
    return pd.read_csv(path, parse_dates=["date"]).set_index("date")["nav"]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("runs", nargs="+", help="output directory names under backtest/outputs")
    p.add_argument("--labels", default="", help="comma-separated display names")
    args = p.parse_args()

    labels = args.labels.split(",") if args.labels else args.runs
    if len(labels) != len(args.runs):
        raise SystemExit("--labels must have one entry per run")

    columns = {}
    for run, label in zip(args.runs, labels):
        table = yearly_returns(curve(run)).set_index("year")["net_return_pct"]
        columns[label] = table.round(1)
    frame = pd.DataFrame(columns)
    print(frame.to_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
