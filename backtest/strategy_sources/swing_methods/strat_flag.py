"""Flag/pennant breakout proxy (long-only).

Pole: strong 20d run-up ending `gap` days ago; flag: tight 10d consolidation
ending yesterday; entry on close breaking above the flag's high; exit on
close breaking below the flag's low. Signals use data through day t only.
"""

from __future__ import annotations

import pandas as pd

DEFAULTS = {
    "pole_ret": 0.20,
    "pole_win": 20,
    "gap": 10,
    "flag_win": 10,
    "flag_range": 0.10,
    "max_hold": 30,
}


def build(panels: dict, p: dict | None = None) -> dict:
    params = {**DEFAULTS, **(p or {})}
    close: pd.DataFrame = panels["close"]
    high: pd.DataFrame = panels["high"]
    low: pd.DataFrame = panels["low"]

    gap, pole_win, flag_win = params["gap"], params["pole_win"], params["flag_win"]

    pole_strength = close.shift(gap) / close.shift(gap + pole_win) - 1.0
    pole = pole_strength >= params["pole_ret"]

    flag_high = high.shift(1).rolling(flag_win).max()
    flag_low = low.shift(1).rolling(flag_win).min()
    flag = (flag_high - flag_low) / close.shift(1) <= params["flag_range"]

    valid = close.notna()
    entry = (pole & flag & (close > flag_high) & valid).fillna(False)
    exit_ = ((close < flag_low) & valid).fillna(False)

    return {
        "entry": entry,
        "exit": exit_,
        "score": pole_strength.astype("float32"),
        "max_hold": params["max_hold"],
        "params": params,
    }
