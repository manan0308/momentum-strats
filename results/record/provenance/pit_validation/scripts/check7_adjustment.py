"""Separate legitimate corporate-action back-adjustment from genuine price corruption.

Back-adjusted history satisfies pit/bhav <= ~1 (splits/bonuses scale history DOWN)
and the ratio must be non-decreasing toward 1.0 as the date approaches today.
pit/bhav >> 1 is the wrong direction and indicates a bad price."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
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
        return dict(zip(df.SYMBOL.str.strip(), df.CLOSE))
    for base, fmt in ((LOCAL, "%Y%m%d"), (DLB, "%d%m%Y")):
        p = base / f"sec_bhavdata_full_{d.strftime(fmt)}.csv"
        if p.exists():
            df = pd.read_csv(p); df.columns = [c.strip() for c in df.columns]
            df = df[df.SERIES.str.strip().isin(["EQ", "BE"])]
            return dict(zip(df.SYMBOL.str.strip(), pd.to_numeric(df.CLOSE_PRICE, errors="coerce")))
    return None


DATES = ["2014-06-30", "2015-06-30", "2016-06-30", "2017-06-30", "2018-06-29", "2019-06-28",
         "2020-06-30", "2021-06-30", "2022-06-30", "2023-06-30", "2024-06-28", "2025-06-19",
         "2026-01-22", "2026-04-23"]
recs, rows = [], []
for ds in DATES:
    bh = bhav_close(ds)
    if bh is None:
        continue
    sub = daily[daily.date == pd.Timestamp(ds)].dropna(subset=["close_price"])
    c = sub[sub.symbol.isin(bh)].copy()
    c["bhav"] = c.symbol.map(bh)
    c = c.dropna(subset=["bhav"])
    c = c[c.bhav > 0]
    c["ratio"] = c.close_price / c.bhav
    c["date"] = ds
    recs.append(c)
    rows.append(dict(date=ds, n=len(c),
                     eq_1pct=int((c.ratio.between(0.99, 1.01)).sum()),
                     adj_down=int((c.ratio < 0.99).sum()),
                     wrong_dir_gt1_05=int((c.ratio > 1.05).sum()),
                     wrong_dir_gt2x=int((c.ratio > 2).sum())))
print("=== ratio pit/bhav : direction analysis ===")
print("eq_1pct = unadjusted match ; adj_down = legitimate split/bonus back-adjustment ; wrong_dir = suspect")
print(pd.DataFrame(rows).to_string(index=False))

all_r = pd.concat(recs)
sus = all_r[all_r.ratio > 1.05]
print(f"\nsuspect (pit/bhav > 1.05) observations: {len(sus)} across {sus.symbol.nunique()} symbols")
print(sus.groupby("symbol").agg(obs=("ratio", "size"), min_ratio=("ratio", "min"),
                                max_ratio=("ratio", "max"), dates=("date", lambda s: ",".join(sorted(s)))
                                ).sort_values("obs", ascending=False).to_string())
all_r.to_csv(OUT / "check7_ratios.csv", index=False)

# are the adj_down ratios clean corporate-action factors?
adj = all_r[(all_r.ratio < 0.99)]
inv = 1 / adj.ratio
print(f"\nlegitimate-adjustment observations: {len(adj)}")
print("implied split/bonus factor (1/ratio) rounded — top 15:")
print(inv.round(2).value_counts().head(15).to_string())
near = (np.abs(inv - inv.round()) < 0.03) | (np.abs(inv * 2 - (inv * 2).round()) < 0.03)
print(f"factors within 3%% of a clean integer or half-integer: {near.mean()*100:.1f}%")
