"""Hurst exponent via Rescaled-Range (R/S) analysis on log returns.

Sources: H. E. Hurst, "Long-Term Storage Capacity of Reservoirs" (1951);
B. Mandelbrot, "Statistical Methodology for Nonperiodic Cycles" (1969).

We split a series of N log returns into non-overlapping windows of size n for
several values of n. For each window we compute the rescaled range R/S, then
average across windows for that n. log(R/S) regressed on log(n) yields the
Hurst exponent H as the slope.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

_DEFAULT_WINDOWS: tuple[int, ...] = (10, 20, 40, 80, 160)


def _rescaled_range(returns: np.ndarray) -> float:
    if returns.size < 2:
        return float("nan")
    mean = returns.mean()
    centred = returns - mean
    cum = np.cumsum(centred)
    r = cum.max() - cum.min()
    s = returns.std(ddof=1)
    if s == 0 or not np.isfinite(s):
        return float("nan")
    return float(r / s)


def hurst_exponent(close: pd.Series, lookback: int = 252) -> float:
    """Return the Hurst exponent over the last ``lookback`` bars.

    Returns ``np.nan`` when not enough data is available.
    """
    if close is None or len(close) < 32:
        return float("nan")
    c = close.astype("float64").tail(lookback)
    log_returns = np.log(c).diff().dropna().to_numpy()
    n_obs = log_returns.size
    if n_obs < 32:
        return float("nan")

    valid_windows = [w for w in _DEFAULT_WINDOWS if w * 2 <= n_obs]
    if len(valid_windows) < 2:
        return float("nan")

    log_n: list[float] = []
    log_rs: list[float] = []
    for w in valid_windows:
        n_chunks = n_obs // w
        if n_chunks < 1:
            continue
        chunks = log_returns[: n_chunks * w].reshape(n_chunks, w)
        rs_values = [_rescaled_range(chunk) for chunk in chunks]
        rs_values = [v for v in rs_values if np.isfinite(v) and v > 0]
        if not rs_values:
            continue
        avg_rs = sum(rs_values) / len(rs_values)
        log_n.append(math.log(w))
        log_rs.append(math.log(avg_rs))

    if len(log_n) < 2:
        return float("nan")
    slope, _intercept = np.polyfit(log_n, log_rs, 1)
    return float(slope)


def hurst_exponent_series(close: pd.Series, lookback: int = 252) -> pd.Series:
    """Historical Hurst exponent, computed as of each bar without lookahead."""
    if close is None or len(close) == 0:
        return pd.Series(dtype="float64")
    out = pd.Series(np.nan, index=close.index, dtype="float64")
    for pos in range(31, len(close)):
        out.iloc[pos] = hurst_exponent(close.iloc[: pos + 1], lookback=lookback)
    return out
