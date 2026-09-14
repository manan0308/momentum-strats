"""No-lookahead Trendlyne gainer label pattern mining.

This script uses Trendlyne gainer lists as labels only. For each window, it
rewinds to the start of the gain window, computes features from data available
on or before that date, and compares labeled gainers against active Nifty500
non-gainers plus a naive prior-momentum baseline.

Run from ``backend``:

    python -m scripts.trendlyne_pattern_mining --label-as-of 2026-04-28

The default label directory is ``backend/data/trendlyne``. Use
``trendlyne_gainers_probe.py --input-table`` to convert pasted Trendlyne tables
or CSV exports into the expected label CSV shape.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DATA_DIR, DB_PATH  # noqa: E402

LOGGER = logging.getLogger(__name__)

WINDOW_TRADING_DAYS: dict[str, int] = {"1W": 5, "1M": 21, "3M": 63, "6M": 126}
DEFAULT_LABEL_AS_OF = date(2026, 4, 28)
MIN_FULL_LIST_ROWS: dict[str, int] = {"1M": 15, "3M": 15, "6M": 15}
FEATURE_CONTRAST_COLUMNS: tuple[str, ...] = (
    "prior_5d_return_pct",
    "prior_21d_return_pct",
    "prior_63d_return_pct",
    "prior_window_return_pct",
    "rsi_14",
    "adx_14",
    "atr_pct",
    "atr_percentile",
    "bb_width_percentile",
    "pct_from_52w_high",
    "pct_from_52w_low",
    "days_above_ema50",
    "close_vs_ema21_pct",
    "close_vs_ema50_pct",
    "close_vs_ema200_pct",
    "close_vs_20d_high_pct",
    "median_turnover_20d_cr",
    "volume_ratio_20d",
)


@dataclass
class RuleResult:
    window: str
    method: str
    description: str
    selected_count: int
    hit_count: int
    total_gainers: int
    cohort_count: int
    precision_pct: float | None
    recall_pct: float | None
    lift_vs_base_rate: float | None
    mean_realized_return_pct: float | None
    median_realized_return_pct: float | None
    selected_tickers: list[str]


@dataclass
class FeatureContrast:
    window: str
    feature: str
    gainer_n: int
    non_gainer_n: int
    gainer_median: float | None
    non_gainer_median: float | None
    median_delta: float | None
    gainer_mean: float | None
    non_gainer_mean: float | None
    mean_delta: float | None


@dataclass
class WindowResult:
    window: str
    status: str
    reason: str | None
    label_as_of: str
    end_date: str | None
    feature_date: str | None
    window_trading_days: int
    source_files: list[str]
    label_sources: list[str]
    label_rows: int
    mapped_label_rows: int
    missing_label_tickers: list[str]
    cohort_count: int
    gainer_count: int
    non_gainer_count: int
    base_rate_pct: float | None
    rules: list[RuleResult]
    feature_contrasts: list[FeatureContrast]
    warnings: list[str]


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}; expected YYYY-MM-DD") from exc


def _normalize_window(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().upper().replace(" ", "")
    aliases = {
        "1": "1M",
        "1W": "1W",
        "1WK": "1W",
        "1WEEK": "1W",
        "WEEK": "1W",
        "1M": "1M",
        "1MO": "1M",
        "1MONTH": "1M",
        "3": "3M",
        "3M": "3M",
        "3MO": "3M",
        "3MONTH": "3M",
        "6": "6M",
        "6M": "6M",
        "6MO": "6M",
        "6MONTH": "6M",
    }
    return aliases.get(cleaned)


def _normalize_symbol(value: Any) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    symbol = str(value).strip().upper()
    symbol = re.sub(r"\.(NS|BO)$", "", symbol)
    symbol = re.sub(r"[^A-Z0-9&-]", "", symbol)
    if not symbol:
        return None, None
    return symbol, f"{symbol}.NS"


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        out = float(value)
    else:
        text = str(value).strip().replace(",", "").replace("%", "")
        if not text or text.lower() in {"na", "n/a", "-", "--", "none", "null"}:
            return None
        try:
            out = float(text)
        except ValueError:
            return None
    return out if math.isfinite(out) else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, date | datetime):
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


def _label_paths(label_dir: Path, explicit_paths: list[Path] | None) -> list[Path]:
    if explicit_paths:
        return [path for path in explicit_paths if path.exists()]
    if not label_dir.exists():
        return []
    return sorted(label_dir.glob("trendlyne_gainers_*.csv"))


def _infer_window_from_filename(path: Path) -> str | None:
    lowered = path.name.lower()
    for window in WINDOW_TRADING_DAYS:
        if re.search(rf"(^|[_-]){window.lower()}([_.-]|$)", lowered):
            return window
    return None


def load_labels(paths: list[Path], label_as_of: date) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for path in paths:
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for raw in reader:
                window = _normalize_window(raw.get("window")) or _infer_window_from_filename(path)
                if window is None:
                    continue
                row_label_as_of = raw.get("label_as_of") or label_as_of.isoformat()
                if row_label_as_of[:10] != label_as_of.isoformat():
                    continue
                symbol, ticker = _normalize_symbol(raw.get("symbol") or raw.get("ticker"))
                rows.append(
                    {
                        "label_as_of": label_as_of.isoformat(),
                        "window": window,
                        "rank": _to_float(raw.get("rank")),
                        "symbol": symbol,
                        "ticker": ticker,
                        "company": raw.get("company") or raw.get("name"),
                        "trendlyne_return_pct": _to_float(raw.get("trendlyne_return_pct")),
                        "source": raw.get("source") or "trendlyne_csv",
                        "source_file": str(path),
                        "parser_status": raw.get("parser_status") or "ok",
                        "parser_reason": raw.get("parser_reason"),
                    }
                )

    if not rows:
        return pd.DataFrame(
            columns=[
                "label_as_of",
                "window",
                "rank",
                "symbol",
                "ticker",
                "company",
                "trendlyne_return_pct",
                "source",
                "source_file",
                "parser_status",
                "parser_reason",
            ]
        )

    labels = pd.DataFrame(rows)
    labels = labels.sort_values(["window", "rank", "ticker"], na_position="last")
    return labels.drop_duplicates(["window", "ticker"], keep="first")


def resolve_trading_day(con: duckdb.DuckDBPyConnection, requested: date) -> date:
    row = con.execute("SELECT max(date) FROM ohlcv WHERE date <= ?", [requested]).fetchone()
    if row and row[0] is not None:
        return row[0]
    raise RuntimeError(f"no OHLCV rows on or before {requested.isoformat()}")


def feature_date_for_window(
    con: duckdb.DuckDBPyConnection,
    end_date: date,
    window_days: int,
) -> date:
    rows = con.execute(
        """
        SELECT DISTINCT date
        FROM ohlcv
        WHERE date <= ?
        ORDER BY date DESC
        LIMIT ?
        """,
        [end_date, window_days + 1],
    ).fetchall()
    if len(rows) < window_days + 1:
        raise RuntimeError(
            f"not enough trading dates to rewind {window_days} sessions from {end_date}"
        )
    return rows[-1][0]


def _fetch_all_tickers_with_data(con: duckdb.DuckDBPyConnection, as_of: date) -> set[str]:
    rows = con.execute(
        "SELECT DISTINCT ticker FROM ohlcv WHERE date <= ?",
        [as_of],
    ).fetchall()
    return {str(row[0]) for row in rows}


def active_universe_tickers(con: duckdb.DuckDBPyConnection, as_of: date) -> list[str]:
    tickers_with_data = _fetch_all_tickers_with_data(con, as_of)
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
        active = [f"{str(row[0]).strip()}.NS" for row in rows]
        return sorted({ticker for ticker in active if ticker in tickers_with_data})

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
    return sorted(
        {str(row[0]) for row in rows if row[0] in tickers_with_data and str(row[0]) != "^NSEI"}
    )


def _create_active_temp(con: duckdb.DuckDBPyConnection, tickers: list[str]) -> None:
    con.execute("DROP TABLE IF EXISTS trendlyne_active_tickers")
    con.execute("CREATE TEMP TABLE trendlyne_active_tickers (ticker VARCHAR PRIMARY KEY)")
    con.executemany(
        "INSERT INTO trendlyne_active_tickers VALUES (?)", [(ticker,) for ticker in tickers]
    )


def load_feature_frame(
    con: duckdb.DuckDBPyConnection,
    *,
    active_tickers: list[str],
    feature_date: date,
    end_date: date,
    window_days: int,
) -> pd.DataFrame:
    _create_active_temp(con, active_tickers)
    query = """
        WITH hist AS (
            SELECT
                o.ticker,
                o.date,
                o.close,
                o.volume,
                row_number() OVER (PARTITION BY o.ticker ORDER BY o.date) AS rn
            FROM ohlcv o
            JOIN trendlyne_active_tickers t USING (ticker)
            WHERE o.date <= ?
        ),
        latest AS (
            SELECT *
            FROM hist
            WHERE date = ?
        ),
        p5 AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - 5
        ),
        p21 AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - 21
        ),
        p63 AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - 63
        ),
        p126 AS (
            SELECT p.ticker, p.close
            FROM hist p
            JOIN latest l ON p.ticker = l.ticker AND p.rn = l.rn - 126
        ),
        vol20 AS (
            SELECT
                h.ticker,
                median(h.close * h.volume) / 1e7 AS median_turnover_20d_cr,
                avg(h.volume) AS avg_volume_20d
            FROM hist h
            JOIN latest l ON h.ticker = l.ticker
            WHERE h.rn BETWEEN l.rn - 19 AND l.rn
            GROUP BY h.ticker
        ),
        end_close AS (
            SELECT o.ticker, o.close AS close_end
            FROM ohlcv o
            JOIN trendlyne_active_tickers t USING (ticker)
            WHERE o.date = ?
        )
        SELECT
            l.ticker,
            regexp_replace(l.ticker, '\\.NS$', '') AS symbol,
            l.date AS feature_date,
            ?::DATE AS end_date,
            l.close AS close_feature,
            e.close_end,
            ((e.close_end / NULLIF(l.close, 0)) - 1.0) * 100.0 AS realized_window_return_pct,
            ((l.close / NULLIF(p5.close, 0)) - 1.0) * 100.0 AS prior_5d_return_pct,
            ((l.close / NULLIF(p21.close, 0)) - 1.0) * 100.0 AS prior_21d_return_pct,
            ((l.close / NULLIF(p63.close, 0)) - 1.0) * 100.0 AS prior_63d_return_pct,
            ((l.close / NULLIF(p126.close, 0)) - 1.0) * 100.0 AS prior_126d_return_pct,
            i.rsi_14,
            i.adx_14,
            i.atr_14,
            i.atr_pct,
            i.atr_percentile,
            i.bb_width_pct,
            i.bb_width_percentile,
            i.pct_from_52w_high,
            i.pct_from_52w_low,
            i.days_above_ema50,
            i.cmf_20,
            i.ema_21,
            i.ema_50,
            i.ema_200,
            i.donchian_high_20,
            i.donchian_high_55,
            CASE
                WHEN i.ema_21 > 0 THEN ((l.close / i.ema_21) - 1.0) * 100.0
            END AS close_vs_ema21_pct,
            CASE
                WHEN i.ema_50 > 0 THEN ((l.close / i.ema_50) - 1.0) * 100.0
            END AS close_vs_ema50_pct,
            CASE
                WHEN i.ema_200 > 0 THEN ((l.close / i.ema_200) - 1.0) * 100.0
            END AS close_vs_ema200_pct,
            CASE
                WHEN i.donchian_high_20 > 0
                THEN ((l.close / i.donchian_high_20) - 1.0) * 100.0
            END AS close_vs_20d_high_pct,
            CASE
                WHEN i.donchian_high_55 > 0
                THEN ((l.close / i.donchian_high_55) - 1.0) * 100.0
            END AS close_vs_55d_high_pct,
            vol20.median_turnover_20d_cr,
            CASE
                WHEN vol20.avg_volume_20d > 0 THEN l.volume / vol20.avg_volume_20d
            END AS volume_ratio_20d
        FROM latest l
        JOIN end_close e USING (ticker)
        LEFT JOIN p5 USING (ticker)
        LEFT JOIN p21 USING (ticker)
        LEFT JOIN p63 USING (ticker)
        LEFT JOIN p126 USING (ticker)
        LEFT JOIN vol20 USING (ticker)
        LEFT JOIN indicators i ON i.ticker = l.ticker AND i.date = l.date
        WHERE l.close > 0 AND e.close_end > 0
    """
    cursor = con.execute(query, [feature_date, feature_date, end_date, end_date])
    columns = [description[0] for description in cursor.description]
    df = pd.DataFrame(cursor.fetchall(), columns=columns)
    if df.empty:
        return df

    prior_col = f"prior_{window_days}d_return_pct"
    if prior_col in df.columns:
        df["prior_window_return_pct"] = df[prior_col]
    else:
        df["prior_window_return_pct"] = np.nan

    for col in (
        "prior_5d_return_pct",
        "prior_21d_return_pct",
        "prior_63d_return_pct",
        "prior_window_return_pct",
        "realized_window_return_pct",
        "median_turnover_20d_cr",
        "rsi_14",
        "adx_14",
        "pct_from_52w_high",
    ):
        df[f"{col}_rank_pct"] = df[col].rank(pct=True)

    return df


def _finite_mean(values: pd.Series) -> float | None:
    cleaned = pd.to_numeric(values, errors="coerce").dropna()
    if cleaned.empty:
        return None
    return float(cleaned.mean())


def _finite_median(values: pd.Series) -> float | None:
    cleaned = pd.to_numeric(values, errors="coerce").dropna()
    if cleaned.empty:
        return None
    return float(cleaned.median())


def _selection_metrics(
    df: pd.DataFrame,
    *,
    window: str,
    method: str,
    description: str,
    mask: pd.Series,
) -> RuleResult:
    clean_mask = mask.fillna(False).astype(bool)
    selected = df.loc[clean_mask].copy()
    total_gainers = int(df["is_trendlyne_gainer"].sum())
    cohort_count = len(df)
    hit_count = int(selected["is_trendlyne_gainer"].sum()) if not selected.empty else 0
    selected_count = len(selected)
    base_rate = total_gainers / cohort_count if cohort_count else None
    precision = hit_count / selected_count if selected_count else None
    recall = hit_count / total_gainers if total_gainers else None
    lift = precision / base_rate if precision is not None and base_rate else None
    selected_tickers = selected.sort_values(
        ["is_trendlyne_gainer", "prior_window_return_pct", "ticker"],
        ascending=[False, False, True],
    )["ticker"].head(20)

    return RuleResult(
        window=window,
        method=method,
        description=description,
        selected_count=int(selected_count),
        hit_count=int(hit_count),
        total_gainers=int(total_gainers),
        cohort_count=int(cohort_count),
        precision_pct=float(precision * 100.0) if precision is not None else None,
        recall_pct=float(recall * 100.0) if recall is not None else None,
        lift_vs_base_rate=float(lift) if lift is not None else None,
        mean_realized_return_pct=_finite_mean(selected["realized_window_return_pct"]),
        median_realized_return_pct=_finite_median(selected["realized_window_return_pct"]),
        selected_tickers=[str(ticker) for ticker in selected_tickers],
    )


def evaluate_fixed_rules(df: pd.DataFrame, window: str, window_days: int) -> list[RuleResult]:
    liquid = df["median_turnover_20d_cr"] >= 3.0
    trend_quality = (
        liquid
        & (df["close_vs_ema50_pct"] >= 0.0)
        & (df["close_vs_ema200_pct"] >= 0.0)
        & (df["days_above_ema50"] >= 10)
        & df["rsi_14"].between(45.0, 75.0)
    )
    prior_rs_leader = (
        liquid
        & (df["prior_21d_return_pct"] >= 5.0)
        & (df["prior_63d_return_pct"] >= 8.0)
        & (df["pct_from_52w_high"] >= -20.0)
        & df["rsi_14"].between(50.0, 80.0)
    )
    near_high_compression = (
        liquid
        & (df["pct_from_52w_high"] >= -12.0)
        & (df["bb_width_percentile"] <= 35.0)
        & (df["close_vs_ema50_pct"] >= -3.0)
        & df["rsi_14"].between(45.0, 72.0)
    )
    breakout_pressure = (
        liquid
        & (df["close_vs_20d_high_pct"] >= -2.0)
        & (df["adx_14"] >= 18.0)
        & (df["prior_21d_return_pct"] >= 0.0)
        & (df["volume_ratio_20d"] >= 1.1)
    )

    rules = [
        (
            "fixed_trend_quality",
            "Close above EMA50/EMA200, at least 10 days above EMA50, RSI 45-75, turnover >= 3cr.",
            trend_quality,
        ),
        (
            "fixed_prior_rs_leader",
            "Prior 21d >= 5%, prior 63d >= 8%, within 20% of 52w high, RSI 50-80, turnover >= 3cr.",
            prior_rs_leader,
        ),
        (
            "fixed_near_high_compression",
            "Within 12% of 52w high, BB-width percentile <= 35, "
            "no deep EMA50 break, turnover >= 3cr.",
            near_high_compression,
        ),
        (
            "fixed_breakout_pressure",
            "Within 2% of 20d high with ADX >= 18, positive prior 21d, volume >= 1.1x 20d average.",
            breakout_pressure,
        ),
    ]
    results = [
        _selection_metrics(df, window=window, method=name, description=description, mask=mask)
        for name, description, mask in rules
    ]

    score_col = f"prior_{window_days}d_return_pct"
    if score_col in df.columns:
        k = max(1, int(df["is_trendlyne_gainer"].sum()))
        ranked = df.dropna(subset=[score_col]).sort_values(
            [score_col, "ticker"],
            ascending=[False, True],
        )
        top_k = ranked.head(k)["ticker"]
        results.append(
            _selection_metrics(
                df,
                window=window,
                method="naive_prior_window_momentum_top_k",
                description=(
                    f"Naive baseline: top {k} active tickers by trailing {window_days}d "
                    "return at the feature date."
                ),
                mask=df["ticker"].isin(set(top_k)),
            )
        )
    return results


def feature_contrasts(df: pd.DataFrame, window: str) -> list[FeatureContrast]:
    gainers = df[df["is_trendlyne_gainer"]]
    non_gainers = df[~df["is_trendlyne_gainer"]]
    contrasts: list[FeatureContrast] = []
    for feature in FEATURE_CONTRAST_COLUMNS:
        if feature not in df.columns:
            continue
        g_values = pd.to_numeric(gainers[feature], errors="coerce").dropna()
        n_values = pd.to_numeric(non_gainers[feature], errors="coerce").dropna()
        g_median = float(g_values.median()) if not g_values.empty else None
        n_median = float(n_values.median()) if not n_values.empty else None
        g_mean = float(g_values.mean()) if not g_values.empty else None
        n_mean = float(n_values.mean()) if not n_values.empty else None
        contrasts.append(
            FeatureContrast(
                window=window,
                feature=feature,
                gainer_n=int(len(g_values)),
                non_gainer_n=int(len(n_values)),
                gainer_median=g_median,
                non_gainer_median=n_median,
                median_delta=(g_median - n_median)
                if g_median is not None and n_median is not None
                else None,
                gainer_mean=g_mean,
                non_gainer_mean=n_mean,
                mean_delta=(g_mean - n_mean) if g_mean is not None and n_mean is not None else None,
            )
        )
    return sorted(
        contrasts,
        key=lambda item: abs(item.median_delta) if item.median_delta is not None else -1.0,
        reverse=True,
    )


def analyze_window(
    con: duckdb.DuckDBPyConnection,
    labels: pd.DataFrame,
    *,
    label_as_of: date,
    window: str,
) -> WindowResult:
    window_days = WINDOW_TRADING_DAYS[window]
    window_labels = labels[labels["window"] == window].copy()
    source_files = sorted({str(value) for value in window_labels.get("source_file", []) if value})
    label_sources = sorted({str(value) for value in window_labels.get("source", []) if value})
    warnings: list[str] = []

    mapped = window_labels[
        (window_labels["parser_status"] == "ok") & window_labels["ticker"].notna()
    ].copy()
    if mapped.empty:
        return WindowResult(
            window=window,
            status="insufficient_labels",
            reason="No mapped Trendlyne label rows for this window.",
            label_as_of=label_as_of.isoformat(),
            end_date=None,
            feature_date=None,
            window_trading_days=window_days,
            source_files=source_files,
            label_sources=label_sources,
            label_rows=int(len(window_labels)),
            mapped_label_rows=0,
            missing_label_tickers=[],
            cohort_count=0,
            gainer_count=0,
            non_gainer_count=0,
            base_rate_pct=None,
            rules=[],
            feature_contrasts=[],
            warnings=warnings,
        )

    if len(mapped) < MIN_FULL_LIST_ROWS[window]:
        warnings.append(
            f"Only {len(mapped)} mapped labels found; treat this as a seed/smoke run until "
            "the full Trendlyne list is imported."
        )
    if any("seed" in source.lower() for source in label_sources):
        warnings.append("Label source contains seed rows; do not treat metrics as evidence.")

    end_date = resolve_trading_day(con, label_as_of)
    feature_date = feature_date_for_window(con, end_date, window_days)
    active = active_universe_tickers(con, feature_date)
    frame = load_feature_frame(
        con,
        active_tickers=active,
        feature_date=feature_date,
        end_date=end_date,
        window_days=window_days,
    )
    if frame.empty:
        return WindowResult(
            window=window,
            status="insufficient_features",
            reason="No local feature rows were available for the feature/end dates.",
            label_as_of=label_as_of.isoformat(),
            end_date=end_date.isoformat(),
            feature_date=feature_date.isoformat(),
            window_trading_days=window_days,
            source_files=source_files,
            label_sources=label_sources,
            label_rows=int(len(window_labels)),
            mapped_label_rows=int(len(mapped)),
            missing_label_tickers=[],
            cohort_count=0,
            gainer_count=0,
            non_gainer_count=0,
            base_rate_pct=None,
            rules=[],
            feature_contrasts=[],
            warnings=warnings,
        )

    gainer_tickers = {str(ticker) for ticker in mapped["ticker"].dropna()}
    frame["is_trendlyne_gainer"] = frame["ticker"].isin(gainer_tickers)
    missing = sorted(gainer_tickers - set(frame["ticker"]))
    if missing:
        warnings.append(f"{len(missing)} mapped label tickers lacked feature/end-date bars.")

    gainer_count = int(frame["is_trendlyne_gainer"].sum())
    status = "ok"
    reason = None
    if window == "6M":
        status = "insufficient_labels"
        reason = "6M Trendlyne list was not provided in the 2026-04-28 pasted data."
    elif gainer_count < MIN_FULL_LIST_ROWS[window]:
        status = "seed_only"
        reason = "Mapped labels are below full-list threshold; report is workflow validation only."

    rules = evaluate_fixed_rules(frame, window, window_days)
    contrasts = feature_contrasts(frame, window)
    base_rate_pct = (gainer_count / len(frame) * 100.0) if len(frame) else None
    return WindowResult(
        window=window,
        status=status,
        reason=reason,
        label_as_of=label_as_of.isoformat(),
        end_date=end_date.isoformat(),
        feature_date=feature_date.isoformat(),
        window_trading_days=window_days,
        source_files=source_files,
        label_sources=label_sources,
        label_rows=int(len(window_labels)),
        mapped_label_rows=int(len(mapped)),
        missing_label_tickers=missing,
        cohort_count=int(len(frame)),
        gainer_count=int(gainer_count),
        non_gainer_count=int(len(frame) - gainer_count),
        base_rate_pct=base_rate_pct,
        rules=rules,
        feature_contrasts=contrasts,
        warnings=warnings,
    )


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
    label_paths: list[Path],
    results: list[WindowResult],
) -> None:
    label_as_of = results[0].label_as_of if results else DEFAULT_LABEL_AS_OF.isoformat()
    lines: list[str] = []
    lines.append("# Trendlyne Gainer Pattern Mining")
    lines.append("")
    lines.append(f"Generated at: `{generated_at.isoformat()}`")
    lines.append(f"Source DB: `{source_db}`")
    lines.append("Label files:")
    if label_paths:
        for label_path in label_paths:
            lines.append(f"- `{label_path}`")
    else:
        lines.append("- None found")
    lines.append("")
    lines.append("## Guardrails")
    lines.append("")
    lines.append(
        f"- Trendlyne lists are labels observed at `{label_as_of}`; they are not used as features."
    )
    lines.append(
        "- Features are computed at each window's start date: 21 sessions before end for 1M, "
        "63 for 3M, and 126 for 6M."
    )
    lines.append("- Non-gainers are active PIT Nifty500 members with local bars at both")
    lines.append("  feature and end dates.")
    lines.append("- Rule thresholds are hardcoded in this script before evaluation;")
    lines.append("  no threshold fitting is done.")
    lines.append(
        "- Naive momentum baseline ranks by trailing same-window return at the feature date."
    )
    lines.append("- 6M is marked insufficient unless a complete 6M Trendlyne list is imported.")
    lines.append("")
    lines.append("## Window Summary")
    lines.append("")
    lines.append(
        "| Window | Status | Feature date | End date | Labels | Cohort | Base rate | Notes |"
    )
    lines.append("|---|---|---|---|---:|---:|---:|---|")
    for result in results:
        notes = "; ".join(result.warnings[:2])
        if result.reason:
            notes = f"{result.reason}; {notes}" if notes else result.reason
        lines.append(
            "| "
            f"{result.window} | {result.status} | {result.feature_date or 'NA'} | "
            f"{result.end_date or 'NA'} | {result.gainer_count}/{result.label_rows} | "
            f"{result.cohort_count} | {_fmt_pct(result.base_rate_pct)} | {notes} |"
        )
    lines.append("")

    for result in results:
        lines.append(f"## {result.window}")
        lines.append("")
        lines.append(
            f"Status: `{result.status}`. Feature date: `{result.feature_date or 'NA'}`; "
            f"end date: `{result.end_date or 'NA'}`; cohort: `{result.cohort_count}`."
        )
        if result.warnings:
            lines.append("")
            for warning in result.warnings:
                lines.append(f"- Warning: {warning}")
        if result.missing_label_tickers:
            lines.append("")
            lines.append(
                "Missing mapped label tickers: " + ", ".join(result.missing_label_tickers[:20])
            )
        lines.append("")
        if result.rules:
            lines.append("### Fixed Rules And Baseline")
            lines.append("")
            lines.append("| Method | Selected | Hits | Precision | Recall | Lift | Mean | Median |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
            for rule in result.rules:
                lines.append(
                    "| "
                    f"{rule.method} | {rule.selected_count} | {rule.hit_count} | "
                    f"{_fmt_pct(rule.precision_pct)} | {_fmt_pct(rule.recall_pct)} | "
                    f"{_fmt_num(rule.lift_vs_base_rate)} | "
                    f"{_fmt_pct(rule.mean_realized_return_pct)} | "
                    f"{_fmt_pct(rule.median_realized_return_pct)} |"
                )
            lines.append("")
        if result.feature_contrasts:
            lines.append("### Largest Median Feature Separations")
            lines.append("")
            lines.append("| Feature | Gainer median | Non-gainer median | Delta |")
            lines.append("|---|---:|---:|---:|")
            for contrast in result.feature_contrasts[:10]:
                lines.append(
                    "| "
                    f"{contrast.feature} | {_fmt_num(contrast.gainer_median)} | "
                    f"{_fmt_num(contrast.non_gainer_median)} | "
                    f"{_fmt_num(contrast.median_delta)} |"
                )
            lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_rule_csv(path: Path, results: list[WindowResult]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "window",
                "status",
                "method",
                "selected_count",
                "hit_count",
                "total_gainers",
                "cohort_count",
                "precision_pct",
                "recall_pct",
                "lift_vs_base_rate",
                "mean_realized_return_pct",
                "median_realized_return_pct",
                "description",
            ],
        )
        writer.writeheader()
        for result in results:
            for rule in result.rules:
                row = asdict(rule)
                row["status"] = result.status
                row.pop("selected_tickers", None)
                writer.writerow(row)


def write_feature_csv(path: Path, results: list[WindowResult]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "window",
                "status",
                "feature",
                "gainer_n",
                "non_gainer_n",
                "gainer_median",
                "non_gainer_median",
                "median_delta",
                "gainer_mean",
                "non_gainer_mean",
                "mean_delta",
            ],
        )
        writer.writeheader()
        for result in results:
            for contrast in result.feature_contrasts:
                row = asdict(contrast)
                row["status"] = result.status
                writer.writerow(row)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Mine no-lookahead features against Trendlyne gainer labels.",
    )
    parser.add_argument("--db", type=Path, default=DB_PATH, help="Source DuckDB path.")
    parser.add_argument(
        "--label-dir",
        type=Path,
        default=DATA_DIR / "trendlyne",
        help="Directory containing trendlyne_gainers_*.csv label files.",
    )
    parser.add_argument(
        "--label-csv",
        type=Path,
        nargs="*",
        help="Explicit label CSV paths; overrides --label-dir glob.",
    )
    parser.add_argument(
        "--label-as-of",
        type=_iso_date,
        default=DEFAULT_LABEL_AS_OF,
        help="Trendlyne label observation date.",
    )
    parser.add_argument(
        "--windows",
        nargs="+",
        choices=tuple(WINDOW_TRADING_DAYS),
        default=list(WINDOW_TRADING_DAYS),
        help="Windows to analyze.",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DATA_DIR / "reports",
        help="Directory for Markdown/JSON/CSV outputs.",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose logging.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    source_db = args.db.resolve()
    if not source_db.exists():
        raise FileNotFoundError(f"source DB not found: {source_db}")

    label_paths = _label_paths(args.label_dir, args.label_csv)
    labels = load_labels(label_paths, args.label_as_of)
    generated_at = datetime.now(UTC)
    stamp = generated_at.strftime("%Y%m%d-%H%M%S")
    args.report_dir.mkdir(parents=True, exist_ok=True)

    results: list[WindowResult] = []
    con = duckdb.connect(str(source_db), read_only=True)
    try:
        for window in args.windows:
            LOGGER.warning("analyzing Trendlyne window %s", window)
            results.append(
                analyze_window(
                    con,
                    labels,
                    label_as_of=args.label_as_of,
                    window=window,
                )
            )
    finally:
        con.close()

    md_path = args.report_dir / f"trendlyne_pattern_mining_{stamp}.md"
    json_path = args.report_dir / f"trendlyne_pattern_mining_{stamp}.json"
    rule_csv_path = args.report_dir / f"trendlyne_pattern_mining_{stamp}_rules.csv"
    feature_csv_path = args.report_dir / f"trendlyne_pattern_mining_{stamp}_features.csv"

    write_markdown_report(
        md_path,
        generated_at=generated_at,
        source_db=source_db,
        label_paths=label_paths,
        results=results,
    )
    write_rule_csv(rule_csv_path, results)
    write_feature_csv(feature_csv_path, results)
    payload = {
        "generated_at": generated_at.isoformat(),
        "source_db": str(source_db),
        "label_paths": [str(path) for path in label_paths],
        "method": (
            "Trendlyne lists are end-window labels only; features are computed at "
            "window start dates from local OHLCV/indicator rows; non-gainers are "
            "active PIT Nifty500 members; rule thresholds are fixed before evaluation."
        ),
        "window_trading_days": WINDOW_TRADING_DAYS,
        "results": [_json_safe(asdict(result)) for result in results],
    }
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    print(f"wrote {md_path}")
    print(f"wrote {json_path}")
    print(f"wrote {rule_csv_path}")
    print(f"wrote {feature_csv_path}")
    for result in results:
        print(
            f"{result.window}: status={result.status} labels={result.gainer_count}/"
            f"{result.label_rows} cohort={result.cohort_count} feature={result.feature_date}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
