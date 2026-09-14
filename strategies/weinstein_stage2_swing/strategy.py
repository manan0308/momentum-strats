#!/usr/bin/env python3
"""Weinstein Stage-2 breakout swing sleeve. A dedicated cross-sectional runner.

WHY THIS IS A RUNNER AND NOT A DROP-IN
--------------------------------------
The entry test is cross-sectional. ``backtest/wf_fable_swings.py::sig_stage2``
requires the stock's ``rs_lookback``-session return to beat the EQUAL-WEIGHT
RETURN OF THE WHOLE ELIGIBLE UNIVERSE over the same window
(``_ew_window_return``). The drop-in's event contract hands ``signal()`` one
symbol's ``hist`` and nothing else, so that benchmark is not reachable: there is
no universe in scope to average. Dropping the leg would turn a
relative-strength gate into an absolute one and change which bars fire.

The exit is now literal and causal. The engine retains the initial 3-ATR stop,
then confirms a close below the rolling 150-day SMA and sells at the next
available open. It has no synthetic profit target and no time limit. The source
study filled at the same close that revealed the breach; next-open execution is
the live-executable interpretation because that close is not known in advance.

THE RULE
--------
A Stage-2 transition in Weinstein's sense. Enter when, on the same session:

    * the close crosses UP through the 150-day SMA (it was at or below it
      yesterday);
    * that SMA is itself rising -- above where it stood 20 sessions ago;
    * the stock's ``rs_lookback``-session return beats the equal-weight
      universe's over the same window;
    * the 10-session average volume is above ``vol_x`` times the 60-session
      average -- the move comes with participation;
    * the name clears the liquidity floor (Rs 1 cr median 63-day turnover,
      price above Rs 20, at least 126 bars of history).

Position risk is 1% of NAV against a stop 3 ATR below entry, capped at 10% of
the book, with ten concurrent slots. Winners remain open until the causal
SMA150 exit; there is no target or maximum holding period.

WHAT IT EARNED
--------------
Older recorded returns used fixed-target/120-session proxy exits and are not
comparable with this repaired rule. A new strict-v2 walk-forward artifact must
be published before quoting performance for the literal strategy.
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

SLEEVE = "stage2"
DEFAULT_GRID = "rs_lookback=63,126;vol_x=1.2,1.3;target_r=1"
DEFAULT_OUT = "outputs/wf_swing_stage2"

PUBLISHED = (
    "strict-v2 continuous-live OOS 2012-01-02 -> 2026-07-24 with the literal "
    "SMA150 exit: top500 3.7411% CAGR / 0.3341 Sharpe / -41.2737% MaxDD; "
    "top750 2.7481% / 0.2572 / -50.6464%; "
    "top1000 4.6958% / 0.3772 / -48.8651%."
)


def command(grid: str, out: str, extra: list[str] | None = None) -> list[str]:
    """The exact ``wf_fable_swings.py`` invocation, run from ``backtest/``."""
    cmd = [sys.executable, "-u", "wf_fable_swings.py", "--sleeve", SLEEVE, "--out", out]
    if grid != DEFAULT_GRID:
        cmd += ["--grid", grid]
    cmd += list(extra or [])
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="weinstein_stage2_swing",
        description=__doc__.splitlines()[0],
        epilog=f"published run: {PUBLISHED}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--grid", default=DEFAULT_GRID,
                        help=f"walk-forward axes (default: {DEFAULT_GRID!r}, the "
                             "published grid; it brackets sw.py's own literal)")
    parser.add_argument("--universe", choices=DEDICATED_UNIVERSES, default="nifty500")
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help=f"output dir, relative to backtest/ (default: {DEFAULT_OUT})")
    parser.add_argument("--train-start", default="2014-01-01")
    parser.add_argument("--first-test-start", default="2017-01-01")
    parser.add_argument("--end", default="2026-07-24")
    parser.add_argument("--warmup-start", default="2013-01-01")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command that would run and exit")
    args = parser.parse_args()

    driver = BACKTEST / "wf_fable_swings.py"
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
    cmd = command(args.grid, args.out, wf_args)
    printable = " ".join(cmd[1:])
    if args.dry_run:
        print(f"cd {BACKTEST} && python3 {printable}")
        return 0
    final_out = (BACKTEST / args.out).resolve()
    try:
        with atomic_run_directory(final_out) as stage:
            staged_cmd = command(args.grid, str(stage), wf_args)
            print(f"running from {BACKTEST}: python3 {' '.join(staged_cmd[1:])}", flush=True)
            done = subprocess.run(staged_cmd, cwd=str(BACKTEST))
            if done.returncode:
                raise subprocess.CalledProcessError(done.returncode, staged_cmd)
            finalize_staged_run_v2(
                stage,
                "walkforward",
                producer="strategies/weinstein_stage2_swing/strategy.py",
                metadata={"publication": "dedicated-dispatcher"},
            )
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
