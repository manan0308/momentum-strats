"""Smoke tests for the signals + ranking package.

Run from the backend directory:
    python -m pytest tests/test_signals.py -v

The fixture builds an in-memory DuckDB with the production schema, fabricates
~300 days of OHLCV with a deliberate breakout at the end, and a minimal set of
indicator columns (only the ones the templates need). It then exercises:
  * ``base_rates.compute_all`` and ``compute_pullback_profile``
  * ``classifier.run_today``
  * ``ranking.score.composite_score``
"""

from __future__ import annotations

from datetime import date, timedelta

import duckdb
import numpy as np
import pandas as pd
import pytest

from app.ranking.score import composite_score, compute_composite_score, historical_edge_factor
from app.signals import base_rates as br_mod
from app.signals.classifier import run_today
from app.signals.setups import SetupMatch

TICKER = "TESTCO"
N_DAYS = 320
START_DATE = date(2023, 1, 2)


# ---------------------------------------------------------------------------
# Schema setup (mirrors app.db._SCHEMA_STATEMENTS — kept inline so tests don't
# depend on the production migration code path).
# ---------------------------------------------------------------------------


_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS ohlcv (
        ticker VARCHAR, date DATE, open DOUBLE, high DOUBLE, low DOUBLE,
        close DOUBLE, adj_close DOUBLE, volume BIGINT,
        PRIMARY KEY (ticker, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indicators (
        ticker VARCHAR, date DATE,
        ema_9 DOUBLE, ema_21 DOUBLE, ema_50 DOUBLE, ema_100 DOUBLE, ema_200 DOUBLE,
        sma_50 DOUBLE, sma_200 DOUBLE,
        rsi_14 DOUBLE, rsi_14_w DOUBLE,
        macd DOUBLE, macd_signal DOUBLE, macd_hist DOUBLE,
        atr_14 DOUBLE, atr_pct DOUBLE, adx_14 DOUBLE, di_plus DOUBLE, di_minus DOUBLE,
        bb_upper DOUBLE, bb_lower DOUBLE, bb_mid DOUBLE, bb_width_pct DOUBLE,
        donchian_high_20 DOUBLE, donchian_low_20 DOUBLE,
        donchian_high_55 DOUBLE, donchian_low_55 DOUBLE,
        high_52w DOUBLE, low_52w DOUBLE, pct_from_52w_high DOUBLE, pct_from_52w_low DOUBLE,
        atr_percentile DOUBLE, bb_width_percentile DOUBLE, days_above_ema50 INTEGER,
        weekly_trend VARCHAR, monthly_trend VARCHAR, mtf_alignment_score INTEGER,
        rs_vs_nifty_21d DOUBLE, rs_vs_nifty_63d DOUBLE, rs_vs_sector_21d DOUBLE,
        weinstein_stage INTEGER, momentum_acceleration VARCHAR, hurst_exponent DOUBLE,
        obv DOUBLE, cmf_20 DOUBLE, volume_trend VARCHAR,
        PRIMARY KEY (ticker, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS base_rates (
        ticker VARCHAR, setup_name VARCHAR, horizon_days INTEGER,
        n_episodes INTEGER, mean_return_pct DOUBLE, median_return_pct DOUBLE,
        win_rate_pct DOUBLE, std_pct DOUBLE, last_computed_at TIMESTAMP,
        PRIMARY KEY (ticker, setup_name, horizon_days)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pullback_profile (
        ticker VARCHAR PRIMARY KEY,
        n_pullbacks INTEGER, median_pullback_pct DOUBLE,
        p25_pullback_pct DOUBLE, p75_pullback_pct DOUBLE,
        max_pullback_pct DOUBLE, last_computed_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS setup_matches (
        as_of_date DATE, ticker VARCHAR, setup_name VARCHAR,
        score DOUBLE, historical_edge_pct DOUBLE, historical_win_rate_pct DOUBLE,
        notes VARCHAR,
        PRIMARY KEY (as_of_date, ticker, setup_name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ticker_state (
        ticker VARCHAR PRIMARY KEY,
        first_date DATE, last_date DATE,
        last_full_refresh TIMESTAMP, last_incremental_update TIMESTAMP,
        last_base_rates_compute TIMESTAMP,
        needs_full_refresh BOOLEAN DEFAULT FALSE
    )
    """,
]


# ---------------------------------------------------------------------------
# Synthetic data
# ---------------------------------------------------------------------------


def _bdates(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range(start=START_DATE, periods=n)


def _make_ohlcv() -> pd.DataFrame:
    """A clean upward-drifting series with a sharp breakout in the last 5 bars."""
    rng = np.random.default_rng(7)
    dates = _bdates(N_DAYS)
    base = np.linspace(100.0, 180.0, N_DAYS)
    noise = rng.normal(0.0, 1.2, N_DAYS)
    close = base + noise

    # Engineer a tight consolidation in the 30 bars before the breakout, then a
    # sharp 5-bar breakout with elevated volume.
    consol_start = N_DAYS - 30
    breakout_start = N_DAYS - 5
    close[consol_start:breakout_start] = close[consol_start - 1] + rng.normal(
        0, 0.4, breakout_start - consol_start
    )
    breakout_jump = np.linspace(2.0, 12.0, N_DAYS - breakout_start)
    close[breakout_start:] = close[breakout_start - 1] + breakout_jump

    high = close + 0.6
    low = close - 0.6
    open_ = np.r_[close[0], close[:-1]]
    volume = np.full(N_DAYS, 1_500_000, dtype=np.int64)
    # Volume surge on breakout days
    volume[breakout_start:] = 4_500_000

    return pd.DataFrame(
        {
            "ticker": TICKER,
            "date": dates.date,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "adj_close": close,
            "volume": volume,
        }
    )


def _ema(series: np.ndarray, span: int) -> np.ndarray:
    return pd.Series(series).ewm(span=span, adjust=False).mean().to_numpy()


def _rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    delta = np.diff(close, prepend=close[0])
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    avg_gain = pd.Series(gain).ewm(alpha=1 / period, adjust=False).mean().to_numpy()
    avg_loss = pd.Series(loss).ewm(alpha=1 / period, adjust=False).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = np.where(avg_loss == 0, np.inf, avg_gain / avg_loss)
    out = 100.0 - 100.0 / (1.0 + rs)
    out[:period] = 50.0
    return out


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    prev_close = np.r_[close[0], close[:-1]]
    tr = np.maximum.reduce([high - low, np.abs(high - prev_close), np.abs(low - prev_close)])
    return pd.Series(tr).rolling(period, min_periods=1).mean().to_numpy()


def _make_indicators(ohlcv: pd.DataFrame) -> pd.DataFrame:
    close = ohlcv["close"].to_numpy()
    high = ohlcv["high"].to_numpy()
    low = ohlcv["low"].to_numpy()

    ema_9 = _ema(close, 9)
    ema_21 = _ema(close, 21)
    ema_50 = _ema(close, 50)
    ema_100 = _ema(close, 100)
    ema_200 = _ema(close, 200)
    rsi14 = _rsi(close, 14)
    atr14 = _atr(high, low, close, 14)

    high_s = pd.Series(high)
    low_s = pd.Series(low)
    don_high_20 = high_s.rolling(20, min_periods=1).max().to_numpy()
    don_low_20 = low_s.rolling(20, min_periods=1).min().to_numpy()
    don_high_55 = high_s.rolling(55, min_periods=1).max().to_numpy()
    don_low_55 = low_s.rolling(55, min_periods=1).min().to_numpy()

    high_52w = high_s.rolling(252, min_periods=1).max().to_numpy()
    low_52w = low_s.rolling(252, min_periods=1).min().to_numpy()
    pct_from_52w_high = (close - high_52w) / high_52w * 100.0
    pct_from_52w_low = (close - low_52w) / low_52w * 100.0

    atr_pct = atr14 / close * 100.0

    # Bollinger bands (20, 2)
    mid = pd.Series(close).rolling(20, min_periods=1).mean().to_numpy()
    std = pd.Series(close).rolling(20, min_periods=1).std(ddof=0).fillna(0.0).to_numpy()
    bb_upper = mid + 2 * std
    bb_lower = mid - 2 * std
    bb_width_pct = np.where(mid > 0, (bb_upper - bb_lower) / mid * 100.0, 0.0)

    # Percentile rank (over the full window so far) — this gives a value in [0,100].
    bb_width_pctile = pd.Series(bb_width_pct).rank(pct=True).to_numpy() * 100.0
    atr_pctile = pd.Series(atr_pct).rank(pct=True).to_numpy() * 100.0

    n = len(ohlcv)
    df = pd.DataFrame(
        {
            "ticker": TICKER,
            "date": ohlcv["date"].values,
            "ema_9": ema_9,
            "ema_21": ema_21,
            "ema_50": ema_50,
            "ema_100": ema_100,
            "ema_200": ema_200,
            "sma_50": pd.Series(close).rolling(50, min_periods=1).mean().to_numpy(),
            "sma_200": pd.Series(close).rolling(200, min_periods=1).mean().to_numpy(),
            "rsi_14": rsi14,
            "rsi_14_w": rsi14,
            "macd": np.zeros(n),
            "macd_signal": np.zeros(n),
            "macd_hist": np.zeros(n),
            "atr_14": atr14,
            "atr_pct": atr_pct,
            "adx_14": np.full(n, 30.0),  # constant strong trend so RS leader can pass
            "di_plus": np.full(n, 25.0),
            "di_minus": np.full(n, 15.0),
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "bb_mid": mid,
            "bb_width_pct": bb_width_pct,
            "donchian_high_20": don_high_20,
            "donchian_low_20": don_low_20,
            "donchian_high_55": don_high_55,
            "donchian_low_55": don_low_55,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "pct_from_52w_high": pct_from_52w_high,
            "pct_from_52w_low": pct_from_52w_low,
            "atr_percentile": atr_pctile,
            "bb_width_percentile": bb_width_pctile,
            "days_above_ema50": np.zeros(n, dtype=int),
            "weekly_trend": "up",
            "monthly_trend": "up",
            "mtf_alignment_score": np.full(n, 3, dtype=int),
            "rs_vs_nifty_21d": np.full(n, 5.0),
            "rs_vs_nifty_63d": np.full(n, 12.0),
            "rs_vs_sector_21d": np.full(n, 3.0),
            "weinstein_stage": np.full(n, 2, dtype=int),
            "momentum_acceleration": "accelerating",
            "hurst_exponent": np.full(n, 0.55),
            "obv": np.zeros(n),
            "cmf_20": np.full(n, 0.1),
            "volume_trend": "rising",
        }
    )
    return df


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _insert_dataframe(c: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame) -> None:
    """Insert a DataFrame into ``table`` via ``executemany`` to avoid the
    duckdb 0.10 + numpy 2 zero-copy registration crash."""
    cols = list(df.columns)
    placeholders = ", ".join(["?"] * len(cols))
    col_list = ", ".join(cols)
    rows = [tuple(_pyify(v) for v in row) for row in df.itertuples(index=False, name=None)]
    c.executemany(f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})", rows)


def _pyify(v):
    """Coerce numpy scalars into native Python types for DuckDB binding."""
    if v is None:
        return None
    if isinstance(v, np.floating):
        f = float(v)
        return None if np.isnan(f) else f
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


@pytest.fixture()
def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect(":memory:")
    for stmt in _SCHEMA:
        c.execute(stmt)
    ohlcv = _make_ohlcv()
    indicators = _make_indicators(ohlcv)
    _insert_dataframe(c, "ohlcv", ohlcv)
    _insert_dataframe(c, "indicators", indicators)
    last_date = ohlcv["date"].max()
    first_date = ohlcv["date"].min()
    c.execute(
        """
        INSERT INTO ticker_state
            (ticker, first_date, last_date, last_full_refresh,
             last_incremental_update, last_base_rates_compute, needs_full_refresh)
        VALUES (?, ?, ?, NULL, NULL, NULL, FALSE)
        """,
        [TICKER, first_date, last_date],
    )
    yield c
    c.close()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_compute_base_rates_populates_table(con: duckdb.DuckDBPyConnection) -> None:
    rows_written = br_mod.compute_all(con, TICKER)
    assert rows_written > 0

    rows = con.execute(
        "SELECT setup_name, horizon_days, n_episodes FROM base_rates WHERE ticker = ?",
        [TICKER],
    ).fetchall()
    assert rows
    by_pair = {(r[0], int(r[1])): int(r[2]) for r in rows}
    # Every supported setup x horizon must be present
    expected_pairs = {(s, h) for s in br_mod.SETUP_NAMES for h in br_mod.HORIZONS}
    assert set(by_pair.keys()) == expected_pairs

    # The synthetic series climbs steadily so donchian_breakout_20 must fire.
    bo20_counts = [n for (setup, _h), n in by_pair.items() if setup == "donchian_breakout_20"]
    assert max(bo20_counts) > 0


def test_compute_base_rates_uses_adjusted_close_for_returns(
    con: duckdb.DuckDBPyConnection,
) -> None:
    ticker = "ADJCO"
    n = 60
    dates = pd.bdate_range("2024-01-01", periods=n)
    close = np.full(n, 100.0)
    close[5] = 110.0
    adj_close = np.full(n, 100.0)
    adj_close[5] = 50.0
    adj_close[26] = 75.0
    ohlcv = pd.DataFrame(
        {
            "ticker": ticker,
            "date": dates.date,
            "open": np.r_[close[0], close[:-1]],
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "adj_close": adj_close,
            "volume": np.full(n, 1_000_000, dtype=np.int64),
        }
    )
    indicators = _make_indicators(ohlcv)
    indicators["ticker"] = ticker
    _insert_dataframe(con, "ohlcv", ohlcv)
    _insert_dataframe(con, "indicators", indicators)

    br_mod.compute_all(con, ticker)
    row = con.execute(
        """
        SELECT median_return_pct
        FROM base_rates
        WHERE ticker = ?
          AND setup_name = 'big_up_day'
          AND horizon_days = 21
        """,
        [ticker],
    ).fetchone()
    assert row is not None
    assert float(row[0]) == pytest.approx(50.0)


def test_compute_base_rates_clears_stale_rows_for_short_history(
    con: duckdb.DuckDBPyConnection,
) -> None:
    ticker = "STALECO"
    con.execute(
        """
        INSERT INTO base_rates
            (ticker, setup_name, horizon_days, n_episodes, mean_return_pct,
             median_return_pct, win_rate_pct, std_pct, last_computed_at)
        VALUES (?, 'big_up_day', 21, 12, 1.0, 1.0, 60.0, 2.0, CURRENT_TIMESTAMP)
        """,
        [ticker],
    )

    assert br_mod.compute_all(con, ticker) == 0
    count = con.execute(
        "SELECT COUNT(*) FROM base_rates WHERE ticker = ?",
        [ticker],
    ).fetchone()[0]
    assert int(count) == 0


def test_pullback_events_are_debounced() -> None:
    n = 40
    df = pd.DataFrame(
        {
            "open": np.full(n, 100.0),
            "high": np.full(n, 105.0),
            "low": np.full(n, 104.0),
            "close": np.full(n, 104.0),
            "volume": np.full(n, 1_000_000),
            "rsi_14": np.full(n, 50.0),
            "ema_21": np.full(n, 100.0),
            "ema_50": np.full(n, 110.0),
            "ema_200": np.full(n, 90.0),
        }
    )
    df.loc[20:24, "low"] = 100.0

    events = br_mod._detect_events(df)["pullback_to_ema21_in_uptrend"]
    assert events.tolist() == [20]


def test_compute_pullback_profile_runs(con: duckdb.DuckDBPyConnection) -> None:
    br_mod.compute_pullback_profile(con, TICKER)
    row = con.execute(
        """
        SELECT n_pullbacks, median_pullback_pct, max_pullback_pct
        FROM pullback_profile
        WHERE ticker = ?
        """,
        [TICKER],
    ).fetchone()
    assert row is not None
    n_pullbacks = int(row[0])
    assert n_pullbacks >= 0
    if n_pullbacks > 0:
        # Pullbacks are stored as negative percentages (drawdowns).
        assert float(row[1]) <= 0.0
        assert float(row[2]) <= 0.0


def test_classifier_inserts_at_least_one_match(con: duckdb.DuckDBPyConnection) -> None:
    br_mod.compute_all(con, TICKER)
    br_mod.compute_pullback_profile(con, TICKER)
    n = run_today(con, as_of_date=None)
    assert n >= 1

    rows = con.execute("SELECT setup_name, score, notes FROM setup_matches").fetchall()
    assert rows
    # All scores should be finite & non-negative.
    assert all(float(r[1]) >= 0 for r in rows)


def test_classifier_is_idempotent(con: duckdb.DuckDBPyConnection) -> None:
    br_mod.compute_all(con, TICKER)
    n1 = run_today(con)
    n2 = run_today(con)
    assert n1 == n2  # second run replaces, doesn't duplicate


def test_classifier_persists_historical_n_when_column_exists(
    con: duckdb.DuckDBPyConnection,
) -> None:
    con.execute("ALTER TABLE setup_matches ADD COLUMN historical_n_episodes INTEGER")
    br_mod.compute_all(con, TICKER)

    inserted = run_today(con)
    assert inserted >= 1
    row = con.execute(
        """
        SELECT count(*), min(historical_n_episodes)
        FROM setup_matches
        WHERE historical_n_episodes IS NOT NULL
        """
    ).fetchone()
    assert row is not None
    assert int(row[0]) >= 1
    assert int(row[1]) >= 0


def test_composite_score_liquidity_filter() -> None:
    match = SetupMatch(
        setup_name="fresh_breakout_with_volume",
        score=100.0,
        historical_edge_pct=5.0,
        historical_win_rate_pct=60.0,
        notes="x",
    )
    # Below threshold
    assert (
        composite_score(match, ticker_meta={}, nifty_above_200dma=True, median_turnover_20d_cr=1.0)
        is None
    )
    # Mid band -> 0.5 multiplier
    out_mid = composite_score(
        match, ticker_meta={}, nifty_above_200dma=True, median_turnover_20d_cr=5.0
    )
    out_high = composite_score(
        match, ticker_meta={}, nifty_above_200dma=True, median_turnover_20d_cr=50.0
    )
    assert out_mid is not None and out_high is not None
    assert out_high == pytest.approx(out_mid * 2.0)


def test_composite_score_regime_filter() -> None:
    bullish = SetupMatch(
        setup_name="fresh_breakout_with_volume",
        score=100.0,
        historical_edge_pct=5.0,
        historical_win_rate_pct=60.0,
        notes="x",
    )
    s_bull_up = composite_score(
        bullish, ticker_meta={}, nifty_above_200dma=True, median_turnover_20d_cr=50
    )
    s_bull_down = composite_score(
        bullish, ticker_meta={}, nifty_above_200dma=False, median_turnover_20d_cr=50
    )
    assert s_bull_up is not None and s_bull_down is not None
    # Bullish setup gets penalty when market is below 200dma.
    assert s_bull_down == pytest.approx(s_bull_up * 0.7)

    mr = SetupMatch(
        setup_name="mean_reversion_long",
        score=100.0,
        historical_edge_pct=5.0,
        historical_win_rate_pct=70.0,
        notes="x",
    )
    s_mr_down = composite_score(
        mr, ticker_meta={}, nifty_above_200dma=False, median_turnover_20d_cr=50
    )
    s_mr_up = composite_score(
        mr, ticker_meta={}, nifty_above_200dma=True, median_turnover_20d_cr=50
    )
    assert s_mr_down is not None and s_mr_up is not None
    # mean_reversion_long is treated as a bullish long entry; in either regime
    # the regime filter resolves to 1.0 (special-cased in down markets,
    # general-case bullish in up markets) so the two scores must match.
    assert s_mr_down == pytest.approx(s_mr_up)


def test_historical_edge_low_episode_penalty_stays_visible() -> None:
    assert historical_edge_factor(5.0, 60.0, n_episodes=3) == pytest.approx(0.7)
    assert historical_edge_factor(5.0, 60.0, n_episodes=30) == pytest.approx(2.0)

    low_n_score = compute_composite_score(
        100.0,
        {
            "setup_name": "fresh_breakout_with_volume",
            "historical_edge_pct": 5.0,
            "historical_win_rate_pct": 60.0,
            "n_episodes": 3,
        },
        {"median_turnover_20d_cr": 50.0},
        {"nifty_above_200dma": True},
    )

    assert low_n_score == pytest.approx(70.0)


_ = timedelta  # silence unused import warning
