#!/usr/bin/env python3
"""Deterministic content digest for the protected adjusted-data research window."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

COLUMNS = [
    "date", "symbol", "series", "isin", "open", "high", "low", "close",
    "last", "prev_close", "vwap", "volume", "turnover", "trades",
    "deliv_qty", "deliv_per", "is_etf", "is_rights", "ca_flag", "turnover_rank",
]
SORT_COLUMNS = ["date", "symbol", "series", "isin"]


def digest(path: Path, start: str, end: str) -> dict[str, object]:
    frame = pd.read_parquet(
        path,
        columns=COLUMNS,
        filters=[("date", ">=", pd.Timestamp(start)), ("date", "<=", pd.Timestamp(end))],
    )
    frame = frame.sort_values(SORT_COLUMNS, kind="stable").reset_index(drop=True)
    out = hashlib.sha256()
    out.update(("columns:" + json.dumps(COLUMNS, separators=(",", ":")) + "\n").encode())
    out.update(
        ("dtypes:" + json.dumps([str(frame[c].dtype) for c in COLUMNS], separators=(",", ":")) + "\n").encode()
    )
    for offset in range(0, len(frame), 250_000):
        hashes = pd.util.hash_pandas_object(
            frame.iloc[offset : offset + 250_000],
            index=False,
            categorize=False,
        ).to_numpy(dtype="<u8", copy=False)
        out.update(hashes.tobytes(order="C"))
    return {
        "path": str(path),
        "window": f"{start}..{end}",
        "rows": len(frame),
        "columns": COLUMNS,
        "sort": SORT_COLUMNS,
        "method": (
            "sha256(schema + pandas.hash_pandas_object rows; index=False; "
            "categorize=False; uint64 little-endian)"
        ),
        "sha256": out.hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--start", default="2014-01-01")
    parser.add_argument("--end", default="2026-07-24")
    args = parser.parse_args()
    print(json.dumps(digest(args.path, args.start, args.end), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
