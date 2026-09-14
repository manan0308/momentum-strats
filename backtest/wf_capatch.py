#!/usr/bin/env python3
"""Re-run the two champion walk-forwards on the corporate-action-repaired prices.

    python3 wf_capatch.py --which mom_lowvol --out outputs/wf_mom_lowvol_capatch
    python3 wf_capatch.py --which rotate3    --out outputs/wf_rotate3_capatch
    python3 wf_capatch.py --which mom_lowvol --out /tmp/control --no-patch

This is a retired reproduction harness for the old per-symbol PIT/equities CSV
splice. Active strategy paths read the already repaired canonical
``data/db/all_market_adjusted.parquet`` and cannot be double-patched. This file
forces ``legacy_pit_prices=True`` so old published deltas remain reproducible,
but its outputs are explicitly legacy diagnostics.

Nothing in ``wf_csmom_variants``, ``wf_rotate3`` or ``wf_family`` is edited. Both
modules do ``from wf_ram15 import load_pit_price_store``, which binds a name in
each module, so the wrapper is installed on every module that holds one.

``--no-patch`` is the control: it installs the same wrapper with an empty factor
table and must reproduce the published baseline exactly. If it does not, the
difference is the harness, not the data, and no delta below can be trusted.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path
from typing import Callable, Final

import pandas as pd

HERE: Final[Path] = Path(__file__).resolve().parent
REPO: Final[Path] = HERE.parent
sys.path.insert(0, str(HERE))

PATCH_SCRIPT: Final[Path] = REPO / "data" / "tools" / "apply_pit_patches.py"


def _load_patch_module():
    """``data/tools/apply_pit_patches.py`` is a script, not a package - load it by path."""
    spec = importlib.util.spec_from_file_location("apply_pit_patches", PATCH_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {PATCH_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_wrapper(inner: Callable, patches: dict[str, list[tuple[pd.Timestamp, float]]], patch_frame):
    """``load_pit_price_store`` with the CA factors applied to the loaded panel.

    Patching after the tail splice is deliberate. ``_splice_tail`` scales the
    ``equities_csv`` tail onto the primary series using a reference bar in 2026,
    which sits after every ex-date in the table, so the splice ratio is the same
    before and after the repair and the tail stays on the primary's basis.
    """
    from data_api import OhlcvStore

    def wrapped(symbols, start, end, *args, **kwargs):
        # This entire module is an explicit legacy reproduction harness. The
        # default loader is canonical and must never receive these factors.
        kwargs["legacy_pit_prices"] = True
        store, stats = inner(symbols, start, end, *args, **kwargs)
        if not patches:
            return store, stats
        frames = {s: store.frame(s) for s in store.symbols}
        touched: list[str] = []
        bars = 0
        for symbol, events in patches.items():
            if symbol not in frames:
                continue
            patched, mask = patch_frame(frames[symbol], events)
            if mask.any():
                frames[symbol] = patched
                touched.append(symbol)
                bars += int(mask.sum())
        print(f"  CA patch: rescaled {bars:,} bars across {len(touched)} of "
              f"{len(patches)} patched symbols present in the panel")
        return OhlcvStore(frames, normalize=False), stats

    return wrapped


def install(patches, patch_frame) -> None:
    """Bind the wrapper everywhere a driver kept its own copy of the loader."""
    import wf_ram15

    inner = wf_ram15.load_pit_price_store
    wrapped = make_wrapper(inner, patches, patch_frame)

    import wf_family
    import wf_rotate3

    targets = [wf_ram15, wf_family, wf_rotate3]
    for module in targets:
        if getattr(module, "load_pit_price_store", None) is not inner:
            raise RuntimeError(f"{module.__name__} does not hold the expected loader")
    for module in targets:
        module.load_pit_price_store = wrapped


def _patches_for_mode(args_patch: bool, patch_module):
    """Compatibility gate: canonical inputs must never receive factors twice."""
    from data_sources import CANONICAL_PIT_CA_PATCHING

    if CANONICAL_PIT_CA_PATCHING:
        if not args_patch:
            raise ValueError(
                "--no-patch is unavailable: the canonical PIT loader is CA-patched by default"
            )
        return {}, True
    return (patch_module.load_patches() if args_patch else {}), False


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--which", required=True, choices=("mom_lowvol", "rotate3"))
    p.add_argument("--out", required=True)
    p.add_argument("--patch", action=argparse.BooleanOptionalAction, default=True,
                   help="--no-patch runs the unrepaired prices as a harness control")
    args = p.parse_args()

    patch_module = _load_patch_module()
    patches, already_canonical = _patches_for_mode(args.patch, patch_module)
    if args.patch and already_canonical:
        print("CA patch already present in canonical PIT loader; refusing to apply it twice")
    elif args.patch:
        events = sum(len(v) for v in patches.values())
        print(f"CA patch table: {events} factors across {len(patches)} symbols")
    else:
        print("CA patch DISABLED - this run is the control")
    install(patches, patch_module.patch_frame)

    if args.which == "mom_lowvol":
        import wf_csmom_variants as driver
        argv = ["wf_csmom_variants.py", "--family", "mom_lowvol", "--out", args.out]
    else:
        import wf_rotate3 as driver
        argv = ["wf_rotate3.py", "--out", args.out]

    sys.argv = argv
    return int(driver.main() or 0)


if __name__ == "__main__":
    raise SystemExit(main())
