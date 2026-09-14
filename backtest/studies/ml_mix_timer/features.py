"""Monthly, strictly causal features for the four-asset mix decision.

Every series here is a trailing window that *ends* at ``t``, so the row stamped
``t`` is knowable at the close of ``t``. The decision made from it is executed
at the next close (``portfolio.EXEC_LAG``). ``tests.py`` pins this by rebuilding
the whole frame on a panel truncated 18 months early and asserting the overlap
is bit-identical.

Two blocks:

**Per asset** (9) -- trailing 1/3/6/12-month return, 3-month annualised vol,
three volatility-normalised MACD z-scores at (8,24), (16,48), (32,96), and
drawdown from the trailing 252-day high. Cash's true values are all zero (no
trend, no dispersion, no drawdown) and are set as such rather than left NaN.

**Cross-asset** (6, identical across the four rows of a month) -- point-in-time
Nifty 500 breadth (share of official members above their 200DMA, calculated on
the canonical adjusted equity tape), NIFTY500 drawdown from its
252-day high, gold-minus-equity 3-month relative strength, changepoint severity
on the equity curve at 21 and 63 days, and the gilt ETF's trailing 3-month
return as a stand-in for the India 10-year yield (a bond ETF rallies when
yields fall).

The changepoint severity is adapted from
``REPO/strategies/columbia/code/tft.py::_cpd_score`` -- a two-sample regime-break
statistic over a trailing window, used there as a cheap stand-in for the
Gaussian-process ``nu_t`` of the Momentum Transformer papers. Here it is scanned
over every admissible split inside the window rather than only the midpoint.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from assets import ASSETS, AssetPanel
from breadth import load_breadth

TRADING_DAYS = 252
RETURN_LOOKBACKS: tuple[int, ...] = (21, 63, 126, 252)
MACD_PAIRS: tuple[tuple[int, int], ...] = ((8, 24), (16, 48), (32, 96))
VOL_WINDOW = 63
DD_WINDOW = 252
CPD_LOOKBACKS: tuple[int, ...] = (21, 63)

ASSET_FEATURES: tuple[str, ...] = (
    tuple(f"ret_{lb}" for lb in RETURN_LOOKBACKS)
    + (f"vol_{VOL_WINDOW}",)
    + tuple(f"macd_{s}_{l}" for s, l in MACD_PAIRS)
    + (f"dd_{DD_WINDOW}",)
)
CROSS_FEATURES: tuple[str, ...] = (
    "breadth_200dma",
    "n500_dd_252",
    "gold_equity_rs_63",
    "cpd_nu_21",
    "cpd_nu_63",
    "gilt_ret_63",
)
FEATURE_NAMES: tuple[str, ...] = ASSET_FEATURES + CROSS_FEATURES


def _macd_z(navs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Volatility-normalised MACD of Baz et al., then z-scored over 252 days."""
    price_std = navs.rolling(63, min_periods=63).std()
    out: dict[str, pd.DataFrame] = {}
    for short, long in MACD_PAIRS:
        fast = navs.ewm(halflife=short, min_periods=short).mean()
        slow = navs.ewm(halflife=long, min_periods=long).mean()
        q = (fast - slow) / price_std.replace(0.0, np.nan)
        out[f"macd_{short}_{long}"] = q / q.rolling(
            TRADING_DAYS, min_periods=TRADING_DAYS // 2
        ).std().replace(0.0, np.nan)
    return out


def cpd_severity(returns: pd.Series, lookback: int) -> pd.Series:
    """``max_c tanh(|mean_after - mean_before| / pooled_sd)`` over a trailing window.

    Adapted from ``strategies/columbia/code/tft.py::_cpd_score``. Windows end at
    ``t``, so the value is causal. Returns NaN until the first full window.
    """
    arr = returns.to_numpy(dtype=np.float64)
    n = len(arr)
    out = np.full(n, np.nan)
    if n < lookback:
        return pd.Series(out, index=returns.index)

    min_side = max(5, lookback // 8)
    windows = np.lib.stride_tricks.sliding_window_view(arr, lookback)  # (n-l+1, l)
    csum = np.concatenate([np.zeros((len(windows), 1)), np.cumsum(windows, axis=1)], axis=1)
    csum2 = np.concatenate(
        [np.zeros((len(windows), 1)), np.cumsum(windows**2, axis=1)], axis=1
    )

    splits = np.arange(min_side, lookback - min_side + 1)
    if splits.size == 0:
        splits = np.array([lookback // 2])
    n_a = splits.astype(np.float64)
    n_b = (lookback - splits).astype(np.float64)

    sum_a = csum[:, splits]
    sum_b = csum[:, -1][:, None] - sum_a
    sq_a = csum2[:, splits]
    sq_b = csum2[:, -1][:, None] - sq_a
    mean_a, mean_b = sum_a / n_a, sum_b / n_b
    var_a = np.maximum(sq_a / n_a - mean_a**2, 0.0)
    var_b = np.maximum(sq_b / n_b - mean_b**2, 0.0)
    pooled = np.sqrt((n_a * var_a + n_b * var_b) / lookback)
    stat = np.abs(mean_b - mean_a) / (pooled + 1e-12)

    out[lookback - 1 :] = np.tanh(stat.max(axis=1))
    return pd.Series(out, index=returns.index)


def build_daily_features(panel: AssetPanel) -> dict[str, pd.DataFrame]:
    """``{feature_name: (T, 4) frame}`` for asset features, plus (T,) cross series."""
    navs, rets = panel.navs, panel.returns
    feats: dict[str, pd.DataFrame] = {}

    for lb in RETURN_LOOKBACKS:
        feats[f"ret_{lb}"] = navs / navs.shift(lb) - 1.0
    feats[f"vol_{VOL_WINDOW}"] = rets.rolling(
        VOL_WINDOW, min_periods=VOL_WINDOW
    ).std() * np.sqrt(TRADING_DAYS)
    feats.update(_macd_z(navs))
    feats[f"dd_{DD_WINDOW}"] = (
        navs / navs.rolling(DD_WINDOW, min_periods=DD_WINDOW).max() - 1.0
    )

    # Cash: flat NAV and zero vol make every ratio 0/0. Its true feature vector
    # is the zero vector, so state that instead of emitting NaN.
    for name, frame in feats.items():
        frame["cash"] = 0.0
        feats[name] = frame[list(ASSETS)]

    return feats


def build_cross_features(panel: AssetPanel) -> pd.DataFrame:
    """The (T, 6) block that is shared by all four asset rows of a month."""
    calendar = panel.dates
    out = pd.DataFrame(index=calendar)

    breadth = load_breadth()["breadth_200dma"]
    out["breadth_200dma"] = breadth.reindex(calendar.union(breadth.index)).ffill().reindex(
        calendar
    )

    n500 = (1 + panel.benchmarks["NIFTY500"]).cumprod()
    out["n500_dd_252"] = n500 / n500.rolling(DD_WINDOW, min_periods=DD_WINDOW).max() - 1.0

    navs = panel.navs
    gold_63 = navs["gold"] / navs["gold"].shift(63) - 1.0
    eq_63 = navs["equity"] / navs["equity"].shift(63) - 1.0
    out["gold_equity_rs_63"] = gold_63 - eq_63

    for lb in CPD_LOOKBACKS:
        out[f"cpd_nu_{lb}"] = cpd_severity(panel.returns["equity"], lb)

    gilt_63 = navs["gilt"] / navs["gilt"].shift(63) - 1.0
    # Gilt does not exist before 2019-11; a missing yield proxy is 0 (no signal),
    # not NaN, so it cannot knock out every row of the early training window.
    out["gilt_ret_63"] = gilt_63.where(panel.available["gilt"], 0.0).fillna(0.0)

    return out[list(CROSS_FEATURES)]


def monthly_decision_days(dates: pd.DatetimeIndex) -> np.ndarray:
    """Index positions of the last session of each calendar month."""
    s = pd.Series(np.arange(len(dates)), index=dates)
    return np.sort(s.groupby([dates.year, dates.month]).max().to_numpy())


def build_feature_cube(panel: AssetPanel) -> tuple[np.ndarray, pd.DatetimeIndex]:
    """``(T, 4, F)`` cube of raw, unstandardised features. NaNs preserved."""
    asset_feats = build_daily_features(panel)
    cross = build_cross_features(panel)

    layers = []
    for name in ASSET_FEATURES:
        layers.append(asset_feats[name].to_numpy(dtype=np.float64))
    for name in CROSS_FEATURES:
        col = cross[name].to_numpy(dtype=np.float64)
        layers.append(np.repeat(col[:, None], len(ASSETS), axis=1))

    cube = np.stack(layers, axis=-1)
    cube[~np.isfinite(cube)] = np.nan
    return cube, panel.dates


def first_warm_row(cube: np.ndarray, available: np.ndarray) -> int:
    """First row where every *available* asset has a complete feature vector."""
    ok = np.isfinite(cube).all(axis=-1) | ~available
    rows = np.flatnonzero(ok.all(axis=-1))
    if rows.size == 0:
        raise ValueError("no row has a complete feature set")
    return int(rows[0])


if __name__ == "__main__":
    from assets import load_asset_panel

    p = load_asset_panel()
    cube, index = build_feature_cube(p)
    avail = p.available.to_numpy()
    warm = first_warm_row(cube, avail)
    print(f"cube {cube.shape}  features={len(FEATURE_NAMES)}")
    print(f"first fully-warm row: {index[warm].date()} (row {warm})")
    dec = monthly_decision_days(index)
    dec = dec[dec >= warm]
    print(f"monthly decisions from {index[dec[0]].date()}: {len(dec)}")
    for i, name in enumerate(FEATURE_NAMES):
        col = cube[warm:, :, i]
        print(
            f"  {name:<18} finite={np.isfinite(col).mean():6.1%}  "
            f"mean={np.nanmean(col):+8.3f}  sd={np.nanstd(col):7.3f}"
        )
