"""Chart-pattern flags computed on the most recent OHLCV window.

All functions are pure: they take a pandas DataFrame with ``open``, ``high``,
``low``, ``close``, ``volume`` columns and a ``DatetimeIndex`` (daily bars)
and return a small dict / boolean. They never touch the database.

References
----------
* Mark Minervini, "Trade Like a Stock Market Wizard" (2013) — VCP / tight
  consolidation heuristics.
* Thomas Bulkowski, "Encyclopedia of Chart Patterns" (2nd ed, 2005) — bull
  / bear flag definitions.
"""

from __future__ import annotations

import pandas as pd

from app.indicators.core import atr


# ---------------------------------------------------------------------------
# Tight consolidation (a la Minervini VCP)
# ---------------------------------------------------------------------------
def tight_consolidation(df: pd.DataFrame, lookback: int = 10) -> dict[str, object]:
    """Detect a tight 10-bar consolidation.

    A range is "tight" when the high-low range over the last ``lookback`` bars
    is less than ``0.75 * ATR(14) * lookback``. ``tightness_pct`` is the ratio
    range / (ATR * lookback) expressed as a percent (lower = tighter).

    Returns dict with:
        is_tight       bool
        tightness_pct  float | None
        range_pct      float | None  (range / last_close * 100)
    """
    out: dict[str, object] = {
        "is_tight": False,
        "tightness_pct": None,
        "range_pct": None,
    }
    if df is None or df.empty or len(df) < max(lookback, 14):
        return out

    window = df.tail(lookback)
    hi = float(window["high"].astype("float64").max())
    lo = float(window["low"].astype("float64").min())
    rng = hi - lo
    if rng <= 0:
        return out

    a = atr(df, 14)
    if a.empty or pd.isna(a.iloc[-1]) or float(a.iloc[-1]) <= 0:
        return out
    last_atr = float(a.iloc[-1])
    threshold = 0.75 * last_atr * lookback
    last_close = float(df["close"].iloc[-1])

    out["is_tight"] = bool(rng < threshold)
    out["tightness_pct"] = float(rng / (last_atr * lookback) * 100.0)
    out["range_pct"] = float(rng / last_close * 100.0) if last_close > 0 else None
    return out


# ---------------------------------------------------------------------------
# Bull flag / bear flag
# ---------------------------------------------------------------------------
def bull_flag(
    df: pd.DataFrame, pole_lookback: int = 21, flag_min: int = 5, flag_max: int = 15
) -> dict[str, object]:
    """Detect a bull flag: strong up-move pole, then 5-15 bars of contraction.

    Heuristic:
        * Pole = move over the previous ``pole_lookback`` bars BEFORE the flag
          window. Required: pole_return > 1.5 * ATR(pole_lookback).
        * Flag = last F bars (F in [flag_min, flag_max]) where the high-low
          range is < 60% of the pole's high-low range.

    We sweep F from flag_max down to flag_min and accept the first match.

    Returns dict with:
        detected   bool
        flag_len   int | None
        pole_pct   float | None  (pole return in percent)
    """
    out: dict[str, object] = {"detected": False, "flag_len": None, "pole_pct": None}
    needed = pole_lookback + flag_max + 2
    if df is None or df.empty or len(df) < needed:
        return out

    close = df["close"].astype("float64")
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")

    a = atr(df, pole_lookback)
    if a.empty:
        return out

    for flag_len in range(flag_max, flag_min - 1, -1):
        pole_end = -flag_len
        pole_start = pole_end - pole_lookback
        if abs(pole_start) > len(df):
            continue
        pole_close_start = float(close.iloc[pole_start])
        pole_close_end = float(close.iloc[pole_end - 1])
        if pole_close_start <= 0:
            continue
        pole_move = pole_close_end - pole_close_start
        pole_atr = float(a.iloc[pole_end - 1]) if pd.notna(a.iloc[pole_end - 1]) else 0.0
        if pole_atr <= 0:
            continue
        if pole_move < 1.5 * pole_atr:
            continue

        pole_range = float(
            high.iloc[pole_start:pole_end].max() - low.iloc[pole_start:pole_end].min()
        )
        flag_range = float(high.iloc[pole_end:].max() - low.iloc[pole_end:].min())
        if pole_range <= 0:
            continue

        if flag_range < 0.6 * pole_range:
            out["detected"] = True
            out["flag_len"] = int(flag_len)
            out["pole_pct"] = float((pole_close_end / pole_close_start - 1.0) * 100.0)
            return out
    return out


def bear_flag(
    df: pd.DataFrame, pole_lookback: int = 21, flag_min: int = 5, flag_max: int = 15
) -> dict[str, object]:
    """Mirror of :func:`bull_flag` for downside poles."""
    out: dict[str, object] = {"detected": False, "flag_len": None, "pole_pct": None}
    needed = pole_lookback + flag_max + 2
    if df is None or df.empty or len(df) < needed:
        return out

    close = df["close"].astype("float64")
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")

    a = atr(df, pole_lookback)
    if a.empty:
        return out

    for flag_len in range(flag_max, flag_min - 1, -1):
        pole_end = -flag_len
        pole_start = pole_end - pole_lookback
        if abs(pole_start) > len(df):
            continue
        pole_close_start = float(close.iloc[pole_start])
        pole_close_end = float(close.iloc[pole_end - 1])
        if pole_close_start <= 0:
            continue
        pole_move = pole_close_end - pole_close_start
        pole_atr = float(a.iloc[pole_end - 1]) if pd.notna(a.iloc[pole_end - 1]) else 0.0
        if pole_atr <= 0:
            continue
        if pole_move > -1.5 * pole_atr:
            continue

        pole_range = float(
            high.iloc[pole_start:pole_end].max() - low.iloc[pole_start:pole_end].min()
        )
        flag_range = float(high.iloc[pole_end:].max() - low.iloc[pole_end:].min())
        if pole_range <= 0:
            continue

        if flag_range < 0.6 * pole_range:
            out["detected"] = True
            out["flag_len"] = int(flag_len)
            out["pole_pct"] = float((pole_close_end / pole_close_start - 1.0) * 100.0)
            return out
    return out


# ---------------------------------------------------------------------------
# New high cluster
# ---------------------------------------------------------------------------
def new_high_cluster(df: pd.DataFrame, window: int = 21) -> dict[str, object]:
    """Count of bars in the last ``window`` sessions making a new ``window``-day high.

    Returns dict with:
        count         int
        cluster_pct   float (count / window * 100)
        last_is_new   bool  (latest bar made a new window-day high)
    """
    out: dict[str, object] = {"count": 0, "cluster_pct": 0.0, "last_is_new": False}
    if df is None or df.empty or len(df) < window + 1:
        return out

    high = df["high"].astype("float64")
    rolling_max_prev = high.shift(1).rolling(window=window, min_periods=window).max()
    is_new = high > rolling_max_prev
    tail = is_new.tail(window)
    count = int(tail.sum())

    out["count"] = count
    out["cluster_pct"] = float(count / window * 100.0)
    out["last_is_new"] = bool(tail.iloc[-1]) if not tail.empty else False
    return out
