#!/usr/bin/env python3
"""Export the four canonical ETF series as legacy-compatible CSV views."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd


DATA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, atomic_text, refresh_lock  # noqa: E402


PARQUET = DATA / "db/indices.parquet"
OVERLAYS = DATA / "overlays"
MANIFEST = OVERLAYS / "MANIFEST.json"
REFRESH_LOCK = DATA / "indices/.refresh.lock"
SYMBOLS = ("GOLDBEES", "SILVERBEES", "LTGILTBEES", "GILT5YBEES")
COLS = ["date", "open", "high", "low", "close", "volume"]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _export_locked() -> dict[str, object]:
    source = pd.read_parquet(PARQUET)
    source["date"] = pd.to_datetime(source["date"]).dt.normalize()
    rows: list[dict[str, object]] = []
    OVERLAYS.mkdir(parents=True, exist_ok=True)
    for symbol in SYMBOLS:
        name = f"ETF_{symbol}"
        frame = source.loc[source["index_name"] == name, COLS].sort_values("date")
        if frame.empty:
            raise RuntimeError(f"canonical asset series missing: {name}")
        if frame["date"].duplicated().any() or (frame["close"] <= 0).any():
            raise RuntimeError(f"canonical asset series is invalid: {name}")
        if frame["date"].min() < pd.Timestamp("1994-11-03"):
            raise RuntimeError(f"canonical asset series has impossible pre-market dates: {name}")
        destination = OVERLAYS / f"{symbol}.csv"
        atomic_csv(frame, destination, index=False, date_format="%Y-%m-%d")
        rows.append(
            {
                "symbol": symbol,
                "canonical_name": name,
                "first_date": frame["date"].iloc[0].date().isoformat(),
                "last_date": frame["date"].iloc[-1].date().isoformat(),
                "rows": int(len(frame)),
                "sha256": _sha256(destination),
            }
        )
    payload: dict[str, object] = {
        "schema_version": 1,
        "kind": "generated_compatibility_views",
        "canonical_source": "data/db/indices.parquet ETF_* rows",
        "canonical_source_sha256": _sha256(PARQUET),
        "pre_inception_policy": "no rows before the canonical ETF's first real trade",
        "series": rows,
    }
    atomic_text(json.dumps(payload, indent=2) + "\n", MANIFEST)
    print(f"exported {len(rows)} canonical ETF compatibility CSVs through {rows[0]['last_date']}")
    return payload


def export(*, already_locked: bool = False) -> dict[str, object]:
    if already_locked:
        return _export_locked()
    with refresh_lock(REFRESH_LOCK):
        return _export_locked()


if __name__ == "__main__":
    export()
