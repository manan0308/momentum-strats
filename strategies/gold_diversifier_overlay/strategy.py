#!/usr/bin/env python3
"""Keep-winners rotation plus a constant gold weight. NOT a drop-in -- and why.

WHY THIS IS A RUNNER AND NOT A DROP-IN
--------------------------------------
The drop-in contract (``results/record/provenance/PIPELINE.md`` §6) names this
exact case as something it deliberately cannot express: "anything needing an
instrument outside the universe (the gold ETF overlay, for instance).
``view.eligible`` is the universe; a strategy cannot reach past it."

That is not a technicality here -- the gold leg is the strategy. The study gets
the ETF in through ``wf_family.build_context``'s ``extra_frames`` hook, which
loads ``ETF_GOLDBEES`` from ``data/db/indices.parquet`` onto the equity calendar and makes GOLDBEES
tradeable as a name. A drop-in has no such hook. Faking one by writing a
``build()`` that returns only the equity leg would produce the keep-winners
rotation, correctly costed and completely mislabelled.

THE RULE
--------
The equity leg is frozen, not searched: the keep-winners book at
``keep_rank=40, max_keep=5, book=10``, which is the combination
``wf_rotate3``'s walk-forward chose in all ten of its folds. Each month:

    1. rank the eligible names by the rotation score;
    2. keep up to 5 incumbents still inside the top 40, refill to 10 names;
    3. put ``gold_w`` of the portfolio in GOLDBEES and split the remaining
       ``1 - gold_w`` equally across whatever equity names survive the gate;
    4. gold is held at zero until GOLDBEES has 20 sessions of trading behind it,
       so the book never buys an ETF's first erratic weeks.

The only knob the walk-forward searches is ``gold_w``. ``gold_w = 0.0`` is in
the grid, so a fold that thinks gold does not pay can say so -- and the control
run at a pinned 0.0 reproduces ``wf_rotate3`` exactly (18.4843%), which is the
check that the overlay machinery is not changing the equity leg.

WHAT IT BOUGHT
--------------
In the fold-causal, research-selected walk-forward estimate, the overlay turns
18.48% / 0.97 / -37.6% into 16.96% / 1.22 / -25.5%. It
costs a point and a half of CAGR and buys twelve points of drawdown and a
quarter of a Sharpe. That is the trade, stated plainly; whether it is worth
taking is a risk preference, not a finding.

And the caveat that no walk-forward can test: gold returned 17.34% at a 1.10
Sharpe over this window. The entire research-selected span is one regime for the
diversifying asset.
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

DEFAULT_GRID = "gold_w=0.0,0.2,0.3,0.4"
EXTENDED_GRID = "gold_w=0.0,0.2,0.3,0.4,0.5,0.6"
DEFAULT_OUT = "outputs/wf_gold_overlay"

PUBLISHED = (
    "backtest/outputs/wf_gold_overlay -- 16.96% CAGR / 1.221 Sharpe / -25.52% MaxDD "
    "(fold-causal, research-selected walk-forward estimate, 2017-01-02 -> 2026-07-24)"
)


def command(grid: str, out: str, extra: list[str]) -> list[str]:
    """The exact ``wf_gold_overlay.py`` invocation, run from ``backtest/``."""
    return [sys.executable, "wf_gold_overlay.py", "--grid", grid, "--out", out, *extra]


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="gold_diversifier_overlay",
        description=__doc__.splitlines()[0],
        epilog=f"published run: {PUBLISHED}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--grid", default=DEFAULT_GRID,
                        help=f"gold-weight axis (default: {DEFAULT_GRID!r})")
    parser.add_argument("--universe", choices=DEDICATED_UNIVERSES, default="nifty500")
    parser.add_argument("--extended", action="store_true",
                        help=f"use the wider grid {EXTENDED_GRID!r}, which found the "
                             "interior optimum (run dir wf_gold_overlay_ext, 17.43%%/1.25)")
    parser.add_argument("--fixed", type=float, default=None, metavar="W",
                        help="pin one gold weight instead of searching; implies "
                             "--no-full-reference. W=0.0 is the control that reproduces "
                             "wf_rotate3")
    parser.add_argument("--out", default=None,
                        help=f"output dir, relative to backtest/ (default: {DEFAULT_OUT})")
    parser.add_argument("--train-start", default="2014-01-01")
    parser.add_argument("--first-test-start", default="2017-01-01")
    parser.add_argument("--end", default="2026-07-24")
    parser.add_argument("--warmup-start", default="2013-01-01")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command that would run and exit")
    args = parser.parse_args()

    extra: list[str] = []
    if args.fixed is not None:
        if not 0.0 <= args.fixed < 1.0:
            parser.error("--fixed must be in [0, 1)")
        grid = f"gold_w={args.fixed:g}"
        extra.append("--no-full-reference")
        out = args.out or f"outputs/wf_gold_overlay/fixed_gold{args.fixed:g}"
    else:
        grid = EXTENDED_GRID if args.extended else args.grid
        out = args.out or ("outputs/wf_gold_overlay_ext" if args.extended else DEFAULT_OUT)
    extra += [
        "--universe", args.universe,
        "--train-start", args.train_start,
        "--first-test-start", args.first_test_start,
        "--end", args.end,
        "--warmup-start", args.warmup_start,
    ]

    index_assets = REPO / "data" / "db" / "indices.parquet"
    if not index_assets.is_file():
        print(f"missing canonical index assets: {index_assets}", file=sys.stderr)
        return 2

    cmd = command(grid, out, extra)
    printable = " ".join(cmd[1:])
    if args.dry_run:
        print(f"cd {BACKTEST} && python3 {printable}")
        return 0
    final_out = (BACKTEST / out).resolve()
    try:
        with atomic_run_directory(final_out) as stage:
            staged_cmd = command(grid, str(stage), extra)
            print(f"running from {BACKTEST}: python3 {' '.join(staged_cmd[1:])}", flush=True)
            done = subprocess.run(staged_cmd, cwd=str(BACKTEST))
            if done.returncode:
                raise subprocess.CalledProcessError(done.returncode, staged_cmd)
            finalize_staged_run_v2(
                stage,
                "walkforward",
                producer="strategies/gold_diversifier_overlay/strategy.py",
                metadata={"publication": "dedicated-dispatcher"},
            )
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
