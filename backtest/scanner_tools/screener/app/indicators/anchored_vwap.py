"""Anchored VWAPs: cumulative sum(typical * volume) / sum(volume) from anchor.

Anchors supported:
    * 52-week high date (highest intraday high)
    * 52-week low date (lowest intraday low)
    * 90 days ago (rolling)
"""

from __future__ import annotations

import pandas as pd


def _typical_volume(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    typical = (
        df["high"].astype("float64")
        + df["low"].astype("float64")
        + df["close"].astype("float64")
    ) / 3.0
    volume = df["volume"].astype("float64")
    return typical, volume


def anchored_vwap(df: pd.DataFrame, anchor_date: pd.Timestamp) -> pd.Series:
    """Anchored VWAP starting from ``anchor_date`` (inclusive)."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    if anchor_date not in df.index:
        nearest = df.index[df.index >= anchor_date]
        if nearest.empty:
            return pd.Series(dtype="float64", index=df.index)
        anchor_date = nearest[0]
    sub = df.loc[anchor_date:]
    typical, volume = _typical_volume(sub)
    pv = (typical * volume).cumsum()
    cum_vol = volume.cumsum().replace(0.0, pd.NA)
    avwap = (pv / cum_vol).astype("float64")
    return avwap.reindex(df.index)


def avwap_from_52w_high(df: pd.DataFrame, lookback: int = 252) -> pd.Series:
    """Anchored VWAP starting from the date of the 52-week intraday high."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    window = df.tail(lookback) if len(df) > lookback else df
    if window.empty:
        return pd.Series(dtype="float64", index=df.index)
    anchor = window["high"].astype("float64").idxmax()
    return anchored_vwap(df, anchor)


def avwap_from_52w_low(df: pd.DataFrame, lookback: int = 252) -> pd.Series:
    """Anchored VWAP starting from the date of the 52-week intraday low."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    window = df.tail(lookback) if len(df) > lookback else df
    if window.empty:
        return pd.Series(dtype="float64", index=df.index)
    anchor = window["low"].astype("float64").idxmin()
    return anchored_vwap(df, anchor)


def avwap_from_n_days_ago(df: pd.DataFrame, n: int = 90) -> pd.Series:
    """Anchored VWAP starting ``n`` bars before the latest bar."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    anchor = df.index[0] if len(df) <= n else df.index[-n]
    return anchored_vwap(df, anchor)
