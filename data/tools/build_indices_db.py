#!/usr/bin/env python3
"""Build and validate the canonical benchmark/defensive-asset parquet."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd


DATA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DATA))
from ops_safety import atomic_parquet, refresh_lock  # noqa: E402


DB = DATA / "db"
PARQUET = DB / "indices.parquet"
REFRESH_LOCK = DATA / "indices/.refresh.lock"
CANONICAL_MARKET_START = pd.Timestamp("1994-11-03")
COLS = ["index_name", "date", "open", "high", "low", "close", "volume"]


def read_prices(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame.columns = [str(c).lower().strip() for c in frame.columns]
    if "date" not in frame or "close" not in frame:
        raise ValueError(f"{path} must contain date and close")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    for col in ("open", "high", "low", "close", "volume"):
        if col not in frame:
            frame[col] = np.nan
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["date", "close"]).sort_values("date")
    return frame.drop_duplicates("date", keep="last")[["date", "open", "high", "low", "close", "volume"]]


def _named(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    result = frame.copy()
    result.insert(0, "index_name", name)
    return result[COLS]


def _overlay_from_canonical(symbol: str, overlay: pd.DataFrame) -> pd.DataFrame:
    """Extend an ETF overlay from the canonical NSE tape.

    GOLDBEES' Dhan overlay begins in 2013 although the ETF traded from 2007.
    All overlay CSVs can also lag the latest bhavcopy refresh.  Only missing
    prefix/tail rows are taken from the adjusted canonical tape after validating
    that their overlap is on the same price scale.
    """
    market_path = DB / "all_market_adjusted.parquet"
    if not market_path.exists():
        return overlay
    market = pd.read_parquet(
        market_path,
        columns=["symbol", "date", "open", "high", "low", "close", "volume"],
        filters=[("symbol", "==", symbol)],
    )
    if market.empty:
        return overlay
    market["date"] = pd.to_datetime(market["date"]).dt.normalize()
    if (market["date"] < CANONICAL_MARKET_START).any():
        bad = int((market["date"] < CANONICAL_MARKET_START).sum())
        raise RuntimeError(
            f"{symbol}: canonical equity tape contains {bad} impossible pre-1994 dates"
        )
    first_overlay = overlay["date"].min()
    overlap = market.merge(overlay, on="date", suffixes=("_market", "_overlay"))
    if overlap.empty:
        raise RuntimeError(f"{symbol} canonical/overlay series have no overlap")
    error = (
        (overlap["close_market"] - overlap["close_overlay"]).abs()
        / overlap["close_overlay"].abs().replace(0, np.nan)
    ).max()
    if pd.isna(error) or float(error) > 0.001:
        raise RuntimeError(f"{symbol} source scales disagree: max close error={error}")
    prefix = market[market["date"] < first_overlay][overlay.columns]
    last_overlay = overlay["date"].max()
    tail = market[market["date"] > last_overlay][overlay.columns]
    return pd.concat([prefix, overlay, tail], ignore_index=True).sort_values("date")


def assemble() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []

    for path in sorted((DATA / "indices").glob("*.csv")):
        name = path.stem
        if name.endswith("_extended"):
            name = f"{name[:-len('_extended')]}_FULL"
        frames.append(_named(read_prices(path), name))

    # Frozen inputs first; maintained official copies below take precedence on
    # duplicate (series, date) keys without modifying the evidence package.
    for path in sorted((DATA / "pit/pit_nifty500_package/benchmarks").glob("*.csv")):
        frames.append(_named(read_prices(path), path.stem))
    for path in sorted((DATA / "indices/official_extensions").glob("*.csv")):
        frames.append(_named(read_prices(path), path.stem))

    for path in sorted((DATA / "overlays").glob("*.csv")):
        frame = read_prices(path)
        frame = _overlay_from_canonical(path.stem, frame)
        frames.append(_named(frame, f"ETF_{path.stem}"))

    if not frames:
        raise RuntimeError("no index/asset source series found")
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(["index_name", "date"], keep="last")
    out = out.sort_values(["index_name", "date"]).reset_index(drop=True)
    if out.duplicated(["index_name", "date"]).any():
        raise RuntimeError("canonical index DB contains duplicate series/date keys")
    if (out["close"] <= 0).any():
        raise RuntimeError("canonical index DB contains non-positive closes")
    return out


def build(*, already_locked: bool = False) -> pd.DataFrame:
    def publish() -> pd.DataFrame:
        frame = assemble()
        atomic_parquet(frame, PARQUET, index=False)
        print(
            f"{PARQUET}: {frame['index_name'].nunique()} series, {len(frame):,} rows, "
            f"through {frame['date'].max().date()}"
        )
        return frame

    if already_locked:
        return publish()
    with refresh_lock(REFRESH_LOCK):
        return publish()


if __name__ == "__main__":
    build()
