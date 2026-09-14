#!/usr/bin/env python3
"""Remove duplicate dates from equities_csv without changing loader output.

The canonical CSV loader normalizes dates and keeps the last source row on a
duplicate date.  This command applies that exact rule to disk, validates each
staged file through the loader normalizer, and records pre/post hashes plus
conflict counts in a provenance ledger.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import pandas as pd

from repo_root import find_repo_root

REPO = find_repo_root()
sys.path.insert(0, str(REPO / "data"))
sys.path.insert(0, str(REPO / "backtest"))
from ops_safety import atomic_csv, atomic_target, refresh_lock  # noqa: E402
from data_api import normalize_frame  # noqa: E402

SOURCE = REPO / "data" / "equities_csv"
LEDGER = REPO / "data" / "reference" / "equities_csv_dedupe_20260809.csv"
LOCK = REPO / "data" / "db" / ".refresh.lock"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalized_loader_view(frame: pd.DataFrame) -> pd.DataFrame:
    loaded = frame.copy()
    loaded["date"] = pd.to_datetime(loaded["date"], errors="raise")
    return normalize_frame(loaded.set_index("date"))


def plan_file(path: Path) -> tuple[pd.DataFrame, dict[str, object]] | None:
    raw = pd.read_csv(path)
    if "date" not in raw.columns or "close" not in raw.columns:
        return None
    dates = pd.to_datetime(raw["date"], errors="raise").dt.normalize()
    duplicate = dates.duplicated(keep="last")
    if not duplicate.any():
        return None

    audit = pd.DataFrame({
        "date": dates,
        "close": pd.to_numeric(raw["close"], errors="coerce"),
    })
    grouped = audit.groupby("date", sort=False, dropna=False)
    sizes = grouped.size()
    duplicate_dates = sizes[sizes > 1].index
    conflicting = grouped["close"].nunique(dropna=False).reindex(duplicate_dates) > 1
    kept = raw.loc[~duplicate].reset_index(drop=True)
    # This is the contract: on-disk normalization may remove rows, but it must
    # be exactly observationally equivalent to the existing loader.
    pd.testing.assert_frame_equal(
        normalized_loader_view(raw), normalized_loader_view(kept), check_exact=True
    )
    row = {
        "file": path.name,
        "rule": "normalized date; keep last source row",
        "original_rows": len(raw),
        "deduped_rows": len(kept),
        "duplicate_date_keys": len(duplicate_dates),
        "extra_rows_removed": int(duplicate.sum()),
        "conflicting_close_keys": int(conflicting.sum()),
        "first_date": str(dates.min().date()),
        "last_date": str(dates.max().date()),
        "sha256_before": digest(path),
    }
    return kept, row


def publish_file(path: Path, kept: pd.DataFrame) -> None:
    expected = normalized_loader_view(kept)
    with atomic_target(path) as staged:
        kept.to_csv(staged, index=False)
        reread = pd.read_csv(staged)
        actual = normalized_loader_view(reread)
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
        staged_dates = pd.to_datetime(reread["date"], errors="raise").dt.normalize()
        if staged_dates.duplicated().any():
            raise RuntimeError(f"staged file still has duplicate dates: {path}")


def run(*, dry_run: bool) -> pd.DataFrame:
    plans: list[tuple[Path, pd.DataFrame, dict[str, object]]] = []
    for path in sorted(SOURCE.glob("*.csv")):
        planned = plan_file(path)
        if planned is not None:
            kept, row = planned
            plans.append((path, kept, row))
    if dry_run:
        return pd.DataFrame([row for _, _, row in plans])

    with refresh_lock(LOCK):
        # Re-plan while holding the publication lock so the hashes and row
        # choices cannot be stale relative to a concurrent vendor refresh.
        plans = []
        for path in sorted(SOURCE.glob("*.csv")):
            planned = plan_file(path)
            if planned is not None:
                kept, row = planned
                plans.append((path, kept, row))
        for path, kept, row in plans:
            publish_file(path, kept)
            row["sha256_after"] = digest(path)
        ledger = pd.DataFrame([row for _, _, row in plans])
        atomic_csv(ledger, LEDGER, index=False)
    return ledger


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="publish deduped files and ledger")
    args = parser.parse_args()
    ledger = run(dry_run=not args.live)
    mode = "would update" if not args.live else "updated"
    print(f"{mode} {len(ledger):,} files; remove {ledger.get('extra_rows_removed', pd.Series(dtype=int)).sum():,.0f} rows; "
          f"conflicting close keys {ledger.get('conflicting_close_keys', pd.Series(dtype=int)).sum():,.0f}")
    if args.live:
        print(f"ledger: {LEDGER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
