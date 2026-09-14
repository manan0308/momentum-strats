#!/usr/bin/env python3
"""Regenerate the columbia `dhan_nifty500` price store from `equities_csv`.

`data/equities_nifty500_csv/` used to hold 895 real copies of the PIT-Nifty500
subset of `data/equities_csv/` — 150MB of byte-identical duplication, kept only
because columbia's `data_layer.py` reads its own `data/dhan_nifty500` symlink.
The copies were deleted; this script rebuilds the folder on demand.

The symbol list and Dhan security-id mapping live in
`data/reference/columbia_nifty500_meta/` (the `_security_id_map.csv`,
`_unmapped_symbols.json` and `_FETCH_DONE` marker that shipped with the store).

    python3 data/tools/export_columbia_layout.py            # rebuild default location
    python3 data/tools/export_columbia_layout.py --verify   # rebuild to a temp dir and
                                                      # compare, writing nothing

Output is byte-identical to the deleted store for every symbol whose
`equities_csv` file has not been refreshed since.
"""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
import tempfile
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent
SOURCE = DATA / "equities_csv"
META = DATA / "reference" / "columbia_nifty500_meta"
DEFAULT_OUT = DATA / "equities_nifty500_csv"
META_FILES = ("_security_id_map.csv", "_unmapped_symbols.json", "_FETCH_DONE")


def symbols_from_map() -> list[str]:
    path = META / "_security_id_map.csv"
    with path.open(newline="") as fh:
        return [row["symbol"] for row in csv.DictReader(fh) if row.get("symbol")]


def export(out_dir: Path) -> tuple[int, list[str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written, missing = 0, []
    for symbol in symbols_from_map():
        src = SOURCE / f"{symbol}.csv"
        if not src.exists():
            missing.append(symbol)
            continue
        shutil.copyfile(src, out_dir / f"{symbol}.csv")
        written += 1
    for name in META_FILES:
        if (META / name).exists():
            shutil.copyfile(META / name, out_dir / name)
    return written, missing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help=f"destination folder (default {DEFAULT_OUT})")
    ap.add_argument("--verify", action="store_true",
                    help="export to a temp dir and diff against --out, writing nothing")
    args = ap.parse_args()

    if not SOURCE.exists():
        print(f"missing source store {SOURCE}", file=sys.stderr)
        return 1

    if args.verify:
        if not args.out.exists():
            print(f"nothing to verify against: {args.out} does not exist", file=sys.stderr)
            return 1
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            written, missing = export(tmp_dir)
            identical, differing = 0, []
            for produced in sorted(tmp_dir.iterdir()):
                original = args.out / produced.name
                if original.exists() and produced.read_bytes() == original.read_bytes():
                    identical += 1
                else:
                    differing.append(produced.name)
            print(f"exported {written} symbols; {identical} byte-identical to {args.out}")
            if missing:
                print(f"missing from equities_csv ({len(missing)}): {', '.join(missing[:10])}")
            if differing:
                print(f"DIFFER ({len(differing)}): {', '.join(differing[:10])}", file=sys.stderr)
                return 1
            return 0

    written, missing = export(args.out)
    print(f"wrote {written} symbol files + {len(META_FILES)} metadata files to {args.out}")
    if missing:
        print(f"missing from equities_csv ({len(missing)}): {', '.join(missing[:10])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
