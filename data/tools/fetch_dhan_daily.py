from __future__ import annotations

import argparse
import base64
import json
import os
import pickle
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from dhanhq import dhanhq
from dhanhq.dhan_context import DhanContext

from repo_root import find_repo_root


# Anchored on the repo marker rather than on a level count. See repo_root.py.
REPO_ROOT = find_repo_root()
ROOT = REPO_ROOT / "data"
sys.path.insert(0, str(ROOT))
from ops_safety import atomic_target, refresh_lock  # noqa: E402

REFRESH_LOCK = ROOT / "ohlcv" / ".refresh.lock"


def decode_client_id(access_token: str) -> str:
    try:
        payload = access_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
        client_id = data.get("dhanClientId")
        if not client_id:
            raise ValueError("JWT payload does not contain dhanClientId")
        return str(client_id)
    except Exception as exc:
        raise ValueError("Could not decode Dhan client id from access token") from exc


def normalize_dhan_daily(response: Any) -> pd.DataFrame:
    if isinstance(response, dict) and response.get("status") not in {None, "success"}:
        return pd.DataFrame()
    data = response.get("data") if isinstance(response, dict) and "data" in response else response
    if not isinstance(data, dict):
        return pd.DataFrame()
    required = ["open", "high", "low", "close", "volume", "timestamp"]
    if not all(k in data for k in required):
        return pd.DataFrame()
    df = pd.DataFrame({k: data[k] for k in required})
    if df.empty:
        return df
    idx = pd.to_datetime(df.pop("timestamp"), unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    df.index = pd.DatetimeIndex(idx).normalize()
    df = df.rename(columns=str.lower)
    df = df[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    df = df[(df["close"] > 0) & (df["volume"] >= 0)]
    return df[~df.index.duplicated(keep="last")].sort_index()


def load_existing(path: Path) -> dict[str, pd.DataFrame]:
    if not path.exists():
        return {}
    with path.open("rb") as f:
        return pickle.load(f)


def save_cache(path: Path, histories: dict[str, pd.DataFrame]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_target(path) as staged:
        with staged.open("wb") as f:
            pickle.dump(histories, f)


def write_status(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_target(path) as staged:
        pd.DataFrame(rows).to_csv(staged, index=False)


def overlap_close_error(
    existing: pd.DataFrame, incoming: pd.DataFrame
) -> tuple[int, float | None]:
    """Return overlap row count and maximum relative close disagreement."""
    overlap = existing[["close"]].join(
        incoming[["close"]], how="inner", lsuffix="_old", rsuffix="_new"
    ).dropna()
    if overlap.empty:
        return 0, None
    denominator = overlap["close_new"].abs().replace(0, np.nan)
    error = ((overlap["close_old"] - overlap["close_new"]).abs() / denominator).dropna()
    return len(overlap), (float(error.max()) if not error.empty else None)


def fetch_one(dhan: dhanhq, security_id: str, start: str, end: str) -> tuple[pd.DataFrame, str]:
    response = dhan.historical_daily_data(
        security_id=str(security_id),
        exchange_segment="NSE_EQ",
        instrument_type="EQUITY",
        from_date=start,
        to_date=end,
    )
    df = normalize_dhan_daily(response)
    status = response.get("status", "") if isinstance(response, dict) else ""
    remarks = response.get("remarks", "") if isinstance(response, dict) else ""
    if df.empty and remarks:
        status = f"{status}:{remarks}"
    return df, status


def run(args: argparse.Namespace) -> None:
    token = os.environ.get("DHAN_ACCESS_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set DHAN_ACCESS_TOKEN in the environment. The script does not read or persist raw tokens.")
    client_id = decode_client_id(token)
    dhan = dhanhq(DhanContext(client_id, token))

    universe = pd.read_csv(ROOT / args.universe)
    required = {"ticker", "symbol", "SEM_SMST_SECURITY_ID"}
    missing_cols = required - set(universe.columns)
    if missing_cols:
        raise ValueError(f"Universe file missing columns: {sorted(missing_cols)}")
    universe = universe.dropna(subset=["SEM_SMST_SECURITY_ID"]).copy()
    if args.symbols:
        wanted = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
        universe = universe[universe["symbol"].astype(str).str.upper().isin(wanted)]
    if args.limit:
        universe = universe.head(args.limit)

    cache_path = ROOT / args.cache_path
    status_path = ROOT / args.status_path
    histories = {} if args.force else load_existing(cache_path)
    end = args.end or (pd.Timestamp.today().normalize() + pd.Timedelta(days=1)).date().isoformat()
    expected_last_calendar = (pd.Timestamp(end).normalize() - pd.Timedelta(days=1)).date().isoformat()
    status_rows: list[dict[str, Any]] = []

    print(f"dhan_fetch symbols={len(universe)} existing={len(histories)} start={args.start} end={end}")
    for i, row in enumerate(universe.itertuples(index=False), 1):
        ticker = str(row.ticker)
        symbol = str(row.symbol)
        security_id = str(row.SEM_SMST_SECURITY_ID)
        existing = histories.get(ticker)
        fetch_start = args.start
        if existing is not None and not existing.empty and not args.force:
            first = existing.index[0].date().isoformat()
            last = existing.index[-1].date().isoformat()
            if first <= args.start and last >= expected_last_calendar:
                status_rows.append({"ticker": ticker, "symbol": symbol, "status": "cached", "rows": len(existing), "first": first, "last": last})
                continue
            if first <= args.start:
                fetch_start = (
                    existing.index[-1].normalize() - pd.Timedelta(days=args.overlap_days)
                ).date().isoformat()

        last_error = ""
        df = pd.DataFrame()
        for attempt in range(args.max_retries + 1):
            try:
                df, api_status = fetch_one(dhan, security_id, fetch_start, end)
                last_error = api_status
                if not df.empty:
                    break
                if "Rate_Limit" in str(api_status) or "Too many requests" in str(api_status):
                    time.sleep(args.rate_limit_sleep * (attempt + 1))
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                time.sleep(max(args.pause, 0.25) * (attempt + 1))

        refresh_status = "downloaded"
        if not df.empty and existing is not None and not existing.empty and not args.force:
            overlap_rows, max_error = overlap_close_error(existing, df)
            if overlap_rows == 0:
                last_error = "no overlapping closes returned; refusing unchecked append"
                df = pd.DataFrame()
            elif max_error is not None and max_error > args.overlap_tolerance_pct / 100.0:
                print(f"  {symbol}: overlap changed by {max_error * 100:.3f}%; full refetch")
                try:
                    full, api_status = fetch_one(dhan, security_id, args.start, end)
                except Exception as exc:
                    full, api_status = pd.DataFrame(), f"{type(exc).__name__}: {exc}"
                if full.empty:
                    last_error = f"corporate-action overlap mismatch; full refetch failed: {api_status}"
                    df = pd.DataFrame()
                else:
                    df = full
                    existing = None
                    refresh_status = "full_refetch_after_overlap_change"

        if df.empty:
            if existing is not None and not existing.empty:
                status_rows.append(
                    {
                        "ticker": ticker,
                        "symbol": symbol,
                        "security_id": security_id,
                        "status": f"cached_partial_no_new:{last_error}",
                        "rows": len(existing),
                        "first": existing.index[0].date().isoformat(),
                        "last": existing.index[-1].date().isoformat(),
                    }
                )
            else:
                status_rows.append({"ticker": ticker, "symbol": symbol, "security_id": security_id, "status": f"empty_or_error:{last_error}", "rows": 0})
        else:
            if existing is not None and not existing.empty and not args.force:
                df = pd.concat([existing, df]).sort_index()
                df = df[~df.index.duplicated(keep="last")]
            histories[ticker] = df
            status_rows.append(
                {
                    "ticker": ticker,
                    "symbol": symbol,
                    "security_id": security_id,
                    "status": refresh_status,
                    "rows": len(df),
                    "first": df.index[0].date().isoformat(),
                    "last": df.index[-1].date().isoformat(),
                }
            )

        if args.save_every > 0 and i % args.save_every == 0:
            save_cache(cache_path, histories)
            write_status(status_path, status_rows)
            print(f"progress {i}/{len(universe)} cache={len(histories)}")
        time.sleep(args.pause)

    save_cache(cache_path, histories)
    write_status(status_path, status_rows)
    downloaded = sum(1 for r in status_rows if r.get("status") in {
        "downloaded", "full_refetch_after_overlap_change"
    })
    cached = sum(1 for r in status_rows if r.get("status") == "cached")
    failed = len(status_rows) - downloaded - cached
    lengths = [len(df) for df in histories.values() if df is not None and not df.empty]
    print(
        json.dumps(
            {
                "requested": int(len(universe)),
                "cache_symbols": int(len(histories)),
                "downloaded": downloaded,
                "cached": cached,
                "failed_or_empty": failed,
                "min_rows": int(np.min(lengths)) if lengths else 0,
                "max_rows": int(np.max(lengths)) if lengths else 0,
                "cache_path": str(cache_path),
                "status_path": str(status_path),
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Dhan daily NSE equity candles into the simulator cache format.")
    parser.add_argument("--universe", default="fetch_cache/outputs/dhan_mcap_gt_1500cr_symbol_security_map.csv")
    parser.add_argument("--cache-path", default="fetch_cache/dhan_daily_mcap_gt_1500cr_2020_2026.pkl")
    parser.add_argument("--status-path", default="fetch_cache/outputs/dhan_daily_mcap_gt_1500cr_fetch_status.csv")
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default=None, help="Dhan to_date, treated as exclusive by the API. Defaults to today.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--symbols", default="", help="Comma-separated symbols to fetch.")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--pause", type=float, default=0.08)
    parser.add_argument("--rate-limit-sleep", type=float, default=8.0)
    parser.add_argument("--save-every", type=int, default=25)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--overlap-days", type=int, default=14,
                        help="calendar days re-fetched to verify adjustment continuity")
    parser.add_argument("--overlap-tolerance-pct", type=float, default=0.5,
                        help="maximum close disagreement before a full-history refetch")
    args = parser.parse_args()
    if args.overlap_days < 2 or not 0 <= args.overlap_tolerance_pct <= 10:
        parser.error("--overlap-days must be >=2 and tolerance must be between 0 and 10%")
    if args.pause < 0 or args.rate_limit_sleep < 0 or args.max_retries < 0:
        parser.error("pause/sleep/retries must be non-negative")
    with refresh_lock(REFRESH_LOCK):
        run(args)


if __name__ == "__main__":
    main()
