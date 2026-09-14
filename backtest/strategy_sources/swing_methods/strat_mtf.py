"""Strategy 6 — Wagner/Pedicelli multi-timeframe trend alignment.

Daily, weekly and monthly trends must all agree. Weekly/monthly indicators
are computed on resampled closes and ffilled back to daily (lookahead-safe:
mid-period days only see the last completed period). Entry/exit styles are
pluggable for parameter sweeps.
"""

from __future__ import annotations

import pandas as pd

DEFAULTS: dict = {"entry_mode": "breakout20", "exit_mode": "sma50"}
ENTRY_MODES = ("breakout20", "fresh_align", "pullback20", "pullback50")
EXIT_MODES = ("sma50", "sma100", "sma200", "lo20", "slope50neg", "align_off")


def _sma(close: pd.DataFrame, n: int) -> pd.DataFrame:
    return close.rolling(n, min_periods=n).mean()


def _htf_trend(close: pd.DataFrame, rule: str, window: int,
               slope_shift: int) -> pd.DataFrame:
    res = close.resample(rule).last()
    sma = res.rolling(window, min_periods=window).mean()
    ok = ((res > sma) & (sma > sma.shift(slope_shift))).astype("float32")
    return ok.reindex(close.index, method="ffill").fillna(0.0).astype(bool)


def alignment(panels: dict) -> pd.DataFrame:
    close = panels["close"]
    sma50, sma200 = _sma(close, 50), _sma(close, 200)
    daily = ((sma50 > sma200) & (sma50 > sma50.shift(10))
             & (sma200 > sma200.shift(10)))
    weekly = _htf_trend(close, "W-FRI", 30, 4)
    monthly = _htf_trend(close, "ME", 10, 2)
    return daily & weekly & monthly & close.notna()


def build_entry(panels: dict, aligned: pd.DataFrame, mode: str) -> pd.DataFrame:
    close, low = panels["close"], panels["low"]
    if mode == "breakout20":
        return aligned & (close >= close.rolling(20, min_periods=20).max())
    if mode == "fresh_align":
        return aligned & ~aligned.shift(1, fill_value=False)
    if mode in ("pullback20", "pullback50"):
        sma = _sma(close, 20 if mode == "pullback20" else 50)
        return aligned & (low <= sma) & (close > sma)
    raise ValueError(f"unknown entry_mode: {mode}")


def build_exit(panels: dict, aligned: pd.DataFrame, mode: str) -> pd.DataFrame:
    close = panels["close"]
    if mode in ("sma50", "sma100", "sma200"):
        return close < _sma(close, int(mode[3:]))
    if mode == "lo20":
        return close <= close.rolling(20, min_periods=20).min()
    if mode == "slope50neg":
        sma50 = _sma(close, 50)
        return sma50 < sma50.shift(10)
    if mode == "align_off":
        return ~aligned & close.notna()
    raise ValueError(f"unknown exit_mode: {mode}")


def build(panels: dict, p: dict | None = None) -> dict:
    params = {**DEFAULTS, **(p or {})}
    aligned = alignment(panels)
    entry = build_entry(panels, aligned, params["entry_mode"])
    exit_ = build_exit(panels, aligned, params["exit_mode"])
    score = panels["close"].pct_change(126, fill_method=None)
    return {"entry": entry, "exit": exit_, "score": score,
            "max_hold": None, "params": params}
