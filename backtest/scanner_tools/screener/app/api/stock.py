"""GET /api/stock/{ticker}/full and /api/stock/{ticker}/ohlcv."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api._deps import fetch_columns, get_db, rows_to_dicts, table_columns, table_exists
from app.api.models import (
    AvwapInfo,
    BaseRateRow,
    IndicatorHistoryRow,
    IndicatorRow,
    OhlcvBar,
    OhlcvResponse,
    PullbackProfile,
    SetupMatchResponse,
    StockFull,
    StockMeta,
    Tier1,
    Tier2,
    Tier3,
    VolumeHealthInfo,
    VolumeProfileInfo,
)

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api", tags=["stock"])


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _universe_meta(ticker: str) -> StockMeta | None:
    """Look up a single ticker's metadata in the in-process universe."""
    from app.universe import get_universe  # late import

    for entry in get_universe():
        if entry["ticker"] == ticker:
            return StockMeta(
                ticker=entry["ticker"],
                name=entry.get("name"),
                sector=entry.get("sector"),
                industry=entry.get("industry"),
            )
    return None


def _compute_pivots(high: float, low: float, close: float) -> dict[str, float]:
    """Classic floor-trader pivots from prior session H/L/C."""
    pivot = (high + low + close) / 3.0
    r1 = 2 * pivot - low
    s1 = 2 * pivot - high
    r2 = pivot + (high - low)
    s2 = pivot - (high - low)
    r3 = high + 2 * (pivot - low)
    s3 = low - 2 * (high - pivot)
    return {
        "P": round(pivot, 4),
        "R1": round(r1, 4),
        "R2": round(r2, 4),
        "R3": round(r3, 4),
        "S1": round(s1, 4),
        "S2": round(s2, 4),
        "S3": round(s3, 4),
    }


def _compute_fibs(bars: list[dict[str, Any]]) -> dict[str, float] | None:
    """Compute fib retracements + extensions on the dominant 90d swing.

    Dominant swing = (lowest low → highest high) over the supplied window if
    the high index is after the low index (uptrend swing); otherwise we use
    (highest high → lowest low) (downtrend swing).
    """
    if not bars or len(bars) < 5:
        return None

    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]

    hi_idx = max(range(len(highs)), key=highs.__getitem__)
    lo_idx = min(range(len(lows)), key=lows.__getitem__)
    hi = highs[hi_idx]
    lo = lows[lo_idx]
    if hi == lo:
        return None

    if hi_idx >= lo_idx:
        # uptrend — retracements pull DOWN from high; extensions push ABOVE high
        rng = hi - lo
        return {
            "swing_low": round(lo, 4),
            "swing_high": round(hi, 4),
            "ret_38_2": round(hi - 0.382 * rng, 4),
            "ret_50": round(hi - 0.5 * rng, 4),
            "ret_61_8": round(hi - 0.618 * rng, 4),
            "ext_127_2": round(lo + 1.272 * rng, 4),
            "ext_161_8": round(lo + 1.618 * rng, 4),
        }
    # downtrend swing — retracements pull UP from low
    rng = hi - lo
    return {
        "swing_low": round(lo, 4),
        "swing_high": round(hi, 4),
        "ret_38_2": round(lo + 0.382 * rng, 4),
        "ret_50": round(lo + 0.5 * rng, 4),
        "ret_61_8": round(lo + 0.618 * rng, 4),
        "ext_127_2": round(hi - 1.272 * rng, 4),
        "ext_161_8": round(hi - 1.618 * rng, 4),
    }


def _classify_volatility(
    atr_pctile: float | None,
    bb_pctile: float | None,
) -> str | None:
    """Compressed / elevated / expanding / normal."""
    if atr_pctile is None and bb_pctile is None:
        return None
    a = atr_pctile if atr_pctile is not None else 50.0
    b = bb_pctile if bb_pctile is not None else 50.0

    if a < 30 and b < 30:
        return "compressed"
    if a > 70:
        return "elevated"
    if a > b + 15:
        return "expanding"
    return "normal"


def _rs_quartile(
    con: "duckdb.DuckDBPyConnection",
    ticker: str,
    rs_value: float | None,
    as_of_date: Any,
) -> int | None:
    """Cross-sectional quartile rank (1 = top 25%) on the same date as ``rs_value``."""
    if rs_value is None or as_of_date is None:
        return None
    if not table_exists(con, "indicators"):
        return None
    try:
        ticker_row = con.execute(
            """
            SELECT rs_vs_nifty_63d
            FROM indicators
            WHERE ticker = ? AND date = ? AND rs_vs_nifty_63d IS NOT NULL
            """,
            [ticker, as_of_date],
        ).fetchone()
        if ticker_row is None:
            return None
        # Use only the same cross-sectional date as the ticker's indicator row.
        cnt_row = con.execute(
            """
            SELECT
                SUM(CASE WHEN rs_vs_nifty_63d IS NOT NULL THEN 1 ELSE 0 END) AS total,
                SUM(
                    CASE
                        WHEN rs_vs_nifty_63d IS NOT NULL AND rs_vs_nifty_63d > ?
                        THEN 1 ELSE 0
                    END
                ) AS rank_above
            FROM indicators
            WHERE date = ?
            """,
            [float(rs_value), as_of_date],
        ).fetchone()
    except Exception:  # noqa: BLE001
        return None
    if not cnt_row or not cnt_row[0]:
        return None
    total = int(cnt_row[0])
    rank_above = int(cnt_row[1] or 0)
    if total <= 0:
        return None
    # Rank from top: position 1..total, top = smallest rank_above + 1
    rank_from_top = rank_above + 1
    pct_from_top = rank_from_top / total
    if pct_from_top <= 0.25:
        return 1
    if pct_from_top <= 0.50:
        return 2
    if pct_from_top <= 0.75:
        return 3
    return 4


def _hurst_label(h: float | None) -> str | None:
    """Bucket the Hurst exponent into a human-readable regime label."""
    if h is None:
        return None
    if h < 0.45:
        return "mean-reverting"
    if h > 0.55:
        return "trending"
    return "random_walk"


def _augment_tier1(
    con: "duckdb.DuckDBPyConnection",
    ticker: str,
    as_of_date: Any,
    tier1: Tier1,
) -> Tier1:
    """Merge fields from ``compute_tier1_summary`` into the tier1 model.

    Falls back to the existing tier1 if the summary helper raises or marks the
    ticker as unavailable.
    """
    try:
        from app.indicators.pipeline import compute_tier1_summary  # late import
    except Exception:  # noqa: BLE001
        return tier1
    try:
        summary = compute_tier1_summary(con, ticker, as_of_date)
    except Exception:  # noqa: BLE001
        return tier1
    if not summary or not summary.get("available"):
        return tier1

    # Prefer richer values from the summary when available.
    update: dict[str, Any] = {}
    for key in (
        "mtf_alignment_score",
        "weekly_trend",
        "monthly_trend",
        "weinstein_stage",
        "rs_vs_nifty_21d",
        "rs_vs_nifty_63d",
        "rs_vs_sector_21d",
    ):
        val = summary.get(key)
        if val is not None:
            update[key] = val

    vp = summary.get("volume_profile") or {}
    if vp:
        update["volume_profile"] = VolumeProfileInfo(
            hvn_above=_maybe_float(vp.get("nearest_hvn_above")),
            hvn_below=_maybe_float(vp.get("nearest_hvn_below")),
            lvn_nearest=_maybe_float(vp.get("nearest_lvn")),
        )

    for src_key, dst_key in (
        ("avwap_52w_high", "avwap_52w_high"),
        ("avwap_52w_low", "avwap_52w_low"),
        ("avwap_90d", "avwap_90d"),
    ):
        payload = summary.get(src_key)
        if isinstance(payload, dict):
            update[dst_key] = AvwapInfo(
                value=_maybe_float(payload.get("value")),
                price_above=payload.get("price_above"),
                recent_reclaim=bool(payload.get("recent_reclaim"))
                if payload.get("recent_reclaim") is not None
                else None,
            )

    if not update:
        return tier1
    return tier1.model_copy(update=update)


def _augment_tier2(
    con: "duckdb.DuckDBPyConnection",
    ticker: str,
    as_of_date: Any,
    tier2: Tier2,
) -> Tier2:
    """Merge fields from ``compute_tier2_summary`` into the tier2 model."""
    try:
        from app.indicators.pipeline import compute_tier2_summary  # late import
    except Exception:  # noqa: BLE001
        return tier2
    try:
        summary = compute_tier2_summary(con, ticker, as_of_date)
    except Exception:  # noqa: BLE001
        return tier2
    if not summary or not summary.get("available"):
        return tier2

    update: dict[str, Any] = {}

    pivots = summary.get("pivots")
    if isinstance(pivots, dict) and pivots:
        # Pipeline returns lowercase keys (pivot/r1/...); the existing API
        # contract uses Title-cased keys (P/R1/...). Normalize.
        key_map = {
            "pivot": "P",
            "r1": "R1",
            "r2": "R2",
            "r3": "R3",
            "s1": "S1",
            "s2": "S2",
            "s3": "S3",
        }
        norm: dict[str, float] = {}
        for k, v in pivots.items():
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if fv != fv:  # NaN check
                continue
            norm[key_map.get(k, k)] = round(fv, 4)
        if norm:
            update["pivots_next"] = norm

    fibs = summary.get("fibonacci")
    if isinstance(fibs, dict):
        levels = fibs.get("levels") if isinstance(fibs.get("levels"), dict) else None
        if levels:
            flat: dict[str, float] = {}
            for k, v in levels.items():
                try:
                    fv = float(v)
                except (TypeError, ValueError):
                    continue
                if fv != fv:
                    continue
                flat[k] = round(fv, 4)
            if flat:
                update["fib_levels"] = flat

    tight = summary.get("tight_consolidation")
    if isinstance(tight, dict):
        if tight.get("is_tight") is not None:
            update["tight_consolidation"] = bool(tight.get("is_tight"))
        update["tight_consolidation_pct"] = _maybe_float(tight.get("tightness_pct"))

    bull = summary.get("bull_flag")
    if isinstance(bull, dict) and bull.get("detected") is not None:
        update["bull_flag"] = bool(bull.get("detected"))

    bear = summary.get("bear_flag")
    if isinstance(bear, dict) and bear.get("detected") is not None:
        update["bear_flag"] = bool(bear.get("detected"))

    cluster = summary.get("new_high_cluster")
    if isinstance(cluster, dict):
        cnt = cluster.get("count")
        if cnt is not None:
            try:
                update["new_high_cluster"] = int(cnt)
            except (TypeError, ValueError):
                pass

    if not update:
        return tier2
    return tier2.model_copy(update=update)


def _augment_tier3(
    con: "duckdb.DuckDBPyConnection",
    ticker: str,
    as_of_date: Any,
    tier3: Tier3,
) -> Tier3:
    """Merge fields from ``compute_tier3_summary`` into the tier3 model."""
    try:
        from app.indicators.pipeline import compute_tier3_summary  # late import
    except Exception:  # noqa: BLE001
        return tier3
    try:
        summary = compute_tier3_summary(con, ticker, as_of_date)
    except Exception:  # noqa: BLE001
        return tier3
    if not summary or not summary.get("available"):
        # Even if the summary is unavailable we can still derive a hurst label
        # from the inline tier3 hurst exponent.
        label = _hurst_label(tier3.hurst_exponent)
        return tier3.model_copy(update={"hurst_label": label}) if label else tier3

    update: dict[str, Any] = {}
    for key in (
        "atr_pct",
        "atr_percentile",
        "bb_width_pct",
        "bb_width_percentile",
        "volatility_regime",
        "momentum_acceleration",
        "hurst_exponent",
        "cmf_20",
        "volume_trend",
    ):
        val = summary.get(key)
        if val is not None:
            update[key] = val

    obv_last = summary.get("obv_last")
    if obv_last is not None:
        update["obv"] = _maybe_float(obv_last)

    h = summary.get("hurst_exponent")
    if h is None:
        h = tier3.hurst_exponent
    label = _hurst_label(h)
    if label is not None:
        update["hurst_label"] = label

    # Derive the OBV trend label from the summary's ``volume_trend`` field
    # (matches the existing labelling convention used by volume_health).
    update["volume_health"] = VolumeHealthInfo(
        obv=_maybe_float(obv_last),
        obv_trend=summary.get("volume_trend"),
        cmf_20=_maybe_float(summary.get("cmf_20")),
        volume_trend=summary.get("volume_trend"),
        volume_confirms_price=(
            bool(summary.get("volume_confirms_price"))
            if summary.get("volume_confirms_price") is not None
            else None
        ),
    )

    return tier3.model_copy(update=update)


def _maybe_float(v: Any) -> float | None:
    """Coerce ``v`` to ``float`` if possible; return ``None`` for NaN/None/garbage."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return f


def _setup_match_optional_selects(columns: set[str]) -> str:
    """SELECT fragments for optional setup-match metadata columns."""
    return ",\n".join(
        [
            (
                "sm.historical_n_episodes AS historical_n_episodes"
                if "historical_n_episodes" in columns
                else "CAST(NULL AS INTEGER) AS historical_n_episodes"
            ),
            (
                "sm.historical_provider AS historical_provider"
                if "historical_provider" in columns
                else "CAST(NULL AS VARCHAR) AS historical_provider"
            ),
            (
                "sm.provider_metadata AS provider_metadata"
                if "provider_metadata" in columns
                else "CAST(NULL AS VARCHAR) AS provider_metadata"
            ),
        ]
    )


def _build_decision_summary(
    meta: StockMeta,
    indicators: IndicatorRow,
    tier1: Tier1,
    tier3: Tier3,
    matched: list[SetupMatchResponse],
    base_rates: list[BaseRateRow],
) -> str:
    """Stitch the most relevant signals into a 3-4 sentence text blurb."""
    parts: list[str] = []

    # Opening line: stage + sector + RS context
    stage_label_map = {
        1: "Stage 1 (basing)",
        2: "Stage 2 (advancing)",
        3: "Stage 3 (topping)",
        4: "Stage 4 (declining)",
    }
    stage_label = stage_label_map.get(tier1.weinstein_stage or 0, "Trend uncertain")
    sector = meta.sector or "Unknown sector"
    rs_q_phrase = ""
    if tier1.rs_quartile == 1:
        rs_q_phrase = "RS top quartile vs Nifty"
    elif tier1.rs_quartile == 2:
        rs_q_phrase = "RS upper-mid quartile vs Nifty"
    elif tier1.rs_quartile == 3:
        rs_q_phrase = "RS lower-mid quartile vs Nifty"
    elif tier1.rs_quartile == 4:
        rs_q_phrase = "RS bottom quartile vs Nifty"

    rs63 = tier1.rs_vs_nifty_63d
    rs_num_phrase = f" ({rs63:+.1f}% over 63d)" if rs63 is not None else ""

    open_line = f"{stage_label} in {sector}"
    if rs_q_phrase:
        open_line += f", {rs_q_phrase}{rs_num_phrase}"
    parts.append(open_line + ".")

    # Trend & RSI line
    rsi = indicators.rsi_14
    pct_from_high = indicators.pct_from_52w_high
    if rsi is not None and pct_from_high is not None:
        parts.append(
            f"Trading {pct_from_high:+.1f}% from 52w high with RSI at {rsi:.0f}."
        )
    elif rsi is not None:
        parts.append(f"RSI at {rsi:.0f}.")

    # Setup base rate line
    if matched and base_rates:
        top = matched[0]
        # Pick the 21-day base rate for this setup, or any horizon if 21 missing.
        match = next(
            (br for br in base_rates if br.setup_name == top.setup_name and br.horizon_days == 21),
            None,
        )
        if match is None:
            match = next((br for br in base_rates if br.setup_name == top.setup_name), None)
        if match is not None:
            parts.append(
                f"Setup '{top.setup_name}' has historically returned a median "
                f"{match.median_return_pct:+.1f}% / {match.win_rate_pct:.0f}% win rate over "
                f"{match.horizon_days} days for this name (n={match.n_episodes})."
            )
        else:
            parts.append(
                f"Active setup: '{top.setup_name}' (score {top.score:.2f})."
            )

    # Volatility regime line
    if tier3.volatility_regime:
        regime = tier3.volatility_regime
        bb_pct = tier3.bb_width_percentile
        if bb_pct is not None:
            parts.append(f"Volatility {regime} (BB width {bb_pct:.0f}th pctile).")
        else:
            parts.append(f"Volatility {regime}.")

    return " ".join(parts) if parts else "No signals available."


# ---------------------------------------------------------------------------
# /api/stock/{ticker}/full
# ---------------------------------------------------------------------------


@router.get("/stock/{ticker}/full", response_model=StockFull)
def stock_full(
    ticker: str,
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
) -> StockFull:
    """Return the full dossier for a single ticker."""
    meta = _universe_meta(ticker)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Ticker {ticker} not in universe")

    # ---- 1) latest indicator row ----
    indicator_row: IndicatorRow
    if table_exists(con, "indicators"):
        cur = con.execute(
            "SELECT * FROM indicators WHERE ticker = ? ORDER BY date DESC LIMIT 1",
            [ticker],
        )
        cols = fetch_columns(cur)
        rows = rows_to_dicts(cur.fetchall(), cols)
    else:
        rows = []
    if not rows:
        # No indicator data — surface a 404 because the rest of the response
        # would be largely empty and clients should know.
        raise HTTPException(status_code=404, detail=f"No indicator data for {ticker}")
    ind = rows[0]
    # IndicatorRow tolerates a stray ``ticker`` key — but pydantic v2 strict mode
    # would reject extras. We strip it explicitly.
    ind.pop("ticker", None)
    indicator_row = IndicatorRow.model_validate(ind)

    # ---- 2) last 90 OHLCV bars (most-recent first → reverse to chronological) ----
    ohlcv_rows: list[dict[str, Any]] = []
    if table_exists(con, "ohlcv"):
        cur = con.execute(
            "SELECT date, open, high, low, close, adj_close, volume "
            "FROM ohlcv WHERE ticker = ? ORDER BY date DESC LIMIT 90",
            [ticker],
        )
        cols = fetch_columns(cur)
        ohlcv_rows = rows_to_dicts(cur.fetchall(), cols)
    ohlcv_rows.reverse()
    recent_ohlcv = [OhlcvBar.model_validate(r) for r in ohlcv_rows]

    # ---- 3) base rates ----
    base_rates: list[BaseRateRow] = []
    if table_exists(con, "base_rates"):
        cur = con.execute(
            "SELECT setup_name, horizon_days, n_episodes, mean_return_pct, "
            "median_return_pct, win_rate_pct, std_pct "
            "FROM base_rates WHERE ticker = ? "
            "ORDER BY setup_name, horizon_days",
            [ticker],
        )
        cols = fetch_columns(cur)
        for r in rows_to_dicts(cur.fetchall(), cols):
            base_rates.append(BaseRateRow.model_validate(r))

    # ---- 4) pullback profile ----
    pullback = PullbackProfile()
    if table_exists(con, "pullback_profile"):
        cur = con.execute(
            "SELECT n_pullbacks, median_pullback_pct, p25_pullback_pct, "
            "p75_pullback_pct, max_pullback_pct "
            "FROM pullback_profile WHERE ticker = ?",
            [ticker],
        )
        cols = fetch_columns(cur)
        pb_rows = rows_to_dicts(cur.fetchall(), cols)
        if pb_rows:
            pullback = PullbackProfile.model_validate(pb_rows[0])

    # ---- 5) matched setups for this ticker on the latest as_of_date ----
    matched_setups: list[SetupMatchResponse] = []
    setup_as_of_date = None
    if table_exists(con, "setup_matches"):
        as_of_row = con.execute(
            "SELECT MAX(as_of_date) FROM setup_matches",
        ).fetchone()
        setup_as_of_date = as_of_row[0] if as_of_row else None
        if setup_as_of_date is not None:
            optional_selects = _setup_match_optional_selects(table_columns(con, "setup_matches"))
            cur = con.execute(
                f"""
                SELECT
                    sm.as_of_date,
                    sm.setup_name,
                    sm.score,
                    sm.historical_edge_pct,
                    sm.historical_win_rate_pct,
                    {optional_selects},
                    sm.notes,
                    (SELECT close FROM ohlcv o
                     WHERE o.ticker = sm.ticker AND o.date <= sm.as_of_date
                     ORDER BY o.date DESC LIMIT 1) AS last_close,
                    (SELECT close FROM ohlcv o
                     WHERE o.ticker = sm.ticker AND o.date < sm.as_of_date
                     ORDER BY o.date DESC LIMIT 1) AS prev_close
                FROM setup_matches sm
                WHERE sm.ticker = ? AND sm.as_of_date = ?
                ORDER BY sm.score DESC
                """,
                [ticker, setup_as_of_date],
            )
            cols = fetch_columns(cur)

            for r in rows_to_dicts(cur.fetchall(), cols):
                last_close = r.get("last_close")
                prev_close = r.get("prev_close")
                pct_change_1d: float | None = None
                if last_close is not None and prev_close not in (None, 0):
                    pct_change_1d = (
                        (float(last_close) - float(prev_close)) / float(prev_close) * 100.0
                    )
                matched_setups.append(
                    SetupMatchResponse(
                        as_of_date=r.get("as_of_date"),
                        ticker=ticker,
                        name=meta.name,
                        sector=meta.sector,
                        industry=meta.industry,
                        setup_name=r["setup_name"],
                        score=float(r["score"]),
                        historical_edge_pct=(
                            float(r["historical_edge_pct"])
                            if r.get("historical_edge_pct") is not None
                            else None
                        ),
                        historical_win_rate_pct=(
                            float(r["historical_win_rate_pct"])
                            if r.get("historical_win_rate_pct") is not None
                            else None
                        ),
                        historical_n_episodes=(
                            int(r["historical_n_episodes"])
                            if r.get("historical_n_episodes") is not None
                            else None
                        ),
                        historical_provider=r.get("historical_provider"),
                        provider_metadata=r.get("provider_metadata"),
                        notes=r.get("notes"),
                        last_close=float(last_close) if last_close is not None else None,
                        pct_change_1d=pct_change_1d,
                    )
                )

    # ---- 6) tier 1 (with rs_quartile) ----
    tier1 = Tier1(
        mtf_alignment_score=indicator_row.mtf_alignment_score,
        weekly_trend=indicator_row.weekly_trend,
        monthly_trend=indicator_row.monthly_trend,
        weinstein_stage=indicator_row.weinstein_stage,
        rs_vs_nifty_21d=indicator_row.rs_vs_nifty_21d,
        rs_vs_nifty_63d=indicator_row.rs_vs_nifty_63d,
        rs_vs_sector_21d=indicator_row.rs_vs_sector_21d,
    )

    # ---- 7) tier 2 (pivots + fibs computed on the fly) ----
    pivots: dict[str, float] | None = None
    if recent_ohlcv:
        last = recent_ohlcv[-1]
        pivots = _compute_pivots(last.high, last.low, last.close)
    fib_levels = _compute_fibs(ohlcv_rows) if ohlcv_rows else None

    tier2 = Tier2(
        donchian_high_20=indicator_row.donchian_high_20,
        donchian_low_20=indicator_row.donchian_low_20,
        high_52w=indicator_row.high_52w,
        low_52w=indicator_row.low_52w,
        pct_from_52w_high=indicator_row.pct_from_52w_high,
        pivots_next=pivots,
        fib_levels=fib_levels,
    )

    # ---- 8) tier 3 ----
    vol_regime = _classify_volatility(
        indicator_row.atr_percentile,
        indicator_row.bb_width_percentile,
    )
    tier3 = Tier3(
        atr_pct=indicator_row.atr_pct,
        atr_percentile=indicator_row.atr_percentile,
        bb_width_pct=indicator_row.bb_width_pct,
        bb_width_percentile=indicator_row.bb_width_percentile,
        volatility_regime=vol_regime,
        momentum_acceleration=indicator_row.momentum_acceleration,
        hurst_exponent=indicator_row.hurst_exponent,
        obv=indicator_row.obv,
        cmf_20=indicator_row.cmf_20,
        volume_trend=indicator_row.volume_trend,
    )

    # ---- 8b) merge tier1/2/3 summaries from the indicators pipeline ----
    # The summary helpers expose richer fields (AVWAP, volume profile, pattern
    # flags, hurst label, volume health) than the per-bar indicators table.
    # Keep the inline fallbacks above so that responses stay populated when the
    # helpers raise.
    as_of_for_summary = indicator_row.date
    tier1 = _augment_tier1(con, ticker, as_of_for_summary, tier1)
    tier1 = tier1.model_copy(
        update={
            "rs_quartile": _rs_quartile(
                con,
                ticker,
                tier1.rs_vs_nifty_63d,
                as_of_for_summary,
            )
        }
    )
    tier2 = _augment_tier2(con, ticker, as_of_for_summary, tier2)
    tier3 = _augment_tier3(con, ticker, as_of_for_summary, tier3)

    # ---- 9) decision summary ----
    decision = _build_decision_summary(
        meta,
        indicator_row,
        tier1,
        tier3,
        matched_setups,
        base_rates,
    )

    return StockFull(
        metadata=meta,
        current_indicators=indicator_row,
        setup_as_of_date=setup_as_of_date,
        tier1=tier1,
        tier2=tier2,
        tier3=tier3,
        tier4_base_rates=base_rates,
        tier4_pullback_profile=pullback,
        recent_ohlcv=recent_ohlcv,
        matched_setups=matched_setups,
        decision_summary=decision,
    )


# ---------------------------------------------------------------------------
# /api/stock/{ticker}/ohlcv
# ---------------------------------------------------------------------------


@router.get("/stock/{ticker}/ohlcv", response_model=OhlcvResponse)
def stock_ohlcv(
    ticker: str,
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
    days: Annotated[int, Query(ge=1, le=10000)] = 730,
) -> OhlcvResponse:
    """Return the last ``days`` OHLCV bars for a ticker (chronological)."""
    if _universe_meta(ticker) is None:
        raise HTTPException(status_code=404, detail=f"Ticker {ticker} not in universe")

    if not table_exists(con, "ohlcv"):
        return OhlcvResponse(ticker=ticker, bars=[])

    cur = con.execute(
        "SELECT date, open, high, low, close, adj_close, volume "
        "FROM ohlcv WHERE ticker = ? ORDER BY date DESC LIMIT ?",
        [ticker, int(days)],
    )
    cols = fetch_columns(cur)
    rows = rows_to_dicts(cur.fetchall(), cols)
    rows.reverse()
    bars = [OhlcvBar.model_validate(r) for r in rows]
    return OhlcvResponse(ticker=ticker, bars=bars)


# ---------------------------------------------------------------------------
# /api/stock/{ticker}/indicators-history
# ---------------------------------------------------------------------------


_INDICATOR_HISTORY_COLUMNS: tuple[str, ...] = (
    "date",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_200",
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_hist",
    "atr_14",
    "bb_upper",
    "bb_mid",
    "bb_lower",
    "donchian_high_20",
    "donchian_low_20",
)


@router.get(
    "/stock/{ticker}/indicators-history",
    response_model=list[IndicatorHistoryRow],
)
def stock_indicators_history(
    ticker: str,
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
    days: Annotated[int, Query(ge=1, le=10000)] = 730,
) -> list[IndicatorHistoryRow]:
    """Return the last ``days`` per-bar indicator rows (chronological).

    Powers the chart overlays (EMA21/50/200, RSI, MACD, Bollinger, Donchian).
    """
    if _universe_meta(ticker) is None:
        raise HTTPException(status_code=404, detail=f"Ticker {ticker} not in universe")

    if not table_exists(con, "indicators"):
        return []

    cols_sql = ", ".join(_INDICATOR_HISTORY_COLUMNS)
    cur = con.execute(
        f"SELECT {cols_sql} FROM indicators "
        "WHERE ticker = ? ORDER BY date DESC LIMIT ?",
        [ticker, int(days)],
    )
    cols = fetch_columns(cur)
    rows = rows_to_dicts(cur.fetchall(), cols)
    rows.reverse()
    return [IndicatorHistoryRow.model_validate(r) for r in rows]
