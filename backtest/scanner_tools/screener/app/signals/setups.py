"""Setup template definitions.

Each template is a callable ``fn(ctx) -> SetupMatch | None``. The classifier
runs every template against today's row for each ticker and persists matches.

All percentage values are stored as percent (``5`` means 5%, not 0.05).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

# Historical base rates with fewer episodes are too noisy for setup
# eligibility. Ranking applies the same threshold when deciding whether the
# historical edge can amplify a score.
MIN_EPISODES_FOR_SETUP_ELIGIBILITY: int = 10

# Setup-local quality gates. These are deliberately conservative: setup
# classification should identify a tradable pattern. The momentum_leader
# template is the deliberate exception: it is a pure trailing-momentum baseline
# candidate used to test whether the stricter RS leader is over-filtered.
AVWAP_MAX_RECLAIM_AGE_DAYS: int = 8
RS_LEADER_MIN_TURNOVER_CR: float = 10.0
MOMENTUM_LEADER_MIN_PERCENTILE: float = 0.90
MOMENTUM_LEADER_MIN_ADX: float = 25.0

# Production watchlist templates. Replay/reporting scripts can still evaluate
# every template head-to-head; the live screener persists only this union and
# keeps the raw template scores instead of aggregating a composite score.
WATCHLIST_TEMPLATE_NAMES: tuple[str, ...] = (
    "fresh_breakout_with_volume",
    "momentum_leader",
    "pullback_to_support_in_uptrend",
)


# ---------------------------------------------------------------------------
# Public dataclasses
# ---------------------------------------------------------------------------


@dataclass
class SetupMatch:
    """A single setup match for one (ticker, as_of_date)."""

    setup_name: str
    score: float
    historical_edge_pct: float
    historical_win_rate_pct: float
    notes: str
    is_bullish: bool = True
    historical_n_episodes: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a flat dict — the public interface contract for callers."""
        return {
            "setup_name": self.setup_name,
            "score": float(self.score),
            "notes": self.notes,
            "historical_edge_pct": (
                None
                if self.historical_edge_pct is None
                or (
                    isinstance(self.historical_edge_pct, float)
                    and np.isnan(self.historical_edge_pct)
                )
                else float(self.historical_edge_pct)
            ),
            "historical_win_rate_pct": (
                None
                if self.historical_win_rate_pct is None
                or (
                    isinstance(self.historical_win_rate_pct, float)
                    and np.isnan(self.historical_win_rate_pct)
                )
                else float(self.historical_win_rate_pct)
            ),
            "is_bullish": bool(self.is_bullish),
            "historical_n_episodes": (
                int(self.historical_n_episodes)
                if self.historical_n_episodes is not None
                else None
            ),
        }


@dataclass
class SetupContext:
    """Typed view over the context dict — kept primarily for documentation."""

    ticker: str
    today_indicators: dict[str, Any]
    today_ohlcv: dict[str, Any]
    yesterday_indicators: dict[str, Any]
    ohlcv_recent: pd.DataFrame
    indicators_recent: pd.DataFrame
    base_rates: dict[tuple[str, int], dict[str, Any]]
    pullback_profile: dict[str, Any] = field(default_factory=dict)
    median_turnover_20d: float = 0.0
    nifty_above_200dma: bool = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _f(value: Any, default: float = float("nan")) -> float:
    """Best-effort numeric coercion that tolerates None/NaN."""
    if value is None:
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if np.isnan(out):
        return default
    return out


def _br_lookup(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    horizon: int = 21,
) -> dict[str, Any]:
    """Return the base-rate row for (setup, horizon) or an empty dict."""
    return base_rates.get((setup_name, horizon)) or {}


def _row_n_episodes(row: dict[str, Any]) -> int:
    n = row.get("n_episodes")
    try:
        return int(n) if n is not None else 0
    except (TypeError, ValueError):
        return 0


def _has_min_episodes(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    horizon: int = 21,
) -> bool:
    row = _br_lookup(base_rates, setup_name, horizon)
    return bool(row) and _row_n_episodes(row) >= MIN_EPISODES_FOR_SETUP_ELIGIBILITY


def _br_metric(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    metric: str,
    *,
    horizon: int = 21,
    default: float = 0.0,
    min_episodes: int | None = None,
) -> float:
    row = _br_lookup(base_rates, setup_name, horizon)
    if not row:
        return default
    if min_episodes is not None and _row_n_episodes(row) < min_episodes:
        return default
    return _f(row.get(metric), default)


def _edge_and_win(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    horizon: int = 21,
) -> tuple[float, float]:
    """Return (median_return_pct, win_rate_pct) defaulting to (0, 0)."""
    row = _br_lookup(base_rates, setup_name, horizon)
    if not row:
        return (0.0, 0.0)
    return (_f(row.get("median_return_pct"), 0.0), _f(row.get("win_rate_pct"), 0.0))


def _n_episodes(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    horizon: int = 21,
) -> int:
    """Return n_episodes for the matched base rate, or 0 if missing."""
    row = _br_lookup(base_rates, setup_name, horizon)
    if not row:
        return 0
    return _row_n_episodes(row)


def _historical_fields(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    horizon: int = 21,
) -> tuple[float | None, float | None, bool]:
    """Return (median_return_pct, win_rate_pct, base_rate_present).

    When the base rate row is missing or has too few episodes, returns
    ``(None, None, False)`` so callers can apply a low-confidence penalty.
    """
    row = _br_lookup(base_rates, setup_name, horizon)
    if not row:
        return (None, None, False)
    n_ep = row.get("n_episodes")
    try:
        if n_ep is None or int(n_ep) < MIN_EPISODES_FOR_SETUP_ELIGIBILITY:
            return (None, None, False)
    except (TypeError, ValueError):
        return (None, None, False)
    median = row.get("median_return_pct")
    win_rate = row.get("win_rate_pct")
    if median is None or win_rate is None:
        return (None, None, False)
    median_f = _f(median, default=float("nan"))
    win_f = _f(win_rate, default=float("nan"))
    if not (np.isfinite(median_f) and np.isfinite(win_f)):
        return (None, None, False)
    return (float(median_f), float(win_f), True)


def _trusted_base_rate(
    base_rates: dict[tuple[str, int], dict[str, Any]],
    setup_name: str,
    *,
    horizon: int = 21,
    min_median_return_pct: float = 0.0,
    min_win_rate_pct: float = 50.0,
) -> tuple[float, float, int] | None:
    """Return trusted median edge fields, or ``None`` for low-quality history."""
    edge_pct, hist_win, is_present = _historical_fields(base_rates, setup_name, horizon)
    if not is_present or edge_pct is None or hist_win is None:
        return None
    if edge_pct <= min_median_return_pct or hist_win < min_win_rate_pct:
        return None
    return (float(edge_pct), float(hist_win), _n_episodes(base_rates, setup_name, horizon))


def _cap_score(score: float) -> float:
    """Clamp setup-local scores to the public 0-100 range."""
    score_f = _f(score, 0.0)
    if not np.isfinite(score_f):
        return 0.0
    return max(0.0, min(100.0, float(score_f)))


def _series_pct_return(values: pd.Series, window: int) -> float:
    """Percent return over ``window`` bars, using only the provided history."""
    if values is None or len(values) <= window:
        return float("nan")
    last = _f(values.iloc[-1])
    prior = _f(values.iloc[-1 - window])
    if not (np.isfinite(last) and np.isfinite(prior)) or prior <= 0:
        return float("nan")
    return (last / prior - 1.0) * 100.0


# ---------------------------------------------------------------------------
# Template 1 — Tight coiled spring
# ---------------------------------------------------------------------------


def tight_coiled_spring(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv_recent: pd.DataFrame = ctx["ohlcv_recent"]
    base_rates = ctx["base_rates"]

    atr_14 = _f(ind.get("atr_14"))
    bb_width_pct = _f(ind.get("bb_width_percentile"))
    atr_pctile = _f(ind.get("atr_percentile"))
    pct_from_52w_high = _f(ind.get("pct_from_52w_high"))
    mtf_align = _f(ind.get("mtf_alignment_score"), 0.0)
    win_rate = _br_metric(
        base_rates,
        "donchian_breakout_20",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )

    if ohlcv_recent is None or len(ohlcv_recent) < 10 or not np.isfinite(atr_14):
        return None
    last10 = ohlcv_recent.tail(10)
    range_10 = float(last10["high"].max() - last10["low"].min())
    threshold = 0.75 * atr_14 * 10.0

    guards = [
        range_10 < threshold,
        np.isfinite(bb_width_pct) and bb_width_pct < 20,
        np.isfinite(atr_pctile) and atr_pctile < 30,
        np.isfinite(pct_from_52w_high) and pct_from_52w_high > -5,
        mtf_align >= 2,
        win_rate > 55,
    ]
    if not all(guards):
        return None

    # win_rate is in %-form (0-100); the multiplicative factor lives in [0,1],
    # so the natural-units score is just win_rate x factor (0..100 range).
    score = win_rate * (1.0 - abs(pct_from_52w_high) / 5.0)
    edge_pct, hist_win = _edge_and_win(base_rates, "donchian_breakout_20")
    n_ep = _n_episodes(base_rates, "donchian_breakout_20")
    notes = (
        f"Tight {len(last10)}-day consolidation, BB width {bb_width_pct:.0f}th pctile, "
        f"{pct_from_52w_high:.1f}% from 52w high, hist BO win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="tight_coiled_spring",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 2 — Pullback to support in uptrend
# ---------------------------------------------------------------------------


def pullback_to_support_in_uptrend(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    base_rates = ctx["base_rates"]

    stage = _f(ind.get("weinstein_stage"), 0.0)
    rsi = _f(ind.get("rsi_14"))
    ema_21 = _f(ind.get("ema_21"))
    ema_50 = _f(ind.get("ema_50"))
    momentum = ind.get("momentum_acceleration") or ""
    win_rate = _br_metric(
        base_rates,
        "pullback_to_ema21_in_uptrend",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )
    close = _f(ohlcv.get("close"))

    if not (np.isfinite(rsi) and np.isfinite(close)):
        return None

    near_ema21 = np.isfinite(ema_21) and ema_21 > 0 and abs(close - ema_21) / ema_21 <= 0.02
    near_ema50 = np.isfinite(ema_50) and ema_50 > 0 and abs(close - ema_50) / ema_50 <= 0.02

    guards = [
        int(stage) == 2,
        near_ema21 or near_ema50,
        35 <= rsi <= 55,
        momentum != "decelerating",
        win_rate > 60,
    ]
    if not all(guards):
        return None

    score = win_rate * (1.0 - abs(rsi - 45.0) / 20.0)
    edge_pct, hist_win = _edge_and_win(base_rates, "pullback_to_ema21_in_uptrend")
    n_ep = _n_episodes(base_rates, "pullback_to_ema21_in_uptrend")
    support = "EMA21" if near_ema21 else "EMA50"
    notes = (
        f"Stage 2 pullback to {support}, RSI {rsi:.0f}, momentum {momentum or 'n/a'}, "
        f"hist pullback win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="pullback_to_support_in_uptrend",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 3 — Fresh breakout with volume
# ---------------------------------------------------------------------------


def fresh_breakout_with_volume(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    ohlcv_recent: pd.DataFrame = ctx["ohlcv_recent"]
    base_rates = ctx["base_rates"]

    rsi = _f(ind.get("rsi_14"))
    mtf = _f(ind.get("mtf_alignment_score"), 0.0)
    win_rate = _br_metric(
        base_rates,
        "donchian_breakout_20",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )
    today_high = _f(ohlcv.get("high"))
    today_volume = _f(ohlcv.get("volume"))

    if ohlcv_recent is None or len(ohlcv_recent) < 21:
        return None

    # Donchian high using prior 20 bars (excluding today)
    prior_20 = ohlcv_recent.iloc[-21:-1]
    rolling_high_20_prev = float(prior_20["high"].max())
    avg_vol_20 = float(prior_20["volume"].mean()) if len(prior_20) else float("nan")
    if not (np.isfinite(avg_vol_20) and avg_vol_20 > 0):
        return None
    volume_ratio = today_volume / avg_vol_20

    guards = [
        np.isfinite(today_high) and today_high >= rolling_high_20_prev,
        np.isfinite(today_volume) and today_volume > 1.5 * avg_vol_20,
        np.isfinite(rsi) and rsi < 80,
        mtf >= 2,
        win_rate > 55,
    ]
    if not all(guards):
        return None

    # win_rate in %-form already; volume_ratio is multiplicative, capped at 3x.
    score = win_rate * min(volume_ratio, 3.0)
    edge_pct, hist_win = _edge_and_win(base_rates, "donchian_breakout_20")
    n_ep = _n_episodes(base_rates, "donchian_breakout_20")
    notes = (
        f"Fresh 20d breakout, vol {volume_ratio:.1f}x 20d avg, RSI {rsi:.0f}, "
        f"hist BO win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="fresh_breakout_with_volume",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 4 — Oversold in uptrend
# ---------------------------------------------------------------------------


def oversold_in_uptrend(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    base_rates = ctx["base_rates"]

    stage = _f(ind.get("weinstein_stage"), 0.0)
    rsi = _f(ind.get("rsi_14"))
    ema_50 = _f(ind.get("ema_50"))
    close = _f(ohlcv.get("close"))

    win_rsi_below = _br_metric(
        base_rates,
        "rsi_below_20",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )
    win_pull = _br_metric(
        base_rates,
        "pullback_to_ema21_in_uptrend",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )
    win_rate = max(win_rsi_below, win_pull)

    guards = [
        int(stage) == 2,
        np.isfinite(rsi) and rsi < 35,
        np.isfinite(close) and np.isfinite(ema_50) and close > ema_50,
        win_rsi_below > 60 or win_pull > 60,
    ]
    if not all(guards):
        return None

    # (40-rsi)*5 ranges roughly 25-200; win_rate in %-form 60-100.
    # Combined and normalized: (win_rate/100) * (40-rsi) * 5 stays in 15-100 range.
    score = (win_rate / 100.0) * (40.0 - rsi) * 5.0
    # Prefer pullback edge if available, else rsi_below_20.
    if win_pull >= win_rsi_below:
        edge_pct, hist_win = _edge_and_win(base_rates, "pullback_to_ema21_in_uptrend")
        n_ep = _n_episodes(base_rates, "pullback_to_ema21_in_uptrend")
    else:
        edge_pct, hist_win = _edge_and_win(base_rates, "rsi_below_20")
        n_ep = _n_episodes(base_rates, "rsi_below_20")
    notes = (
        f"Stage 2 oversold (RSI {rsi:.0f}) above EMA50, hist win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="oversold_in_uptrend",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 5 — 52-week high breakout
# ---------------------------------------------------------------------------


def fifty_two_week_high_breakout(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    ohlcv_recent: pd.DataFrame = ctx["ohlcv_recent"]
    base_rates = ctx["base_rates"]
    yesterday_ind = ctx.get("yesterday_indicators") or {}

    rsi = _f(ind.get("rsi_14"))
    today_high = _f(ohlcv.get("high"))
    today_volume = _f(ohlcv.get("volume"))
    win_rate = _br_metric(
        base_rates,
        "donchian_breakout_55",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )

    # Use *prior bar's* 52w high so today's bar can validly break out.
    prior_high_52w = _f(yesterday_ind.get("high_52w"))
    if not np.isfinite(prior_high_52w) and ohlcv_recent is not None and len(ohlcv_recent) >= 2:
        # Fallback: max of last ~252 sessions excluding today
        lookback = ohlcv_recent.iloc[:-1].tail(252)
        if len(lookback) > 0:
            prior_high_52w = float(lookback["high"].max())

    if ohlcv_recent is None or len(ohlcv_recent) < 21:
        return None
    avg_vol_20 = float(ohlcv_recent.iloc[-21:-1]["volume"].mean())
    if not (np.isfinite(avg_vol_20) and avg_vol_20 > 0):
        return None
    volume_ratio = today_volume / avg_vol_20

    guards = [
        np.isfinite(today_high) and np.isfinite(prior_high_52w) and today_high >= prior_high_52w,
        np.isfinite(today_volume) and today_volume > 1.3 * avg_vol_20,
        np.isfinite(rsi) and rsi < 85,
        win_rate > 55,
    ]
    if not all(guards):
        return None

    # Use donchian_breakout_55 as the proxy base rate.
    edge_pct, hist_win = _edge_and_win(base_rates, "donchian_breakout_55")
    n_ep = _n_episodes(base_rates, "donchian_breakout_55")
    score = win_rate * min(volume_ratio, 3.0)
    notes = (
        f"52w high breakout (high {today_high:.2f} >= prior 52w {prior_high_52w:.2f}), "
        f"vol {volume_ratio:.1f}x, RSI {rsi:.0f}, hist 55d BO win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="52w_high_breakout",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 6 — Anchored VWAP reclaim (anchored at 52w high)
# ---------------------------------------------------------------------------


def _avwap_from_52w_high(ohlcv_recent: pd.DataFrame) -> pd.Series:
    """Compute AVWAP starting from the date of the 52w high inside ``ohlcv_recent``."""
    if ohlcv_recent is None or len(ohlcv_recent) == 0:
        return pd.Series(dtype=float)
    df = ohlcv_recent.copy().reset_index(drop=True)
    if not {"high", "low", "close", "volume"}.issubset(df.columns):
        return pd.Series(dtype=float)
    # Anchor: index of the highest high in last min(len, 252) bars.
    lookback = min(len(df), 252)
    window = df.tail(lookback)
    anchor_pos_in_window = int(window["high"].idxmax() - window.index[0])
    anchor_idx = window.index[0] + anchor_pos_in_window
    anchored = df.iloc[anchor_idx:].copy()
    if anchored.empty:
        return pd.Series(dtype=float)
    typical = (anchored["high"] + anchored["low"] + anchored["close"]) / 3.0
    pv = typical * anchored["volume"]
    cum_pv = pv.cumsum()
    cum_v = anchored["volume"].cumsum().replace(0, np.nan)
    avwap = cum_pv / cum_v
    out = pd.Series(np.nan, index=df.index, dtype=float)
    out.iloc[anchor_idx:] = avwap.values
    return out


def anchored_vwap_reclaim(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv_recent: pd.DataFrame = ctx["ohlcv_recent"]
    base_rates = ctx["base_rates"]

    mtf = _f(ind.get("mtf_alignment_score"), 0.0)
    if mtf < 2 or ohlcv_recent is None or len(ohlcv_recent) < 25:
        return None
    trusted = _trusted_base_rate(
        base_rates,
        "donchian_breakout_20",
        min_win_rate_pct=52.0,
    )
    if trusted is None:
        return None
    edge_pct, hist_win, n_ep = trusted

    avwap = _avwap_from_52w_high(ohlcv_recent)
    if avwap.empty or avwap.isna().all():
        return None

    closes = ohlcv_recent["close"].reset_index(drop=True)
    volumes = ohlcv_recent["volume"].reset_index(drop=True)
    avwap = avwap.reset_index(drop=True)
    today_close = _f(closes.iloc[-1])
    today_avwap = _f(avwap.iloc[-1])
    if not (np.isfinite(today_close) and np.isfinite(today_avwap)) or today_avwap <= 0:
        return None

    margin_pct = (today_close / today_avwap - 1.0) * 100.0
    atr_14 = _f(ind.get("atr_14"))
    atr_pct = (
        atr_14 / today_close * 100.0
        if np.isfinite(atr_14) and np.isfinite(today_close) and today_close > 0
        else float("nan")
    )
    min_margin_pct = max(0.5, min(1.5, atr_pct * 0.25)) if np.isfinite(atr_pct) else 0.75
    max_extension_pct = max(5.0, min(9.0, atr_pct * 3.0)) if np.isfinite(atr_pct) else 7.0
    if margin_pct < min_margin_pct or margin_pct > max_extension_pct:
        return None

    margin_series = ((closes - avwap) / avwap * 100.0).replace([np.inf, -np.inf], np.nan)
    above = (margin_series > 0.0).fillna(False).to_numpy()

    if not above[-1]:
        return None

    # Count consecutive trailing days held above (including today).
    days_held = 0
    for held in reversed(above.tolist()):
        if held:
            days_held += 1
        else:
            break
    if days_held < 2 or days_held > AVWAP_MAX_RECLAIM_AGE_DAYS:
        return None

    reclaim_idx = len(above) - days_held
    prior_margin = _f(margin_series.iloc[reclaim_idx - 1]) if reclaim_idx > 0 else float("nan")
    if reclaim_idx <= 0 or not np.isfinite(prior_margin) or prior_margin > 0.0:
        return None

    confirm_margin_pct = min(0.35, min_margin_pct * 0.6)
    confirmed_above = (margin_series.tail(2) >= confirm_margin_pct).fillna(False).all()
    if not bool(confirmed_above):
        return None

    prior_vol = volumes.iloc[-22:-2]
    recent_vol = volumes.iloc[-2:]
    avg_prior_vol = float(prior_vol.mean()) if len(prior_vol) else float("nan")
    recent_avg_vol = float(recent_vol.mean()) if len(recent_vol) else float("nan")
    if not (np.isfinite(avg_prior_vol) and avg_prior_vol > 0 and np.isfinite(recent_avg_vol)):
        return None
    volume_ratio = recent_avg_vol / avg_prior_vol
    cmf_20 = _f(ind.get("cmf_20"))
    if volume_ratio < 1.05 and not (np.isfinite(cmf_20) and cmf_20 > 0.05):
        return None

    ema_50 = _f(ind.get("ema_50"))
    if np.isfinite(ema_50) and ema_50 > 0 and today_close < ema_50:
        return None

    # Keep AVWAP reclaim as a confirmation setup, not a runaway momentum score.
    score = (
        32.0
        + min(days_held, 5.0) * 4.0
        + min(margin_pct, 4.0) * 5.0
        + min(max(volume_ratio - 1.0, 0.0), 1.0) * 12.0
        + max(hist_win - 50.0, 0.0) * 0.25
    )
    notes = (
        f"Recent AVWAP-from-52wH reclaim held {days_held} sessions, "
        f"margin {margin_pct:.1f}%, vol {volume_ratio:.1f}x, "
        f"hist proxy median {edge_pct:.1f}% / win {hist_win:.0f}%"
    )
    return SetupMatch(
        setup_name="anchored_vwap_reclaim",
        score=_cap_score(min(score, 72.0)),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 7 — Relative strength leader
# ---------------------------------------------------------------------------


def relative_strength_leader(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv_recent: pd.DataFrame = ctx["ohlcv_recent"]
    base_rates = ctx["base_rates"]

    rs_quartile = ind.get("rs_quartile")
    rs_percentile_value = ind.get("rs_percentile")  # optional, 0..1
    rs_21 = _f(ind.get("rs_vs_nifty_21d"))
    rs_63 = _f(ind.get("rs_vs_nifty_63d"))
    rs_sector_21 = _f(ind.get("rs_vs_sector_21d"))
    stage = _f(ind.get("weinstein_stage"), 0.0)
    momentum = ind.get("momentum_acceleration") or ""
    rsi = _f(ind.get("rsi_14"))
    adx = _f(ind.get("adx_14"))
    ema_21 = _f(ind.get("ema_21"))
    ema_50 = _f(ind.get("ema_50"))
    turnover_cr = _f(ctx.get("median_turnover_20d"))

    trusted = _trusted_base_rate(
        base_rates,
        "big_up_day",
        min_win_rate_pct=52.0,
    )
    if trusted is None:
        return None
    edge_pct, hist_win, n_ep = trusted

    if ohlcv_recent is None or len(ohlcv_recent) < 64 or "close" not in ohlcv_recent.columns:
        return None

    # Establish RS leadership: prefer same-date cross-sectional rank from the
    # classifier. A pure positive-RS fallback is intentionally not enough.
    is_leader = False
    rs_pct_for_score = float("nan")
    if "rs_quartile" in ind:
        try:
            is_leader = int(rs_quartile) == 1
        except (TypeError, ValueError, OverflowError):
            is_leader = False
        if is_leader:
            rp = _f(rs_percentile_value)
            rs_pct_for_score = min(max(rp, 0.75), 1.0) if np.isfinite(rp) else 0.875
    elif "rs_percentile" in ind:
        rp = _f(rs_percentile_value)
        if np.isfinite(rp) and rp >= 0.75:
            is_leader = True
            rs_pct_for_score = min(max(rp, 0.75), 1.0)

    closes = ohlcv_recent["close"].reset_index(drop=True)
    highs = (
        ohlcv_recent["high"].reset_index(drop=True)
        if "high" in ohlcv_recent.columns
        else closes
    )
    today_close = _f(closes.iloc[-1])
    abs_ret_21 = _series_pct_return(closes, 21)
    abs_ret_63 = _series_pct_return(closes, 63)
    abs_ret_5 = _series_pct_return(closes, 5)
    recent_high_20 = float(highs.tail(20).max()) if len(highs) >= 20 else float("nan")
    pct_from_20d_high = (
        (today_close / recent_high_20 - 1.0) * 100.0
        if np.isfinite(today_close) and np.isfinite(recent_high_20) and recent_high_20 > 0
        else float("nan")
    )
    pct_above_ema21 = (
        (today_close / ema_21 - 1.0) * 100.0
        if np.isfinite(today_close) and np.isfinite(ema_21) and ema_21 > 0
        else 0.0
    )
    pct_above_ema50 = (
        (today_close / ema_50 - 1.0) * 100.0
        if np.isfinite(today_close) and np.isfinite(ema_50) and ema_50 > 0
        else 0.0
    )
    sector_ok = not np.isfinite(rs_sector_21) or rs_sector_21 >= 0.0

    guards = [
        is_leader,
        int(stage) == 2,
        momentum == "accelerating",
        np.isfinite(turnover_cr) and turnover_cr >= RS_LEADER_MIN_TURNOVER_CR,
        np.isfinite(rs_21) and rs_21 > 0.0,
        np.isfinite(rs_63) and rs_63 > 0.0,
        sector_ok,
        np.isfinite(abs_ret_21) and abs_ret_21 > 0.0,
        np.isfinite(abs_ret_63) and abs_ret_63 > 0.0,
        np.isfinite(abs_ret_5) and abs_ret_5 > -4.0,
        np.isfinite(rsi) and 45.0 <= rsi <= 72.0,
        np.isfinite(adx) and adx >= 25.0,
        not (np.isfinite(ema_50) and ema_50 > 0 and today_close <= ema_50),
        pct_above_ema21 <= 15.0,
        pct_above_ema50 <= 28.0,
        np.isfinite(pct_from_20d_high) and pct_from_20d_high >= -6.0,
        abs_ret_21 <= 25.0,
        abs_ret_63 <= 70.0,
    ]
    if not all(guards):
        return None

    score = (
        45.0
        + max(rs_pct_for_score - 0.75, 0.0) * 80.0
        + min(rs_21, 10.0)
        + min(abs_ret_21, 15.0) * 0.6
        + min(max(adx - 25.0, 0.0), 20.0) * 0.4
        + min(turnover_cr, 50.0) / 50.0 * 5.0
    )
    notes = (
        f"RS leader top quartile, RS 21/63d {rs_21:.1f}/{rs_63:.1f}, "
        f"abs 21/63d {abs_ret_21:.1f}/{abs_ret_63:.1f}%, "
        f"turnover {turnover_cr:.1f}cr, ADX {adx:.0f}, "
        f"20d-high gap {pct_from_20d_high:.1f}%"
    )
    return SetupMatch(
        setup_name="relative_strength_leader",
        score=_cap_score(min(score, 85.0)),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 8 — Pure momentum leader
# ---------------------------------------------------------------------------


def momentum_leader(ctx: dict[str, Any]) -> SetupMatch | None:
    """Top-decile 63d return, ADX trend strength, and still above EMA21.

    This template is intentionally sparse. It answers a specific research
    question: does a plain momentum leader beat the more filtered
    ``relative_strength_leader`` template?
    """
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    base_rates = ctx["base_rates"]

    percentile = _f(ind.get("momentum_63d_percentile"))
    ret_63d = _f(ind.get("momentum_63d_return_pct"))
    adx = _f(ind.get("adx_14"))
    ema_21 = _f(ind.get("ema_21"))
    close = _f(ohlcv.get("close"))

    guards = [
        np.isfinite(percentile) and percentile >= MOMENTUM_LEADER_MIN_PERCENTILE,
        np.isfinite(ret_63d),
        np.isfinite(adx) and adx > MOMENTUM_LEADER_MIN_ADX,
        np.isfinite(close) and np.isfinite(ema_21) and ema_21 > 0 and close > ema_21,
    ]
    if not all(guards):
        return None

    pct_above_ema21 = (close / ema_21 - 1.0) * 100.0
    edge_pct, hist_win = _edge_and_win(base_rates, "big_up_day")
    n_ep = _n_episodes(base_rates, "big_up_day")
    score = (
        60.0
        + (percentile - MOMENTUM_LEADER_MIN_PERCENTILE) * 220.0
        + min(max(adx - MOMENTUM_LEADER_MIN_ADX, 0.0), 30.0) * 0.45
        + min(max(pct_above_ema21, 0.0), 20.0) * 0.25
    )
    notes = (
        f"Pure momentum leader: 63d return {ret_63d:.1f}% "
        f"(pctile {percentile:.0%}), ADX {adx:.0f}, "
        f"close {pct_above_ema21:.1f}% above EMA21"
    )
    return SetupMatch(
        setup_name="momentum_leader",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Template 9 — Mean reversion long
# ---------------------------------------------------------------------------


def mean_reversion_long(ctx: dict[str, Any]) -> SetupMatch | None:
    ind = ctx["today_indicators"]
    ohlcv = ctx["today_ohlcv"]
    base_rates = ctx["base_rates"]

    hurst = _f(ind.get("hurst_exponent"))
    if not (np.isfinite(hurst) and hurst < 0.45):
        return None

    rsi = _f(ind.get("rsi_14"))
    ema_200 = _f(ind.get("ema_200"))
    close = _f(ohlcv.get("close"))
    win_rate = _br_metric(
        base_rates,
        "rsi_below_20",
        "win_rate_pct",
        min_episodes=MIN_EPISODES_FOR_SETUP_ELIGIBILITY,
    )

    guards = [
        np.isfinite(rsi) and rsi < 25,
        np.isfinite(close) and np.isfinite(ema_200) and close > 0.85 * ema_200,
        win_rate > 65,
    ]
    if not all(guards):
        return None

    score = (win_rate / 100.0) * (30.0 - rsi) * 4.0
    edge_pct, hist_win = _edge_and_win(base_rates, "rsi_below_20")
    n_ep = _n_episodes(base_rates, "rsi_below_20")
    notes = (
        f"Mean-reverting regime (Hurst {hurst:.2f}), RSI {rsi:.0f}, "
        f"close > 0.85 x EMA200, hist win rate {win_rate:.0f}%"
    )
    return SetupMatch(
        setup_name="mean_reversion_long",
        score=_cap_score(score),
        historical_edge_pct=float(edge_pct),
        historical_win_rate_pct=float(hist_win),
        notes=notes,
        historical_n_episodes=n_ep,
    )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


SetupTemplate = Callable[[dict[str, Any]], "SetupMatch | None"]


ALL_SETUPS: tuple[SetupTemplate, ...] = (
    tight_coiled_spring,
    pullback_to_support_in_uptrend,
    fresh_breakout_with_volume,
    oversold_in_uptrend,
    fifty_two_week_high_breakout,
    anchored_vwap_reclaim,
    relative_strength_leader,
    momentum_leader,
    mean_reversion_long,
)


SETUP_NAMES: tuple[str, ...] = (
    "tight_coiled_spring",
    "pullback_to_support_in_uptrend",
    "fresh_breakout_with_volume",
    "oversold_in_uptrend",
    "52w_high_breakout",
    "anchored_vwap_reclaim",
    "relative_strength_leader",
    "momentum_leader",
    "mean_reversion_long",
)


# ---------------------------------------------------------------------------
# Public registry & catalog
# ---------------------------------------------------------------------------

#: Public mapping name -> setup template function. Consumed by the classifier
#: and the API setup catalog. Order matches ``ALL_SETUPS``.
SETUP_REGISTRY: dict[str, SetupTemplate] = {
    "tight_coiled_spring": tight_coiled_spring,
    "pullback_to_support_in_uptrend": pullback_to_support_in_uptrend,
    "fresh_breakout_with_volume": fresh_breakout_with_volume,
    "oversold_in_uptrend": oversold_in_uptrend,
    "52w_high_breakout": fifty_two_week_high_breakout,
    "anchored_vwap_reclaim": anchored_vwap_reclaim,
    "relative_strength_leader": relative_strength_leader,
    "momentum_leader": momentum_leader,
    "mean_reversion_long": mean_reversion_long,
}


#: Public catalog of every setup template — used by the API setup-catalog page.
#: ``relies_on`` lists the historical base-rate setup names a template uses
#: when scoring; ``bullish_or_bearish`` is one of {"bullish", "bearish"} —
#: mean_reversion_long is bullish (it's a long entry) but the regime filter
#: treats it specially in :mod:`app.ranking.score`.
SETUP_CATALOG: list[dict[str, Any]] = [
    {
        "name": "tight_coiled_spring",
        "description": (
            "Volatility-compressed near 52w highs (BB width <20th pctile, "
            "vol regime compressed, MTF aligned) — buy a fresh breakout."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["donchian_breakout_20"],
    },
    {
        "name": "pullback_to_support_in_uptrend",
        "description": (
            "Stage 2 leader pulling back to EMA21/EMA50 with RSI 35-55 and "
            "non-decelerating momentum — buy the dip."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["pullback_to_ema21_in_uptrend"],
    },
    {
        "name": "fresh_breakout_with_volume",
        "description": (
            "Today's high prints a 20-day high on >1.5x average volume, RSI "
            "below 80, MTF aligned — momentum continuation."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["donchian_breakout_20"],
    },
    {
        "name": "oversold_in_uptrend",
        "description": (
            "Stage 2 trend, close above EMA50, RSI < 35 — counter-trend "
            "long entry within an established uptrend."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["rsi_below_20", "pullback_to_ema21_in_uptrend"],
    },
    {
        "name": "52w_high_breakout",
        "description": (
            "Today's high prints a fresh 52-week high on >1.3x volume with "
            "RSI < 85 — long-term momentum ignition."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["donchian_breakout_55"],
    },
    {
        "name": "anchored_vwap_reclaim",
        "description": (
            "Recent AVWAP-from-52w-high reclaim with meaningful margin, "
            "volume/flow confirmation, and non-stale hold — supply absorbed."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["donchian_breakout_20"],
    },
    {
        "name": "relative_strength_leader",
        "description": (
            "Top-quartile RS with positive absolute/relative momentum, "
            "liquidity, Stage 2 trend, and no overextended cliff risk."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["big_up_day"],
    },
    {
        "name": "momentum_leader",
        "description": (
            "Pure momentum leader: top 10% by 63-trading-day return, "
            "ADX > 25, and close remains above EMA21."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["big_up_day"],
    },
    {
        "name": "mean_reversion_long",
        "description": (
            "Mean-reverting regime (Hurst < 0.45), RSI < 25, still above "
            "0.85 x EMA200 — bounce trade."
        ),
        "bullish_or_bearish": "bullish",
        "relies_on": ["rsi_below_20"],
    },
]
