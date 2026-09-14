"""Per-stock historical setup performance and pullback profile.

This module computes the *base rate* of each setup for each ticker — i.e. the
empirical forward-return distribution at multiple horizons after each historical
occurrence of the setup. Results are upserted into the ``base_rates`` and
``pullback_profile`` tables.

Look-ahead is avoided by considering only events whose forward window has fully
elapsed (default ``LOOKAHEAD_BUFFER_DAYS = 21`` trading days). All percentage
values are stored as percent (i.e. ``5`` means 5%, not 0.05).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    import duckdb

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: Forward-return horizons we always compute base rates at.
HORIZONS: tuple[int, ...] = (5, 10, 21)

#: Last episode considered must be ``<= today - LOOKAHEAD_BUFFER_DAYS`` (in
#: trading days) so that the 21-day forward return is fully observed.
LOOKAHEAD_BUFFER_DAYS: int = 21

#: All setup names base_rates supports.
SETUP_NAMES: tuple[str, ...] = (
    "rsi_above_80",
    "rsi_below_20",
    "donchian_breakout_20",
    "donchian_breakout_55",
    "donchian_breakdown_20",
    "big_up_day",
    "big_down_day",
    "distribution_day",
    "accumulation_day",
    "pullback_to_ema21_in_uptrend",
    "gap_up_above_3pct",
)


@dataclass(frozen=True)
class BaseRateRow:
    """Single (ticker, setup, horizon) base-rate record."""

    ticker: str
    setup_name: str
    horizon_days: int
    n_episodes: int
    mean_return_pct: float
    median_return_pct: float
    win_rate_pct: float
    std_pct: float


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def _fetch_df(cursor: "duckdb.DuckDBPyConnection") -> pd.DataFrame:
    """Materialize a DuckDB cursor into a DataFrame via Python tuples.

    Avoids ``.fetchdf()`` because duckdb 0.10 + numpy >= 2 occasionally
    triggers ``ValueError: resize only works on single-segment arrays`` /
    segfaults during the zero-copy numpy conversion.
    """
    rows = cursor.fetchall()
    cols = [c[0] for c in cursor.description] if cursor.description else []
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows, columns=cols)


def _load_history(con: "duckdb.DuckDBPyConnection", ticker: str) -> pd.DataFrame:
    """Load OHLCV joined with the indicator columns we need, sorted by date."""
    cursor = con.execute(
        """
        SELECT
            o.date,
            o.open,
            o.high,
            o.low,
            o.close,
            CASE
                WHEN o.adj_close IS NOT NULL AND o.adj_close > 0 THEN o.adj_close
                ELSE o.close
            END AS return_close,
            o.volume,
            i.rsi_14,
            i.ema_21,
            i.ema_50,
            i.ema_200
        FROM ohlcv o
        LEFT JOIN indicators i USING (ticker, date)
        WHERE o.ticker = ?
        ORDER BY o.date ASC
        """,
        [ticker],
    )
    df = _fetch_df(cursor)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    for col in (
        "open",
        "high",
        "low",
        "close",
        "return_close",
        "volume",
        "rsi_14",
        "ema_21",
        "ema_50",
        "ema_200",
    ):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Episode detection
# ---------------------------------------------------------------------------


def _rsi_zone_episodes(
    rsi: pd.Series,
    *,
    enter: float,
    exit_: float,  # kept for backward-compat; no longer used
    direction: str,
) -> np.ndarray:
    """Return integer indices where RSI crosses the ``enter`` threshold.

    direction='above': every bar where ``rsi[i] > enter`` AND ``rsi[i-1] <= enter``
        (a fresh up-crossing). Bars with NaN RSI are treated as not-above.
    direction='below': mirror image — every bar where ``rsi[i] < enter`` AND
        ``rsi[i-1] >= enter`` (a fresh down-crossing).

    Note:
        ``exit_`` was previously used to debounce episodes (require RSI to
        leave a wider zone before re-arming). The wider-zone debouncing
        under-counted real cross events: a stock whose RSI oscillated between
        72 and 85 would show 1 episode by the old rule but ~5 by simple
        cross detection. We now treat each up-crossing as its own episode,
        matching the user's reference algorithm
        ``rsi_above & ~rsi_above.shift(1)``.
    """
    n = len(rsi)
    if n == 0:
        return np.empty(0, dtype=int)

    if direction == "above":
        in_extreme = (rsi > enter).fillna(False)
    else:
        in_extreme = (rsi < enter).fillna(False)

    prior_in_extreme = in_extreme.shift(1, fill_value=False).astype(bool)
    crossed = in_extreme & ~prior_in_extreme
    return np.where(crossed.to_numpy())[0]


def _detect_events(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Return {setup_name: array_of_row_indices} for each setup.

    Indices are positions in ``df`` (already sorted by date ascending).
    """
    n = len(df)
    events: dict[str, np.ndarray] = {name: np.empty(0, dtype=int) for name in SETUP_NAMES}
    if n < 2:
        return events

    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    close = df["close"].to_numpy()
    volume = df["volume"].to_numpy()
    rsi = df["rsi_14"]
    ema_21 = df["ema_21"].to_numpy()
    ema_50 = df["ema_50"].to_numpy()
    ema_200 = df["ema_200"].to_numpy()

    prior_close = np.concatenate([[np.nan], close[:-1]])

    # 20d / 55d rolling extremes computed on prior bars (excluding today).
    high_s = pd.Series(high)
    low_s = pd.Series(low)
    rolling_high_20_prev = high_s.shift(1).rolling(20, min_periods=20).max().to_numpy()
    rolling_high_55_prev = high_s.shift(1).rolling(55, min_periods=55).max().to_numpy()
    rolling_low_20_prev = low_s.shift(1).rolling(20, min_periods=20).min().to_numpy()
    avg_vol_20_prev = (
        pd.Series(volume).shift(1).rolling(20, min_periods=20).mean().to_numpy()
    )

    # rsi_above_80 / rsi_below_20: gap-detected entry events only.
    if not rsi.isna().all():
        events["rsi_above_80"] = _rsi_zone_episodes(rsi, enter=80.0, exit_=70.0, direction="above")
        events["rsi_below_20"] = _rsi_zone_episodes(rsi, enter=20.0, exit_=30.0, direction="below")

    # Donchian breakouts / breakdowns
    bo20 = np.where(high >= rolling_high_20_prev)[0]
    bo55 = np.where(high >= rolling_high_55_prev)[0]
    bd20 = np.where(low <= rolling_low_20_prev)[0]
    events["donchian_breakout_20"] = bo20
    events["donchian_breakout_55"] = bo55
    events["donchian_breakdown_20"] = bd20

    # Big up / down days
    big_up = np.where(close > prior_close * 1.05)[0]
    big_down = np.where(close < prior_close * 0.97)[0]
    events["big_up_day"] = big_up
    events["big_down_day"] = big_down

    # Distribution / accumulation (volume-confirmed)
    distribution = np.where(
        (close < prior_close * 0.97) & (volume > 1.2 * avg_vol_20_prev)
    )[0]
    accumulation = np.where(
        (close > prior_close * 1.03) & (volume > 1.5 * avg_vol_20_prev)
    )[0]
    events["distribution_day"] = distribution
    events["accumulation_day"] = accumulation

    # Pullback to EMA21 in uptrend (ema_50 > ema_200 regime)
    uptrend = ema_50 > ema_200
    near_ema21 = (low <= ema_21 * 1.01) & uptrend & np.isfinite(low) & np.isfinite(ema_21)
    was_near_ema21 = np.concatenate([[False], near_ema21[:-1]])
    pull = np.where(near_ema21 & ~was_near_ema21)[0]
    events["pullback_to_ema21_in_uptrend"] = pull

    # Gap up > 3% (open vs prior close)
    open_arr = df["open"].to_numpy()
    gap_up = np.where(open_arr > prior_close * 1.03)[0]
    events["gap_up_above_3pct"] = gap_up

    return events


# ---------------------------------------------------------------------------
# Forward-return computation
# ---------------------------------------------------------------------------


def _forward_returns(close: np.ndarray, idxs: np.ndarray, horizon: int) -> np.ndarray:
    """Return percent forward returns for valid indices (those where
    ``i + horizon < len(close)``). Returns an empty array if none are valid.
    """
    n = len(close)
    if len(idxs) == 0:
        return np.empty(0, dtype=float)
    valid = idxs[idxs + horizon < n]
    if len(valid) == 0:
        return np.empty(0, dtype=float)
    entry = close[valid]
    exit_ = close[valid + horizon]
    with np.errstate(divide="ignore", invalid="ignore"):
        rets = (exit_ - entry) / entry * 100.0
    return rets[np.isfinite(rets)]


def _summarize(rets: np.ndarray) -> tuple[int, float, float, float, float]:
    """Return (n_episodes, mean_pct, median_pct, win_rate_pct, std_pct)."""
    n = int(len(rets))
    if n == 0:
        return (0, 0.0, 0.0, 0.0, 0.0)
    mean = float(np.mean(rets))
    median = float(np.median(rets))
    win_rate = float(np.mean(rets > 0.0) * 100.0)
    std = float(np.std(rets, ddof=1)) if n > 1 else 0.0
    return (n, mean, median, win_rate, std)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _upsert_base_rates(
    con: "duckdb.DuckDBPyConnection",
    rows: list[BaseRateRow],
    *,
    computed_at: datetime,
) -> int:
    """Idempotent upsert: delete-then-insert per (ticker, setup, horizon)."""
    if not rows:
        return 0
    # Group deletes by ticker so we can clear only the rows we plan to write.
    tickers = {r.ticker for r in rows}
    for ticker in tickers:
        con.execute("DELETE FROM base_rates WHERE ticker = ?", [ticker])

    payload = [
        (
            r.ticker,
            r.setup_name,
            int(r.horizon_days),
            int(r.n_episodes),
            float(r.mean_return_pct),
            float(r.median_return_pct),
            float(r.win_rate_pct),
            float(r.std_pct),
            computed_at,
        )
        for r in rows
    ]
    con.executemany(
        """
        INSERT INTO base_rates
            (ticker, setup_name, horizon_days, n_episodes, mean_return_pct,
             median_return_pct, win_rate_pct, std_pct, last_computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        payload,
    )
    return len(payload)


def _clear_base_rates_for_ticker(con: "duckdb.DuckDBPyConnection", ticker: str) -> None:
    """Remove stale base-rate rows when a ticker no longer has usable history."""
    con.execute("DELETE FROM base_rates WHERE ticker = ?", [ticker])


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compute_all(con: "duckdb.DuckDBPyConnection", ticker: str) -> int:
    """Compute base rates for all setups × horizons for one ticker.

    Returns the number of (ticker, setup, horizon) rows upserted.
    """
    df = _load_history(con, ticker)
    if df.empty or len(df) < max(HORIZONS) + 21:
        _clear_base_rates_for_ticker(con, ticker)
        return 0

    # No look-ahead: events must be at least LOOKAHEAD_BUFFER_DAYS bars from end.
    last_safe_idx = len(df) - LOOKAHEAD_BUFFER_DAYS - 1
    if last_safe_idx < 0:
        _clear_base_rates_for_ticker(con, ticker)
        return 0

    events = _detect_events(df)
    close_source = "return_close" if "return_close" in df.columns else "close"
    close = df[close_source].to_numpy()

    rows: list[BaseRateRow] = []
    for setup_name in SETUP_NAMES:
        idxs = events.get(setup_name, np.empty(0, dtype=int))
        idxs = idxs[idxs <= last_safe_idx]
        for horizon in HORIZONS:
            rets = _forward_returns(close, idxs, horizon)
            n, mean, median, win_rate, std = _summarize(rets)
            rows.append(
                BaseRateRow(
                    ticker=ticker,
                    setup_name=setup_name,
                    horizon_days=horizon,
                    n_episodes=n,
                    mean_return_pct=mean,
                    median_return_pct=median,
                    win_rate_pct=win_rate,
                    std_pct=std,
                )
            )

    computed_at = datetime.now(UTC).replace(tzinfo=None)
    return _upsert_base_rates(con, rows, computed_at=computed_at)


def compute_for_ticker(con: "duckdb.DuckDBPyConnection", ticker: str) -> None:
    """Spec-compliant entry point — computes & upserts every base rate for ``ticker``.

    Wraps :func:`compute_all` so the weekly job can call the documented
    interface (``app.signals.base_rates.compute_for_ticker``).
    """
    compute_all(con, ticker)


def get_base_rate(
    con: "duckdb.DuckDBPyConnection",
    ticker: str,
    setup_name: str,
    horizon_days: int,
) -> dict | None:
    """Fetch one base-rate row, or ``None`` if no row exists.

    The returned dict has keys: ``ticker``, ``setup_name``, ``horizon_days``,
    ``n_episodes``, ``mean_return_pct``, ``median_return_pct``,
    ``win_rate_pct``, ``std_pct``, ``last_computed_at``.
    """
    row = con.execute(
        """
        SELECT ticker, setup_name, horizon_days, n_episodes, mean_return_pct,
               median_return_pct, win_rate_pct, std_pct, last_computed_at
        FROM base_rates
        WHERE ticker = ? AND setup_name = ? AND horizon_days = ?
        """,
        [ticker, setup_name, int(horizon_days)],
    ).fetchone()
    if row is None:
        return None
    return {
        "ticker": row[0],
        "setup_name": row[1],
        "horizon_days": int(row[2]),
        "n_episodes": int(row[3]) if row[3] is not None else 0,
        "mean_return_pct": float(row[4]) if row[4] is not None else None,
        "median_return_pct": float(row[5]) if row[5] is not None else None,
        "win_rate_pct": float(row[6]) if row[6] is not None else None,
        "std_pct": float(row[7]) if row[7] is not None else None,
        "last_computed_at": row[8],
    }


def compute_pullback_profile(con: "duckdb.DuckDBPyConnection", ticker: str) -> None:
    """Backward-compat shim that delegates to :func:`app.signals.pullback.compute_for_ticker`.

    The pullback algorithm now lives in :mod:`app.signals.pullback`; this
    module forwards there so existing callers continue to work.
    """
    # Late import keeps the modules independent at import time.
    from app.signals.pullback import compute_for_ticker as _pb_compute  # noqa: WPS433

    _pb_compute(con, ticker)
