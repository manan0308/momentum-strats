"""Bitwise proof for cached dedicated gold-overlay training paths."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_BACKTEST = Path(__file__).resolve().parent.parent
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

import wf_family  # noqa: E402
from data_api import OhlcvStore, Universe, UniverseSpec, load_index_asset  # noqa: E402
from engine import PortfolioConfig, run_portfolio_backtest  # noqa: E402
from pipeline.runner import TrainingPrefixCache  # noqa: E402
from wf_gold_overlay import GOLD, GoldParams, gold_overlay_weight_fn  # noqa: E402
from wf_rotate3 import ScoreCache  # noqa: E402


def _gold_fixture() -> tuple[OhlcvStore, Universe, pd.DatetimeIndex, pd.Timestamp]:
    gold = load_index_asset(GOLD, "2019-01-01", "2023-12-31").iloc[:520].copy()
    dates = pd.DatetimeIndex(gold.index, name="date")
    if len(dates) < 400:
        raise AssertionError("real GOLDBEES fixture needs at least 400 sessions")
    frames: dict[str, pd.DataFrame] = {GOLD: gold}
    equity_symbols = tuple(f"EQ{i:02d}" for i in range(12))
    x = np.arange(len(dates), dtype=float)
    for i, symbol in enumerate(equity_symbols):
        returns = 0.00025 + 0.00004 * i + 0.002 * np.sin(x / (7.0 + i))
        close = 100.0 * np.cumprod(1.0 + returns)
        frames[symbol] = pd.DataFrame(
            {
                "open": close * 0.999,
                "high": close * 1.006,
                "low": close * 0.994,
                "close": close,
                "volume": 1_000_000.0,
            },
            index=dates,
        )
    store = OhlcvStore(frames)
    universe = Universe(store, UniverseSpec(symbols=equity_symbols))
    return store, universe, dates, pd.Timestamp(gold.index[19])


@pytest.mark.parametrize(
    ("cost_model", "cost_bps"),
    [("flat", 10.0), ("groww", 10.0)],
)
def test_real_gold_external_asset_cached_prefix_is_bitwise_exact(
    cost_model: str, cost_bps: float
) -> None:
    store, universe, dates, tradable_from = _gold_fixture()
    params = GoldParams(0.3)
    folds = [
        (dates[0], dates[260], dates[359]),
        (dates[0], dates[380], dates[479]),
    ]
    score_cache = ScoreCache()
    calls: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    def runner(
        selected: GoldParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        calls.append((pd.Timestamp(start), pd.Timestamp(end)))
        result = run_portfolio_backtest(
            store,
            PortfolioConfig(
                strategy=f"gold_cache_{cost_model}",
                rebalance="monthly",
                top_n=10,
                cost_model=cost_model,
                cost_bps=cost_bps,
                capital=1_000_000.0,
                slippage_bps=5.0,
            ),
            start,
            end,
            weight_fn=gold_overlay_weight_fn(selected, score_cache, tradable_from),
            universe=universe,
            universe_label="synthetic_equities+real_GOLDBEES",
            declared_external_assets=(GOLD,),
        )
        return pd.Series(result.nav)

    expected = [
        runner(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]
    calls.clear()
    cached = TrainingPrefixCache(runner, [params], folds, enabled=True)
    actual = [
        cached(params, train_start, test_start - pd.Timedelta(days=1))
        for train_start, test_start, _ in folds
    ]

    for old, prefix in zip(expected, actual):
        pd.testing.assert_series_equal(old, prefix, check_names=False, rtol=0, atol=0)
    assert calls == [(dates[0], dates[380] - pd.Timedelta(days=1))]
    assert cached.stats()["cached_training_runs"] == 1
    assert cached.stats()["training_runs_avoided"] == 1


@pytest.mark.parametrize("universe_name", ["top500", "top750", "top1000"])
def test_common_2007_2012_matrix_has_one_fixed_training_start(
    universe_name: str,
) -> None:
    # The cache is universe-agnostic; this pins the exact common-window geometry
    # requested for the three native liquidity universes.
    sessions = pd.DatetimeIndex(
        pd.bdate_range("2007-01-31", "2026-08-07"), name="date"
    )
    folds = wf_family.fold_edges(sessions, "2012-01-01", 12)
    assert len(folds) == 15, universe_name
    assert {train_start for train_start, _, _ in folds} == {sessions[0]}
    params = GoldParams(0.0)
    cache = TrainingPrefixCache(
        lambda _params, start, end: pd.Series(
            1.0, index=sessions[(sessions >= start) & (sessions <= end)]
        ),
        [params],
        folds,
        enabled=True,
    )
    for train_start, test_start, _ in folds:
        cache(params, train_start, test_start - pd.Timedelta(days=1))
    stats = cache.stats()
    assert stats["uncached_training_runs"] == 15
    assert stats["cached_training_runs"] == 1
    assert stats["engine_run_reduction_factor"] == 15.0
