#!/usr/bin/env python3
"""Merge data/indices/*_extended.csv into db/indices.parquet as <NAME>_FULL series.

The `*_extended.csv` files are niftyindices.com backcasts (close-only before NSE
began publishing intraday values, OHLC after) reaching back to 1995 (NIFTY500)
and 2005 (the cap-tier indices) — far earlier than the 2013/2019 Dhan series
already in the parquet. This adds them as separate `<NAME>_FULL` series rather
than overwriting, so existing readers of `NIFTY500` etc. keep the Dhan OHLC
history untouched and new work can opt into the long history explicitly.

Continuity is verified before writing: on the overlap between each extended
series and its Dhan counterpart the max relative close difference must stay
under 1%, matching what the crawler validated.

Idempotent — re-running replaces any `_FULL` series already present.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DATA))
from ops_safety import atomic_parquet, refresh_lock  # noqa: E402

DB = DATA / "db"
INDICES = DATA / "indices"
PARQUET = DB / "indices.parquet"
REFRESH_LOCK = INDICES / ".refresh.lock"
MAX_REL_DIFF = 0.01
COLS = ["index_name", "date", "open", "high", "low", "close", "volume"]


def read_extended(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.lower().strip() for c in df.columns]
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ("open", "high", "low", "close"):
        df[col] = pd.to_numeric(df.get(col), errors="coerce")
    df["volume"] = float("nan")
    df = df.dropna(subset=["date", "close"]).sort_values("date")
    return df.drop_duplicates(subset="date", keep="last")


def check_continuity(name: str, ext: pd.DataFrame, existing: pd.DataFrame) -> tuple[int, float]:
    """Return (overlapping days, max relative close diff) vs the Dhan series."""
    dhan = existing[existing["index_name"] == name]
    if dhan.empty:
        return 0, 0.0
    merged = ext.merge(dhan[["date", "close"]], on="date", suffixes=("_ext", "_dhan"))
    if merged.empty:
        return 0, 0.0
    rel = ((merged["close_ext"] - merged["close_dhan"]).abs() / merged["close_dhan"]).max()
    return len(merged), float(rel)


def _run_locked() -> int:
    if not PARQUET.exists():
        print(f"missing {PARQUET}", file=sys.stderr)
        return 1
    existing = pd.read_parquet(PARQUET)
    before_series = existing["index_name"].nunique()
    before_rows = len(existing)

    paths = sorted(INDICES.glob("*_extended.csv"))
    if not paths:
        print("no *_extended.csv files found", file=sys.stderr)
        return 1

    frames, failures = [], []
    for path in paths:
        base = path.stem.replace("_extended", "")
        full_name = f"{base}_FULL"
        ext = read_extended(path)
        n_overlap, rel = check_continuity(base, ext, existing)
        status = "no overlap (new series)" if n_overlap == 0 else f"{n_overlap} days, max rel diff {rel:.6f}"
        if n_overlap and rel > MAX_REL_DIFF:
            failures.append(f"{base}: max rel diff {rel:.4f} > {MAX_REL_DIFF}")
            status += "  ** FAIL **"
        print(f"{full_name:34s} {len(ext):5d} rows  {ext.date.min().date()}..{ext.date.max().date()}  {status}")
        ext.insert(0, "index_name", full_name)
        frames.append(ext[COLS])

    if failures:
        print("\nsplice continuity check failed — nothing written:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        return 1

    new = pd.concat(frames, ignore_index=True)
    kept = existing[~existing["index_name"].isin(set(new["index_name"]))]
    out = pd.concat([kept[COLS], new], ignore_index=True)
    atomic_parquet(out, PARQUET, index=False)

    print(f"\nindices.parquet: {before_series} series / {before_rows:,} rows"
          f" -> {out['index_name'].nunique()} series / {len(out):,} rows")
    return 0


def main() -> int:
    with refresh_lock(REFRESH_LOCK):
        return _run_locked()


if __name__ == "__main__":
    raise SystemExit(main())
