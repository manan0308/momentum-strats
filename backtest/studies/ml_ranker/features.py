#!/usr/bin/env python3
"""Causal cross-sectional features and the forward-rank label.

Every raw feature is a trailing window on the price/volume panel, so the value
in row ``t`` is a function of rows ``<= t`` only. ``tests.py`` pins this by
rebuilding the whole feature set on a panel truncated eighteen months early and
asserting the overlap is bit-identical.

The model never sees a raw feature. Each one is turned into two *within-date*
numbers -- a cross-sectional z-score and a cross-sectional rank -- computed
across the names eligible on that date and nothing else. Two consequences worth
stating:

1. There is no temporal normalisation anywhere, so no statistic from the test
   period can leak backwards into the training period through a scaler.
2. The features are scale-free across regimes. A 40% six-month return means
   something different in 2017 and in 2021; a rank of 0.98 does not.

LABEL
-----
The next-21-session return, converted to a cross-sectional rank centred on
zero. Ranking the target rather than regressing raw returns stops a handful of
+300% names from owning the loss function -- the portfolio only ever acts on
the *ordering* of the predictions, so the ordering is what is trained.

The forward price uses an unlimited forward-fill, which is exactly what
``run_portfolio_backtest`` does when it marks a book to market. A name that
stops printing therefore carries its last price forward in the label just as it
would in the backtest, rather than quietly dropping out of the training set.
"""
from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

TRADING_DAYS: Final[float] = 252.0
FFILL_LIMIT: Final[int] = 5
VOL_FLOOR: Final[float] = 0.10
Z_CLIP: Final[float] = 3.0
LABEL_HORIZON: Final[int] = 21

RETURN_LOOKBACKS: Final[tuple[int, ...]] = (21, 63, 126, 252)
MACD_PAIRS: Final[tuple[tuple[int, int], ...]] = ((8, 24), (16, 48), (32, 96))

RAW_FEATURES: Final[tuple[str, ...]] = (
    "ret_21", "ret_63", "ret_126", "ret_252",
    "mom_12_1", "rev_5",
    "vol_21", "vol_63",
    "rmom_63", "rmom_126", "rmom_252",
    "dist_252h",
    "ema20_rel", "ema50_rel", "ema200_rel",
    "turnover_z",
    "macd_8_24", "macd_16_48", "macd_32_96",
)

#: What the model is actually fed: two within-date views of every raw feature.
COLUMNS: Final[tuple[str, ...]] = (
    tuple(f"{name}_z" for name in RAW_FEATURES)
    + tuple(f"{name}_r" for name in RAW_FEATURES)
)

#: Longest trailing window any feature needs before its value means anything.
WARMUP_SESSIONS: Final[int] = 252 + 96


def _ema_rel(close: pd.DataFrame, span: int) -> pd.DataFrame:
    ema = close.ewm(span=span, min_periods=span // 2).mean()
    return close / ema.replace(0.0, np.nan) - 1.0


def _macd(close: pd.DataFrame, short: int, long: int) -> pd.DataFrame:
    """Volatility-normalised MACD of Baz et al., as in ``ml_allocator/features.py``.

    ``q = (EMA_S - EMA_L) / std_63(price)``, divided by its own trailing 252-day
    standard deviation so the three timescales share a comparable z-scale.
    """
    price_std = close.rolling(63, min_periods=63).std()
    fast = close.ewm(halflife=short, min_periods=short).mean()
    slow = close.ewm(halflife=long, min_periods=long).mean()
    q = (fast - slow) / price_std.replace(0.0, np.nan)
    scale = q.rolling(252, min_periods=126).std().replace(0.0, np.nan)
    return q / scale


def build_raw_panels(close: pd.DataFrame, volume: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The nineteen raw feature panels, date x symbol, all trailing-only."""
    px = close.ffill(limit=FFILL_LIMIT)
    rets = px.pct_change(fill_method=None)

    out: dict[str, pd.DataFrame] = {}
    for lb in RETURN_LOOKBACKS:
        out[f"ret_{lb}"] = px.pct_change(lb, fill_method=None)
    # Classic 12-1 momentum: a year of trend with the last month skipped, which
    # is where the reversal lives.
    out["mom_12_1"] = px.shift(21) / px.shift(252) - 1.0
    out["rev_5"] = px.pct_change(5, fill_method=None)

    vol21 = rets.rolling(21, min_periods=15).std() * np.sqrt(TRADING_DAYS)
    vol63 = rets.rolling(63, min_periods=40).std() * np.sqrt(TRADING_DAYS)
    out["vol_21"] = vol21
    out["vol_63"] = vol63

    denom = vol63.clip(lower=VOL_FLOOR)
    for lb in (63, 126, 252):
        out[f"rmom_{lb}"] = out[f"ret_{lb}"] / denom

    high252 = px.rolling(252, min_periods=126).max()
    out["dist_252h"] = px / high252.replace(0.0, np.nan) - 1.0

    out["ema20_rel"] = _ema_rel(px, 20)
    out["ema50_rel"] = _ema_rel(px, 50)
    out["ema200_rel"] = _ema_rel(px, 200)

    # Turnover z-scored against its own trailing year: "is this name unusually
    # busy for itself", which survives the fact that a large cap always trades
    # more rupees than a small one.
    turnover = np.log1p((px * volume.reindex_like(px)).clip(lower=0.0))
    t_mean = turnover.rolling(252, min_periods=126).mean()
    t_std = turnover.rolling(252, min_periods=126).std().replace(0.0, np.nan)
    out["turnover_z"] = (turnover - t_mean) / t_std

    for short, long in MACD_PAIRS:
        out[f"macd_{short}_{long}"] = _macd(px, short, long)

    missing = set(RAW_FEATURES) - set(out)
    if missing:
        raise RuntimeError(f"feature builder missed {sorted(missing)}")
    return {name: out[name] for name in RAW_FEATURES}


def centred_rank(values: pd.DataFrame) -> pd.DataFrame:
    """Uniform rank on ``[-0.5, 0.5]`` with mean exactly zero, per column.

    ``rank(pct=True) - 0.5`` is off-centre by ``1/(2n)``; subtracting the half
    rank first removes that, so a cross-section of 40 names and one of 500 are
    on the same scale to machine precision.
    """
    ranks = values.rank(axis=0)
    counts = values.count(axis=0).replace(0, np.nan)
    return (ranks - 0.5).div(counts, axis=1) - 0.5


def _within_date(frame: pd.DataFrame) -> np.ndarray:
    """One date's raw features -> [z-scores | ranks], both computed in-date only."""
    values = frame.replace([np.inf, -np.inf], np.nan)
    mean = values.mean(axis=0)
    std = values.std(axis=0).replace(0.0, np.nan)
    # Clipping costs exact zero-mean and is worth it: one 20-sigma name would
    # otherwise compress every other name in the cross-section into the middle.
    z = ((values - mean) / std).clip(-Z_CLIP, Z_CLIP)
    r = centred_rank(values)  # NaNs stay NaN; HGB routes them natively
    return np.concatenate([z.to_numpy(np.float64), r.to_numpy(np.float64)], axis=1)


def build_sample_table(
    panels: dict[str, pd.DataFrame],
    dates: list[pd.Timestamp],
    eligible: pd.DataFrame,
) -> pd.DataFrame:
    """Model-ready features, MultiIndexed by ``(date, symbol)``.

    Only names eligible on that date contribute, so the cross-sectional
    statistics are taken over exactly the set the portfolio could have bought.
    """
    symbols = [str(c) for c in panels[RAW_FEATURES[0]].columns]
    stacked = np.stack(
        [panels[name].reindex(index=dates, columns=symbols).to_numpy(np.float64)
         for name in RAW_FEATURES],
        axis=-1,
    )
    mask = eligible.reindex(index=dates, columns=symbols).fillna(False).to_numpy(bool)

    blocks: list[np.ndarray] = []
    index_dates: list[pd.Timestamp] = []
    index_syms: list[str] = []
    sym_arr = np.asarray(symbols, dtype=object)
    for i, date in enumerate(dates):
        rows = mask[i]
        if not rows.any():
            continue
        names = sym_arr[rows]
        frame = pd.DataFrame(stacked[i][rows], index=names, columns=list(RAW_FEATURES))
        blocks.append(_within_date(frame))
        index_dates.extend([date] * len(names))
        index_syms.extend(names.tolist())

    if not blocks:
        return pd.DataFrame(columns=list(COLUMNS))
    index = pd.MultiIndex.from_arrays([pd.DatetimeIndex(index_dates), index_syms],
                                      names=["date", "symbol"])
    return pd.DataFrame(np.concatenate(blocks, axis=0), index=index, columns=list(COLUMNS))


def forward_returns(close: pd.DataFrame, sessions: pd.DatetimeIndex,
                    horizon: int = LABEL_HORIZON) -> pd.DataFrame:
    """``horizon``-session ahead return, marked the way the engine marks a book."""
    px = close.reindex(sessions).ffill()
    return px.shift(-horizon) / px - 1.0


def label_ranks(fwd: pd.DataFrame, index: pd.MultiIndex) -> pd.Series:
    """Cross-sectional rank of the forward return, centred on zero."""
    dates = index.get_level_values("date")
    syms = index.get_level_values("symbol")
    row = fwd.index.get_indexer(pd.DatetimeIndex(dates))
    col = pd.Index(fwd.columns).get_indexer(syms)
    raw = np.full(len(index), np.nan)
    ok = (row >= 0) & (col >= 0)
    raw[ok] = fwd.to_numpy(np.float64)[row[ok], col[ok]]
    series = pd.Series(raw, index=index, name="fwd_ret")
    by_date = series.groupby(level="date")
    counts = by_date.transform("count").replace(0, np.nan)
    return ((by_date.rank() - 0.5) / counts - 0.5).rename("label")


def label_end_dates(dates: list[pd.Timestamp], sessions: pd.DatetimeIndex,
                    horizon: int = LABEL_HORIZON) -> dict[pd.Timestamp, pd.Timestamp]:
    """The session each date's label finishes observing.

    A training sample dated ``t`` knows returns through ``t + horizon``. Folds
    must purge on this date, not on ``t``, or the model learns January from the
    previous December.
    """
    pos = sessions.get_indexer(pd.DatetimeIndex(dates))
    out: dict[pd.Timestamp, pd.Timestamp] = {}
    for date, p in zip(dates, pos):
        if p < 0:
            continue
        out[pd.Timestamp(date)] = pd.Timestamp(sessions[min(p + horizon, len(sessions) - 1)])
    return out
