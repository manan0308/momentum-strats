"""Momentum acceleration tag from 21d / 63d returns."""

from __future__ import annotations

import numpy as np
import pandas as pd


def _ret_pct(close: pd.Series, window: int) -> float | None:
    if close is None or len(close) <= window:
        return None
    last = float(close.iloc[-1])
    past = float(close.iloc[-1 - window])
    if past == 0 or past != past:
        return None
    return (last / past - 1.0) * 100.0


def momentum_acceleration(close: pd.Series) -> str:
    """Tag latest momentum as accelerating / steady / decelerating.

    accelerating  if r21 > (r63/3) * 1.2
    decelerating  if r21 < (r63/3) * 0.6
    steady        otherwise
    """
    r21 = _ret_pct(close, 21)
    r63 = _ret_pct(close, 63)
    if r21 is None or r63 is None:
        return "steady"
    baseline = r63 / 3.0
    if baseline > 0:
        if r21 > baseline * 1.2:
            return "accelerating"
        if r21 < baseline * 0.6:
            return "decelerating"
    elif baseline < 0:
        if r21 > baseline * 0.6:
            return "accelerating"
        if r21 < baseline * 1.2:
            return "decelerating"
    return "steady"


def momentum_acceleration_series(close: pd.Series) -> pd.Series:
    """Historical acceleration tags from 21d return vs one-third of 63d return."""
    if close is None or len(close) == 0:
        return pd.Series(dtype="object")
    c = close.astype("float64")
    r21 = (c / c.shift(21).replace(0.0, np.nan) - 1.0) * 100.0
    r63 = (c / c.shift(63).replace(0.0, np.nan) - 1.0) * 100.0
    baseline = r63 / 3.0

    out = pd.Series("steady", index=c.index, dtype="object")
    valid = r21.notna() & baseline.notna()
    out = out.mask(valid & (baseline > 0) & (r21 > baseline * 1.2), "accelerating")
    out = out.mask(valid & (baseline > 0) & (r21 < baseline * 0.6), "decelerating")
    out = out.mask(valid & (baseline < 0) & (r21 > baseline * 0.6), "accelerating")
    out = out.mask(valid & (baseline < 0) & (r21 < baseline * 1.2), "decelerating")
    return out
