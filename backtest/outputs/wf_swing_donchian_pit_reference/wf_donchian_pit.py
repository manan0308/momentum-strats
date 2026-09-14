#!/usr/bin/env python3
"""Donchian breakout walk-forwarded on the PIT Nifty 500, the swing study's control.

``wf_all_market.py`` runs the Donchian family on the all-market top-500/750
panels over 2018-2026. The six FABLE swing sleeves run on the PIT Nifty 500 over
2017-2026. Comparing them directly would confound three changes at once — the
strategy, the panel and the window — so this script runs the engine's own
reference breakout under the *swing study's exact protocol*: same panel, same
universe filter, same folds, same costs, same ten slots.

It reuses ``wf_donchian``'s parameter object, signal cache and runner unchanged;
only the context is the PIT one.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
sys.path.insert(0, str(REPO / "backtest"))

import wf_family  # noqa: E402
from wf_donchian import (  # noqa: E402
    SLOTS,
    DonchianWfParams,
    SignalCache,
    donchian_runner,
    parse_grid,
)
from wf_family import add_common_args, build_context, walk_forward  # noqa: E402

import argparse  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_common_args(
        p, default_grid="lookback=20,55;trend_ma=100,200;target_r=2,3",
        default_rebalance="event",
    )
    args = p.parse_args()

    combos = parse_grid(args.grid)
    ctx = build_context(args)
    cache = SignalCache(ctx.store, ctx.sessions, ctx.universe)
    run = donchian_runner(cache, ctx.store, ctx.universe, ctx.settings)

    walk_forward(
        ctx, args,
        strategy="donchian_pit_walkforward",
        combos=combos,
        run=run,
        param_fields={"lookback": lambda q: q.lookback, "trend_ma": lambda q: q.trend_ma,
                      "target_r": lambda q: q.target_r},
        tie_break=lambda q: float(q.trend_ma),
        extra_summary=lambda: {
            "family": "donchian",
            "mode_note": (
                "event-driven replay, not a rebalanced book: entries at t+1, "
                f"stop/target/time exits, {SLOTS} concurrent slots"
            ),
            "slots": SLOTS,
            "note": "control run for the FABLE swing-sleeve study: the engine's own "
                    "breakout reference under the identical PIT protocol",
            "signals_built": cache.signal_counts(),
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
