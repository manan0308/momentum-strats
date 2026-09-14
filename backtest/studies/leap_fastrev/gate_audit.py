#!/usr/bin/env python3
"""Audit the changepoint gate: when did it fire, and did the tilt it triggers pay?

    python3 gate_audit.py --root ../../outputs/wf_leap_fastrev

Three questions, in order of how much they are worth:

1. **Did it fire on the regime breaks we already know about?** Firing episodes
   are printed with their dates, so Covid / 2018 / 2022 can be checked by eye
   rather than taken on faith.
2. **Does a high gate predict anything?** The gate's severity at ``t`` is built
   from returns THROUGH ``t``, so bucketing day ``t``'s return by the gate's
   day-``t`` state is contemporaneous and tells you nothing you could have
   traded - a bad day makes the gate fire, and then gets attributed to the gate
   having fired. Both alignments are printed side by side precisely so that
   trap is visible; only the lagged one is a claim about the future.
3. **Was tilting toward reversion the right response?** The CPD blend, the
   static blend and the slow book alone are compared inside the fired regime.
   If the slow book alone loses least there, the detector may be right and the
   prescription still wrong.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

TRADING_DAYS = 252.0


def _returns(path: Path) -> pd.Series:
    nav = pd.read_csv(path, parse_dates=["date"]).set_index("date")["nav"]
    return nav.pct_change().dropna()


def _annualised(returns: pd.Series, mask: pd.Series) -> float:
    picked = returns[mask]
    if picked.empty:
        return float("nan")
    return float((1.0 + picked).prod() ** (TRADING_DAYS / len(picked)) - 1.0) * 100.0


def firing_episodes(trace: pd.DataFrame, lookback: int, quantile: float,
                    min_sessions: int) -> pd.DataFrame:
    rows = trace[
        (trace["cpd_lookback"] == lookback) & (trace["cpd_quantile"] == quantile)
    ].sort_values("date").reset_index(drop=True)
    block = (rows["fired"] != rows["fired"].shift()).cumsum()
    episodes = (
        rows[rows["fired"]]
        .groupby(block)
        .agg(start=("date", "min"), end=("date", "max"), sessions=("date", "size"))
    )
    return episodes[episodes["sessions"] >= min_sessions].sort_values("start")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", type=Path, default=Path("../../outputs/wf_leap_fastrev"))
    p.add_argument("--run", default="blend_cpd_keep10")
    p.add_argument("--lookback", type=int, default=63)
    p.add_argument("--quantile", type=float, default=0.85)
    p.add_argument("--min-episode", type=int, default=8)
    args = p.parse_args()

    trace = pd.read_csv(args.root / args.run / "cpd_trace.csv", parse_dates=["date"])

    print(f"## Firing episodes >= {args.min_episode} sessions "
          f"(lookback {args.lookback}, quantile {args.quantile})\n")
    episodes = firing_episodes(trace, args.lookback, args.quantile, args.min_episode)
    for row in episodes.itertuples():
        print(f"  {row.start.date()} -> {row.end.date()}  ({row.sessions} sessions)")

    print("\n## Yearly share of OOS sessions in the high-reversion state\n")
    yearly = trace.copy()
    yearly["year"] = yearly["date"].dt.year
    print(
        yearly.groupby(["cpd_lookback", "cpd_quantile", "year"])["fired"]
        .mean().mul(100.0).round(1).reset_index()
        .pivot(index=["cpd_lookback", "cpd_quantile"], columns="year", values="fired")
        .to_markdown()
    )

    curves = {
        "CPD blend": args.root / args.run / "equity_curve.csv",
        "static blend": args.root / "blend_static_keep10" / "equity_curve.csv",
        "slow book alone": args.root / "rot_keep10" / "equity_curve.csv",
    }
    series = {k: _returns(v) for k, v in curves.items() if v.exists()}
    gate = (
        trace[(trace["cpd_lookback"] == args.lookback)
              & (trace["cpd_quantile"] == args.quantile)]
        .set_index("date")["fired"].astype(bool)
    )
    index = gate.index
    for name in series:
        index = index.intersection(series[name].index)

    print("\n## Annualised return by gate state\n")
    aligned = {
        "contemporaneous (gate_t vs return_t) - NOT tradable": gate.reindex(index),
        "tradable (gate_t vs return_t+1)": gate.reindex(index).shift(1).fillna(False).astype(bool),
    }
    for label, state in aligned.items():
        print(f"### {label}\n")
        header = f"| regime | sessions | " + " | ".join(series) + " |"
        print(header)
        print("|" + "---|" * (2 + len(series)))
        for regime, mask in (("gate HIGH", state), ("gate low", ~state)):
            cells = " | ".join(
                f"{_annualised(series[n].reindex(index), mask):.1f}%" for n in series
            )
            print(f"| {regime} | {int(mask.sum())} | {cells} |")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
