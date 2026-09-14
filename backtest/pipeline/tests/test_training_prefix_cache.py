"""Exactness regressions for native pipeline expanding-train caching."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_BACKTEST = Path(__file__).resolve().parents[2]
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

from data_api import OhlcvStore  # noqa: E402
from engine import (  # noqa: E402
    EventConfig,
    PortfolioConfig,
    run_event_backtest,
    run_portfolio_backtest,
)
from pipeline.runner import DropinParams, TrainingPrefixCache  # noqa: E402


def _frame(dates: pd.DatetimeIndex, closes: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": closes,
            "high": closes * 1.01,
            "low": closes * 0.99,
            "close": closes,
            "volume": 1_000_000.0,
        },
        index=dates,
    )


def _folds(dates: pd.DatetimeIndex):
    return [
        (dates[0], dates[20], dates[39]),
        (dates[0], dates[40], dates[59]),
    ]


def test_portfolio_cached_training_prefixes_equal_old_per_fold_runs() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=70), name="date")
    a = 100.0 * np.cumprod(1.0 + 0.001 + 0.003 * np.sin(np.arange(len(dates))))
    b = 100.0 * np.cumprod(1.0 + 0.0005 - 0.002 * np.sin(np.arange(len(dates))))
    store = OhlcvStore({"A": _frame(dates, a), "B": _frame(dates, b)})
    params = DropinParams({"pick": "A"}, "pick_A")
    folds = _folds(dates)
    calls: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    def runner(
        selected: DropinParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        calls.append((pd.Timestamp(start), pd.Timestamp(end)))
        result = run_portfolio_backtest(
            store,
            PortfolioConfig(
                strategy="cache_fixture",
                rebalance="weekly",
                top_n=1,
                cost_model="flat",
                cost_bps=10.0,
                slippage_bps=5.0,
            ),
            start,
            end,
            weight_fn=lambda _view: pd.Series({selected.values["pick"]: 1.0}),
        )
        return pd.Series(result.nav)

    expected = [
        runner(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]
    calls.clear()
    cache = TrainingPrefixCache(runner, [params], folds, enabled=True)
    actual = [
        cache(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]

    for old, cached in zip(expected, actual):
        pd.testing.assert_series_equal(old, cached, check_names=False, rtol=0, atol=0)
    assert calls == [(dates[0], dates[40] - pd.Timedelta(days=1))]
    assert cache.stats() == {
        "enabled": True,
        "disabled_reason": None,
        "causal_equivalence": "exact expanding NAV prefix",
        "common_train_start": str(dates[0].date()),
        "last_train_end": str((dates[40] - pd.Timedelta(days=1)).date()),
        "n_folds": 2,
        "n_combos": 1,
        "uncached_training_runs": 2,
        "planned_cached_training_runs": 1,
        "cached_training_runs": 1,
        "training_runs_avoided": 1,
        "engine_run_reduction_factor": 2.0,
        "estimated_expanding_span_work_reduction_factor": pytest.approx(
            (
                ((dates[20] - pd.Timedelta(days=1)) - dates[0]).days + 1
                + ((dates[40] - pd.Timedelta(days=1)) - dates[0]).days + 1
            )
            / (((dates[40] - pd.Timedelta(days=1)) - dates[0]).days + 1),
            abs=1e-6,
        ),
        "prefix_requests": 2,
        "cache_hits": 1,
        "delegated_calls": 0,
        "build_seconds": pytest.approx(cache.build_seconds, abs=1e-6),
        "slice_seconds": pytest.approx(cache.slice_seconds, abs=1e-6),
    }


def test_event_training_stays_uncached_and_exactly_matches_per_fold_runner() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=70), name="date")
    closes = np.linspace(100.0, 120.0, len(dates))
    store = OhlcvStore({"A": _frame(dates, closes)})
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "A", "trigger": 100.0, "stop": 80.0}]
    )
    params = DropinParams({"hold": 100}, "hold_100")
    folds = _folds(dates)
    calls: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    def runner(
        _selected: DropinParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        calls.append((pd.Timestamp(start), pd.Timestamp(end)))
        result = run_event_backtest(
            store,
            signals,
            EventConfig(
                strategy="event_cache_fixture",
                max_hold_days=100,
                target_r=50.0,
                max_stop_pct=0.20,
                slots=1,
                cost_model="flat",
                cost_bps=10.0,
                slippage_bps=5.0,
            ),
            start,
            end,
        )
        return pd.Series(result.nav)

    expected = [
        runner(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]
    calls.clear()
    cache = TrainingPrefixCache(
        runner,
        [params],
        folds,
        enabled=False,
        disabled_reason="EVENT terminal period_end liquidation and fees are end-dependent",
    )
    actual = [
        cache(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]

    for old, uncached in zip(expected, actual):
        pd.testing.assert_series_equal(old, uncached, check_names=False, rtol=0, atol=0)
    assert len(calls) == 2
    stats = cache.stats()
    assert stats["enabled"] is False
    assert stats["cached_training_runs"] == 2
    assert stats["training_runs_avoided"] == 0
    assert stats["causal_equivalence"] == "uncached exact per-fold execution"


def test_training_prefix_cache_rejects_varying_train_starts() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=20), name="date")
    params = DropinParams({"x": 1}, "x1")
    folds = [
        (dates[0], dates[5], dates[9]),
        (dates[1], dates[10], dates[15]),
    ]
    with pytest.raises(ValueError, match="one common expanding train start"):
        TrainingPrefixCache(
            lambda _params, _start, _end: pd.Series(dtype=float),
            [params],
            folds,
            enabled=True,
        )


def test_nontraining_and_oos_windows_are_never_served_from_prefix_cache() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=30), name="date")
    params = DropinParams({"x": 1}, "x1")
    folds = [(dates[0], dates[10], dates[19])]
    calls: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    def runner(
        _params: DropinParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        calls.append((pd.Timestamp(start), pd.Timestamp(end)))
        index = dates[(dates >= start) & (dates <= end)]
        return pd.Series(np.arange(1, len(index) + 1, dtype=float), index=index)

    cache = TrainingPrefixCache(runner, [params], folds, enabled=True)
    train_end = dates[10] - pd.Timedelta(days=1)
    cache(params, dates[0], train_end)
    # Different start: this represents a fixed full-reference or OOS window and
    # must execute independently rather than inherit any cached training state.
    oos = cache(params, dates[12], dates[18])

    assert calls == [(dates[0], train_end), (dates[12], dates[18])]
    assert list(oos.index) == list(dates[12:19])
    assert cache.stats()["delegated_calls"] == 1


def test_cached_prefix_preserves_nans_and_isolates_params_and_returned_series() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=8), name="date")
    params = DropinParams({"nested": [1]}, "mutable")
    folds = [
        (dates[0], dates[3], dates[4]),
        (dates[0], dates[6], dates[7]),
    ]
    calls = 0

    def runner(
        selected: DropinParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        nonlocal calls
        calls += 1
        # Simulate a hostile/stateful adapter. It must receive a private
        # snapshot rather than corrupt the grid object used as cache identity.
        selected.values["nested"].append(99)
        index = dates[(dates >= start) & (dates <= end)]
        values = np.arange(1, len(index) + 1, dtype=float)
        values[1] = np.nan
        return pd.Series(values, index=index, name="nav")

    cache = TrainingPrefixCache(runner, [params], folds, enabled=True)
    first_end = dates[3] - pd.Timedelta(days=1)
    last_end = dates[6] - pd.Timedelta(days=1)
    first = cache(params, dates[0], first_end)
    assert np.isnan(first.iloc[1])
    first.iloc[0] = 999.0

    later = cache(params, dates[0], last_end)
    assert calls == 1
    assert later.iloc[0] == 1.0, "caller mutation leaked back into cached NAV"
    assert np.isnan(later.iloc[1]), "NaN was dropped or filled by the cache"
    assert params.values == {"nested": [1]}, "runner mutated the original grid params"


def test_cache_rejects_duplicate_grid_points_and_out_of_window_nav() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2021-01-01", periods=12), name="date")
    params = DropinParams({"x": 1}, "x1")
    folds = [(dates[0], dates[8], dates[11])]
    with pytest.raises(ValueError, match="duplicate parameter combos"):
        TrainingPrefixCache(
            lambda _params, _start, _end: pd.Series(dtype=float),
            [params, DropinParams({"x": 1}, "same_values")],
            folds,
            enabled=True,
        )

    cache = TrainingPrefixCache(
        lambda _params, _start, _end: pd.Series(
            [1.0, 1.1], index=pd.DatetimeIndex([dates[0], dates[-1]])
        ),
        [params],
        folds,
        enabled=True,
    )
    with pytest.raises(ValueError, match="outside its requested window"):
        cache(params, dates[0], dates[8] - pd.Timedelta(days=1))
