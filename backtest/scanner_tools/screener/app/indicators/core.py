"""Core indicator primitives (pure functions on OHLCV DataFrames).

All functions accept a pandas DataFrame with at least the columns
``open``, ``high``, ``low``, ``close`` (and ``volume`` where required) and a
``DatetimeIndex``. They return ``pandas.Series`` (single value per bar) or
``pandas.DataFrame`` / ``dict`` when several values are returned together.

Sources
-------
* Wilder, J. Welles, "New Concepts in Technical Trading Systems" (1978).
* Bollinger, John, "Bollinger on Bollinger Bands" (2002).
* Donchian, Richard, four-week rule (1960s).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

_OHLC_COLS = ("open", "high", "low", "close")


def _validate_ohlc(df: pd.DataFrame) -> bool:
    """Return True when ``df`` has the OHLC columns and at least one row."""
    if df is None or df.empty:
        return False
    return all(col in df.columns for col in _OHLC_COLS)


# ---------------------------------------------------------------------------
# Moving averages
# ---------------------------------------------------------------------------
def ema(series: pd.Series, span: int) -> pd.Series:
    """Exponential moving average via ``ewm(span=span, adjust=False)``."""
    if series is None or len(series) == 0:
        return pd.Series(dtype="float64")
    return series.astype("float64").ewm(span=span, adjust=False).mean()


def sma(series: pd.Series, window: int) -> pd.Series:
    """Simple moving average over ``window`` bars."""
    if series is None or len(series) == 0:
        return pd.Series(dtype="float64")
    return series.astype("float64").rolling(window=window, min_periods=window).mean()


def _wilder_smoothing(series: pd.Series, period: int) -> pd.Series:
    """Wilder's smoothing: EMA with alpha = 1/period (Wilder 1978)."""
    return series.astype("float64").ewm(alpha=1.0 / period, adjust=False).mean()


# ---------------------------------------------------------------------------
# RSI
# ---------------------------------------------------------------------------
def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Relative Strength Index using Wilder's smoothing (Wilder 1978).

    RS = avg_gain / avg_loss; RSI = 100 - 100 / (1 + RS).
    """
    if close is None or len(close) == 0:
        return pd.Series(dtype="float64")
    diff = close.astype("float64").diff()
    gain = diff.clip(lower=0.0)
    loss = (-diff).clip(lower=0.0)
    avg_gain = _wilder_smoothing(gain, period)
    avg_loss = _wilder_smoothing(loss, period)
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    out = out.where(avg_loss > 0, 100.0)
    out = out.where(avg_gain > 0, out.where(avg_loss > 0, 50.0).fillna(0.0))
    return out


# ---------------------------------------------------------------------------
# MACD
# ---------------------------------------------------------------------------
def macd(
    close: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> pd.DataFrame:
    """MACD line, signal line, histogram (Appel)."""
    if close is None or len(close) == 0:
        return pd.DataFrame(columns=["macd", "macd_signal", "macd_hist"], dtype="float64")
    ema_fast = ema(close, fast)
    ema_slow = ema(close, slow)
    macd_line = ema_fast - ema_slow
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return pd.DataFrame(
        {"macd": macd_line, "macd_signal": signal_line, "macd_hist": hist},
        index=close.index,
    )


# ---------------------------------------------------------------------------
# ATR
# ---------------------------------------------------------------------------
def true_range(df: pd.DataFrame) -> pd.Series:
    """True range = max(h-l, |h - prev_close|, |l - prev_close|) (Wilder 1978)."""
    if not _validate_ohlc(df):
        return pd.Series(dtype="float64")
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    prev_close = df["close"].astype("float64").shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range using Wilder's smoothing (Wilder 1978)."""
    tr = true_range(df)
    if tr.empty:
        return tr
    return _wilder_smoothing(tr, period)


# ---------------------------------------------------------------------------
# ADX / DI+ / DI-
# ---------------------------------------------------------------------------
def adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Average Directional Index pipeline (Wilder 1978).

    Returns columns ``adx``, ``di_plus``, ``di_minus``.
    """
    if not _validate_ohlc(df) or len(df) < 2:
        return pd.DataFrame(columns=["adx", "di_plus", "di_minus"], dtype="float64")

    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=df.index,
        dtype="float64",
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=df.index,
        dtype="float64",
    )

    tr = true_range(df)
    atr_n = _wilder_smoothing(tr, period)
    plus_dm_smooth = _wilder_smoothing(plus_dm, period)
    minus_dm_smooth = _wilder_smoothing(minus_dm, period)

    safe_atr = atr_n.replace(0.0, np.nan)
    di_plus = 100.0 * (plus_dm_smooth / safe_atr)
    di_minus = 100.0 * (minus_dm_smooth / safe_atr)

    di_sum = (di_plus + di_minus).replace(0.0, np.nan)
    dx = 100.0 * (di_plus - di_minus).abs() / di_sum
    adx_line = _wilder_smoothing(dx.fillna(0.0), period)

    return pd.DataFrame(
        {"adx": adx_line, "di_plus": di_plus, "di_minus": di_minus},
        index=df.index,
    )


# ---------------------------------------------------------------------------
# Bollinger Bands
# ---------------------------------------------------------------------------
def bollinger_bands(
    close: pd.Series,
    window: int = 20,
    num_std: float = 2.0,
) -> pd.DataFrame:
    """Bollinger Bands: SMA(20) +/- 2*stddev(20). bb_width_pct = (upper-lower)/mid*100."""
    if close is None or len(close) == 0:
        return pd.DataFrame(
            columns=["bb_upper", "bb_lower", "bb_mid", "bb_width_pct"], dtype="float64"
        )
    mid = close.astype("float64").rolling(window=window, min_periods=window).mean()
    std = close.astype("float64").rolling(window=window, min_periods=window).std(ddof=0)
    upper = mid + num_std * std
    lower = mid - num_std * std
    safe_mid = mid.replace(0.0, np.nan)
    width_pct = (upper - lower) / safe_mid * 100.0
    return pd.DataFrame(
        {"bb_upper": upper, "bb_lower": lower, "bb_mid": mid, "bb_width_pct": width_pct},
        index=close.index,
    )


# ---------------------------------------------------------------------------
# Donchian channels
# ---------------------------------------------------------------------------
def donchian_channels(df: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Rolling max(high) and min(low) over ``window`` bars (Donchian)."""
    if not _validate_ohlc(df):
        return pd.DataFrame(
            columns=[f"donchian_high_{window}", f"donchian_low_{window}"], dtype="float64"
        )
    high = df["high"].astype("float64").rolling(window=window, min_periods=window).max()
    low = df["low"].astype("float64").rolling(window=window, min_periods=window).min()
    return pd.DataFrame(
        {f"donchian_high_{window}": high, f"donchian_low_{window}": low},
        index=df.index,
    )


# ---------------------------------------------------------------------------
# 52-week high/low and pct distance
# ---------------------------------------------------------------------------
def fifty_two_week_levels(close: pd.Series, window: int = 252) -> pd.DataFrame:
    """52-week (252-bar) rolling high/low of close + pct distance."""
    if close is None or len(close) == 0:
        return pd.DataFrame(
            columns=["high_52w", "low_52w", "pct_from_52w_high", "pct_from_52w_low"],
            dtype="float64",
        )
    c = close.astype("float64")
    high = c.rolling(window=window, min_periods=1).max()
    low = c.rolling(window=window, min_periods=1).min()
    pct_from_high = (c - high) / high.replace(0.0, np.nan) * 100.0
    pct_from_low = (c - low) / low.replace(0.0, np.nan) * 100.0
    return pd.DataFrame(
        {
            "high_52w": high,
            "low_52w": low,
            "pct_from_52w_high": pct_from_high,
            "pct_from_52w_low": pct_from_low,
        },
        index=close.index,
    )


# ---------------------------------------------------------------------------
# Streak helpers
# ---------------------------------------------------------------------------
def days_above(series: pd.Series, reference: pd.Series) -> pd.Series:
    """Consecutive-day count where ``series > reference`` (resets on cross-down)."""
    if series is None or reference is None or len(series) == 0:
        return pd.Series(dtype="int64")
    above = (series.astype("float64") > reference.astype("float64")).astype("int64")
    grp = (above != above.shift(1)).cumsum()
    streak = above.groupby(grp).cumsum()
    return streak.where(above == 1, 0).astype("int64")


# ---------------------------------------------------------------------------
# Percentile against own history
# ---------------------------------------------------------------------------
def rolling_percentile(series: pd.Series, window: int = 252) -> pd.Series:
    """Percentile rank (0-100) of the latest value in the trailing ``window``."""
    if series is None or len(series) == 0:
        return pd.Series(dtype="float64")
    s = series.astype("float64")

    def _rank(arr: np.ndarray) -> float:
        last = arr[-1]
        if np.isnan(last):
            return np.nan
        valid = arr[~np.isnan(arr)]
        if valid.size == 0:
            return np.nan
        return float((valid <= last).sum()) / float(valid.size) * 100.0

    return s.rolling(window=window, min_periods=max(2, window // 4)).apply(_rank, raw=True)
