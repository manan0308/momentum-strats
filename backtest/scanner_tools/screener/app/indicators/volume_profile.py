"""Volume profile (VPVR) over the last 90 sessions, 50 price bins.

For each bar within the lookback window we use the typical price ((H+L+C)/3)
and weight by volume. The histogram is computed across ``n_bins`` equal-width
buckets between [min(low), max(high)] of the window. The HVN nodes are the top
3 bins by volume, LVN are the bottom 3 (excluding empty buckets).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def volume_profile(
    df: pd.DataFrame,
    lookback: int = 90,
    n_bins: int = 50,
) -> dict[str, object]:
    """Compute the VPVR and locate HVN / LVN levels relative to last close.

    Returns a dict with keys:
        bins                  np.ndarray of bin edges (length n_bins+1)
        volumes               np.ndarray of summed volume per bin (length n_bins)
        bin_centers           np.ndarray of bin midpoints
        hvn_levels            list[float] of HVN price levels (top 3)
        lvn_levels            list[float] of LVN price levels (bottom 3 non-empty)
        nearest_hvn_above     float or None
        nearest_hvn_below     float or None
        nearest_lvn           float or None
    """
    empty: dict[str, object] = {
        "bins": np.array([]),
        "volumes": np.array([]),
        "bin_centers": np.array([]),
        "hvn_levels": [],
        "lvn_levels": [],
        "nearest_hvn_above": None,
        "nearest_hvn_below": None,
        "nearest_lvn": None,
    }
    if df is None or df.empty:
        return empty
    needed = {"high", "low", "close", "volume"}
    if not needed.issubset(df.columns):
        return empty

    window = df.tail(lookback)
    if window.empty or len(window) < 2:
        return empty

    typical = (
        window["high"].astype("float64")
        + window["low"].astype("float64")
        + window["close"].astype("float64")
    ) / 3.0
    vol = window["volume"].astype("float64").to_numpy()
    typ = typical.to_numpy()

    lo = float(window["low"].astype("float64").min())
    hi = float(window["high"].astype("float64").max())
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return empty

    bins = np.linspace(lo, hi, n_bins + 1)
    volumes, _ = np.histogram(typ, bins=bins, weights=vol)
    bin_centers = (bins[:-1] + bins[1:]) / 2.0

    if volumes.sum() <= 0:
        return empty

    sorted_desc = [int(i) for i in np.argsort(volumes)[::-1] if volumes[i] > 0]
    hvn_idx = sorted_desc[:3]
    non_empty = [int(i) for i in np.argsort(volumes) if volumes[i] > 0]
    lvn_idx = non_empty[:3]

    hvn_levels = [float(bin_centers[i]) for i in hvn_idx]
    lvn_levels = [float(bin_centers[i]) for i in lvn_idx]

    last_close = float(window["close"].iloc[-1])
    above = [lvl for lvl in hvn_levels if lvl > last_close]
    below = [lvl for lvl in hvn_levels if lvl < last_close]
    nearest_hvn_above = min(above) if above else None
    nearest_hvn_below = max(below) if below else None
    nearest_lvn = (
        min(lvn_levels, key=lambda lvl: abs(lvl - last_close)) if lvn_levels else None
    )

    return {
        "bins": bins,
        "volumes": volumes,
        "bin_centers": bin_centers,
        "hvn_levels": hvn_levels,
        "lvn_levels": lvn_levels,
        "nearest_hvn_above": nearest_hvn_above,
        "nearest_hvn_below": nearest_hvn_below,
        "nearest_lvn": nearest_lvn,
    }
