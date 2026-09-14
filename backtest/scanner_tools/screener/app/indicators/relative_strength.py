"""Relative strength: ticker vs ^NSEI and vs sector index, 21d / 63d windows."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd


def _pct_return(close: pd.Series, window: int) -> float | None:
    """Return the percent return over ``window`` bars (latest vs window-ago)."""
    if close is None or len(close) <= window:
        return None
    last = float(close.iloc[-1])
    past = float(close.iloc[-1 - window])
    if past == 0 or past != past:
        return None
    return (last / past - 1.0) * 100.0


def _aligned_closes(stock_close: pd.Series, index_close: pd.Series) -> pd.DataFrame:
    """Return stock/index closes on their shared dates only."""
    if (
        stock_close is None
        or index_close is None
        or len(stock_close) == 0
        or len(index_close) == 0
    ):
        return pd.DataFrame(columns=["stock", "index"], dtype="float64")
    stock = stock_close.astype("float64").sort_index().rename("stock")
    index = index_close.astype("float64").sort_index().rename("index")
    return pd.concat([stock, index], axis=1, join="inner").dropna(how="any")


def rs_vs_index_series(
    stock_close: pd.Series,
    index_close: pd.Series,
    window: int,
) -> pd.Series:
    """Date-aligned relative strength series in percentage points.

    Values are emitted only on dates present in both series, preventing a stock
    close from being compared with a different benchmark date.
    """
    aligned = _aligned_closes(stock_close, index_close)
    if aligned.empty or len(aligned) <= window:
        return pd.Series(dtype="float64", index=aligned.index)
    stock_past = aligned["stock"].shift(window).replace(0.0, np.nan)
    index_past = aligned["index"].shift(window).replace(0.0, np.nan)
    stock_ret = (aligned["stock"] / stock_past - 1.0) * 100.0
    index_ret = (aligned["index"] / index_past - 1.0) * 100.0
    return (stock_ret - index_ret).astype("float64")


def rs_vs_index(stock_close: pd.Series, index_close: pd.Series, window: int) -> float | None:
    """Relative strength = stock_return - index_return (in percentage points)."""
    rs = rs_vs_index_series(stock_close, index_close, window).dropna()
    if rs.empty:
        return None
    return float(rs.iloc[-1])


def rs_quartile(rs_values: Mapping[str, float | None]) -> dict[str, int]:
    """Cross-sectional quartile rank (1 = top quartile, 4 = bottom).

    NaN / None values get quartile 0.
    """
    series = pd.Series(rs_values, dtype="float64").dropna()
    if series.empty:
        return {ticker: 0 for ticker in rs_values}
    ranks = series.rank(pct=True, method="average")
    out: dict[str, int] = {}
    for ticker in rs_values:
        if ticker not in ranks.index:
            out[ticker] = 0
            continue
        r = float(ranks.loc[ticker])
        if r > 0.75:
            out[ticker] = 1
        elif r > 0.50:
            out[ticker] = 2
        elif r > 0.25:
            out[ticker] = 3
        else:
            out[ticker] = 4
    return out
