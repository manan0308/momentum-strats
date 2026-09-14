"""Unit tests for individual setup templates.

Each test fabricates a minimal state dict (today's indicator row + recent
OHLCV + base rates) and asserts the template's pass/fail decision and
score behavior. No database is required — these run against the pure
template functions.

Run with:
    python -m pytest tests/test_setups.py -v
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.signals.setups import (
    SETUP_CATALOG,
    SETUP_REGISTRY,
    SetupMatch,
    anchored_vwap_reclaim,
    mean_reversion_long,
    momentum_leader,
    oversold_in_uptrend,
    relative_strength_leader,
    tight_coiled_spring,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _flat_ohlcv(n: int = 30, base: float = 100.0) -> pd.DataFrame:
    """Return ``n`` bars of essentially-flat price action (tight range)."""
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    rng = np.random.default_rng(42)
    # Tiny noise so high - low > 0 but well below ATR threshold.
    noise = rng.normal(0, 0.05, size=n)
    close = base + noise.cumsum() * 0.05
    high = close + 0.10
    low = close - 0.10
    open_ = close + rng.normal(0, 0.02, size=n)
    volume = np.full(n, 1_000_000.0)
    return pd.DataFrame(
        {"date": idx, "open": open_, "high": high, "low": low, "close": close, "volume": volume}
    )


def _avwap_reclaim_ohlcv(*, stale: bool = False, weak_volume: bool = False) -> pd.DataFrame:
    """History with a prior 52w high, a pullback below AVWAP, then reclaim."""
    n = 40
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.full(n, 96.0)
    close[:5] = 100.0
    close[5] = 120.0

    reclaim_start = 28 if stale else 36
    close[reclaim_start:] = np.linspace(98.5, 100.0, n - reclaim_start)

    high = close + 1.0
    low = close - 1.0
    high[5] = 125.0
    low[5] = 115.0
    volume = np.full(n, 1_000_000.0)
    if not weak_volume:
        volume[reclaim_start:] = np.linspace(1_400_000.0, 1_900_000.0, n - reclaim_start)
    return pd.DataFrame(
        {"date": idx, "open": close, "high": high, "low": low, "close": close, "volume": volume}
    )


def _rs_ohlcv(*, trend: str = "up") -> pd.DataFrame:
    """Return enough price history for absolute 21d/63d momentum checks."""
    n = 90
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.linspace(125.0, 100.0, n) if trend == "down" else np.linspace(100.0, 125.0, n)
    if trend == "cliff":
        close = np.linspace(100.0, 124.0, n)
        close[-3] = 135.0
        close[-2] = 126.0
        close[-1] = 124.0
    high = close + 1.0
    low = close - 1.0
    volume = np.full(n, 1_000_000.0)
    return pd.DataFrame(
        {"date": idx, "open": close, "high": high, "low": low, "close": close, "volume": volume}
    )


def _base_rates(
    setup_name: str,
    *,
    win_rate: float,
    median_return: float = 4.0,
    mean_return: float | None = None,
    n_episodes: int = 25,
    horizon: int = 21,
) -> dict[tuple[str, int], dict[str, Any]]:
    """One-row base-rates lookup table keyed by (setup_name, horizon)."""
    mean = median_return if mean_return is None else mean_return
    return {
        (setup_name, horizon): {
            "setup_name": setup_name,
            "horizon_days": horizon,
            "n_episodes": n_episodes,
            "mean_return_pct": mean,
            "median_return_pct": median_return,
            "win_rate_pct": win_rate,
            "std_pct": 5.0,
        }
    }


def _ctx(
    *,
    today_indicators: dict[str, Any],
    today_ohlcv: dict[str, Any] | None = None,
    ohlcv_recent: pd.DataFrame | None = None,
    base_rates: dict[tuple[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "ticker": "TEST",
        "today_indicators": today_indicators,
        "today_ohlcv": today_ohlcv or {},
        "yesterday_indicators": {},
        "ohlcv_recent": ohlcv_recent if ohlcv_recent is not None else _flat_ohlcv(),
        "indicators_recent": pd.DataFrame(),
        "base_rates": base_rates or {},
        "pullback_profile": {},
        "median_turnover_20d": 50.0,
        "nifty_above_200dma": True,
    }


def _avwap_indicators() -> dict[str, Any]:
    return {
        "mtf_alignment_score": 3,
        "atr_14": 2.0,
        "ema_50": 95.0,
        "cmf_20": 0.10,
    }


def _rs_indicators() -> dict[str, Any]:
    return {
        "rs_quartile": 1,
        "rs_percentile": 0.90,
        "rs_vs_nifty_21d": 4.0,
        "rs_vs_nifty_63d": 8.0,
        "rs_vs_sector_21d": 2.0,
        "weinstein_stage": 2,
        "momentum_acceleration": "accelerating",
        "rsi_14": 63.0,
        "adx_14": 32.0,
        "ema_21": 118.0,
        "ema_50": 110.0,
    }


# ---------------------------------------------------------------------------
# Registry / catalog sanity
# ---------------------------------------------------------------------------


def test_registry_has_nine_setups() -> None:
    assert len(SETUP_REGISTRY) == 9
    expected = {
        "tight_coiled_spring",
        "pullback_to_support_in_uptrend",
        "fresh_breakout_with_volume",
        "oversold_in_uptrend",
        "52w_high_breakout",
        "anchored_vwap_reclaim",
        "relative_strength_leader",
        "momentum_leader",
        "mean_reversion_long",
    }
    assert set(SETUP_REGISTRY.keys()) == expected
    # Every value must be callable.
    assert all(callable(fn) for fn in SETUP_REGISTRY.values())


def test_catalog_matches_registry() -> None:
    catalog_names = {entry["name"] for entry in SETUP_CATALOG}
    assert catalog_names == set(SETUP_REGISTRY.keys())
    for entry in SETUP_CATALOG:
        assert entry["bullish_or_bearish"] in {"bullish", "bearish"}
        assert isinstance(entry["relies_on"], list)
        assert entry["description"]


# ---------------------------------------------------------------------------
# 1. tight_coiled_spring
# ---------------------------------------------------------------------------


def test_tight_coiled_spring_matches_when_all_criteria_pass() -> None:
    today_ind = {
        "atr_14": 1.5,
        "bb_width_percentile": 12.0,
        "atr_percentile": 18.0,
        "pct_from_52w_high": -3.5,
        "mtf_alignment_score": 3,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        ohlcv_recent=_flat_ohlcv(30),
        base_rates=_base_rates("donchian_breakout_20", win_rate=68.0),
    )
    match = tight_coiled_spring(ctx)
    assert match is not None
    assert isinstance(match, SetupMatch)
    assert match.setup_name == "tight_coiled_spring"
    assert match.score > 0
    assert match.is_bullish is True
    # Notes mention BB width and historical win rate.
    assert "BB width" in match.notes
    assert "win rate" in match.notes.lower()


def test_tight_coiled_spring_skips_when_far_from_52w_high() -> None:
    # 12% from 52w high -> fails the <=5% guard.
    today_ind = {
        "atr_14": 1.5,
        "bb_width_percentile": 12.0,
        "atr_percentile": 18.0,
        "pct_from_52w_high": -12.0,
        "mtf_alignment_score": 3,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        ohlcv_recent=_flat_ohlcv(30),
        base_rates=_base_rates("donchian_breakout_20", win_rate=68.0),
    )
    assert tight_coiled_spring(ctx) is None


def test_tight_coiled_spring_skips_when_win_rate_below_threshold() -> None:
    today_ind = {
        "atr_14": 1.5,
        "bb_width_percentile": 12.0,
        "atr_percentile": 18.0,
        "pct_from_52w_high": -3.5,
        "mtf_alignment_score": 3,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        ohlcv_recent=_flat_ohlcv(30),
        base_rates=_base_rates("donchian_breakout_20", win_rate=42.0),
    )
    assert tight_coiled_spring(ctx) is None


def test_tight_coiled_spring_uses_median_edge_not_mean() -> None:
    today_ind = {
        "atr_14": 1.5,
        "bb_width_percentile": 12.0,
        "atr_percentile": 18.0,
        "pct_from_52w_high": -3.5,
        "mtf_alignment_score": 3,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        ohlcv_recent=_flat_ohlcv(30),
        base_rates=_base_rates(
            "donchian_breakout_20",
            win_rate=68.0,
            median_return=3.0,
            mean_return=99.0,
        ),
    )
    match = tight_coiled_spring(ctx)
    assert match is not None
    assert match.historical_edge_pct == 3.0


def test_tight_coiled_spring_skips_low_episode_base_rate() -> None:
    today_ind = {
        "atr_14": 1.5,
        "bb_width_percentile": 12.0,
        "atr_percentile": 18.0,
        "pct_from_52w_high": -3.5,
        "mtf_alignment_score": 3,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        ohlcv_recent=_flat_ohlcv(30),
        base_rates=_base_rates(
            "donchian_breakout_20",
            win_rate=95.0,
            n_episodes=3,
        ),
    )
    assert tight_coiled_spring(ctx) is None


# ---------------------------------------------------------------------------
# 4. oversold_in_uptrend
# ---------------------------------------------------------------------------


def test_oversold_in_uptrend_triggers_when_rsi_below_35_in_stage2() -> None:
    today_ind = {
        "weinstein_stage": 2,
        "rsi_14": 28.0,
        "ema_50": 95.0,
    }
    today_ohlcv = {"close": 100.0}
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv=today_ohlcv,
        base_rates={
            **_base_rates("rsi_below_20", win_rate=72.0),
            **_base_rates("pullback_to_ema21_in_uptrend", win_rate=64.0),
        },
    )
    match = oversold_in_uptrend(ctx)
    assert match is not None
    assert match.setup_name == "oversold_in_uptrend"
    assert match.score > 0


def test_oversold_in_uptrend_skips_when_not_stage2() -> None:
    today_ind = {
        "weinstein_stage": 4,  # downtrend / decline
        "rsi_14": 28.0,
        "ema_50": 95.0,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv={"close": 100.0},
        base_rates=_base_rates("rsi_below_20", win_rate=72.0),
    )
    assert oversold_in_uptrend(ctx) is None


def test_oversold_in_uptrend_skips_when_below_ema50() -> None:
    today_ind = {
        "weinstein_stage": 2,
        "rsi_14": 28.0,
        "ema_50": 105.0,  # above today's close -> fails close > ema_50
    }
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv={"close": 100.0},
        base_rates=_base_rates("rsi_below_20", win_rate=72.0),
    )
    assert oversold_in_uptrend(ctx) is None


# ---------------------------------------------------------------------------
# 6. anchored_vwap_reclaim
# ---------------------------------------------------------------------------


def test_anchored_vwap_reclaim_requires_recent_confirmed_reclaim() -> None:
    ctx = _ctx(
        today_indicators=_avwap_indicators(),
        ohlcv_recent=_avwap_reclaim_ohlcv(),
        base_rates=_base_rates("donchian_breakout_20", win_rate=62.0, median_return=3.0),
    )

    match = anchored_vwap_reclaim(ctx)

    assert match is not None
    assert match.setup_name == "anchored_vwap_reclaim"
    assert 0.0 < match.score <= 72.0
    assert match.historical_edge_pct == 3.0
    assert "margin" in match.notes


def test_anchored_vwap_reclaim_skips_stale_hold_above_avwap() -> None:
    ctx = _ctx(
        today_indicators=_avwap_indicators(),
        ohlcv_recent=_avwap_reclaim_ohlcv(stale=True),
        base_rates=_base_rates("donchian_breakout_20", win_rate=62.0, median_return=3.0),
    )

    assert anchored_vwap_reclaim(ctx) is None


def test_anchored_vwap_reclaim_skips_without_volume_or_flow_confirmation() -> None:
    indicators = _avwap_indicators()
    indicators["cmf_20"] = 0.0
    ctx = _ctx(
        today_indicators=indicators,
        ohlcv_recent=_avwap_reclaim_ohlcv(weak_volume=True),
        base_rates=_base_rates("donchian_breakout_20", win_rate=62.0, median_return=3.0),
    )

    assert anchored_vwap_reclaim(ctx) is None


def test_anchored_vwap_reclaim_uses_positive_median_edge_not_mean() -> None:
    ctx = _ctx(
        today_indicators=_avwap_indicators(),
        ohlcv_recent=_avwap_reclaim_ohlcv(),
        base_rates=_base_rates(
            "donchian_breakout_20",
            win_rate=80.0,
            median_return=-1.0,
            mean_return=99.0,
        ),
    )

    assert anchored_vwap_reclaim(ctx) is None


# ---------------------------------------------------------------------------
# 7. relative_strength_leader
# ---------------------------------------------------------------------------


def test_relative_strength_leader_requires_rank_momentum_and_liquidity() -> None:
    ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(),
        base_rates=_base_rates("big_up_day", win_rate=58.0, median_return=2.5),
    )

    match = relative_strength_leader(ctx)

    assert match is not None
    assert match.setup_name == "relative_strength_leader"
    assert 0.0 < match.score <= 85.0
    assert match.historical_n_episodes == 25
    assert "abs 21/63d" in match.notes


def test_relative_strength_leader_skips_rank_only_without_absolute_momentum() -> None:
    ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(trend="down"),
        base_rates=_base_rates("big_up_day", win_rate=58.0, median_return=2.5),
    )

    assert relative_strength_leader(ctx) is None


def test_relative_strength_leader_skips_low_liquidity() -> None:
    ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(),
        base_rates=_base_rates("big_up_day", win_rate=58.0, median_return=2.5),
    )
    ctx["median_turnover_20d"] = 5.0

    assert relative_strength_leader(ctx) is None


def test_relative_strength_leader_skips_cliff_risk_after_spike() -> None:
    ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(trend="cliff"),
        base_rates=_base_rates("big_up_day", win_rate=58.0, median_return=2.5),
    )

    assert relative_strength_leader(ctx) is None


def test_relative_strength_leader_skips_low_episode_or_negative_median_edge() -> None:
    low_n_ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(),
        base_rates=_base_rates(
            "big_up_day",
            win_rate=80.0,
            median_return=2.5,
            n_episodes=3,
        ),
    )
    bad_median_ctx = _ctx(
        today_indicators=_rs_indicators(),
        ohlcv_recent=_rs_ohlcv(),
        base_rates=_base_rates(
            "big_up_day",
            win_rate=80.0,
            median_return=-1.0,
            mean_return=99.0,
        ),
    )

    assert relative_strength_leader(low_n_ctx) is None
    assert relative_strength_leader(bad_median_ctx) is None


# ---------------------------------------------------------------------------
# 8. momentum_leader
# ---------------------------------------------------------------------------


def test_momentum_leader_matches_pure_momentum_criteria() -> None:
    ctx = _ctx(
        today_indicators={
            "momentum_63d_percentile": 0.94,
            "momentum_63d_return_pct": 42.0,
            "adx_14": 31.0,
            "ema_21": 115.0,
        },
        today_ohlcv={"close": 125.0},
        base_rates=_base_rates("big_up_day", win_rate=51.0, median_return=1.2),
    )

    match = momentum_leader(ctx)

    assert match is not None
    assert match.setup_name == "momentum_leader"
    assert 0.0 < match.score <= 100.0
    assert match.historical_edge_pct == 1.2
    assert match.historical_n_episodes == 25
    assert "Pure momentum leader" in match.notes


def test_momentum_leader_requires_top_decile_adx_and_ema21() -> None:
    base_ctx = _ctx(
        today_indicators={
            "momentum_63d_percentile": 0.91,
            "momentum_63d_return_pct": 30.0,
            "adx_14": 28.0,
            "ema_21": 100.0,
        },
        today_ohlcv={"close": 105.0},
    )

    assert momentum_leader(base_ctx) is not None

    weak_rank = {
        **base_ctx,
        "today_indicators": {**base_ctx["today_indicators"], "momentum_63d_percentile": 0.89},
    }
    weak_adx = {
        **base_ctx,
        "today_indicators": {**base_ctx["today_indicators"], "adx_14": 25.0},
    }
    below_ema21 = {**base_ctx, "today_ohlcv": {"close": 99.0}}

    assert momentum_leader(weak_rank) is None
    assert momentum_leader(weak_adx) is None
    assert momentum_leader(below_ema21) is None


# ---------------------------------------------------------------------------
# 9. mean_reversion_long
# ---------------------------------------------------------------------------


def test_mean_reversion_long_only_fires_when_hurst_below_0_45() -> None:
    today_ind = {
        "hurst_exponent": 0.40,
        "rsi_14": 22.0,
        "ema_200": 100.0,
    }
    today_ohlcv = {"close": 95.0}  # 0.95 * 100 > 0.85 * 100 = 85 -> passes
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv=today_ohlcv,
        base_rates=_base_rates("rsi_below_20", win_rate=70.0),
    )
    match = mean_reversion_long(ctx)
    assert match is not None
    assert match.setup_name == "mean_reversion_long"
    assert match.score > 0


def test_mean_reversion_long_does_not_fire_in_trending_regime() -> None:
    # Hurst 0.6 -> trending, not mean-reverting.
    today_ind = {
        "hurst_exponent": 0.60,
        "rsi_14": 22.0,
        "ema_200": 100.0,
    }
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv={"close": 95.0},
        base_rates=_base_rates("rsi_below_20", win_rate=70.0),
    )
    assert mean_reversion_long(ctx) is None


def test_mean_reversion_long_does_not_fire_when_far_below_ema200() -> None:
    today_ind = {
        "hurst_exponent": 0.40,
        "rsi_14": 22.0,
        "ema_200": 100.0,
    }
    # 70 < 0.85 * 100 = 85 -> fails the "still above 0.85 x EMA200" guard.
    ctx = _ctx(
        today_indicators=today_ind,
        today_ohlcv={"close": 70.0},
        base_rates=_base_rates("rsi_below_20", win_rate=70.0),
    )
    assert mean_reversion_long(ctx) is None
