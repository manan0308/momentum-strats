"""DuckDB connection helper + schema migrations."""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from app.config import DB_PATH

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Schema DDL — kept as one ordered list of CREATE TABLE IF NOT EXISTS.
# ---------------------------------------------------------------------------
_SCHEMA_STATEMENTS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS ohlcv (
        ticker VARCHAR,
        date DATE,
        open DOUBLE,
        high DOUBLE,
        low DOUBLE,
        close DOUBLE,
        adj_close DOUBLE,
        volume BIGINT,
        provider VARCHAR DEFAULT 'yfinance',
        fetched_at TIMESTAMP,
        quality_status VARCHAR DEFAULT 'ok',
        quality_notes VARCHAR,
        PRIMARY KEY (ticker, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indicators (
        ticker VARCHAR,
        date DATE,
        ema_9 DOUBLE,
        ema_21 DOUBLE,
        ema_50 DOUBLE,
        ema_100 DOUBLE,
        ema_200 DOUBLE,
        sma_50 DOUBLE,
        sma_200 DOUBLE,
        rsi_14 DOUBLE,
        rsi_14_w DOUBLE,
        macd DOUBLE,
        macd_signal DOUBLE,
        macd_hist DOUBLE,
        atr_14 DOUBLE,
        atr_pct DOUBLE,
        adx_14 DOUBLE,
        di_plus DOUBLE,
        di_minus DOUBLE,
        bb_upper DOUBLE,
        bb_lower DOUBLE,
        bb_mid DOUBLE,
        bb_width_pct DOUBLE,
        donchian_high_20 DOUBLE,
        donchian_low_20 DOUBLE,
        donchian_high_55 DOUBLE,
        donchian_low_55 DOUBLE,
        high_52w DOUBLE,
        low_52w DOUBLE,
        pct_from_52w_high DOUBLE,
        pct_from_52w_low DOUBLE,
        atr_percentile DOUBLE,
        bb_width_percentile DOUBLE,
        days_above_ema50 INTEGER,
        weekly_trend VARCHAR,
        monthly_trend VARCHAR,
        mtf_alignment_score INTEGER,
        rs_vs_nifty_21d DOUBLE,
        rs_vs_nifty_63d DOUBLE,
        rs_vs_sector_21d DOUBLE,
        weinstein_stage INTEGER,
        momentum_acceleration VARCHAR,
        hurst_exponent DOUBLE,
        obv DOUBLE,
        cmf_20 DOUBLE,
        volume_trend VARCHAR,
        PRIMARY KEY (ticker, date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS base_rates (
        ticker VARCHAR,
        setup_name VARCHAR,
        horizon_days INTEGER,
        n_episodes INTEGER,
        mean_return_pct DOUBLE,
        median_return_pct DOUBLE,
        win_rate_pct DOUBLE,
        std_pct DOUBLE,
        last_computed_at TIMESTAMP,
        PRIMARY KEY (ticker, setup_name, horizon_days)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pullback_profile (
        ticker VARCHAR PRIMARY KEY,
        n_pullbacks INTEGER,
        median_pullback_pct DOUBLE,
        p25_pullback_pct DOUBLE,
        p75_pullback_pct DOUBLE,
        max_pullback_pct DOUBLE,
        last_computed_at TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS setup_matches (
        as_of_date DATE,
        ticker VARCHAR,
        setup_name VARCHAR,
        score DOUBLE,
        historical_edge_pct DOUBLE,
        historical_win_rate_pct DOUBLE,
        historical_n_episodes INTEGER,
        historical_provider VARCHAR,
        provider_metadata VARCHAR,
        notes VARCHAR,
        PRIMARY KEY (as_of_date, ticker, setup_name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_metadata (
        run_id VARCHAR PRIMARY KEY,
        started_at TIMESTAMP,
        completed_at TIMESTAMP,
        n_tickers_processed INTEGER,
        n_tickers_failed INTEGER,
        failed_tickers VARCHAR
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ticker_state (
        ticker VARCHAR PRIMARY KEY,
        first_date DATE,
        last_date DATE,
        last_full_refresh TIMESTAMP,
        last_incremental_update TIMESTAMP,
        last_base_rates_compute TIMESTAMP,
        needs_full_refresh BOOLEAN DEFAULT FALSE,
        data_quality VARCHAR DEFAULT 'ok'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS adj_close_checksums (
        ticker VARCHAR,
        check_date DATE,
        adj_close_value DOUBLE,
        PRIMARY KEY (ticker, check_date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indicator_universe_stats (
        as_of_date DATE PRIMARY KEY,
        rs_63d_quartile_breaks VARCHAR,
        nifty_above_200dma BOOLEAN
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS nifty500_membership (
        symbol VARCHAR,
        normalized_symbol VARCHAR,
        ticker VARCHAR,
        isin VARCHAR,
        security_id VARCHAR,
        entry_date DATE,
        exit_date DATE,
        exit_reason VARCHAR,
        company VARCHAR,
        source VARCHAR,
        loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (symbol, entry_date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS security_ids (
        security_id VARCHAR,
        id_scheme VARCHAR,
        isin VARCHAR,
        current_symbol VARCHAR,
        current_ticker VARCHAR,
        company VARCHAR,
        first_seen DATE,
        last_seen DATE,
        source VARCHAR,
        loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (security_id, source)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS symbol_aliases (
        alias_symbol VARCHAR,
        normalized_symbol VARCHAR,
        ticker VARCHAR,
        security_id VARCHAR,
        isin VARCHAR,
        valid_from DATE,
        valid_to DATE,
        source VARCHAR,
        loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (security_id, normalized_symbol, valid_from, source)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sector_history (
        security_id VARCHAR,
        symbol VARCHAR,
        ticker VARCHAR,
        sector VARCHAR,
        industry VARCHAR,
        sector_index VARCHAR,
        valid_from DATE,
        valid_to DATE,
        source VARCHAR,
        loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (security_id, valid_from, source)
    )
    """,
]


_SCHEMA_MIGRATIONS: list[str] = [
    "ALTER TABLE ohlcv ADD COLUMN IF NOT EXISTS provider VARCHAR DEFAULT 'yfinance'",
    "ALTER TABLE ohlcv ADD COLUMN IF NOT EXISTS fetched_at TIMESTAMP",
    "ALTER TABLE ohlcv ADD COLUMN IF NOT EXISTS quality_status VARCHAR DEFAULT 'ok'",
    "ALTER TABLE ohlcv ADD COLUMN IF NOT EXISTS quality_notes VARCHAR",
    "UPDATE ohlcv SET provider = 'yfinance' WHERE provider IS NULL",
    "UPDATE ohlcv SET quality_status = 'ok' WHERE quality_status IS NULL",
    "ALTER TABLE setup_matches ADD COLUMN IF NOT EXISTS historical_n_episodes INTEGER",
    "ALTER TABLE setup_matches ADD COLUMN IF NOT EXISTS historical_provider VARCHAR",
    "ALTER TABLE setup_matches ADD COLUMN IF NOT EXISTS provider_metadata VARCHAR",
    "ALTER TABLE nifty500_membership ADD COLUMN IF NOT EXISTS normalized_symbol VARCHAR",
    "ALTER TABLE nifty500_membership ADD COLUMN IF NOT EXISTS ticker VARCHAR",
    "ALTER TABLE nifty500_membership ADD COLUMN IF NOT EXISTS security_id VARCHAR",
    "ALTER TABLE nifty500_membership ADD COLUMN IF NOT EXISTS source VARCHAR",
    "ALTER TABLE nifty500_membership ADD COLUMN IF NOT EXISTS loaded_at TIMESTAMP",
    """
    UPDATE nifty500_membership
    SET normalized_symbol = upper(replace(replace(trim(symbol), '.NS', ''), 'NSE:', ''))
    WHERE normalized_symbol IS NULL OR normalized_symbol = ''
    """,
    """
    UPDATE nifty500_membership
    SET ticker = normalized_symbol || '.NS'
    WHERE (ticker IS NULL OR ticker = '')
      AND normalized_symbol IS NOT NULL
      AND normalized_symbol != ''
    """,
    """
    UPDATE nifty500_membership
    SET security_id = COALESCE(NULLIF(isin, ''), NULLIF(normalized_symbol, ''), symbol)
    WHERE security_id IS NULL OR security_id = ''
    """,
    "UPDATE nifty500_membership SET source = 'legacy' WHERE source IS NULL OR source = ''",
    """
    UPDATE nifty500_membership
    SET loaded_at = CURRENT_TIMESTAMP
    WHERE loaded_at IS NULL
    """,
]


def _ensure_db_dir(db_path: Path) -> None:
    """Create the parent directory for the DuckDB file if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)


def get_connection(
    db_path: Path | None = None,
    *,
    read_only: bool = False,
) -> duckdb.DuckDBPyConnection:
    """Return a DuckDB connection. Creates parent directory if needed.

    Args:
        db_path: Override path; defaults to ``DB_PATH``.
        read_only: Open the database in read-only mode.
    """
    path = db_path if db_path is not None else DB_PATH
    _ensure_db_dir(path)
    try:
        return duckdb.connect(str(path), read_only=read_only)
    except duckdb.Error as exc:
        logger.error(f"Failed to open DuckDB at {path}: {exc}")
        raise


def get_conn(db_path: Path | None = None, *, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Spec-compliant alias for :func:`get_connection`."""
    return get_connection(db_path, read_only=read_only)


def init_schema(db_path: Path | None = None) -> None:
    """Run all CREATE TABLE IF NOT EXISTS statements."""
    con = get_connection(db_path)
    try:
        for stmt in _SCHEMA_STATEMENTS:
            con.execute(stmt)
        for stmt in _SCHEMA_MIGRATIONS:
            con.execute(stmt)
        logger.info(f"Schema initialized at {db_path or DB_PATH}")
    finally:
        con.close()


def table_exists(con: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    """Check whether a table exists in the current DuckDB database."""
    row = con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
        [table_name],
    ).fetchone()
    return bool(row and row[0] > 0)
