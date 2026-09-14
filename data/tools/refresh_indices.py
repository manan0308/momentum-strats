#!/usr/bin/env python3
"""Refresh canonical index benchmarks from the official Nifty Indices API.

The command is deliberately incremental.  It validates an overlap against the
stored series, appends only genuinely newer sessions, removes exact duplicate
dates, and publishes every CSV atomically under one refresh lock.  It never
manufactures observations before an index/ETF existed.

The frozen PIT package remains untouched.  Its Nifty 500 TRI and sector files
are copied into ``data/indices/official_extensions`` and extended there; the DB
builder gives these maintained copies precedence when assembling
``data/db/indices.parquet``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
import requests


DATA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, refresh_lock  # noqa: E402


INDICES = DATA / "indices"
PIT_BENCHMARKS = DATA / "pit/pit_nifty500_package/benchmarks"
OFFICIAL_EXTENSIONS = INDICES / "official_extensions"
REFRESH_LOCK = INDICES / ".refresh.lock"
PRICE_URL = "https://niftyindices.com/BackPage/getHistoricaldatatabletoString"
TRI_URL = "https://niftyindices.com/BackPage/getTotalReturnIndexString"
HEADERS = {
    "Content-Type": "application/json; charset=UTF-8",
    "Referer": "https://niftyindices.com/reports/historical-data",
    "User-Agent": "Mozilla/5.0 (compatible; consolidated-momentum-data-refresh/1.0)",
}
MAX_REL_CLOSE_ERROR = 0.01


@dataclass(frozen=True)
class SeriesSpec:
    path: Path
    api_name: str
    kind: Literal["price", "tri"] = "price"
    seed: Path | None = None


FLAT_PRICE_SERIES = {
    "NIFTY50.csv": "NIFTY 50",
    "NIFTY100.csv": "NIFTY 100",
    "NIFTY500.csv": "NIFTY 500",
    "NIFTY_BANK.csv": "NIFTY BANK",
    "NIFTY_ALPHA50.csv": "NIFTY ALPHA 50",
    "NIFTY_NEXT50.csv": "NIFTY NEXT 50",
    "NIFTY_MIDCAP150.csv": "NIFTY MIDCAP 150",
    "NIFTY_SMALLCAP250.csv": "NIFTY SMALLCAP 250",
    "NIFTY500_extended.csv": "NIFTY 500",
    "NIFTY_MICROCAP250_extended.csv": "NIFTY MICROCAP 250",
    "NIFTY_MIDCAP150_extended.csv": "NIFTY MIDCAP 150",
    "NIFTY_MIDSMALLCAP400_extended.csv": "NIFTY MIDSMALLCAP 400",
    "NIFTY_SMALLCAP100_extended.csv": "NIFTY SMALLCAP 100",
    "NIFTY_SMALLCAP250_extended.csv": "NIFTY SMALLCAP 250",
    "NIFTY_TOTALMARKET_extended.csv": "NIFTY TOTAL MARKET",
}

# These are maintained copies.  The validated PIT package is evidence and must
# remain frozen at its original cutoff.
MAINTAINED_BENCHMARKS = {
    "NIFTY500_PRICE.csv": ("NIFTY 500", "price"),
    "NIFTY500_TRI.csv": ("NIFTY 500", "tri"),
    "NIFTY500_MOM50_PRICE.csv": ("NIFTY500 MOMENTUM 50", "price"),
    "NIFTY500_MOM50_TRI.csv": ("NIFTY500 MOMENTUM 50", "tri"),
    "SECTOR_AUTO.csv": ("NIFTY AUTO", "price"),
    "SECTOR_BANKS.csv": ("NIFTY BANK", "price"),
    "SECTOR_CAPITAL_GOODS_PROXY.csv": ("NIFTY INDIA MANUFACTURING", "price"),
    "SECTOR_CONSUMER_DURABLES.csv": ("NIFTY CONSUMER DURABLES", "price"),
    "SECTOR_ENERGY.csv": ("NIFTY ENERGY", "price"),
    "SECTOR_FMCG.csv": ("NIFTY FMCG", "price"),
    "SECTOR_IT.csv": ("NIFTY IT", "price"),
    "SECTOR_METALS.csv": ("NIFTY METAL", "price"),
    "SECTOR_PHARMA.csv": ("NIFTY PHARMA", "price"),
    "SECTOR_REALTY.csv": ("NIFTY REALTY", "price"),
}


def specs() -> list[SeriesSpec]:
    out = [SeriesSpec(INDICES / name, api_name) for name, api_name in FLAT_PRICE_SERIES.items()]
    for name, (api_name, kind) in MAINTAINED_BENCHMARKS.items():
        out.append(
            SeriesSpec(
                OFFICIAL_EXTENSIONS / name,
                api_name,
                kind=kind,  # type: ignore[arg-type]
                seed=PIT_BENCHMARKS / name,
            )
        )
    return out


def _read(path: Path) -> pd.DataFrame:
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
    frame = frame.drop_duplicates("date", keep="last")[["date", "open", "high", "low", "close", "volume"]]
    return sanitize_ohlc(frame)[0]


def sanitize_ohlc(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Quarantine impossible vendor OHLC while preserving the valid close."""
    result = frame.copy()
    full = result.dropna(subset=["open", "high", "low", "close"])
    bad = (full["high"] < full[["open", "close", "low"]].max(axis=1)) | (
        full["low"] > full[["open", "close", "high"]].min(axis=1)
    )
    bad_index = full.index[bad]
    result.loc[bad_index, ["open", "high", "low"]] = np.nan
    return result, int(len(bad_index))


def _fetch(spec: SeriesSpec, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    cinfo = {
        "name": spec.api_name,
        "startDate": start.strftime("%d-%b-%Y"),
        "endDate": end.strftime("%d-%b-%Y"),
        "indexName": spec.api_name,
    }
    url = TRI_URL if spec.kind == "tri" else PRICE_URL
    response = requests.post(
        url,
        json={"cinfo": str(cinfo)},
        headers=HEADERS,
        timeout=45,
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError(f"unexpected response for {spec.api_name}: {type(rows).__name__}")
    if not rows:
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    raw = pd.DataFrame(rows)
    if spec.kind == "tri":
        out = pd.DataFrame(
            {
                "date": pd.to_datetime(raw.get("Date"), errors="coerce", dayfirst=True),
                "close": pd.to_numeric(raw.get("TotalReturnsIndex"), errors="coerce"),
            }
        )
        out["open"] = out["high"] = out["low"] = out["volume"] = np.nan
    else:
        out = pd.DataFrame(
            {
                "date": pd.to_datetime(raw.get("HistoricalDate"), errors="coerce", dayfirst=True),
                "open": pd.to_numeric(raw.get("OPEN"), errors="coerce"),
                "high": pd.to_numeric(raw.get("HIGH"), errors="coerce"),
                "low": pd.to_numeric(raw.get("LOW"), errors="coerce"),
                "close": pd.to_numeric(raw.get("CLOSE"), errors="coerce"),
                "volume": np.nan,
            }
        )
    out = out.dropna(subset=["date", "close"]).sort_values("date")
    out = out.drop_duplicates("date", keep="last")[["date", "open", "high", "low", "close", "volume"]]
    return sanitize_ohlc(out)[0]


def overlap_close_error(existing: pd.DataFrame, incoming: pd.DataFrame) -> tuple[int, float | None]:
    overlap = existing[["date", "close"]].merge(
        incoming[["date", "close"]], on="date", suffixes=("_old", "_new")
    )
    if overlap.empty:
        return 0, None
    denominator = overlap["close_new"].abs().replace(0, np.nan)
    errors = ((overlap["close_old"] - overlap["close_new"]).abs() / denominator).dropna()
    return len(overlap), float(errors.max()) if not errors.empty else None


def validate_ohlc(frame: pd.DataFrame, label: str, *, strict_ohlc: bool = True) -> int:
    if frame.empty:
        raise ValueError(f"{label}: no usable rows")
    if frame["date"].duplicated().any() or not frame["date"].is_monotonic_increasing:
        raise ValueError(f"{label}: dates must be unique and increasing")
    if (frame["close"] <= 0).any():
        raise ValueError(f"{label}: non-positive close")
    full = frame.dropna(subset=["open", "high", "low", "close"])
    bad = (full["high"] < full[["open", "close", "low"]].max(axis=1)) | (
        full["low"] > full[["open", "close", "high"]].min(axis=1)
    )
    if strict_ohlc and bad.any():
        raise ValueError(f"{label}: {int(bad.sum())} invalid OHLC rows")
    return int(bad.sum())


def refresh_one(
    spec: SeriesSpec,
    *,
    end: pd.Timestamp,
    overlap_days: int,
    backfill_official_history: bool = False,
) -> dict[str, object]:
    source = spec.path if spec.path.exists() else spec.seed
    if source is None or not source.exists():
        raise FileNotFoundError(f"no existing/seed series for {spec.path}")
    old = _read(source)
    old_first, old_last = old["date"].iloc[0], old["date"].iloc[-1]
    start = (
        pd.Timestamp("1990-01-01")
        if backfill_official_history
        else old_last - pd.Timedelta(days=overlap_days)
    )
    incoming = _fetch(spec, start, end)
    if incoming.empty:
        raise RuntimeError(f"{spec.api_name}: official API returned no rows")
    overlap_rows, max_error = overlap_close_error(old, incoming)
    if overlap_rows == 0:
        raise RuntimeError(f"{spec.api_name}: no overlap; refusing an unverified splice")
    if max_error is not None and max_error > MAX_REL_CLOSE_ERROR:
        raise RuntimeError(
            f"{spec.api_name}: overlap close error {max_error:.6f} exceeds {MAX_REL_CLOSE_ERROR:.2%}"
        )

    # Existing history is evidence.  Validated official rows only extend its
    # right edge, so an API schema/source change cannot rewrite old research.
    prefix = incoming[incoming["date"] < old_first] if backfill_official_history else incoming.iloc[:0]
    tail = incoming[incoming["date"] > old_last]
    merged = pd.concat([prefix, old, tail], ignore_index=True).sort_values("date")
    merged = merged.drop_duplicates("date", keep="last")
    # A few official long backcasts contain known historical OHLC envelope
    # defects.  They are retained and reported by the coverage validator rather
    # than silently edited; every newly appended row must still be well formed.
    new_rows = pd.concat([prefix, tail], ignore_index=True)
    if not new_rows.empty:
        validate_ohlc(new_rows, f"{spec.path.name} new official rows")
    historical_ohlc_issues = validate_ohlc(merged, spec.path.name, strict_ohlc=False)
    if merged["date"].iloc[0] > old_first or len(merged) < len(old):
        raise RuntimeError(f"{spec.path.name}: refresh would truncate existing history")
    atomic_csv(merged, spec.path, index=False, date_format="%Y-%m-%d")
    return {
        "series": spec.path.name,
        "api_name": spec.api_name,
        "kind": spec.kind,
        "old_last": old_last.date().isoformat(),
        "new_first": merged["date"].iloc[0].date().isoformat(),
        "new_last": merged["date"].iloc[-1].date().isoformat(),
        "rows_added": int(len(merged) - len(old)),
        "overlap_rows": int(overlap_rows),
        "max_overlap_close_error": max_error,
        "retained_historical_ohlc_issues": historical_ohlc_issues,
    }


def run(args: argparse.Namespace) -> list[dict[str, object]]:
    end = pd.Timestamp(args.end or pd.Timestamp.today().date()).normalize()
    results: list[dict[str, object]] = []
    with refresh_lock(REFRESH_LOCK, timeout_s=args.lock_timeout):
        for i, spec in enumerate(specs(), 1):
            result = refresh_one(
                spec,
                end=end,
                overlap_days=args.overlap_days,
                backfill_official_history=args.backfill_official_history,
            )
            results.append(result)
            print(
                f"[{i:02d}/{len(specs()):02d}] {result['series']}: "
                f"{result['old_last']} -> {result['new_last']} "
                f"(+{result['rows_added']}, overlap={result['overlap_rows']}, "
                f"error={result['max_overlap_close_error']:.6f})"
            )
            if args.pause_s:
                time.sleep(args.pause_s)
        if not args.sources_only:
            from build_indices_db import build as build_indices
            from export_asset_compatibility import export as export_assets
            from validate_index_assets import publish as publish_coverage

            build_indices(already_locked=True)
            export_assets(already_locked=True)
            publish_coverage(already_locked=True)
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", help="inclusive API end date (YYYY-MM-DD; default today)")
    parser.add_argument("--overlap-days", type=int, default=45)
    parser.add_argument("--pause-s", type=float, default=0.15)
    parser.add_argument("--lock-timeout", type=float, default=0.0)
    parser.add_argument(
        "--backfill-official-history",
        action="store_true",
        help="prepend official backcast rows returned by the API, never dates before the API's own first row",
    )
    parser.add_argument(
        "--sources-only",
        action="store_true",
        help="refresh source CSVs but do not rebuild/validate db/indices.parquet",
    )
    return parser.parse_args()


if __name__ == "__main__":
    result_rows = run(parse_args())
    print(json.dumps(result_rows, indent=2))
