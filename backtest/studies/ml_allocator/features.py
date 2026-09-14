"""Per-sleeve DMN input features, following Zohren (Columbia/Bloomberg, 2022) p.18.

The paper's LSTM input ``u_t`` for each asset is three blocks; we build the same
three for each *sleeve*:

1. normalised returns  ``r_{t-t',t} / (sigma_t * sqrt(t'))`` for
   ``t' in {1, 21, 63, 126, 252}``                                (5 features)
2. MACD indicators at ``(S, L) in {(8,24), (16,48), (32,96)}``, in the
   volatility-normalised form of Baz et al. [4]                   (3 features)
3. changepoint severity ``nu_t(l)`` and location ``gamma_t(l)``   (4 features)

Block 3 in the paper comes from an online Gaussian-process changepoint module
with a Matern-3/2 changepoint kernel (arXiv 2105.13727). A GP is overkill for
nine daily series, so we use the CPD-lite score from
``REPO/strategies/columbia/code/tft.py::_cpd_score`` (credited there as a cheap
stand-in for ``nu_t``) and extend it with a location term ``gamma_t``: the
split point inside the lookback window that maximises the same two-sample
statistic, normalised to (0, 1) exactly as the paper normalises ``gamma``.
Both are causal -- every rolling window ends at ``t``.

Everything here is computed on each sleeve's own NAV/return series and uses
only trailing data, so features at ``t`` are knowable at the close of ``t``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252
VOL_SPAN = 60  # ex-ante vol EWM span, as in the DMN reference implementation
RETURN_LOOKBACKS: tuple[int, ...] = (1, 21, 63, 126, 252)
MACD_PAIRS: tuple[tuple[int, int], ...] = ((8, 24), (16, 48), (32, 96))
CPD_LOOKBACKS: tuple[int, ...] = (21, 63)

FEATURE_NAMES: tuple[str, ...] = (
    tuple(f"ret_{lb}" for lb in RETURN_LOOKBACKS)
    + tuple(f"macd_{s}_{l}" for s, l in MACD_PAIRS)
    + tuple(f"cpd_nu_{lb}" for lb in CPD_LOOKBACKS)
    + tuple(f"cpd_gamma_{lb}" for lb in CPD_LOOKBACKS)
)

# Longest trailing window any feature needs before it is trustworthy.
WARMUP_DAYS = max(max(RETURN_LOOKBACKS), max(l for _, l in MACD_PAIRS) + TRADING_DAYS)


def ex_ante_vol(returns: pd.DataFrame, span: int = VOL_SPAN) -> pd.DataFrame:
    """Annualised exponentially-weighted daily vol, shifted to stay causal."""
    daily = returns.ewm(span=span, min_periods=span // 2).std()
    return (daily * np.sqrt(TRADING_DAYS)).shift(1)


def normalised_returns(
    returns: pd.DataFrame, navs: pd.DataFrame, sigma: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """``r_{t-t',t} / (sigma_t sqrt(t'))`` -- paper p.18 block 1."""
    out: dict[str, pd.DataFrame] = {}
    for lb in RETURN_LOOKBACKS:
        cum = navs / navs.shift(lb) - 1.0
        out[f"ret_{lb}"] = cum / (sigma * np.sqrt(lb))
    return out


def macd_features(navs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Volatility-normalised MACD of Baz et al., as used by the DMN papers.

    ``q_t = (EMA_S(p) - EMA_L(p)) / std_63(p)`` then divided by its own
    trailing 252-day standard deviation, which puts every timescale on a
    comparable z-scale.
    """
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


def _cpd_nu_gamma(
    returns: pd.DataFrame, lookback: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Changepoint severity ``nu`` and location ``gamma`` over a trailing window.

    Adapted from ``REPO/strategies/columbia/code/tft.py::_cpd_score`` (which
    implements the severity half as a two-sample regime-break statistic). We
    scan every admissible split point ``c`` inside the trailing ``lookback``
    window instead of only the midpoint, and return

        nu_t    = max_c tanh(|mean_after - mean_before| / pooled_std)   in [0,1)
        gamma_t = (c* - (t - l)) / l                                    in (0,1)

    which mirrors equation (7) of the paper: severity as a normalised measure of
    disequilibrium, location as how far in the past the break sits. Windows are
    strictly trailing, so both are causal.
    """
    arr = returns.to_numpy(dtype=np.float64)
    n_t, n_col = arr.shape
    min_side = max(5, lookback // 8)

    nu = np.full((n_t, n_col), np.nan)
    gamma = np.full((n_t, n_col), np.nan)

    # Sliding windows of the trailing `lookback` returns ending at each t.
    if n_t < lookback:
        idx = returns.index
        cols = returns.columns
        return pd.DataFrame(nu, idx, cols), pd.DataFrame(gamma, idx, cols)

    windows = np.lib.stride_tricks.sliding_window_view(arr, lookback, axis=0)
    # windows: (n_t - lookback + 1, n_col, lookback)
    csum = np.concatenate(
        [np.zeros((*windows.shape[:2], 1)), np.cumsum(windows, axis=-1)], axis=-1
    )
    csum2 = np.concatenate(
        [np.zeros((*windows.shape[:2], 1)), np.cumsum(windows**2, axis=-1)], axis=-1
    )

    splits = np.arange(min_side, lookback - min_side + 1)
    if splits.size == 0:
        splits = np.array([lookback // 2])

    n_a = splits.astype(np.float64)  # observations before the split
    n_b = (lookback - splits).astype(np.float64)

    sum_a = csum[..., splits]
    sum_b = csum[..., -1][..., None] - sum_a
    sq_a = csum2[..., splits]
    sq_b = csum2[..., -1][..., None] - sq_a

    mean_a = sum_a / n_a
    mean_b = sum_b / n_b
    var_a = np.maximum(sq_a / n_a - mean_a**2, 0.0)
    var_b = np.maximum(sq_b / n_b - mean_b**2, 0.0)
    pooled = np.sqrt((n_a * var_a + n_b * var_b) / lookback)

    stat = np.abs(mean_b - mean_a) / (pooled + 1e-12)
    best = np.argmax(stat, axis=-1)
    best_stat = np.take_along_axis(stat, best[..., None], axis=-1)[..., 0]

    nu[lookback - 1 :] = np.tanh(best_stat)
    gamma[lookback - 1 :] = splits[best] / float(lookback)

    idx, cols = returns.index, returns.columns
    return pd.DataFrame(nu, idx, cols), pd.DataFrame(gamma, idx, cols)


def cpd_features(returns: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Paper p.18 block 3, for each CPD lookback window."""
    out: dict[str, pd.DataFrame] = {}
    for lb in CPD_LOOKBACKS:
        nu, gamma = _cpd_nu_gamma(returns, lb)
        out[f"cpd_nu_{lb}"] = nu
        out[f"cpd_gamma_{lb}"] = gamma
    return out


def build_feature_cube(
    returns: pd.DataFrame, navs: pd.DataFrame
) -> tuple[np.ndarray, pd.DatetimeIndex, tuple[str, ...]]:
    """Return a ``(T, N_sleeves, F)`` cube of raw (unstandardised) features.

    NaNs are preserved -- the caller decides which rows are warm enough to use
    and does the fold-local standardisation, so no training statistic ever
    leaks backwards into an earlier fold.
    """
    sigma = ex_ante_vol(returns)
    feats: dict[str, pd.DataFrame] = {}
    feats.update(normalised_returns(returns, navs, sigma))
    feats.update(macd_features(navs))
    feats.update(cpd_features(returns))

    missing = set(FEATURE_NAMES) - set(feats)
    if missing:
        raise KeyError(f"features not built: {sorted(missing)}")

    cube = np.stack(
        [feats[name].to_numpy(dtype=np.float64) for name in FEATURE_NAMES], axis=-1
    )

    # A constant sleeve (cash) has zero vol and a flat NAV, so every scaled
    # feature is 0/0. Its true feature vector is the zero vector -- no trend, no
    # dispersion, no changepoint -- so state that rather than emitting NaN.
    flat = (returns.std(axis=0).to_numpy() == 0.0)
    if flat.any():
        cube[:, flat, :] = 0.0

    cube[~np.isfinite(cube)] = np.nan
    return cube, returns.index, FEATURE_NAMES


def first_warm_row(cube: np.ndarray, available: np.ndarray) -> int:
    """First row index where every *available* sleeve has all features finite."""
    ok = np.isfinite(cube).all(axis=-1)  # (T, N)
    ok = ok | ~available  # unavailable sleeves are not required to be warm
    rows = np.flatnonzero(ok.all(axis=-1))
    if rows.size == 0:
        raise ValueError("no row has a complete feature set")
    return int(rows[0])


if __name__ == "__main__":
    from sleeves import load_sleeve_panel

    panel = load_sleeve_panel()
    cube, index, names = build_feature_cube(panel.returns, panel.navs)
    avail = panel.available.to_numpy()
    warm = first_warm_row(cube, avail)
    print(f"cube {cube.shape}  features={len(names)}")
    print(f"first fully-warm row: {index[warm].date()} (row {warm})")
    finite = np.isfinite(cube)
    for i, name in enumerate(names):
        col = cube[warm:, :, i]
        m = np.isfinite(col)
        print(
            f"  {name:<16} finite={m.mean():6.1%}  "
            f"mean={np.nanmean(col):+8.3f}  sd={np.nanstd(col):7.3f}  "
            f"min={np.nanmin(col):+8.2f}  max={np.nanmax(col):+8.2f}"
        )
