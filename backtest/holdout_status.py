#!/usr/bin/env python3
"""Report prospective-holdout readiness without computing any performance."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

import pandas as pd
import pyarrow.parquet as pq

from holdout_registry import DEFAULT_REGISTRY_DIR, HoldoutRegistry

REPO = Path(__file__).resolve().parent.parent
DEFAULT_SESSIONS = REPO / "data" / "db" / "equity_sessions.parquet"


def available_sessions(path: Path) -> pd.DatetimeIndex:
    """Read the date-only calendar: never open prices, returns, holdings, or NAV."""
    columns = pq.ParquetFile(path).schema.names
    date_column = "session" if "session" in columns else "date"
    dates = pd.read_parquet(path, columns=[date_column])[date_column]
    return pd.DatetimeIndex(pd.to_datetime(dates).drop_duplicates()).sort_values()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", "--panel", dest="sessions", type=Path, default=DEFAULT_SESSIONS)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_DIR)
    args = parser.parse_args(argv)
    status = HoldoutRegistry(args.registry).status(available_sessions(args.sessions))
    print(json.dumps(status, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
