"""Full backfill CLI.

Run as:
    python -m app.jobs.backfill --ticker RELIANCE.NS
    python -m app.jobs.backfill --all
"""

from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import duckdb
import pandas as pd

from app.config import BATCH_SIZE, DB_PATH, FETCH_CONCURRENCY, FULL_BACKFILL_PERIOD
from app.data.fetcher import full_backfill, replace_ohlcv, update_checksum
from app.data.validator import clean_ohlcv, data_quality_for, validate_ohlcv
from app.db import init_schema
from app.universe import get_benchmark, get_universe

logger = logging.getLogger(__name__)


@dataclass
class BackfillOutcome:
    ticker: str
    success: bool
    rows_written: int
    error: str | None = None


@dataclass
class BackfillFetch:
    ticker: str
    df: pd.DataFrame | None
    error: str | None = None


def _fetch_full(ticker: str, period: str) -> BackfillFetch:
    try:
        return BackfillFetch(ticker, full_backfill(ticker, period=period))
    except Exception as exc:
        logger.exception("backfill fetch[%s] crashed", ticker)
        return BackfillFetch(ticker, None, str(exc))


def _force_full(db_path_str: str, ticker: str, period: str) -> BackfillOutcome:
    con = duckdb.connect(db_path_str)
    try:
        fetched = _fetch_full(ticker, period)
        return _apply_full(con, fetched)
    except Exception as exc:
        logger.exception("backfill[%s] crashed", ticker)
        return BackfillOutcome(ticker, False, 0, str(exc))
    finally:
        con.close()


def _apply_full(con: duckdb.DuckDBPyConnection, fetched: BackfillFetch) -> BackfillOutcome:
    ticker = fetched.ticker
    if fetched.error:
        return BackfillOutcome(ticker, False, 0, fetched.error)
    df = fetched.df
    if df is None or df.empty:
        return BackfillOutcome(ticker, False, 0, "empty frame")

    ok, warns = validate_ohlcv(df, incremental=False)
    for w in warns:
        logger.warning("validate[%s]: %s", ticker, w)
    if not ok:
        return BackfillOutcome(ticker, False, 0, f"validation failed: {warns}")

    cleaned, clean_warns = clean_ohlcv(df)
    for w in clean_warns:
        logger.info("clean[%s]: %s", ticker, w)
    if cleaned is None or cleaned.empty:
        return BackfillOutcome(ticker, False, 0, "empty frame after cleaning")

    write_result = replace_ohlcv(con, ticker, cleaned)
    update_checksum(con, ticker, cleaned)

    # Update ticker_state.
    from datetime import datetime

    first_date = pd.Timestamp(cleaned.index.min()).date()
    last_date = pd.Timestamp(cleaned.index.max()).date()
    now = datetime.utcnow()
    quality = data_quality_for(cleaned)
    con.execute("DELETE FROM ticker_state WHERE ticker = ?", [ticker])
    con.execute(
        """
        INSERT INTO ticker_state (
            ticker, first_date, last_date, last_full_refresh,
            needs_full_refresh, data_quality
        ) VALUES (?, ?, ?, ?, FALSE, ?)
        """,
        [ticker, first_date, last_date, now, quality],
    )

    _clear_indicators(con, ticker)
    _recompute_indicators(con, ticker)
    _recompute_base_rates(con, ticker)

    return BackfillOutcome(ticker, True, write_result.rows_written)


def _clear_indicators(con: duckdb.DuckDBPyConnection, ticker: str) -> None:
    try:
        con.execute("DELETE FROM indicators WHERE ticker = ?", [ticker])
    except duckdb.Error as exc:
        logger.warning("failed to clear indicators for %s before recompute: %s", ticker, exc)


def _recompute_indicators(con: duckdb.DuckDBPyConnection, ticker: str) -> None:
    try:
        from app.indicators.pipeline import compute_for_ticker  # type: ignore[import-not-found]
    except ImportError:
        logger.warning(
            "app.indicators.pipeline not available — skipping indicators for %s", ticker
        )
        return
    try:
        compute_for_ticker(con, ticker, only_missing=False)
    except Exception as exc:
        logger.error("compute_for_ticker[%s] failed: %s", ticker, exc)


def _recompute_base_rates(con: duckdb.DuckDBPyConnection, ticker: str) -> None:
    try:
        from app.signals.base_rates import (  # type: ignore[import-not-found]
            compute_all,
            compute_pullback_profile,
        )
    except ImportError:
        logger.warning(
            "app.signals.base_rates not available — skipping base rates for %s", ticker
        )
        return
    try:
        compute_all(con, ticker)
        compute_pullback_profile(con, ticker)
    except Exception as exc:
        logger.error("base rates[%s] failed: %s", ticker, exc)


def run_backfill(
    tickers: list[str],
    *,
    period: str = FULL_BACKFILL_PERIOD,
    max_workers: int = FETCH_CONCURRENCY,
) -> list[BackfillOutcome]:
    init_schema()
    db_path_str = str(DB_PATH)
    outcomes: list[BackfillOutcome] = []
    con = duckdb.connect(db_path_str)
    try:
        for start in range(0, len(tickers), BATCH_SIZE):
            batch = tickers[start : start + BATCH_SIZE]
            if max_workers <= 1:
                fetched_batch = [_fetch_full(t, period) for t in batch]
            else:
                fetched_batch = []
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    futures = {pool.submit(_fetch_full, t, period): t for t in batch}
                    for fut in as_completed(futures):
                        fetched_batch.append(fut.result())
            for fetched in fetched_batch:
                outcome = _apply_full(con, fetched)
                outcomes.append(outcome)
                logger.info(
                    "backfill[%s]: success=%s rows=%s err=%s",
                    outcome.ticker,
                    outcome.success,
                    outcome.rows_written,
                    outcome.error,
                )
    finally:
        con.close()
    return outcomes


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Force full backfill for one or all tickers.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ticker", type=str, help="Single ticker, e.g. RELIANCE.NS")
    group.add_argument("--all", action="store_true", help="Run for all universe + benchmark")
    parser.add_argument("--period", type=str, default=FULL_BACKFILL_PERIOD)
    parser.add_argument("--workers", type=int, default=FETCH_CONCURRENCY)
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )

    if args.all:
        univ = get_universe()
        sector_indices = sorted({c["sector_index"] for c in univ if c.get("sector_index")})
        tickers = [get_benchmark()] + sector_indices + [c["ticker"] for c in univ]
        # Dedupe while preserving order.
        seen: set[str] = set()
        tickers = [t for t in tickers if not (t in seen or seen.add(t))]
        logger.info(
            "running --all over %s tickers (1 benchmark + %s sector indices + %s constituents)",
            len(tickers),
            len(sector_indices),
            len(univ),
        )
    else:
        tickers = [args.ticker]

    import json
    import uuid
    from datetime import datetime

    started_at = datetime.utcnow()
    run_id = f"backfill-{started_at.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

    outcomes = run_backfill(tickers, period=args.period, max_workers=args.workers)
    successes = sum(1 for o in outcomes if o.success)
    failed = [o.ticker for o in outcomes if not o.success]
    print(f"backfill complete: {successes}/{len(outcomes)} tickers successful")

    # When --all, also run the classifier and persist run_metadata so
    # /api/run/last reflects this manual run instead of returning null.
    if args.all and successes > 0:
        con = duckdb.connect(str(DB_PATH))
        try:
            try:
                from app.signals.classifier import run_today as _classify
                n_matches = _classify(con)
                logger.info("classifier inserted %s setup matches", n_matches)
            except Exception as exc:
                logger.error("classifier failed: %s", exc)
            completed_at = datetime.utcnow()
            con.execute("DELETE FROM run_metadata WHERE run_id = ?", [run_id])
            con.execute(
                """
                INSERT INTO run_metadata (
                    run_id, started_at, completed_at,
                    n_tickers_processed, n_tickers_failed, failed_tickers
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [run_id, started_at, completed_at, len(outcomes), len(failed), json.dumps(failed)],
            )
            print(f"run_metadata written: run_id={run_id}")
        finally:
            con.close()


if __name__ == "__main__":
    _cli()
