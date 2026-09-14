#!/usr/bin/env python3
"""Download NSE daily bhavcopies (full-market, incl. later-delisted stocks).

    python3 "data/94-26 backtest data/pipeline/fetch_bhavcopies.py" \
        --start 2016-01-01 --end 2026-07-24

Writes data/94-26 backtest data/bhavcopies_raw/sec_bhavdata_full_YYYYMMDD.csv,
alongside the 1994-2015 files already there. Resumable: existing
files are skipped, weekend dates are skipped, 404s (holidays) recorded in
_holidays.txt so they aren't retried. Polite: ~1 request/sec, browser UA.
The new-format sec_bhavdata_full exists from ~2020; older dates fall back to
the legacy cm<DD><MMM><YYYY>bhav.csv.zip format (auto-unzipped, columns
normalised to the new format's SYMBOL/SERIES/DATE1/CLOSE_PRICE/... subset).
"""
from __future__ import annotations

import argparse
import io
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent.parent / "bhavcopies_raw"
DATA = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))

from ops_safety import atomic_target, atomic_text, refresh_lock  # noqa: E402

LOCK = DATA / "db" / ".refresh.lock"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
      "Referer": "https://www.nseindia.com/"}
NEW_URL = "https://archives.nseindia.com/products/content/sec_bhavdata_full_{d}.csv"
OLD_URL = "https://archives.nseindia.com/content/historical/EQUITIES/{y}/{m}/cm{dm}bhav.csv.zip"


@dataclass(frozen=True)
class FetchResult:
    data: bytes | None = None
    confirmed_missing: bool = False
    error: str = ""


def fetch(url: str) -> FetchResult:
    """Fetch one URL without confusing a transient provider error for a holiday."""
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return FetchResult(data=r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return FetchResult(confirmed_missing=True)
        return FetchResult(error=f"HTTP {e.code}: {e.reason}")
    except Exception as exc:
        return FetchResult(error=f"{type(exc).__name__}: {exc}")


def normalise_old(raw: bytes, date: pd.Timestamp) -> pd.DataFrame | None:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            df = pd.read_csv(z.open(name))
    except Exception:
        return None
    df.columns = [c.strip().upper() for c in df.columns]
    if "SYMBOL" not in df.columns:
        return None
    out = pd.DataFrame({
        "SYMBOL": df["SYMBOL"].astype(str).str.strip(),
        "SERIES": df.get("SERIES", "").astype(str).str.strip(),
        "DATE1": date.strftime("%d-%b-%Y"),
        "PREV_CLOSE": df.get("PREVCLOSE"),
        "OPEN_PRICE": df.get("OPEN"),
        "HIGH_PRICE": df.get("HIGH"),
        "LOW_PRICE": df.get("LOW"),
        "LAST_PRICE": df.get("LAST"),
        "CLOSE_PRICE": df.get("CLOSE"),
        "AVG_PRICE": None,
        "TTL_TRD_QNTY": df.get("TOTTRDQTY"),
        "TURNOVER_LACS": pd.to_numeric(df.get("TOTTRDVAL"), errors="coerce") / 1e5,
        "NO_OF_TRADES": df.get("TOTALTRADES"),
        "DELIV_QTY": None,
        "DELIV_PER": None,
        "ISIN": df.get("ISIN"),
    })
    return out


def run(start: str, end: str, delay: float = 1.0) -> None:
    """Fetch a date range while holding the shared data-refresh lock."""
    if delay < 0:
        raise ValueError("--delay must be non-negative")

    with refresh_lock(LOCK):
        _run_locked(start, end, delay)


def _run_locked(start: str, end: str, delay: float) -> None:
    """Implementation split out so fetch classification is directly testable."""
    OUT.mkdir(exist_ok=True)
    holidays_path = OUT / "_holidays.txt"
    holidays = set(holidays_path.read_text().split()) if holidays_path.exists() else set()

    dates = pd.bdate_range(start, end)
    done = miss = transient = new = 0
    for date in dates:
        tag = date.strftime("%Y%m%d")
        target = OUT / f"sec_bhavdata_full_{tag}.csv"
        if target.exists() or tag in holidays:
            done += 1
            continue
        # sec_bhavdata_full only exists from ~2020; don't waste a request before that
        fresh = FetchResult(confirmed_missing=True)
        if date >= pd.Timestamp("2020-01-01"):
            fresh = fetch(NEW_URL.format(d=date.strftime("%d%m%Y")))
        if fresh.data is not None and not fresh.data.lstrip().lower().startswith(b"<html"):
            with atomic_target(target) as staged:
                staged.write_bytes(fresh.data)
            new += 1
        else:
            legacy = fetch(OLD_URL.format(y=date.year, m=date.strftime("%b").upper(),
                                          dm=date.strftime("%d%b%Y").upper()))
            frame = normalise_old(legacy.data, date) if legacy.data else None
            if frame is not None:
                with atomic_target(target) as staged:
                    frame.to_csv(staged, index=False)
                new += 1
            elif fresh.error or legacy.error:
                transient += 1
                errors = "; ".join(x for x in (fresh.error, legacy.error) if x)
                print(f"TRANSIENT {date.date()}: {errors}; will retry next run", flush=True)
            elif fresh.confirmed_missing and legacy.confirmed_missing:
                holidays.add(tag)
                miss += 1
            else:
                transient += 1
                print(f"TRANSIENT {date.date()}: unreadable response; will retry next run",
                      flush=True)
        if (new + miss + transient) % 50 == 0 and (new + miss + transient):
            atomic_text("\n".join(sorted(holidays)), holidays_path)
            print(f"progress: {new} downloaded, {miss} confirmed holidays/missing, "
                  f"{transient} transient failures, {done} already present, "
                  f"at {date.date()}", flush=True)
        time.sleep(delay)
    atomic_text("\n".join(sorted(holidays)), holidays_path)
    print(f"DONE: {new} new, {miss} confirmed holidays/missing, "
          f"{transient} transient failures, {done} pre-existing")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2016-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--delay", type=float, default=1.0)
    args = p.parse_args()
    run(args.start, args.end, args.delay)


if __name__ == "__main__":
    main()
