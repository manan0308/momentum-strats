#!/usr/bin/env python3
"""Build the demo run directory from real index data, then render its report.

The demo is a fully-invested buy-and-hold of NIFTY_ALPHA50 (from
REPO/data/indices/NIFTY_ALPHA50.csv), expressed in the run-directory contract:

* equity_curve.csv — the index close rebased to 1.0
* trades.csv       — the same exposure sliced into consecutive month-long holds,
                     priced off actual index closes (illustrative, zero cost)
* summary.json     — metrics recomputed from that curve

It doubles as a usage example and as a real-data smoke test.

Usage: python3 make_demo.py [--index NIFTY_ALPHA50] [--out <run_dir>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Final, Sequence

import pandas as pd

import metrics as mx
from plot_report import generate_report
from runs import DEFAULT_INDICES_DIR, load_benchmark_close

DEMO_ROOT: Final[Path] = Path(__file__).resolve().parent / "demo"
DEMO_INDEX: Final[str] = "NIFTY_ALPHA50"
DEMO_BENCHMARKS: Final[tuple[str, ...]] = ("NIFTY500", "NIFTY50", "NIFTY_MIDCAP150")
ASSUMED_RISK_PCT: Final[float] = 5.0  # notional initial stop distance, for net_r only


def nav_from_close(close: pd.Series) -> pd.Series:
    """Rebase an index close series into a NAV series starting at 1.0."""
    nav = close / float(close.iloc[0])
    nav.name = "nav"
    return nav


def last_trading_day_per_month(close: pd.Series) -> pd.Series:
    """Closes on the final *traded* day of each month (not calendar month ends)."""
    positions = pd.Series(range(len(close)), index=close.index.to_period("M"))
    last_positions = positions.groupby(level=0).max().to_numpy()
    return close.iloc[last_positions]


def monthly_hold_trades(close: pd.Series, symbol: str) -> pd.DataFrame:
    """Slice a continuous long exposure into consecutive month-long holds.

    Each row buys at the previous month's close and sells at the current month's
    close, so chaining the rows reproduces the buy-and-hold curve exactly.
    """
    month_end = last_trading_day_per_month(close)
    if len(month_end) < 2:
        raise ValueError(f"{symbol}: need at least two month-end closes to build trades")

    entry_dates = [close.index[0], *month_end.index[:-1]]
    entry_prices = [float(close.iloc[0]), *month_end.iloc[:-1].astype(float)]
    exit_dates = list(month_end.index)
    exit_prices = [float(price) for price in month_end.to_numpy(dtype=float)]

    returns_pct = [
        (exit_price / entry_price - 1.0) * 100.0
        for entry_price, exit_price in zip(entry_prices, exit_prices)
    ]
    return pd.DataFrame(
        {
            "symbol": symbol,
            "strategy": f"{symbol}_MONTHLY_HOLD",
            "signal_date": [date.strftime("%Y-%m-%d") for date in entry_dates],
            "entry_date": [date.strftime("%Y-%m-%d") for date in entry_dates],
            "entry_price": [round(price, 2) for price in entry_prices],
            "exit_date": [date.strftime("%Y-%m-%d") for date in exit_dates],
            "exit_price": [round(price, 2) for price in exit_prices],
            "exit_reason": ["month_end_roll"] * len(exit_dates),
            # Keep enough precision for hundreds of monthly slices to chain
            # back to the source index NAV. Four decimals was adequate for the
            # old 2022+ demo window but drifted after the official 2003
            # backcast was restored.
            "net_return_pct": [round(value, 10) for value in returns_pct],
            "net_r": [round(value / ASSUMED_RISK_PCT, 10) for value in returns_pct],
        }
    )


def build_summary(nav: pd.Series, trades: pd.DataFrame, index_name: str) -> dict[str, object]:
    """summary.json for the demo run, with every number recomputed from the curve."""
    curve = mx.curve_metrics(nav, f"{index_name} buy & hold")
    stats = mx.trade_stats(trades)
    return {
        "strategy": f"{index_name}_BUYHOLD_DEMO",
        "mode": "demo",
        "start": curve.start,
        "end": curve.end,
        "universe": f"{index_name} index (single instrument)",
        "cost_bps": 0.0,
        "n_trades": stats.n_trades,
        "cagr_pct": round(curve.cagr_pct, 4),
        "sharpe": round(curve.sharpe, 4),
        "sortino": round(curve.sortino, 4),
        "max_drawdown_pct": round(curve.max_drawdown_pct, 4),
        "calmar": round(curve.calmar, 4),
        "win_rate_pct": round(stats.win_rate_pct, 4),
        "profit_factor": round(stats.profit_factor, 4),
        "exposure_avg": 1.0,
        "note": (
            "Demo run built by visualiser/make_demo.py from data/indices/"
            f"{index_name}.csv. Buy-and-hold of the index, zero costs; trades.csv "
            "is that exposure sliced into month-long holds at real index closes. "
            f"net_r assumes a notional {ASSUMED_RISK_PCT}% initial risk per trade."
        ),
    }


def write_run_dir(run_dir: Path, nav: pd.Series, trades: pd.DataFrame,
                  summary: dict[str, object]) -> Path:
    """Write equity_curve.csv, trades.csv and summary.json into `run_dir`."""
    run_dir.mkdir(parents=True, exist_ok=True)
    equity = nav.rename("nav").to_frame()
    equity.index.name = "date"
    equity.to_csv(run_dir / "equity_curve.csv", date_format="%Y-%m-%d",
                  float_format="%.10f")
    trades.to_csv(run_dir / "trades.csv", index=False)
    (run_dir / "summary.json").write_text(
        json.dumps(mx.json_safe(summary), indent=2), encoding="utf-8"
    )
    return run_dir


def build_demo(index_name: str = DEMO_INDEX, out_dir: Path | None = None,
               indices_dir: Path = DEFAULT_INDICES_DIR) -> Path:
    """Create the demo run directory and return its path."""
    close = load_benchmark_close(index_name, indices_dir)
    nav = nav_from_close(close)
    trades = monthly_hold_trades(close, index_name)
    summary = build_summary(nav, trades, index_name)
    run_dir = (out_dir or DEMO_ROOT / f"{index_name.lower()}_buyhold").resolve()
    return write_run_dir(run_dir, nav, trades, summary)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="make_demo.py",
        description="Build the demo run directory from real index data and report on it.",
    )
    parser.add_argument("--index", default=DEMO_INDEX, help=f"index name (default: {DEMO_INDEX})")
    parser.add_argument("--out", type=Path, default=None, help="demo run directory")
    parser.add_argument("--indices-dir", type=Path, default=DEFAULT_INDICES_DIR)
    parser.add_argument("--skip-report", action="store_true",
                        help="only write the run directory, do not render the report")
    args = parser.parse_args(argv)

    run_dir = build_demo(args.index, args.out, args.indices_dir)
    print(f"[visualiser] demo run directory: {run_dir}")
    for name in ("equity_curve.csv", "trades.csv", "summary.json"):
        path = run_dir / name
        print(f"  {name:20s} {path.stat().st_size / 1024:.1f} KB")

    if args.skip_report:
        return 0
    written = generate_report(
        run_dir=run_dir,
        benchmark_names=[name for name in DEMO_BENCHMARKS if name != args.index],
        out_dir=run_dir / "report",
        indices_dir=args.indices_dir,
    )
    print("[visualiser] demo report:")
    for name, path in written.items():
        print(f"  {name:26s} {path}  ({path.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
