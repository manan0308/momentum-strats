from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
REPO = BACKTEST.parent
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from data_api import (  # noqa: E402
    NIFTY500_SECTOR_PARQUET,
    PIT_MEMBERSHIP_PARQUET,
    SectorHistoryCoverageError,
    load_nifty500_sector_history,
    load_pit_membership,
)


def test_official_sector_history_has_exact_verified_bounds() -> None:
    frame = load_nifty500_sector_history()
    assert NIFTY500_SECTOR_PARQUET.is_file()
    assert len(frame) == 54_072
    assert frame["effective_from"].min() == pd.Timestamp("2013-04-30")
    assert frame["effective_to"].max() == pd.Timestamp("2022-04-29")
    assert frame["source_url"].str.startswith("https://niftyindices.com/").all()
    assert frame["archive_sha256"].str.fullmatch(r"[0-9a-f]{64}").all()


@pytest.mark.parametrize(
    "start,end",
    [("2013-04-29", "2013-05-01"), ("2022-04-01", "2022-05-02")],
)
def test_sector_history_fails_closed_outside_coverage(start: str, end: str) -> None:
    with pytest.raises(SectorHistoryCoverageError, match="no post-2022 carry|covers"):
        load_nifty500_sector_history(start, end)


def test_early_membership_and_frozen_seam_are_exact() -> None:
    membership = load_pit_membership()
    assert membership.members_on("2013-04-29") == set()
    assert len(membership.members_on("2013-04-30")) == 500
    assert len(membership.members_on("2014-01-15")) == 500
    assert len(membership.members_on("2014-01-31")) == 500


def test_runtime_and_database_membership_are_identical() -> None:
    runtime = load_pit_membership().intervals.reset_index(drop=True)
    assert PIT_MEMBERSHIP_PARQUET.parent.name != "db"
    database = pd.read_parquet(PIT_MEMBERSHIP_PARQUET)[
        ["symbol", "entry_date", "exit_date"]
    ]
    database["entry_date"] = pd.to_datetime(database["entry_date"])
    database["exit_date"] = pd.to_datetime(database["exit_date"])
    runtime = runtime.sort_values(["symbol", "entry_date", "exit_date"], na_position="last")
    database = database.sort_values(["symbol", "entry_date", "exit_date"], na_position="last")
    pd.testing.assert_frame_equal(
        runtime.reset_index(drop=True), database.reset_index(drop=True), check_dtype=False
    )
