"""Nightly incremental update orchestrator.

Run as: ``python -m app.jobs.nightly``
"""

from __future__ import annotations

import argparse
import logging
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime

import duckdb
import pandas as pd

from app.config import (
    BATCH_SIZE,
    CORPORATE_ACTION_TOLERANCE_PCT,
    DEFAULT_LOOKBACK_DAYS,
    FETCH_CONCURRENCY,
    IST,
    STALE_THRESHOLD_DAYS,
)
from app.data.fetcher import (
    detect_corporate_action,
    full_backfill,
    incremental_update,
    replace_ohlcv,
    update_checksum,
    upsert_ohlcv_with_changes,
)
from app.data.validator import clean_ohlcv, validate_ohlcv
from app.db import get_connection, init_schema
from app.universe import get_benchmark, get_universe

logger = logging.getLogger(__name__)


@dataclass
class TickerOutcome:
    ticker: str
    success: bool
    rows_written: int
    used_full_backfill: bool
    corporate_action: bool
    error: str | None = None
    changed_dates: tuple[date, ...] = ()
    deleted_dates: tuple[date, ...] = ()


@dataclass
class FetchOutcome:
    ticker: str
    df: pd.DataFrame | None
    used_full_backfill: bool
    error: str | None = None


# ---------------------------------------------------------------------------
# Per-ticker logic
# ---------------------------------------------------------------------------
def _read_ticker_state(con: duckdb.DuckDBPyConnection, ticker: str) -> tuple[date | None, bool]:
    row = con.execute(
        "SELECT last_date, needs_full_refresh FROM ticker_state WHERE ticker = ?",
        [ticker],
    ).fetchone()
    if row is None:
        return None, False
    last_date, needs_full = row
    return last_date, bool(needs_full)


def _write_ticker_state(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    df: pd.DataFrame,
    *,
    full_refresh: bool,
) -> None:
    if df is None or df.empty:
        return
    first_date = pd.Timestamp(df.index.min()).date()
    last_date = pd.Timestamp(df.index.max()).date()
    now = datetime.utcnow()

    existing = con.execute(
        "SELECT 1 FROM ticker_state WHERE ticker = ?", [ticker]
    ).fetchone()

    if existing is None:
        con.execute(
            """
            INSERT INTO ticker_state (
                ticker, first_date, last_date,
                last_full_refresh, last_incremental_update,
                needs_full_refresh
            ) VALUES (?, ?, ?, ?, ?, FALSE)
            """,
            [
                ticker,
                first_date,
                last_date,
                now if full_refresh else None,
                now if not full_refresh else None,
            ],
        )
    elif full_refresh:
        con.execute(
            """
            UPDATE ticker_state
            SET first_date = ?,
                last_date = ?,
                last_full_refresh = ?,
                needs_full_refresh = FALSE
            WHERE ticker = ?
            """,
            [first_date, last_date, now, ticker],
        )
    else:
        con.execute(
            """
            UPDATE ticker_state
            SET last_date = CASE
                    WHEN ? > COALESCE(last_date, DATE '1900-01-01') THEN ?
                    ELSE last_date
                END,
                last_incremental_update = ?
            WHERE ticker = ?
            """,
            [last_date, last_date, now, ticker],
        )


def _is_stale(last_date: date | None, today: date, threshold: int = STALE_THRESHOLD_DAYS) -> bool:
    if last_date is None:
        return True
    return (today - last_date).days > threshold


def _fetch_ticker_frame(
    ticker: str,
    *,
    force_full: bool,
    incremental_lookback: int = DEFAULT_LOOKBACK_DAYS,
) -> FetchOutcome:
    try:
        if force_full:
            return FetchOutcome(ticker, full_backfill(ticker), True)
        return FetchOutcome(
            ticker,
            incremental_update(ticker, lookback_days=incremental_lookback),
            False,
        )
    except Exception as exc:
        logger.exception("fetch[%s] crashed", ticker)
        return FetchOutcome(ticker, None, force_full, str(exc))


def _mark_needs_full_refresh(con: duckdb.DuckDBPyConnection, ticker: str) -> None:
    con.execute(
        """
        INSERT INTO ticker_state (ticker, needs_full_refresh)
        VALUES (?, TRUE)
        ON CONFLICT (ticker) DO UPDATE SET needs_full_refresh = TRUE
        """,
        [ticker],
    )


def _clear_indicator_dates(
    con: duckdb.DuckDBPyConnection, ticker: str, dates: Iterable[date]
) -> None:
    affected = sorted(set(dates))
    if not affected:
        return
    staged = pd.DataFrame({"date": affected})
    try:
        con.register("affected_indicator_dates", staged)
        con.execute(
            """
            DELETE FROM indicators
            WHERE ticker = ?
              AND date IN (SELECT date FROM affected_indicator_dates)
            """,
            [ticker],
        )
    finally:
        with suppress(duckdb.Error):
            con.unregister("affected_indicator_dates")


def _apply_fetch_outcome(
    con: duckdb.DuckDBPyConnection,
    fetched: FetchOutcome,
) -> TickerOutcome:
    """Validate, write, and record one fetched ticker using a serial DB connection."""
    ticker = fetched.ticker
    used_full = fetched.used_full_backfill
    corp_action = False
    try:
        if fetched.error:
            return TickerOutcome(ticker, False, 0, used_full, False, fetched.error)

        df = fetched.df
        if df is None or df.empty:
            return TickerOutcome(ticker, False, 0, used_full, False, "empty frame from fetcher")

        if not used_full and detect_corporate_action(
            con, ticker, df, tolerance_pct=CORPORATE_ACTION_TOLERANCE_PCT
        ):
            logger.info("Corporate action detected for %s; triggering full backfill", ticker)
            corp_action = True
            _mark_needs_full_refresh(con, ticker)
            df = full_backfill(ticker)
            used_full = True
            if df is None or df.empty:
                return TickerOutcome(
                    ticker,
                    False,
                    0,
                    used_full,
                    corp_action,
                    "empty frame from full refresh after corporate action",
                )

        ok, warns = validate_ohlcv(df, incremental=not used_full)
        for w in warns:
            logger.warning("validate[%s]: %s", ticker, w)
        if not ok:
            return TickerOutcome(
                ticker, False, 0, used_full, corp_action, f"validation failed: {warns}"
            )

        cleaned, clean_warns = clean_ohlcv(df)
        for w in clean_warns:
            logger.info("clean[%s]: %s", ticker, w)

        if used_full:
            write_result = replace_ohlcv(con, ticker, cleaned)
        else:
            write_result = upsert_ohlcv_with_changes(con, ticker, cleaned)
        _clear_indicator_dates(con, ticker, write_result.affected_dates)
        update_checksum(con, ticker, cleaned)
        _write_ticker_state(con, ticker, cleaned, full_refresh=used_full)
        return TickerOutcome(
            ticker,
            True,
            write_result.rows_written,
            used_full,
            corp_action,
            changed_dates=write_result.changed_dates,
            deleted_dates=write_result.deleted_dates,
        )
    except Exception as exc:
        logger.exception("apply[%s] crashed", ticker)
        return TickerOutcome(ticker, False, 0, used_full, corp_action, str(exc))


def process_ticker(
    db_path_str: str,
    ticker: str,
    *,
    today: date,
    incremental_lookback: int = DEFAULT_LOOKBACK_DAYS,
) -> TickerOutcome:
    """Process a single ticker using one DB connection."""
    con = duckdb.connect(db_path_str)
    try:
        last_date, needs_full = _read_ticker_state(con, ticker)
        force_full = needs_full or _is_stale(last_date, today)
        fetched = _fetch_ticker_frame(
            ticker,
            force_full=force_full,
            incremental_lookback=incremental_lookback,
        )
        return _apply_fetch_outcome(con, fetched)
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def _process_benchmark(db_path_str: str, today: date) -> TickerOutcome:
    return process_ticker(db_path_str, get_benchmark(), today=today)


def _fetch_batch(
    plans: list[tuple[str, bool]],
    *,
    incremental_lookback: int,
    max_workers: int,
) -> list[FetchOutcome]:
    if max_workers <= 1:
        return [
            _fetch_ticker_frame(
                ticker,
                force_full=force_full,
                incremental_lookback=incremental_lookback,
            )
            for ticker, force_full in plans
        ]

    fetched: list[FetchOutcome] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(
                _fetch_ticker_frame,
                ticker,
                force_full=force_full,
                incremental_lookback=incremental_lookback,
            ): ticker
            for ticker, force_full in plans
        }
        for fut in as_completed(futures):
            fetched.append(fut.result())
    return fetched


def _missing_indicator_dates(
    con: duckdb.DuckDBPyConnection, ticker: str
) -> list[date]:
    """Return the OHLCV dates for ``ticker`` that have no row in ``indicators``."""
    rows = con.execute(
        """
        SELECT o.date
        FROM ohlcv o
        LEFT JOIN indicators i
          ON i.ticker = o.ticker AND i.date = o.date
        WHERE o.ticker = ? AND i.date IS NULL
        ORDER BY o.date
        """,
        [ticker],
    ).fetchall()
    return [r[0] for r in rows if r[0] is not None]


def _post_indicator_step(
    con: duckdb.DuckDBPyConnection,
    tickers: list[str],
    changed_dates_by_ticker: dict[str, Iterable[date]] | None = None,
) -> None:
    """Compute incremental indicators via Agent 2's pipeline if available.

    Per spec, the contract is
    ``app.indicators.pipeline.compute_indicators_for_dates(conn, ticker, dates)``.
    A legacy ``compute_for_ticker`` is also accepted as a fallback so this
    foundation layer keeps working with either implementation shape.
    """
    try:
        from app.indicators import pipeline as ind_pipeline  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "Indicator pipeline (app.indicators.pipeline) not available — skipping. "
            "This is expected before Agent 2 ships."
        )
        return

    fn_dates = getattr(ind_pipeline, "compute_indicators_for_dates", None)
    fn_legacy = getattr(ind_pipeline, "compute_for_ticker", None)

    if fn_dates is None and fn_legacy is None:
        logger.warning(
            "app.indicators.pipeline has neither compute_indicators_for_dates "
            "nor compute_for_ticker — skipping."
        )
        return

    for ticker in tickers:
        try:
            if fn_dates is not None:
                requested = set(_missing_indicator_dates(con, ticker))
                if changed_dates_by_ticker is not None:
                    requested.update(changed_dates_by_ticker.get(ticker, ()))
                if not requested:
                    continue
                fn_dates(con, ticker, sorted(requested))
            else:
                fn_legacy(con, ticker, only_missing=True)  # type: ignore[misc]
        except Exception as exc:
            logger.error(f"indicator step[{ticker}] failed: {exc}")


def _post_classifier_step(
    con: duckdb.DuckDBPyConnection, tickers: list[str], as_of: date
) -> None:
    """Run the setup classifier and atomically refresh ``setup_matches``."""
    try:
        from app.signals import classifier as cls_mod  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "Setup classifier (app.signals.classifier) not available — skipping."
        )
        return

    run_today = getattr(cls_mod, "run_today", None)
    if run_today is not None:
        try:
            inserted = run_today(con, as_of)
            logger.info("classifier.run_today inserted %s matches for %s", inserted, as_of)
            return
        except Exception as exc:
            logger.error(f"classifier.run_today failed; falling back to per-ticker path: {exc}")

    classify_today = getattr(cls_mod, "classify_today", None)
    if classify_today is None:
        logger.warning("classifier has no classify_today nor run_today — skipping.")
        return

    def match_value(match: object, key: str) -> object:
        if isinstance(match, dict):
            return match.get(key)
        return getattr(match, key, None)

    try:
        active_template_names = set(cls_mod.active_watchlist_template_names())
    except Exception:
        active_template_names = set()

    payload: list[tuple[object, ...]] = []
    successful_classifications = 0
    for ticker in tickers:
        try:
            matches = classify_today(con, ticker, as_of) or []
            successful_classifications += 1
        except Exception as exc:
            logger.error(f"classify_today[{ticker}] failed: {exc}")
            continue
        for match in matches:
            try:
                setup_name = match_value(match, "setup_name")
                if not setup_name:
                    logger.warning("classifier[%s] returned match without setup_name", ticker)
                    continue
                if active_template_names and str(setup_name) not in active_template_names:
                    continue
                score = match_value(match, "score")
                payload.append(
                    (
                        as_of,
                        ticker,
                        setup_name,
                        float(score) if score is not None else None,
                        match_value(match, "historical_edge_pct"),
                        match_value(match, "historical_win_rate_pct"),
                        match_value(match, "notes"),
                    )
                )
            except Exception as exc:
                logger.error(f"prepare setup_match[{ticker}] failed: {exc}")

    if tickers and successful_classifications == 0:
        logger.error(
            "classifier produced no successful ticker results for %s; preserving old setup_matches",
            as_of,
        )
        return

    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM setup_matches WHERE as_of_date = ?", [as_of])
        if payload:
            con.executemany(
                """
                INSERT INTO setup_matches (
                    as_of_date, ticker, setup_name, score,
                    historical_edge_pct, historical_win_rate_pct, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                payload,
            )
        con.execute("COMMIT")
    except duckdb.Error as exc:
        con.execute("ROLLBACK")
        logger.error(f"failed to persist setup_matches for {as_of}: {exc}")


def _ticker_metadata(ticker: str) -> dict[str, str]:
    """Resolve constituent metadata for a ticker (sector, industry, sector_index)."""
    from app.universe import load_universe

    for c in load_universe():
        if c["ticker"] == ticker:
            return dict(c)
    return {"ticker": ticker, "name": "", "sector": "", "industry": "", "sector_index": "^NSEI"}


def _record_run(
    con: duckdb.DuckDBPyConnection,
    run_id: str,
    started_at: datetime,
    outcomes: list[TickerOutcome],
) -> None:
    completed_at = datetime.utcnow()
    failed = [o.ticker for o in outcomes if not o.success]
    con.execute(
        """
        INSERT INTO run_metadata (
            run_id, started_at, completed_at,
            n_tickers_processed, n_tickers_failed, failed_tickers
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            run_id,
            started_at,
            completed_at,
            len(outcomes),
            len(failed),
            ",".join(failed) if failed else None,
        ],
    )


def run_nightly(
    *,
    incremental_lookback: int = DEFAULT_LOOKBACK_DAYS,
    max_workers: int = FETCH_CONCURRENCY,
    batch_size: int = BATCH_SIZE,
) -> dict[str, int]:
    """Main nightly orchestrator. Returns a summary dict."""
    init_schema()

    from app.config import DB_PATH

    db_path_str = str(DB_PATH)
    today = datetime.now(IST).date()
    started_at = datetime.utcnow()
    run_id = f"nightly-{started_at.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    logger.info("Starting nightly run %s for %s", run_id, today)

    # 1. Benchmark first.
    bench_outcome = _process_benchmark(db_path_str, today)
    logger.info(
        "Benchmark %s: success=%s rows=%s err=%s",
        bench_outcome.ticker,
        bench_outcome.success,
        bench_outcome.rows_written,
        bench_outcome.error,
    )

    # 2. Universe in batches: fetch can run in parallel, DuckDB writes stay serial.
    universe = get_universe()
    constituent_tickers = [c["ticker"] for c in universe]
    sector_indices = sorted(
        {
            c["sector_index"]
            for c in universe
            if c.get("sector_index") and c["sector_index"] != get_benchmark()
        }
    )
    tickers = sector_indices + constituent_tickers
    outcomes: list[TickerOutcome] = [bench_outcome]

    write_con = get_connection()
    try:
        for start in range(0, len(tickers), batch_size):
            batch = tickers[start : start + batch_size]
            plans: list[tuple[str, bool]] = []
            for ticker in batch:
                last_date, needs_full = _read_ticker_state(write_con, ticker)
                plans.append((ticker, needs_full or _is_stale(last_date, today)))
            for fetched in _fetch_batch(
                plans,
                incremental_lookback=incremental_lookback,
                max_workers=max_workers,
            ):
                outcomes.append(_apply_fetch_outcome(write_con, fetched))
    finally:
        write_con.close()

    successes = [o.ticker for o in outcomes if o.success]
    failures = [o for o in outcomes if not o.success]
    logger.info(
        "OHLCV phase done: %d success / %d failed", len(successes), len(failures)
    )

    # 3. Indicators (incremental) — wrap entirely in try/except.
    con = get_connection()
    try:
        changed_dates_by_ticker = {
            o.ticker: o.changed_dates for o in outcomes if o.success and o.changed_dates
        }
        _post_indicator_step(con, successes, changed_dates_by_ticker)
        # 4. Classifier for today.
        _post_classifier_step(con, successes, today)
        # 5. Record run.
        _record_run(con, run_id, started_at, outcomes)
    finally:
        con.close()

    summary = {
        "n_processed": len(outcomes),
        "n_failed": len(failures),
        "n_full_refresh": sum(1 for o in outcomes if o.used_full_backfill),
        "n_corp_action": sum(1 for o in outcomes if o.corporate_action),
    }
    logger.info(f"Nightly run {run_id} complete: {summary}")
    return summary


def run_pipeline(
    *,
    incremental_lookback: int = DEFAULT_LOOKBACK_DAYS,
    max_workers: int = FETCH_CONCURRENCY,
    batch_size: int = BATCH_SIZE,
) -> dict[str, int]:
    """Spec-compliant alias for :func:`run_nightly`."""
    return run_nightly(
        incremental_lookback=incremental_lookback,
        max_workers=max_workers,
        batch_size=batch_size,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _cli() -> None:
    parser = argparse.ArgumentParser(description="Nightly incremental update job.")
    parser.add_argument(
        "--lookback",
        type=int,
        default=DEFAULT_LOOKBACK_DAYS,
        help="Trailing days for incremental pull (default: %(default)s).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=FETCH_CONCURRENCY,
        help="Thread pool size (default: %(default)s).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=BATCH_SIZE,
        help="Tickers per batch (default: %(default)s).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable DEBUG logging.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    summary = run_nightly(
        incremental_lookback=args.lookback,
        max_workers=args.workers,
        batch_size=args.batch_size,
    )
    print(summary)


if __name__ == "__main__":
    _cli()
