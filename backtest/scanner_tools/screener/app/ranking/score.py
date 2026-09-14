"""Composite ranking score for setup matches.

Final score formula
-------------------
    final = setup_score
            x historical_edge_factor
            x liquidity_filter
            x regime_filter

Each factor is exposed as a public helper so the API can render them as
explainability tags next to a candidate.

historical_edge_factor
    ``median_return_pct * win_rate_pct / 100``, clamped to ``[0.5, 2.0]``.
    If either historical field is missing/non-finite, or the historical
    episode count is missing/too small, the factor falls back to ``0.7``
    (a soft penalty matching the spec).

The final composite score is clamped to ``[0.0, 100.0]`` so callers can
sort cards and the user sees scores in a familiar 0-100 range rather
than runaway values when stacked multipliers compound.

liquidity_filter (20d median turnover, INR crore)
    ``>= 10cr -> 1.0``,
    ``3cr - 10cr -> 0.5``,
    ``<3cr -> 0`` (excluded — return ``0`` so the caller drops the row).

regime_filter
    * Bullish setup with ``nifty_above_200dma`` -> ``1.0``
    * ``mean_reversion_long`` and **not** ``nifty_above_200dma`` -> ``1.0``
      (mean reversion works in chop)
    * Bearish setup (``is_bullish == False``) -> ``0.7``
    * Anything else -> ``0.7``
"""

from __future__ import annotations

import math
from typing import Any

from app.signals.setups import SetupMatch

# ---------------------------------------------------------------------------
# Setup classification (kept for the API setup-catalog fallback)
# ---------------------------------------------------------------------------


BULLISH_SETUPS: frozenset[str] = frozenset(
    {
        "tight_coiled_spring",
        "pullback_to_support_in_uptrend",
        "fresh_breakout_with_volume",
        "oversold_in_uptrend",
        "52w_high_breakout",
        "anchored_vwap_reclaim",
        "relative_strength_leader",
        "momentum_leader",
        # mean_reversion_long is a long entry => bullish-classified, even
        # though the regime filter treats it specially.
        "mean_reversion_long",
    }
)


SETUP_DESCRIPTIONS: dict[str, str] = {
    "tight_coiled_spring": (
        "Volatility-compressed, near 52w highs, ready to break out — buy the breakout."
    ),
    "pullback_to_support_in_uptrend": (
        "Stage 2 leader pulling back to EMA21/EMA50 with constructive RSI — buy the dip."
    ),
    "fresh_breakout_with_volume": (
        "20-day Donchian breakout confirmed by >1.5x volume — momentum continuation entry."
    ),
    "oversold_in_uptrend": (
        "Deep RSI dip while trend remains intact (above EMA50, Stage 2) — counter-trend buy."
    ),
    "52w_high_breakout": (
        "New 52-week high on expanding volume — long-term momentum ignition."
    ),
    "anchored_vwap_reclaim": (
        "Recent AVWAP-from-52w-high reclaim with margin, confirmation, and quality."
    ),
    "relative_strength_leader": (
        "Top-quartile liquid leader with positive absolute and relative momentum."
    ),
    "momentum_leader": (
        "Pure top-decile 63d momentum leader with ADX > 25 and price above EMA21."
    ),
    "mean_reversion_long": (
        "Mean-reverting regime (Hurst < 0.45), RSI < 25, still above 0.85xEMA200 — bounce trade."
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_finite(value: Any) -> bool:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f)


def _is_bullish(match: Any) -> bool:
    """Resolve bullishness from either a ``SetupMatch`` or a flat dict."""
    if isinstance(match, SetupMatch):
        return bool(match.is_bullish)
    if isinstance(match, dict):
        if "is_bullish" in match and match["is_bullish"] is not None:
            return bool(match["is_bullish"])
        return match.get("setup_name") in BULLISH_SETUPS
    return True


def _setup_name(match: Any) -> str:
    if isinstance(match, SetupMatch):
        return match.setup_name
    if isinstance(match, dict):
        return str(match.get("setup_name", ""))
    return ""


def _setup_score(match: Any) -> float:
    if isinstance(match, SetupMatch):
        return float(match.score)
    if isinstance(match, dict):
        return float(match.get("score", 0.0) or 0.0)
    return 0.0


def _hist_edge_pct(match: Any) -> float | None:
    if isinstance(match, SetupMatch):
        v = match.historical_edge_pct
    elif isinstance(match, dict):
        v = match.get("historical_edge_pct")
    else:
        v = None
    return float(v) if _is_finite(v) else None


def _hist_win_rate_pct(match: Any) -> float | None:
    if isinstance(match, SetupMatch):
        v = match.historical_win_rate_pct
    elif isinstance(match, dict):
        v = match.get("historical_win_rate_pct")
    else:
        v = None
    return float(v) if _is_finite(v) else None


# ---------------------------------------------------------------------------
# Public filter helpers (also exposed via the ranking package __init__)
# ---------------------------------------------------------------------------


#: Below this many historical episodes we don't trust the win rate enough
#: to let it amplify the composite score; a low-confidence base rate gets
#: the same soft-penalty (0.7) we apply when the base rate is missing.
MIN_EPISODES_FOR_CONFIDENCE: int = 10


def _episode_count(value: Any) -> int | None:
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return count if count >= 0 else None


def historical_edge_factor(
    historical_edge_pct: float | None,
    historical_win_rate_pct: float | None,
    n_episodes: int | None = None,
) -> float:
    """``median_return * win_rate / 100``, clamped to ``[0.5, 2.0]``.

    Returns ``0.7`` (soft penalty) when:
      * either historical input is missing or non-finite, OR
      * ``n_episodes`` is missing or below ``MIN_EPISODES_FOR_CONFIDENCE`` —
        a small-sample or unknown base rate is too noisy to act on, so we
        de-rate it the same way as a missing base rate.
    """
    if not (_is_finite(historical_edge_pct) and _is_finite(historical_win_rate_pct)):
        return 0.7
    count = _episode_count(n_episodes)
    if count is None or count < MIN_EPISODES_FOR_CONFIDENCE:
        return 0.7
    raw = float(historical_edge_pct) * float(historical_win_rate_pct) / 100.0
    return max(0.5, min(2.0, raw))


def liquidity_filter(median_turnover_20d_inr: float) -> float:
    """Map 20d median turnover (in INR, NOT crore) to a multiplier.

    Returns ``0`` (i.e. exclude) when below 3 crore. The caller should
    treat a return of ``0`` as a hard reject — that's why the composite
    score multiplies through.
    """
    try:
        inr = float(median_turnover_20d_inr)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(inr):
        return 0.0
    cr = 1_00_00_000.0  # 1 crore = 1e7 INR
    if inr >= 10 * cr:
        return 1.0
    if inr >= 3 * cr:
        return 0.5
    return 0.0


def regime_filter(match: Any, regime_state: dict[str, Any]) -> float:
    """Regime-aware multiplier; see module docstring for the truth table."""
    nifty_up = bool(regime_state.get("nifty_above_200dma", True))
    name = _setup_name(match)
    bullish = _is_bullish(match)

    if name == "mean_reversion_long" and not nifty_up:
        return 1.0
    if bullish and nifty_up:
        return 1.0
    if not bullish:
        return 0.7
    return 0.7


# ---------------------------------------------------------------------------
# Public composite score
# ---------------------------------------------------------------------------


def compute_composite_score(
    setup_score: float | dict[str, Any] | SetupMatch,
    historical_edge: dict[str, Any] | None = None,
    ticker_metadata: dict[str, Any] | None = None,
    regime_state: dict[str, Any] | None = None,
) -> float:
    """Compute the final composite score for a setup match.

    Two calling conventions are supported so the function fits both the
    spec interface contract and the existing nightly-job code:

    Spec form (positional)
        ``compute_composite_score(setup_score, historical_edge, ticker_metadata, regime_state)``
        where ``setup_score`` is a float, ``historical_edge`` is a dict
        with keys ``historical_edge_pct`` / ``historical_win_rate_pct``
        (and optionally ``setup_name`` / ``is_bullish``), ``ticker_metadata``
        is a dict with ``median_turnover_20d_inr`` (or
        ``median_turnover_20d_cr``), and ``regime_state`` is a dict with
        ``nifty_above_200dma``.

    Match form
        ``compute_composite_score(match)`` where ``match`` is a
        :class:`SetupMatch` or its ``to_dict()``. ``ticker_metadata`` and
        ``regime_state`` should still be provided.

    Stocks failing liquidity get ``0.0`` (so callers can simply drop them).
    """
    ticker_metadata = ticker_metadata or {}
    regime_state = regime_state or {"nifty_above_200dma": True}

    n_ep: int | None = None
    if isinstance(setup_score, SetupMatch | dict):
        match: Any = setup_score
        score = _setup_score(match)
        edge_pct = _hist_edge_pct(match)
        win_rate_pct = _hist_win_rate_pct(match)
        if isinstance(match, SetupMatch):
            n_ep = match.historical_n_episodes
        elif isinstance(match, dict):
            n_ep = match.get("historical_n_episodes")
    else:
        score = float(setup_score)
        edge_dict = historical_edge or {}
        edge_pct_raw = edge_dict.get("historical_edge_pct", edge_dict.get("median_return_pct"))
        win_raw = edge_dict.get("historical_win_rate_pct", edge_dict.get("win_rate_pct"))
        edge_pct = float(edge_pct_raw) if _is_finite(edge_pct_raw) else None
        win_rate_pct = float(win_raw) if _is_finite(win_raw) else None
        n_ep = edge_dict.get("n_episodes", edge_dict.get("historical_n_episodes"))
        # Synthesize a stand-in match so the regime filter sees setup_name/is_bullish.
        match = {
            "setup_name": edge_dict.get("setup_name", ""),
            "is_bullish": edge_dict.get("is_bullish", True),
        }

    edge_factor = historical_edge_factor(edge_pct, win_rate_pct, n_episodes=n_ep)

    # ticker_metadata.median_turnover_20d_inr is canonical; we also accept
    # the crore-scaled key our classifier already produces.
    if "median_turnover_20d_inr" in ticker_metadata:
        liq = liquidity_filter(float(ticker_metadata["median_turnover_20d_inr"]))
    elif "median_turnover_20d_cr" in ticker_metadata:
        cr_value = float(ticker_metadata["median_turnover_20d_cr"])
        liq = liquidity_filter(cr_value * 1_00_00_000.0)
    else:
        # No liquidity info -> treat as illiquid (caller should provide it).
        liq = 0.0

    if liq <= 0.0:
        return 0.0

    regime = regime_filter(match, regime_state)
    raw = float(score * edge_factor * liq * regime)
    return max(0.0, min(100.0, raw))


# ---------------------------------------------------------------------------
# Backward-compat wrapper used by classifier.run_today
# ---------------------------------------------------------------------------


def composite_score(
    setup_match: SetupMatch,
    ticker_meta: dict[str, Any],
    nifty_above_200dma: bool,
    median_turnover_20d_cr: float,
) -> float | None:
    """Legacy entry point used by :mod:`app.signals.classifier`.

    Returns ``None`` when the stock fails the liquidity filter (so the
    caller can ``continue``); otherwise the composite score float.
    """
    inr_turnover = float(median_turnover_20d_cr) * 1_00_00_000.0
    liq = liquidity_filter(inr_turnover)
    if liq <= 0.0:
        return None
    edge_factor = historical_edge_factor(
        setup_match.historical_edge_pct,
        setup_match.historical_win_rate_pct,
        n_episodes=getattr(setup_match, "historical_n_episodes", None),
    )
    regime = regime_filter(
        setup_match,
        {"nifty_above_200dma": nifty_above_200dma},
    )
    raw = float(setup_match.score * edge_factor * liq * regime)
    return max(0.0, min(100.0, raw))
