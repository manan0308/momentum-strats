"""Weinstein 4-stage classifier on the weekly EMA(30).

Source: Stan Weinstein, "Secrets for Profiting in Bull and Bear Markets" (1988).

Stage 1 (basing)     price near EMA30, slope flat (|slope| < 0.5%)
Stage 2 (advancing)  price > EMA30, slope > 1%
Stage 3 (topping)    price near EMA30, slope flat after a stage-2 pass
Stage 4 (declining)  price < EMA30, slope < -1%
"""

from __future__ import annotations

import pandas as pd

from app.indicators.core import ema
from app.indicators.multi_tf import resample_ohlcv

_FLAT_THRESHOLD = 0.005   # 0.5%
_TREND_THRESHOLD = 0.01   # 1%
_NEAR_BAND = 0.05         # within 5% of EMA30


def weinstein_stage(df: pd.DataFrame) -> int:
    """Return Weinstein stage (1, 2, 3, or 4) using weekly EMA(30) slope.

    Slope = (ema30[-1] / ema30[-5] - 1.0), i.e. 4-week change in the EMA30.
    """
    if df is None or df.empty:
        return 1
    weekly = resample_ohlcv(df, "W-FRI")
    if weekly.empty or len(weekly) < 35:
        return 1

    e30 = ema(weekly["close"], 30)
    last_close = float(weekly["close"].iloc[-1])
    last_ema = float(e30.iloc[-1])
    if last_ema == 0 or last_ema != last_ema:  # NaN guard
        return 1
    prev_ema = float(e30.iloc[-5])
    if prev_ema == 0 or prev_ema != prev_ema:
        return 1
    slope = last_ema / prev_ema - 1.0
    rel = (last_close - last_ema) / last_ema
    near_ema = abs(rel) < _NEAR_BAND

    if slope > _TREND_THRESHOLD and last_close > last_ema:
        return 2
    if slope < -_TREND_THRESHOLD and last_close < last_ema:
        return 4
    if abs(slope) < _FLAT_THRESHOLD and near_ema:
        recent = e30.iloc[-13:-5]
        if not recent.empty:
            past = float(recent.iloc[0]) if recent.iloc[0] else 0.0
            past_slope = (last_ema / past - 1.0) if past else 0.0
            if past_slope > _TREND_THRESHOLD:
                return 3
        return 1
    if last_close < last_ema:
        return 4
    return 2


def weinstein_stage_series(df: pd.DataFrame) -> pd.Series:
    """Historical Weinstein stage, computed as of each bar without lookahead."""
    if df is None or df.empty:
        return pd.Series(dtype="int64")
    out = pd.Series(1, index=df.index, dtype="int64")
    for pos in range(len(df)):
        out.iloc[pos] = weinstein_stage(df.iloc[: pos + 1])
    return out
