from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from strategy_sources.swing_methods.data import _membership_panel  # noqa: E402
from strategy_sources.swing_methods.strat_mtfrs import rs_gate  # noqa: E402


def test_mtfrs_relative_strength_percentile_uses_only_date_local_members() -> None:
    dates = pd.date_range("2024-01-01", periods=2, freq="D")
    close = pd.DataFrame(
        {
            "A": [100.0, 110.0],
            "B": [100.0, 120.0],
            "OUT1": [100.0, 130.0],
            "OUT2": [100.0, 140.0],
        },
        index=dates,
    )
    member = pd.DataFrame(False, index=dates, columns=close.columns)
    member.loc[:, ["A", "B"]] = True

    gate = rs_gate(close, member, rs_lb=1, rs_min=0.75)

    assert gate.at[dates[-1], "B"]
    assert not gate.at[dates[-1], "A"]
    assert not gate.at[dates[-1], "OUT1"]
    assert not gate.at[dates[-1], "OUT2"]


def test_legacy_membership_panel_uses_half_open_exit_boundary() -> None:
    dates = pd.date_range("2024-01-29", "2024-02-02", freq="B")
    close = pd.DataFrame(
        100.0,
        index=dates,
        columns=["OUTGOING", "INCOMING", "OPEN_ENDED"],
    )
    intervals = pd.DataFrame(
        {
            "symbol": ["OUTGOING", "INCOMING", "OPEN_ENDED"],
            "entry_date": pd.to_datetime(["2024-01-29", "2024-01-31", "2024-01-30"]),
            "exit_date": pd.to_datetime(["2024-01-31", "2024-02-02", None]),
        }
    )

    member = _membership_panel(intervals, close)

    assert member.at[pd.Timestamp("2024-01-30"), "OUTGOING"]
    assert not member.at[pd.Timestamp("2024-01-31"), "OUTGOING"]
    assert member.at[pd.Timestamp("2024-01-31"), "INCOMING"]
    assert not member.at[pd.Timestamp("2024-02-02"), "INCOMING"]
    assert member.at[pd.Timestamp("2024-02-02"), "OPEN_ENDED"]

    # At an effective-date seam the replacement is eligible, not both names.
    seam = member.loc[pd.Timestamp("2024-01-31"), ["OUTGOING", "INCOMING"]]
    assert int(seam.sum()) == 1


def test_legacy_membership_panel_still_requires_a_price() -> None:
    date = pd.Timestamp("2024-01-31")
    close = pd.DataFrame({"INCOMING": [np.nan]}, index=[date])
    intervals = pd.DataFrame(
        {
            "symbol": ["INCOMING"],
            "entry_date": [date],
            "exit_date": [pd.NaT],
        }
    )

    member = _membership_panel(intervals, close)

    assert not member.at[date, "INCOMING"]
