"""Strategy 3 — Taylor 3-day-cycle pullback proxy (long-only).

Buy an uptrending stock after two consecutive down closes; sell on the
"selling day" rally (close above the prior day's high) or the max_hold
time exit (handled by the simulator).
"""

from __future__ import annotations

import pandas as pd

DEFAULTS: dict = {"sma": 50, "down_days": 2, "max_hold": 4}


def _uptrend(close: pd.DataFrame, sma: int) -> pd.DataFrame:
    return close > close.rolling(sma, min_periods=sma).mean()


def _consecutive_down(close: pd.DataFrame, n: int) -> pd.DataFrame:
    down = close < close.shift(1)
    return down.rolling(n).sum().eq(n)


def build(panels: dict, p: dict | None = None) -> dict:
    params = {**DEFAULTS, **(p or {})}
    close, high = panels["close"], panels["high"]
    entry = (_uptrend(close, params["sma"])
             & _consecutive_down(close, params["down_days"])).fillna(False)
    exit_ = (close > high.shift(1)).fillna(False)
    return {"entry": entry, "exit": exit_, "score": None,
            "max_hold": params["max_hold"], "params": params}
