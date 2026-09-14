"""Strict Trendlyne winner pattern mining.

This is the bias-safe runner for reverse-engineering pasted Trendlyne winner
lists. It deliberately recomputes features from OHLCV slices and never reads
historical rows from the ``indicators`` table.

Run from ``backend``:

    python -m scripts.trendlyne_winner_pattern_mining --label-as-of 2026-04-28
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DATA_DIR, DB_PATH  # noqa: E402
from app.indicators.pipeline import _series_per_bar  # noqa: E402
from app.universe import load_universe, normalize_nse_symbol  # noqa: E402

LOGGER = logging.getLogger(__name__)

WINDOW_START_REQUESTS: dict[str, date] = {
    "1W": date(2026, 4, 20),
    "1M": date(2026, 3, 27),
    "3M": date(2026, 1, 27),
    "6M": date(2025, 10, 27),
}
WINDOW_DAYS: dict[str, int] = {"1W": 5, "1M": 21, "3M": 63, "6M": 126}
MIN_LABEL_ROWS = 15
BENCHMARK_TICKER = "^NSEI"

SINGLE_FEATURES: tuple[str, ...] = (
    "rsi_bucket",
    "rsi_weekly_bucket",
    "adx_bucket",
    "atr_pct_bucket",
    "bb_width_bucket",
    "pct_from_52w_high_bucket",
    "ret_5d_bucket",
    "ret_21d_bucket",
    "ret_63d_bucket",
    "close_vs_ema21_bucket",
    "close_vs_ema50_bucket",
    "close_vs_ema200_bucket",
    "volume_regime",
    "rs_vs_nifty_bucket",
    "sector",
    "sector_ret21_rank_bucket",
    "turnover_5d_vs_60d_bucket",
    "days_since_52w_high_bucket",
    "days_above_ema50_streak_bucket",
)
PAIR_FEATURES: tuple[tuple[str, str], ...] = (
    ("rsi_bucket", "adx_bucket"),
    ("rsi_bucket", "pct_from_52w_high_bucket"),
    ("rs_vs_nifty_bucket", "adx_bucket"),
    ("bb_width_bucket", "volume_regime"),
    ("close_vs_ema21_bucket", "ret_21d_bucket"),
    ("sector", "sector_ret21_rank_bucket"),
    ("sector", "turnover_5d_vs_60d_bucket"),
    ("sector_ret21_rank_bucket", "turnover_5d_vs_60d_bucket"),
    ("days_since_52w_high_bucket", "days_above_ema50_streak_bucket"),
    ("close_vs_ema50_bucket", "days_above_ema50_streak_bucket"),
)


@dataclass
class ResolutionRow:
    window: str
    trendlyne_name: str
    raw_symbol: str | None
    resolved_ticker: str | None
    confidence: str
    reason: str


@dataclass(frozen=True)
class PatternKey:
    kind: str
    feature_a: str
    bucket_a: str
    feature_b: str | None = None
    bucket_b: str | None = None

    def label(self) -> str:
        if self.kind == "single":
            return f"{self.feature_a}={self.bucket_a}"
        return f"{self.feature_a}={self.bucket_a} AND {self.feature_b}={self.bucket_b}"


@dataclass
class WindowPattern:
    window: str
    pattern: str
    kind: str
    winner_count: int
    winner_total: int
    universe_count: int
    universe_total: int
    winner_freq_pct: float
    universe_freq_pct: float
    lift: float


@dataclass
class RobustPattern:
    pattern: str
    kind: str
    windows: list[str]
    lifts: dict[str, float]
    avg_winner_freq_pct: float
    avg_lift: float
    robust: bool
    validation_status: str = "not_run"
    validation_detail: str | None = None


@dataclass
class CandidateRow:
    ticker: str
    name: str | None
    sector: str | None
    score: float
    matched_patterns: list[str]
    ret_63d_pct: float | None
    base_rate_setup: str | None
    base_rate_median_21d_pct: float | None
    base_rate_win_21d_pct: float | None
    turnover_20d_cr: float | None
    close: float | None
    suggested_stop: float | None
    suggested_target: float | None


@dataclass
class Report:
    generated_at: str
    label_as_of: str
    end_date: str
    status: str
    mining_params: dict[str, Any]
    resolution_rows: list[ResolutionRow]
    window_starts: dict[str, str]
    sql_trace: list[dict[str, Any]]
    window_row_counts: dict[str, dict[str, int]]
    patterns_by_window: list[WindowPattern]
    robust_patterns: list[RobustPattern]
    shuffle_summary: dict[str, Any]
    candidates: list[CandidateRow]
    warnings: list[str]


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date {value!r}; expected YYYY-MM-DD") from exc


def _normalize_window(value: Any) -> str | None:
    text = str(value or "").strip().upper().replace(" ", "")
    aliases = {
        "1W": "1W",
        "WEEK": "1W",
        "1WK": "1W",
        "1WEEK": "1W",
        "1M": "1M",
        "1MO": "1M",
        "1MONTH": "1M",
        "3M": "3M",
        "3MO": "3M",
        "3MONTH": "3M",
        "6M": "6M",
        "6MO": "6M",
        "6MONTH": "6M",
    }
    return aliases.get(text)


def _clean_name(value: Any) -> str:
    text = str(value or "").upper()
    text = text.replace("&", " AND ")
    text = re.sub(r"\b(LTD|LIMITED|INDUSTRIES|INDUSTRY|INDIA|CORPORATION|CORP|CO|COMPANY)\b", " ", text)
    text = re.sub(r"[^A-Z0-9&]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _ticker_from_symbol(value: Any) -> str | None:
    symbol = normalize_nse_symbol(value)
    if not symbol:
        return None
    return symbol if symbol.startswith("^") else f"{symbol}.NS"


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(str(value).replace(",", "").replace("%", "").strip())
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


def _label_paths(label_dir: Path, explicit_paths: list[Path] | None) -> list[Path]:
    if explicit_paths:
        return [path for path in explicit_paths if path.exists()]
    if not label_dir.exists():
        return []
    return sorted(label_dir.glob("trendlyne_gainers_*.csv"))


def _load_raw_labels(paths: list[Path], label_as_of: date) -> tuple[pd.DataFrame, list[str]]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for path in paths:
        with path.open(newline="", encoding="utf-8") as f:
            for raw in csv.DictReader(f):
                if (raw.get("label_as_of") or label_as_of.isoformat())[:10] != label_as_of.isoformat():
                    continue
                source = raw.get("source") or ""
                if "seed" in source.lower():
                    warnings.append(f"Skipped seed label row from {path.name}; source={source!r}")
                    continue
                window = _normalize_window(raw.get("window"))
                if window is None:
                    continue
                rows.append(
                    {
                        "window": window,
                        "rank": _to_float(raw.get("rank")),
                        "symbol": raw.get("symbol") or raw.get("ticker"),
                        "ticker": raw.get("ticker"),
                        "company": raw.get("company") or raw.get("name"),
                        "source_file": str(path),
                        "trendlyne_return_pct": _to_float(raw.get("trendlyne_return_pct")),
                    }
                )
    return pd.DataFrame(rows), warnings


def _universe_lookup() -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    by_ticker: dict[str, dict[str, Any]] = {}
    by_clean_name: dict[str, str] = {}
    for entry in load_universe():
        ticker = str(entry["ticker"])
        by_ticker[ticker] = dict(entry)
        cleaned = _clean_name(entry.get("name"))
        if cleaned:
            by_clean_name[cleaned] = ticker
    return by_ticker, by_clean_name


def _unique_prefix_match(
    cleaned: str,
    by_clean_name: dict[str, str],
    valid_tickers: set[str],
) -> tuple[str | None, str | None]:
    """Resolve safely when a truncated Trendlyne label has one local prefix match."""
    if len(cleaned) < 4:
        return None, None
    cleaned_compact = cleaned.replace(" ", "")
    candidates: dict[str, str] = {}
    for universe_name, ticker in by_clean_name.items():
        if ticker not in valid_tickers:
            continue
        universe_compact = universe_name.replace(" ", "")
        if (
            universe_name.startswith(cleaned)
            or cleaned.startswith(universe_name)
            or universe_compact == cleaned_compact
        ):
            candidates[ticker] = universe_name
    if len(candidates) == 1:
        ticker, universe_name = next(iter(candidates.items()))
        return ticker, universe_name
    return None, None


def resolve_labels(
    labels: pd.DataFrame,
    valid_tickers: set[str],
) -> tuple[pd.DataFrame, list[ResolutionRow]]:
    by_ticker, by_clean_name = _universe_lookup()
    all_names = list(by_clean_name.keys())
    resolved_rows: list[dict[str, Any]] = []
    audit: list[ResolutionRow] = []
    if labels.empty:
        return labels.assign(resolved_ticker=pd.Series(dtype="object")), audit

    for _, row in labels.iterrows():
        window = str(row["window"])
        raw_symbol = row.get("symbol")
        company = str(row.get("company") or "")
        ticker = _ticker_from_symbol(row.get("ticker") or raw_symbol)
        confidence = "unresolved"
        reason = "no match"
        resolved = None
        if ticker and ticker in valid_tickers:
            resolved = ticker
            confidence = "direct_symbol"
            reason = "symbol/ticker exists in local OHLCV universe"
        else:
            cleaned = _clean_name(company)
            direct = by_clean_name.get(cleaned)
            if direct and direct in valid_tickers:
                resolved = direct
                confidence = "direct_name"
                reason = "normalized company name exact match"
            elif cleaned:
                prefix_ticker, prefix_name = _unique_prefix_match(
                    cleaned,
                    by_clean_name,
                    valid_tickers,
                )
                if prefix_ticker:
                    resolved = prefix_ticker
                    confidence = "prefix_name"
                    reason = f"unique normalized prefix match against {by_ticker[prefix_ticker]['name']}"
                else:
                    best = max(
                        all_names,
                        key=lambda name: SequenceMatcher(None, cleaned, name).ratio(),
                        default="",
                    )
                    score = SequenceMatcher(None, cleaned, best).ratio() if best else 0.0
                    candidate = by_clean_name.get(best)
                    if candidate and candidate in valid_tickers and score >= 0.88:
                        resolved = candidate
                        confidence = "fuzzy_name"
                        reason = f"fuzzy name score={score:.2f} against {by_ticker[candidate]['name']}"
        audit.append(
            ResolutionRow(
                window=window,
                trendlyne_name=company,
                raw_symbol=str(raw_symbol) if raw_symbol else None,
                resolved_ticker=resolved,
                confidence=confidence,
                reason=reason,
            )
        )
        out = row.to_dict()
        out["resolved_ticker"] = resolved
        out["resolution_confidence"] = confidence
        resolved_rows.append(out)
    return pd.DataFrame(resolved_rows), audit


def prior_trading_day(con: duckdb.DuckDBPyConnection, requested: date) -> date:
    row = con.execute("SELECT max(date) FROM ohlcv WHERE date <= ?", [requested]).fetchone()
    if row and row[0] is not None:
        return row[0]
    raise RuntimeError(f"no trading date on or before {requested}")


def active_universe_tickers(con: duckdb.DuckDBPyConnection, as_of: date) -> list[str]:
    rows = con.execute(
        """
        SELECT DISTINCT ticker
        FROM nifty500_membership
        WHERE entry_date <= ?
          AND (exit_date IS NULL OR exit_date > ?)
        ORDER BY ticker
        """,
        [as_of, as_of],
    ).fetchall()
    tickers = [str(row[0]) for row in rows if row[0]]
    if tickers:
        return sorted({ticker for ticker in tickers if ticker.endswith(".NS")})
    rows = con.execute(
        """
        SELECT DISTINCT ticker
        FROM ohlcv
        WHERE date <= ?
          AND ticker NOT LIKE '^%'
          AND ticker NOT LIKE 'NIFTY_%'
        ORDER BY ticker
        """,
        [as_of],
    ).fetchall()
    return [str(row[0]) for row in rows]


def load_ohlcv(con: duckdb.DuckDBPyConnection, ticker: str, as_of: date) -> pd.DataFrame:
    rows = con.execute(
        """
        SELECT date, open, high, low, close, volume
        FROM ohlcv
        WHERE ticker = ? AND date <= ?
        ORDER BY date
        """,
        [ticker, as_of],
    ).fetchall()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"])
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.set_index("date").sort_index()


def pct_return(close: pd.Series, bars: int) -> float | None:
    if close is None or len(close) <= bars:
        return None
    start = float(close.iloc[-bars - 1])
    end = float(close.iloc[-1])
    if not math.isfinite(start) or not math.isfinite(end) or start <= 0:
        return None
    return (end / start - 1.0) * 100.0


def days_since_52w_high(close: pd.Series) -> int | None:
    window = close.dropna().astype(float).tail(252)
    if window.empty:
        return None
    high = float(window.max())
    if not math.isfinite(high) or high <= 0:
        return None
    hits = np.flatnonzero(window.to_numpy() >= high * 0.999999)
    if len(hits) == 0:
        return None
    return int(len(window) - 1 - hits[-1])


def days_above_ema_streak(close: pd.Series, ema: pd.Series) -> int | None:
    aligned = pd.DataFrame({"close": close.astype(float), "ema": ema}).dropna()
    if aligned.empty:
        return None
    count = 0
    for _, row in aligned.iloc[::-1].iterrows():
        if float(row["close"]) >= float(row["ema"]):
            count += 1
        else:
            break
    return count


def bucket_value(value: float | None, cuts: list[tuple[float, str]], default: str = "NA") -> str:
    if value is None or not math.isfinite(value):
        return default
    for limit, label in cuts:
        if value < limit:
            return label
    return cuts[-1][1].replace("<", ">=")


def add_buckets(row: dict[str, Any]) -> dict[str, Any]:
    row["rsi_bucket"] = bucket_value(
        row.get("rsi_14"),
        [(30, "<30"), (45, "30-45"), (55, "45-55"), (65, "55-65"), (75, "65-75"), (85, "75-85"), (999, ">85")],
    )
    row["rsi_weekly_bucket"] = bucket_value(
        row.get("rsi_14_weekly"),
        [(30, "<30"), (45, "30-45"), (55, "45-55"), (65, "55-65"), (75, "65-75"), (85, "75-85"), (999, ">85")],
    )
    row["adx_bucket"] = bucket_value(row.get("adx_14"), [(15, "<15"), (25, "15-25"), (35, "25-35"), (50, "35-50"), (999, ">50")])
    row["atr_pct_bucket"] = bucket_value(row.get("atr_pct"), [(2, "<2"), (4, "2-4"), (6, "4-6"), (999, ">6")])
    row["bb_width_bucket"] = bucket_value(row.get("bb_width_pct"), [(5, "<5"), (10, "5-10"), (20, "10-20"), (999, ">20")])
    row["pct_from_52w_high_bucket"] = bucket_value(row.get("pct_from_52w_high"), [(-30, "<-30"), (-15, "-30:-15"), (-5, "-15:-5"), (0.01, "-5:0"), (999, ">=0")])
    for col in ("ret_5d", "ret_21d", "ret_63d", "ret_21d_vs_nifty"):
        row[f"{col}_bucket"] = bucket_value(row.get(f"{col}_pct"), [(-10, "<-10"), (0, "-10:0"), (10, "0:10"), (25, "10:25"), (999, ">25")])
    row["rs_vs_nifty_bucket"] = row["ret_21d_vs_nifty_bucket"]
    for ema in ("ema21", "ema50", "ema200"):
        gap = row.get(f"close_vs_{ema}_pct")
        row[f"close_vs_{ema}_bucket"] = "above" if gap is not None and math.isfinite(gap) and gap >= 0 else "below"
    ratio = row.get("volume_20d_vs_60d")
    row["volume_regime"] = bucket_value(ratio, [(0.8, "<0.8x"), (1.2, "0.8-1.2x"), (2.0, "1.2-2x"), (999, ">2x")])
    turnover_ratio = row.get("turnover_5d_vs_60d")
    row["turnover_5d_vs_60d_bucket"] = bucket_value(
        turnover_ratio,
        [(0.8, "<0.8x"), (1.2, "0.8-1.2x"), (2.0, "1.2-2x"), (999, ">2x")],
    )
    row["days_since_52w_high_bucket"] = bucket_value(
        row.get("days_since_52w_high"),
        [(6, "0-5"), (22, "6-21"), (64, "22-63"), (127, "64-126"), (9999, ">126")],
    )
    row["days_above_ema50_streak_bucket"] = bucket_value(
        row.get("days_above_ema50_streak"),
        [(1, "0"), (6, "1-5"), (22, "6-21"), (64, "22-63"), (9999, ">63")],
    )
    return row


def feature_for_ticker(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    as_of: date,
    benchmark_ret21: float | None,
    universe_entry: dict[str, Any] | None,
) -> dict[str, Any] | None:
    df = load_ohlcv(con, ticker, as_of)
    if df.empty or len(df) < 65:
        return None
    per = _series_per_bar(df)
    latest = per.iloc[-1]
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)
    last_close = float(close.iloc[-1])
    atr_14 = float(latest.get("atr_14")) if pd.notna(latest.get("atr_14")) else None
    ret21 = pct_return(close, 21)
    turnover = close * volume
    turnover_5d_avg = float(turnover.tail(5).mean()) if len(turnover) >= 5 else None
    turnover_60d_avg = float(turnover.tail(60).mean()) if len(turnover) >= 60 else None
    row: dict[str, Any] = {
        "ticker": ticker,
        "date": as_of.isoformat(),
        "sector": str((universe_entry or {}).get("sector") or "Unknown"),
        "close": last_close,
        "rsi_14": float(latest.get("rsi_14")) if pd.notna(latest.get("rsi_14")) else None,
        "rsi_14_weekly": float(latest.get("rsi_14_w")) if pd.notna(latest.get("rsi_14_w")) else None,
        "adx_14": float(latest.get("adx_14")) if pd.notna(latest.get("adx_14")) else None,
        "di_plus": float(latest.get("di_plus")) if pd.notna(latest.get("di_plus")) else None,
        "di_minus": float(latest.get("di_minus")) if pd.notna(latest.get("di_minus")) else None,
        "atr_pct": (atr_14 / last_close * 100.0) if atr_14 is not None and last_close > 0 else None,
        "bb_width_pct": float(latest.get("bb_width_pct")) if pd.notna(latest.get("bb_width_pct")) else None,
        "pct_from_52w_high": float(latest.get("pct_from_52w_high")) if pd.notna(latest.get("pct_from_52w_high")) else None,
        "ret_5d_pct": pct_return(close, 5),
        "ret_21d_pct": ret21,
        "ret_63d_pct": pct_return(close, 63),
        "close_vs_ema21_pct": ((last_close / float(latest.get("ema_21")) - 1.0) * 100.0) if pd.notna(latest.get("ema_21")) and float(latest.get("ema_21")) > 0 else None,
        "close_vs_ema50_pct": ((last_close / float(latest.get("ema_50")) - 1.0) * 100.0) if pd.notna(latest.get("ema_50")) and float(latest.get("ema_50")) > 0 else None,
        "close_vs_ema200_pct": ((last_close / float(latest.get("ema_200")) - 1.0) * 100.0) if pd.notna(latest.get("ema_200")) and float(latest.get("ema_200")) > 0 else None,
        "volume_20d_avg": float(volume.tail(20).mean()) if len(volume) >= 20 else None,
        "volume_60d_avg": float(volume.tail(60).mean()) if len(volume) >= 60 else None,
        "turnover_5d_avg": turnover_5d_avg,
        "turnover_60d_avg": turnover_60d_avg,
        "turnover_5d_vs_60d": (
            turnover_5d_avg / turnover_60d_avg
            if turnover_5d_avg is not None and turnover_60d_avg and turnover_60d_avg > 0
            else None
        ),
        "turnover_20d_cr": float((close.tail(20) * volume.tail(20)).median() / 1e7) if len(close) >= 20 else None,
        "atr_14": atr_14,
        "days_since_52w_high": days_since_52w_high(close),
        "days_above_ema50_streak": days_above_ema_streak(close, per["ema_50"]),
    }
    row["volume_20d_vs_60d"] = (
        row["volume_20d_avg"] / row["volume_60d_avg"]
        if row["volume_20d_avg"] is not None and row["volume_60d_avg"]
        else None
    )
    row["ret_21d_vs_nifty_pct"] = (
        ret21 - benchmark_ret21 if ret21 is not None and benchmark_ret21 is not None else None
    )
    return add_buckets(row)


def build_snapshot(
    con: duckdb.DuckDBPyConnection,
    tickers: list[str],
    as_of: date,
) -> pd.DataFrame:
    benchmark_df = load_ohlcv(con, BENCHMARK_TICKER, as_of)
    benchmark_ret21 = pct_return(benchmark_df["close"], 21) if not benchmark_df.empty else None
    by_ticker, _ = _universe_lookup()
    rows = []
    for ticker in tickers:
        row = feature_for_ticker(con, ticker, as_of, benchmark_ret21, by_ticker.get(ticker))
        if row is not None:
            rows.append(row)
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["sector"] = frame["sector"].fillna("Unknown").replace("", "Unknown")
    frame["sector_ret21_rank_pct"] = (
        frame.groupby("sector")["ret_21d_pct"]
        .rank(method="average", pct=True, ascending=True)
        .mul(100.0)
    )
    frame["sector_ret21_rank_bucket"] = frame["sector_ret21_rank_pct"].apply(
        lambda value: (
            "top10"
            if pd.notna(value) and value >= 90
            else "top25"
            if pd.notna(value) and value >= 75
            else "mid"
            if pd.notna(value) and value >= 25
            else "bottom25"
            if pd.notna(value)
            else "NA"
        )
    )
    return frame


def mine_patterns(
    df: pd.DataFrame,
    window: str,
    *,
    single_min_lift: float = 2.0,
    pair_min_lift: float = 2.0,
    single_min_winner_freq: float = 0.30,
    pair_min_winner_freq: float = 0.25,
) -> list[WindowPattern]:
    if df.empty or "is_winner" not in df:
        return []
    winners = df[df["is_winner"]]
    winner_total = len(winners)
    universe_total = len(df)
    if winner_total == 0 or universe_total == 0:
        return []
    out: list[WindowPattern] = []

    def add_if_pass(
        pattern: PatternKey,
        mask: pd.Series,
        min_winner_freq: float,
        min_lift: float,
    ) -> None:
        winner_count = int(mask[df["is_winner"]].sum())
        universe_count = int(mask.sum())
        winner_freq = winner_count / winner_total
        universe_freq = universe_count / universe_total if universe_total else 0.0
        lift = winner_freq / universe_freq if universe_freq else 0.0
        if lift >= min_lift and winner_freq >= min_winner_freq:
            out.append(
                WindowPattern(
                    window=window,
                    pattern=pattern.label(),
                    kind=pattern.kind,
                    winner_count=winner_count,
                    winner_total=winner_total,
                    universe_count=universe_count,
                    universe_total=universe_total,
                    winner_freq_pct=winner_freq * 100.0,
                    universe_freq_pct=universe_freq * 100.0,
                    lift=lift,
                )
            )

    for feature in SINGLE_FEATURES:
        if feature not in df:
            continue
        for bucket in sorted(value for value in df[feature].dropna().unique() if value != "NA"):
            add_if_pass(
                PatternKey("single", feature, str(bucket)),
                df[feature] == bucket,
                single_min_winner_freq,
                single_min_lift,
            )

    for left, right in PAIR_FEATURES:
        if left not in df or right not in df:
            continue
        combos = df[[left, right]].dropna().drop_duplicates()
        for _, combo in combos.iterrows():
            a = str(combo[left])
            b = str(combo[right])
            if "NA" in {a, b}:
                continue
            add_if_pass(
                PatternKey("pair", left, a, right, b),
                (df[left] == a) & (df[right] == b),
                pair_min_winner_freq,
                pair_min_lift,
            )
    return out


def synthesize_patterns(
    patterns: list[WindowPattern],
    *,
    min_lift: float = 2.0,
    min_windows: int = 2,
    min_avg_winner_freq_pct: float = 25.0,
) -> list[RobustPattern]:
    grouped: dict[str, list[WindowPattern]] = defaultdict(list)
    for pattern in patterns:
        grouped[pattern.pattern].append(pattern)
    out: list[RobustPattern] = []
    for label, rows in grouped.items():
        windows = sorted({row.window for row in rows if row.lift >= min_lift})
        avg_freq = float(np.mean([row.winner_freq_pct for row in rows]))
        avg_lift = float(np.mean([row.lift for row in rows]))
        robust = len(windows) >= min_windows and avg_freq >= min_avg_winner_freq_pct
        if robust:
            out.append(
                RobustPattern(
                    pattern=label,
                    kind=rows[0].kind,
                    windows=windows,
                    lifts={row.window: row.lift for row in rows},
                    avg_winner_freq_pct=avg_freq,
                    avg_lift=avg_lift,
                    robust=True,
                )
            )
    out.sort(key=lambda row: (-len(row.windows), -row.avg_lift, row.pattern))
    return out


def shuffle_sanity(
    snapshots: dict[str, pd.DataFrame],
    *,
    runs: int,
    single_min_lift: float,
    pair_min_lift: float,
    single_min_winner_freq: float,
    pair_min_winner_freq: float,
    synth_min_lift: float,
    min_pattern_windows: int,
    min_avg_winner_freq_pct: float,
    seed: int = 42,
) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    counts: list[int] = []
    for _ in range(runs):
        shuffled_patterns: list[WindowPattern] = []
        for window, df in snapshots.items():
            if df.empty or "is_winner" not in df:
                continue
            n = int(df["is_winner"].sum())
            if n <= 0 or len(df) < n:
                continue
            fake = df.copy()
            fake["is_winner"] = False
            picks = rng.choice(fake.index.to_numpy(), size=n, replace=False)
            fake.loc[picks, "is_winner"] = True
            shuffled_patterns.extend(
                mine_patterns(
                    fake,
                    window,
                    single_min_lift=single_min_lift,
                    pair_min_lift=pair_min_lift,
                    single_min_winner_freq=single_min_winner_freq,
                    pair_min_winner_freq=pair_min_winner_freq,
                )
            )
        counts.append(
            len(
                synthesize_patterns(
                    shuffled_patterns,
                    min_lift=synth_min_lift,
                    min_windows=min_pattern_windows,
                    min_avg_winner_freq_pct=min_avg_winner_freq_pct,
                )
            )
        )
    return {
        "runs": runs,
        "mean_robust_patterns": float(np.mean(counts)) if counts else None,
        "max_robust_patterns": int(max(counts)) if counts else 0,
        "counts": counts,
    }


def parse_pattern(label: str) -> list[tuple[str, str]]:
    parts = []
    for chunk in label.split(" AND "):
        feature, bucket = chunk.split("=", 1)
        parts.append((feature, bucket))
    return parts


def pattern_mask(df: pd.DataFrame, pattern_label: str) -> pd.Series:
    mask = pd.Series(True, index=df.index)
    for feature, bucket in parse_pattern(pattern_label):
        mask &= df[feature].astype(str) == bucket
    return mask


def enrich_candidates(
    con: duckdb.DuckDBPyConnection,
    today_frame: pd.DataFrame,
    robust: list[RobustPattern],
    end_date: date,
) -> list[CandidateRow]:
    if today_frame.empty or not robust:
        return []
    by_ticker, _ = _universe_lookup()
    scores = pd.DataFrame({"ticker": today_frame["ticker"]})
    scores["score"] = 0.0
    scores["matched_patterns"] = [[] for _ in range(len(scores))]
    for pattern in robust:
        mask = pattern_mask(today_frame, pattern.pattern)
        for idx in today_frame.index[mask]:
            pos = scores.index[scores["ticker"] == today_frame.loc[idx, "ticker"]][0]
            scores.at[pos, "score"] += pattern.avg_lift
            scores.at[pos, "matched_patterns"].append(pattern.pattern)
    scores = scores[scores["score"] > 0].sort_values(["score", "ticker"], ascending=[False, True])
    rows: list[CandidateRow] = []
    for _, score_row in scores.head(20).iterrows():
        ticker = str(score_row["ticker"])
        frow = today_frame[today_frame["ticker"] == ticker].iloc[0]
        br = con.execute(
            """
            SELECT setup_name, median_return_pct, win_rate_pct
            FROM base_rates
            WHERE ticker = ? AND horizon_days = 21
            ORDER BY median_return_pct DESC NULLS LAST, win_rate_pct DESC NULLS LAST
            LIMIT 1
            """,
            [ticker],
        ).fetchone()
        close = _to_float(frow.get("close"))
        atr14 = _to_float(frow.get("atr_14"))
        rows.append(
            CandidateRow(
                ticker=ticker,
                name=by_ticker.get(ticker, {}).get("name"),
                sector=by_ticker.get(ticker, {}).get("sector"),
                score=float(score_row["score"]),
                matched_patterns=list(score_row["matched_patterns"]),
                ret_63d_pct=_to_float(frow.get("ret_63d_pct")),
                base_rate_setup=str(br[0]) if br else None,
                base_rate_median_21d_pct=float(br[1]) if br and br[1] is not None else None,
                base_rate_win_21d_pct=float(br[2]) if br and br[2] is not None else None,
                turnover_20d_cr=_to_float(frow.get("turnover_20d_cr")),
                close=close,
                suggested_stop=(close - 2 * atr14) if close and atr14 else None,
                suggested_target=(close + 3 * atr14) if close and atr14 else None,
            )
        )
    return rows


def write_markdown(path: Path, report: Report) -> None:
    report_title = (
        "# Trendlyne Winner Pattern Mining - Relaxed Exploratory Run"
        if report.mining_params.get("mode") == "relaxed_exploratory"
        else "# Trendlyne Winner Pattern Mining - Strict Run"
    )
    lines = [
        report_title,
        "",
        f"Generated at: `{report.generated_at}`",
        f"End date: `{report.end_date}`",
        f"Status: `{report.status}`",
        "",
        "## Mining Parameters",
        "",
    ]
    for key, value in report.mining_params.items():
        lines.append(f"- `{key}`: `{value}`")
    lines.extend([
        "",
        "## SQL Trace",
        "",
    ])
    for item in report.sql_trace:
        lines.append(f"Rows: `{item['row_count']}`")
        lines.append("```sql")
        lines.append(str(item["sql"]).strip())
        lines.append("```")
    lines.extend(["", "## Ticker Resolution", ""])
    by_window = Counter(row.window for row in report.resolution_rows)
    ok_by_window = Counter(row.window for row in report.resolution_rows if row.resolved_ticker)
    if not report.resolution_rows:
        lines.append("No non-seed Trendlyne label rows were available locally.")
    else:
        lines.append("| Window | Resolved | Total | Rate |")
        lines.append("|---|---:|---:|---:|")
        for window in WINDOW_START_REQUESTS:
            total = by_window[window]
            ok = ok_by_window[window]
            rate = (ok / total * 100.0) if total else 0.0
            lines.append(f"| {window} | {ok} | {total} | {rate:.1f}% |")
    lines.extend(["", "## Window Starts", ""])
    for window, start in report.window_starts.items():
        counts = report.window_row_counts.get(window, {})
        lines.append(
            f"- `{window}` start `{start}`: winners `{counts.get('winners', 0)}`, "
            f"universe rows `{counts.get('universe', 0)}`"
        )
    lines.extend(["", "## Section A: Patterns Discovered", ""])
    if not report.robust_patterns:
        lines.append("No robust patterns survived the strict lift/frequency gates.")
    else:
        lines.append("| Pattern | Windows | Avg Lift | Avg Winner Freq | Validation |")
        lines.append("|---|---|---:|---:|---|")
        for pattern in report.robust_patterns:
            lines.append(
                f"| `{pattern.pattern}` | {', '.join(pattern.windows)} | "
                f"{pattern.avg_lift:.2f} | {pattern.avg_winner_freq_pct:.1f}% | "
                f"{pattern.validation_status} |"
            )
    lines.extend(["", "## Section B: Today's Pattern-Match List", ""])
    if not report.candidates:
        if report.status == "shuffle_parity_failed":
            lines.append(
                "Strict miner found 0 patterns; relaxed miner shuffle-parity test failed; "
                "no pattern-based recommendations."
            )
        else:
            lines.append("No current candidates were produced because no robust patterns survived.")
    else:
        lines.append("| Rank | Ticker | Sector | Score | 63d Ret | Base Edge | Stop | Target |")
        lines.append("|---:|---|---|---:|---:|---:|---:|---:|")
        for idx, row in enumerate(report.candidates, start=1):
            lines.append(
                f"| {idx} | `{row.ticker}` | {row.sector or ''} | {row.score:.2f} | "
                f"{row.ret_63d_pct if row.ret_63d_pct is not None else float('nan'):.2f}% | "
                f"{row.base_rate_median_21d_pct if row.base_rate_median_21d_pct is not None else float('nan'):.2f}% | "
                f"{row.suggested_stop if row.suggested_stop is not None else float('nan'):.2f} | "
                f"{row.suggested_target if row.suggested_target is not None else float('nan'):.2f} |"
            )
    lines.extend(["", "## Section C: Honest Verdict", ""])
    if report.robust_patterns:
        if report.status == "shuffle_parity_failed":
            lines.append(
                "Strict miner found 0 patterns; relaxed miner shuffle-parity test failed; "
                "no pattern-based recommendations."
            )
            lines.append(
                "The patterns above are diagnostics only and must not be surfaced as a watchlist."
            )
            lines.append(
                "Next step: add non-indicator features and rerun strict mining rather than trading relaxed output."
            )
        else:
            lines.append(
                f"{len(report.robust_patterns)} robust patterns survived, pending deeper validation."
            )
            lines.append("The candidate list should be compared against a plain 63d momentum sort before use.")
            lines.append("Next step: import full Trendlyne labels for every window and rerun this script.")
    else:
        lines.append("Zero robust patterns survived with the labels available locally.")
        if report.status == "insufficient_labels":
            lines.append("This run cannot produce a high-conviction list without full non-seed Trendlyne labels.")
            lines.append("Next step: import the complete 1W/1M/3M/6M Trendlyne tables, then rerun.")
        else:
            lines.append(
                "The strict expanded OHLCV/sector/turnover buckets did not separate Trendlyne winners "
                "from the PIT universe strongly enough to emit candidates."
            )
            lines.append(
                "Next step: inspect sector/theme and event/fundamental overlays before "
                "rewriting templates; do not lower the lift gates just to force a list."
            )
    if report.warnings:
        lines.extend(["", "## Warnings", ""])
        for warning in report.warnings:
            lines.append(f"- {warning}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Strict no-lookahead Trendlyne winner miner.")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--label-dir", type=Path, default=DATA_DIR / "trendlyne")
    parser.add_argument("--label-csv", type=Path, nargs="*")
    parser.add_argument("--label-as-of", type=_iso_date, default=date(2026, 4, 28))
    parser.add_argument("--end-date", type=_iso_date, default=date(2026, 4, 27))
    parser.add_argument("--report-dir", type=Path, default=DATA_DIR / "reports")
    parser.add_argument("--shuffle-runs", type=int, default=20)
    parser.add_argument(
        "--relaxed",
        action="store_true",
        help="Use exploratory relaxed gates. Output is suggestive, not strict validation.",
    )
    parser.add_argument("--single-min-lift", type=float)
    parser.add_argument("--pair-min-lift", type=float)
    parser.add_argument("--single-min-winner-freq-pct", type=float)
    parser.add_argument("--pair-min-winner-freq-pct", type=float)
    parser.add_argument("--synth-min-lift", type=float)
    parser.add_argument("--min-pattern-windows", type=int)
    parser.add_argument("--min-avg-winner-freq-pct", type=float)
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    source_db = args.db.resolve()
    label_paths = _label_paths(args.label_dir, args.label_csv)
    raw_labels, warnings_out = _load_raw_labels(label_paths, args.label_as_of)
    generated_at = datetime.now(UTC)
    relaxed_defaults = {
        "single_min_lift": 1.35,
        "pair_min_lift": 1.35,
        "single_min_winner_freq_pct": 20.0,
        "pair_min_winner_freq_pct": 15.0,
        "synth_min_lift": 1.35,
        "min_pattern_windows": 2,
        "min_avg_winner_freq_pct": 15.0,
    }
    strict_defaults = {
        "single_min_lift": 2.0,
        "pair_min_lift": 2.0,
        "single_min_winner_freq_pct": 25.0,
        "pair_min_winner_freq_pct": 25.0,
        "synth_min_lift": 2.0,
        "min_pattern_windows": 2,
        "min_avg_winner_freq_pct": 25.0,
    }
    defaults = relaxed_defaults if args.relaxed else strict_defaults
    mining_params = {
        "mode": "relaxed_exploratory" if args.relaxed else "strict",
        "single_min_lift": args.single_min_lift
        if args.single_min_lift is not None
        else defaults["single_min_lift"],
        "pair_min_lift": args.pair_min_lift
        if args.pair_min_lift is not None
        else defaults["pair_min_lift"],
        "single_min_winner_freq_pct": args.single_min_winner_freq_pct
        if args.single_min_winner_freq_pct is not None
        else defaults["single_min_winner_freq_pct"],
        "pair_min_winner_freq_pct": args.pair_min_winner_freq_pct
        if args.pair_min_winner_freq_pct is not None
        else defaults["pair_min_winner_freq_pct"],
        "synth_min_lift": args.synth_min_lift
        if args.synth_min_lift is not None
        else defaults["synth_min_lift"],
        "min_pattern_windows": args.min_pattern_windows
        if args.min_pattern_windows is not None
        else defaults["min_pattern_windows"],
        "min_avg_winner_freq_pct": args.min_avg_winner_freq_pct
        if args.min_avg_winner_freq_pct is not None
        else defaults["min_avg_winner_freq_pct"],
    }
    sql_trace: list[dict[str, Any]] = []
    report_dir = args.report_dir
    report_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(source_db), read_only=True)
    try:
        valid_tickers = {
            str(row[0])
            for row in con.execute(
                "SELECT DISTINCT ticker FROM ohlcv WHERE ticker NOT LIKE '^%' AND ticker NOT LIKE 'NIFTY_%'"
            ).fetchall()
        }
        labels, resolution_rows = resolve_labels(raw_labels, valid_tickers)
        end_date = prior_trading_day(con, args.end_date)
        window_starts = {
            window: prior_trading_day(con, requested)
            for window, requested in WINDOW_START_REQUESTS.items()
        }
        active_sql = """
        SELECT DISTINCT ticker
        FROM nifty500_membership
        WHERE entry_date <= ?
          AND (exit_date IS NULL OR exit_date > ?)
        """
        row_count = con.execute(
            "SELECT count(*) FROM nifty500_membership WHERE entry_date <= ? AND (exit_date IS NULL OR exit_date > ?)",
            [end_date, end_date],
        ).fetchone()[0]
        sql_trace.append({"sql": active_sql, "row_count": int(row_count)})
        sql_trace.append(
            {
                "sql": "SELECT date, open, high, low, close, volume FROM ohlcv WHERE ticker = ? AND date <= ? ORDER BY date",
                "row_count": int(
                    con.execute("SELECT count(*) FROM ohlcv WHERE date <= ?", [end_date]).fetchone()[0]
                ),
            }
        )

        snapshots: dict[str, pd.DataFrame] = {}
        row_counts: dict[str, dict[str, int]] = {}
        all_patterns: list[WindowPattern] = []
        fatal_missing = False
        for window, start in window_starts.items():
            active = active_universe_tickers(con, start)
            frame = build_snapshot(con, active, start)
            window_labels = labels[labels.get("window", pd.Series(dtype=str)) == window] if not labels.empty else pd.DataFrame()
            winners = sorted(set(window_labels["resolved_ticker"].dropna())) if not window_labels.empty else []
            frame["is_winner"] = frame["ticker"].isin(winners) if not frame.empty else False
            snapshots[window] = frame
            row_counts[window] = {"winners": int(frame["is_winner"].sum()) if not frame.empty else 0, "universe": len(frame)}
            if row_counts[window]["winners"] < MIN_LABEL_ROWS:
                fatal_missing = True
                warnings_out.append(
                    f"{window}: only {row_counts[window]['winners']} resolved non-seed labels; need at least {MIN_LABEL_ROWS}."
                )
            else:
                all_patterns.extend(
                    mine_patterns(
                        frame,
                        window,
                        single_min_lift=float(mining_params["single_min_lift"]),
                        pair_min_lift=float(mining_params["pair_min_lift"]),
                        single_min_winner_freq=float(mining_params["single_min_winner_freq_pct"]) / 100.0,
                        pair_min_winner_freq=float(mining_params["pair_min_winner_freq_pct"]) / 100.0,
                    )
                )

        robust = (
            []
            if fatal_missing
            else synthesize_patterns(
                all_patterns,
                min_lift=float(mining_params["synth_min_lift"]),
                min_windows=int(mining_params["min_pattern_windows"]),
                min_avg_winner_freq_pct=float(mining_params["min_avg_winner_freq_pct"]),
            )
        )
        shuffle = (
            {"runs": args.shuffle_runs, "mean_robust_patterns": None, "max_robust_patterns": 0, "counts": []}
            if fatal_missing
            else shuffle_sanity(
                snapshots,
                runs=args.shuffle_runs,
                single_min_lift=float(mining_params["single_min_lift"]),
                pair_min_lift=float(mining_params["pair_min_lift"]),
                single_min_winner_freq=float(mining_params["single_min_winner_freq_pct"]) / 100.0,
                pair_min_winner_freq=float(mining_params["pair_min_winner_freq_pct"]) / 100.0,
                synth_min_lift=float(mining_params["synth_min_lift"]),
                min_pattern_windows=int(mining_params["min_pattern_windows"]),
                min_avg_winner_freq_pct=float(mining_params["min_avg_winner_freq_pct"]),
            )
        )
        recommendations_blocked = False
        if robust and shuffle.get("max_robust_patterns", 0) >= len(robust):
            warnings_out.append(
                "Shuffle sanity produced similar robust-pattern counts; no pattern-based recommendations."
            )
            recommendations_blocked = True
            for pattern in robust:
                pattern.validation_status = "shuffle_parity_failed"
                pattern.validation_detail = "Random labels produced a similar robust-pattern count."
        today_active = active_universe_tickers(con, end_date)
        today_frame = build_snapshot(con, today_active, end_date)
        candidates = (
            []
            if fatal_missing or recommendations_blocked or not robust
            else enrich_candidates(con, today_frame, robust, end_date)
        )
        status = (
            "insufficient_labels"
            if fatal_missing
            else "shuffle_parity_failed"
            if recommendations_blocked
            else "no_robust_patterns"
            if not robust
            else "ok"
        )
        report = Report(
            generated_at=generated_at.isoformat(),
            label_as_of=args.label_as_of.isoformat(),
            end_date=end_date.isoformat(),
            status=status,
            mining_params=mining_params,
            resolution_rows=resolution_rows,
            window_starts={window: value.isoformat() for window, value in window_starts.items()},
            sql_trace=sql_trace,
            window_row_counts=row_counts,
            patterns_by_window=all_patterns,
            robust_patterns=robust,
            shuffle_summary=shuffle,
            candidates=candidates,
            warnings=warnings_out,
        )
    finally:
        con.close()

    stamp = generated_at.strftime("%Y%m%d-%H%M%S")
    md_path = report_dir / f"trendlyne_winner_pattern_mining_{stamp}.md"
    json_path = report_dir / f"trendlyne_winner_pattern_mining_{stamp}.json"
    write_markdown(md_path, report)
    json_path.write_text(json.dumps(_json_safe(asdict(report)), indent=2) + "\n", encoding="utf-8")
    print(md_path)
    print(json_path)
    print(f"status={report.status}")
    for warning in warnings_out[:8]:
        print(f"warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
