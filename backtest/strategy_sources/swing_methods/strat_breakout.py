"""Strategy 5 — N-day channel breakout (long-only Donchian).

Enter when close reaches the rolling n-day high of closes (window includes
today); exit when close reaches the rolling n_exit-day low.
"""

from __future__ import annotations

import pandas as pd

DEFAULTS: dict = {"n": 20, "n_exit": None}


def build(panels: dict, p: dict | None = None) -> dict:
    params = {**DEFAULTS, **(p or {})}
    n: int = params["n"]
    n_exit: int = params["n_exit"] if params["n_exit"] is not None else n
    params["n_exit"] = n_exit
    close = panels["close"]
    entry = (close >= close.rolling(n, min_periods=n).max()).fillna(False)
    exit_ = (close <= close.rolling(n_exit, min_periods=n_exit).min()).fillna(False)
    return {"entry": entry, "exit": exit_, "score": None,
            "max_hold": None, "params": params}
