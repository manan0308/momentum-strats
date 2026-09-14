"""Multi-timeframe helpers: weekly / monthly resamples and trend alignment."""

from __future__ import annotations

import pandas as pd

from app.indicators.core import ema, rsi

_DEFAULT_TREND_MIN_BARS = 50
_MONTHLY_TREND_MIN_BARS = 12


def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample OHLCV to a higher timeframe.

    ``rule`` should be ``"W-FRI"`` (weekly) or ``"ME"`` (monthly).
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=df.columns if df is not None else None)
    agg: dict[str, str] = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
    }
    if "adj_close" in df.columns:
        agg["adj_close"] = "last"
    if "volume" in df.columns:
        agg["volume"] = "sum"
    return df.resample(rule).agg(agg).dropna(how="all")


def weekly_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """RSI(14) on the weekly close (Friday close), aligned to daily index."""
    if df is None or df.empty:
        return pd.Series(dtype="float64")
    weekly = resample_ohlcv(df, "W-FRI")
    if weekly.empty:
        return pd.Series(dtype="float64")
    w_rsi = rsi(weekly["close"], period=period)
    return w_rsi.reindex(df.index, method="ffill")


def trend_tag(
    close: pd.Series,
    min_bars: int = _DEFAULT_TREND_MIN_BARS,
) -> str:
    """Return ``"up"`` / ``"down"`` / ``"neutral"`` from EMA(21) and EMA(50) of ``close``."""
    if close is None or len(close) < min_bars:
        return "neutral"
    ema21 = ema(close, 21)
    ema50 = ema(close, 50)
    last_close = float(close.iloc[-1])
    last_e21 = float(ema21.iloc[-1])
    last_e50 = float(ema50.iloc[-1])
    if last_close > last_e21 and last_e21 > last_e50:
        return "up"
    if last_close < last_e21 and last_e21 < last_e50:
        return "down"
    return "neutral"


def trend_tag_series(
    close: pd.Series,
    min_bars: int = _DEFAULT_TREND_MIN_BARS,
) -> pd.Series:
    """Trend tag for every bar using EMA(21) / EMA(50)."""
    if close is None or len(close) == 0:
        return pd.Series(dtype="object")
    e21 = ema(close, 21)
    e50 = ema(close, 50)
    enough_history = pd.Series(range(1, len(close) + 1), index=close.index) >= min_bars
    up = enough_history & (close > e21) & (e21 > e50)
    down = enough_history & (close < e21) & (e21 < e50)
    out = pd.Series("neutral", index=close.index, dtype="object")
    out = out.mask(up, "up")
    out = out.mask(down, "down")
    return out


def daily_trend_series(close: pd.Series) -> pd.Series:
    """Daily trend tag for every bar (vectorised)."""
    return trend_tag_series(close, min_bars=_DEFAULT_TREND_MIN_BARS)


def mtf_alignment_series(df: pd.DataFrame) -> pd.DataFrame:
    """Historical daily / weekly / monthly trend alignment, aligned to daily bars."""
    columns = ["daily_trend", "weekly_trend", "monthly_trend", "mtf_alignment_score"]
    if df is None or df.empty:
        return pd.DataFrame(columns=columns)

    daily = daily_trend_series(df["close"])

    weekly_df = resample_ohlcv(df, "W-FRI")
    if weekly_df.empty:
        weekly = pd.Series("neutral", index=df.index, dtype="object")
    else:
        weekly_tags = trend_tag_series(
            weekly_df["close"],
            min_bars=_DEFAULT_TREND_MIN_BARS,
        )
        weekly = (
            weekly_tags.reindex(df.index.union(weekly_tags.index))
            .sort_index()
            .ffill()
            .reindex(df.index)
            .fillna("neutral")
        )

    monthly_df = resample_ohlcv(df, "ME")
    if monthly_df.empty:
        monthly = pd.Series("neutral", index=df.index, dtype="object")
    else:
        monthly_tags = trend_tag_series(
            monthly_df["close"],
            min_bars=_MONTHLY_TREND_MIN_BARS,
        )
        monthly = (
            monthly_tags.reindex(df.index.union(monthly_tags.index))
            .sort_index()
            .ffill()
            .reindex(df.index)
            .fillna("neutral")
        )

    score = (
        ((weekly == daily) & (daily != "neutral")).astype("int64")
        + ((monthly == daily) & (daily != "neutral")).astype("int64")
        + (daily != "neutral").astype("int64")
    )
    return pd.DataFrame(
        {
            "daily_trend": daily,
            "weekly_trend": weekly,
            "monthly_trend": monthly,
            "mtf_alignment_score": score.astype("int64"),
        },
        index=df.index,
    )


def mtf_alignment_score(
    df: pd.DataFrame,
) -> dict[str, object]:
    """Compute weekly_trend, monthly_trend, mtf_alignment_score for the latest bar.

    Score = number of timeframes (daily / weekly / monthly) whose trend tag
    matches the daily trend tag (range 0-3, inclusive of daily itself).
    """
    if df is None or df.empty:
        return {
            "daily_trend": "neutral",
            "weekly_trend": "neutral",
            "monthly_trend": "neutral",
            "mtf_alignment_score": 0,
        }
    daily = trend_tag(df["close"])
    weekly_df = resample_ohlcv(df, "W-FRI")
    monthly_df = resample_ohlcv(df, "ME")
    weekly = trend_tag(weekly_df["close"]) if not weekly_df.empty else "neutral"
    monthly = (
        trend_tag(monthly_df["close"], min_bars=_MONTHLY_TREND_MIN_BARS)
        if not monthly_df.empty
        else "neutral"
    )

    score = sum(1 for tf in (daily, weekly, monthly) if tf == daily and daily != "neutral")
    if daily == "neutral":
        score = 0
    return {
        "daily_trend": daily,
        "weekly_trend": weekly,
        "monthly_trend": monthly,
        "mtf_alignment_score": int(score),
    }
