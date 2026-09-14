#!/usr/bin/env python3
"""Per-fold deltas between a baseline walk-forward and its CA-repaired re-run.

    python3 compare_capatch.py outputs/wf_mom_lowvol outputs/wf_mom_lowvol_capatch

Reads the ``summary.json`` and ``config.json`` each driver writes and prints the
headline metrics side by side, then one row per fold. A fold that switched its
chosen parameter set is called out: that is the repair changing the *decision*,
not just the arithmetic, and it is the more interesting of the two effects.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HEADLINE = ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar",
            "n_trades", "win_rate_pct", "exposure_avg")


def read(directory: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    summary = json.loads((directory / "summary.json").read_text())
    config = json.loads((directory / "config.json").read_text())
    return summary, config


def dig(summary: dict[str, Any], key: str) -> float | None:
    """Headline metrics live under the stitched OOS block, whatever it is named."""
    for block in ("stitched_oos", "oos", "stitched"):
        node = summary.get(block)
        if isinstance(node, dict) and key in node:
            return float(node[key])
    value = summary.get(key)
    return None if value is None else float(value)


def choice(fold: dict[str, Any]) -> str:
    bits = [f"{k.removeprefix('chosen_')}={v}" for k, v in fold.items() if k.startswith("chosen_")]
    return ",".join(bits)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    base_dir, new_dir = Path(sys.argv[1]), Path(sys.argv[2])
    base_s, base_c = read(base_dir)
    new_s, new_c = read(new_dir)

    print(f"baseline : {base_dir}")
    print(f"repaired : {new_dir}\n")
    print(f"{'metric':<20}{'baseline':>12}{'repaired':>12}{'delta':>12}")
    for key in HEADLINE:
        a, b = dig(base_s, key), dig(new_s, key)
        if a is None or b is None:
            print(f"{key:<20}{'n/a':>12}{'n/a':>12}{'':>12}")
            continue
        print(f"{key:<20}{a:>12.4f}{b:>12.4f}{b - a:>+12.4f}")

    sub_a, sub_b = base_s.get("subslice", {}), new_s.get("subslice", {})
    if sub_a and sub_b:
        print(f"\nsub-slice {sub_a['start']} -> {sub_a['end']}")
        for key in ("cagr_pct", "sharpe", "max_drawdown_pct"):
            a, b = float(sub_a[key]), float(sub_b[key])
            print(f"{key:<20}{a:>12.4f}{b:>12.4f}{b - a:>+12.4f}")

    print(f"\n{'fold':<6}{'window':<26}{'base OOS%':>11}{'new OOS%':>11}{'delta':>9}  choice")
    switched = 0
    for fa, fb in zip(base_c["folds"], new_c["folds"]):
        ra, rb = float(fa["oos_return_pct"]), float(fb["oos_return_pct"])
        ca, cb = choice(fa), choice(fb)
        flag = "" if ca == cb else f"  CHANGED {ca} -> {cb}"
        switched += bool(flag)
        window = f"{fa['test_start']}..{fa['test_end']}"
        print(f"{fa['fold']:<6}{window:<26}{ra:>11.2f}{rb:>11.2f}{rb - ra:>+9.2f}  {cb}{flag}")
    print(f"\n{switched} of {len(base_c['folds'])} folds changed their chosen parameter set")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
