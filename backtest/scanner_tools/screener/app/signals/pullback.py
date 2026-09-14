"""Per-stock pullback profile computation.

A *pullback* is a short retracement that occurs while the stock is in an
established uptrend (regime mask: ``EMA50 > EMA200``). We measure the
distribution of historical pullbacks for each stock so the screener can show
"this candidate's typical pullback is -8% deep, current drawdown is -4%".

Algorithm
---------
1.  Restrict to bars where ``EMA50 > EMA200``.
2.  Identify 5-bar fractal lows (``low[i]`` strictly lower than the four
    surrounding lows: ``low[i-2..i-1]`` and ``low[i+1..i+2]``).
3.  For each fractal low, drawdown = ``(low[i] - rolling_peak[i]) / rolling_peak[i]
    * 100`` where ``rolling_peak`` is the rolling 21-bar high ending at ``i``.
    Keep only pullbacks deeper than -2% (i.e. ``dd_pct < -2``).
4.  Persist count + p25 / median / p75 / max statistics into ``pullback_profile``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:  # pragma: no cover
    import duckdb

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def _load_history(con: "duckdb.DuckDBPyConnection", ticker: str) -> pd.DataFrame:
    """OHLCV joined to the EMA50/EMA200 columns, ordered ascending."""
    cur = con.execute(
        """
        SELECT
            o.date,
            o.high,
            o.low,
            o.close,
            i.ema_50,
            i.ema_200
        FROM ohlcv o
        LEFT JOIN indicators i USING (ticker, date)
        WHERE o.ticker = ?
        ORDER BY o.date ASC
        """,
        [ticker],
    )
    rows = cur.fetchall()
    cols = [c[0] for c in cur.description] if cur.description else []
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows, columns=cols)
    df["date"] = pd.to_datetime(df["date"])
    for col in ("high", "low", "close", "ema_50", "ema_200"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Pullback detection
# ---------------------------------------------------------------------------


def _detect_pullbacks(df: pd.DataFrame) -> list[float]:
    """Return list of pullback drawdown percentages (negative numbers).

    Each element is ``(fractal_low - rolling_peak) / rolling_peak * 100``,
    filtered to only pullbacks deeper than -2%.
    """
    if df is None or df.empty or len(df) < 25:
        return []

    ema_50 = df["ema_50"].to_numpy()
    ema_200 = df["ema_200"].to_numpy()
    low = df["low"].to_numpy()
    high = df["high"].to_numpy()
    uptrend = (ema_50 > ema_200) & np.isfinite(ema_50) & np.isfinite(ema_200)

    rolling_peak = pd.Series(high).rolling(21, min_periods=5).max().to_numpy()

    n = len(df)
    pulls: list[float] = []
    for i in range(2, n - 2):
        if not uptrend[i]:
            continue
        li = low[i]
        if not np.isfinite(li):
            continue
        if not (
            li < low[i - 1]
            and li < low[i - 2]
            and li < low[i + 1]
            and li < low[i + 2]
        ):
            continue
        peak = rolling_peak[i]
        if not np.isfinite(peak) or peak <= 0:
            continue
        dd_pct = (li - peak) / peak * 100.0  # negative
        if dd_pct < -2.0:
            pulls.append(float(dd_pct))
    return pulls


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compute_for_ticker(con: "duckdb.DuckDBPyConnection", ticker: str) -> None:
    """Compute the pullback profile for ``ticker`` and upsert it.

    Always writes a row — even when no pullbacks are detected (with
    ``n_pullbacks=0`` and zeroed percentiles) — so downstream lookups can
    distinguish "computed, no data" from "never computed".
    """
    df = _load_history(con, ticker)
    pulls = _detect_pullbacks(df)
    n_pullbacks = len(pulls)

    if n_pullbacks == 0:
        median_pct = 0.0
        p25_pct = 0.0
        p75_pct = 0.0
        max_pct = 0.0
    else:
        arr = np.array(pulls, dtype=float)
        median_pct = float(np.median(arr))
        p25_pct = float(np.percentile(arr, 25))
        p75_pct = float(np.percentile(arr, 75))
        # Most-negative drawdown is the "largest" pullback in spec terms.
        max_pct = float(np.min(arr))

    now = datetime.now(UTC).replace(tzinfo=None)
    con.execute("DELETE FROM pullback_profile WHERE ticker = ?", [ticker])
    con.execute(
        """
        INSERT INTO pullback_profile
            (ticker, n_pullbacks, median_pullback_pct, p25_pullback_pct,
             p75_pullback_pct, max_pullback_pct, last_computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [ticker, int(n_pullbacks), median_pct, p25_pct, p75_pct, max_pct, now],
    )
    logger.debug(
        "pullback profile for %s: %d episodes (median %.2f%%)",
        ticker,
        n_pullbacks,
        median_pct,
    )
