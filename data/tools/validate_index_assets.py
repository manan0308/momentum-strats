#!/usr/bin/env python3
"""Validate canonical index/asset coverage and publish machine-readable manifests."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd


DATA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, atomic_text, refresh_lock  # noqa: E402


DB = DATA / "db"
PARQUET = DB / "indices.parquet"
CSV_MANIFEST = DB / "index_asset_coverage.csv"
JSON_MANIFEST = DB / "index_asset_manifest.json"
REFRESH_LOCK = DATA / "indices/.refresh.lock"


def _kind(name: str) -> str:
    if name.startswith("ETF_"):
        return "tradable_etf"
    if name.endswith("_TRI"):
        return "total_return_index"
    return "price_index"


def _source(name: str) -> str:
    if name.startswith("ETF_"):
        if name == "ETF_GOLDBEES":
            return "canonical_nse_tape_prefix_plus_dhan_overlay"
        return "dhan_overlay"
    if name.endswith("_FULL"):
        return "nifty_indices_official_price_api"
    if name in {
        "NIFTY500_PRICE",
        "NIFTY500_TRI",
        "NIFTY500_MOM50_PRICE",
        "NIFTY500_MOM50_TRI",
    } or name.startswith("SECTOR_"):
        return "frozen_pit_seed_plus_nifty_indices_official_api"
    if name.startswith("NIFTY"):
        return "nifty_indices_official_backcast_plus_validated_dhan_overlap"
    return "frozen_pit_benchmark"


def build_manifest() -> tuple[pd.DataFrame, dict[str, object]]:
    data = pd.read_parquet(PARQUET)
    data["date"] = pd.to_datetime(data["date"]).dt.normalize()
    duplicates = int(data.duplicated(["index_name", "date"]).sum())
    if duplicates:
        raise RuntimeError(f"indices.parquet has {duplicates} duplicate series/date keys")
    if (pd.to_numeric(data["close"], errors="coerce") <= 0).any():
        raise RuntimeError("indices.parquet has non-positive closes")

    reference = pd.DatetimeIndex(
        data.loc[data["index_name"] == "NIFTY500_FULL", "date"].sort_values().unique()
    )
    if reference.empty:
        raise RuntimeError("NIFTY500_FULL is required as the exchange-session reference")
    reference_last = reference[-1]
    equity_dates = pd.to_datetime(
        pd.read_parquet(DB / "all_market_adjusted.parquet", columns=["date"])["date"]
    )
    equity_start = pd.Timestamp(equity_dates.min()).normalize()
    equity_end = pd.Timestamp(equity_dates.max()).normalize()
    if equity_start != pd.Timestamp("1994-11-03"):
        raise RuntimeError(
            f"canonical equity start is {equity_start.date()}, expected 1994-11-03"
        )
    etf_dates = data.loc[data["index_name"].str.startswith("ETF_"), "date"]
    if not etf_dates.empty and etf_dates.min() < pd.Timestamp("1994-11-03"):
        raise RuntimeError("ETF asset history contains an impossible pre-market date")

    rows: list[dict[str, object]] = []
    for name, group in data.groupby("index_name", sort=True):
        group = group.sort_values("date")
        dates = pd.DatetimeIndex(group["date"])
        first, last = dates[0], dates[-1]
        relevant = reference[(reference >= first) & (reference <= last)]
        missing_inside = relevant.difference(dates)
        missing_tail = reference[reference > last]
        ohlc = group[["open", "high", "low", "close"]]
        full_ohlc = ohlc.notna().all(axis=1)
        full = group.loc[full_ohlc]
        bad_ohlc = (full["high"] < full[["open", "close", "low"]].max(axis=1)) | (
            full["low"] > full[["open", "close", "high"]].min(axis=1)
        )
        first_full = group.loc[full_ohlc, "date"].min() if full_ohlc.any() else pd.NaT
        kind = _kind(str(name))
        rows.append(
            {
                "series": str(name),
                "kind": kind,
                "source": _source(str(name)),
                "first_date": first.date().isoformat(),
                "last_date": last.date().isoformat(),
                "rows": int(len(group)),
                "first_full_ohlc_date": "" if pd.isna(first_full) else first_full.date().isoformat(),
                "close_only_rows": int((~full_ohlc).sum()),
                "invalid_ohlc_rows": int(bad_ohlc.sum()),
                "missing_internal_reference_sessions": int(len(missing_inside)),
                "missing_internal_dates": ";".join(d.date().isoformat() for d in missing_inside),
                "missing_tail_reference_sessions": int(len(missing_tail)),
                "covers_canonical_equity_end": bool(last >= equity_end),
                "usable_equity_backtest_end": min(last, equity_end).date().isoformat(),
                "absolute_return_usable": True,
                "tradable": kind == "tradable_etf",
            }
        )
    coverage = pd.DataFrame(rows)
    payload: dict[str, object] = {
        "schema_version": 1,
        "as_of_session": reference_last.date().isoformat(),
        "canonical_equity_end": equity_end.date().isoformat(),
        "canonical_equity_start": equity_start.date().isoformat(),
        "series_count": int(len(coverage)),
        "row_count": int(len(data)),
        "duplicate_series_date_keys": duplicates,
        "rules": {
            "returns": "absolute price returns; dividends intentionally excluded except explicitly named TRI series",
            "pre_inception": "never backfilled; assets are unavailable before first_date",
            "benchmark_alignment": "clip benchmark/asset to the tested equity calendar; never forward-fill before inception",
            "full_suffix": "official long price-index history; early backcast rows may be close-only",
        },
        "coverage": coverage.to_dict(orient="records"),
    }
    return coverage, payload


def publish(*, already_locked: bool = False) -> None:
    def do_publish() -> None:
        coverage, payload = build_manifest()
        atomic_csv(coverage, CSV_MANIFEST, index=False)
        atomic_text(json.dumps(payload, indent=2) + "\n", JSON_MANIFEST)
        print(
            f"coverage: {len(coverage)} series; as-of {payload['as_of_session']}; "
            f"equities through {payload['canonical_equity_end']}"
        )

    if already_locked:
        do_publish()
        return
    with refresh_lock(REFRESH_LOCK):
        do_publish()


if __name__ == "__main__":
    publish()
