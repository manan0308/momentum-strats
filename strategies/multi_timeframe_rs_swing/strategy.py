#!/usr/bin/env python3
"""Multi-timeframe alignment + relative strength + top sectors. NOT a drop-in -- why.

WHY THIS IS A RUNNER AND NOT A DROP-IN
--------------------------------------
Two of the three legs are cross-sectional and one is a signal-driven exit, and
the drop-in contract has room for none of them.

* The RS gate is a PERCENTILE across the whole cross-section: the stock's
  126-day return must sit at or above the ``rs_min`` quantile of every other
  name's. ``signal(symbol, hist, params)`` sees one symbol, so there is no
  cross-section to rank against.
* The sector gate needs equal-weight 63-day momentum for every sector, and then
  membership in the top ``top_k`` of them. That is the same problem again, plus
  a sector map.
* The exit is a mask, not a stop. ``strat_mtf.build_exit`` fires on a close
  below the 50- or 100-day SMA; the event engine's exits are a FIXED stop, a
  profit target in units of initial risk, and a time limit. There is no faithful
  translation, and an unfaithful one would change every trade's exit.

``backtest/wf_swing_methods.py`` additionally asserts the on-disk identity of
every strategy module it imports, so the rule cannot be restated anywhere
without the study refusing to run. That assertion is deliberate: it is what
stops the port from drifting into a reimplementation. This file honours it by
calling the study rather than copying it.

THE RULE (swing method 7)
-------------------------
Start from multi-timeframe alignment -- weekly, daily and short-term trends all
pointing the same way -- and enter either on a 20-day breakout or on the first
session the three timeframes agree (``entry_mode``). Then two gates:

    * cross-sectional relative strength: 126-day return at or above the 75th
      percentile of the universe;
    * sector: the name's sector must be in the top ``top_k`` by equal-weight
      63-day sector momentum. Unmapped names fall into "UNKNOWN", which is never
      ranked and so never passes.

Exit on a close below the 50- or 100-day SMA (``exit_mode``). Ten slots, 10% of
NAV each, ranked by 126-day return when more names qualify than there are slots.

THE FINDING, WHICH IS THE REASON TO KEEP IT
-------------------------------------------
The legacy-v1 study showed the largest honesty gap in the repo: 24.35% pinned against 6.22% with fold restarts.
The tuned cell the original study flagged as probable luck turns out to be real
-- and unfindable. Fold-causal parameter selection chose five different combinations across ten
folds and landed less than half the index. Quote 6.22%.

That historical figure used a static present-day sector map and is therefore a
non-causal diagnostic, not accurate causal research. The default runner now uses
the generation-bound hybrid sector asset: official dated classifications where
available and the user-authorized static-unsynchronised fallback elsewhere. It
runs the full window but labels the result ``noncausal-research``. The explicit
``--allow-static-sector-map`` switch remains a pure-static legacy diagnostic and
is never finalized as engine-v2.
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

METHOD = "mtfrs"
DEFAULT_GRID = "entry_mode=breakout20,fresh_align;exit_mode=sma50,sma100;top_k=3,5"
COSTS = "leaderboard"
DEFAULT_OUT = "outputs/wf_swingm_mtfrs_leaderboard"

PUBLISHED = (
    "backtest/outputs/wf_swingm_mtfrs_leaderboard -- 6.22% CAGR / 0.407 Sharpe / "
    "-43.87% MaxDD (legacy fold-restart diagnostic, 2017-01-02 -> 2026-07-24, "
    "446 trades; rerun for continuous-live v2)"
)


def command(
    grid: str,
    costs: str,
    out: str,
    *,
    train_start: str = "2014-01-01",
    first_test_start: str = "2017-01-01",
    end: str = "2026-07-24",
    warmup_start: str = "2013-01-01",
    universe: str = "nifty500",
    allow_static_sector_map: bool = False,
    sector_mode: str = "hybrid",
) -> list[str]:
    """The exact ``wf_swing_methods.py`` invocation, run from ``backtest/``."""
    cmd = [sys.executable, "wf_swing_methods.py", "--method", METHOD,
           "--costs", costs, "--out", out,
           "--universe", universe,
           "--train-start", train_start,
           "--first-test-start", first_test_start,
           "--end", end,
           "--warmup-start", warmup_start]
    if sector_mode != "hybrid":
        cmd += ["--sector-mode", sector_mode]
    if grid != DEFAULT_GRID:
        cmd += ["--grid", grid]
    if allow_static_sector_map:
        cmd += ["--allow-static-sector-map"]
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="multi_timeframe_rs_swing",
        description=__doc__.splitlines()[0],
        epilog=f"published run: {PUBLISHED}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--grid", default=DEFAULT_GRID,
                        help=f"walk-forward axes (default: {DEFAULT_GRID!r})")
    parser.add_argument("--universe", choices=DEDICATED_UNIVERSES, default="nifty500")
    parser.add_argument("--costs", default=COSTS, choices=("leaderboard", "native"),
                        help="'leaderboard' = Groww itemised + 5 bps, comparable with "
                             "every other row here; 'native' = the study's own "
                             "0.2%%/side (default: leaderboard)")
    parser.add_argument("--out", default=None,
                        help=f"output dir, relative to backtest/ (default: {DEFAULT_OUT})")
    parser.add_argument("--train-start", default="2014-01-01")
    parser.add_argument("--first-test-start", default="2017-01-01")
    parser.add_argument("--warmup-start", default="2013-01-01")
    parser.add_argument(
        "--end",
        default="2026-07-24",
        help="last scored session; hybrid sector history uses labelled static fallback",
    )
    parser.add_argument(
        "--allow-static-sector-map",
        action="store_true",
        help="allow static present-day sectors as a NONCAUSAL diagnostic; never v2",
    )
    parser.add_argument(
        "--sector-mode",
        choices=("hybrid", "official-pit"),
        default="hybrid",
        help=("full-history labelled fallback, or bounded exact official PIT "
              "Nifty500 classifications"),
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command that would run and exit")
    args = parser.parse_args()

    diagnostic_suffix = "_noncausal_diagnostic" if args.allow_static_sector_map else ""
    out = args.out or f"outputs/wf_swingm_{METHOD}_{args.costs}{diagnostic_suffix}"
    driver = BACKTEST / "wf_swing_methods.py"
    if not driver.is_file():
        print(f"missing driver: {driver}", file=sys.stderr)
        return 2

    cmd = command(
        args.grid,
        args.costs,
        out,
        train_start=args.train_start,
        first_test_start=args.first_test_start,
        end=args.end,
        warmup_start=args.warmup_start,
        universe=args.universe,
        allow_static_sector_map=args.allow_static_sector_map,
        sector_mode=args.sector_mode,
    )
    printable = " ".join(cmd[1:])
    if args.dry_run:
        print(f"cd {BACKTEST} && python3 {printable}")
        return 0
    final_out = (BACKTEST / out).resolve()
    try:
        with atomic_run_directory(final_out) as stage:
            staged_cmd = command(
                args.grid,
                args.costs,
                str(stage),
                train_start=args.train_start,
                first_test_start=args.first_test_start,
                end=args.end,
                warmup_start=args.warmup_start,
                universe=args.universe,
                allow_static_sector_map=args.allow_static_sector_map,
                sector_mode=args.sector_mode,
            )
            print(f"running from {BACKTEST}: python3 {' '.join(staged_cmd[1:])}", flush=True)
            done = subprocess.run(staged_cmd, cwd=str(BACKTEST))
            if done.returncode:
                raise subprocess.CalledProcessError(done.returncode, staged_cmd)
            if args.allow_static_sector_map:
                import json

                summary = json.loads((stage / "summary.json").read_text())
                if summary.get("data_posture") != "noncausal-diagnostic":
                    raise RuntimeError("static-sector run was not branded noncausal")
                (stage / "DIAGNOSTIC_ONLY.txt").write_text(
                    "NONCAUSAL DIAGNOSTIC: static present-day sector classifications.\n"
                    "This directory is intentionally not an engine-v2 publication.\n"
                )
            else:
                finalize_staged_run_v2(
                    stage,
                    "walkforward",
                    producer="strategies/multi_timeframe_rs_swing/strategy.py",
                    metadata={"publication": "dedicated-dispatcher"},
                )
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
