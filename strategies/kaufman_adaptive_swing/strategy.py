#!/usr/bin/env python3
"""Kaufman percentage swing chart, long only. NOT a drop-in -- and why.

WHY THIS IS A RUNNER AND NOT A DROP-IN
--------------------------------------
The exit is a RATCHETING level, and the event contract cannot hold one.

A Kaufman swing exit fires when the close falls ``pct`` below the highest point
reached SINCE THE UPSWING BEGAN. That reference moves up every time the stock
makes a new high inside the trade, so the exit level is a function of the whole
path from entry onward. The drop-in event contract asks ``signal()`` for a
single ``stop`` price fixed at signal time, and the engine never moves it. A
drop-in written against that contract would exit on a level set weeks earlier --
a different strategy that happens to enter on the same days.

The rule is also stateful in the other direction: whether today is an entry
depends on whether the swing is currently up or down, which depends on every
prior bar's swing state. ``strat_kaufman.build`` therefore works on the whole
panel at once and returns paired ``entry`` / ``exit`` masks, and
``wf_swing_methods.portfolio_sim`` walks them with ten slots competing for
capital. None of that survives translation into ``signal() -> {trigger, stop}``.

``backtest/wf_swing_methods.py`` also asserts the on-disk identity of every
strategy module it imports, precisely so the rule cannot quietly be restated
somewhere else. This file calls the study instead of copying it.

THE RULE (swing method 1)
-------------------------
Track a percentage swing chart on closing prices:

    * while the swing is DOWN, remember the lowest close seen. When the close
      rebounds ``pct`` above it, the swing turns UP -- that session is an ENTRY.
    * while the swing is UP, remember the highest close seen. When the close
      falls ``pct`` below it, the swing turns DOWN -- that session is an EXIT.

No trend filter, no volume condition, no target. Ten slots at 10% of NAV each;
when more names turn up than there are slots, the queue is first-come.

WHAT IT EARNED, AND THE WARNING SIGN
------------------------------------
The legacy-v1 fold-restart run measured 4.10% CAGR at a -61.8% drawdown -- the deepest of the seven swing methods
and roughly a third of the index's return. Worse, fold-causal parameter selection chose
``pct = 0.08`` in all ten folds, which is the EDGE of the grid: the gradient
pointed off the grid the entire way, so the search never found an interior
optimum and the published number is a boundary, not a peak.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKTEST = REPO / "backtest"
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from artifact_contract import finalize_staged_run_v2  # noqa: E402
from pipeline.publication import atomic_run_directory  # noqa: E402
from wf_family import DEDICATED_UNIVERSES  # noqa: E402

METHOD = "kaufman"
DEFAULT_GRID = "pct=0.03,0.05,0.08"
COSTS = "leaderboard"
DEFAULT_OUT = "outputs/wf_swingm_kaufman_leaderboard"

PUBLISHED = (
    "backtest/outputs/wf_swingm_kaufman_leaderboard -- 4.10% CAGR / 0.299 Sharpe / "
    "-61.78% MaxDD (legacy fold-restart diagnostic, 2017-01-02 -> 2026-07-24, "
    "983 trades; rerun for continuous-live v2)"
)


def command(grid: str, costs: str, out: str, extra: list[str] | None = None) -> list[str]:
    """The exact ``wf_swing_methods.py`` invocation, run from ``backtest/``."""
    cmd = [sys.executable, "wf_swing_methods.py", "--method", METHOD,
           "--costs", costs, "--out", out]
    if grid != DEFAULT_GRID:
        cmd += ["--grid", grid]
    cmd += list(extra or [])
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="kaufman_adaptive_swing",
        description=__doc__.splitlines()[0],
        epilog=f"published run: {PUBLISHED}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--grid", default=DEFAULT_GRID,
                        help=f"walk-forward axis (default: {DEFAULT_GRID!r}; note that "
                             "the published run chose its upper edge in 10/10 folds)")
    parser.add_argument("--universe", choices=DEDICATED_UNIVERSES, default="nifty500")
    parser.add_argument("--costs", default=COSTS, choices=("leaderboard", "native"),
                        help="'leaderboard' = Groww itemised + 5 bps, comparable with "
                             "every other row here; 'native' = the study's own "
                             "0.2%%/side (default: leaderboard)")
    parser.add_argument("--out", default=None,
                        help=f"output dir, relative to backtest/ (default: {DEFAULT_OUT})")
    parser.add_argument("--train-start", default="2014-01-01")
    parser.add_argument("--first-test-start", default="2017-01-01")
    parser.add_argument("--end", default="2026-07-24")
    parser.add_argument("--warmup-start", default="2013-01-01")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command that would run and exit")
    args = parser.parse_args()

    out = args.out or f"outputs/wf_swingm_{METHOD}_{args.costs}"
    driver = BACKTEST / "wf_swing_methods.py"
    if not driver.is_file():
        print(f"missing driver: {driver}", file=sys.stderr)
        return 2

    wf_args = [
        "--universe", args.universe,
        "--train-start", args.train_start,
        "--first-test-start", args.first_test_start,
        "--end", args.end,
        "--warmup-start", args.warmup_start,
    ]
    cmd = command(args.grid, args.costs, out, wf_args)
    printable = " ".join(cmd[1:])
    if args.dry_run:
        print(f"cd {BACKTEST} && python3 {printable}")
        return 0
    final_out = (BACKTEST / out).resolve()
    try:
        with atomic_run_directory(final_out) as stage:
            staged_cmd = command(args.grid, args.costs, str(stage), wf_args)
            print(f"running from {BACKTEST}: python3 {' '.join(staged_cmd[1:])}", flush=True)
            done = subprocess.run(staged_cmd, cwd=str(BACKTEST))
            if done.returncode:
                raise subprocess.CalledProcessError(done.returncode, staged_cmd)
            finalize_staged_run_v2(
                stage,
                "walkforward",
                producer="strategies/kaufman_adaptive_swing/strategy.py",
                metadata={"publication": "dedicated-dispatcher"},
            )
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
