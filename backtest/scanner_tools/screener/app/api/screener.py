"""GET /api/screener/today — list today's setup matches with filters."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api._deps import fetch_columns, get_db, rows_to_dicts, table_columns, table_exists
from app.api.models import ScreenerTodayResponse, SetupMatchResponse

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api", tags=["screener"])


def _universe_lookup() -> dict[str, dict[str, str | None]]:
    """Build {ticker: {name, sector, industry}} from the in-process universe."""
    from app.universe import get_universe  # late import

    out: dict[str, dict[str, str | None]] = {}
    for entry in get_universe():
        out[entry["ticker"]] = {
            "name": entry.get("name"),
            "sector": entry.get("sector"),
            "industry": entry.get("industry"),
        }
    return out


def _split_filter_values(raw: list[str] | str | None) -> list[str]:
    """Normalize repeated and comma-separated query filter values."""
    if raw is None:
        return []
    values = [raw] if isinstance(raw, str) else raw
    out: list[str] = []
    for value in values:
        out.extend(part.strip() for part in value.split(",") if part.strip())
    return out


def _setup_match_optional_selects(columns: set[str]) -> str:
    """SELECT fragments for optional columns added after the first schema cut."""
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


def _matching_universe_tickers(
    universe: dict[str, dict[str, str | None]],
    *,
    sectors: list[str],
    search_text: str | None,
) -> set[str] | None:
    """Return a ticker allow-list for universe-backed filters, or ``None`` for all."""
    allowed: set[str] | None = None

    if sectors:
        sector_norms = {sector.lower() for sector in sectors}
        sector_tickers = {
            ticker
            for ticker, meta in universe.items()
            if isinstance(meta.get("sector"), str)
            and meta["sector"].strip().lower() in sector_norms
        }
        allowed = sector_tickers

    if search_text:
        needle = search_text.strip().lower()
        if needle:
            search_tickers = {
                ticker
                for ticker, meta in universe.items()
                if needle in ticker.lower()
                or needle in (meta.get("name") or "").lower()
                or needle in (meta.get("sector") or "").lower()
                or needle in (meta.get("industry") or "").lower()
            }
            allowed = search_tickers if allowed is None else allowed & search_tickers

    return allowed


@router.get("/screener/today", response_model=ScreenerTodayResponse)
def screener_today(
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
    setup_name: Annotated[list[str] | None, Query()] = None,
    min_score: Annotated[float, Query()] = 0.0,
    sector: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=2000)] = 200,
) -> ScreenerTodayResponse:
    """Return today's top setup matches, joined with metadata + last close.

    Falls back to ``{as_of_date: null, matches: []}`` when there are no rows.
    """
    if not math.isfinite(float(min_score)):
        raise HTTPException(status_code=422, detail="min_score must be a finite number")

    if not table_exists(con, "setup_matches"):
        return ScreenerTodayResponse(as_of_date=None, matches=[])

    as_of_row = con.execute("SELECT MAX(as_of_date) FROM setup_matches").fetchone()
    as_of_date = as_of_row[0] if as_of_row else None
    if as_of_date is None:
        return ScreenerTodayResponse(as_of_date=None, matches=[])

    universe = _universe_lookup()

    # Sector/search live in the JSON universe, so resolve them to an allow-list
    # and apply it in SQL before LIMIT.
    sector_values = _split_filter_values(sector)
    search_text = search if search is not None else q
    universe_tickers = _matching_universe_tickers(
        universe,
        sectors=sector_values,
        search_text=search_text,
    )
    if universe_tickers is not None and not universe_tickers:
        return ScreenerTodayResponse(as_of_date=as_of_date, matches=[])

    # Build the parameterized query. We fetch latest close + 1d pct change
    # via two correlated lateral subqueries for compactness.
    where: list[str] = ["sm.as_of_date = ?", "sm.score >= ?"]
    params: list[object] = [as_of_date, float(min_score)]

    setup_names = _split_filter_values(setup_name)
    if setup_names:
        placeholders = ",".join(["?"] * len(setup_names))
        where.append(f"sm.setup_name IN ({placeholders})")
        params.extend(setup_names)

    if universe_tickers is not None:
        placeholders = ",".join(["?"] * len(universe_tickers))
        where.append(f"sm.ticker IN ({placeholders})")
        params.extend(sorted(universe_tickers))

    optional_selects = _setup_match_optional_selects(table_columns(con, "setup_matches"))

    sql = f"""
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
        WHERE {' AND '.join(where)}
        ORDER BY sm.score DESC, sm.historical_edge_pct DESC NULLS LAST
        LIMIT ?
    """
    params.append(int(limit))

    cur = con.execute(sql, params)
    cols = fetch_columns(cur)
    rows = rows_to_dicts(cur.fetchall(), cols)

    matches: list[SetupMatchResponse] = []
    for r in rows:
        ticker = r["ticker"]
        meta = universe.get(ticker, {})
        # Defensive: also enforce the universe-backed filters in Python in case
        # the SQL IN-list was over-broad.
        if universe_tickers is not None and ticker not in universe_tickers:
            continue
        last_close = r.get("last_close")
        prev_close = r.get("prev_close")
        pct_change_1d: float | None = None
        if last_close is not None and prev_close not in (None, 0):
            pct_change_1d = (float(last_close) - float(prev_close)) / float(prev_close) * 100.0

        matches.append(
            SetupMatchResponse(
                as_of_date=r.get("as_of_date"),
                ticker=ticker,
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

    return ScreenerTodayResponse(as_of_date=as_of_date, matches=matches)
