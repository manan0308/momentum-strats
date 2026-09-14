"""Decisive test: do PIT daily RETURNS match raw NSE bhavcopy returns?
Levels can differ (back-adjustment); returns must not."""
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


def compare(dates, label):
    print(f"\n=== {label}: PIT vs bhavcopy daily returns ===")
    rows = []
    for a, b in zip(dates, dates[1:]):
        pa, pb = load(a), load(b)
        if pa is None or pb is None:
            continue
        pa, pb = pa[~pa.index.duplicated()], pb[~pb.index.duplicated()]
        da = daily[daily.date == pd.Timestamp(a)].set_index("symbol").close_price
        db = daily[daily.date == pd.Timestamp(b)].set_index("symbol").close_price
        syms = da.index.intersection(db.index).intersection(pa.index).intersection(pb.index)
        pit_r = (db[syms] / da[syms] - 1).replace([np.inf, -np.inf], np.nan)
        raw_r = (pb[syms] / pa[syms] - 1).replace([np.inf, -np.inf], np.nan)
        ok = pit_r.notna() & raw_r.notna() & (pa[syms] > 0) & (da[syms] > 0)
        diff = (pit_r[ok] - raw_r[ok]).abs()
        rows.append(dict(period=f"{a}->{b}", n=int(ok.sum()),
                         within_10bps=int((diff < 0.001).sum()),
                         pct_within_10bps=round(100 * (diff < 0.001).mean(), 2),
                         median_diff_bps=round(1e4 * diff.median(), 3),
                         n_diff_gt_1pct=int((diff > 0.01).sum()),
                         worst=", ".join(f"{s}:{100*diff[s]:.1f}%" for s in diff.nlargest(3).index)))
    print(pd.DataFrame(rows).to_string(index=False))
    return pd.DataFrame(rows)


jun19 = ["2019-06-17", "2019-06-18", "2019-06-19", "2019-06-20", "2019-06-21",
         "2019-06-24", "2019-06-25", "2019-06-26", "2019-06-27", "2019-06-28"]
r1 = compare(jun19, "consecutive trading days, Jun-2019")

wk = ["2025-06-05", "2025-06-19", "2025-06-26", "2025-07-03", "2025-07-10", "2025-07-17",
      "2025-07-24", "2025-07-31", "2025-08-07", "2025-08-14", "2025-08-21", "2025-08-28"]
r2 = compare(wk, "weekly steps, 2025")
pd.concat([r1, r2]).to_csv(OUT / "check8_returns.csv", index=False)

# focused look at the 4 suspect symbols in Jun-2019
print("\n=== suspect symbols: PIT close vs bhavcopy close, Jun-2019 ===")
for sym in ["SREINFRA", "DHFL", "TATACOFFEE"]:
    r = []
    for d in jun19:
        p = load(d)
        pv = daily[(daily.date == pd.Timestamp(d)) & (daily.symbol == sym)].close_price
        r.append((d, float(pv.iloc[0]) if len(pv) else None,
                  float(p[sym]) if p is not None and sym in p.index else None))
    print(f"\n{sym}:  date / PIT / bhavcopy")
    for d, a, b in r:
        print(f"  {d}  {a}  {b}")
