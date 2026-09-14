"""Quantify the scale-mixing in nifty500_daily_membership.close_price,
using prices/dhan (verified against raw bhavcopy) as the reference."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
PR = REPO / "data/pit/pit_nifty500_package/prices/dhan"
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")

daily = pd.read_csv(REF / "nifty500_daily_membership.csv", usecols=["date", "symbol", "close_price"], parse_dates=["date"])
symref = pd.read_csv(REF / "pit_symbol_reference.csv")
DL = symref.dropna(subset=["download_symbol"]).set_index("symbol")["download_symbol"].to_dict()

frames = []
for sym in daily.symbol.unique():
    for cand in (sym, DL.get(sym, sym)):
        p = PR / f"{cand}.csv"
        if p.exists():
            try:
                df = pd.read_csv(p, usecols=["date", "close"], parse_dates=["date"])
            except Exception:
                continue
            df["symbol"] = sym
            frames.append(df)
            break
cache = pd.concat(frames).drop_duplicates(["symbol", "date"])
m = daily.merge(cache, on=["symbol", "date"], how="left")
m = m.dropna(subset=["close_price", "close"])
m = m[(m.close > 0) & (m.close_price > 0)]
m["ratio"] = m.close_price / m.close
m["mismatch"] = (m.ratio - 1).abs() > 0.001

print(f"member-days comparable: {len(m):,} of {len(daily):,}")
print(f"rows where daily close_price != price cache: {m.mismatch.sum():,} ({100*m.mismatch.mean():.2f}%)")
print(f"distinct symbols affected: {m.loc[m.mismatch,'symbol'].nunique()} of {m.symbol.nunique()}")

m["year"] = m.date.dt.year
by = m.groupby("year").agg(rows=("mismatch", "size"), bad=("mismatch", "sum"),
                           syms=("symbol", "nunique"),
                           bad_syms=("symbol", lambda s: s[m.loc[s.index, "mismatch"]].nunique()))
by["bad_pct"] = (100 * by.bad / by.rows).round(2)
print("\nby year:"); print(by.to_string())

# how many affected symbols are INTERNALLY inconsistent (mix both scales) - that is what breaks returns
g = m[m.symbol.isin(m.loc[m.mismatch, "symbol"].unique())].groupby("symbol").ratio.agg(
    n="size", nuniq=lambda s: s.round(3).nunique(), rmin="min", rmax="max")
mixed = g[g.nuniq > 1]
print(f"\nsymbols where close_price uses >1 distinct scale (returns corrupted): {len(mixed)}")
print(mixed.sort_values("n", ascending=False).head(20).to_string())
m.drop(columns=["year"]).to_csv(OUT / "check11_scale_mismatch.csv.gz", index=False, compression="gzip")
g.to_csv(OUT / "check11_affected_symbols.csv")

# spurious daily returns implied by the daily table
m2 = m.sort_values(["symbol", "date"])
m2["r_daily"] = m2.groupby("symbol").close_price.pct_change()
m2["r_cache"] = m2.groupby("symbol").close.pct_change()
d = (m2.r_daily - m2.r_cache).abs()
print(f"\nmember-day returns from daily table differing >1% from cache: {(d>0.01).sum():,} ({100*(d>0.01).mean():.3f}%)")
print(f"                                          differing >10%: {(d>0.10).sum():,}")
