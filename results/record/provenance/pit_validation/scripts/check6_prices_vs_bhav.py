"""Extra check: PIT close prices vs RAW NSE bhavcopy closes on sampled dates."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
PRICES = REPO / "data/pit/pit_nifty500_package/prices/dhan"
LOCAL = Path("/Users/mananagarwal/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/cache/ssr_maverick_bhavcopies")
DLB = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/bhav")
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")

daily = pd.read_csv(REF / "nifty500_daily_membership.csv", usecols=["date", "symbol", "close_price"], parse_dates=["date"])


def bhav_close(ds):
    d = pd.Timestamp(ds)
    old = DLB / f"cm{d.strftime('%d%b%Y').upper()}bhav.csv"
    if old.exists():
        df = pd.read_csv(old); df.columns = [c.strip() for c in df.columns]
        df = df[df.SERIES.str.strip().isin(["EQ", "BE"])]
        return dict(zip(df.SYMBOL.str.strip(), df.CLOSE)), "archive"
    for base, fmt in ((LOCAL, "%Y%m%d"), (DLB, "%d%m%Y")):
        p = base / f"sec_bhavdata_full_{d.strftime(fmt)}.csv"
        if p.exists():
            df = pd.read_csv(p); df.columns = [c.strip() for c in df.columns]
            df["SERIES"] = df.SERIES.str.strip()
            df = df[df.SERIES.isin(["EQ", "BE"])]
            return dict(zip(df.SYMBOL.str.strip(), pd.to_numeric(df.CLOSE_PRICE, errors="coerce"))), "sec_bhavdata"
    return None, None


DATES = ["2014-06-30", "2015-06-30", "2016-06-30", "2017-06-30", "2018-06-29", "2019-06-28",
         "2020-06-30", "2021-06-30", "2022-06-30", "2023-06-30", "2024-06-28", "2025-06-19",
         "2026-01-22", "2026-04-23"]
rows, worst = [], []
for ds in DATES:
    bh, src = bhav_close(ds)
    if bh is None:
        continue
    sub = daily[daily.date == pd.Timestamp(ds)].dropna(subset=["close_price"])
    comp = sub[sub.symbol.isin(bh)].copy()
    comp["bhav"] = comp.symbol.map(bh)
    comp = comp.dropna(subset=["bhav"])
    comp["relerr"] = (comp.close_price - comp.bhav).abs() / comp.bhav
    rows.append(dict(date=ds, src=src, compared=len(comp), members=len(sub),
                     exact_0p01pct=int((comp.relerr < 1e-4).sum()),
                     within_1pct=int((comp.relerr < 0.01).sum()),
                     pct_within_1pct=round(100 * (comp.relerr < 0.01).mean(), 2),
                     median_relerr_bps=round(1e4 * comp.relerr.median(), 3),
                     max_relerr_pct=round(100 * comp.relerr.max(), 2)))
    for r in comp.nlargest(3, "relerr").itertuples(index=False):
        worst.append(dict(date=ds, symbol=r.symbol, pit=r.close_price, bhav=r.bhav,
                          relerr_pct=round(100 * r.relerr, 2)))
res = pd.DataFrame(rows)
res.to_csv(OUT / "check6_price_vs_bhav.csv", index=False)
print("=== PIT daily close_price vs RAW NSE bhavcopy close ===")
print(res.to_string(index=False))
print("\nlargest discrepancies:")
print(pd.DataFrame(worst).sort_values("relerr_pct", ascending=False).head(20).to_string(index=False))
