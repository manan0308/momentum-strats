"""Gann/Rivland 3-day swing chart, long-only.

In an upswing, N consecutive days of lower highs flip to downswing (exit on
the Nth day). In a downswing, N consecutive days of higher lows flip to
upswing (entry on the Nth day). NaN days are skipped entirely.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_DAYS = 3


def _swing_signals(highs: np.ndarray, lows: np.ndarray,
                   consec: int) -> tuple[np.ndarray, np.ndarray]:
    n = len(highs)
    entry = np.zeros(n, dtype=bool)
    exit_ = np.zeros(n, dtype=bool)
    valid = np.flatnonzero(~np.isnan(highs) & ~np.isnan(lows))
    if len(valid) < 2:
        return entry, exit_
    h, lo = highs[valid], lows[valid]
    up = False
    count = 0
    for k in range(1, len(h)):
        if up:
            count = count + 1 if h[k] < h[k - 1] else 0
            if count >= consec:
                up = False
                count = 0
                exit_[valid[k]] = True
        else:
            count = count + 1 if lo[k] > lo[k - 1] else 0
            if count >= consec:
                up = True
                count = 0
                entry[valid[k]] = True
    return entry, exit_


def build(panels: dict, p: dict | None = None) -> dict:
    p = p or {}
    consec = int(p.get("days", DEFAULT_DAYS))
    close = panels["close"]
    n_rows, n_cols = close.shape
    entry_np = np.zeros((n_rows, n_cols), dtype=bool)
    exit_np = np.zeros((n_rows, n_cols), dtype=bool)
    high_np = panels["high"].to_numpy()
    low_np = panels["low"].to_numpy()
    for j in range(n_cols):
        e, x = _swing_signals(high_np[:, j].astype(np.float64),
                              low_np[:, j].astype(np.float64), consec)
        entry_np[:, j] = e
        exit_np[:, j] = x
    entry = pd.DataFrame(entry_np, index=close.index, columns=close.columns)
    exit_ = pd.DataFrame(exit_np, index=close.index, columns=close.columns)
    return {"entry": entry, "exit": exit_, "score": None, "max_hold": None,
            "params": {"days": consec}}
