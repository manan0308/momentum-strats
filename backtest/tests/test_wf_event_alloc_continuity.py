#!/usr/bin/env python3
"""Focused continuity regressions for the event-allocation study."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parent.parent
_STUDIES_DIR = _BACKTEST_DIR / "studies"
for _path in (_BACKTEST_DIR, _STUDIES_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from data_api import OhlcvStore, Universe  # noqa: E402
from wf_event_alloc import (  # noqa: E402
    AllocParams,
    AllocRunner,
    CellResult,
    score_maps,
    surface_row,
)
from wf_family import ScheduledParams, seed_first_oos_decision  # noqa: E402
from wf_ram15 import RunSettings  # noqa: E402


def _flat(index: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1_000_000.0,
        },
        index=index,
    )


def test_selected_allocation_schedule_carries_position_across_fold_boundary() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=7), name="date")
    store = OhlcvStore({"OLD": _flat(dates), "NEW": _flat(dates)})
    universe = Universe(store)
    signals = pd.DataFrame(
        [
            {
                # Old fold's last decision-effective session.
                "signal_date": dates[2],
                "symbol": "OLD",
                "trigger": 99.0,
                "stop": 90.0,
                "score": 2.0,
                "rank_momentum126": 2.0,
                "rank_signal_score": 1.0,
            },
            {
                # The close before fold two's first scored session already owns
                # fold two's causally selected rules; it fills on dates[4].
                "signal_date": dates[3],
                "symbol": "NEW",
                "trigger": 99.0,
                "stop": 90.0,
                "score": 1.0,
                "rank_momentum126": 1.0,
                "rank_signal_score": 3.0,
            },
        ]
    )
    maps = score_maps(signals, ["rank_momentum126", "rank_signal_score"])
    runner = AllocRunner(
        store,
        universe,
        RunSettings(
            rebalance="event",
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            capital=1_000_000.0,
        ),
        "breakout",
        signals,
        maps,
        target_r=50.0,
    )
    old_rules = AllocParams(slots=2, ranking="momentum126", sizing="equal")
    new_rules = AllocParams(slots=3, ranking="signal_score", sizing="equal")

    performance_schedule = [
        ScheduledParams(old_rules, dates[1], dates[3]),
        ScheduledParams(new_rules, dates[4], dates[-1]),
    ]
    execution_schedule, decision_start = seed_first_oos_decision(
        performance_schedule, dates
    )
    nav = runner.run_schedule(
        execution_schedule,
        decision_start,
        dates[-1],
    )

    assert nav.index.equals(dates)
    assert runner.continuous_result is not None
    trades = runner.continuous_result.trades_detail.set_index("symbol")
    assert set(trades.index) == {"OLD", "NEW"}
    assert trades.at["OLD", "entry_date"] == str(dates[3].date())
    assert trades.at["NEW", "entry_date"] == str(dates[4].date())
    # OLD retains fold one's 1/2-book sizing after crossing the boundary; NEW
    # receives fold two's 1/3-book sizing while OLD remains live.
    assert np.isclose(float(trades.at["OLD", "weight_at_entry"]), 0.5)
    # Whole-share execution rounds the exact third to 0.3333 at this capital.
    assert np.isclose(
        float(trades.at["NEW", "weight_at_entry"]), 1.0 / 3.0, atol=1e-4
    )
    assert int(runner.continuous_result.config_extra["event_config_schedule_periods"]) == 2


def test_fixed_allocation_surface_uses_one_continuous_curve() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=4), name="date")
    result = CellResult(
        nav=pd.Series([100.0, 110.0, 110.0, 121.0], index=dates),
        nav_gross=pd.Series([100.0, 111.0, 111.0, 123.21], index=dates),
        n_plans=3,
        n_taken=2,
        avg_open_positions=1.25,
        taken_keys=set(),
    )
    folds = [
        (dates[0], dates[0], dates[1]),
        (dates[0], dates[2], dates[3]),
    ]

    row = surface_row(
        AllocParams(slots=2, ranking="fifo", sizing="equal"),
        result,
        pd.DataFrame(),
        years=1.0,
        folds=folds,
    )

    assert row["execution_posture"] == "continuous-fixed-params"
    assert row["candidate_plans"] == 3
    assert row["trades_taken"] == 2
    assert row["fold_returns_pct"] == [10.0, 10.0]
