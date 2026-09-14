"""Weekly base rates / pullback profile rebuild.

Run as: ``python -m app.jobs.weekly``
"""

from __future__ import annotations

import argparse
import logging
from datetime import datetime

import duckdb

from app.db import get_connection, init_schema
from app.universe import get_universe

logger = logging.getLogger(__name__)


def _resolve_base_rates_callables() -> tuple[object | None, object | None]:
    """Look up the spec contract entry points + legacy fallbacks.

    Spec contract: ``app.signals.base_rates.compute_for_ticker(conn, ticker)``.
    Legacy: ``compute_all`` + ``compute_pullback_profile``.
    """
    try:
        from app.signals import base_rates as br_mod  # type: ignore[import-not-found]
    except ImportError:
        return None, None

    compute_for_ticker = getattr(br_mod, "compute_for_ticker", None)
    compute_pullback = getattr(br_mod, "compute_pullback_profile", None)
    compute_all = getattr(br_mod, "compute_all", None)

    if compute_for_ticker is not None:
        return compute_for_ticker, compute_pullback  # pullback may be None — that's fine
    if compute_all is not None:
        return compute_all, compute_pullback
    return None, None


def run_weekly() -> dict[str, int]:
    """Recompute base rates and pullback profile for every ticker in the universe."""
    init_schema()
    compute_main, compute_pullback = _resolve_base_rates_callables()
    if compute_main is None:
        logger.warning(
            "app.signals.base_rates not available — weekly job is a no-op until Agent 3 ships."
        )
        return {"n_processed": 0, "n_failed": 0, "skipped": 1}

    universe = get_universe()
    tickers = [c["ticker"] for c in universe]
    n_failed = 0
    con = get_connection()
    try:
        for ticker in tickers:
            try:
                compute_main(con, ticker)  # type: ignore[misc]
                if compute_pullback is not None:
                    compute_pullback(con, ticker)  # type: ignore[misc]
                _stamp_base_rates(con, ticker)
            except Exception as exc:
                n_failed += 1
                logger.error(f"weekly base-rates failed for {ticker}: {exc}")
    finally:
        con.close()
    summary = {"n_processed": len(tickers), "n_failed": n_failed, "skipped": 0}
    logger.info(f"Weekly run complete: {summary}")
    return summary


def run_pipeline() -> dict[str, int]:
    """Spec-compliant alias for :func:`run_weekly`."""
    return run_weekly()


def _stamp_base_rates(con: duckdb.DuckDBPyConnection, ticker: str) -> None:
    """Update ``ticker_state.last_base_rates_compute`` for traceability."""
    now = datetime.utcnow()
    con.execute(
        """
        UPDATE ticker_state
        SET last_base_rates_compute = ?
        WHERE ticker = ?
        """,
        [now, ticker],
    )


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Weekly base-rates rebuild.")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    summary = run_weekly()
    print(summary)


if __name__ == "__main__":
    _cli()
