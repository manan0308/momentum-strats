#!/usr/bin/env python3
"""Publish or verify the canonical market-data generation pointer.

Builders continue to write ``data/db/<canonical-name>`` as compatibility
outputs. Run this command only after every related builder and QC check passes:

    python data/tools/publish_data_generation.py
    python data/tools/publish_data_generation.py --verify-only

Publication snapshots the complete canonical set, validates structure and
cross-file contracts, writes a content-hashed manifest, then atomically swaps
``current_generation.json``. Backtests bind that pointer once per process.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
DB = DATA / "db"
if str(DATA) not in sys.path:
    sys.path.insert(0, str(DATA))

from ops_safety import bind_data_generation, publish_data_generation, refresh_lock  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--producer", default="data/tools/publish_data_generation.py")
    args = parser.parse_args()
    if args.verify_only:
        generation = bind_data_generation(DB, allow_legacy=False)
        print(
            f"verified generation {generation.generation_id}: "
            f"{len(generation.files)} content-hashed files"
        )
        return 0
    with refresh_lock(DB / ".refresh.lock"):
        generation = publish_data_generation(DB, producer=args.producer)
    print(
        f"published generation {generation.generation_id}: "
        f"{len(generation.files)} content-hashed files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
