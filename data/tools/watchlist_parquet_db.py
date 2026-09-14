from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from repo_root import find_repo_root


# Anchored on the repo marker rather than on a level count, so moving this
# script cannot silently retarget the DB at some other directory. See
# repo_root.py.
REPO_ROOT = find_repo_root()
ROOT = REPO_ROOT / "data"
sys.path.insert(0, str(ROOT))
from ops_safety import atomic_parquet, atomic_target, atomic_text, refresh_lock  # noqa: E402

DB_DIR = REPO_ROOT / "data" / "ohlcv"
SYMBOLS_PATH = DB_DIR / "symbols.parquet"
DAILY_PATH = DB_DIR / "daily_ohlcv.parquet"
META_PATH = DB_DIR / "metadata.json"
REFRESH_LOCK = DB_DIR / ".refresh.lock"

CACHE_DIR = ROOT / "fetch_cache"
OUTPUTS_DIR = CACHE_DIR / "outputs"
YAHOO_CACHE = CACHE_DIR / "yahoo_histories_nse_mcap_gt_1500cr_2024_2026.pkl"
DHAN_CACHE = CACHE_DIR / "dhan_daily_mcap_gt_1500cr_2020_2026.pkl"
UNIVERSE_PATH = OUTPUTS_DIR / "yahoo_nse_mcap_gt_1500cr_universe.csv"
DHAN_MAP_PATH = OUTPUTS_DIR / "dhan_mcap_gt_1500cr_symbol_security_map.csv"
DHAN_SECURITY_MASTER = CACHE_DIR / "dhan_security_id_list.csv"


def normalize_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).lower() for c in out.columns]
    keep = [c for c in ["open", "high", "low", "close", "volume"] if c in out.columns]
    out = out[keep].dropna(subset=["open", "high", "low", "close"])
    out.index = pd.to_datetime(out.index).tz_localize(None).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    for col in keep:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["open", "high", "low", "close"])
    out["volume"] = out["volume"].fillna(0)
    return out


def read_pickle_histories(path: Path) -> dict[str, pd.DataFrame]:
    if not path.exists():
        return {}
    with path.open("rb") as f:
        data = pickle.load(f)
    return data if isinstance(data, dict) else {}


def normalize_symbol(value: Any) -> str:
    text = str(value).strip().upper()
    if text.endswith(".NS"):
        text = text[:-3]
    return text


def symbol_to_ticker(symbol: str) -> str:
    return f"{normalize_symbol(symbol)}.NS"


def ticker_to_symbol(ticker: str) -> str:
    return normalize_symbol(ticker)


def collect_symbols_from_outputs(outputs_dir: Path = OUTPUTS_DIR) -> pd.DataFrame:
    rows: list[dict[str, str]] = []
    wanted_symbol_cols = {"symbol", "nse_symbol", "nsecode"}
    wanted_ticker_cols = {"ticker"}
    for path in sorted(outputs_dir.glob("*.csv")):
        try:
            df = pd.read_csv(path, low_memory=False)
        except Exception:
            continue
        for col in df.columns:
            lower = str(col).lower()
            if lower in wanted_symbol_cols:
                for raw in df[col].dropna().astype(str):
                    symbol = normalize_symbol(raw)
                    if 1 < len(symbol) <= 24 and not symbol.startswith("NSE:"):
                        rows.append({"symbol": symbol, "ticker": symbol_to_ticker(symbol), "source_file": path.name})
            elif lower in wanted_ticker_cols:
                for raw in df[col].dropna().astype(str):
                    text = raw.strip().upper()
                    if text.endswith(".NS"):
                        rows.append({"symbol": ticker_to_symbol(text), "ticker": text, "source_file": path.name})
    if not rows:
        return pd.DataFrame(columns=["symbol", "ticker", "source_files", "seen_count"])
    out = pd.DataFrame(rows).dropna()
    out = out[out["symbol"].str.match(r"^[A-Z0-9&_-]{2,24}$", na=False)].copy()
    grouped = (
        out.groupby(["symbol", "ticker"], as_index=False)
        .agg(source_files=("source_file", lambda x: ",".join(sorted(set(x))[:20])), seen_count=("source_file", "count"))
        .sort_values(["seen_count", "symbol"], ascending=[False, True])
    )
    return grouped.reset_index(drop=True)


def load_universe_meta() -> pd.DataFrame:
    if not UNIVERSE_PATH.exists():
        return pd.DataFrame(columns=["ticker", "symbol", "name", "market_cap_cr"])
    universe = pd.read_csv(UNIVERSE_PATH).drop_duplicates("ticker")
    universe["ticker"] = universe["ticker"].astype(str).str.upper()
    universe["symbol"] = universe["symbol"].astype(str).str.upper()
    keep = [c for c in ["ticker", "symbol", "name", "market_cap_cr", "market_cap_inr", "avg_daily_volume_3m"] if c in universe.columns]
    return universe[keep]


def load_dhan_security_map() -> pd.DataFrame:
    frames = []
    if DHAN_MAP_PATH.exists():
        dhan_map = pd.read_csv(DHAN_MAP_PATH, low_memory=False)
        cols = {"ticker": "ticker", "symbol": "symbol", "SEM_SMST_SECURITY_ID": "security_id"}
        available = {src: dst for src, dst in cols.items() if src in dhan_map.columns}
        if available:
            m = dhan_map[list(available)].rename(columns=available)
            frames.append(m)
    if DHAN_SECURITY_MASTER.exists():
        sec = pd.read_csv(DHAN_SECURITY_MASTER, low_memory=False)
        required = {"SEM_EXM_EXCH_ID", "SEM_SEGMENT", "SEM_INSTRUMENT_NAME", "SEM_TRADING_SYMBOL", "SEM_SMST_SECURITY_ID"}
        if required.issubset(sec.columns):
            sec = sec[
                (sec["SEM_EXM_EXCH_ID"] == "NSE")
                & (sec["SEM_SEGMENT"] == "E")
                & (sec["SEM_INSTRUMENT_NAME"] == "EQUITY")
            ].copy()
            sec = sec.rename(columns={"SEM_TRADING_SYMBOL": "symbol", "SEM_SMST_SECURITY_ID": "security_id"})
            sec["ticker"] = sec["symbol"].astype(str).str.upper() + ".NS"
            frames.append(sec[["ticker", "symbol", "security_id"]])
    if not frames:
        return pd.DataFrame(columns=["ticker", "symbol", "security_id"])
    out = pd.concat(frames, ignore_index=True)
    out["ticker"] = out["ticker"].astype(str).str.upper()
    out["symbol"] = out["symbol"].astype(str).str.upper()
    out["security_id"] = pd.to_numeric(out["security_id"], errors="coerce").astype("Int64")
    return out.dropna(subset=["security_id"]).drop_duplicates("ticker", keep="first")


def build_symbol_master(include_full_universe: bool = False) -> pd.DataFrame:
    mentioned = collect_symbols_from_outputs()
    universe = load_universe_meta()
    if include_full_universe and not universe.empty:
        extra = universe[["ticker", "symbol"]].copy()
        extra["source_files"] = "full_universe"
        extra["seen_count"] = 0
        mentioned = pd.concat([mentioned, extra], ignore_index=True)
    if mentioned.empty and not universe.empty:
        mentioned = universe[["ticker", "symbol"]].copy()
        mentioned["source_files"] = "universe_fallback"
        mentioned["seen_count"] = 0
    symbols = mentioned.drop_duplicates("ticker", keep="first").copy()
    symbols["ticker"] = symbols["ticker"].astype(str).str.upper()
    symbols["symbol"] = symbols["symbol"].astype(str).str.upper()
    symbols = symbols.merge(universe.drop(columns=["symbol"], errors="ignore"), on="ticker", how="left")
    if "name" not in symbols.columns:
        symbols["name"] = symbols["symbol"]
    else:
        symbols["name"] = symbols["name"].fillna(symbols["symbol"])
    dhan = load_dhan_security_map()
    symbols = symbols.merge(dhan[["ticker", "security_id"]], on="ticker", how="left")
    symbols["is_active_watchlist"] = True
    symbols["created_at"] = pd.Timestamp.now(tz="Asia/Kolkata").isoformat()
    ordered = [
        "ticker",
        "symbol",
        "name",
        "market_cap_cr",
        "market_cap_inr",
        "avg_daily_volume_3m",
        "security_id",
        "seen_count",
        "source_files",
        "is_active_watchlist",
        "created_at",
    ]
    for col in ordered:
        if col not in symbols.columns:
            symbols[col] = np.nan
    return symbols[ordered].sort_values("symbol").reset_index(drop=True)


def histories_to_daily_rows(histories: dict[str, pd.DataFrame], source: str, tickers: set[str]) -> pd.DataFrame:
    frames = []
    for ticker, df in histories.items():
        ticker = str(ticker).upper()
        if ticker not in tickers or df is None or len(df) == 0:
            continue
        d = normalize_ohlcv(df)
        if d.empty:
            continue
        d = d.reset_index().rename(columns={d.index.name or "index": "date"})
        if "date" not in d.columns:
            d = d.rename(columns={d.columns[0]: "date"})
        d["date"] = pd.to_datetime(d["date"]).dt.normalize()
        d["ticker"] = ticker
        d["symbol"] = ticker_to_symbol(ticker)
        d["source"] = source
        frames.append(d[["ticker", "symbol", "date", "open", "high", "low", "close", "volume", "source"]])
    if not frames:
        return pd.DataFrame(columns=["ticker", "symbol", "date", "open", "high", "low", "close", "volume", "source"])
    return pd.concat(frames, ignore_index=True)


def load_existing_daily() -> pd.DataFrame:
    if not DAILY_PATH.exists():
        return pd.DataFrame(columns=["ticker", "symbol", "date", "open", "high", "low", "close", "volume", "source"])
    return pd.read_parquet(DAILY_PATH)


def merge_daily(existing: pd.DataFrame, patch: pd.DataFrame) -> pd.DataFrame:
    if existing.empty:
        combined = patch.copy()
    elif patch.empty:
        combined = existing.copy()
    else:
        combined = pd.concat([existing, patch], ignore_index=True)
    if combined.empty:
        return combined
    combined["ticker"] = combined["ticker"].astype(str).str.upper()
    combined["symbol"] = combined["symbol"].astype(str).str.upper()
    combined["date"] = pd.to_datetime(combined["date"]).dt.normalize()
    priority = {"yahoo_cache": 1, "yahoo_refresh": 2, "dhan_cache": 3, "dhan_refresh": 4}
    combined["_priority"] = combined["source"].map(priority).fillna(0)
    combined = combined.sort_values(["ticker", "date", "_priority"])
    combined = combined.drop_duplicates(["ticker", "date"], keep="last").drop(columns="_priority")
    return combined.sort_values(["ticker", "date"]).reset_index(drop=True)


def write_db(symbols: pd.DataFrame, daily: pd.DataFrame, note: str) -> None:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    atomic_parquet(symbols, SYMBOLS_PATH, index=False)
    atomic_parquet(daily, DAILY_PATH, index=False)
    meta = {
        "updated_at": pd.Timestamp.now(tz="Asia/Kolkata").isoformat(),
        "note": note,
        "symbols": int(len(symbols)),
        "daily_rows": int(len(daily)),
        "min_date": str(pd.to_datetime(daily["date"]).min().date()) if not daily.empty else None,
        "max_date": str(pd.to_datetime(daily["date"]).max().date()) if not daily.empty else None,
        "symbols_path": str(SYMBOLS_PATH),
        "daily_path": str(DAILY_PATH),
    }
    atomic_text(json.dumps(meta, indent=2), META_PATH)


def bootstrap(include_full_universe: bool = False) -> None:
    symbols = build_symbol_master(include_full_universe=include_full_universe)
    tickers = set(symbols["ticker"].astype(str).str.upper())
    dhan_rows = histories_to_daily_rows(read_pickle_histories(DHAN_CACHE), "dhan_cache", tickers)
    yahoo_rows = histories_to_daily_rows(read_pickle_histories(YAHOO_CACHE), "yahoo_cache", tickers)
    daily = merge_daily(dhan_rows, yahoo_rows)
    write_db(symbols, daily, note="bootstrap from outputs plus local Dhan/Yahoo caches")
    print_status()


def normalize_download(raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame()
    if isinstance(raw.columns, pd.MultiIndex):
        if ticker not in raw.columns.get_level_values(0):
            return pd.DataFrame()
        df = raw[ticker].copy()
    else:
        df = raw.copy()
    return normalize_ohlcv(df)


def refresh_yahoo(days_back: int = 10, batch_size: int = 80, tickers_arg: str = "") -> None:
    if not SYMBOLS_PATH.exists():
        raise SystemExit("Run `python3 watchlist_parquet_db.py bootstrap` first.")
    symbols = pd.read_parquet(SYMBOLS_PATH)
    daily = load_existing_daily()
    if tickers_arg:
        wanted = {symbol_to_ticker(x.strip()) if not x.strip().upper().endswith(".NS") else x.strip().upper() for x in tickers_arg.split(",") if x.strip()}
        symbols = symbols[symbols["ticker"].isin(wanted)].copy()
    elif not daily.empty:
        # Old ad-hoc output files can contain placeholders or delisted tickers.
        # For routine full refreshes, keep the live update set to names that
        # already have at least one candle in the DB. Explicit --tickers still
        # lets us probe a missing/new listing.
        symbols = symbols[symbols["ticker"].isin(set(daily["ticker"].astype(str).str.upper()))].copy()
    tickers = symbols["ticker"].dropna().astype(str).str.upper().drop_duplicates().tolist()
    if daily.empty:
        start = (pd.Timestamp.today().normalize() - pd.Timedelta(days=365 * 2)).date().isoformat()
    else:
        latest = pd.to_datetime(daily["date"]).max()
        start = (latest - pd.Timedelta(days=days_back)).date().isoformat()
    end = (pd.Timestamp.today().normalize() + pd.Timedelta(days=1)).date().isoformat()
    patches = []
    for i in range(0, len(tickers), batch_size):
        batch = tickers[i : i + batch_size]
        print(f"yahoo batch {i // batch_size + 1}: {len(batch)} tickers start={start} end={end}")
        try:
            raw = yf.download(
                batch,
                start=start,
                end=end,
                interval="1d",
                auto_adjust=False,
                group_by="ticker",
                progress=False,
                threads=True,
            )
        except Exception as exc:
            print(f"  failed: {type(exc).__name__}: {exc}")
            raw = pd.DataFrame()
        for ticker in batch:
            patch = normalize_download(raw, ticker)
            if patch.empty:
                continue
            patch = patch.reset_index().rename(columns={patch.index.name or "index": "date"})
            if "date" not in patch.columns:
                patch = patch.rename(columns={patch.columns[0]: "date"})
            patch["date"] = pd.to_datetime(patch["date"]).dt.normalize()
            patch["ticker"] = ticker
            patch["symbol"] = ticker_to_symbol(ticker)
            patch["source"] = "yahoo_refresh"
            patches.append(patch[["ticker", "symbol", "date", "open", "high", "low", "close", "volume", "source"]])
        time.sleep(0.08)
    patch_df = pd.concat(patches, ignore_index=True) if patches else pd.DataFrame()
    merged = merge_daily(daily, patch_df)
    all_symbols = pd.read_parquet(SYMBOLS_PATH)
    write_db(all_symbols, merged, note=f"yahoo incremental refresh start={start} end={end} patched_rows={len(patch_df)}")
    print_status()


def print_status() -> None:
    if not SYMBOLS_PATH.exists() or not DAILY_PATH.exists():
        print("watchlist parquet db has not been bootstrapped yet")
        return
    symbols = pd.read_parquet(SYMBOLS_PATH)
    daily = pd.read_parquet(DAILY_PATH)
    source_counts = (
        daily.groupby("source", dropna=False)
        .size()
        .reset_index(name="row_count")
        .sort_values("row_count", ascending=False)
        .to_dict("records")
    )
    latest_date_counts = (
        daily.assign(date=pd.to_datetime(daily["date"]).dt.normalize())
        .groupby("date")["ticker"]
        .nunique()
        .reset_index(name="symbols")
        .sort_values("date", ascending=False)
        .head(5)
        .to_dict("records")
    )
    status = {
        "db_dir": str(DB_DIR),
        "symbols": int(len(symbols)),
        "daily_rows": int(len(daily)),
        "first_date": str(pd.to_datetime(daily["date"]).min().date()) if not daily.empty else None,
        "last_date": str(pd.to_datetime(daily["date"]).max().date()) if not daily.empty else None,
        "symbols_with_candles": int(daily["ticker"].nunique()),
        "source_counts": source_counts,
        "latest_date_counts": latest_date_counts,
    }
    print(json.dumps(status, indent=2, default=str))


def export_pickle(output: str) -> None:
    daily = load_existing_daily()
    if daily.empty:
        raise SystemExit("No daily table found. Run bootstrap first.")
    histories = {}
    for ticker, g in daily.sort_values(["ticker", "date"]).groupby("ticker"):
        df = g.set_index(pd.to_datetime(g["date"]))[["open", "high", "low", "close", "volume"]].copy()
        df.index.name = "date"
        histories[ticker] = df
    out = ROOT / output
    out.parent.mkdir(parents=True, exist_ok=True)
    with atomic_target(out) as staged:
        with staged.open("wb") as f:
            pickle.dump(histories, f)
    print(f"Saved -> {out} ({len(histories)} tickers)")


def export_universe(output: str) -> None:
    if not SYMBOLS_PATH.exists():
        raise SystemExit("No symbols table found. Run bootstrap first.")
    symbols = pd.read_parquet(SYMBOLS_PATH).copy()
    keep = [
        "ticker",
        "symbol",
        "name",
        "market_cap_cr",
        "market_cap_inr",
        "avg_daily_volume_3m",
        "security_id",
        "seen_count",
        "source_files",
    ]
    for col in keep:
        if col not in symbols.columns:
            symbols[col] = np.nan
    out_df = symbols[keep].drop_duplicates("ticker").sort_values("symbol")
    out = ROOT / output
    out.parent.mkdir(parents=True, exist_ok=True)
    with atomic_target(out) as staged:
        out_df.to_csv(staged, index=False)
    print(f"Saved -> {out} ({len(out_df)} symbols)")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Local Parquet/DuckDB store for all scanner/watchlist names and candles.")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap", help="Build symbols.parquet and daily_ohlcv.parquet from outputs and local caches.")
    b.add_argument("--include-full-universe", action="store_true", help="Also include every ticker from the universe file.")
    r = sub.add_parser("refresh-yahoo", help="Incrementally patch recent daily candles from Yahoo.")
    r.add_argument("--days-back", type=int, default=10)
    r.add_argument("--batch-size", type=int, default=80)
    r.add_argument("--tickers", default="", help="Optional comma-separated symbols/tickers to refresh.")
    sub.add_parser("status", help="Show DB coverage.")
    e = sub.add_parser("export-pickle", help="Export the Parquet daily table back to the repo's histories pickle format.")
    e.add_argument("--output", default="fetch_cache/watchlist_db_histories.pkl")
    u = sub.add_parser("export-universe", help="Export symbols.parquet to a scanner-ready universe CSV.")
    u.add_argument("--output", default="fetch_cache/outputs/watchlist_db_universe.csv")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    if args.cmd == "status":
        print_status()
        return
    with refresh_lock(REFRESH_LOCK):
        if args.cmd == "bootstrap":
            bootstrap(include_full_universe=args.include_full_universe)
        elif args.cmd == "refresh-yahoo":
            refresh_yahoo(days_back=args.days_back, batch_size=args.batch_size,
                          tickers_arg=args.tickers)
        elif args.cmd == "export-pickle":
            export_pickle(args.output)
        elif args.cmd == "export-universe":
            export_universe(args.output)


if __name__ == "__main__":
    main()
