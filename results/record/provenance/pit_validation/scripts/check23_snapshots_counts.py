"""Check 2: PIT membership vs independent NSE constituent snapshots.
   Check 3: member-count sanity on a monthly grid."""
from pathlib import Path
import pandas as pd

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
SNAP = REPO / "data/constituents/nse_constituent_snapshots/nifty500"
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")

INTERVALS = pd.read_csv(REF / "nifty500_membership_intervals.csv", parse_dates=["entry_date", "exit_date"])


def members_on(date):
    m = (INTERVALS.entry_date <= date) & (INTERVALS.exit_date.isna() | (INTERVALS.exit_date > date))
    return INTERVALS.loc[m]


# ---------- Check 2 ----------
rows, detail = [], []
for f in sorted(SNAP.glob("*.csv")):
    stem = f.stem
    ds = stem.split("_")[1]
    date = pd.Timestamp(f"{ds[:4]}-{ds[4:6]}-{ds[6:]}")
    snap = pd.read_csv(f)
    snap_syms = set(snap["Symbol"].str.strip())
    snap_isins = set(snap["ISIN Code"].astype(str).str.strip())
    mem = members_on(date)
    pit_syms = set(mem.symbol)
    pit_isins = set(mem["isin"].dropna())

    only_pit = pit_syms - snap_syms
    only_snap = snap_syms - pit_syms
    # rename-tolerant: resolve leftovers by ISIN
    only_pit_isin = {s for s in only_pit if mem.loc[mem.symbol == s, "isin"].iloc[0] not in snap_isins}
    only_snap_isin = {s for s in only_snap
                      if snap.loc[snap["Symbol"].str.strip() == s, "ISIN Code"].astype(str).str.strip().iloc[0] not in pit_isins}
    beyond = date > pd.Timestamp("2026-04-24")
    rows.append(dict(snapshot=stem, date=date.date(), snap_n=len(snap_syms), pit_n=len(pit_syms),
                     sym_only_pit=len(only_pit), sym_only_snap=len(only_snap),
                     isin_only_pit=len(only_pit_isin), isin_only_snap=len(only_snap_isin),
                     jaccard_pct=round(100 * len(pit_syms & snap_syms) / len(pit_syms | snap_syms), 2),
                     note="BEYOND PIT COVERAGE (ends 2026-04-24)" if beyond else ""))
    for s in sorted(only_pit_isin):
        detail.append(dict(snapshot=stem, side="in_PIT_not_in_snapshot", symbol=s))
    for s in sorted(only_snap_isin):
        detail.append(dict(snapshot=stem, side="in_snapshot_not_in_PIT", symbol=s))

c2 = pd.DataFrame(rows)
c2.to_csv(OUT / "check2_snapshot_summary.csv", index=False)
pd.DataFrame(detail).to_csv(OUT / "check2_snapshot_detail.csv", index=False)
print("=== CHECK 2: snapshot cross-check ===")
print(c2.to_string(index=False))
print("\nmismatch detail (ISIN-resolved):")
print(pd.DataFrame(detail).to_string(index=False) if detail else "  none")

# tolerance sweep: does shifting the evaluation date reduce mismatches (lead/lag vs review)?
print("\n=== CHECK 2b: date-offset sensitivity (ISIN-resolved total mismatches) ===")
sweep = []
for f in sorted(SNAP.glob("snapshot_*.csv")):
    ds = f.stem.split("_")[1]
    date = pd.Timestamp(f"{ds[:4]}-{ds[4:6]}-{ds[6:]}")
    snap = pd.read_csv(f)
    ssyms, sisins = set(snap["Symbol"].str.strip()), set(snap["ISIN Code"].astype(str).str.strip())
    r = {"snapshot": f.stem}
    for off in (-30, -7, 0, 7, 30):
        mem = members_on(date + pd.Timedelta(days=off))
        p, pi = set(mem.symbol), set(mem["isin"].dropna())
        a = len({s for s in p - ssyms if mem.loc[mem.symbol == s, "isin"].iloc[0] not in sisins})
        b = len({s for s in ssyms - p
                 if snap.loc[snap["Symbol"].str.strip() == s, "ISIN Code"].astype(str).str.strip().iloc[0] not in pi})
        r[f"off{off:+d}d"] = a + b
    sweep.append(r)
print(pd.DataFrame(sweep).to_string(index=False))

# ---------- Check 3 ----------
print("\n=== CHECK 3: member count on a monthly grid ===")
grid = pd.date_range("2014-01-31", "2026-04-24", freq="ME")
cnt = pd.DataFrame({"date": grid, "n": [len(members_on(d)) for d in grid]})
cnt["dev_pct"] = (100 * (cnt.n - 500) / 500).round(2)
cnt.to_csv(OUT / "check3_counts.csv", index=False)
print("n distribution:"); print(cnt.n.value_counts().sort_index().to_string())
flag = cnt[cnt.dev_pct.abs() > 2]
print(f"\nmonths with |deviation| > 2% : {len(flag)} / {len(cnt)}")
print(flag.to_string(index=False) if len(flag) else "  none")
print("\nmin/max:", cnt.n.min(), cnt.n.max())
# daily grid too
daily = pd.date_range("2014-01-31", "2026-04-24", freq="D")
dn = pd.Series([len(members_on(d)) for d in daily], index=daily)
print("daily grid: min %d max %d ; days outside [495,505]: %d" % (dn.min(), dn.max(), ((dn < 495) | (dn > 505)).sum()))
print("daily counts value_counts:"); print(dn.value_counts().sort_index().to_string())
