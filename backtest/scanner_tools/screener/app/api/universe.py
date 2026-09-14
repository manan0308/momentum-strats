"""GET /api/universe — list constituents with a ``has_data`` freshness flag."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends

from app.api._deps import get_db, table_exists
from app.api.models import UniverseRow

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api", tags=["universe"])

_FRESHNESS_DAYS = 7


@router.get("/universe", response_model=list[UniverseRow])
def list_universe(
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
) -> list[UniverseRow]:
    """Return universe rows annotated with whether their data is fresh (<=7 days)."""
    from app.universe import get_universe  # late import

    constituents = get_universe()

    # Build {ticker: last_date} from ticker_state if present.
    last_dates: dict[str, date] = {}
    if table_exists(con, "ticker_state"):
        cur = con.execute("SELECT ticker, last_date FROM ticker_state")
        for ticker, last_date in cur.fetchall():
            if last_date is not None:
                last_dates[ticker] = last_date

    threshold = date.today() - timedelta(days=_FRESHNESS_DAYS)

    out: list[UniverseRow] = []
    for entry in constituents:
        last = last_dates.get(entry["ticker"])
        has_data = bool(last is not None and last >= threshold)
        out.append(
            UniverseRow(
                ticker=entry["ticker"],
                name=entry.get("name"),
                sector=entry.get("sector"),
                industry=entry.get("industry"),
                has_data=has_data,
            )
        )
    return out
