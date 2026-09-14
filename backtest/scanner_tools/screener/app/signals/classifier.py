"""Daily setup classifier.

Builds a context dict for each ticker on ``as_of_date``, runs setup templates,
and persists the selected watchlist templates into ``setup_matches``.
Idempotent for any given ``as_of_date``.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from datetime import date
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from app.signals.setups import (
    SETUP_REGISTRY,
    WATCHLIST_TEMPLATE_NAMES,
    SetupMatch,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    import duckdb

logger = logging.getLogger(__name__)

_MOMENTUM_RANK_CACHE: dict[
    tuple[int, date, tuple[str, ...] | None], dict[str, tuple[float, float]]
] = {}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _fetch_df(cursor: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Safe DataFrame materialization (see base_rates._fetch_df for context)."""
    rows = cursor.fetchall()
    cols = [c[0] for c in cursor.description] if cursor.description else []
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows, columns=cols)


def _resolve_as_of_date(con: duckdb.DuckDBPyConnection, as_of_date: date | None) -> date | None:
    if as_of_date is not None:
        return as_of_date
    row = con.execute("SELECT max(date) FROM indicators").fetchone()
    if not row or row[0] is None:
        return None
    val = row[0]
    return val if isinstance(val, date) else pd.to_datetime(val).date()


def _eligible_tickers(con: duckdb.DuckDBPyConnection, as_of_date: date) -> list[str]:
    """Active universe tickers whose ticker_state.last_date matches ``as_of_date``."""
    from app.universe import get_universe

    universe = get_universe()
    universe_tickers = {entry["ticker"] for entry in universe}
    sector_indices = {
        entry["sector_index"] for entry in universe if entry.get("sector_index")
    }
    rows = con.execute(
        "SELECT ticker FROM ticker_state WHERE last_date = ? ORDER BY ticker",
        [as_of_date],
    ).fetchall()
    raw_tickers = [r[0] for r in rows]
    tickers = [ticker for ticker in raw_tickers if ticker in universe_tickers]
    if tickers:
        return tickers
    if raw_tickers:
        return [
            ticker
            for ticker in raw_tickers
            if ticker not in sector_indices
            and not ticker.startswith("^")
            and not ticker.startswith("NIFTY_")
        ]
    # Fallback: any ticker with an indicator row for this date.
    rows = con.execute(
        "SELECT DISTINCT ticker FROM indicators WHERE date = ? ORDER BY ticker",
        [as_of_date],
    ).fetchall()
    raw_tickers = [r[0] for r in rows]
    tickers = [ticker for ticker in raw_tickers if ticker in universe_tickers]
    if tickers:
        return tickers
    return [
        ticker
        for ticker in raw_tickers
        if ticker not in sector_indices
        and not ticker.startswith("^")
        and not ticker.startswith("NIFTY_")
    ]


def _load_indicator_row(
    con: duckdb.DuckDBPyConnection, ticker: str, as_of_date: date
) -> dict[str, Any] | None:
    cur = con.execute(
        "SELECT * FROM indicators WHERE ticker = ? AND date = ?",
        [ticker, as_of_date],
    )
    df = _fetch_df(cur)
    if df.empty:
        return None
    return df.iloc[0].to_dict()


def _inject_rs_rank(
    con: duckdb.DuckDBPyConnection,
    indicator_row: dict[str, Any],
    ticker: str,
    as_of_date: date,
) -> None:
    """Attach same-date cross-sectional RS rank fields to an indicator row."""
    rows = con.execute(
        """
        SELECT ticker, rs_vs_nifty_63d
        FROM indicators
        WHERE date = ?
          AND rs_vs_nifty_63d IS NOT NULL
        """,
        [as_of_date],
    ).fetchall()
    values: list[tuple[str, float]] = [
        (str(row[0]), float(row[1])) for row in rows if row[0] is not None and row[1] is not None
    ]
    if not values:
        indicator_row["rs_quartile"] = None
        indicator_row["rs_percentile"] = None
        return

    values.sort(key=lambda item: item[1], reverse=True)
    n = len(values)
    ranks = {name: idx for idx, (name, _) in enumerate(values)}
    rank = ranks.get(ticker)
    if rank is None:
        indicator_row["rs_quartile"] = None
        indicator_row["rs_percentile"] = None
        return

    percentile = 1.0 - (rank / max(n - 1, 1))
    quartile = min(4, int(rank / max(n, 1) * 4) + 1)
    indicator_row["rs_percentile"] = percentile
    indicator_row["rs_quartile"] = quartile


def _table_exists(con: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
        [table_name],
    ).fetchone()
    return bool(row and row[0])


def _momentum_63d_rank_map(
    con: duckdb.DuckDBPyConnection,
    as_of_date: date,
    active_tickers: Iterable[str] | None = None,
) -> dict[str, tuple[float, float]]:
    """Return ticker -> (63d_return_pct, same-date percentile), best ~= 1.0."""
    active_key = tuple(sorted(set(active_tickers))) if active_tickers is not None else None
    cache_key = (id(con), as_of_date, active_key)
    cached = _MOMENTUM_RANK_CACHE.get(cache_key)
    if cached is not None:
        return cached

    join_active = ""
    if _table_exists(con, "replay_active_tickers"):
        join_active = "JOIN replay_active_tickers t USING (ticker)"

    rows = con.execute(
        f"""
        WITH hist AS (
            SELECT
                o.ticker,
                o.date,
                o.close,
                row_number() OVER (PARTITION BY o.ticker ORDER BY o.date) AS rn
            FROM ohlcv o
            {join_active}
            WHERE o.date <= ?
              AND o.ticker NOT LIKE '^%'
              AND o.ticker NOT LIKE 'NIFTY_%'
        ),
        latest AS (
            SELECT * FROM hist WHERE date = ?
        ),
        prior AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - 63
        )
        SELECT
            l.ticker,
            ((l.close / NULLIF(p.close, 0)) - 1.0) * 100.0 AS ret_63d
        FROM latest l
        JOIN prior p USING (ticker)
        WHERE isfinite(l.close)
          AND isfinite(p.close)
          AND p.close > 0
        """,
        [as_of_date, as_of_date],
    ).fetchall()
    values = [
        (str(ticker), float(ret))
        for ticker, ret in rows
        if ticker is not None and ret is not None and np.isfinite(float(ret))
    ]
    if active_key is not None:
        active_set = set(active_key)
        values = [(ticker, ret) for ticker, ret in values if ticker in active_set]
    values.sort(key=lambda item: item[1], reverse=True)
    n = len(values)
    out: dict[str, tuple[float, float]] = {}
    for rank, (ticker, ret) in enumerate(values):
        percentile = 1.0 - (rank / max(n - 1, 1))
        out[ticker] = (ret, percentile)
    _MOMENTUM_RANK_CACHE[cache_key] = out
    return out


def _inject_momentum_rank(
    con: duckdb.DuckDBPyConnection,
    indicator_row: dict[str, Any],
    ticker: str,
    as_of_date: date,
    rank_map: dict[str, tuple[float, float]] | None = None,
) -> None:
    ranks = rank_map if rank_map is not None else _momentum_63d_rank_map(con, as_of_date)
    value = ranks.get(ticker)
    if value is None:
        indicator_row["momentum_63d_return_pct"] = None
        indicator_row["momentum_63d_percentile"] = None
        return
    ret_63d, percentile = value
    indicator_row["momentum_63d_return_pct"] = ret_63d
    indicator_row["momentum_63d_percentile"] = percentile


def _load_yesterday_indicator(
    con: duckdb.DuckDBPyConnection, ticker: str, as_of_date: date
) -> dict[str, Any]:
    cur = con.execute(
        """
        SELECT * FROM indicators
        WHERE ticker = ? AND date < ?
        ORDER BY date DESC
        LIMIT 1
        """,
        [ticker, as_of_date],
    )
    df = _fetch_df(cur)
    if df.empty:
        return {}
    return df.iloc[0].to_dict()


def _load_today_ohlcv(
    con: duckdb.DuckDBPyConnection, ticker: str, as_of_date: date
) -> dict[str, Any] | None:
    cur = con.execute(
        "SELECT * FROM ohlcv WHERE ticker = ? AND date = ?",
        [ticker, as_of_date],
    )
    df = _fetch_df(cur)
    if df.empty:
        return None
    return df.iloc[0].to_dict()


def _load_recent(
    con: duckdb.DuckDBPyConnection,
    table: str,
    ticker: str,
    as_of_date: date,
    n: int = 100,
) -> pd.DataFrame:
    cur = con.execute(
        f"""
        SELECT * FROM {table}
        WHERE ticker = ? AND date <= ?
        ORDER BY date DESC
        LIMIT {int(n)}
        """,
        [ticker, as_of_date],
    )
    df = _fetch_df(cur)
    if df.empty:
        return df
    # Coerce numeric-ish OHLCV columns so downstream math doesn't trip on
    # object dtype.
    for col in ("open", "high", "low", "close", "volume", "rsi_14", "atr_14"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.sort_values("date").reset_index(drop=True)


def _load_base_rates(
    con: duckdb.DuckDBPyConnection, ticker: str
) -> dict[tuple[str, int], dict[str, Any]]:
    cur = con.execute(
        """
        SELECT setup_name, horizon_days, n_episodes, mean_return_pct,
               median_return_pct, win_rate_pct, std_pct
        FROM base_rates
        WHERE ticker = ?
        """,
        [ticker],
    )
    df = _fetch_df(cur)
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for _, row in df.iterrows():
        out[(row["setup_name"], int(row["horizon_days"]))] = row.to_dict()
    return out


def _load_pullback_profile(
    con: duckdb.DuckDBPyConnection, ticker: str
) -> dict[str, Any]:
    cur = con.execute(
        "SELECT * FROM pullback_profile WHERE ticker = ?",
        [ticker],
    )
    df = _fetch_df(cur)
    if df.empty:
        return {}
    return df.iloc[0].to_dict()


def _table_columns(con: duckdb.DuckDBPyConnection, table_name: str) -> set[str]:
    rows = con.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = ?
        """,
        [table_name],
    ).fetchall()
    return {str(row[0]) for row in rows}


def _setup_matches_has_historical_n(con: duckdb.DuckDBPyConnection) -> bool:
    return "historical_n_episodes" in _table_columns(con, "setup_matches")


def _refresh_setup_matches(
    con: duckdb.DuckDBPyConnection,
    as_of_date: date,
    payload: list[tuple[Any, ...]],
) -> None:
    """Atomically replace setup matches for one as-of date."""
    include_historical_n = _setup_matches_has_historical_n(con)
    con.execute("BEGIN TRANSACTION")
    try:
        if payload:
            if include_historical_n:
                con.executemany(
                    """
                    INSERT OR REPLACE INTO setup_matches
                        (as_of_date, ticker, setup_name, score,
                         historical_edge_pct, historical_win_rate_pct, notes,
                         historical_n_episodes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    payload,
                )
            else:
                con.executemany(
                    """
                    INSERT OR REPLACE INTO setup_matches
                        (as_of_date, ticker, setup_name, score,
                         historical_edge_pct, historical_win_rate_pct, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [row[:7] for row in payload],
                )
            con.execute("DROP TABLE IF EXISTS _setup_matches_refresh_keys")
            con.execute(
                """
                CREATE TEMPORARY TABLE _setup_matches_refresh_keys (
                    as_of_date DATE,
                    ticker VARCHAR,
                    setup_name VARCHAR
                )
                """
            )
            con.executemany(
                """
                INSERT INTO _setup_matches_refresh_keys
                    (as_of_date, ticker, setup_name)
                VALUES (?, ?, ?)
                """,
                [(row[0], row[1], row[2]) for row in payload],
            )
            con.execute(
                """
                DELETE FROM setup_matches
                WHERE as_of_date = ?
                  AND NOT EXISTS (
                      SELECT 1
                      FROM _setup_matches_refresh_keys k
                      WHERE k.as_of_date = setup_matches.as_of_date
                        AND k.ticker = setup_matches.ticker
                        AND k.setup_name = setup_matches.setup_name
                  )
                """,
                [as_of_date],
            )
            con.execute("DROP TABLE _setup_matches_refresh_keys")
        else:
            con.execute("DELETE FROM setup_matches WHERE as_of_date = ?", [as_of_date])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def _median_turnover_20d_cr(ohlcv_recent: pd.DataFrame) -> float:
    """Median 20d turnover in INR crore (1 crore = 1e7)."""
    if ohlcv_recent is None or len(ohlcv_recent) == 0:
        return 0.0
    last = ohlcv_recent.tail(20)
    turnover = (last["close"] * last["volume"]).astype(float)
    if turnover.empty:
        return 0.0
    median_inr = float(turnover.median())
    if not np.isfinite(median_inr):
        return 0.0
    return median_inr / 1e7


def _nifty_above_200dma(con: duckdb.DuckDBPyConnection, as_of_date: date) -> bool:
    """Return whether the benchmark close is above its 200-day SMA on ``as_of_date``.

    Uses ticker ``^NSEI``; returns ``True`` if data is unavailable so the
    classifier degrades gracefully.
    """
    cur = con.execute(
        """
        SELECT close FROM ohlcv
        WHERE ticker = ? AND date <= ?
        ORDER BY date DESC
        LIMIT 200
        """,
        ["^NSEI", as_of_date],
    )
    df = _fetch_df(cur)
    if df.empty or len(df) < 200:
        return True
    closes = pd.to_numeric(df["close"], errors="coerce")
    return bool(closes.iloc[0] > closes.mean())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _build_context(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of: date,
    *,
    nifty_up: bool | None = None,
    momentum_ranks: dict[str, tuple[float, float]] | None = None,
) -> dict[str, Any] | None:
    """Assemble the state dict each setup template consumes.

    Returns ``None`` if the ticker has no indicator or OHLCV row for the
    given date — caller should treat that as "no matches".
    """
    today_ind = _load_indicator_row(con, ticker, as_of)
    today_oh = _load_today_ohlcv(con, ticker, as_of)
    if today_ind is None or today_oh is None:
        return None
    _inject_rs_rank(con, today_ind, ticker, as_of)
    _inject_momentum_rank(con, today_ind, ticker, as_of, rank_map=momentum_ranks)
    yesterday_ind = _load_yesterday_indicator(con, ticker, as_of)
    ohlcv_recent = _load_recent(con, "ohlcv", ticker, as_of, n=300)
    indicators_recent = _load_recent(con, "indicators", ticker, as_of, n=100)
    base_rates = _load_base_rates(con, ticker)
    pullback_profile = _load_pullback_profile(con, ticker)
    median_turnover = _median_turnover_20d_cr(ohlcv_recent)
    nifty_flag = nifty_up if nifty_up is not None else _nifty_above_200dma(con, as_of)
    return {
        "ticker": ticker,
        "today_indicators": today_ind,
        "today_ohlcv": today_oh,
        "yesterday_indicators": yesterday_ind,
        "ohlcv_recent": ohlcv_recent,
        "indicators_recent": indicators_recent,
        "base_rates": base_rates,
        "pullback_profile": pullback_profile,
        "median_turnover_20d": median_turnover,
        "nifty_above_200dma": nifty_flag,
    }


def classify_today(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of_date: date | None = None,
) -> list[dict[str, Any]]:
    """Run every setup template for one ticker on ``as_of_date``.

    Returns a list of match dicts (see :class:`SetupMatch.to_dict`). The
    caller is responsible for filtering/persisting these rows. This function
    does **not** touch ``setup_matches`` itself, so it's safe to call from the
    API for ad-hoc debugging.

    Defensive: any individual setup that raises is logged and skipped — the
    rest of the setups still run.
    """
    resolved = _resolve_as_of_date(con, as_of_date)
    if resolved is None:
        return []
    for key in list(_MOMENTUM_RANK_CACHE):
        if key[0] == id(con) and key[1] == resolved:
            _MOMENTUM_RANK_CACHE.pop(key, None)

    ctx = _build_context(con, ticker, resolved)
    if ctx is None:
        return []

    matches: list[dict[str, Any]] = []
    for setup_name, setup_fn in SETUP_REGISTRY.items():
        try:
            match: SetupMatch | None = setup_fn(ctx)
        except Exception:
            logger.exception("Setup %s crashed for %s — skipping", setup_name, ticker)
            continue
        if match is None:
            continue
        matches.append(match.to_dict())
    return matches


def active_watchlist_template_names() -> tuple[str, ...]:
    """Return live watchlist templates, optionally overridden by env.

    ``NIFTY_ACTIVE_TEMPLATES=all`` is useful for local diagnostics. Production
    runs should keep this to the tested winner union.
    """
    raw = os.getenv("NIFTY_ACTIVE_TEMPLATES", "").strip()
    if not raw:
        return WATCHLIST_TEMPLATE_NAMES
    if raw.lower() == "all":
        return tuple(SETUP_REGISTRY.keys())
    requested = tuple(part.strip() for part in raw.split(",") if part.strip())
    valid = tuple(name for name in requested if name in SETUP_REGISTRY)
    invalid = sorted(set(requested) - set(valid))
    if invalid:
        logger.warning(
            "Ignoring unknown NIFTY_ACTIVE_TEMPLATES values: %s",
            ", ".join(invalid),
        )
    if not valid:
        logger.warning(
            "NIFTY_ACTIVE_TEMPLATES resolved to no valid setup names; using defaults"
        )
        return WATCHLIST_TEMPLATE_NAMES
    return valid


def _selected_setup_items(
    template_names: Iterable[str] | None,
) -> list[tuple[str, Any]]:
    names = tuple(template_names) if template_names is not None else active_watchlist_template_names()
    return [(name, SETUP_REGISTRY[name]) for name in names if name in SETUP_REGISTRY]


def run_today(
    con: duckdb.DuckDBPyConnection,
    as_of_date: date | None = None,
    *,
    template_names: Iterable[str] | None = None,
) -> int:
    """Run selected watchlist setups for ``as_of_date``.

    Idempotent: deletes existing rows for ``as_of_date`` before inserting.
    Returns the number of matches inserted.
    """
    resolved = _resolve_as_of_date(con, as_of_date)
    if resolved is None:
        logger.info("classifier.run_today: no indicator data, skipping")
        return 0
    for key in list(_MOMENTUM_RANK_CACHE):
        if key[0] == id(con) and key[1] == resolved:
            _MOMENTUM_RANK_CACHE.pop(key, None)

    selected_setups = _selected_setup_items(template_names)
    if not selected_setups:
        logger.warning("classifier.run_today: no selected setup templates")
        _refresh_setup_matches(con, resolved, [])
        return 0

    nifty_up = _nifty_above_200dma(con, resolved)
    tickers = _eligible_tickers(con, resolved)
    if not tickers:
        logger.info("classifier.run_today: no eligible tickers for %s", resolved)
        # Still clear out any stale rows for the same date.
        _refresh_setup_matches(con, resolved, [])
        return 0

    momentum_ranks = _momentum_63d_rank_map(con, resolved, active_tickers=tickers)
    payload: list[tuple[Any, ...]] = []
    for ticker in tickers:
        try:
            today_ind = _load_indicator_row(con, ticker, resolved)
            today_oh = _load_today_ohlcv(con, ticker, resolved)
            if today_ind is None or today_oh is None:
                continue
            _inject_rs_rank(con, today_ind, ticker, resolved)
            _inject_momentum_rank(
                con,
                indicator_row=today_ind,
                ticker=ticker,
                as_of_date=resolved,
                rank_map=momentum_ranks,
            )
            yesterday_ind = _load_yesterday_indicator(con, ticker, resolved)
            ohlcv_recent = _load_recent(con, "ohlcv", ticker, resolved, n=300)
            indicators_recent = _load_recent(con, "indicators", ticker, resolved, n=100)
            base_rates = _load_base_rates(con, ticker)
            pullback_profile = _load_pullback_profile(con, ticker)
            median_turnover = _median_turnover_20d_cr(ohlcv_recent)

            ctx: dict[str, Any] = {
                "ticker": ticker,
                "today_indicators": today_ind,
                "today_ohlcv": today_oh,
                "yesterday_indicators": yesterday_ind,
                "ohlcv_recent": ohlcv_recent,
                "indicators_recent": indicators_recent,
                "base_rates": base_rates,
                "pullback_profile": pullback_profile,
                "median_turnover_20d": median_turnover,
                "nifty_above_200dma": nifty_up,
            }

            for setup_name, setup_fn in selected_setups:
                try:
                    match: SetupMatch | None = setup_fn(ctx)
                except Exception:
                    logger.exception(
                        "Setup %s crashed for %s — skipping",
                        setup_name,
                        ticker,
                    )
                    continue
                if match is None:
                    continue
                payload.append(
                    (
                        resolved,
                        ticker,
                        match.setup_name,
                        float(match.score),
                        float(match.historical_edge_pct),
                        float(match.historical_win_rate_pct),
                        match.notes,
                        (
                            int(match.historical_n_episodes)
                            if match.historical_n_episodes is not None
                            else None
                        ),
                    )
                )
        except Exception:
            logger.exception("Failed to process ticker %s", ticker)
            continue

    _refresh_setup_matches(con, resolved, payload)

    logger.info(
        "classifier.run_today: inserted %d matches across %d tickers for %s",
        len(payload),
        len(tickers),
        resolved,
    )
    return len(payload)
