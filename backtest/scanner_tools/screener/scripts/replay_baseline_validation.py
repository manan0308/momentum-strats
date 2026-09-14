"""Walk-forward replay plus naive trailing-63d baseline validation.

The replay path deliberately builds an isolated DuckDB database for each
as-of date containing only rows whose ``ohlcv.date <= as_of``. It then runs
the current indicator, base-rate, and classifier modules inside that truncated
database. Future rows from the source DB are used only after selection, when
measuring forward returns.

Run from ``backend``:

    python -m scripts.replay_baseline_validation
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import sys
import warnings
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DATA_DIR, DB_PATH  # noqa: E402
from app.db import _SCHEMA_STATEMENTS  # noqa: E402

LOGGER = logging.getLogger(__name__)

DEFAULT_REPLAY_DATES: tuple[date, ...] = (
    date(2025, 12, 1),
    date(2026, 1, 6),
    date(2026, 3, 2),
    date(2026, 4, 1),
)
DEFAULT_HORIZONS: tuple[int, ...] = (5, 10, 21)
BENCHMARK_TICKER = "^NSEI"
TRAILING_BASELINE_DAYS = 63
PRIMARY_BASKET_NAME = "screener_top_5"
NAIVE_BASKET_NAME = "naive_top_5_trailing_63d"
MONTHLY_MODE_FIRST_TRADING_DAY = "first-trading-day"
MONTHLY_MODE_FIRST_MONDAY = "first-monday"
MONTHLY_MODES = (MONTHLY_MODE_FIRST_TRADING_DAY, MONTHLY_MODE_FIRST_MONDAY)


@dataclass
class Pick:
    rank: int
    ticker: str
    setup_name: str | None
    score: float | None
    close_as_of: float | None
    trailing_63d_return_pct: float | None
    median_turnover_20d_cr: float | None
    notes: str | None = None


@dataclass
class ForwardReturn:
    ticker: str
    horizon_days: int
    available: bool
    entry_date: str
    entry_close: float | None
    exit_date: str | None
    exit_close: float | None
    return_pct: float | None
    benchmark_return_pct: float | None
    excess_vs_benchmark_pct: float | None
    reason: str | None = None


@dataclass
class BasketSummary:
    horizon_days: int
    n_available: int
    n_missing: int
    mean_return_pct: float | None
    median_return_pct: float | None
    win_rate_pct: float | None
    benchmark_return_pct: float | None
    mean_excess_vs_benchmark_pct: float | None


@dataclass
class BasketResult:
    name: str
    picks: list[Pick]
    forward_returns: dict[str, list[ForwardReturn]]
    summaries: list[BasketSummary]


@dataclass
class BaselineComparison:
    horizon_days: int
    screener_basket: str
    naive_basket: str
    screener_n_available: int
    naive_n_available: int
    screener_mean_return_pct: float | None
    naive_mean_return_pct: float | None
    screener_mean_excess_vs_benchmark_pct: float | None
    naive_mean_excess_vs_benchmark_pct: float | None
    alpha_vs_naive_pct: float | None
    screener_positive_alpha_vs_nifty_count: int
    screener_observable_alpha_count: int
    naive_positive_alpha_vs_nifty_count: int
    naive_observable_alpha_count: int


@dataclass
class PersistentLeader:
    ticker: str
    appearances: int
    dates: list[str]
    ranks: list[int]


@dataclass
class GateSummary:
    horizon_days: int
    screener_basket: str
    naive_basket: str
    observable_positive_alpha_count: int
    observable_alpha_count: int
    positive_alpha_rate_pct: float | None
    average_alpha_vs_naive_pct: float | None
    compared_date_count: int
    persistent_leaders_count: int
    persistent_leaders: list[PersistentLeader]


@dataclass
class ReplayResult:
    requested_date: str
    as_of_date: str
    active_universe_count: int
    replay_ohlcv_rows: int
    indicator_rows: int
    base_rate_rows: int
    setup_matches_count: int
    benchmark_above_200dma: bool | None
    baskets: list[BasketResult] = field(default_factory=list)
    baseline_comparisons: list[BaselineComparison] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}; expected YYYY-MM-DD") from exc


def _quote_sql_path(path: Path) -> str:
    return str(path).replace("'", "''")


def _finite_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def _table_exists(con: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
        [table_name],
    ).fetchone()
    return bool(row and row[0])


def _fetch_all_tickers_with_data(con: duckdb.DuckDBPyConnection, as_of: date) -> set[str]:
    rows = con.execute(
        "SELECT DISTINCT ticker FROM ohlcv WHERE date <= ?",
        [as_of],
    ).fetchall()
    return {str(r[0]) for r in rows}


def resolve_trading_day(con: duckdb.DuckDBPyConnection, requested: date) -> date:
    row = con.execute(
        """
        SELECT max(date)
        FROM ohlcv
        WHERE ticker = ? AND date <= ?
        """,
        [BENCHMARK_TICKER, requested],
    ).fetchone()
    if row and row[0] is not None:
        return row[0]
    row = con.execute("SELECT max(date) FROM ohlcv WHERE date <= ?", [requested]).fetchone()
    if row and row[0] is not None:
        return row[0]
    raise RuntimeError(f"no OHLCV rows on or before {requested.isoformat()}")


def latest_trading_day(con: duckdb.DuckDBPyConnection, end_date: date | None = None) -> date:
    params: list[Any] = [BENCHMARK_TICKER]
    end_filter = ""
    if end_date is not None:
        end_filter = " AND date <= ?"
        params.append(end_date)

    row = con.execute(
        f"SELECT max(date) FROM ohlcv WHERE ticker = ?{end_filter}",
        params,
    ).fetchone()
    if row and row[0] is not None:
        return row[0]

    fallback_params: list[Any] = []
    if end_date is not None:
        fallback_params.append(end_date)
    row = con.execute(
        f"SELECT max(date) FROM ohlcv WHERE TRUE{end_filter}",
        fallback_params,
    ).fetchone()
    if row and row[0] is not None:
        return row[0]
    suffix = f" on or before {end_date.isoformat()}" if end_date else ""
    raise RuntimeError(f"no OHLCV rows found{suffix}")


def _add_months(value: date, months: int) -> date:
    month_index = (value.year * 12 + value.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)


def _month_end(month_start: date) -> date:
    return _add_months(month_start, 1) - timedelta(days=1)


def _first_monday(month_start: date) -> date:
    days_until_monday = (0 - month_start.weekday()) % 7
    return month_start + timedelta(days=days_until_monday)


def _first_trading_day_on_or_after(
    con: duckdb.DuckDBPyConnection,
    start: date,
    end: date,
) -> date | None:
    row = con.execute(
        """
        SELECT min(date)
        FROM ohlcv
        WHERE ticker = ?
          AND date >= ?
          AND date <= ?
        """,
        [BENCHMARK_TICKER, start, end],
    ).fetchone()
    if row and row[0] is not None:
        return row[0]

    row = con.execute(
        """
        SELECT min(date)
        FROM ohlcv
        WHERE date >= ?
          AND date <= ?
        """,
        [start, end],
    ).fetchone()
    return row[0] if row and row[0] is not None else None


def monthly_replay_dates(
    con: duckdb.DuckDBPyConnection,
    *,
    months: int = 12,
    mode: str = MONTHLY_MODE_FIRST_TRADING_DAY,
    end_date: date | None = None,
) -> list[date]:
    """Return systematic monthly replay dates, oldest to newest."""
    if months <= 0:
        raise ValueError("--monthly-months must be positive")
    if mode not in MONTHLY_MODES:
        raise ValueError(f"unknown monthly mode {mode!r}; expected one of {MONTHLY_MODES}")

    latest = latest_trading_day(con, end_date)
    final_month = date(latest.year, latest.month, 1)
    first_month = _add_months(final_month, -(months - 1))

    out: list[date] = []
    for offset in range(months):
        month_start = _add_months(first_month, offset)
        month_cutoff = min(_month_end(month_start), latest)
        candidate_start = (
            month_start
            if mode == MONTHLY_MODE_FIRST_TRADING_DAY
            else _first_monday(month_start)
        )
        if candidate_start > month_cutoff:
            raise RuntimeError(
                f"no eligible {mode} replay date in {month_start:%Y-%m} "
                f"on or before {latest.isoformat()}"
            )

        selected = _first_trading_day_on_or_after(con, candidate_start, month_cutoff)
        if selected is None:
            raise RuntimeError(
                f"no trading day found for monthly replay in {month_start:%Y-%m} "
                f"using mode {mode}"
            )
        out.append(selected)
    return out


def active_universe_tickers(con: duckdb.DuckDBPyConnection, as_of: date) -> list[str]:
    tickers_with_data = _fetch_all_tickers_with_data(con, as_of)
    pit_tickers: list[str] = []
    if _table_exists(con, "nifty500_membership"):
        rows = con.execute(
            """
            SELECT DISTINCT symbol
            FROM nifty500_membership
            WHERE entry_date <= ?
              AND (exit_date IS NULL OR exit_date > ?)
            ORDER BY symbol
            """,
            [as_of, as_of],
        ).fetchall()
        pit_tickers = [f"{str(r[0]).strip()}.NS" for r in rows if r[0]]

    if pit_tickers:
        active = [ticker for ticker in pit_tickers if ticker in tickers_with_data]
    else:
        rows = con.execute(
            """
            SELECT DISTINCT ticker
            FROM ticker_state
            WHERE first_date <= ?
              AND (last_date IS NULL OR last_date >= ?)
            ORDER BY ticker
            """,
            [as_of, as_of],
        ).fetchall()
        active = [str(r[0]) for r in rows if r[0] in tickers_with_data and r[0] != BENCHMARK_TICKER]

    return sorted(set(active))


def support_tickers(active_tickers: list[str]) -> list[str]:
    """Return benchmark and sector index tickers needed by the current pipeline."""
    support = {BENCHMARK_TICKER}
    try:
        from app.universe import load_universe

        active_set = set(active_tickers)
        for entry in load_universe():
            if entry["ticker"] in active_set and entry.get("sector_index"):
                support.add(str(entry["sector_index"]))
    except Exception as exc:  # pragma: no cover - defensive only
        LOGGER.warning("could not load sector support tickers: %s", exc)
    return sorted(support)


def build_replay_db(
    source_db: Path,
    as_of: date,
    active_tickers: list[str],
    support: list[str],
) -> duckdb.DuckDBPyConnection:
    """Create an in-memory replay DB containing only rows visible at ``as_of``."""
    con = duckdb.connect(":memory:")
    for stmt in _SCHEMA_STATEMENTS:
        con.execute(stmt)

    con.execute("CREATE TEMP TABLE replay_active_tickers (ticker VARCHAR PRIMARY KEY)")
    con.executemany(
        "INSERT INTO replay_active_tickers VALUES (?)",
        [(ticker,) for ticker in active_tickers],
    )
    con.execute("CREATE TEMP TABLE replay_all_tickers (ticker VARCHAR PRIMARY KEY)")
    all_tickers = sorted(set(active_tickers) | set(support))
    con.executemany(
        "INSERT INTO replay_all_tickers VALUES (?)",
        [(ticker,) for ticker in all_tickers],
    )

    con.execute(f"ATTACH '{_quote_sql_path(source_db)}' AS src (READ_ONLY)")
    con.execute(
        """
        INSERT INTO ohlcv
        SELECT o.*
        FROM src.ohlcv o
        JOIN replay_all_tickers t USING (ticker)
        WHERE o.date <= ?
        """,
        [as_of],
    )
    con.execute(
        """
        INSERT INTO indicators
        SELECT i.*
        FROM src.indicators i
        JOIN replay_active_tickers t USING (ticker)
        WHERE i.date <= ?
        """,
        [as_of],
    )
    try:
        con.execute("INSERT INTO nifty500_membership SELECT * FROM src.nifty500_membership")
    except duckdb.Error:
        LOGGER.debug("source DB has no nifty500_membership table to copy")

    con.execute(
        """
        INSERT INTO ticker_state (
            ticker,
            first_date,
            last_date,
            last_full_refresh,
            last_incremental_update,
            last_base_rates_compute,
            needs_full_refresh,
            data_quality
        )
        SELECT
            o.ticker,
            min(o.date),
            max(o.date),
            NULL,
            NULL,
            NULL,
            FALSE,
            CASE WHEN count(*) >= 200 THEN 'ok' ELSE 'limited_history' END
        FROM ohlcv o
        JOIN replay_active_tickers t USING (ticker)
        GROUP BY o.ticker
        """
    )
    return con


def _indicator_obv_frame(con: duckdb.DuckDBPyConnection, ticker: str) -> pd.DataFrame:
    rows = con.execute(
        """
        SELECT date, obv
        FROM indicators
        WHERE ticker = ?
        ORDER BY date ASC
        """,
        [ticker],
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["obv"])
    df = pd.DataFrame(rows, columns=["date", "obv"])
    df["date"] = pd.to_datetime(df["date"])
    df["obv"] = pd.to_numeric(df["obv"], errors="coerce")
    return df.set_index("date").sort_index()


def _update_as_of_scalars(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of: date,
    pipeline: Any,
) -> bool:
    """Refresh latest/scalar fields for ``ticker`` using pipeline helpers."""
    exists = con.execute(
        "SELECT 1 FROM indicators WHERE ticker = ? AND date = ?",
        [ticker, as_of],
    ).fetchone()
    if exists is None:
        return False

    df = pipeline._load_ohlcv(con, ticker)
    if df.empty:
        return False
    bar_df = _indicator_obv_frame(con, ticker)
    if bar_df.empty or "obv" not in bar_df:
        return False

    nifty_df = pipeline._load_ohlcv(con, BENCHMARK_TICKER)
    nifty_close = nifty_df["close"] if not nifty_df.empty else None

    sector = pipeline._ticker_sector(con, ticker)
    sector_idx = pipeline._resolve_sector_index(sector)
    if sector_idx and sector_idx != ticker:
        sec_df = pipeline._load_ohlcv(con, sector_idx)
        sector_close = sec_df["close"] if not sec_df.empty else None
    else:
        sector_close = None

    scalars = pipeline._scalar_overlays(df, bar_df, nifty_close, sector_close)
    con.execute(
        """
        UPDATE indicators
        SET weekly_trend = ?,
            monthly_trend = ?,
            mtf_alignment_score = ?,
            rs_vs_nifty_21d = ?,
            rs_vs_nifty_63d = ?,
            rs_vs_sector_21d = ?,
            weinstein_stage = ?,
            momentum_acceleration = ?,
            hurst_exponent = ?,
            volume_trend = ?
        WHERE ticker = ? AND date = ?
        """,
        [
            scalars.get("weekly_trend"),
            scalars.get("monthly_trend"),
            scalars.get("mtf_alignment_score"),
            scalars.get("rs_vs_nifty_21d"),
            scalars.get("rs_vs_nifty_63d"),
            scalars.get("rs_vs_sector_21d"),
            scalars.get("weinstein_stage"),
            scalars.get("momentum_acceleration"),
            scalars.get("hurst_exponent"),
            scalars.get("volume_trend"),
            ticker,
            as_of,
        ],
    )
    return True


def run_current_pipeline(
    con: duckdb.DuckDBPyConnection,
    active_tickers: list[str],
    support: list[str],
    as_of: date,
    *,
    run_classifier: bool = True,
) -> tuple[int, int, int]:
    """Run current indicator/base-rate/classifier modules inside replay DB."""
    from app.indicators import pipeline
    from app.signals import base_rates, classifier

    # Most historical per-bar indicator columns already exist in the source DB
    # and are copied into the replay DB with date <= as_of. The known sparse
    # historical fields are latest/scalar fields, so we refresh only those
    # fields with the current pipeline's scalar-overlay helper after truncating
    # OHLCV to make as_of the latest bar.
    updated_scalars = 0
    for index, ticker in enumerate(active_tickers, start=1):
        LOGGER.info("as-of scalar indicators %s/%s %s", index, len(active_tickers), ticker)
        if _update_as_of_scalars(con, ticker, as_of, pipeline):
            updated_scalars += 1
    indicator_rows = int(con.execute("SELECT count(*) FROM indicators").fetchone()[0])
    LOGGER.info("updated %s as-of scalar indicator rows", updated_scalars)

    base_rate_rows = 0
    for index, ticker in enumerate(active_tickers, start=1):
        LOGGER.info("base rates %s/%s %s", index, len(active_tickers), ticker)
        base_rate_rows += int(base_rates.compute_all(con, ticker) or 0)

    matches = int(classifier.run_today(con, as_of) or 0) if run_classifier else 0
    return indicator_rows, base_rate_rows, matches


def _trailing_63d_map(con: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, float]:
    rows = con.execute(
        """
        WITH hist AS (
            SELECT
                o.ticker,
                o.date,
                o.close,
                row_number() OVER (PARTITION BY o.ticker ORDER BY o.date) AS rn
            FROM ohlcv o
            JOIN replay_active_tickers t USING (ticker)
            WHERE o.date <= ?
        ),
        latest AS (
            SELECT * FROM hist WHERE date = ?
        ),
        prior AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - ?
        )
        SELECT
            l.ticker,
            ((l.close / NULLIF(p.close, 0)) - 1.0) * 100.0 AS trailing_return_pct
        FROM latest l
        JOIN prior p USING (ticker)
        WHERE isfinite(l.close) AND isfinite(p.close) AND p.close > 0
        """,
        [as_of, as_of, TRAILING_BASELINE_DAYS],
    ).fetchall()
    return {str(ticker): float(ret) for ticker, ret in rows if ret is not None}


def _median_turnover_20d_map(con: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, float]:
    rows = con.execute(
        """
        WITH ranked AS (
            SELECT
                o.ticker,
                o.close,
                o.volume,
                row_number() OVER (PARTITION BY o.ticker ORDER BY o.date DESC) AS rn
            FROM ohlcv o
            JOIN replay_active_tickers t USING (ticker)
            WHERE o.date <= ?
        )
        SELECT ticker, median(close * volume) / 1e7 AS median_turnover_20d_cr
        FROM ranked
        WHERE rn <= 20
        GROUP BY ticker
        """,
        [as_of],
    ).fetchall()
    return {str(ticker): float(v) for ticker, v in rows if v is not None}


def _close_as_of_map(con: duckdb.DuckDBPyConnection, as_of: date) -> dict[str, float]:
    rows = con.execute(
        """
        SELECT o.ticker, o.close
        FROM ohlcv o
        JOIN replay_active_tickers t USING (ticker)
        WHERE o.date = ?
        """,
        [as_of],
    ).fetchall()
    return {str(ticker): float(close) for ticker, close in rows if close is not None}


def top_model_picks(
    con: duckdb.DuckDBPyConnection,
    as_of: date,
    top_n: int,
) -> list[Pick]:
    trailing = _trailing_63d_map(con, as_of)
    turnover = _median_turnover_20d_map(con, as_of)
    closes = _close_as_of_map(con, as_of)
    rows = con.execute(
        """
        WITH ranked AS (
            SELECT
                ticker,
                setup_name,
                score,
                notes,
                row_number() OVER (
                    PARTITION BY ticker
                    ORDER BY score DESC NULLS LAST, setup_name ASC
                ) AS ticker_rank
            FROM setup_matches
            WHERE as_of_date = ?
        )
        SELECT ticker, setup_name, score, notes
        FROM ranked
        WHERE ticker_rank = 1
        ORDER BY score DESC NULLS LAST, ticker ASC, setup_name ASC
        LIMIT ?
        """,
        [as_of, top_n],
    ).fetchall()
    return [
        Pick(
            rank=i,
            ticker=str(ticker),
            setup_name=str(setup_name) if setup_name is not None else None,
            score=_finite_float(score),
            close_as_of=closes.get(str(ticker)),
            trailing_63d_return_pct=trailing.get(str(ticker)),
            median_turnover_20d_cr=turnover.get(str(ticker)),
            notes=str(notes) if notes else None,
        )
        for i, (ticker, setup_name, score, notes) in enumerate(rows, start=1)
    ]


def top_baseline_picks(
    con: duckdb.DuckDBPyConnection,
    as_of: date,
    top_n: int,
) -> list[Pick]:
    turnover = _median_turnover_20d_map(con, as_of)
    closes = _close_as_of_map(con, as_of)
    rows = con.execute(
        """
        WITH hist AS (
            SELECT
                o.ticker,
                o.date,
                o.close,
                row_number() OVER (PARTITION BY o.ticker ORDER BY o.date) AS rn
            FROM ohlcv o
            JOIN replay_active_tickers t USING (ticker)
            WHERE o.date <= ?
        ),
        latest AS (
            SELECT * FROM hist WHERE date = ?
        ),
        prior AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - ?
        )
        SELECT
            l.ticker,
            ((l.close / NULLIF(p.close, 0)) - 1.0) * 100.0 AS trailing_return_pct
        FROM latest l
        JOIN prior p USING (ticker)
        WHERE p.close > 0
          AND isfinite(l.close)
          AND isfinite(p.close)
        ORDER BY trailing_return_pct DESC, l.ticker ASC
        LIMIT ?
        """,
        [as_of, as_of, TRAILING_BASELINE_DAYS, top_n],
    ).fetchall()
    return [
        Pick(
            rank=i,
            ticker=str(ticker),
            setup_name="naive_trailing_63d",
            score=_finite_float(trailing),
            close_as_of=closes.get(str(ticker)),
            trailing_63d_return_pct=_finite_float(trailing),
            median_turnover_20d_cr=turnover.get(str(ticker)),
            notes="Ranked by trailing 63 trading-day return as of replay date.",
        )
        for i, (ticker, trailing) in enumerate(rows, start=1)
    ]


def _series_from_source(
    source: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of: date,
) -> list[tuple[date, float]]:
    rows = source.execute(
        """
        SELECT date, close
        FROM ohlcv
        WHERE ticker = ? AND date >= ?
        ORDER BY date ASC
        """,
        [ticker, as_of],
    ).fetchall()
    return [(d, float(close)) for d, close in rows if close is not None]


def _return_at_horizon(
    source: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of: date,
    horizon: int,
) -> tuple[bool, float | None, date | None, float | None, str | None]:
    series = _series_from_source(source, ticker, as_of)
    if not series or series[0][0] != as_of:
        return False, None, None, None, "missing entry close on replay date"
    if len(series) <= horizon:
        return False, series[0][1], None, None, "forward horizon not fully observable"
    entry_close = series[0][1]
    exit_date, exit_close = series[horizon]
    if entry_close <= 0:
        return False, entry_close, exit_date, exit_close, "entry close is non-positive"
    ret = (exit_close / entry_close - 1.0) * 100.0
    return True, entry_close, exit_date, exit_close, ret


def forward_returns_for_picks(
    source: duckdb.DuckDBPyConnection,
    picks: list[Pick],
    as_of: date,
    horizons: tuple[int, ...],
) -> dict[str, list[ForwardReturn]]:
    out: dict[str, list[ForwardReturn]] = {str(h): [] for h in horizons}
    benchmark_cache: dict[
        int, tuple[bool, float | None, date | None, float | None, str | None]
    ] = {}
    for horizon in horizons:
        benchmark_cache[horizon] = _return_at_horizon(source, BENCHMARK_TICKER, as_of, horizon)
        bench_available, _, _, _, bench_return_or_reason = benchmark_cache[horizon]
        benchmark_return = bench_return_or_reason if bench_available else None
        for pick in picks:
            available, entry_close, exit_date, exit_close, ret_or_reason = _return_at_horizon(
                source,
                pick.ticker,
                as_of,
                horizon,
            )
            ret = ret_or_reason if available else None
            excess = (
                float(ret) - float(benchmark_return)
                if ret is not None and benchmark_return is not None
                else None
            )
            reason = None if available else str(ret_or_reason)
            out[str(horizon)].append(
                ForwardReturn(
                    ticker=pick.ticker,
                    horizon_days=horizon,
                    available=available,
                    entry_date=as_of.isoformat(),
                    entry_close=entry_close,
                    exit_date=exit_date.isoformat() if exit_date else None,
                    exit_close=exit_close,
                    return_pct=float(ret) if ret is not None else None,
                    benchmark_return_pct=float(benchmark_return)
                    if benchmark_return is not None
                    else None,
                    excess_vs_benchmark_pct=excess,
                    reason=reason,
                )
            )
    return out


def summarize_forward_returns(
    forward: dict[str, list[ForwardReturn]],
) -> list[BasketSummary]:
    summaries: list[BasketSummary] = []
    for horizon_key in sorted(forward, key=lambda h: int(h)):
        rows = forward[horizon_key]
        returns = [r.return_pct for r in rows if r.return_pct is not None]
        excess = [r.excess_vs_benchmark_pct for r in rows if r.excess_vs_benchmark_pct is not None]
        benchmark_values = [
            r.benchmark_return_pct for r in rows if r.benchmark_return_pct is not None
        ]
        summaries.append(
            BasketSummary(
                horizon_days=int(horizon_key),
                n_available=len(returns),
                n_missing=len(rows) - len(returns),
                mean_return_pct=float(np.mean(returns)) if returns else None,
                median_return_pct=float(np.median(returns)) if returns else None,
                win_rate_pct=float(np.mean([r > 0 for r in returns]) * 100.0) if returns else None,
                benchmark_return_pct=benchmark_values[0] if benchmark_values else None,
                mean_excess_vs_benchmark_pct=float(np.mean(excess)) if excess else None,
            )
        )
    return summaries


def _basket_by_name(result: ReplayResult, name: str) -> BasketResult | None:
    return next((basket for basket in result.baskets if basket.name == name), None)


def _summary_by_horizon(basket: BasketResult) -> dict[int, BasketSummary]:
    return {summary.horizon_days: summary for summary in basket.summaries}


def _alpha_counts(basket: BasketResult, horizon: int) -> tuple[int, int]:
    rows = basket.forward_returns.get(str(horizon), [])
    observed = [
        row.excess_vs_benchmark_pct
        for row in rows
        if row.excess_vs_benchmark_pct is not None
    ]
    positives = [value for value in observed if value > 0]
    return len(positives), len(observed)


def compare_against_naive_baseline(result: ReplayResult) -> list[BaselineComparison]:
    screener = _basket_by_name(result, PRIMARY_BASKET_NAME)
    naive = _basket_by_name(result, NAIVE_BASKET_NAME)
    if screener is None or naive is None:
        return []

    screener_summaries = _summary_by_horizon(screener)
    naive_summaries = _summary_by_horizon(naive)
    horizons = sorted(set(screener_summaries) | set(naive_summaries))

    comparisons: list[BaselineComparison] = []
    for horizon in horizons:
        screener_summary = screener_summaries.get(horizon)
        naive_summary = naive_summaries.get(horizon)
        screener_excess = (
            screener_summary.mean_excess_vs_benchmark_pct if screener_summary else None
        )
        naive_excess = naive_summary.mean_excess_vs_benchmark_pct if naive_summary else None
        alpha_vs_naive = (
            screener_excess - naive_excess
            if screener_excess is not None and naive_excess is not None
            else None
        )
        screener_positive, screener_observed = _alpha_counts(screener, horizon)
        naive_positive, naive_observed = _alpha_counts(naive, horizon)
        comparisons.append(
            BaselineComparison(
                horizon_days=horizon,
                screener_basket=screener.name,
                naive_basket=naive.name,
                screener_n_available=screener_summary.n_available
                if screener_summary
                else 0,
                naive_n_available=naive_summary.n_available if naive_summary else 0,
                screener_mean_return_pct=screener_summary.mean_return_pct
                if screener_summary
                else None,
                naive_mean_return_pct=naive_summary.mean_return_pct
                if naive_summary
                else None,
                screener_mean_excess_vs_benchmark_pct=screener_excess,
                naive_mean_excess_vs_benchmark_pct=naive_excess,
                alpha_vs_naive_pct=alpha_vs_naive,
                screener_positive_alpha_vs_nifty_count=screener_positive,
                screener_observable_alpha_count=screener_observed,
                naive_positive_alpha_vs_nifty_count=naive_positive,
                naive_observable_alpha_count=naive_observed,
            )
        )
    return comparisons


def build_gate_summary(
    results: list[ReplayResult],
    *,
    horizon: int = 21,
    screener_basket_name: str = PRIMARY_BASKET_NAME,
    naive_basket_name: str = NAIVE_BASKET_NAME,
) -> GateSummary:
    positive_alpha = 0
    observed_alpha = 0
    alpha_vs_naive_values: list[float] = []
    leader_dates: defaultdict[str, list[str]] = defaultdict(list)
    leader_ranks: defaultdict[str, list[int]] = defaultdict(list)

    for result in results:
        screener = _basket_by_name(result, screener_basket_name)
        if screener is not None:
            positive, observed = _alpha_counts(screener, horizon)
            positive_alpha += positive
            observed_alpha += observed
            for pick in screener.picks:
                leader_dates[pick.ticker].append(result.as_of_date)
                leader_ranks[pick.ticker].append(pick.rank)

        comparison = next(
            (
                item
                for item in result.baseline_comparisons
                if item.horizon_days == horizon
                and item.screener_basket == screener_basket_name
                and item.naive_basket == naive_basket_name
            ),
            None,
        )
        if comparison and comparison.alpha_vs_naive_pct is not None:
            alpha_vs_naive_values.append(comparison.alpha_vs_naive_pct)

    persistent = [
        PersistentLeader(
            ticker=ticker,
            appearances=len(dates),
            dates=dates,
            ranks=leader_ranks[ticker],
        )
        for ticker, dates in leader_dates.items()
        if len(dates) >= 2
    ]
    persistent.sort(key=lambda item: (-item.appearances, item.ticker))

    positive_rate = (
        float(positive_alpha / observed_alpha * 100.0) if observed_alpha else None
    )
    avg_alpha_vs_naive = (
        float(np.mean(alpha_vs_naive_values)) if alpha_vs_naive_values else None
    )
    return GateSummary(
        horizon_days=horizon,
        screener_basket=screener_basket_name,
        naive_basket=naive_basket_name,
        observable_positive_alpha_count=positive_alpha,
        observable_alpha_count=observed_alpha,
        positive_alpha_rate_pct=positive_rate,
        average_alpha_vs_naive_pct=avg_alpha_vs_naive,
        compared_date_count=len(alpha_vs_naive_values),
        persistent_leaders_count=len(persistent),
        persistent_leaders=persistent,
    )


def _benchmark_above_200dma(con: duckdb.DuckDBPyConnection, as_of: date) -> bool | None:
    rows = con.execute(
        """
        SELECT close
        FROM ohlcv
        WHERE ticker = ? AND date <= ?
        ORDER BY date DESC
        LIMIT 200
        """,
        [BENCHMARK_TICKER, as_of],
    ).fetchall()
    if len(rows) < 200:
        return None
    closes = [float(r[0]) for r in rows if r[0] is not None]
    if len(closes) < 200:
        return None
    return bool(closes[0] > float(np.mean(closes)))


def run_replay_for_date(
    source: duckdb.DuckDBPyConnection,
    source_db: Path,
    requested_date: date,
    *,
    top_n: int,
    horizons: tuple[int, ...],
) -> ReplayResult:
    as_of = resolve_trading_day(source, requested_date)
    active = active_universe_tickers(source, as_of)
    support = [
        ticker
        for ticker in support_tickers(active)
        if ticker in _fetch_all_tickers_with_data(source, as_of)
    ]
    warnings: list[str] = []
    if as_of != requested_date:
        warnings.append(
            f"requested date {requested_date.isoformat()} is not a trading day; "
            f"using {as_of.isoformat()}"
        )
    if not active:
        raise RuntimeError(f"no active PIT tickers with source data for {as_of.isoformat()}")

    replay = build_replay_db(source_db, as_of, active, support)
    try:
        replay_rows = replay.execute("SELECT count(*) FROM ohlcv").fetchone()[0]
        indicator_rows, base_rate_rows, setup_matches = run_current_pipeline(
            replay,
            active,
            support,
            as_of,
        )
        model_picks = top_model_picks(replay, as_of, top_n)
        baseline_picks = top_baseline_picks(replay, as_of, top_n)

        baskets: list[BasketResult] = []
        for name, picks in (
            (PRIMARY_BASKET_NAME, model_picks),
            (NAIVE_BASKET_NAME, baseline_picks),
        ):
            forward = forward_returns_for_picks(source, picks, as_of, horizons)
            baskets.append(
                BasketResult(
                    name=name,
                    picks=picks,
                    forward_returns=forward,
                    summaries=summarize_forward_returns(forward),
                )
            )
        result = ReplayResult(
            requested_date=requested_date.isoformat(),
            as_of_date=as_of.isoformat(),
            active_universe_count=len(active),
            replay_ohlcv_rows=int(replay_rows),
            indicator_rows=int(indicator_rows),
            base_rate_rows=int(base_rate_rows),
            setup_matches_count=int(setup_matches),
            benchmark_above_200dma=_benchmark_above_200dma(replay, as_of),
            baskets=baskets,
            warnings=warnings,
        )
        result.baseline_comparisons = compare_against_naive_baseline(result)
        return result
    finally:
        replay.close()


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "NA"
    return f"{value:+.2f}%"


def _fmt_num(value: float | None, places: int = 2) -> str:
    if value is None:
        return "NA"
    return f"{value:.{places}f}"


def write_markdown_report(
    path: Path,
    *,
    generated_at: datetime,
    source_db: Path,
    results: list[ReplayResult],
    gate_summary: GateSummary | None = None,
    date_selection: dict[str, Any] | None = None,
) -> None:
    gate_summary = gate_summary or build_gate_summary(results)
    lines: list[str] = []
    lines.append("# Replay Baseline Validation")
    lines.append("")
    lines.append(f"Generated at: `{generated_at.isoformat()}`")
    lines.append(f"Source DB: `{source_db}`")
    if date_selection:
        lines.append(f"Date selection: `{json.dumps(_json_safe(date_selection), sort_keys=True)}`")
    lines.append("")
    lines.append(
        "Selection uses an isolated replay database truncated to `ohlcv.date <= as_of`. "
        "Forward rows are read only after selection to measure realized returns."
    )
    lines.append("")
    lines.append("## Anti-Bias Guards")
    lines.append("")
    lines.append(
        "- No future indicators: replay indicators, base rates, and setup matches are "
        "computed inside the replay DB after truncating OHLCV to the as-of date."
    )
    lines.append(
        "- No parameter tuning: this report runs the current fixed screener and the fixed "
        "naive trailing-63d baseline across the requested dates; dates should be chosen "
        "systematically, not after looking at outcomes."
    )
    lines.append(
        "- PIT limitations: point-in-time Nifty 500 membership is used when the source DB "
        "has `nifty500_membership`; otherwise the fallback active universe is based on "
        "`ticker_state` availability and may retain survivorship bias."
    )
    lines.append("")
    lines.append("## Gate Summary")
    lines.append("")
    lines.append(
        f"- Observable {gate_summary.horizon_days}d positive alpha vs Nifty: "
        f"{gate_summary.observable_positive_alpha_count}/"
        f"{gate_summary.observable_alpha_count} "
        f"({_fmt_pct(gate_summary.positive_alpha_rate_pct)})."
    )
    lines.append(
        f"- Average {gate_summary.horizon_days}d alpha vs naive baseline: "
        f"{_fmt_pct(gate_summary.average_alpha_vs_naive_pct)} "
        f"across {gate_summary.compared_date_count} comparable replay dates."
    )
    if gate_summary.persistent_leaders:
        leaders = ", ".join(
            f"{leader.ticker} ({leader.appearances}x: {', '.join(leader.dates)})"
            for leader in gate_summary.persistent_leaders
        )
        lines.append(
            f"- Persistent leaders appearing 2+ times: "
            f"{gate_summary.persistent_leaders_count} - {leaders}."
        )
    else:
        lines.append("- Persistent leaders appearing 2+ times: 0.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| As-of | Basket | H | N | Mean | Median | Win | Nifty | Mean excess |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for result in results:
        for basket in result.baskets:
            for summary in basket.summaries:
                lines.append(
                    "| "
                    f"{result.as_of_date} | {basket.name} | {summary.horizon_days} | "
                    f"{summary.n_available}/{summary.n_available + summary.n_missing} | "
                    f"{_fmt_pct(summary.mean_return_pct)} | "
                    f"{_fmt_pct(summary.median_return_pct)} | "
                    f"{_fmt_pct(summary.win_rate_pct)} | "
                    f"{_fmt_pct(summary.benchmark_return_pct)} | "
                    f"{_fmt_pct(summary.mean_excess_vs_benchmark_pct)} |"
                )
    lines.append("")
    lines.append("## Screener vs Naive")
    lines.append("")
    lines.append(
        "| As-of | H | Screener N | Naive N | Screener mean | Naive mean | "
        "Screener alpha | Naive alpha | Alpha vs naive | Pos alpha |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for result in results:
        for comparison in result.baseline_comparisons:
            lines.append(
                "| "
                f"{result.as_of_date} | {comparison.horizon_days} | "
                f"{comparison.screener_n_available} | {comparison.naive_n_available} | "
                f"{_fmt_pct(comparison.screener_mean_return_pct)} | "
                f"{_fmt_pct(comparison.naive_mean_return_pct)} | "
                f"{_fmt_pct(comparison.screener_mean_excess_vs_benchmark_pct)} | "
                f"{_fmt_pct(comparison.naive_mean_excess_vs_benchmark_pct)} | "
                f"{_fmt_pct(comparison.alpha_vs_naive_pct)} | "
                f"{comparison.screener_positive_alpha_vs_nifty_count}/"
                f"{comparison.screener_observable_alpha_count} |"
            )
    lines.append("")

    for result in results:
        lines.append(f"## {result.as_of_date}")
        lines.append("")
        if result.warnings:
            for warning in result.warnings:
                lines.append(f"- Warning: {warning}")
            lines.append("")
        lines.append(
            f"Active PIT tickers: {result.active_universe_count}; "
            f"replay OHLCV rows: {result.replay_ohlcv_rows}; "
            f"indicator rows available: {result.indicator_rows}; "
            f"base-rate rows computed: {result.base_rate_rows}; "
            f"setup matches: {result.setup_matches_count}; "
            f"Nifty above 200DMA: {result.benchmark_above_200dma}."
        )
        lines.append("")
        for basket in result.baskets:
            lines.append(f"### {basket.name}")
            lines.append("")
            lines.append(
                "| Rank | Ticker | Setup | Score | 63d trail | Turnover cr | 5d | 10d | 21d |"
            )
            lines.append("|---:|---|---|---:|---:|---:|---:|---:|---:|")
            returns_by_h = {
                int(h): {r.ticker: r for r in values}
                for h, values in basket.forward_returns.items()
            }
            for pick in basket.picks:
                r5 = returns_by_h.get(5, {}).get(pick.ticker)
                r10 = returns_by_h.get(10, {}).get(pick.ticker)
                r21 = returns_by_h.get(21, {}).get(pick.ticker)
                lines.append(
                    "| "
                    f"{pick.rank} | {pick.ticker} | {pick.setup_name or ''} | "
                    f"{_fmt_num(pick.score)} | "
                    f"{_fmt_pct(pick.trailing_63d_return_pct)} | "
                    f"{_fmt_num(pick.median_turnover_20d_cr)} | "
                    f"{_fmt_pct(r5.return_pct if r5 else None)} | "
                    f"{_fmt_pct(r10.return_pct if r10 else None)} | "
                    f"{_fmt_pct(r21.return_pct if r21 else None)} |"
                )
            lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv_summary(path: Path, results: list[ReplayResult]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "as_of_date",
                "basket",
                "horizon_days",
                "n_available",
                "n_missing",
                "mean_return_pct",
                "median_return_pct",
                "win_rate_pct",
                "benchmark_return_pct",
                "mean_excess_vs_benchmark_pct",
                "basket_role",
                "naive_basket",
                "naive_mean_return_pct",
                "naive_mean_excess_vs_benchmark_pct",
                "alpha_vs_naive_pct",
                "positive_alpha_vs_nifty_count",
                "observable_alpha_count",
                "naive_positive_alpha_vs_nifty_count",
                "naive_observable_alpha_count",
            ]
        )
        for result in results:
            comparison_by_horizon = {
                comparison.horizon_days: comparison
                for comparison in result.baseline_comparisons
            }
            for basket in result.baskets:
                for summary in basket.summaries:
                    role = "other"
                    if basket.name == PRIMARY_BASKET_NAME:
                        role = "screener"
                    elif basket.name == NAIVE_BASKET_NAME:
                        role = "naive_baseline"

                    comparison = comparison_by_horizon.get(summary.horizon_days)
                    positive_alpha_count = None
                    observable_alpha_count = None
                    naive_positive_count = None
                    naive_observable_count = None
                    alpha_vs_naive = None
                    naive_mean_return = None
                    naive_mean_excess = None
                    naive_basket = None
                    if comparison is not None:
                        naive_basket = comparison.naive_basket
                        naive_mean_return = comparison.naive_mean_return_pct
                        naive_mean_excess = comparison.naive_mean_excess_vs_benchmark_pct
                        naive_positive_count = comparison.naive_positive_alpha_vs_nifty_count
                        naive_observable_count = comparison.naive_observable_alpha_count
                        if role == "screener":
                            alpha_vs_naive = comparison.alpha_vs_naive_pct
                            positive_alpha_count = (
                                comparison.screener_positive_alpha_vs_nifty_count
                            )
                            observable_alpha_count = comparison.screener_observable_alpha_count
                        elif role == "naive_baseline":
                            alpha_vs_naive = 0.0
                            positive_alpha_count = comparison.naive_positive_alpha_vs_nifty_count
                            observable_alpha_count = comparison.naive_observable_alpha_count

                    writer.writerow(
                        [
                            result.as_of_date,
                            basket.name,
                            summary.horizon_days,
                            summary.n_available,
                            summary.n_missing,
                            summary.mean_return_pct,
                            summary.median_return_pct,
                            summary.win_rate_pct,
                            summary.benchmark_return_pct,
                            summary.mean_excess_vs_benchmark_pct,
                            role,
                            naive_basket,
                            naive_mean_return,
                            naive_mean_excess,
                            alpha_vs_naive,
                            positive_alpha_count,
                            observable_alpha_count,
                            naive_positive_count,
                            naive_observable_count,
                        ]
                    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay current screener pipeline against historical as-of dates.",
    )
    parser.add_argument("--db", type=Path, default=DB_PATH, help="Source DuckDB path.")
    date_group = parser.add_mutually_exclusive_group()
    date_group.add_argument(
        "--dates",
        nargs="+",
        type=_iso_date,
        default=None,
        help="Replay dates in YYYY-MM-DD form. Defaults to the curated four-date set.",
    )
    date_group.add_argument(
        "--monthly-months",
        type=int,
        default=None,
        help=(
            "Generate this many monthly replay dates ending at --monthly-end or the "
            "latest source trading day."
        ),
    )
    parser.add_argument(
        "--monthly-mode",
        choices=MONTHLY_MODES,
        default=MONTHLY_MODE_FIRST_TRADING_DAY,
        help=(
            "Monthly replay date rule: first trading day of each month, or first "
            "trading day on/after the first Monday."
        ),
    )
    parser.add_argument(
        "--monthly-end",
        type=_iso_date,
        default=None,
        help="Latest date considered when generating monthly replay dates.",
    )
    parser.add_argument(
        "--horizons",
        nargs="+",
        type=int,
        default=list(DEFAULT_HORIZONS),
        help="Forward-return horizons in trading days.",
    )
    parser.add_argument("--top-n", type=int, default=5, help="Basket size.")
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DATA_DIR / "reports",
        help="Directory for Markdown/JSON/CSV outputs.",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose logging.")
    return parser.parse_args(argv)


def resolve_requested_dates(
    source: duckdb.DuckDBPyConnection,
    args: argparse.Namespace,
) -> tuple[list[date], dict[str, Any]]:
    if args.monthly_months is not None:
        replay_dates = monthly_replay_dates(
            source,
            months=int(args.monthly_months),
            mode=str(args.monthly_mode),
            end_date=args.monthly_end,
        )
        return replay_dates, {
            "kind": "monthly",
            "months": int(args.monthly_months),
            "mode": str(args.monthly_mode),
            "end_date": args.monthly_end.isoformat() if args.monthly_end else None,
            "selected_dates": [value.isoformat() for value in replay_dates],
        }

    replay_dates = list(args.dates) if args.dates else list(DEFAULT_REPLAY_DATES)
    return replay_dates, {
        "kind": "explicit" if args.dates else "default",
        "selected_dates": [value.isoformat() for value in replay_dates],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    warnings.filterwarnings("ignore", category=FutureWarning, module=r"app\.signals\.base_rates")
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    source_db = args.db.resolve()
    if not source_db.exists():
        raise FileNotFoundError(f"source DB not found: {source_db}")

    args.report_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(UTC)
    stamp = generated_at.strftime("%Y%m%d-%H%M%S")

    results: list[ReplayResult] = []
    date_selection: dict[str, Any] = {}
    source = duckdb.connect(str(source_db), read_only=True)
    try:
        replay_dates, date_selection = resolve_requested_dates(source, args)
        for replay_date in replay_dates:
            LOGGER.warning("running replay for %s", replay_date.isoformat())
            results.append(
                run_replay_for_date(
                    source,
                    source_db,
                    replay_date,
                    top_n=int(args.top_n),
                    horizons=tuple(int(h) for h in args.horizons),
                )
            )
    finally:
        source.close()

    gate_summary = build_gate_summary(results)

    md_path = args.report_dir / f"replay_baseline_validation_{stamp}.md"
    json_path = args.report_dir / f"replay_baseline_validation_{stamp}.json"
    csv_path = args.report_dir / f"replay_baseline_validation_{stamp}.csv"

    write_markdown_report(
        md_path,
        generated_at=generated_at,
        source_db=source_db,
        results=results,
        gate_summary=gate_summary,
        date_selection=date_selection,
    )
    write_csv_summary(csv_path, results)
    payload = {
        "generated_at": generated_at.isoformat(),
        "source_db": str(source_db),
        "date_selection": _json_safe(date_selection),
        "method": (
            "Per-date in-memory replay DB with OHLCV truncated to as_of; current "
            "indicator/base-rate/classifier modules run inside replay DB; source "
            "future rows used only for realized forward returns."
        ),
        "anti_bias_guards": [
            "No future indicators: indicators, base rates, and setup matches are recomputed "
            "inside an as-of-truncated replay DB. The screener basket uses "
            "the active watchlist templates and raw template scores.",
            "No parameter tuning: current fixed screener parameters are compared with a fixed "
            "trailing-63d naive baseline across the requested date set.",
            "PIT limitations: nifty500_membership is used when present; ticker_state fallback "
            "can retain survivorship bias.",
        ],
        "gate_summary": _json_safe(asdict(gate_summary)),
        "results": [_json_safe(asdict(result)) for result in results],
    }
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    print(f"wrote {md_path}")
    print(f"wrote {json_path}")
    print(f"wrote {csv_path}")
    print(
        f"gate {gate_summary.horizon_days}d: "
        f"{gate_summary.observable_positive_alpha_count}/"
        f"{gate_summary.observable_alpha_count} positive alpha vs Nifty; "
        f"avg alpha vs naive={_fmt_pct(gate_summary.average_alpha_vs_naive_pct)}; "
        f"persistent leaders={gate_summary.persistent_leaders_count}"
    )
    for result in results:
        print(f"{result.as_of_date}:")
        for basket in result.baskets:
            summary_bits = ", ".join(
                f"{s.horizon_days}d mean={_fmt_pct(s.mean_return_pct)} "
                f"excess={_fmt_pct(s.mean_excess_vs_benchmark_pct)}"
                for s in basket.summaries
            )
            print(f"  {basket.name}: {summary_bits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
