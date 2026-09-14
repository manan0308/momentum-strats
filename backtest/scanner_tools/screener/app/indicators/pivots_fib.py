"""Classical pivots for next session and Fibonacci levels on dominant 90d swing."""

from __future__ import annotations

import pandas as pd

from app.indicators.core import atr


def classical_pivots(df: pd.DataFrame) -> dict[str, float]:
    """Return classical pivot, R1-R3, S1-S3 from today's HLC for tomorrow.

    P = (H+L+C)/3
    R1 = 2P - L           S1 = 2P - H
    R2 = P + (H - L)      S2 = P - (H - L)
    R3 = H + 2 (P - L)    S3 = L - 2 (H - P)
    """
    keys = ("pivot", "r1", "r2", "r3", "s1", "s2", "s3")
    if df is None or df.empty:
        return {k: float("nan") for k in keys}
    last = df.iloc[-1]
    high = float(last["high"])
    low = float(last["low"])
    close = float(last["close"])
    pivot = (high + low + close) / 3.0
    return {
        "pivot": pivot,
        "r1": 2.0 * pivot - low,
        "s1": 2.0 * pivot - high,
        "r2": pivot + (high - low),
        "s2": pivot - (high - low),
        "r3": high + 2.0 * (pivot - low),
        "s3": low - 2.0 * (high - pivot),
    }


def _dominant_swing(df: pd.DataFrame, lookback: int = 90) -> tuple[float, float, str] | None:
    window = df.tail(lookback)
    if window.empty or len(window) < 2:
        return None
    hi_idx = window["high"].astype("float64").idxmax()
    lo_idx = window["low"].astype("float64").idxmin()
    hi = float(window.loc[hi_idx, "high"])
    lo = float(window.loc[lo_idx, "low"])
    if hi <= lo:
        return None
    direction = "up" if lo_idx < hi_idx else "down"
    return lo, hi, direction


def fibonacci_levels(df: pd.DataFrame, lookback: int = 90) -> dict[str, object]:
    """Compute Fib retracements (38.2/50/61.8) and extensions (127.2/161.8).

    Direction "up": swing low to swing high; retracements drawn from high back to low.
    Direction "down": swing high to swing low; retracements drawn from low back to high.

    Output dict:
        direction         "up" | "down" | None
        levels            dict label -> price
        within_atr        list of labels whose price is within 0.5 * ATR(14) of last close
    """
    out: dict[str, object] = {"direction": None, "levels": {}, "within_atr": []}
    if df is None or df.empty:
        return out
    swing = _dominant_swing(df, lookback)
    if swing is None:
        return out
    lo, hi, direction = swing
    rng = hi - lo

    if direction == "up":
        levels = {
            "fib_38_2": hi - 0.382 * rng,
            "fib_50_0": hi - 0.5 * rng,
            "fib_61_8": hi - 0.618 * rng,
            "fib_ext_127_2": hi + 0.272 * rng,
            "fib_ext_161_8": hi + 0.618 * rng,
        }
    else:
        levels = {
            "fib_38_2": lo + 0.382 * rng,
            "fib_50_0": lo + 0.5 * rng,
            "fib_61_8": lo + 0.618 * rng,
            "fib_ext_127_2": lo - 0.272 * rng,
            "fib_ext_161_8": lo - 0.618 * rng,
        }

    last_close = float(df["close"].iloc[-1])
    a_series = atr(df, 14)
    last_atr = (
        float(a_series.iloc[-1]) if not a_series.empty and pd.notna(a_series.iloc[-1]) else 0.0
    )
    band = 0.5 * last_atr
    within = [
        label for label, price in levels.items() if band > 0 and abs(price - last_close) <= band
    ]

    out["direction"] = direction
    out["levels"] = levels
    out["within_atr"] = within
    return out
