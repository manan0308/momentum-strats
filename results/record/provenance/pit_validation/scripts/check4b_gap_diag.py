"""Diagnose the low-coverage intervals: is the history recoverable elsewhere in the cache?"""
from pathlib import Path
import pandas as pd

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
PRICES = REPO / "data/pit/pit_nifty500_package/prices/dhan"
full = pd.read_csv("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out/check4_full_sweep.csv",
                   parse_dates=["entry", "exit"])
SYMREF = pd.read_csv(REF / "pit_symbol_reference.csv")
DL = SYMREF.dropna(subset=["download_symbol"]).set_index("symbol")["download_symbol"].to_dict()

bad = full[(~full.symbol.str.startswith("DUMMY")) & (full.cov_pct < 75)]
print(f"intervals below 75% coverage: {len(bad)}\n")
rows = []
for r in bad.itertuples(index=False):
    tgt = DL.get(r.symbol, r.symbol)
    alt = PRICES / f"{r.symbol}.csv"
    alt_info = "-"
    if alt.exists() and tgt != r.symbol:
        d = pd.to_datetime(pd.read_csv(alt).iloc[:, 0], errors="coerce", format="mixed").dropna()
        hi = r.exit - pd.Timedelta(days=1) if pd.notna(r.exit) else pd.Timestamp("2026-04-24")
        inwin = ((d >= r.entry) & (d <= hi)).sum()
        alt_info = f"{r.symbol}.csv rows={len(d)} inwindow={inwin}"
    tf = PRICES / f"{tgt}.csv"
    tinfo = "-"
    if tf.exists():
        d = pd.to_datetime(pd.read_csv(tf).iloc[:, 0], errors="coerce", format="mixed").dropna()
        tinfo = f"{d.min().date()}..{d.max().date()}"
    rows.append(dict(symbol=r.symbol, entry=r.entry.date(),
                     exit=r.exit.date() if pd.notna(r.exit) else "open",
                     mapped_to=tgt, mapped_range=tinfo, cov_pct=r.cov_pct, old_symbol_file=alt_info))
print(pd.DataFrame(rows).to_string(index=False))

# Aggregate impact: share of member-days with no usable price
print("\n=== aggregate member-day price availability ===")
d = pd.read_csv(REF / "nifty500_daily_membership.csv", usecols=["date", "symbol", "close_price"])
tot = len(d)
miss = d.close_price.isna().sum()
print(f"daily membership rows: {tot:,}   missing close_price: {miss:,} ({100*miss/tot:.3f}%)")
md = d[d.close_price.isna()]
print("\nmissing-close rows by symbol (top 20):")
print(md.symbol.value_counts().head(20).to_string())
print(f"\ndistinct symbols with any missing close: {md.symbol.nunique()}")
print("of which DUMMY placeholders:", md[md.symbol.str.startswith('DUMMY')].symbol.nunique(),
      f"({len(md[md.symbol.str.startswith('DUMMY')]):,} rows)")
