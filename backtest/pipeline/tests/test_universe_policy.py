"""Regression tests for the supported synthetic-liquidity universe contract."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


PIPELINE = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "94-26 backtest data"
    / "pipeline"
)
if str(PIPELINE) not in sys.path:
    sys.path.insert(0, str(PIPELINE))

from extend_all_market_1994 import band_valid_from  # noqa: E402


def test_band_confirmation_is_causal_and_honours_sustain() -> None:
    dates = pd.date_range("2020-01-31", periods=8, freq="ME")
    counts = pd.Series([499, 500, 500, 500, 499, 500, 500, 500], index=dates)

    assert band_valid_from(counts, 500, sustain=3) == "2020-04-30"
    assert band_valid_from(counts.iloc[:4], 500, sustain=3) == "2020-04-30"
    assert band_valid_from(counts, 500, sustain=4) is None


def test_band_confirmation_does_not_depend_on_future_tail() -> None:
    dates = pd.date_range("2020-01-31", periods=6, freq="ME")
    prefix = pd.Series([500, 500, 500], index=dates[:3])
    with_bad_future = pd.concat(
        [prefix, pd.Series([0, 0, 0], index=dates[3:])]
    )

    assert band_valid_from(prefix, 500, sustain=3) == "2020-03-31"
    assert band_valid_from(with_bad_future, 500, sustain=3) == "2020-03-31"
