"""Volume-based indicators: OBV, A/D line, CMF(20), volume_trend, confirmation."""

from __future__ import annotations

import numpy as np
import pandas as pd


def obv(df: pd.DataFrame) -> pd.Series:
    """On-Balance Volume (Granville). Cumulative sign(close-prev_close) * volume."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    close = df["close"].astype("float64")
    volume = df["volume"].astype("float64")
    sign = np.sign(close.diff().fillna(0.0))
    return (sign * volume).cumsum().astype("float64")


def accumulation_distribution(df: pd.DataFrame) -> pd.Series:
    """Chaikin A/D line: cumulative MFV where MFV = ((C-L)-(H-C))/(H-L) * V."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    close = df["close"].astype("float64")
    volume = df["volume"].astype("float64")
    rng = (high - low).replace(0.0, np.nan)
    mfm = ((close - low) - (high - close)) / rng
    mfv = (mfm * volume).fillna(0.0)
    return mfv.cumsum().astype("float64")


def cmf(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Chaikin Money Flow over ``period`` bars."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    close = df["close"].astype("float64")
    volume = df["volume"].astype("float64")
    rng = (high - low).replace(0.0, np.nan)
    mfm = ((close - low) - (high - close)) / rng
    mfv = (mfm * volume).fillna(0.0)
    sum_mfv = mfv.rolling(window=period, min_periods=period).sum()
    sum_v = volume.rolling(window=period, min_periods=period).sum().replace(0.0, np.nan)
    return (sum_mfv / sum_v).astype("float64")


def volume_trend(obv_series: pd.Series, window: int = 21, eps: float | None = None) -> str:
    """Slope tag of OBV over the last ``window`` bars: rising / falling / flat."""
    if obv_series is None or len(obv_series) < window:
        return "flat"
    tail = obv_series.tail(window).astype("float64").dropna()
    if len(tail) < 2:
        return "flat"
    x = np.arange(len(tail), dtype="float64")
    slope, _ = np.polyfit(x, tail.to_numpy(), 1)
    threshold = eps if eps is not None else max(abs(tail.mean()) * 1e-4, 1.0)
    if slope > threshold:
        return "rising"
    if slope < -threshold:
        return "falling"
    return "flat"


def volume_trend_series(
    obv_series: pd.Series,
    window: int = 21,
    eps: float | None = None,
) -> pd.Series:
    """Historical OBV trend tag, computed as of each bar without lookahead."""
    if obv_series is None or len(obv_series) == 0:
        return pd.Series(dtype="object")
    out = pd.Series("flat", index=obv_series.index, dtype="object")
    for pos in range(len(obv_series)):
        out.iloc[pos] = volume_trend(obv_series.iloc[: pos + 1], window=window, eps=eps)
    return out


def volume_confirms_price(df: pd.DataFrame, window: int = 21) -> bool:
    """True when avg volume on up days > avg volume on down days over the window."""
    if df is None or df.empty:
        return False
    tail = df.tail(window)
    if len(tail) < 2:
        return False
    close = tail["close"].astype("float64")
    diff = close.diff()
    up_vol = tail.loc[diff > 0, "volume"].astype("float64")
    down_vol = tail.loc[diff < 0, "volume"].astype("float64")
    if up_vol.empty or down_vol.empty:
        return False
    return float(up_vol.mean()) > float(down_vol.mean())
