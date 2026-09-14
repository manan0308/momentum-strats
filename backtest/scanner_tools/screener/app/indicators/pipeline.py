"""DuckDB orchestrator: pull OHLCV, compute every indicator, upsert to ``indicators``.

This is the only indicators module that touches the database. The math
modules (``core``, ``multi_tf``, ...) remain pure functions of pandas
DataFrames and never import from ``app.db``.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from app.indicators.anchored_vwap import (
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
)
from app.indicators.hurst import hurst_exponent, hurst_exponent_series
from app.indicators.momentum_quality import (
    momentum_acceleration,
    momentum_acceleration_series,
)
from app.indicators.multi_tf import mtf_alignment_score, mtf_alignment_series, weekly_rsi

try:  # patterns is owned by another agent and may not be present yet.
    from app.indicators.patterns import (  # type: ignore[import-not-found]
        bear_flag,
        bull_flag,
        new_high_cluster,
        tight_consolidation,
    )
except ImportError:  # pragma: no cover
    bear_flag = None  # type: ignore[assignment]
    bull_flag = None  # type: ignore[assignment]
    new_high_cluster = None  # type: ignore[assignment]
    tight_consolidation = None  # type: ignore[assignment]
from app.indicators.pivots_fib import classical_pivots, fibonacci_levels
from app.indicators.relative_strength import rs_quartile, rs_vs_index, rs_vs_index_series
from app.indicators.stage_analysis import weinstein_stage, weinstein_stage_series
from app.indicators.volatility_regime import atr_pct_series, regime_components, regime_tag
from app.indicators.volume_health import (
    cmf,
    obv,
    volume_confirms_price,
    volume_trend,
    volume_trend_series,
)
from app.indicators.volume_profile import volume_profile

logger = logging.getLogger(__name__)


_INDICATOR_COLUMNS: tuple[str, ...] = (
    "ticker",
    "date",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_100",
    "ema_200",
    "sma_50",
    "sma_200",
    "rsi_14",
    "rsi_14_w",
    "macd",
    "macd_signal",
    "macd_hist",
    "atr_14",
    "atr_pct",
    "adx_14",
    "di_plus",
    "di_minus",
    "bb_upper",
    "bb_lower",
    "bb_mid",
    "bb_width_pct",
    "donchian_high_20",
    "donchian_low_20",
    "donchian_high_55",
    "donchian_low_55",
    "high_52w",
    "low_52w",
    "pct_from_52w_high",
    "pct_from_52w_low",
    "atr_percentile",
    "bb_width_percentile",
    "days_above_ema50",
    "weekly_trend",
    "monthly_trend",
    "mtf_alignment_score",
    "rs_vs_nifty_21d",
    "rs_vs_nifty_63d",
    "rs_vs_sector_21d",
    "weinstein_stage",
    "momentum_acceleration",
    "hurst_exponent",
    "obv",
    "cmf_20",
    "volume_trend",
)


# ---------------------------------------------------------------------------
# Helpers (DB I/O)
# ---------------------------------------------------------------------------
def _load_ohlcv(con: Any, ticker: str) -> pd.DataFrame:
    """Pull all OHLCV rows for ``ticker`` ordered by date ascending."""
    rows = con.execute(
        """
        SELECT date, open, high, low, close, adj_close, volume
        FROM ohlcv
        WHERE ticker = ?
        ORDER BY date ASC
        """,
        [ticker],
    ).fetchall()
    if not rows:
        return pd.DataFrame(
            columns=["open", "high", "low", "close", "adj_close", "volume"],
        )
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "adj_close", "volume"])
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    for col in ("open", "high", "low", "close", "adj_close"):
        df[col] = df[col].astype("float64")
    df["volume"] = df["volume"].astype("float64")
    return df


def _existing_dates(con: Any, ticker: str) -> set[pd.Timestamp]:
    rows = con.execute(
        "SELECT date FROM indicators WHERE ticker = ?",
        [ticker],
    ).fetchall()
    return {pd.Timestamp(r[0]) for r in rows}


def _list_tickers(con: Any) -> list[str]:
    rows = con.execute("SELECT ticker FROM ticker_state ORDER BY ticker").fetchall()
    return [r[0] for r in rows]


def _ticker_sector(con: Any, ticker: str) -> str | None:
    """Look up sector from constituents JSON via app.universe (late import)."""
    try:
        from app.universe import get_universe  # late import to keep DB-free
    except Exception:  # pragma: no cover
        return None
    for entry in get_universe():
        if entry["ticker"] == ticker:
            return entry["sector"]
    return None


def _resolve_sector_index(sector: str | None) -> str:
    """Pick the sector index ticker for ``sector`` (fallback to ^NSEI)."""
    if sector is None:
        return "^NSEI"
    try:
        from app.universe import sector_index_for  # late import

        return sector_index_for(sector)
    except Exception:  # pragma: no cover
        return "^NSEI"


# ---------------------------------------------------------------------------
# Per-ticker compute (pure DataFrame in / DataFrame out)
# ---------------------------------------------------------------------------
def _series_per_bar(df: pd.DataFrame) -> pd.DataFrame:
    """Compute every per-bar indicator (everything that has a value at each date)."""
    close = df["close"]
    out = pd.DataFrame(index=df.index, dtype="float64")

    out["ema_9"] = ema(close, 9)
    out["ema_21"] = ema(close, 21)
    out["ema_50"] = ema(close, 50)
    out["ema_100"] = ema(close, 100)
    out["ema_200"] = ema(close, 200)
    out["sma_50"] = sma(close, 50)
    out["sma_200"] = sma(close, 200)
    out["rsi_14"] = rsi(close, 14)
    out["rsi_14_w"] = weekly_rsi(df, 14)

    macd_df = macd(close)
    out["macd"] = macd_df["macd"]
    out["macd_signal"] = macd_df["macd_signal"]
    out["macd_hist"] = macd_df["macd_hist"]

    atr14 = atr(df, 14)
    out["atr_14"] = atr14
    out["atr_pct"] = atr_pct_series(df, 14)

    adx_df = adx(df, 14)
    out["adx_14"] = adx_df["adx"]
    out["di_plus"] = adx_df["di_plus"]
    out["di_minus"] = adx_df["di_minus"]

    bb = bollinger_bands(close)
    out["bb_upper"] = bb["bb_upper"]
    out["bb_lower"] = bb["bb_lower"]
    out["bb_mid"] = bb["bb_mid"]
    out["bb_width_pct"] = bb["bb_width_pct"]

    don20 = donchian_channels(df, 20)
    don55 = donchian_channels(df, 55)
    out["donchian_high_20"] = don20["donchian_high_20"]
    out["donchian_low_20"] = don20["donchian_low_20"]
    out["donchian_high_55"] = don55["donchian_high_55"]
    out["donchian_low_55"] = don55["donchian_low_55"]

    fw = fifty_two_week_levels(close)
    out["high_52w"] = fw["high_52w"]
    out["low_52w"] = fw["low_52w"]
    out["pct_from_52w_high"] = fw["pct_from_52w_high"]
    out["pct_from_52w_low"] = fw["pct_from_52w_low"]

    out["atr_percentile"] = rolling_percentile(out["atr_pct"], 252)
    out["bb_width_percentile"] = rolling_percentile(out["bb_width_pct"], 252)
    out["days_above_ema50"] = days_above(close, out["ema_50"]).astype("Int64")

    out["obv"] = obv(df)
    out["cmf_20"] = cmf(df, 20)
    return out


def _scalar_overlays(
    df: pd.DataFrame,
    bar_df: pd.DataFrame,
    nifty_close: pd.Series | None,
    sector_close: pd.Series | None,
) -> dict[str, Any]:
    """Compute scalar fields that only depend on the latest state."""
    mtf = mtf_alignment_score(df)
    weinstein = weinstein_stage(df)
    accel = momentum_acceleration(df["close"])
    h = hurst_exponent(df["close"])
    vt = volume_trend(bar_df["obv"], 21)

    rs21 = rs_vs_index(df["close"], nifty_close, 21) if nifty_close is not None else None
    rs63 = rs_vs_index(df["close"], nifty_close, 63) if nifty_close is not None else None
    rs_sec_21 = rs_vs_index(df["close"], sector_close, 21) if sector_close is not None else None

    return {
        "weekly_trend": mtf["weekly_trend"],
        "monthly_trend": mtf["monthly_trend"],
        "mtf_alignment_score": mtf["mtf_alignment_score"],
        "rs_vs_nifty_21d": rs21,
        "rs_vs_nifty_63d": rs63,
        "rs_vs_sector_21d": rs_sec_21,
        "weinstein_stage": int(weinstein),
        "momentum_acceleration": accel,
        "hurst_exponent": h,
        "volume_trend": vt,
    }


def _historical_overlays(
    df: pd.DataFrame,
    bar_df: pd.DataFrame,
    nifty_close: pd.Series | None,
    sector_close: pd.Series | None,
) -> pd.DataFrame:
    """Compute overlay columns as of each daily bar where feasible."""
    out = pd.DataFrame(index=df.index)

    mtf = mtf_alignment_series(df)
    out["weekly_trend"] = mtf["weekly_trend"].reindex(df.index).fillna("neutral")
    out["monthly_trend"] = mtf["monthly_trend"].reindex(df.index).fillna("neutral")
    out["mtf_alignment_score"] = (
        mtf["mtf_alignment_score"].reindex(df.index).fillna(0).astype("int64")
    )

    if nifty_close is not None:
        out["rs_vs_nifty_21d"] = rs_vs_index_series(df["close"], nifty_close, 21).reindex(df.index)
        out["rs_vs_nifty_63d"] = rs_vs_index_series(df["close"], nifty_close, 63).reindex(df.index)
    else:
        out["rs_vs_nifty_21d"] = np.nan
        out["rs_vs_nifty_63d"] = np.nan

    if sector_close is not None:
        out["rs_vs_sector_21d"] = rs_vs_index_series(df["close"], sector_close, 21).reindex(
            df.index
        )
    else:
        out["rs_vs_sector_21d"] = np.nan

    out["weinstein_stage"] = weinstein_stage_series(df).reindex(df.index).astype("Int64")
    out["momentum_acceleration"] = momentum_acceleration_series(df["close"]).reindex(df.index)
    out["hurst_exponent"] = hurst_exponent_series(df["close"]).reindex(df.index)
    out["volume_trend"] = volume_trend_series(bar_df["obv"], 21).reindex(df.index)
    return out


def _coerce(value: Any) -> Any:
    """Convert NaN / pandas-NA to Python None for DuckDB INSERT."""
    if value is None:
        return None
    if isinstance(value, float):
        if np.isnan(value):
            return None
        return float(value)
    if isinstance(value, np.floating):
        v = float(value)
        return None if np.isnan(v) else v
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().date()
    if value is pd.NA:
        return None
    return value


def _row_for_date(
    ticker: str,
    date: pd.Timestamp,
    bar_row: pd.Series,
    scalars: dict[str, Any],
) -> tuple[Any, ...]:
    """Build the tuple of column values matching ``_INDICATOR_COLUMNS`` order."""
    record: dict[str, Any] = {"ticker": ticker, "date": date.date()}
    for col in _INDICATOR_COLUMNS:
        if col in {"ticker", "date"}:
            continue
        if col in scalars:
            record[col] = scalars[col]
        else:
            record[col] = bar_row.get(col)
    return tuple(_coerce(record[col]) for col in _INDICATOR_COLUMNS)


def _upsert_rows(con: Any, rows: list[tuple[Any, ...]]) -> int:
    if not rows:
        return 0
    placeholders = ", ".join(["?"] * len(_INDICATOR_COLUMNS))
    columns_sql = ", ".join(_INDICATOR_COLUMNS)
    update_sql = ", ".join(
        f"{c} = EXCLUDED.{c}" for c in _INDICATOR_COLUMNS if c not in ("ticker", "date")
    )
    sql = (
        f"INSERT INTO indicators ({columns_sql}) VALUES ({placeholders})"
        f" ON CONFLICT (ticker, date) DO UPDATE SET {update_sql}"
    )
    con.executemany(sql, rows)
    return len(rows)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def compute_for_ticker(con: Any, ticker: str, only_missing: bool = True) -> int:
    """Compute every indicator for ``ticker`` and upsert into ``indicators``.

    Even with ``only_missing=True`` we pull the full OHLCV history so rolling
    and EWM calculations remain numerically correct; we only insert the
    subset of dates that are not already present in ``indicators``.

    Returns the number of rows inserted/updated.
    """
    df = _load_ohlcv(con, ticker)
    if df.empty:
        logger.info("no OHLCV for %s, skipping", ticker)
        return 0

    bar_df = _series_per_bar(df)

    nifty_df = _load_ohlcv(con, "^NSEI")
    nifty_close = nifty_df["close"] if not nifty_df.empty else None

    sector = _ticker_sector(con, ticker)
    sector_idx = _resolve_sector_index(sector)
    sector_close: pd.Series | None
    if sector_idx and sector_idx != ticker:
        sec_df = _load_ohlcv(con, sector_idx)
        sector_close = sec_df["close"] if not sec_df.empty else None
    else:
        sector_close = None

    overlays = _historical_overlays(df, bar_df, nifty_close, sector_close)

    target_dates: list[pd.Timestamp]
    if only_missing:
        existing = _existing_dates(con, ticker)
        target_dates = [d for d in df.index if d not in existing]
    else:
        target_dates = list(df.index)

    if not target_dates:
        return 0

    rows: list[tuple[Any, ...]] = []
    for d in target_dates:
        bar_row = bar_df.loc[d]
        row_overlays = overlays.loc[d].to_dict()
        rows.append(_row_for_date(ticker, d, bar_row, row_overlays))

    inserted = _upsert_rows(con, rows)
    logger.info("indicators upserted for %s: %d rows", ticker, inserted)
    return inserted


def compute_all(con: Any) -> dict[str, int]:
    """Compute indicators for every ticker in ``ticker_state``.

    After per-ticker upserts we run a cross-sectional pass over the latest
    bar to populate ``rs_quartile`` (column added later by the screener layer
    if/when it lands; for now we simply log the quartiles rather than write).
    Returns ``{ticker: rows_inserted}``.
    """
    tickers = _list_tickers(con)
    out: dict[str, int] = {}
    for ticker in tickers:
        try:
            out[ticker] = compute_for_ticker(con, ticker, only_missing=True)
        except Exception as exc:  # pragma: no cover
            logger.exception("compute_for_ticker failed for %s: %s", ticker, exc)
            out[ticker] = 0

    rs_values: dict[str, float] = {}
    latest_row = con.execute(
        "SELECT MAX(date) FROM indicators WHERE rs_vs_nifty_63d IS NOT NULL"
    ).fetchone()
    latest_rs_date = latest_row[0] if latest_row else None
    if latest_rs_date is not None:
        for ticker in tickers:
            row = con.execute(
                """
                SELECT rs_vs_nifty_63d
                FROM indicators
                WHERE ticker = ? AND date = ?
                """,
                [ticker, latest_rs_date],
            ).fetchone()
            if row and row[0] is not None:
                rs_values[ticker] = float(row[0])

    if rs_values:
        quartiles = rs_quartile(rs_values)
        logger.info("computed rs_quartile for %d tickers", len(quartiles))
        out["__rs_quartiles__"] = len(quartiles)  # type: ignore[assignment]

    return out


# ---------------------------------------------------------------------------
# Public interface contracts (called by nightly job + API tier endpoints)
# ---------------------------------------------------------------------------
def compute_indicators_for_dates(con: Any, ticker: str, dates: list[date]) -> None:
    """Compute indicators only for the requested ``dates`` and upsert.

    Used by the incremental nightly job. Full OHLCV history is loaded so that
    rolling and EWM math remains numerically correct, but we only emit rows
    for dates the caller asked for. Overlay fields (multi-timeframe alignment,
    RS, Weinstein, hurst, etc.) are populated as of each requested historical
    bar where enough data exists.
    """
    if not dates:
        return
    df = _load_ohlcv(con, ticker)
    if df.empty:
        logger.info("no OHLCV for %s, skipping incremental compute", ticker)
        return

    bar_df = _series_per_bar(df)

    nifty_df = _load_ohlcv(con, "^NSEI")
    nifty_close = nifty_df["close"] if not nifty_df.empty else None

    sector = _ticker_sector(con, ticker)
    sector_idx = _resolve_sector_index(sector)
    sector_close: pd.Series | None
    if sector_idx and sector_idx != ticker:
        sec_df = _load_ohlcv(con, sector_idx)
        sector_close = sec_df["close"] if not sec_df.empty else None
    else:
        sector_close = None

    overlays = _historical_overlays(df, bar_df, nifty_close, sector_close)

    requested = {pd.Timestamp(d) for d in dates}
    target_dates = [d for d in df.index if d in requested]
    if not target_dates:
        return

    rows: list[tuple[Any, ...]] = []
    for d in target_dates:
        bar_row = bar_df.loc[d]
        row_overlays = overlays.loc[d].to_dict()
        rows.append(_row_for_date(ticker, d, bar_row, row_overlays))

    inserted = _upsert_rows(con, rows)
    logger.info(
        "compute_indicators_for_dates(%s): %d rows upserted for %d requested dates",
        ticker,
        inserted,
        len(target_dates),
    )


def compute_all_indicators(con: Any, ticker: str) -> None:
    """Full historical compute for ``ticker`` (used by backfill).

    Re-emits indicator rows for every OHLCV date present for the ticker.
    Equivalent to :func:`compute_for_ticker` with ``only_missing=False``.
    """
    compute_for_ticker(con, ticker, only_missing=False)


# ---------------------------------------------------------------------------
# Tier summaries (read-only, called by API)
# ---------------------------------------------------------------------------
def _ohlcv_through(con: Any, ticker: str, as_of_date: date) -> pd.DataFrame:
    """Load OHLCV for ``ticker`` up to and including ``as_of_date``."""
    df = _load_ohlcv(con, ticker)
    if df.empty:
        return df
    cutoff = pd.Timestamp(as_of_date)
    return df.loc[df.index <= cutoff]


def _maybe_float(value: Any) -> float | None:
    """Return a clean Python float or None for any numeric/NaN/NA input."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(v):
        return None
    return v


def compute_tier1_summary(con: Any, ticker: str, as_of_date: date) -> dict[str, Any]:
    """Tier 1 summary: multi-timeframe alignment, volume profile, AVWAP, RS, Weinstein.

    Read-only: never writes to ``indicators``. Designed to be called from the
    API layer when serving the per-ticker drilldown.
    """
    df = _ohlcv_through(con, ticker, as_of_date)
    if df.empty:
        return {"ticker": ticker, "as_of_date": as_of_date, "available": False}

    last_close = float(df["close"].iloc[-1])
    last_idx = df.index[-1]

    mtf = mtf_alignment_score(df)
    stage = int(weinstein_stage(df))

    nifty_df = _ohlcv_through(con, "^NSEI", as_of_date)
    nifty_close = nifty_df["close"] if not nifty_df.empty else None
    sector = _ticker_sector(con, ticker)
    sector_idx = _resolve_sector_index(sector)
    sec_df = _ohlcv_through(con, sector_idx, as_of_date) if sector_idx else pd.DataFrame()
    sector_close = sec_df["close"] if not sec_df.empty else None

    rs21 = rs_vs_index(df["close"], nifty_close, 21) if nifty_close is not None else None
    rs63 = rs_vs_index(df["close"], nifty_close, 63) if nifty_close is not None else None
    rs_sec_21 = rs_vs_index(df["close"], sector_close, 21) if sector_close is not None else None

    vp = volume_profile(df, lookback=90, n_bins=50)

    avwap_high = avwap_from_52w_high(df)
    avwap_low = avwap_from_52w_low(df)
    avwap_90 = avwap_from_n_days_ago(df, 90)

    def _avwap_payload(series: pd.Series) -> dict[str, Any]:
        if series is None or series.empty or pd.isna(series.iloc[-1]):
            return {"value": None, "price_above": None, "recent_reclaim": False}
        val = float(series.iloc[-1])
        price_above = bool(last_close > val)
        tail = series.tail(6)
        prices = df["close"].reindex(tail.index)
        crossed = (prices.shift(1) <= tail.shift(1)) & (prices > tail)
        recent_reclaim = bool(crossed.fillna(False).any())
        return {
            "value": val,
            "price_above": price_above,
            "recent_reclaim": recent_reclaim,
        }

    return {
        "ticker": ticker,
        "as_of_date": as_of_date,
        "available": True,
        "last_close": last_close,
        "last_bar_date": last_idx.date(),
        "daily_trend": mtf["daily_trend"],
        "weekly_trend": mtf["weekly_trend"],
        "monthly_trend": mtf["monthly_trend"],
        "mtf_alignment_score": int(mtf["mtf_alignment_score"]),
        "weinstein_stage": stage,
        "rs_vs_nifty_21d": _maybe_float(rs21),
        "rs_vs_nifty_63d": _maybe_float(rs63),
        "rs_vs_sector_21d": _maybe_float(rs_sec_21),
        "sector_index": sector_idx,
        "volume_profile": {
            "hvn_levels": vp.get("hvn_levels", []),
            "lvn_levels": vp.get("lvn_levels", []),
            "nearest_hvn_above": vp.get("nearest_hvn_above"),
            "nearest_hvn_below": vp.get("nearest_hvn_below"),
            "nearest_lvn": vp.get("nearest_lvn"),
        },
        "avwap_52w_high": _avwap_payload(avwap_high),
        "avwap_52w_low": _avwap_payload(avwap_low),
        "avwap_90d": _avwap_payload(avwap_90),
    }


def compute_tier2_summary(con: Any, ticker: str, as_of_date: date) -> dict[str, Any]:
    """Tier 2 summary: chart patterns, classical pivots, Fibonacci levels."""
    df = _ohlcv_through(con, ticker, as_of_date)
    if df.empty:
        return {"ticker": ticker, "as_of_date": as_of_date, "available": False}

    pivots = classical_pivots(df)
    fibs = fibonacci_levels(df, lookback=90)
    tight = tight_consolidation(df) if tight_consolidation is not None else None
    bull = bull_flag(df) if bull_flag is not None else None
    bear = bear_flag(df) if bear_flag is not None else None
    cluster = new_high_cluster(df) if new_high_cluster is not None else None

    return {
        "ticker": ticker,
        "as_of_date": as_of_date,
        "available": True,
        "pivots": pivots,
        "fibonacci": fibs,
        "tight_consolidation": tight,
        "bull_flag": bull,
        "bear_flag": bear,
        "new_high_cluster": cluster,
    }


def compute_tier3_summary(con: Any, ticker: str, as_of_date: date) -> dict[str, Any]:
    """Tier 3 summary: volatility regime, momentum quality, Hurst, volume health."""
    df = _ohlcv_through(con, ticker, as_of_date)
    if df.empty:
        return {"ticker": ticker, "as_of_date": as_of_date, "available": False}

    regime = regime_tag(df)
    comps = regime_components(df)
    last_comps = comps.iloc[-1] if not comps.empty else None
    accel = momentum_acceleration(df["close"])
    h = hurst_exponent(df["close"])

    obv_series = obv(df)
    cmf_series = cmf(df, 20)
    vt = volume_trend(obv_series, 21)
    confirms = volume_confirms_price(df, 21)

    return {
        "ticker": ticker,
        "as_of_date": as_of_date,
        "available": True,
        "volatility_regime": regime,
        "atr_percentile": _maybe_float(last_comps["atr_percentile"])
        if last_comps is not None
        else None,
        "bb_width_percentile": _maybe_float(last_comps["bb_width_percentile"])
        if last_comps is not None
        else None,
        "atr_pct": _maybe_float(last_comps["atr_pct"]) if last_comps is not None else None,
        "bb_width_pct": _maybe_float(last_comps["bb_width_pct"])
        if last_comps is not None
        else None,
        "momentum_acceleration": accel,
        "hurst_exponent": _maybe_float(h),
        "obv_last": _maybe_float(obv_series.iloc[-1]) if not obv_series.empty else None,
        "cmf_20": _maybe_float(cmf_series.iloc[-1]) if not cmf_series.empty else None,
        "volume_trend": vt,
        "volume_confirms_price": bool(confirms),
    }
