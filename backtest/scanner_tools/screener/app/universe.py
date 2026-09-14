"""Universe loader: Nifty constituents, benchmark, sector → sectoral index map."""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from app.config import BENCHMARK_TICKER as _CFG_BENCHMARK
from app.config import CONSTITUENTS_JSON

if TYPE_CHECKING:
    import duckdb

logger = logging.getLogger(__name__)


# Re-export so callers can `from app.universe import BENCHMARK_TICKER` per the
# interface contract documented in the project spec.
BENCHMARK_TICKER: str = _CFG_BENCHMARK


class Constituent(TypedDict):
    ticker: str
    name: str
    sector: str
    industry: str
    sector_index: str


class PITMembership(TypedDict):
    security_id: str
    symbol: str
    ticker: str
    isin: str | None
    entry_date: date | None
    exit_date: date | None
    exit_reason: str | None
    company: str | None


PIT_SURVIVORSHIP_WARNING: str = (
    "Historical selection must use a point-in-time membership date. The bundled "
    "current JSON universe is convenient for today's UI, but using it to select "
    "past constituents introduces survivorship bias."
)

_NSE_PREFIX_RE = re.compile(r"^NSE[:\s-]*", re.IGNORECASE)
_YFINANCE_NSE_SUFFIX_RE = re.compile(r"\.NS$", re.IGNORECASE)


def normalize_nse_symbol(value: object) -> str:
    """Return the canonical NSE cash-market symbol without provider suffixes."""
    symbol = str(value or "").strip().upper()
    symbol = _NSE_PREFIX_RE.sub("", symbol)
    symbol = _YFINANCE_NSE_SUFFIX_RE.sub("", symbol)
    symbol = re.sub(r"\s+", "", symbol)
    return symbol


def yfinance_ticker_for_symbol(symbol: object) -> str:
    """Convert an NSE symbol to the yfinance ticker convention used in OHLCV."""
    normalized = normalize_nse_symbol(symbol)
    if not normalized:
        return ""
    if normalized.startswith("^"):
        return normalized
    return f"{normalized}.NS"


def _coerce_as_of(value: date | str | None) -> date:
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _table_columns(con: duckdb.DuckDBPyConnection, table_name: str) -> set[str]:
    rows = con.execute(f"PRAGMA table_info('{table_name}')").fetchall()
    return {str(row[1]) for row in rows}


def _active_membership_sql(columns: set[str]) -> str:
    symbol_expr = "COALESCE(NULLIF(normalized_symbol, ''), symbol)"
    if "normalized_symbol" not in columns:
        symbol_expr = "symbol"

    ticker_expr = f"{symbol_expr} || '.NS'"
    if "ticker" in columns:
        ticker_expr = f"COALESCE(NULLIF(ticker, ''), {ticker_expr})"

    security_expr = f"COALESCE(NULLIF(isin, ''), {symbol_expr})"
    if "security_id" in columns:
        security_expr = f"COALESCE(NULLIF(security_id, ''), {security_expr})"

    return f"""
        SELECT
            {security_expr} AS security_id,
            {symbol_expr} AS symbol,
            {ticker_expr} AS ticker,
            NULLIF(isin, '') AS isin,
            entry_date,
            exit_date,
            NULLIF(exit_reason, '') AS exit_reason,
            NULLIF(company, '') AS company
        FROM nifty500_membership
        WHERE (entry_date IS NULL OR entry_date <= ?)
          AND (exit_date IS NULL OR exit_date > ?)
        ORDER BY symbol
    """


def get_active_membership(
    as_of: date | str | None = None,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
    db_path: Path | None = None,
) -> list[PITMembership]:
    """Return Nifty 500 members active on ``as_of`` using PIT intervals.

    This helper treats intervals as ``[entry_date, exit_date)``. That convention
    prevents a stock removed at a review close from being selected on the first
    non-member date. Using today's JSON universe for historical selections is a
    survivorship-bias trap; prefer this helper for replay/backtest code.
    """
    from app.db import get_connection, table_exists  # late import keeps JSON loading DB-free

    as_of_date = _coerce_as_of(as_of)
    own_connection = con is None
    active_con = con or get_connection(db_path)
    try:
        if not table_exists(active_con, "nifty500_membership"):
            logger.warning("nifty500_membership table is missing; returning empty PIT universe")
            return []
        columns = _table_columns(active_con, "nifty500_membership")
        rows = active_con.execute(
            _active_membership_sql(columns), [as_of_date, as_of_date]
        ).fetchall()
    finally:
        if own_connection:
            active_con.close()

    members: list[PITMembership] = []
    for security_id, symbol, ticker, isin, entry, exit_, exit_reason, company in rows:
        normalized_symbol = normalize_nse_symbol(symbol)
        members.append(
            PITMembership(
                security_id=str(security_id),
                symbol=normalized_symbol,
                ticker=str(ticker or yfinance_ticker_for_symbol(normalized_symbol)),
                isin=isin,
                entry_date=entry,
                exit_date=exit_,
                exit_reason=exit_reason,
                company=company,
            )
        )
    return members


def get_active_symbols(
    as_of: date | str | None = None,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
    db_path: Path | None = None,
    as_tickers: bool = True,
) -> list[str]:
    """Return active PIT symbols as yfinance tickers or raw NSE symbols."""
    key = "ticker" if as_tickers else "symbol"
    return [row[key] for row in get_active_membership(as_of, con=con, db_path=db_path)]


# ---------------------------------------------------------------------------
# Sector → sectoral index map (NSE) — used as a fallback when a JSON entry
# omits an explicit ``sector_index`` field.
# ---------------------------------------------------------------------------
# Verified against yfinance on 2026-04-27 — broken Yahoo tickers replaced
# with working alternatives. ^CNXBANK and ^CNXFIN return zero rows; use
# ^NSEBANK and NIFTY_FIN_SERVICE.NS instead.
_SECTOR_INDEX_MAP: dict[str, str] = {
    "Banks": "^NSEBANK",
    "Banking": "^NSEBANK",
    "IT": "^CNXIT",
    "Information Technology": "^CNXIT",
    "Auto": "^CNXAUTO",
    "Automobile": "^CNXAUTO",
    "Pharma": "^CNXPHARMA",
    "Pharmaceuticals": "^CNXPHARMA",
    "Healthcare": "^CNXPHARMA",
    "FMCG": "^CNXFMCG",
    "Consumer Goods": "^CNXFMCG",
    "Metals": "^CNXMETAL",
    "Metal": "^CNXMETAL",
    "Energy": "^CNXENERGY",
    "Oil & Gas": "^CNXENERGY",
    "Financial Services": "NIFTY_FIN_SERVICE.NS",
    "Realty": "^CNXREALTY",
    "Media": "^CNXMEDIA",
    "Telecom": "^CNXMEDIA",
}

_SECTOR_FALLBACK: str = "^NSEI"

# Sectors with no working yfinance index ticker — silently fall back to
# ^NSEI when one of these sectors is requested via :func:`sector_index_for`.
_BROKEN_SECTOR_INDICES: frozenset[str] = frozenset()


def probe_sector_indices(period: str = "5d") -> dict[str, str]:
    """Probe every distinct ticker in the sector map and return the working
    subset. Sectors whose mapped ticker returns zero bars are dropped — the
    caller should treat those as ``^NSEI``.

    Network-bound; intended for one-shot maintenance use, not hot paths.
    """
    try:
        import yfinance as yf
    except ImportError:
        logger.error("yfinance not installed; cannot probe sector indices")
        return dict(_SECTOR_INDEX_MAP)

    working: dict[str, str] = {}
    seen: dict[str, bool] = {}
    for sector, ticker in _SECTOR_INDEX_MAP.items():
        if ticker not in seen:
            try:
                df = yf.Ticker(ticker).history(period=period)
                seen[ticker] = len(df) > 0
            except Exception as exc:
                logger.warning(f"probe[{ticker}]: {exc}")
                seen[ticker] = False
        if seen[ticker]:
            working[sector] = ticker
        else:
            logger.warning(
                f"sector index {ticker!r} for sector {sector!r} returned 0 bars; "
                f"will fall back to {_SECTOR_FALLBACK}"
            )
    return working


@lru_cache(maxsize=1)
def load_universe() -> list[Constituent]:
    """Load the Nifty universe from the bundled JSON file.

    Returns:
        A list of dicts with keys ``ticker``, ``name``, ``sector``, ``industry``,
        ``sector_index``. ``sector_index`` is resolved either from the JSON entry
        directly, or via :func:`sector_index_for` as a fallback.
    """
    if not CONSTITUENTS_JSON.exists():
        logger.error(f"Constituents JSON not found at {CONSTITUENTS_JSON}")
        return []
    try:
        with CONSTITUENTS_JSON.open("r", encoding="utf-8") as f:
            raw: list[dict[str, str]] = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.error(f"Failed to load constituents JSON: {exc}")
        return []

    universe: list[Constituent] = []
    for entry in raw:
        try:
            sector = entry["sector"]
            sector_index = entry.get("sector_index") or sector_index_for(sector)
            universe.append(
                Constituent(
                    ticker=entry["ticker"],
                    name=entry["name"],
                    sector=sector,
                    industry=entry["industry"],
                    sector_index=sector_index,
                )
            )
        except KeyError as exc:
            logger.warning(f"Constituent entry missing key {exc}: {entry}")
    return universe


def get_universe() -> list[Constituent]:
    """Backward-compatible alias for :func:`load_universe`."""
    return load_universe()


def get_benchmark() -> str:
    """Return the benchmark ticker (Nifty 50)."""
    return BENCHMARK_TICKER


def sector_to_index_map() -> dict[str, str]:
    """Return a copy of the sector → sectoral index ticker map.

    Unknown sectors fall back to the ``^NSEI`` benchmark when looked up via
    :func:`sector_index_for`.
    """
    return dict(_SECTOR_INDEX_MAP)


def sector_index_for(sector: str) -> str:
    """Resolve a sector name to a sectoral index ticker, falling back to ^NSEI."""
    return _SECTOR_INDEX_MAP.get(sector, _SECTOR_FALLBACK)
