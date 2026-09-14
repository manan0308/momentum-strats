"""Volatility regime classification using ATR% and Bollinger band width."""

from __future__ import annotations

import pandas as pd

from app.indicators.core import atr, bollinger_bands, rolling_percentile


def atr_pct_series(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """ATR(14) divided by close, times 100."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    a = atr(df, period=period)
    close = df["close"].astype("float64").replace(0.0, pd.NA)
    return (a / close * 100.0).astype("float64")


def regime_components(df: pd.DataFrame) -> pd.DataFrame:
    """Return atr_pct, atr_percentile, bb_width_pct, bb_width_percentile per bar."""
    if df is None or df.empty:
        return pd.DataFrame(
            columns=["atr_pct", "atr_percentile", "bb_width_pct", "bb_width_percentile"],
            dtype="float64",
        )
    atr_pct = atr_pct_series(df)
    bb = bollinger_bands(df["close"])
    bb_width = bb["bb_width_pct"]
    return pd.DataFrame(
        {
            "atr_pct": atr_pct,
            "atr_percentile": rolling_percentile(atr_pct, window=252),
            "bb_width_pct": bb_width,
            "bb_width_percentile": rolling_percentile(bb_width, window=252),
        },
        index=df.index,
    )


def regime_tag(df: pd.DataFrame) -> str:
    """Classify the latest bar as compressed / expanding / elevated / normal."""
    comp = regime_components(df)
    if comp.empty or comp.iloc[-1].isna().all():
        return "normal"
    last = comp.iloc[-1]
    atr_p = float(last.get("atr_percentile")) if pd.notna(last.get("atr_percentile")) else None
    bb_p = (
        float(last.get("bb_width_percentile"))
        if pd.notna(last.get("bb_width_percentile"))
        else None
    )

    if bb_p is not None and atr_p is not None and bb_p < 20 and atr_p < 30:
        return "compressed"
    if len(comp) > 10 and bb_p is not None and atr_p is not None:
        bb_now = comp["bb_width_percentile"].iloc[-1]
        bb_then = comp["bb_width_percentile"].iloc[-11]
        if pd.notna(bb_now) and pd.notna(bb_then) and bb_now > bb_then and atr_p > 50:
            return "expanding"
    if atr_p is not None and atr_p > 70:
        return "elevated"
    return "normal"
