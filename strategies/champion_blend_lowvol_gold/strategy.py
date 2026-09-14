#!/usr/bin/env python3
"""The champion blend: 60% momentum-low-volatility (MOMLOWVOL), 40% gold. NOT a drop-in -- and why.

WHY THIS IS A RUNNER AND NOT A DROP-IN
--------------------------------------
The drop-in contract (``results/record/provenance/PIPELINE.md`` §6) covers one
book over one universe. It explicitly does not cover multi-sleeve blends -- that
is ``backtest/combine/``'s job -- and it explicitly does not cover an instrument
outside the universe, which GOLDBEES is: ``view.eligible`` is the universe and a
``build()`` cannot reach past it.

This strategy needs both. Writing it as a drop-in would mean silently dropping
the gold leg, which is 40% of the portfolio and the entire reason the row has
the best Sharpe and the smallest drawdown in the repo. A file that did that
would print a number that is not this strategy. So this is a thin CLI over the
blender that actually produced the published run instead.

THE RULE
--------
Hold 60% of the portfolio in ``wf_mom_lowvol`` -- the walk-forward NAV of 12-1
momentum ranked inside the low-volatility half of the universe -- and 40% in
GOLDBEES, rebalanced back to those weights monthly at 10 bps.

Nothing is timed and nothing is predicted. The gold weight is constant.

THE POSTURE, IN THREE PARTS
---------------------------
1. The equity sleeve is a fold-causal, research-selected walk-forward estimate:
   ten folds, with parameters locked before each window opened. Repeated research
   on the full window means it is not an untouched holdout.
2. The blend is a fixed research-selected comparator, not a fold-causal jointly
   selected blend. Its 40% gold weight was fixed by hand over the whole
   2017-2026 window, not selected before each fold. Later walk-forward studies
   support a gold sleeve, but they produce different curves and do not turn this
   fixed-weight run into an out-of-sample result.
3. The combiner does let weights drift between monthly rebalances and charges
   those monthly trades. Its limitation is different: it combines two finished
   NAV/price curves instead of re-simulating the underlying equity and gold
   orders together at the blend's capital base. The 60% equity allocation is to
   that sleeve's NAV, including any cash inside it; it is not a claim of constant
   60% look-through stock exposure.

And the caveat that is not methodological at all: gold returned 17.34% at a 1.10
Sharpe over this window. This row is a bet that the last decade of gold
continues, and no walk-forward can test that -- the whole window is one regime
for the diversifying asset.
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

from artifact_contract import validate_run_dir  # noqa: E402
from pipeline.publication import atomic_run_directory  # noqa: E402

EQUITY_SLEEVE = "outputs/wf_mom_lowvol"
GOLD_ASSET = "index:ETF_GOLDBEES"
DEFAULT_OUT = "outputs/blend_momlowvol_gold40"

PUBLISHED = "25.24% CAGR / 1.769 Sharpe / -24.58% MaxDD, 2017-01-02 -> 2026-07-24"


def command(
    equity_w: float,
    gold_w: float,
    out: str,
    cost_bps: float,
    equity_sleeve: str = EQUITY_SLEEVE,
    *,
    allow_legacy_components: bool = False,
) -> list[str]:
    """The exact ``combine.py`` invocation, run from ``backtest/``."""
    cmd = [
        sys.executable,
        "combine/combine.py",
        "--component", f"MOMLOWVOL:{equity_sleeve}:{equity_w:g}",
        "--component", f"GOLD:{GOLD_ASSET}:{gold_w:g}",
        "--rebalance", "monthly",
        "--cost-bps", f"{cost_bps:g}",
        "--research-posture", "fixed-research-selected-comparator",
        "--out", out,
    ]
    if allow_legacy_components:
        cmd.append("--allow-legacy-components")
    return cmd


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="champion_blend_lowvol_gold",
        description=__doc__.splitlines()[0],
        epilog=f"published run: backtest/outputs/blend_momlowvol_gold40 -- {PUBLISHED}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--equity-weight", type=float, default=0.6,
                        help="share in the wf_mom_lowvol walk-forward NAV (default: 0.6)")
    parser.add_argument("--gold-weight", type=float, default=0.4,
                        help="share in GOLDBEES (default: 0.4, carried from wf_gold_overlay)")
    parser.add_argument("--cost-bps", type=float, default=10.0,
                        help="rebalance cost in bps (default: 10, the published setting)")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--equity-sleeve",
        help=(
            "equity run directory relative to backtest/; pass the newly published "
            "engine-v2 momentum-low-volatility run when producing a v2 blend"
        ),
    )
    source.add_argument(
        "--legacy-fixed-comparator",
        action="store_true",
        help=(
            "explicitly reproduce the historical fixed-40 comparator from "
            f"{EQUITY_SLEEVE}; this source is legacy-v1, not a v2 input"
        ),
    )
    parser.add_argument("--out", default=DEFAULT_OUT,
                        help=f"output dir, relative to backtest/ (default: {DEFAULT_OUT})")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command that would run and exit")
    args = parser.parse_args()

    total = args.equity_weight + args.gold_weight
    if abs(total - 1.0) > 1e-9:
        parser.error(f"weights must sum to 1.0, got {total:g}")

    equity_sleeve = EQUITY_SLEEVE if args.legacy_fixed_comparator else args.equity_sleeve
    assert equity_sleeve is not None
    sleeve = BACKTEST / equity_sleeve
    if not sleeve.is_dir():
        print(f"missing equity sleeve: {sleeve}", file=sys.stderr)
        print("run it first:  cd backtest && python3 wf_csmom_variants.py "
              "--family mom_lowvol --out outputs/wf_mom_lowvol", file=sys.stderr)
        return 2

    cmd = command(
        args.equity_weight,
        args.gold_weight,
        args.out,
        args.cost_bps,
        equity_sleeve,
        allow_legacy_components=args.legacy_fixed_comparator,
    )
    printable = " ".join(cmd[1:])
    if args.dry_run:
        print(f"cd {BACKTEST} && python3 {printable}")
        return 0
    final_out = (BACKTEST / args.out).resolve()
    try:
        with atomic_run_directory(final_out) as stage:
            staged_cmd = command(
                args.equity_weight,
                args.gold_weight,
                str(stage),
                args.cost_bps,
                equity_sleeve,
                allow_legacy_components=args.legacy_fixed_comparator,
            )
            print(f"running from {BACKTEST}: python3 {' '.join(staged_cmd[1:])}", flush=True)
            done = subprocess.run(staged_cmd, cwd=str(BACKTEST))
            if done.returncode:
                raise subprocess.CalledProcessError(done.returncode, staged_cmd)
            report = validate_run_dir(stage, "combine", compatibility="strict")
            if not report.ok:
                details = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
                raise RuntimeError(f"staged combine failed strict-v2 validation: {details}")
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
