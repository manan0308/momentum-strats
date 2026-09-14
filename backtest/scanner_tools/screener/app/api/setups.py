"""GET /api/setups — catalog of setup definitions + today's top 5 per setup."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends

from app.api._deps import fetch_columns, get_db, rows_to_dicts, table_columns, table_exists
from app.api.models import SetupCatalogEntry, SetupMatchResponse

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api", tags=["setups"])


# Fallback catalog used when ``app.ranking.score.SETUP_DESCRIPTIONS`` is unavailable.
_FALLBACK_DESCRIPTIONS: dict[str, str] = {
    "stage2_breakout": "Weinstein Stage 2 breakout above resistance with volume confirmation.",
    "pullback_to_ema21": "Trend pullback to rising 21-EMA in a confirmed uptrend.",
    "bb_squeeze_release": "Bollinger Band width compresses to a low percentile then expands.",
    "donchian_55_breakout": "55-day Donchian channel high breakout (Turtle-style).",
    "rs_leader_pullback": (
        "Relative-strength leader (top quartile vs Nifty) pulling back to support."
    ),
    "macd_cross_uptrend": "MACD bullish crossover while above 200-day SMA and ADX rising.",
    "52w_high_consolidation": "Tight consolidation near a 52-week high with falling volatility.",
    "oversold_bounce_uptrend": (
        "RSI oversold bounce within an established uptrend (price > 200-EMA)."
    ),
}


def _load_descriptions() -> dict[str, str]:
    """Pull SETUP_DESCRIPTIONS from app.ranking.score if available; fall back otherwise."""
    try:
        from app.ranking.score import SETUP_DESCRIPTIONS  # type: ignore[attr-defined]

        if isinstance(SETUP_DESCRIPTIONS, dict) and SETUP_DESCRIPTIONS:
            return dict(SETUP_DESCRIPTIONS)
    except Exception:  # noqa: BLE001 — module may not yet exist
        pass
    return dict(_FALLBACK_DESCRIPTIONS)


def _load_catalog_metadata() -> dict[str, dict[str, object]]:
    """Pull bullish/bearish + relies_on metadata from ``app.signals.setups.SETUP_CATALOG``.

    Returns ``{name: {"description": str | None, "bullish_or_bearish": str | None,
    "relies_on": list[str]}}``. When the module isn't importable we return an
    empty dict so callers fall back to defaults.
    """
    try:
        from app.signals.setups import SETUP_CATALOG  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return {}

    out: dict[str, dict[str, object]] = {}
    if not isinstance(SETUP_CATALOG, list):
        return out
    for entry in SETUP_CATALOG:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if not isinstance(name, str):
            continue
        relies_on = entry.get("relies_on")
        out[name] = {
            "description": entry.get("description"),
            "bullish_or_bearish": entry.get("bullish_or_bearish"),
            "relies_on": list(relies_on) if isinstance(relies_on, list) else [],
        }
    return out


def _universe_lookup() -> dict[str, dict[str, str | None]]:
    from app.universe import get_universe  # late import

    out: dict[str, dict[str, str | None]] = {}
    for entry in get_universe():
        out[entry["ticker"]] = {
            "name": entry.get("name"),
            "sector": entry.get("sector"),
            "industry": entry.get("industry"),
        }
    return out


def _setup_match_optional_selects(columns: set[str]) -> str:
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


@router.get("/setups", response_model=list[SetupCatalogEntry])
def list_setups(
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
) -> list[SetupCatalogEntry]:
    """Return the setup catalog with today's top 5 matches per setup."""
    descriptions = _load_descriptions()
    catalog_meta = _load_catalog_metadata()
    # Catalog descriptions win over the SETUP_DESCRIPTIONS fallback when present.
    for name, meta in catalog_meta.items():
        desc = meta.get("description")
        if isinstance(desc, str) and desc:
            descriptions.setdefault(name, desc)

    # Discover any setup names present in setup_matches today that aren't in the
    # catalog so the UI never silently drops them.
    discovered: set[str] = set()
    as_of_date = None
    if table_exists(con, "setup_matches"):
        as_of_row = con.execute("SELECT MAX(as_of_date) FROM setup_matches").fetchone()
        as_of_date = as_of_row[0] if as_of_row else None
        if as_of_date is not None:
            cur = con.execute(
                "SELECT DISTINCT setup_name FROM setup_matches WHERE as_of_date = ?",
                [as_of_date],
            )
            discovered = {row[0] for row in cur.fetchall()}

    all_setup_names = sorted(
        set(descriptions.keys()) | discovered | set(catalog_meta.keys())
    )
    if not all_setup_names:
        return []

    universe = _universe_lookup()
    setup_match_columns = table_columns(con, "setup_matches")
    optional_selects = _setup_match_optional_selects(setup_match_columns)
    out: list[SetupCatalogEntry] = []

    for name in all_setup_names:
        top5: list[SetupMatchResponse] = []
        if as_of_date is not None and table_exists(con, "setup_matches"):
            cur = con.execute(
                f"""
                SELECT
                    sm.as_of_date,
                    sm.ticker,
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
                WHERE sm.setup_name = ? AND sm.as_of_date = ?
                ORDER BY sm.score DESC, sm.historical_edge_pct DESC NULLS LAST
                LIMIT 5
                """,
                [name, as_of_date],
            )
            cols = fetch_columns(cur)
            for r in rows_to_dicts(cur.fetchall(), cols):
                meta = universe.get(r["ticker"], {})
                last_close = r.get("last_close")
                prev_close = r.get("prev_close")
                pct_change_1d: float | None = None
                if last_close is not None and prev_close not in (None, 0):
                    pct_change_1d = (
                        (float(last_close) - float(prev_close)) / float(prev_close) * 100.0
                    )
                top5.append(
                    SetupMatchResponse(
                        as_of_date=r.get("as_of_date"),
                        ticker=r["ticker"],
                        name=meta.get("name"),
                        sector=meta.get("sector"),
                        industry=meta.get("industry"),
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

        meta_entry = catalog_meta.get(name, {})
        bullish_or_bearish = meta_entry.get("bullish_or_bearish")
        relies_on_raw = meta_entry.get("relies_on")
        relies_on: list[str] = (
            [str(x) for x in relies_on_raw] if isinstance(relies_on_raw, list) else []
        )
        out.append(
            SetupCatalogEntry(
                setup_name=name,
                description=descriptions.get(name, "No description available."),
                bullish_or_bearish=(
                    str(bullish_or_bearish)
                    if isinstance(bullish_or_bearish, str)
                    else "bullish"
                ),
                relies_on=relies_on,
                todays_top5=top5,
            )
        )

    return out
