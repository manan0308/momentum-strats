"""Kaufman percentage swing chart, long-only.

Upswing starts (entry) when close rebounds pct above the downswing low;
downswing starts (exit) when close drops pct below the upswing high.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULT_PCT = 0.05


def _swing_signals(closes: np.ndarray, pct: float) -> tuple[np.ndarray, np.ndarray]:
    n = len(closes)
    entry = np.zeros(n, dtype=bool)
    exit_ = np.zeros(n, dtype=bool)
    valid = np.flatnonzero(~np.isnan(closes))
    if len(valid) < 2:
        return entry, exit_
    c = closes[valid]
    up = c[1] >= c[0]
    extreme = c[1]
    for k in range(2, len(c)):
        px = c[k]
        if not up and px >= extreme * (1.0 + pct):
            up = True
            extreme = px
            entry[valid[k]] = True
        elif up and px <= extreme * (1.0 - pct):
            up = False
            extreme = px
            exit_[valid[k]] = True
        else:
            extreme = max(extreme, px) if up else min(extreme, px)
    return entry, exit_


def build(panels: dict, p: dict | None = None) -> dict:
    p = p or {}
    pct = float(p.get("pct", DEFAULT_PCT))
    close = panels["close"]
    n_rows, n_cols = close.shape
    entry_np = np.zeros((n_rows, n_cols), dtype=bool)
    exit_np = np.zeros((n_rows, n_cols), dtype=bool)
    close_np = close.to_numpy()
    for j in range(n_cols):
        e, x = _swing_signals(close_np[:, j].astype(np.float64), pct)
        entry_np[:, j] = e
        exit_np[:, j] = x
    entry = pd.DataFrame(entry_np, index=close.index, columns=close.columns)
    exit_ = pd.DataFrame(exit_np, index=close.index, columns=close.columns)
    return {"entry": entry, "exit": exit_, "score": None, "max_hold": None,
            "params": {"pct": pct}}
