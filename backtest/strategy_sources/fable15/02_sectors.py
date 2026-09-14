"""Fetch sector/industry for every ticker from Yahoo Finance (threaded, cached)."""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "engine" / "sectors.parquet"
CACHE = ROOT / "engine" / "sector_cache.json"

sym = pd.read_parquet(ROOT / "symbols.parquet")
tickers = sym["ticker"].dropna().unique().tolist()

cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
todo = [t for t in tickers if t not in cache]
print(f"{len(tickers)} tickers, {len(todo)} to fetch")


def fetch(t: str) -> tuple[str, dict]:
    try:
        info = yf.Ticker(t).info
        return t, {
            "sector": info.get("sector"),
            "industry": info.get("industry"),
        }
    except Exception as e:
        return t, {"sector": None, "industry": None, "err": str(e)[:80]}


done = 0
with ThreadPoolExecutor(max_workers=12) as ex:
    futs = [ex.submit(fetch, t) for t in todo]
    for f in as_completed(futs):
        t, res = f.result()
        cache[t] = res
        done += 1
        if done % 100 == 0:
            CACHE.write_text(json.dumps(cache))
            print(f"{done}/{len(todo)}")

CACHE.write_text(json.dumps(cache))
rows = [{"ticker": t, **v} for t, v in cache.items()]
out = pd.DataFrame(rows)
out.to_parquet(OUT, index=False)
print(out["sector"].value_counts(dropna=False))
print("missing sector:", out["sector"].isna().sum())
