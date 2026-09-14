"""yfinance pulls + DuckDB upsert + corporate-action detection."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import TypeVar

import duckdb
import pandas as pd

from app.config import (
    CORPORATE_ACTION_LOOKBACK_BARS,
    DEFAULT_LOOKBACK_DAYS,
    FETCH_CONCURRENCY,
    FULL_BACKFILL_PERIOD,
)
from app.data.providers import DailyDataProvider, default_provider

logger = logging.getLogger(__name__)

_REQUIRED_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "adj_close", "volume")
_OHLCV_METADATA_COLUMNS: tuple[str, ...] = (
    "provider",
    "fetched_at",
    "quality_status",
    "quality_notes",
)
_OHLVC_INSERT_COLUMNS: tuple[str, ...] = (
    "ticker",
    "date",
    *_REQUIRED_COLUMNS,
    *_OHLCV_METADATA_COLUMNS,
)
_PRICE_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "adj_close")
_FIELD_NAMES: frozenset[str] = frozenset(
    {"open", "high", "low", "close", "adj_close", "adjclose", "adj close", "volume"}
)
_CHECKSUM_ROWS: int = max(DEFAULT_LOOKBACK_DAYS, CORPORATE_ACTION_LOOKBACK_BARS + 1)

T = TypeVar("T")


@dataclass(frozen=True)
class OhlcvWriteResult:
    """Result of writing OHLCV rows."""

    rows_written: int
    changed_dates: tuple[date, ...]
    deleted_dates: tuple[date, ...] = ()

    @property
    def affected_dates(self) -> tuple[date, ...]:
        return tuple(sorted(set(self.changed_dates) | set(self.deleted_dates)))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _column_key(value: object) -> str:
    return str(value).strip().lower().replace(" ", "_")


def _ticker_key(value: object) -> str:
    return str(value).strip().lower()


def _multiindex_ticker_selection(
    columns: pd.MultiIndex, ticker: str
) -> tuple[int, object] | None:
    target = _ticker_key(ticker)
    for level in range(columns.nlevels):
        for raw_value in columns.get_level_values(level):
            if _ticker_key(raw_value) == target:
                return level, raw_value
    return None


def _multiindex_field_level(columns: pd.MultiIndex) -> int:
    best_level = 0
    best_score = -1
    for level in range(columns.nlevels):
        labels = {_column_key(v) for v in columns.get_level_values(level)}
        score = len(labels & {_column_key(v) for v in _FIELD_NAMES})
        if score > best_score:
            best_level = level
            best_score = score
    return best_level


def _normalize_yf_frame(raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Coerce a yfinance result into a tidy frame.

    Handles:
      * MultiIndex columns (when yfinance batches the request).
      * Single-index columns.
      * Various capitalizations / spaces.
    """
    if raw is None or raw.empty:
        return pd.DataFrame(columns=list(_REQUIRED_COLUMNS))

    df = raw.copy()

    # Flatten MultiIndex columns. yfinance can return either field-first
    # columns, e.g. ("Open", "RELIANCE.NS"), or ticker-first columns,
    # e.g. ("RELIANCE.NS", "Open").
    if isinstance(df.columns, pd.MultiIndex):
        selection = _multiindex_ticker_selection(df.columns, ticker)
        if selection is not None:
            level, label = selection
            try:
                df = df.xs(label, axis=1, level=level)
            except (KeyError, ValueError):
                df.columns = df.columns.get_level_values(_multiindex_field_level(df.columns))
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(_multiindex_field_level(df.columns))

    # Normalize column names: lower, strip, replace space with underscore.
    df.columns = [_column_key(c) for c in df.columns]

    # yfinance returns "adj_close" already underscored after our normalization;
    # but older versions may use "adjclose". Map both.
    rename_map: dict[str, str] = {}
    if "adjclose" in df.columns and "adj_close" not in df.columns:
        rename_map["adjclose"] = "adj_close"
    if rename_map:
        df = df.rename(columns=rename_map)

    # If auto_adjust=False was used, "close" is unadjusted and "adj_close" exists.
    # If "adj_close" missing, fall back to close.
    if "adj_close" not in df.columns and "close" in df.columns:
        df["adj_close"] = df["close"]

    # Keep only required columns and provider metadata that exist.
    keep = [c for c in _REQUIRED_COLUMNS if c in df.columns]
    metadata_keep = [c for c in _OHLCV_METADATA_COLUMNS if c in df.columns]
    df = df[[*keep, *metadata_keep]].copy()

    # Ensure all required columns are present.
    for c in _REQUIRED_COLUMNS:
        if c not in df.columns:
            df[c] = pd.NA

    # Drop fully-null rows.
    df = df.dropna(how="all")

    # Coerce dtypes.
    for c in ("open", "high", "low", "close", "adj_close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").astype("Int64")
    if "fetched_at" in df.columns:
        df["fetched_at"] = pd.to_datetime(df["fetched_at"], errors="coerce")

    # yfinance can occasionally include an in-progress / placeholder daily row
    # with null prices. Downstream validation is intentionally strict, so drop
    # incomplete price bars at the provider-normalization boundary.
    df = df.dropna(subset=["open", "high", "low", "close", "adj_close"])

    # Index → DatetimeIndex named "date" (timezone-naive, date-only resolution).
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index, errors="coerce")
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    df.index = df.index.normalize()
    df.index.name = "date"
    df = df[~df.index.isna()]
    df = df[~df.index.duplicated(keep="last")]
    df = df.sort_index()
    ordered_columns = [*_REQUIRED_COLUMNS, *[c for c in _OHLCV_METADATA_COLUMNS if c in df.columns]]
    df = df[ordered_columns]
    return df


def _retry(
    fn: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 1.0,
    label: str = "",
) -> T | None:
    """Invoke ``fn`` with exponential backoff (1s, 2s, 4s)."""
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # yfinance raises a wide variety of errors
            last_exc = exc
            delay = base_delay * (2**attempt)
            logger.warning(
                "%s attempt %d/%d failed: %s — retrying in %.1fs",
                label or "fetch",
                attempt + 1,
                attempts,
                exc,
                delay,
            )
            time.sleep(delay)
    logger.error("%s exhausted retries: %s", label or "fetch", last_exc)
    return None


# ---------------------------------------------------------------------------
# Public fetch API
# ---------------------------------------------------------------------------
def full_backfill(
    ticker: str,
    period: str = FULL_BACKFILL_PERIOD,
    *,
    provider: DailyDataProvider | None = None,
) -> pd.DataFrame:
    """Pull a long history (default 2y) for a ticker. Returns an empty frame on failure."""
    provider = provider or default_provider()

    def _do() -> pd.DataFrame:
        return provider.fetch_daily(ticker, period=period)

    raw = _retry(_do, label=f"full_backfill[{ticker}]")
    if raw is None:
        return pd.DataFrame(columns=list(_REQUIRED_COLUMNS))
    return _normalize_yf_frame(raw, ticker)


def incremental_update(
    ticker: str,
    lookback_days: int = 5,
    *,
    provider: DailyDataProvider | None = None,
) -> pd.DataFrame:
    """Pull the trailing window (default 5d) for a ticker."""
    provider = provider or default_provider()

    def _do() -> pd.DataFrame:
        return provider.fetch_daily(ticker, period=f"{lookback_days}d")

    raw = _retry(_do, label=f"incremental[{ticker}]")
    if raw is None:
        return pd.DataFrame(columns=list(_REQUIRED_COLUMNS))
    return _normalize_yf_frame(raw, ticker)


# ---------------------------------------------------------------------------
# DuckDB upsert helpers
# ---------------------------------------------------------------------------
def _as_date(value: object) -> date:
    return pd.Timestamp(value).date()


def _prepare_ohlcv_stage(ticker: str, df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()

    staged = df.copy()
    if not isinstance(staged.index, pd.DatetimeIndex):
        staged.index = pd.to_datetime(staged.index, errors="coerce")
    staged = staged[~staged.index.isna()]
    staged = staged[~staged.index.duplicated(keep="last")]
    staged = staged.sort_index()

    metadata_columns = [c for c in _OHLCV_METADATA_COLUMNS if c in staged.columns]
    staged = staged[[*_REQUIRED_COLUMNS, *metadata_columns]]
    staged.insert(0, "ticker", ticker)
    staged.insert(1, "date", staged.index.date)
    if "provider" not in staged.columns:
        staged["provider"] = "yfinance"
    if "fetched_at" not in staged.columns:
        staged["fetched_at"] = datetime.now(UTC).replace(tzinfo=None)
    if "quality_status" not in staged.columns:
        staged["quality_status"] = "ok"
    if "quality_notes" not in staged.columns:
        staged["quality_notes"] = None
    staged = staged.reset_index(drop=True)

    # Drop rows where critical fields are missing.
    staged = staged.dropna(subset=["close", "adj_close"])
    return staged


def _existing_ohlcv_rows(
    con: duckdb.DuckDBPyConnection, ticker: str, staged: pd.DataFrame
) -> dict[date, dict[str, object]]:
    if staged.empty:
        return {}
    con.register("staged_ohlcv_dates", staged[["date"]].drop_duplicates())
    try:
        existing = con.execute(
            """
            SELECT date, open, high, low, close, adj_close, volume
            FROM ohlcv
            WHERE ticker = ?
              AND date IN (SELECT date FROM staged_ohlcv_dates)
            """,
            [ticker],
        ).fetchall()
    finally:
        with suppress(duckdb.Error):
            con.unregister("staged_ohlcv_dates")
    if not existing:
        return {}
    rows: dict[date, dict[str, object]] = {}
    for record in existing:
        rows[_as_date(record[0])] = {
            "date": record[0],
            "open": record[1],
            "high": record[2],
            "low": record[3],
            "close": record[4],
            "adj_close": record[5],
            "volume": record[6],
        }
    return rows


def _all_existing_ohlcv_dates(con: duckdb.DuckDBPyConnection, ticker: str) -> set[date]:
    rows = con.execute("SELECT date FROM ohlcv WHERE ticker = ?", [ticker]).fetchall()
    return {_as_date(row[0]) for row in rows if row[0] is not None}


def _same_value(left: object, right: object, column: str) -> bool:
    left_na = pd.isna(left)
    right_na = pd.isna(right)
    if left_na and right_na:
        return True
    if left_na or right_na:
        return False
    if column in _PRICE_COLUMNS:
        return abs(float(left) - float(right)) <= 1e-9
    if column == "volume":
        return int(left) == int(right)
    return left == right


def _changed_dates_for_stage(
    con: duckdb.DuckDBPyConnection, ticker: str, staged: pd.DataFrame
) -> tuple[date, ...]:
    existing = _existing_ohlcv_rows(con, ticker, staged)
    changed: list[date] = []
    for record in staged.to_dict("records"):
        row_date = _as_date(record["date"])
        old = existing.get(row_date)
        if old is None:
            changed.append(row_date)
            continue
        if any(not _same_value(record[col], old[col], col) for col in _REQUIRED_COLUMNS):
            changed.append(row_date)
    return tuple(sorted(set(changed)))


def _ohlcv_insert_columns(con: duckdb.DuckDBPyConnection) -> tuple[str, ...]:
    rows = con.execute("PRAGMA table_info('ohlcv')").fetchall()
    table_columns = {str(row[1]) for row in rows}
    if set(_OHLCV_METADATA_COLUMNS).issubset(table_columns):
        return _OHLVC_INSERT_COLUMNS
    return ("ticker", "date", *_REQUIRED_COLUMNS)


def _upsert_staged_rows(con: duckdb.DuckDBPyConnection, staged: pd.DataFrame) -> None:
    insert_column_tuple = _ohlcv_insert_columns(con)
    update_columns = tuple(col for col in insert_column_tuple if col not in {"ticker", "date"})
    update_sql = ", ".join(f"{col} = EXCLUDED.{col}" for col in update_columns)
    insert_columns = ", ".join(insert_column_tuple)
    placeholders = ", ".join("?" for _ in insert_column_tuple)
    sql = f"""
        INSERT INTO ohlcv ({insert_columns})
        VALUES ({placeholders})
        ON CONFLICT (ticker, date) DO UPDATE SET {update_sql}
    """
    value_getters = {
        "ticker": lambda row: str(row["ticker"]),
        "date": lambda row: _as_date(row["date"]),
        "open": lambda row: float(row["open"]),
        "high": lambda row: float(row["high"]),
        "low": lambda row: float(row["low"]),
        "close": lambda row: float(row["close"]),
        "adj_close": lambda row: float(row["adj_close"]),
        "volume": lambda row: int(row["volume"]),
        "provider": lambda row: str(row.get("provider") or "yfinance"),
        "fetched_at": lambda row: row.get("fetched_at"),
        "quality_status": lambda row: str(row.get("quality_status") or "ok"),
        "quality_notes": lambda row: row.get("quality_notes"),
    }
    payload = [
        tuple(value_getters[column](row) for column in insert_column_tuple)
        for row in staged.to_dict("records")
    ]
    con.executemany(sql, payload)


def upsert_ohlcv_with_changes(
    con: duckdb.DuckDBPyConnection, ticker: str, df: pd.DataFrame
) -> OhlcvWriteResult:
    """Upsert OHLCV rows and report inserted/changed dates."""
    staged = _prepare_ohlcv_stage(ticker, df)
    if staged.empty:
        return OhlcvWriteResult(0, ())

    changed_dates = _changed_dates_for_stage(con, ticker, staged)
    con.execute("BEGIN TRANSACTION")
    try:
        _upsert_staged_rows(con, staged)
        con.execute("COMMIT")
    except duckdb.Error as exc:
        con.execute("ROLLBACK")
        logger.error("upsert_ohlcv failed for %s: %s", ticker, exc)
        raise

    return OhlcvWriteResult(int(len(staged)), changed_dates)


def replace_ohlcv(
    con: duckdb.DuckDBPyConnection, ticker: str, df: pd.DataFrame
) -> OhlcvWriteResult:
    """Atomically replace a ticker's OHLCV history after a validated full pull.

    Empty frames are a no-op so a failed full refresh cannot erase existing
    history.
    """
    staged = _prepare_ohlcv_stage(ticker, df)
    if staged.empty:
        return OhlcvWriteResult(0, ())

    existing_dates = _all_existing_ohlcv_dates(con, ticker)
    staged_dates = {_as_date(value) for value in staged["date"].tolist()}
    changed_dates = _changed_dates_for_stage(con, ticker, staged)
    deleted_dates = tuple(sorted(existing_dates - staged_dates))

    con.execute("BEGIN TRANSACTION")
    try:
        con.register("staged_ohlcv", staged)
        con.execute(
            """
            DELETE FROM ohlcv
            WHERE ticker = ?
              AND date NOT IN (SELECT date FROM staged_ohlcv)
            """,
            [ticker],
        )
        _upsert_staged_rows(con, staged)
        con.execute("COMMIT")
    except duckdb.Error as exc:
        con.execute("ROLLBACK")
        logger.error("replace_ohlcv failed for %s: %s", ticker, exc)
        raise
    finally:
        with suppress(duckdb.Error):
            con.unregister("staged_ohlcv")

    return OhlcvWriteResult(int(len(staged)), changed_dates, deleted_dates)


def upsert_ohlcv(con: duckdb.DuckDBPyConnection, ticker: str, df: pd.DataFrame) -> int:
    """Upsert OHLCV rows for a ticker into the ``ohlcv`` table.

    Strategy: detect changed dates before writing, then use DuckDB
    ``ON CONFLICT DO UPDATE`` so existing keys are updated without a
    delete/reinsert primary-key race.

    Returns:
        Number of rows written.
    """
    return upsert_ohlcv_with_changes(con, ticker, df).rows_written


def detect_corporate_action(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    fresh_df: pd.DataFrame,
    tolerance_pct: float = 0.1,
) -> bool:
    """Compare adj_close at T-30 between the fresh pull and the DB.

    Returns ``True`` if the absolute % difference exceeds ``tolerance_pct``.
    Returns ``False`` if there is insufficient data on either side (we cannot
    confirm an action — caller should treat as no signal).
    """
    if fresh_df is None or fresh_df.empty or len(fresh_df) < CORPORATE_ACTION_LOOKBACK_BARS + 1:
        # Incremental updates rarely cover 30 bars — defer to checksum table instead.
        return _detect_via_checksum(con, ticker, fresh_df, tolerance_pct)

    target_idx = -1 - CORPORATE_ACTION_LOOKBACK_BARS
    try:
        target_row = fresh_df.iloc[target_idx]
    except IndexError:
        return False

    target_date = pd.Timestamp(fresh_df.index[target_idx]).date()
    fresh_value = float(target_row["adj_close"])

    row = con.execute(
        "SELECT adj_close FROM ohlcv WHERE ticker = ? AND date = ?",
        [ticker, target_date],
    ).fetchone()
    if row is None or row[0] is None:
        return False

    db_value = float(row[0])
    if db_value == 0:
        return False
    diff_pct = abs(fresh_value - db_value) / abs(db_value) * 100.0
    if diff_pct > tolerance_pct:
        logger.info(
            "Corporate action suspected for %s on %s: db=%.4f fresh=%.4f diff=%.3f%%",
            ticker,
            target_date,
            db_value,
            fresh_value,
            diff_pct,
        )
        return True
    return False


def _detect_via_checksum(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    fresh_df: pd.DataFrame,
    tolerance_pct: float,
) -> bool:
    """Fallback: compare overlapping fresh bars against stored checksum rows."""
    if fresh_df is None or fresh_df.empty:
        return False
    rows = con.execute(
        "SELECT check_date, adj_close_value FROM adj_close_checksums WHERE ticker = ?",
        [ticker],
    ).fetchall()
    if not rows:
        return False
    fresh_by_date: dict[date, float] = {}
    for idx, row in fresh_df.iterrows():
        try:
            fresh_by_date[_as_date(idx)] = float(row["adj_close"])
        except (KeyError, TypeError, ValueError):
            continue
    for check_date, db_value in rows:
        if db_value is None or db_value == 0:
            continue
        fresh_value = fresh_by_date.get(_as_date(check_date))
        if fresh_value is None:
            continue
        diff_pct = abs(fresh_value - float(db_value)) / abs(float(db_value)) * 100.0
        if diff_pct > tolerance_pct:
            logger.info(
                "Corporate action via checksum for %s on %s: db=%.4f fresh=%.4f diff=%.3f%%",
                ticker,
                check_date,
                db_value,
                fresh_value,
                diff_pct,
            )
            return True
    return False


def update_checksum(con: duckdb.DuckDBPyConnection, ticker: str, df: pd.DataFrame) -> None:
    """Persist recent adj_close checksums for corporate-action detection.

    Storing a trailing window instead of a single T-30 bar lets 5d incremental
    pulls detect restated adjusted closes on overlapping recent dates.
    """
    if df is None or df.empty:
        return
    checksums_by_date: dict[date, float] = {}
    for idx, row in df.tail(_CHECKSUM_ROWS).iterrows():
        try:
            adj_close_value = float(row["adj_close"])
        except (KeyError, ValueError, TypeError):
            continue
        checksums_by_date[_as_date(idx)] = adj_close_value
    rows = [
        (ticker, check_date, adj_close_value)
        for check_date, adj_close_value in sorted(checksums_by_date.items())
    ]
    if not rows:
        return
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(
            "DELETE FROM adj_close_checksums WHERE ticker = ?",
            [ticker],
        )
        con.executemany(
            """
            INSERT INTO adj_close_checksums
                (ticker, check_date, adj_close_value)
            VALUES (?, ?, ?)
            """,
            rows,
        )
        con.execute("COMMIT")
    except duckdb.Error as exc:
        con.execute("ROLLBACK")
        logger.error("update_checksum failed for %s: %s", ticker, exc)
        raise


# ---------------------------------------------------------------------------
# Concurrency helper
# ---------------------------------------------------------------------------
def fetch_many(
    tickers: Iterable[str],
    fetch_fn: Callable[[str], pd.DataFrame],
    *,
    max_workers: int = FETCH_CONCURRENCY,
) -> dict[str, pd.DataFrame]:
    """Run ``fetch_fn`` for each ticker concurrently using a thread pool."""
    results: dict[str, pd.DataFrame] = {}
    tickers_list = list(tickers)
    if not tickers_list:
        return results
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_to_ticker = {pool.submit(fetch_fn, t): t for t in tickers_list}
        for fut in future_to_ticker:
            ticker = future_to_ticker[fut]
            try:
                results[ticker] = fut.result()
            except Exception as exc:
                logger.error("fetch_many[%s] failed: %s", ticker, exc)
                results[ticker] = pd.DataFrame(columns=list(_REQUIRED_COLUMNS))
    return results
