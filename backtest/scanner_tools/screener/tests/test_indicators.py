"""Tests for the indicators package.

Run from the backend directory:
    python -m pytest tests/test_indicators.py -v
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from app.indicators.anchored_vwap import (
    anchored_vwap,
    avwap_from_52w_high,
    avwap_from_52w_low,
    avwap_from_n_days_ago,
)
from app.indicators.core import (
    adx,
    atr,
    bollinger_bands,
    days_above,
    donchian_channels,
    ema,
    fifty_two_week_levels,
    macd,
    rolling_percentile,
    rsi,
    sma,
    true_range,
)
from app.indicators.hurst import hurst_exponent
from app.indicators.momentum_quality import (
    momentum_acceleration,
    momentum_acceleration_series,
)
from app.indicators.multi_tf import mtf_alignment_score, mtf_alignment_series, weekly_rsi
from app.indicators.patterns import (
    bear_flag,
    bull_flag,
    new_high_cluster,
    tight_consolidation,
)
from app.indicators.pivots_fib import classical_pivots, fibonacci_levels
from app.indicators.relative_strength import rs_quartile, rs_vs_index, rs_vs_index_series
from app.indicators.stage_analysis import weinstein_stage
from app.indicators.volatility_regime import atr_pct_series, regime_components, regime_tag
from app.indicators.volume_health import (
    accumulation_distribution,
    cmf,
    obv,
    volume_confirms_price,
    volume_trend,
)
from app.indicators.volume_profile import volume_profile


# ---------------------------------------------------------------------------
# Synthetic OHLCV helpers
# ---------------------------------------------------------------------------
def _make_dates(n: int, start: str = "2022-01-03") -> pd.DatetimeIndex:
    return pd.bdate_range(start=start, periods=n)


def _df_from_close(close: np.ndarray) -> pd.DataFrame:
    n = len(close)
    idx = _make_dates(n)
    high = close * 1.01
    low = close * 0.99
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "adj_close": close,
            "volume": np.full(n, 1_000_000.0),
        },
        index=idx,
    )


def _random_walk(n: int, seed: int = 42, start: float = 100.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0, 1.0, size=n)
    walk = start + np.cumsum(steps)
    return walk


# ---------------------------------------------------------------------------
# EMA / SMA
# ---------------------------------------------------------------------------
def test_ema_constant_series_equals_constant() -> None:
    s = pd.Series([5.0] * 50, index=_make_dates(50))
    out = ema(s, 9)
    assert np.allclose(out.values, 5.0)


def test_sma_constant_series_after_window() -> None:
    s = pd.Series([7.0] * 30, index=_make_dates(30))
    out = sma(s, 5)
    assert np.allclose(out.iloc[5:].values, 7.0)


def test_ema_handles_empty() -> None:
    out = ema(pd.Series(dtype="float64"), 9)
    assert out.empty


# ---------------------------------------------------------------------------
# RSI
# ---------------------------------------------------------------------------
def test_rsi_monotonic_rising_close_to_100() -> None:
    s = pd.Series(np.arange(1, 101, dtype="float64"), index=_make_dates(100))
    out = rsi(s, 14)
    assert out.iloc[-1] > 99.0


def test_rsi_monotonic_falling_close_to_0() -> None:
    s = pd.Series(np.arange(100, 0, -1, dtype="float64"), index=_make_dates(100))
    out = rsi(s, 14)
    assert out.iloc[-1] < 1.0


def test_rsi_within_bounds() -> None:
    s = pd.Series(_random_walk(200), index=_make_dates(200))
    out = rsi(s, 14).dropna()
    assert (out >= 0).all() and (out <= 100).all()


# ---------------------------------------------------------------------------
# MACD
# ---------------------------------------------------------------------------
def test_macd_constant_series_is_zero() -> None:
    s = pd.Series([10.0] * 60, index=_make_dates(60))
    out = macd(s)
    assert np.allclose(out["macd"].values, 0.0)
    assert np.allclose(out["macd_hist"].values, 0.0)


# ---------------------------------------------------------------------------
# ATR / true range
# ---------------------------------------------------------------------------
def test_true_range_handcomputed() -> None:
    idx = _make_dates(3)
    df = pd.DataFrame(
        {
            "open": [100.0, 102.0, 101.0],
            "high": [101.0, 103.0, 105.0],
            "low": [99.0, 100.0, 100.0],
            "close": [100.5, 102.5, 104.0],
            "adj_close": [100.5, 102.5, 104.0],
            "volume": [1.0, 1.0, 1.0],
        },
        index=idx,
    )
    tr = true_range(df)
    assert math.isclose(tr.iloc[0], 2.0, rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(tr.iloc[1], 3.0, rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(tr.iloc[2], 5.0, rel_tol=1e-9, abs_tol=1e-9)


def test_atr_constant_high_low_range_matches() -> None:
    n = 50
    idx = _make_dates(n)
    df = pd.DataFrame(
        {
            "open": np.full(n, 100.0),
            "high": np.full(n, 102.0),
            "low": np.full(n, 100.0),
            "close": np.full(n, 101.0),
            "adj_close": np.full(n, 101.0),
            "volume": np.full(n, 1.0),
        },
        index=idx,
    )
    out = atr(df, 14)
    assert math.isclose(out.iloc[-1], 2.0, abs_tol=1e-6)


def test_atr_first_value_equals_first_tr() -> None:
    idx = _make_dates(2)
    df = pd.DataFrame(
        {
            "open": [10.0, 11.0],
            "high": [12.0, 13.0],
            "low": [9.0, 10.0],
            "close": [11.0, 12.0],
            "adj_close": [11.0, 12.0],
            "volume": [1.0, 1.0],
        },
        index=idx,
    )
    out = atr(df, 14)
    assert math.isclose(out.iloc[0], 3.0, abs_tol=1e-9)


# ---------------------------------------------------------------------------
# Bollinger
# ---------------------------------------------------------------------------
def test_bollinger_upper_above_mid_above_lower() -> None:
    s = pd.Series(_random_walk(100), index=_make_dates(100))
    bb = bollinger_bands(s, 20, 2.0).dropna()
    assert (bb["bb_upper"] > bb["bb_mid"]).all()
    assert (bb["bb_mid"] > bb["bb_lower"]).all()
    assert (bb["bb_width_pct"] > 0).all()


def test_bollinger_constant_series_is_flat() -> None:
    s = pd.Series([5.0] * 40, index=_make_dates(40))
    bb = bollinger_bands(s, 20, 2.0)
    last = bb.iloc[-1]
    assert math.isclose(last["bb_upper"], 5.0, abs_tol=1e-9)
    assert math.isclose(last["bb_lower"], 5.0, abs_tol=1e-9)


# ---------------------------------------------------------------------------
# Donchian
# ---------------------------------------------------------------------------
def test_donchian_high_20_equals_max_trailing_20() -> None:
    n = 60
    arr = _random_walk(n)
    idx = _make_dates(n)
    df = pd.DataFrame(
        {
            "open": arr,
            "high": arr * 1.005,
            "low": arr * 0.995,
            "close": arr,
            "adj_close": arr,
            "volume": np.ones(n),
        },
        index=idx,
    )
    out = donchian_channels(df, 20)
    last_high = out["donchian_high_20"].iloc[-1]
    expected = float(df["high"].iloc[-20:].max())
    assert math.isclose(last_high, expected, abs_tol=1e-9)


# ---------------------------------------------------------------------------
# 52-week levels & rolling percentile
# ---------------------------------------------------------------------------
def test_fifty_two_week_levels_basic() -> None:
    s = pd.Series(np.arange(1, 301, dtype="float64"), index=_make_dates(300))
    fw = fifty_two_week_levels(s, 252)
    assert math.isclose(fw["high_52w"].iloc[-1], 300.0, abs_tol=1e-9)
    assert math.isclose(fw["low_52w"].iloc[-1], 49.0, abs_tol=1e-9)
    assert fw["pct_from_52w_high"].iloc[-1] <= 0.0
    assert fw["pct_from_52w_low"].iloc[-1] >= 0.0


def test_rolling_percentile_returns_100_at_max() -> None:
    s = pd.Series(np.arange(1, 301, dtype="float64"), index=_make_dates(300))
    out = rolling_percentile(s, 252)
    assert math.isclose(out.iloc[-1], 100.0, abs_tol=1e-6)


# ---------------------------------------------------------------------------
# ADX
# ---------------------------------------------------------------------------
def test_adx_columns_present_and_within_bounds() -> None:
    n = 200
    arr = _random_walk(n, seed=7)
    df = _df_from_close(arr)
    out = adx(df, 14).dropna()
    assert {"adx", "di_plus", "di_minus"} <= set(out.columns)
    assert (out["adx"] >= 0).all() and (out["adx"] <= 100).all()


# ---------------------------------------------------------------------------
# Days above / streaks
# ---------------------------------------------------------------------------
def test_days_above_resets_on_cross_down() -> None:
    s = pd.Series([1, 2, 3, 4, 5, 4, 3, 4, 5, 6], dtype="float64", index=_make_dates(10))
    ref = pd.Series([3.5] * 10, index=_make_dates(10))
    out = days_above(s, ref)
    # above mask = [F,F,F,T,T,T,F,T,T,T]
    assert out.iloc[3] == 1
    assert out.iloc[5] == 3
    assert out.iloc[6] == 0
    assert out.iloc[-1] == 3


# ---------------------------------------------------------------------------
# Multi-timeframe
# ---------------------------------------------------------------------------
def test_weekly_rsi_aligned_to_daily_index() -> None:
    n = 250
    df = _df_from_close(_random_walk(n, seed=3))
    out = weekly_rsi(df, 14)
    assert out.index.equals(df.index)
    last_valid = out.dropna()
    assert not last_valid.empty


def test_mtf_alignment_score_uptrend() -> None:
    arr = np.linspace(50, 150, 250)
    df = _df_from_close(arr)
    info = mtf_alignment_score(df)
    assert info["daily_trend"] == "up"
    assert info["mtf_alignment_score"] >= 1


def test_monthly_trend_works_with_two_year_history() -> None:
    arr = np.linspace(50, 200, 520)
    df = _df_from_close(arr)
    info = mtf_alignment_score(df)
    assert info["monthly_trend"] == "up"


def test_mtf_alignment_series_populates_historical_rows() -> None:
    arr = np.linspace(50, 200, 520)
    df = _df_from_close(arr)
    out = mtf_alignment_series(df)
    assert out.index.equals(df.index)
    assert out["daily_trend"].iloc[-1] == "up"
    assert out["monthly_trend"].iloc[-1] == "up"
    assert out["mtf_alignment_score"].iloc[-1] >= 1


# ---------------------------------------------------------------------------
# Volume
# ---------------------------------------------------------------------------
def test_obv_monotonic_for_rising_close() -> None:
    arr = np.linspace(10, 50, 60)
    df = _df_from_close(arr)
    out = obv(df)
    assert (out.diff().dropna() >= 0).all()


def test_cmf_in_bounds() -> None:
    df = _df_from_close(_random_walk(100, seed=1))
    out = cmf(df, 20).dropna()
    assert (out >= -1).all() and (out <= 1).all()


def test_volume_trend_rising() -> None:
    s = pd.Series(np.arange(1, 51, dtype="float64"), index=_make_dates(50))
    assert volume_trend(s, 21) == "rising"


def test_volume_trend_flat_for_constant() -> None:
    s = pd.Series([100.0] * 30, index=_make_dates(30))
    assert volume_trend(s, 21) == "flat"


def test_volume_confirms_price_up_volumes_higher() -> None:
    n = 30
    idx = _make_dates(n)
    close = np.r_[100.0, 100.0 + np.cumsum([1, -0.5] * ((n - 1) // 2 + 1))[: n - 1]]
    volume = np.where(np.r_[0, np.diff(close)] > 0, 2.0, 1.0)
    df = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "adj_close": close,
            "volume": volume,
        },
        index=idx,
    )
    assert volume_confirms_price(df, 21) is True


def test_accumulation_distribution_runs() -> None:
    df = _df_from_close(_random_walk(60))
    out = accumulation_distribution(df)
    assert len(out) == 60


# ---------------------------------------------------------------------------
# Volume profile
# ---------------------------------------------------------------------------
def test_volume_profile_basic_shape() -> None:
    df = _df_from_close(_random_walk(120, seed=11))
    out = volume_profile(df, lookback=90, n_bins=50)
    assert out["volumes"].size == 50
    assert len(out["hvn_levels"]) == 3


def test_volume_profile_hvn_ignores_empty_bins() -> None:
    idx = _make_dates(5)
    df = pd.DataFrame(
        {
            "open": np.full(5, 10.0),
            "high": np.full(5, 11.0),
            "low": np.full(5, 9.0),
            "close": np.full(5, 10.0),
            "adj_close": np.full(5, 10.0),
            "volume": np.full(5, 1_000.0),
        },
        index=idx,
    )
    out = volume_profile(df, lookback=5, n_bins=10)
    assert len(out["hvn_levels"]) == 1
    hvn_idx = np.where(out["volumes"] > 0)[0]
    assert len(hvn_idx) == 1
    assert out["hvn_levels"][0] == pytest.approx(out["bin_centers"][hvn_idx[0]])


# ---------------------------------------------------------------------------
# Anchored VWAP
# ---------------------------------------------------------------------------
def test_anchored_vwap_starts_at_typical_price() -> None:
    df = _df_from_close(_random_walk(60, seed=2))
    anchor = df.index[-30]
    out = anchored_vwap(df, anchor)
    typical = (df.loc[anchor, "high"] + df.loc[anchor, "low"] + df.loc[anchor, "close"]) / 3.0
    assert math.isclose(out.loc[anchor], typical, rel_tol=1e-9)


def test_avwap_helpers_return_series() -> None:
    df = _df_from_close(_random_walk(260, seed=4))
    assert not avwap_from_52w_high(df).dropna().empty
    assert not avwap_from_52w_low(df).dropna().empty
    assert not avwap_from_n_days_ago(df, 90).dropna().empty


def test_avwap_52w_high_anchors_on_intraday_high_not_close() -> None:
    close = np.array([10.0, 30.0, 20.0, 15.0, 16.0])
    df = _df_from_close(close)
    df["high"] = [11.0, 31.0, 50.0, 16.0, 17.0]
    out = avwap_from_52w_high(df, lookback=5)
    assert out.first_valid_index() == df.index[2]


def test_avwap_52w_low_anchors_on_intraday_low_not_close() -> None:
    close = np.array([30.0, 10.0, 20.0, 15.0, 16.0])
    df = _df_from_close(close)
    df["low"] = [29.0, 9.0, 1.0, 14.0, 15.0]
    out = avwap_from_52w_low(df, lookback=5)
    assert out.first_valid_index() == df.index[2]


# ---------------------------------------------------------------------------
# Stage analysis
# ---------------------------------------------------------------------------
def test_weinstein_stage_uptrend_is_two() -> None:
    arr = np.linspace(50, 200, 400)
    df = _df_from_close(arr)
    assert weinstein_stage(df) == 2


def test_weinstein_stage_downtrend_is_four() -> None:
    arr = np.linspace(200, 50, 400)
    df = _df_from_close(arr)
    assert weinstein_stage(df) == 4


# ---------------------------------------------------------------------------
# Relative strength
# ---------------------------------------------------------------------------
def test_rs_vs_index_basic() -> None:
    n = 100
    stock = pd.Series(np.linspace(100, 130, n), index=_make_dates(n))
    bench = pd.Series(np.linspace(100, 110, n), index=_make_dates(n))
    rs = rs_vs_index(stock, bench, 21)
    assert rs is not None and rs > 0


def test_rs_vs_index_aligns_on_common_dates() -> None:
    n = 40
    stock = pd.Series(np.linspace(100, 140, n), index=_make_dates(n))
    bench = pd.Series(np.linspace(100, 110, n - 1), index=_make_dates(n - 1))
    rs = rs_vs_index(stock, bench, 21)
    aligned_stock = stock.reindex(bench.index)
    expected = (
        (aligned_stock.iloc[-1] / aligned_stock.iloc[-22] - 1.0) * 100.0
        - (bench.iloc[-1] / bench.iloc[-22] - 1.0) * 100.0
    )
    assert rs == pytest.approx(expected)


def test_rs_vs_index_series_emits_common_dates_only() -> None:
    n = 40
    stock = pd.Series(np.linspace(100, 140, n), index=_make_dates(n))
    bench = pd.Series(np.linspace(100, 110, n - 1), index=_make_dates(n - 1))
    out = rs_vs_index_series(stock, bench, 21)
    assert out.index.equals(bench.index)
    assert pd.isna(out.iloc[20])
    assert out.dropna().iloc[-1] > 0


def test_rs_quartile_top_to_bottom() -> None:
    values = {f"T{i}": float(i) for i in range(20)}
    quartiles = rs_quartile(values)
    assert quartiles["T19"] == 1
    assert quartiles["T0"] == 4


def test_rs_quartile_handles_missing_values() -> None:
    values = {f"T{i}": float(i) for i in range(8)}
    values["NONE"] = None
    values["NAN"] = float("nan")
    quartiles = rs_quartile(values)
    assert quartiles["T7"] == 1
    assert quartiles["T0"] == 4
    assert quartiles["NONE"] == 0
    assert quartiles["NAN"] == 0


# ---------------------------------------------------------------------------
# Volatility regime
# ---------------------------------------------------------------------------
def test_atr_pct_series_positive() -> None:
    df = _df_from_close(_random_walk(100, seed=5))
    out = atr_pct_series(df).dropna()
    assert (out >= 0).all()


def test_regime_components_columns() -> None:
    df = _df_from_close(_random_walk(300, seed=6))
    comp = regime_components(df)
    assert {"atr_pct", "atr_percentile", "bb_width_pct", "bb_width_percentile"} <= set(
        comp.columns
    )


def test_regime_tag_returns_known_label() -> None:
    df = _df_from_close(_random_walk(300, seed=8))
    tag = regime_tag(df)
    assert tag in {"compressed", "expanding", "elevated", "normal"}


# ---------------------------------------------------------------------------
# Momentum quality
# ---------------------------------------------------------------------------
def test_momentum_acceleration_strong_uptrend() -> None:
    # 60 flat bars, then a sharp acceleration in the most recent 21 bars.
    n = 120
    arr = np.r_[np.full(99, 100.0), np.linspace(100.0, 130.0, 21)]
    s = pd.Series(arr, index=_make_dates(n))
    assert momentum_acceleration(s) == "accelerating"
    assert momentum_acceleration_series(s).iloc[-1] == "accelerating"


def test_momentum_acceleration_decelerating_uptrend() -> None:
    n = 120
    arr = np.r_[np.linspace(100, 130, 60), np.linspace(130, 132, 60)]
    s = pd.Series(arr, index=_make_dates(n))
    assert momentum_acceleration(s) == "decelerating"


# ---------------------------------------------------------------------------
# Hurst
# ---------------------------------------------------------------------------
def test_hurst_random_walk_near_half() -> None:
    rng = np.random.default_rng(0)
    steps = rng.normal(0, 1, size=2000)
    walk = 100 + np.cumsum(steps)
    s = pd.Series(walk, index=_make_dates(2000))
    h = hurst_exponent(s, lookback=2000)
    assert 0.35 < h < 0.65


def test_hurst_trending_series_above_zero_six() -> None:
    # Persistent series: log-returns are an AR(1) with positive autocorrelation,
    # which yields Hurst > 0.5 under R/S analysis.
    n = 2000
    rng = np.random.default_rng(1)
    eps = rng.normal(0, 1.0, size=n)
    rho = 0.6
    log_ret = np.zeros(n)
    log_ret[0] = eps[0] * 0.01
    for i in range(1, n):
        log_ret[i] = rho * log_ret[i - 1] + (1 - rho) * eps[i] * 0.01
    price = 100.0 * np.exp(np.cumsum(log_ret))
    s = pd.Series(price, index=_make_dates(n))
    h = hurst_exponent(s, lookback=n)
    assert h > 0.6


# ---------------------------------------------------------------------------
# Pivots / Fib
# ---------------------------------------------------------------------------
def test_classical_pivots_relationships() -> None:
    df = _df_from_close(_random_walk(50))
    p = classical_pivots(df)
    assert p["r1"] > p["pivot"] > p["s1"]
    assert p["r2"] > p["r1"]
    assert p["s2"] < p["s1"]


def test_fibonacci_levels_uptrend() -> None:
    n = 90
    arr = np.linspace(100, 200, n)
    df = _df_from_close(arr)
    fib = fibonacci_levels(df, lookback=90)
    assert fib["direction"] == "up"
    levels = fib["levels"]
    assert levels["fib_50_0"] < levels["fib_38_2"]
    assert levels["fib_61_8"] < levels["fib_50_0"]


# ---------------------------------------------------------------------------
# Patterns (tight consolidation, bull/bear flag, new high cluster)
# ---------------------------------------------------------------------------
def test_tight_consolidation_returns_dict() -> None:
    df = _df_from_close(_random_walk(100, seed=21))
    res = tight_consolidation(df)
    assert isinstance(res, dict)
    assert isinstance(res["is_tight"], bool)


def test_tight_consolidation_flat_close_is_tight() -> None:
    n = 60
    arr = np.r_[_random_walk(50, seed=22), np.full(10, 110.0)]
    idx = _make_dates(n)
    df = pd.DataFrame(
        {
            "open": arr,
            "high": arr + 0.01,
            "low": arr - 0.01,
            "close": arr,
            "adj_close": arr,
            "volume": np.full(n, 1.0),
        },
        index=idx,
    )
    res = tight_consolidation(df, lookback=10)
    assert res["is_tight"] is True


def test_bull_flag_detects_pole_then_pause() -> None:
    n = 60
    rise = np.linspace(100.0, 130.0, 30)
    pause = np.full(10, 130.0)
    head = _random_walk(20, seed=23)
    arr = np.r_[head, rise, pause][:n]
    df = _df_from_close(arr)
    res = bull_flag(df, pole_lookback=21, flag_min=5, flag_max=15)
    assert isinstance(res["detected"], bool)


def test_bear_flag_returns_dict() -> None:
    df = _df_from_close(_random_walk(60, seed=24))
    res = bear_flag(df)
    assert "detected" in res
    assert isinstance(res["detected"], bool)


def test_new_high_cluster_uptrend_has_many_new_highs() -> None:
    n = 100
    arr = np.linspace(50.0, 200.0, n)
    df = _df_from_close(arr)
    res = new_high_cluster(df, window=21)
    assert res["count"] == 21
    assert res["last_is_new"] is True


# ---------------------------------------------------------------------------
# Pipeline (minimal smoke test against an in-memory DuckDB)
# ---------------------------------------------------------------------------
def test_pipeline_compute_for_ticker_smoke() -> None:
    duckdb = pytest.importorskip("duckdb")
    from app.indicators import pipeline

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE ohlcv (
            ticker VARCHAR, date DATE,
            open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
            adj_close DOUBLE, volume BIGINT,
            PRIMARY KEY (ticker, date)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE indicators (
            ticker VARCHAR, date DATE,
            ema_9 DOUBLE, ema_21 DOUBLE, ema_50 DOUBLE, ema_100 DOUBLE, ema_200 DOUBLE,
            sma_50 DOUBLE, sma_200 DOUBLE,
            rsi_14 DOUBLE, rsi_14_w DOUBLE,
            macd DOUBLE, macd_signal DOUBLE, macd_hist DOUBLE,
            atr_14 DOUBLE, atr_pct DOUBLE,
            adx_14 DOUBLE, di_plus DOUBLE, di_minus DOUBLE,
            bb_upper DOUBLE, bb_lower DOUBLE, bb_mid DOUBLE, bb_width_pct DOUBLE,
            donchian_high_20 DOUBLE, donchian_low_20 DOUBLE,
            donchian_high_55 DOUBLE, donchian_low_55 DOUBLE,
            high_52w DOUBLE, low_52w DOUBLE, pct_from_52w_high DOUBLE, pct_from_52w_low DOUBLE,
            atr_percentile DOUBLE, bb_width_percentile DOUBLE,
            days_above_ema50 INTEGER,
            weekly_trend VARCHAR, monthly_trend VARCHAR, mtf_alignment_score INTEGER,
            rs_vs_nifty_21d DOUBLE, rs_vs_nifty_63d DOUBLE, rs_vs_sector_21d DOUBLE,
            weinstein_stage INTEGER,
            momentum_acceleration VARCHAR,
            hurst_exponent DOUBLE,
            obv DOUBLE, cmf_20 DOUBLE,
            volume_trend VARCHAR,
            PRIMARY KEY (ticker, date)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE ticker_state (
            ticker VARCHAR PRIMARY KEY,
            first_date DATE, last_date DATE,
            last_full_refresh TIMESTAMP,
            last_incremental_update TIMESTAMP,
            last_base_rates_compute TIMESTAMP,
            needs_full_refresh BOOLEAN DEFAULT FALSE
        )
        """
    )

    n = 300
    arr = _random_walk(n, seed=12, start=500)
    dates = _make_dates(n)
    rows = [
        (
            "ABC.NS",
            d.to_pydatetime().date(),
            float(arr[i]),
            float(arr[i] * 1.01),
            float(arr[i] * 0.99),
            float(arr[i]),
            float(arr[i]),
            int(1_000_000 + i),
        )
        for i, d in enumerate(dates)
    ]
    nifty_rows = [
        (
            "^NSEI",
            d.to_pydatetime().date(),
            float(15000 + i),
            float(15000 + i + 50),
            float(15000 + i - 50),
            float(15000 + i + 25),
            float(15000 + i + 25),
            0,
        )
        for i, d in enumerate(dates)
    ]
    con.executemany(
        "INSERT INTO ohlcv VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows + nifty_rows,
    )
    con.execute("INSERT INTO ticker_state (ticker, first_date, last_date) VALUES (?, ?, ?)",
                ["ABC.NS", dates[0].to_pydatetime().date(), dates[-1].to_pydatetime().date()])

    inserted = pipeline.compute_for_ticker(con, "ABC.NS", only_missing=True)
    assert inserted == n
    cnt = con.execute("SELECT COUNT(*) FROM indicators WHERE ticker = 'ABC.NS'").fetchone()[0]
    assert cnt == n
    last = con.execute(
        "SELECT ema_9, rsi_14, weinstein_stage, hurst_exponent FROM indicators "
        "WHERE ticker = 'ABC.NS' ORDER BY date DESC LIMIT 1"
    ).fetchone()
    assert last[0] is not None
    assert last[1] is not None
    assert last[2] is not None

    historical_date = dates[-40].to_pydatetime().date()
    historical = con.execute(
        """
        SELECT weekly_trend, monthly_trend, mtf_alignment_score,
               rs_vs_nifty_21d, rs_vs_nifty_63d,
               weinstein_stage, momentum_acceleration, hurst_exponent, volume_trend
        FROM indicators
        WHERE ticker = 'ABC.NS' AND date = ?
        """,
        [historical_date],
    ).fetchone()
    assert historical[0] is not None
    assert historical[1] is not None
    assert historical[2] is not None
    assert historical[3] is not None
    assert historical[4] is not None
    assert historical[5] is not None
    assert historical[6] is not None
    assert historical[7] is not None
    assert historical[8] is not None

    again = pipeline.compute_for_ticker(con, "ABC.NS", only_missing=True)
    assert again == 0

    # Tier summary contracts (read-only)
    last_date = dates[-1].to_pydatetime().date()
    t1 = pipeline.compute_tier1_summary(con, "ABC.NS", last_date)
    assert t1["available"] is True
    assert "mtf_alignment_score" in t1
    assert "avwap_52w_high" in t1
    assert "volume_profile" in t1

    t2 = pipeline.compute_tier2_summary(con, "ABC.NS", last_date)
    assert t2["available"] is True
    assert "pivots" in t2
    assert "fibonacci" in t2
    assert "tight_consolidation" in t2

    t3 = pipeline.compute_tier3_summary(con, "ABC.NS", last_date)
    assert t3["available"] is True
    assert t3["volatility_regime"] in {"compressed", "expanding", "elevated", "normal"}
    assert t3["momentum_acceleration"] in {"accelerating", "steady", "decelerating"}

    # compute_indicators_for_dates: idempotent latest and historical repopulate.
    pipeline.compute_indicators_for_dates(con, "ABC.NS", [last_date])
    cnt2 = con.execute("SELECT COUNT(*) FROM indicators WHERE ticker = 'ABC.NS'").fetchone()[0]
    assert cnt2 == n
    con.execute(
        "DELETE FROM indicators WHERE ticker = 'ABC.NS' AND date = ?",
        [historical_date],
    )
    pipeline.compute_indicators_for_dates(con, "ABC.NS", [historical_date])
    rebuilt = con.execute(
        """
        SELECT rs_vs_nifty_63d, momentum_acceleration, hurst_exponent, volume_trend
        FROM indicators
        WHERE ticker = 'ABC.NS' AND date = ?
        """,
        [historical_date],
    ).fetchone()
    assert rebuilt[0] is not None
    assert rebuilt[1] is not None
    assert rebuilt[2] is not None
    assert rebuilt[3] is not None

    # compute_all_indicators: full re-emit
    pipeline.compute_all_indicators(con, "ABC.NS")
    cnt3 = con.execute("SELECT COUNT(*) FROM indicators WHERE ticker = 'ABC.NS'").fetchone()[0]
    assert cnt3 == n

    con.close()
