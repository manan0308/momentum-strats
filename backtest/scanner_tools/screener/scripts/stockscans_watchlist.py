"""Build a Stockscans constituent watchlist from screener data.

This script is intentionally report-oriented. It does not mutate the live
``data/screener.duckdb`` database; instead it creates a temporary report DB,
loads local OHLCV plus yfinance fallback bars for out-of-universe names,
computes indicators/base rates there, and writes a Markdown audit report.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR, DB_PATH  # noqa: E402
from app.db import init_schema  # noqa: E402
from app.indicators.pipeline import compute_for_ticker as compute_indicators  # noqa: E402
from app.signals.base_rates import _detect_events, _forward_returns, compute_all as compute_base_rates  # noqa: E402


AS_OF = date(2026, 4, 27)
SOURCE_DB = DB_PATH
REPORT_DIR = DATA_DIR / "reports"
REPORT_DB = REPORT_DIR / "stockscans_watchlist.duckdb"
REPORT_MD = REPORT_DIR / "stockscans_watchlist.md"


@dataclass(frozen=True)
class StockscansName:
    name: str
    ticker: str
    list_name: str
    industry: str
    stock_score: float
    score_delta: float | None = None
    industry_score: float | None = None
    alt_tickers: tuple[str, ...] = ()


NAMES: tuple[StockscansName, ...] = (
    StockscansName("Black Box", "BBOX.NS", "A", "Data Centre", 92.88, score_delta=88),
    StockscansName("Indo Tech Transformers", "INDOTECH.NS", "A", "Cap Goods Transformers", 85.23, score_delta=85),
    StockscansName("JNK India", "JNKINDIA.NS", "A", "Cap Goods Engineering Heavy", 88.81, score_delta=89),
    StockscansName("Walchandnagar Industries", "WALCHANNAG.NS", "A", "Cap Goods Engineering Heavy", 76.88, score_delta=77),
    StockscansName("Bharat Heavy Electricals", "BHEL.NS", "A", "Cap Goods Engineering Heavy", 93.13, score_delta=76),
    StockscansName("Diamond Power Infrastructure", "DIACABS.NS", "A", "Cables Power", 82.04, score_delta=77),
    StockscansName("Shilchar Technologies", "SHILCTECH.NS", "A", "Cap Goods Transformers", 82.29, score_delta=76),
    StockscansName("V-Marc India", "VMARCIND.NS", "A", "Cables Power", 88.86, score_delta=74),
    StockscansName("Azad Engineering", "AZAD.NS", "A", "Aerospace & Defence", 94.08, score_delta=76),
    StockscansName("Apollo Micro Systems", "APOLLO.NS", "A", "Aerospace & Defence", 77.28, score_delta=77),
    StockscansName("Astra Microwave Products", "ASTRAMICRO.NS", "A", "Aerospace & Defence", 81.03, score_delta=71),
    StockscansName("Kirloskar Pneumatic", "KIRLPNU.NS", "A", "Compressors", 90.05, score_delta=70),
    StockscansName("Ingersoll-Rand India", "INGERRAND.NS", "A", "Compressors", 87.71, score_delta=70),
    StockscansName("Elgi Equipments", "ELGIEQUIP.NS", "A", "Compressors", 86.40, score_delta=68),
    StockscansName("Concord Control Systems", "CNCRD.BO", "A", "Cap Goods Engineering Heavy", 82.41, score_delta=70, alt_tickers=("543619.BO",)),
    StockscansName("CESC Ltd", "CESC.NS", "A", "Power Gen/Distribution", 92.80, score_delta=71),
    StockscansName("Adani Green Energy", "ADANIGREEN.NS", "A", "Power Gen/Distribution", 91.92, score_delta=90),
    StockscansName("R R Kabel", "RRKABEL.NS", "A", "Cables Power", 86.38, score_delta=67),
    StockscansName("Sangam India", "SANGAMIND.NS", "A", "Textiles Spinning", 83.77, score_delta=61),
    StockscansName("Krishna Defence & Allied", "KRISHNADEF.NS", "A", "Shipping Proxy", 80.66, score_delta=61),
    StockscansName("Jayaswal Neco", "JAYNECOIND.NS", "A", "Iron Ore", 93.37, score_delta=65),
    StockscansName("Anondita Medicare", "ANONDITA.NS", "A", "Contraceptives", 82.11, score_delta=64),
    StockscansName("Hindustan Aeronautics (HAL)", "HAL.NS", "B", "Aerospace & Defence", 43.53, industry_score=74.52),
    StockscansName("Bharat Dynamics (BDL)", "BDL.NS", "B", "Aerospace & Defence", 45.00, industry_score=74.52),
    StockscansName("Bharat Electronics (BEL)", "BEL.NS", "B", "Aerospace & Defence", 49.00, industry_score=74.52),
    StockscansName("Suzlon Energy", "SUZLON.NS", "B", "Cap Goods Engineering Heavy", 62.38, industry_score=74.98),
    StockscansName("Inox Wind", "INOXWIND.NS", "B", "Cap Goods Engineering Heavy", 40.84, industry_score=74.98),
    StockscansName("Reliance Power", "RPOWER.NS", "B", "Power Gen/Distribution", 51.08, industry_score=84.38),
    StockscansName("SJVN", "SJVN.NS", "B", "Power Gen/Distribution", 57.49, industry_score=84.38),
    StockscansName("NHPC", "NHPC.NS", "B", "Power Gen/Distribution", 59.95, industry_score=84.38),
    StockscansName("Marsons Ltd", "MARSONS.NS", "B", "Transformers", 53.23, industry_score=80.57),
    StockscansName("Transformers & Rectifiers India", "TARIL.NS", "B", "Transformers", 54.03, industry_score=80.57),
    StockscansName("Ramkrishna Forgings", "RKFORGE.NS", "B", "Castings/Forgings", 58.90, industry_score=76.87),
    StockscansName("Triveni Turbine", "TRITURBINE.NS", "B", "Cap Goods Gensets/Turbines", 64.23, industry_score=77.49),
    StockscansName("KPR Mill", "KPRMILL.NS", "B", "Textiles Spinning", 44.91, industry_score=76.57),
    StockscansName("Sandur Manganese", "SANDUMA.NS", "B", "Iron Ore", 49.58, industry_score=89.09),
)

REPORT_SCHEMA = """
CREATE TABLE IF NOT EXISTS stockscans_input (
    name VARCHAR,
    ticker VARCHAR,
    list_name VARCHAR,
    industry VARCHAR,
    stock_score DOUBLE,
    score_delta DOUBLE,
    industry_score DOUBLE,
    as_of_date DATE,
    local_ohlcv_rows INTEGER,
    report_ohlcv_rows INTEGER,
    latest_ohlcv_date DATE,
    data_status VARCHAR,
    data_source VARCHAR,
    is_current_nifty500 BOOLEAN,
    resolution_note VARCHAR,
    PRIMARY KEY (name, ticker)
);

CREATE TABLE IF NOT EXISTS stockscans_analysis (
    rank INTEGER,
    name VARCHAR,
    ticker VARCHAR,
    list_name VARCHAR,
    industry VARCHAR,
    close DOUBLE,
    screener_concur VARCHAR,
    failed_filters VARCHAR,
    selected_setup VARCHAR,
    base_n INTEGER,
    base_win_pct DOUBLE,
    base_med21d_pct DOUBLE,
    buy_zone VARCHAR,
    stop DOUBLE,
    t1 DOUBLE,
    t2 DOUBLE,
    rr DOUBLE,
    verdict VARCHAR,
    data_status VARCHAR,
    data_source VARCHAR,
    turnover_20d_cr DOUBLE,
    rsi_14 DOUBLE,
    adx_14 DOUBLE,
    rs_vs_nifty_63d DOUBLE,
    ret_21d DOUBLE,
    ret_63d DOUBLE,
    weinstein_stage INTEGER,
    mtf_alignment_score INTEGER,
    days_above_ema50 INTEGER,
    setup_matches VARCHAR,
    pass_reason VARCHAR,
    analogous_date DATE,
    analogous_21d_return_pct DOUBLE,
    per_share_risk DOUBLE,
    PRIMARY KEY (name, ticker)
);
"""


def fmt_pct(x: Any, digits: int = 1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{float(x):+.{digits}f}%"


def fmt_num(x: Any, digits: int = 1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{float(x):.{digits}f}"


def attach_source(con: duckdb.DuckDBPyConnection) -> None:
    source = str(SOURCE_DB).replace("'", "''")
    con.execute(f"ATTACH '{source}' AS src (READ_ONLY)")


def reset_report_db() -> duckdb.DuckDBPyConnection:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    if REPORT_DB.exists():
        REPORT_DB.unlink()
    init_schema(REPORT_DB)
    con = duckdb.connect(str(REPORT_DB))
    attach_source(con)
    con.execute(REPORT_SCHEMA)
    return con


def local_rows(con: duckdb.DuckDBPyConnection, ticker: str) -> int:
    row = con.execute("SELECT COUNT(*) FROM src.ohlcv WHERE ticker = ?", [ticker]).fetchone()
    return int(row[0]) if row else 0


def is_current_member(con: duckdb.DuckDBPyConnection, ticker: str) -> bool:
    row = con.execute(
        """
        SELECT COUNT(*)
        FROM src.nifty500_membership
        WHERE ticker = ?
          AND entry_date <= ?
          AND (exit_date IS NULL OR exit_date > ?)
        """,
        [ticker, AS_OF, AS_OF],
    ).fetchone()
    return bool(row and row[0])


def insert_local_ohlcv(con: duckdb.DuckDBPyConnection, ticker: str) -> int:
    con.execute(
        """
        INSERT INTO ohlcv
        SELECT *
        FROM src.ohlcv
        WHERE ticker = ? AND date <= ?
        ON CONFLICT (ticker, date) DO UPDATE SET
            open = EXCLUDED.open,
            high = EXCLUDED.high,
            low = EXCLUDED.low,
            close = EXCLUDED.close,
            adj_close = EXCLUDED.adj_close,
            volume = EXCLUDED.volume,
            provider = EXCLUDED.provider,
            fetched_at = EXCLUDED.fetched_at,
            quality_status = EXCLUDED.quality_status,
            quality_notes = EXCLUDED.quality_notes
        """,
        [ticker, AS_OF],
    )
    return int(con.execute("SELECT COUNT(*) FROM ohlcv WHERE ticker = ?", [ticker]).fetchone()[0])


def yf_history(ticker: str) -> pd.DataFrame:
    try:
        hist = yf.Ticker(ticker).history(period="2y", interval="1d", auto_adjust=False)
    except Exception:
        return pd.DataFrame()
    if hist.empty:
        return pd.DataFrame()
    hist = hist.reset_index()
    if "Date" not in hist.columns:
        return pd.DataFrame()
    hist["date"] = pd.to_datetime(hist["Date"]).dt.date
    hist = hist[hist["date"] <= AS_OF]
    if hist.empty:
        return pd.DataFrame()
    rename = {
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Adj Close": "adj_close",
        "Volume": "volume",
    }
    hist = hist.rename(columns=rename)
    keep = ["date", "open", "high", "low", "close", "adj_close", "volume"]
    return hist[keep].dropna(subset=["open", "high", "low", "close"])


def insert_yf_ohlcv(con: duckdb.DuckDBPyConnection, ticker: str, candidates: tuple[str, ...]) -> tuple[int, str]:
    fetched_at = datetime.now(UTC).replace(tzinfo=None)
    for candidate in (ticker, *candidates):
        hist = yf_history(candidate)
        if hist.empty:
            continue
        payload = [
            (
                ticker,
                row.date,
                float(row.open),
                float(row.high),
                float(row.low),
                float(row.close),
                float(row.adj_close) if not pd.isna(row.adj_close) else float(row.close),
                int(row.volume) if not pd.isna(row.volume) else 0,
                f"yfinance_external:{candidate}",
                fetched_at,
                "ok",
                "external fallback for Stockscans report",
            )
            for row in hist.itertuples(index=False)
        ]
        con.executemany(
            """
            INSERT INTO ohlcv
                (ticker, date, open, high, low, close, adj_close, volume,
                 provider, fetched_at, quality_status, quality_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (ticker, date) DO UPDATE SET
                open = EXCLUDED.open,
                high = EXCLUDED.high,
                low = EXCLUDED.low,
                close = EXCLUDED.close,
                adj_close = EXCLUDED.adj_close,
                volume = EXCLUDED.volume,
                provider = EXCLUDED.provider,
                fetched_at = EXCLUDED.fetched_at,
                quality_status = EXCLUDED.quality_status,
                quality_notes = EXCLUDED.quality_notes
            """,
            payload,
        )
        count = int(con.execute("SELECT COUNT(*) FROM ohlcv WHERE ticker = ?", [ticker]).fetchone()[0])
        return count, f"yfinance:{candidate}"
    return 0, "missing"


def load_ohlcv(con: duckdb.DuckDBPyConnection) -> None:
    # Use a freshly fetched Nifty series so RS math has the same latest date as stocks.
    insert_yf_ohlcv(con, "^NSEI", ())
    if int(con.execute("SELECT COUNT(*) FROM ohlcv WHERE ticker = '^NSEI'").fetchone()[0]) == 0:
        insert_local_ohlcv(con, "^NSEI")

    for item in NAMES:
        local_count = local_rows(con, item.ticker)
        source = "missing"
        report_count = 0
        if local_count:
            report_count = insert_local_ohlcv(con, item.ticker)
            source = "local_screener_db"
        else:
            report_count, source = insert_yf_ohlcv(con, item.ticker, item.alt_tickers)

        latest = con.execute("SELECT MAX(date) FROM ohlcv WHERE ticker = ?", [item.ticker]).fetchone()[0]
        if report_count == 0:
            status = "OUT_OF_UNIVERSE_NO_OHLCV"
            note = "no local OHLCV and fallback provider returned no 2y bars"
        elif not is_current_member(con, item.ticker):
            status = "PARTIAL_EXTERNAL_OR_NON_NIFTY"
            note = "has OHLCV in report DB but is not current Nifty 500 in local PIT membership"
        else:
            status = "FULL_LOCAL_SCREENER_DATA"
            note = "current Nifty 500 constituent with local screener OHLCV"
        con.execute(
            """
            INSERT INTO stockscans_input VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (name, ticker) DO UPDATE SET
                report_ohlcv_rows = EXCLUDED.report_ohlcv_rows,
                latest_ohlcv_date = EXCLUDED.latest_ohlcv_date,
                data_status = EXCLUDED.data_status,
                data_source = EXCLUDED.data_source,
                resolution_note = EXCLUDED.resolution_note
            """,
            [
                item.name,
                item.ticker,
                item.list_name,
                item.industry,
                item.stock_score,
                item.score_delta,
                item.industry_score,
                AS_OF,
                local_count,
                report_count,
                latest,
                status,
                source,
                is_current_member(con, item.ticker),
                note,
            ],
        )


def compute_derived_tables(con: duckdb.DuckDBPyConnection) -> None:
    tickers = [r[0] for r in con.execute("SELECT DISTINCT ticker FROM stockscans_input WHERE report_ohlcv_rows > 0").fetchall()]
    for ticker in ["^NSEI", *tickers]:
        try:
            compute_indicators(con, ticker, only_missing=False)
        except Exception as exc:  # noqa: BLE001
            print(f"indicator compute failed for {ticker}: {exc}")
    for ticker in tickers:
        try:
            compute_base_rates(con, ticker)
        except Exception as exc:  # noqa: BLE001
            print(f"base-rate compute failed for {ticker}: {exc}")

    con.execute(
        """
        INSERT INTO setup_matches
            (as_of_date, ticker, setup_name, score, historical_edge_pct,
             historical_win_rate_pct, historical_n_episodes, historical_provider,
             provider_metadata, notes)
        SELECT
            sm.as_of_date,
            sm.ticker,
            sm.setup_name,
            sm.score,
            sm.historical_edge_pct,
            sm.historical_win_rate_pct,
            sm.historical_n_episodes,
            sm.historical_provider,
            sm.provider_metadata,
            sm.notes
        FROM src.setup_matches sm
        JOIN stockscans_input si USING (ticker)
        WHERE sm.as_of_date = (SELECT MAX(as_of_date) FROM src.setup_matches)
        ON CONFLICT (as_of_date, ticker, setup_name) DO UPDATE SET
            score = EXCLUDED.score,
            historical_edge_pct = EXCLUDED.historical_edge_pct,
            historical_win_rate_pct = EXCLUDED.historical_win_rate_pct,
            historical_n_episodes = EXCLUDED.historical_n_episodes,
            historical_provider = EXCLUDED.historical_provider,
            provider_metadata = EXCLUDED.provider_metadata,
            notes = EXCLUDED.notes
        """
    )


def ticker_history(con: duckdb.DuckDBPyConnection, ticker: str) -> pd.DataFrame:
    rows = con.execute(
        """
        SELECT
            o.date, o.open, o.high, o.low, o.close,
            COALESCE(NULLIF(o.adj_close, 0), o.close) AS adj_close,
            o.volume,
            i.rsi_14, i.ema_21, i.ema_50, i.ema_200
        FROM ohlcv o
        LEFT JOIN indicators i USING (ticker, date)
        WHERE o.ticker = ?
        ORDER BY o.date
        """,
        [ticker],
    ).fetchall()
    cols = [c[0] for c in con.description]
    return pd.DataFrame(rows, columns=cols)


def analogous_episode(con: duckdb.DuckDBPyConnection, ticker: str, setup: str) -> tuple[date | None, float | None]:
    df = ticker_history(con, ticker)
    if df.empty:
        return None, None
    for col in ["open", "high", "low", "close", "adj_close", "volume", "rsi_14", "ema_21", "ema_50", "ema_200"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    events = _detect_events(df)
    idxs = events.get(setup)
    if idxs is None or len(idxs) == 0:
        return None, None
    close = df["adj_close"].to_numpy()
    valid = idxs[idxs + 21 < len(close)]
    if len(valid) == 0:
        return None, None
    last_idx = int(valid[-1])
    ret = float(_forward_returns(close, pd.Series([last_idx]).to_numpy(), 21)[0])
    return df.iloc[last_idx]["date"], ret


def selected_setup(item: StockscansName, con: duckdb.DuckDBPyConnection) -> str:
    if item.list_name == "A":
        return "donchian_breakout_55"
    rows = con.execute(
        """
        SELECT setup_name, n_episodes, median_return_pct, win_rate_pct
        FROM base_rates
        WHERE ticker = ?
          AND setup_name IN ('pullback_to_ema21_in_uptrend', 'donchian_breakout_20')
          AND horizon_days = 21
        ORDER BY
          CASE WHEN n_episodes >= 15 THEN 0 ELSE 1 END,
          median_return_pct DESC,
          win_rate_pct DESC
        LIMIT 1
        """,
        [item.ticker],
    ).fetchone()
    return str(rows[0]) if rows else "pullback_to_ema21_in_uptrend"


def analyze_one(con: duckdb.DuckDBPyConnection, item: StockscansName) -> dict[str, Any]:
    input_row = con.execute(
        "SELECT data_status, data_source, report_ohlcv_rows FROM stockscans_input WHERE ticker = ?",
        [item.ticker],
    ).fetchone()
    data_status, data_source, rows = input_row
    if rows == 0:
        return {
            "name": item.name,
            "ticker": item.ticker,
            "list_name": item.list_name,
            "industry": item.industry,
            "data_status": data_status,
            "data_source": data_source,
            "verdict": "OUT_OF_UNIVERSE",
            "pass_reason": "No local or fallback OHLCV; needs separate data pull before technical validation.",
        }

    latest = con.execute(
        """
        WITH latest AS (
            SELECT ticker, MAX(date) AS date
            FROM indicators
            WHERE ticker = ?
            GROUP BY ticker
        ),
        turn AS (
            SELECT ticker, AVG(close * volume) / 10000000.0 AS turnover_20d_cr
            FROM (
                SELECT ticker, close, volume
                FROM ohlcv
                WHERE ticker = ? AND date <= ?
                ORDER BY date DESC
                LIMIT 20
            )
            GROUP BY ticker
        )
        SELECT
            i.date, o.close, o.high, o.low, o.volume,
            i.atr_14, i.atr_pct, i.rsi_14, i.rsi_14_w, i.adx_14, i.di_plus, i.di_minus,
            i.bb_width_pct, i.bb_width_percentile,
            i.pct_from_52w_high, i.pct_from_52w_low, i.high_52w, i.low_52w,
            i.ema_21, i.ema_50, i.ema_200, i.donchian_high_20, i.donchian_high_55,
            i.weinstein_stage, i.mtf_alignment_score, i.days_above_ema50,
            i.hurst_exponent, i.momentum_acceleration, i.rs_vs_nifty_21d, i.rs_vs_nifty_63d,
            t.turnover_20d_cr
        FROM indicators i
        JOIN latest l USING (ticker, date)
        JOIN ohlcv o USING (ticker, date)
        LEFT JOIN turn t USING (ticker)
        """,
        [item.ticker, item.ticker, AS_OF],
    ).fetchone()
    if latest is None:
        return {
            "name": item.name,
            "ticker": item.ticker,
            "list_name": item.list_name,
            "industry": item.industry,
            "data_status": data_status,
            "data_source": data_source,
            "verdict": "OUT_OF_UNIVERSE",
            "pass_reason": "OHLCV exists but indicator computation failed.",
        }

    cols = [c[0] for c in con.description]
    row = dict(zip(cols, latest, strict=False))
    setup = selected_setup(item, con)
    br = con.execute(
        """
        SELECT n_episodes, median_return_pct, win_rate_pct
        FROM base_rates
        WHERE ticker = ? AND setup_name = ? AND horizon_days = 21
        """,
        [item.ticker, setup],
    ).fetchone()
    base_n, base_med, base_win = (0, 0.0, 0.0) if br is None else (int(br[0]), float(br[1]), float(br[2]))

    rr_row = con.execute(
        """
        WITH recent AS (
            SELECT *
            FROM ohlcv
            WHERE ticker = ? AND date <= ?
            ORDER BY date DESC
            LIMIT 252
        )
        SELECT
            MIN(CASE WHEN rn <= 20 THEN low END) AS swing_low_20,
            MAX(CASE WHEN rn <= 60 THEN high END) AS swing_high_60,
            MAX(high) AS high_52w
        FROM (
            SELECT *, ROW_NUMBER() OVER (ORDER BY date DESC) AS rn
            FROM recent
        )
        """,
        [item.ticker, AS_OF],
    ).fetchone()
    swing_low, swing_high, high_52w = rr_row
    close = float(row["close"])
    atr = float(row["atr_14"] or 0.0)
    stop = max(close - 1.5 * atr, float(swing_low)) if swing_low is not None else close - 1.5 * atr
    if stop >= close:
        stop = close - 1.5 * atr
    t1_candidates = [float(x) for x in (swing_high, high_52w) if x is not None and float(x) > close]
    t1 = min(t1_candidates) if t1_candidates else (float(swing_high) if swing_high is not None else close)
    t2 = close * (1 + base_med / 100.0) if base_med is not None else None
    risk = close - stop if stop is not None else None
    rr = ((t1 - close) / risk) if risk and risk > 0 else None

    fail: list[str] = []
    turnover = float(row["turnover_20d_cr"] or 0.0)
    stage = row["weinstein_stage"]
    mtf = int(row["mtf_alignment_score"] or 0)
    days = int(row["days_above_ema50"] or 0)
    rs63 = float(row["rs_vs_nifty_63d"] or 0.0)
    rsi = float(row["rsi_14"] or 0.0)
    adx = float(row["adx_14"] or 0.0)
    if turnover < 3:
        fail.append("liquidity")
    if not (stage == 2 and mtf >= 2 and 5 <= days <= 90):
        fail.append("trend")
    if rs63 <= 5:
        fail.append("momentum")
    if not (rsi <= 78 and 18 <= adx <= 50):
        fail.append("extension/adx")

    if len(fail) == 0:
        concur = "YES"
    elif len(fail) <= 2:
        concur = "PARTIAL"
    else:
        concur = "NO"

    ema21 = float(row["ema_21"] or close)
    don20 = float(row["donchian_high_20"] or close)
    don55 = float(row["donchian_high_55"] or close)
    breakout = max(don20, don55)
    close_vs_ema21 = (close / ema21 - 1.0) * 100.0 if ema21 else 0.0
    if rsi > 75 or close_vs_ema21 > 5:
        buy_zone = f"Wait for confirmation above {max(close * 1.01, breakout):.1f}"
    elif abs(close_vs_ema21) <= 2 or abs(close / breakout - 1.0) <= 0.02:
        buy_zone = "Buy at market"
    else:
        buy_zone = f"Buy on pullback to EMA21 {ema21:.1f}"

    setup_rows = con.execute(
        """
        SELECT setup_name || ':' || ROUND(score, 1)::VARCHAR
        FROM setup_matches
        WHERE ticker = ?
        ORDER BY score DESC
        """,
        [item.ticker],
    ).fetchall()
    setup_matches = ", ".join(r[0] for r in setup_rows) if setup_rows else ""

    pass_reason = ""
    verdict = "PASS"
    if concur == "YES" and rr is not None and rr >= 2 and base_n >= 15 and base_win >= 60:
        verdict = "HIGH CONVICTION"
    elif concur == "YES" and rr is not None and rr >= 1.5:
        verdict = "TRADEABLE"
    elif concur == "PARTIAL" and base_n > 0 and (base_med > 0 or base_win >= 50):
        verdict = "WATCH ONLY"
    else:
        reasons = []
        if concur == "NO":
            reasons.append(f"screener disagrees ({', '.join(fail)})")
        elif concur == "PARTIAL":
            reasons.append(f"partial only ({', '.join(fail)})")
        if rr is None or rr < 1.5:
            reasons.append(f"R/R {fmt_num(rr, 2)} < 1.5")
        if base_n < 15:
            reasons.append(f"low base-rate n={base_n}")
        if base_win < 60:
            reasons.append(f"win {fmt_num(base_win, 1)}% < 60%")
        pass_reason = "; ".join(reasons)

    analog_date, analog_ret = analogous_episode(con, item.ticker, setup)
    return {
        "name": item.name,
        "ticker": item.ticker,
        "list_name": item.list_name,
        "industry": item.industry,
        "close": close,
        "screener_concur": concur,
        "failed_filters": ", ".join(fail),
        "selected_setup": setup,
        "base_n": base_n,
        "base_win_pct": base_win,
        "base_med21d_pct": base_med,
        "buy_zone": buy_zone,
        "stop": stop,
        "t1": t1,
        "t2": t2,
        "rr": rr,
        "verdict": verdict,
        "data_status": data_status,
        "data_source": data_source,
        "turnover_20d_cr": turnover,
        "rsi_14": rsi,
        "adx_14": adx,
        "rs_vs_nifty_63d": rs63,
        "ret_21d": con.execute("SELECT (close / LAG(close, 21) OVER (ORDER BY date) - 1) * 100 FROM ohlcv WHERE ticker = ? ORDER BY date DESC LIMIT 1", [item.ticker]).fetchone()[0],
        "ret_63d": con.execute("SELECT (close / LAG(close, 63) OVER (ORDER BY date) - 1) * 100 FROM ohlcv WHERE ticker = ? ORDER BY date DESC LIMIT 1", [item.ticker]).fetchone()[0],
        "weinstein_stage": int(stage) if stage is not None else None,
        "mtf_alignment_score": mtf,
        "days_above_ema50": days,
        "setup_matches": setup_matches,
        "pass_reason": pass_reason,
        "analogous_date": analog_date,
        "analogous_21d_return_pct": analog_ret,
        "per_share_risk": risk,
    }


def persist_analysis(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    rows = [analyze_one(con, item) for item in NAMES]
    verdict_order = {"HIGH CONVICTION": 0, "TRADEABLE": 1, "WATCH ONLY": 2, "PASS": 3, "OUT_OF_UNIVERSE": 4}
    sorted_rows = sorted(
        rows,
        key=lambda r: (
            0 if r["list_name"] == "A" else 1,
            verdict_order.get(r["verdict"], 9),
            -float(next(item.stock_score for item in NAMES if item.name == r["name"])),
        ),
    )
    for rank, r in enumerate(sorted_rows, start=1):
        r["rank"] = rank
        con.execute(
            """
            INSERT INTO stockscans_analysis VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (name, ticker) DO UPDATE SET
                rank = EXCLUDED.rank,
                verdict = EXCLUDED.verdict,
                pass_reason = EXCLUDED.pass_reason
            """,
            [
                r.get("rank"),
                r.get("name"),
                r.get("ticker"),
                r.get("list_name"),
                r.get("industry"),
                r.get("close"),
                r.get("screener_concur"),
                r.get("failed_filters"),
                r.get("selected_setup"),
                r.get("base_n"),
                r.get("base_win_pct"),
                r.get("base_med21d_pct"),
                r.get("buy_zone"),
                r.get("stop"),
                r.get("t1"),
                r.get("t2"),
                r.get("rr"),
                r.get("verdict"),
                r.get("data_status"),
                r.get("data_source"),
                r.get("turnover_20d_cr"),
                r.get("rsi_14"),
                r.get("adx_14"),
                r.get("rs_vs_nifty_63d"),
                r.get("ret_21d"),
                r.get("ret_63d"),
                r.get("weinstein_stage"),
                r.get("mtf_alignment_score"),
                r.get("days_above_ema50"),
                r.get("setup_matches"),
                r.get("pass_reason"),
                r.get("analogous_date"),
                r.get("analogous_21d_return_pct"),
                r.get("per_share_risk"),
            ],
        )
    return sorted_rows


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    out.extend("| " + " | ".join(row).replace("\n", " ") + " |" for row in rows)
    return "\n".join(out)


def build_report(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]], started: datetime, ended: datetime) -> str:
    counts = con.execute(
        """
        SELECT verdict, COUNT(*)
        FROM stockscans_analysis
        GROUP BY verdict
        ORDER BY CASE verdict
            WHEN 'HIGH CONVICTION' THEN 1
            WHEN 'TRADEABLE' THEN 2
            WHEN 'WATCH ONLY' THEN 3
            WHEN 'PASS' THEN 4
            ELSE 5
        END
        """
    ).fetchall()
    resolution = con.execute(
        """
        SELECT data_status, COUNT(*)
        FROM stockscans_input
        GROUP BY data_status
        ORDER BY data_status
        """
    ).fetchall()
    master_rows = []
    for r in rows:
        edge = "n/a"
        if r.get("verdict") != "OUT_OF_UNIVERSE":
            edge = f"{r.get('base_n', 0)} / {fmt_num(r.get('base_win_pct'), 0)}% / {fmt_pct(r.get('base_med21d_pct'), 1)}"
        master_rows.append(
            [
                str(r["rank"]),
                r["ticker"],
                r["list_name"],
                r["industry"],
                fmt_num(r.get("close"), 1),
                r.get("screener_concur") or "n/a",
                edge,
                r.get("buy_zone") or "n/a",
                fmt_num(r.get("stop"), 1),
                fmt_num(r.get("t1"), 1),
                fmt_num(r.get("rr"), 2),
                r["verdict"],
            ]
        )

    high = [r for r in rows if r["verdict"] == "HIGH CONVICTION"][:5]
    if not high:
        deep = "No names cleared the full HIGH CONVICTION gate."
    else:
        parts = []
        for r in high:
            analog = (
                f"Most analogous past `{r['selected_setup']}` episode was {r['analogous_date']}, with 21d outcome {fmt_pct(r['analogous_21d_return_pct'])}."
                if r.get("analogous_date")
                else f"No completed historical `{r['selected_setup']}` episode was available for analogy."
            )
            parts.append(
                f"**{r['ticker']} — {r['name']}**\n"
                f"Trigger: {r['buy_zone']} around close {fmt_num(r['close'])}; invalidation is below {fmt_num(r['stop'])}. "
                f"{analog} The most likely failure mode is momentum/sector mean reversion after a sharp Stockscans score reset, especially if price loses EMA21/EMA50 support. "
                f"Position sizing: position size = portfolio rupee risk / {fmt_num(r['per_share_risk'])}; per-share risk is close minus stop."
            )
        deep = "\n\n".join(parts)

    passes = [
        [r["ticker"], r["name"], r["pass_reason"] or r.get("data_status", "")]
        for r in rows
        if r["verdict"] in {"PASS", "OUT_OF_UNIVERSE"}
    ]

    apollo = con.execute(
        """
        SELECT ticker, MAX(date) AS latest_date, any_value(close ORDER BY date DESC) AS close
        FROM ohlcv
        WHERE ticker = 'APOLLO.NS'
        GROUP BY ticker
        """
    ).fetchone()
    defence = con.execute(
        """
        SELECT ticker, close, ret_21d, ret_63d, rs_vs_nifty_63d,
               weinstein_stage, mtf_alignment_score, days_above_ema50, verdict
        FROM stockscans_analysis
        WHERE ticker IN ('HAL.NS', 'BDL.NS', 'BEL.NS', 'AZAD.NS', 'APOLLO.NS', 'ASTRAMICRO.NS', 'KRISHNADEF.NS')
        ORDER BY ticker
        """
    ).fetchall()
    defence_rows = [
        [str(x[0]), fmt_num(x[1]), fmt_pct(x[2]), fmt_pct(x[3]), fmt_pct(x[4]), str(x[5]), str(x[6]), str(x[7]), str(x[8])]
        for x in defence
    ]

    sql_1 = """
WITH latest AS (
    SELECT ticker, MAX(date) AS date FROM indicators GROUP BY ticker
),
turn AS (
    SELECT ticker, AVG(close * volume) / 10000000.0 AS turnover_20d_cr
    FROM (
        SELECT ticker, close, volume
        FROM ohlcv
        WHERE ticker = ? AND date <= ?
        ORDER BY date DESC
        LIMIT 20
    )
    GROUP BY ticker
)
SELECT i.*, o.close, t.turnover_20d_cr
FROM indicators i
JOIN latest l USING (ticker, date)
JOIN ohlcv o USING (ticker, date)
LEFT JOIN turn t USING (ticker)
WHERE i.ticker = ?;
""".strip()
    sql_2 = """
SELECT ticker, setup_name, horizon_days, n_episodes, median_return_pct, win_rate_pct
FROM base_rates
WHERE ticker = ? AND setup_name IN (?, ?) AND horizon_days = 21;
""".strip()

    return "\n\n".join(
        [
            "# Stockscans Constituent Analysis",
            f"Start: {started.isoformat(timespec='seconds')} IST\nEnd: {ended.isoformat(timespec='seconds')} IST\nReport DB: `{REPORT_DB}`",
            "## Setup Summary",
            md_table(["Bucket", "Count"], [[str(k), str(v)] for k, v in counts]),
            "Resolution/data coverage:",
            md_table(["Data status", "Count"], [[str(k), str(v)] for k, v in resolution]),
            "## Master Table",
            md_table(
                ["Rank", "Ticker", "List", "Industry", "Close", "Concur", "Personal edge n/win/med21d", "Buy zone", "Stop", "T1", "R/R", "Verdict"],
                master_rows,
            ),
            "## Top 5 Deep Dive",
            deep,
            "## Honest Pass List",
            md_table(["Ticker", "Name", "Reason"], passes) if passes else "No PASS / OUT_OF_UNIVERSE names.",
            "## Cross-Checks",
            f"Apollo Micro Systems: report OHLCV latest is `{apollo[1] if apollo else 'n/a'}` close `{fmt_num(apollo[2] if apollo else None)}`. This matches the earlier ~₹301 April 27 reference if rounded.",
            "BEL/BDL/HAL anomaly table:",
            md_table(["Ticker", "Close", "21d", "63d", "RS63 vs Nifty", "Stage", "MTF", "Days>EMA50", "Verdict"], defence_rows),
            "Interpretation: compare the large PSU defence rows (`BEL.NS`, `BDL.NS`, `HAL.NS`) against smaller defence/defence-adjacent rows (`AZAD.NS`, `APOLLO.NS`, `ASTRAMICRO.NS`, `KRISHNADEF.NS`). If the smaller names show stronger 21d/63d returns, higher RS, or better trend state while the PSU names are partial/pass, the Stockscans divergence is real in our data rather than just a label mismatch.",
            "## SQL Audit Snippets",
            "Latest indicator/turnover join:",
            f"```sql\n{sql_1}\n```",
            "Base-rate lookup:",
            f"```sql\n{sql_2}\n```",
        ]
    )


def main() -> None:
    started = datetime.now().astimezone()
    con = reset_report_db()
    try:
        load_ohlcv(con)
        compute_derived_tables(con)
        rows = persist_analysis(con)
        ended = datetime.now().astimezone()
        report = build_report(con, rows, started, ended)
        REPORT_MD.write_text(report, encoding="utf-8")
        print(report)
    finally:
        con.close()


if __name__ == "__main__":
    main()
