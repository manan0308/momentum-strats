from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from wf_family import (  # noqa: E402
    ScheduledParams,
    metric_selector,
    normalize_continuous_oos_curve,
    seed_first_oos_decision,
)
from wf_hitpicks import (  # noqa: E402
    BullSnapshot,
    HitpicksParams,
    hitpicks_scheduled_weight_fn,
)
from wf_momentum_pit import MomentumParams, momentum_scheduled_weight_fn  # noqa: E402
from wf_rotate3 import Rotate3Params, rotate3_scheduled_weight_fn  # noqa: E402
from wf_swing_methods import MethodRunner, SimCosts, SwingMethodParams  # noqa: E402
from costs import build_cost_model  # noqa: E402


class DummyParams:
    label = "dummy"

    def as_dict(self) -> dict[str, object]:
        return {}


class NamedParams(DummyParams):
    def __init__(self, label: str) -> None:
        self.label = label


def test_metric_selector_skips_one_invalid_candidate_nav() -> None:
    selector = metric_selector("sharpe")
    invalid = pd.Series(
        [1.0, -0.1, np.inf], index=pd.bdate_range("2024-01-01", periods=3)
    )
    valid = pd.Series(
        [1.0, 1.01, 1.03], index=pd.bdate_range("2024-01-01", periods=3)
    )
    choice = selector([(NamedParams("invalid"), invalid), (NamedParams("valid"), valid)])
    assert choice.params.label == "valid"
    assert np.isfinite(choice.value)


def test_metric_selector_refuses_when_every_candidate_nav_is_invalid() -> None:
    selector = metric_selector("sharpe")
    dates = pd.bdate_range("2024-01-01", periods=3)
    candidates = [
        (NamedParams("negative"), pd.Series([1.0, 0.5, -0.1], index=dates)),
        (NamedParams("nonfinite"), pd.Series([1.0, 1.1, np.inf], index=dates)),
    ]
    with pytest.raises(ValueError, match="no parameter candidate has a finite"):
        selector(candidates)


def test_metric_selector_refuses_all_non_finite_training_runs() -> None:
    selector = metric_selector("sharpe")
    with pytest.raises(ValueError, match="no parameter candidate has a finite"):
        selector([(DummyParams(), pd.Series([1.0]))])


def test_first_oos_config_is_extended_to_prior_decision_session() -> None:
    sessions = pd.bdate_range("2023-12-29", "2024-01-05")
    schedule = [
        ScheduledParams(DummyParams(), pd.Timestamp("2024-01-01"), sessions[-1])
    ]
    seeded, decision = seed_first_oos_decision(schedule, sessions)
    assert decision == pd.Timestamp("2023-12-29")
    assert seeded[0].active_start == decision
    assert seeded[0].test_start == pd.Timestamp("2024-01-01")
    assert schedule[0].test_start == pd.Timestamp("2024-01-01")


def test_each_new_fold_activates_on_its_prior_decision_session() -> None:
    sessions = pd.bdate_range("2024-01-01", periods=8)
    first = NamedParams("first")
    second = NamedParams("second")
    schedule = [
        ScheduledParams(first, sessions[1], sessions[4]),
        ScheduledParams(second, sessions[5], sessions[-1]),
    ]
    seeded, decision = seed_first_oos_decision(schedule, sessions)

    assert decision == sessions[0]
    assert seeded[0].test_start == sessions[1]
    assert seeded[1].test_start == sessions[5]
    assert seeded[0].active_start == sessions[0]
    assert seeded[0].active_end == sessions[3]
    assert seeded[1].active_start == sessions[4]
    assert seeded[1].active_end == sessions[-1]


def test_seeded_rupee_nav_is_fully_normalized_before_publication() -> None:
    dates = pd.bdate_range("1999-12-31", periods=4)
    raw = pd.Series(
        [1_000_000.0, 1_019_500.0, 1_021_925.0, 1_030_000.0], index=dates
    )
    visible, metadata = normalize_continuous_oos_curve(raw, dates[0], dates[1:])

    assert visible.index.equals(dates[1:])
    assert visible.iloc[0] == 1.0
    assert visible.iloc[1] == pytest.approx(1.021925)
    assert visible.iloc[-1] == pytest.approx(1.03)
    assert float(visible.max()) < 2.0
    assert float(visible.iloc[-1] / visible.iloc[0] - 1.0) == pytest.approx(0.03)
    assert metadata["hidden_seed_nav_raw"] == 1_000_000.0
    assert metadata["seed_row_published"] is False


def test_seeded_continuous_curve_requires_the_exact_session_grid() -> None:
    dates = pd.bdate_range("2024-01-01", periods=4)
    missing_middle = pd.Series([1_000_000.0, 1_010_000.0, 1_030_000.0], index=dates[[0, 1, 3]])
    with pytest.raises(ValueError, match="exact seeded session grid.*missing=1"):
        normalize_continuous_oos_curve(missing_middle, dates[0], dates[1:])


class View:
    def __init__(
        self,
        date: str,
        *,
        panel: pd.DataFrame | None = None,
        current: pd.Series | None = None,
    ) -> None:
        self.as_of = pd.Timestamp(date)
        self.eligible = list(panel.columns) if panel is not None else ["A", "B", "C"]
        self.current_weights = current if current is not None else pd.Series(dtype=float)
        self._panel = panel

    def panel(self, _field: str) -> pd.DataFrame:
        assert self._panel is not None
        return self._panel.loc[: self.as_of]


def test_legacy_momentum_switches_params_inside_one_continuous_callback() -> None:
    dates = pd.date_range("2024-01-01", periods=5, freq="D")
    panel = pd.DataFrame(
        {"A": [10, 11, 12, 13, 14], "B": [10, 10, 11, 13, 15], "C": [10, 9, 8, 9, 10]},
        index=dates,
    )
    schedule = [
        ScheduledParams(MomentumParams(2, 1), dates[0], dates[3]),
        ScheduledParams(MomentumParams(3, 2), dates[4], dates[4]),
    ]
    callback = momentum_scheduled_weight_fn(schedule)
    weights = callback(View("2024-01-05", panel=panel))
    assert len(weights) == 2
    assert abs(float(weights.sum()) - 1.0) < 1e-12


def test_portfolio_uses_next_fold_params_on_prior_close() -> None:
    dates = pd.bdate_range("2024-01-01", periods=8)
    panel = pd.DataFrame(
        {
            "A": np.arange(10.0, 18.0),
            "B": np.arange(10.0, 26.0, 2.0),
            "C": np.arange(10.0, 34.0, 3.0),
        },
        index=dates,
    )
    performance_schedule = [
        ScheduledParams(MomentumParams(2, 1), dates[1], dates[4]),
        ScheduledParams(MomentumParams(2, 2), dates[5], dates[-1]),
    ]
    execution_schedule, _ = seed_first_oos_decision(performance_schedule, dates)
    callback = momentum_scheduled_weight_fn(execution_schedule)

    assert len(callback(View(str(dates[3].date()), panel=panel))) == 1
    # dates[4] is the close immediately before fold two starts. Its target fills
    # on dates[5], so it must already use fold two's wider book.
    assert len(callback(View(str(dates[4].date()), panel=panel))) == 2


class RankCache:
    def ranked(self, _view: View) -> pd.Series:
        return pd.Series([3.0, 2.0, 1.0], index=["B", "C", "A"])


def test_legacy_rotate3_boundary_uses_engine_owned_incumbent() -> None:
    schedule = [
        ScheduledParams(
            Rotate3Params(keep_rank=2, max_keep=1, book=2),
            pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31"),
        ),
        ScheduledParams(
            Rotate3Params(keep_rank=3, max_keep=1, book=2),
            pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31"),
        ),
    ]
    callback = rotate3_scheduled_weight_fn(schedule, RankCache())
    weights = callback(View("2025-01-02", current=pd.Series({"A": 0.5, "X": 0.5})))
    assert set(weights.index) == {"A", "B"}
    assert "C" not in weights.index


class SnapshotCache:
    def snapshot(self, _view: View) -> BullSnapshot:
        names = ["A", "B", "C"]
        return BullSnapshot(
            score=pd.Series([7.0, 9.0, 8.0], index=names),
            sma20=pd.Series([90.0, 90.0, 90.0], index=names),
            rsi=pd.Series([55.0, 55.0, 55.0], index=names),
            last=pd.Series([100.0, 100.0, 100.0], index=names),
            sector_rank=("Tech",),
            eligible=tuple(names),
        )


def test_legacy_hitpicks_same_params_keep_live_book_across_fold_boundary() -> None:
    params = HitpicksParams(min_score=6, n_sectors_allowed=1)
    schedule = [
        ScheduledParams(params, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-15")),
        ScheduledParams(params, pd.Timestamp("2024-01-16"), pd.Timestamp("2024-01-31")),
    ]
    callback = hitpicks_scheduled_weight_fn(
        schedule,
        SnapshotCache(),
        {"A": "Tech", "B": "Tech", "C": "Tech"},
        pd.Series([100.0], index=[pd.Timestamp("2024-01-01")]),
    )
    callback(View("2024-01-08", current=pd.Series(dtype=float)))
    weights = callback(View("2024-01-16", current=pd.Series({"A": 0.7})))
    assert list(weights.index) == ["A"]
    assert 0.0 < float(weights.iloc[0]) < 1.0


class SwingCache:
    def __init__(self, signals: dict[str, pd.DataFrame]) -> None:
        self._signals = signals

    def signals(self, _params: SwingMethodParams) -> dict[str, pd.DataFrame]:
        return self._signals


def test_dispatcher_swing_runner_keeps_position_across_fold_boundary() -> None:
    dates = pd.date_range("2024-01-01", periods=6, freq="D")
    close = pd.DataFrame({"A": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]}, index=dates)
    entry = pd.DataFrame(False, index=dates, columns=["A"])
    exit_ = pd.DataFrame(False, index=dates, columns=["A"])
    entry.loc[dates[0], "A"] = True
    exit_.loc[dates[4], "A"] = True
    panels = {
        "close": close,
        "open": close,
        "member": pd.DataFrame(True, index=dates, columns=["A"]),
    }
    params = SwingMethodParams("kaufman", (("pct", 0.05),))
    schedule = [
        ScheduledParams(params, dates[0], dates[2]),
        ScheduledParams(params, dates[3], dates[-1]),
    ]
    runner = MethodRunner(
        SwingCache({"entry": entry, "exit": exit_}),
        panels,
        SimCosts(build_cost_model("flat", 0.0), slippage_bps=0.0, capital=1_000_000.0),
        "kaufman",
        set(),
    )
    nav = runner.run_schedule(schedule, dates[0], dates[-1])
    assert nav.index.equals(dates)
    assert runner.continuous_result is not None
    trades = runner.continuous_result.trades
    assert len(trades) == 1
    assert pd.Timestamp(trades.iloc[0]["entry_date"]) < dates[3]
    assert pd.Timestamp(trades.iloc[0]["exit_date"]) > dates[3]
