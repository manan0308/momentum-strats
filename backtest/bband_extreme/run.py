#!/usr/bin/env python3
"""Run the weekly Bollinger-extreme study: the window table, then the grid.

    python3 backtest/bband_extreme/run.py                 # everything
    python3 backtest/bband_extreme/run.py --only A        # just the windows
    python3 backtest/bband_extreme/run.py --cells base sd2.0

Results land in ``backtest/outputs/bband_extreme/<cell>/`` with the repo's
standard output contract (``equity_curve.csv``, ``summary.json``, ``trades.csv``,
``exposure.csv``, ...), plus a study-level ``index.json`` and ``grid.csv`` that
``results/reports/BBAND_EXTREME_REPORT.md`` is written from.

PART A -- the windows
    The base spec, unchanged, over 6m / 1y / 2y / 5y ending 2026-07-24, plus the
    full panel from 2014 for context. The two short windows are computed because
    they were asked for and labelled because they are weather, not climate: a
    six-month CAGR is an annualised half-year and a single trade can carry it.

PART B -- the sleeves
    Four questions on the 5-year window: does the ambiguous ATR leg help, does
    extremity beat an ordinary breakout, do the exit knobs matter, and does
    letting winners run beat trimming them. Every cell is a full 5-year run.

    These are IN-SAMPLE. The whole grid sees the whole window, and the best row
    of it was chosen after looking. See the report's own framing and
    ``results/reports/SWING_METHODS_BLIND_REPORT.md`` §2 for what that is worth.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Final

import pandas as pd

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from data_api import load_index  # noqa: E402
from engine import benchmark_curve, performance_metrics  # noqa: E402
from pipeline.data import get_universe_loader  # noqa: E402

from bband_extreme.strategy import (  # noqa: E402
    BbandConfig,
    build_panels,
    build_signals,
    simulate,
    variant,
)

OUT_ROOT: Final[Path] = _BACKTEST / "outputs" / "bband_extreme"
END: Final[str] = "2026-07-24"
PANEL_START: Final[str] = "2014-01-01"
BENCHMARKS: Final[tuple[str, ...]] = ("NIFTY500", "NIFTY_MIDCAP150")

# Part A. Names are the output directory names.
WINDOWS: Final[tuple[tuple[str, str, str], ...]] = (
    ("6m", "2026-01-24", "weather, not climate"),
    ("1y", "2025-07-24", "weather, not climate"),
    ("2y", "2024-07-24", ""),
    ("5y", "2021-07-24", "the study's primary window"),
    ("full", PANEL_START, "whole panel, context only"),
)
PRIMARY_WINDOW: Final[str] = "5y"

# Part C. The cells the 5-year grid rewards, re-run PINNED over the whole panel.
# This is not a walk-forward and does not pretend to be one -- the cells were
# still chosen by looking at the 5-year window. It is the cheapest available
# check on whether the grid's ranking is a property of the rule or of 2021-2026.
ROBUSTNESS_CELLS: Final[tuple[str, ...]] = (
    "base", "sd2", "sd3", "trend45w", "trend70w", "trend_off", "atr_chandelier_2.5",
    "size_nav", "trim_quarterly",
)


def grid_cells(base: BbandConfig) -> list[BbandConfig]:
    """The Part-B sleeves. One cell per question, base reused where it coincides."""
    cells = [base]
    # 1. the ambiguous ATR leg, added as a Chandelier trail
    cells += [
        variant(base, "atr_chandelier_1.8", chandelier=True, atr_mult=1.8),
        variant(base, "atr_chandelier_2.5", chandelier=True, atr_mult=2.5),
    ]
    # 2. entry extremity: does "extreme" beat "ordinary breakout"?
    cells += [variant(base, f"sd{m:g}", sd_mult=m) for m in (2.0, 3.0, 4.5)]
    # 3a. trend stop, out to the end of the ladder: no trend leg at all
    cells += [variant(base, f"trend{w}w", trend_ma_weeks=w) for w in (21, 45, 70)]
    cells += [variant(base, "trend_off", use_trend_stop=False)]
    # 3b. initial stop
    cells += [variant(base, f"stop{int(p * 100)}", stop_pct=p) for p in (0.15, 0.30)]
    # 4. let winners run vs trim them back
    cells += [variant(base, "trim_quarterly", rebalance_quarterly=True)]
    # sizing variant the spec asked to be tracked alongside the literal reading
    cells += [variant(base, "size_nav", sizing="nav")]
    # book width, the one structural knob left
    cells += [variant(base, f"slots{n}", slots=n) for n in (15, 40)]
    return cells


def benchmark_row(name: str, sessions: pd.DatetimeIndex) -> dict[str, Any]:
    """Buy-and-hold metrics for one index over exactly these sessions."""
    curve, meta = benchmark_curve(load_index(name)["close"], sessions)
    nav = pd.Series(curve["nav"].to_numpy(), index=sessions).dropna()
    metrics = performance_metrics(nav)
    return {
        "name": name,
        "cagr_pct": metrics["cagr_pct"],
        "sharpe": metrics["sharpe"],
        "sortino": metrics["sortino"],
        "max_drawdown_pct": metrics["max_drawdown_pct"],
        "calmar": metrics["calmar"],
        **meta,
    }


def write_cell(result: Any, extra: dict[str, Any], out: Path, config: dict[str, Any]) -> None:
    """The house output contract, plus the one series it does not carry.

    ``exposure.csv`` is the invested fraction of NAV. Under fixed-rupee sizing
    that is NOT the same thing as how full the book is -- a 4%-of-original
    position is a smaller share of a grown NAV -- so slot occupancy is written
    beside it. Reading only one of the two makes the "time in market" question
    unanswerable.
    """
    result.write(out, config=config)
    occupancy = extra["occupancy"]
    pd.DataFrame(
        {
            "date": [str(pd.Timestamp(ts).date()) for ts in occupancy.index],
            "slot_occupancy": occupancy.to_numpy().round(6),
        }
    ).to_csv(out / "occupancy.csv", index=False)


def row_from(result: Any, extra: dict[str, Any], window: str, cell: str) -> dict[str, Any]:
    summary = result.summary()
    gross_cagr = summary.get("cagr_gross_pct")
    net_cagr = summary.get("cagr_pct")
    drag = (
        float(gross_cagr) - float(net_cagr)
        if gross_cagr is not None and net_cagr is not None
        else float("nan")
    )
    return {
        "window": window,
        "cell": cell,
        "spec": summary.get("spec", ""),
        "start": summary["start"],
        "end": summary["end"],
        "cagr_pct": net_cagr,
        "sharpe": summary["sharpe"],
        "sortino": summary["sortino"],
        "max_drawdown_pct": summary["max_drawdown_pct"],
        "calmar": summary["calmar"],
        "time_in_market_pct": summary.get("time_in_market_pct"),
        "slot_occupancy_pct": summary.get("slot_occupancy_pct"),
        "sessions_with_a_position_pct": summary.get("sessions_with_a_position_pct"),
        "n_entries": summary.get("n_entries"),
        "n_closed": summary.get("n_closed"),
        "n_open_at_end": summary.get("n_open_at_end"),
        "win_rate_pct": summary["win_rate_pct"],
        "profit_factor": summary["profit_factor"],
        "cagr_gross_pct": gross_cagr,
        "cost_drag_pp_per_yr": drag,
        "total_cost_pct": summary["total_cost_pct"],
        "total_cost_inr": summary["total_cost_inr"],
        "n_skipped_no_cash": summary.get("n_skipped_no_cash"),
        "exit_mix": extra["exit_mix"],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bband_extreme/run.py", description=__doc__.splitlines()[0])
    p.add_argument("--only", choices=["A", "B", "C"], default=None, help="run one part only")
    p.add_argument("--cells", nargs="*", default=None, help="restrict part B to these cells")
    p.add_argument("--end", default=END)
    args = p.parse_args(argv)

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.time()

    print(f"loading the PIT Nifty-500 panel ({PANEL_START} -> {args.end})")
    bundle = get_universe_loader("nifty500", PANEL_START, args.end, min_history_days=290)
    panels = build_panels(bundle, load_index("NIFTY500")["close"])
    print(f"  {len(panels.week_ends)} weekly bars, {panels.weekly_close.shape[1]} symbols")

    base = BbandConfig(label="base")
    rows: list[dict[str, Any]] = []
    benchmarks: dict[str, list[dict[str, Any]]] = {}

    # ------------------------------------------------------------------ A --- #
    if args.only in (None, "A"):
        print("\nPART A - the base spec over each window")
        signals = build_signals(panels, base)
        for name, start, note in WINDOWS:
            result, extra = simulate(panels, base, start, args.end, signals)
            out = OUT_ROOT / f"A_{name}_base"
            write_cell(result, extra, out, {"part": "A", "window": name, "note": note,
                                            "spec": base.describe()})
            row = row_from(result, extra, name, "base")
            row["note"] = note
            rows.append(row)
            sessions = pd.DatetimeIndex(pd.to_datetime(result.equity_curve()["date"]))
            benchmarks[name] = [benchmark_row(b, sessions) for b in BENCHMARKS]
            print(f"  {name:>4}  CAGR {row['cagr_pct']:7.2f}%  SR {row['sharpe']:5.2f}  "
                  f"DD {row['max_drawdown_pct']:7.2f}%  TIM {row['time_in_market_pct']:5.1f}%  "
                  f"trades {row['n_closed']:4d}")

    # ------------------------------------------------------------------ B --- #
    if args.only in (None, "B"):
        window_start = dict((n, s) for n, s, _ in WINDOWS)[PRIMARY_WINDOW]
        print(f"\nPART B - the sleeves, {PRIMARY_WINDOW} window from {window_start} (IN-SAMPLE)")
        cells = grid_cells(base)
        if args.cells:
            wanted = set(args.cells)
            cells = [c for c in cells if c.label in wanted]
        for cfg in cells:
            result, extra = simulate(panels, cfg, window_start, args.end)
            out = OUT_ROOT / f"B_{PRIMARY_WINDOW}_{cfg.label}"
            write_cell(result, extra, out, {"part": "B", "window": PRIMARY_WINDOW,
                                            "spec": cfg.describe()})
            row = row_from(result, extra, PRIMARY_WINDOW, cfg.label)
            rows.append(row)
            print(f"  {cfg.label:<20} CAGR {row['cagr_pct']:7.2f}%  SR {row['sharpe']:5.2f}  "
                  f"DD {row['max_drawdown_pct']:7.2f}%  Calmar {row['calmar'] or float('nan'):5.2f}  "
                  f"TIM {row['time_in_market_pct']:5.1f}%  trades {row['n_closed']:4d}")

    # ------------------------------------------------------------------ C --- #
    if args.only in (None, "C"):
        print("\nPART C - the same cells PINNED over the full panel (still not blind)")
        by_label = {c.label: c for c in grid_cells(base)}
        for label in ROBUSTNESS_CELLS:
            cfg = by_label[label]
            result, extra = simulate(panels, cfg, PANEL_START, args.end)
            out = OUT_ROOT / f"C_full_{label}"
            write_cell(result, extra, out,
                       {"part": "C", "window": "full", "spec": cfg.describe()})
            row = row_from(result, extra, "full", label)
            rows.append(row)
            print(f"  {label:<20} CAGR {row['cagr_pct']:7.2f}%  SR {row['sharpe']:5.2f}  "
                  f"DD {row['max_drawdown_pct']:7.2f}%  Calmar {row['calmar'] or float('nan'):5.2f}  "
                  f"TIM {row['time_in_market_pct']:5.1f}%  trades {row['n_closed']:4d}")

    frame = pd.DataFrame(rows)
    frame.to_csv(OUT_ROOT / "grid.csv", index=False)
    (OUT_ROOT / "index.json").write_text(
        json.dumps(
            {
                "generated": str(pd.Timestamp.utcnow()),
                "universe": bundle.label,
                "price_source": bundle.price_source,
                "capital": base.capital,
                "costs": "groww delivery + 5 bps slippage per side",
                "end": args.end,
                "windows": [{"name": n, "start": s, "note": note} for n, s, note in WINDOWS],
                "benchmarks": benchmarks,
                "rows": rows,
            },
            indent=2,
            default=str,
        )
        + "\n"
    )
    print(f"\nwrote {len(rows)} cells to {OUT_ROOT} in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
