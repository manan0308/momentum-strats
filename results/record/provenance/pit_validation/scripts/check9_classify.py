"""Classify return mismatches.
On a split/bonus ex-date the RAW series jumps and the ADJUSTED series is smooth -> correct.
If the ADJUSTED series jumps while raw is smooth -> corruption in the PIT cache."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
LOCAL = Path("/Users/mananagarwal/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/cache/ssr_maverick_bhavcopies")
DLB = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/bhav")
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")
daily = pd.read_csv(REF / "nifty500_daily_membership.csv", usecols=["date", "symbol", "close_price"], parse_dates=["date"])


def load(ds):
    d = pd.Timestamp(ds)
    old = DLB / f"cm{d.strftime('%d%b%Y').upper()}bhav.csv"
    if old.exists():
        df = pd.read_csv(old); df.columns = [c.strip() for c in df.columns]
        df = df[df.SERIES.str.strip().isin(["EQ", "BE"])]
        return pd.Series(df.CLOSE.values, index=df.SYMBOL.str.strip())
    for base, fmt in ((LOCAL, "%Y%m%d"), (DLB, "%d%m%Y")):
        p = base / f"sec_bhavdata_full_{d.strftime(fmt)}.csv"
        if p.exists():
            df = pd.read_csv(p); df.columns = [c.strip() for c in df.columns]
            df = df[df.SERIES.str.strip().isin(["EQ", "BE"])]
            return pd.Series(pd.to_numeric(df.CLOSE_PRICE, errors="coerce").values, index=df.SYMBOL.str.strip())
    return None


PAIRS = [("2019-06-17", "2019-06-18"), ("2019-06-18", "2019-06-19"), ("2019-06-19", "2019-06-20"),
         ("2019-06-20", "2019-06-21"), ("2019-06-21", "2019-06-24"), ("2019-06-24", "2019-06-25"),
         ("2019-06-25", "2019-06-26"), ("2019-06-26", "2019-06-27"), ("2019-06-27", "2019-06-28"),
         ("2025-06-05", "2025-06-19"), ("2025-06-19", "2025-06-26"), ("2025-06-26", "2025-07-03"),
         ("2025-07-03", "2025-07-10"), ("2025-07-10", "2025-07-17"), ("2025-07-17", "2025-07-24"),
         ("2025-07-24", "2025-07-31"), ("2025-07-31", "2025-08-07"), ("2025-08-07", "2025-08-14"),
         ("2025-08-14", "2025-08-21"), ("2025-08-21", "2025-08-28")]
recs = []
for a, b in PAIRS:
    pa, pb = load(a), load(b)
    if pa is None or pb is None:
        continue
    pa, pb = pa[~pa.index.duplicated()], pb[~pb.index.duplicated()]
    da = daily[daily.date == pd.Timestamp(a)].set_index("symbol").close_price
    db = daily[daily.date == pd.Timestamp(b)].set_index("symbol").close_price
    syms = da.index.intersection(db.index).intersection(pa.index).intersection(pb.index)
    pit_r = db[syms] / da[syms] - 1
    raw_r = pb[syms] / pa[syms] - 1
    diff = (pit_r - raw_r).abs()
    for s in diff[diff > 0.01].index:
        recs.append(dict(period=f"{a}->{b}", symbol=s, pit_ret=round(100 * pit_r[s], 1),
                         raw_ret=round(100 * raw_r[s], 1), diff_pct=round(100 * diff[s], 1)))
df = pd.DataFrame(recs)
df["verdict"] = np.where(df.pit_ret.abs() < df.raw_ret.abs(),
                         "OK: adjusted series smooths a corporate action",
                         "SUSPECT: adjusted series is the wild one")
df.to_csv(OUT / "check9_return_mismatch_classified.csv", index=False)
print("=== return mismatches > 1%, classified ===")
print(df.verdict.value_counts().to_string())
print(f"\ntotal flagged observations: {len(df)}")
print("\nSUSPECT rows:")
sus = df[df.verdict.str.startswith("SUSPECT")]
print(sus.to_string(index=False))
print("\nsuspect symbols:", sorted(sus.symbol.unique()))
print("\nOK (corporate-action) symbols:", sorted(df[~df.verdict.str.startswith("SUSPECT")].symbol.unique()))
