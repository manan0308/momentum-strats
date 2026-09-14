#!/usr/bin/env python3
"""Build the immutable equity-session inventory for one data generation.

The old runtime calendar depended on the requested symbol set. This asset is
built once from the complete canonical equity tape, so a short run and a run
that includes future listings have the same historical session prefix.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
DB = DATA / "db"
if str(DATA) not in sys.path:
    sys.path.insert(0, str(DATA))

from ops_safety import atomic_parquet, sha256_file  # noqa: E402

SOURCE = DB / "all_market_adjusted.parquet"
OUT = DB / "equity_sessions.parquet"
MIN_SYMBOLS = 20


def build(source: Path = SOURCE) -> pd.DataFrame:
    raw = pd.read_parquet(source, columns=["date", "symbol"])
    raw["date"] = pd.to_datetime(raw["date"], errors="coerce").dt.normalize()
    if raw["date"].isna().any():
        raise ValueError(f"{source}: unparseable equity dates")
    counts = raw.groupby("date", sort=True)["symbol"].nunique()
    kept = counts[counts >= MIN_SYMBOLS]
    out = kept.rename("n_symbols").reset_index()
    out["quality_rule"] = f"distinct_symbols>={MIN_SYMBOLS}"
    out["source_adjusted_sha256"] = sha256_file(source)
    return out


def main() -> int:
    frame = build()
    atomic_parquet(frame, OUT, index=False)
    weekend = int((pd.DatetimeIndex(frame["date"]).dayofweek >= 5).sum())
    print(
        f"wrote {OUT}: {len(frame):,} sessions, {weekend} genuine weekend sessions, "
        f"{frame['date'].min().date()}..{frame['date'].max().date()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
