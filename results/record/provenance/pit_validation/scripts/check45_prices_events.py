"""Check 4: price files cover the membership window.
   Check 5: exit dates of famous delisting/merger cases."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
PRICES = REPO / "data/pit/pit_nifty500_package/prices/dhan"
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")

INTERVALS = pd.read_csv(REF / "nifty500_membership_intervals.csv", parse_dates=["entry_date", "exit_date"])
SYMREF = pd.read_csv(REF / "pit_symbol_reference.csv")
DL = SYMREF.dropna(subset=["download_symbol"]).set_index("symbol")["download_symbol"].to_dict()
END = pd.Timestamp("2026-04-24")


def price_path(sym):
    # documented resolution order: download_symbol wins over the raw symbol,
    # because renamed names keep tiny stale stub files under the old symbol.
    for cand in (DL.get(sym, sym), sym):
        p = PRICES / f"{cand}.csv"
        if p.exists():
            return p
    return None


def coverage(sym, entry, exit_):
    p = price_path(sym)
    if p is None:
        return dict(file="MISSING", first=None, last=None, days=0, win_days=0, cov_pct=0.0)
    df = pd.read_csv(p)
    dcol = next((c for c in df.columns if c.lower() in ("date", "timestamp", "datetime")), df.columns[0])
    d = pd.to_datetime(df[dcol], errors="coerce", format="mixed").dropna()
    hi = min(exit_ - pd.Timedelta(days=1) if pd.notna(exit_) else END, END)
    win = d[(d >= entry) & (d <= hi)]
    exp = np.busday_count(entry.date(), (hi + pd.Timedelta(days=1)).date())
    return dict(file=p.name, first=d.min().date() if len(d) else None, last=d.max().date() if len(d) else None,
                days=len(win), win_days=int(exp), cov_pct=round(100 * len(win) / max(exp, 1), 1))


# ---------- Check 4 ----------
print("=== CHECK 4: price coverage over membership window ===")
rng = np.random.default_rng(20260727)
real = INTERVALS[~INTERVALS.symbol.str.startswith("DUMMY")]
dead = real[real.exit_date.notna() & (real.exit_date < pd.Timestamp("2025-01-01"))]
sample = pd.concat([real.sample(10, random_state=7), dead.sample(10, random_state=7),
                    real[real.symbol.isin(["HDFC", "JETAIRWAYS", "DHFL", "RCOM", "YESBANK",
                                           "MINDTREE", "CADILAHC", "RELINFRA", "VEDL", "LTI"])]]).drop_duplicates()
rows = []
for r in sample.itertuples(index=False):
    c = coverage(r.symbol, r.entry_date, r.exit_date)
    rows.append(dict(symbol=r.symbol, entry=r.entry_date.date(),
                     exit=r.exit_date.date() if pd.notna(r.exit_date) else "open", **c))
c4 = pd.DataFrame(rows).sort_values("cov_pct")
c4.to_csv(OUT / "check4_price_coverage.csv", index=False)
print(c4.to_string(index=False))
print(f"\nmedian coverage {c4.cov_pct.median():.1f}%  |  below 90%: {(c4.cov_pct<90).sum()}/{len(c4)}  |  missing files: {(c4.file=='MISSING').sum()}")

# full sweep, all intervals
print("\n--- full sweep over ALL intervals ---")
allrows = []
for r in INTERVALS.itertuples(index=False):
    c = coverage(r.symbol, r.entry_date, r.exit_date)
    allrows.append(dict(symbol=r.symbol, entry=r.entry_date, exit=r.exit_date, **c))
full = pd.DataFrame(allrows)
full.to_csv(OUT / "check4_full_sweep.csv", index=False)
real_full = full[~full.symbol.str.startswith("DUMMY")]
print("intervals:", len(full), " real:", len(real_full))
print("missing price file:", (real_full.file == "MISSING").sum(),
      "->", sorted(real_full.loc[real_full.file == "MISSING", "symbol"].unique())[:20])
for thr in (99, 95, 90, 75, 50):
    print(f"  coverage >= {thr}%: {(real_full.cov_pct>=thr).sum()}/{len(real_full)} ({100*(real_full.cov_pct>=thr).mean():.1f}%)")
print("\nworst 15 real intervals:")
print(real_full.nsmallest(15, "cov_pct")[["symbol", "entry", "exit", "file", "days", "win_days", "cov_pct"]].to_string(index=False))

# ---------- Check 5 ----------
print("\n=== CHECK 5: famous corporate-action exits vs known events ===")
KNOWN = {
    "HDFC": ("2023-07-13", "HDFC Ltd last trading day before HDFC Bank merger (merger effective 2023-07-01)"),
    "JETAIRWAYS": ("2019-09-27", "removed at Sep-2019 review after Apr-2019 grounding / Jun-2019 insolvency"),
    "DHFL": ("2020-06-26", "Mar-2020 semi-annual review, deferred to 2020-06-26 by COVID"),
    "RCOM": ("2019-09-27", "removed at Sep-2019 review during insolvency"),
    "YESBANK": ("2020-03-19", "removed from Nifty indices after 2020-03-05 RBI moratorium"),
    "RELINFRA": ("2020-06-26", "COVID-deferred Mar-2020 review"),
    "RPOWER": ("2020-06-26", "COVID-deferred Mar-2020 review"),
    "VEDL": ("2020-07-09", "index exclusion around the (later failed) delisting offer"),
    "MINDTREE": ("2022-11-24", "LTI-Mindtree merger; Mindtree ceased trading ~2022-11"),
    "LTI": ("2022-12-05", "renamed LTIMINDTREE post-merger"),
    "CADILAHC": ("2022-02-21", "renamed Zydus Lifesciences"),
}
rows = []
for sym, (exp, note) in KNOWN.items():
    sub = INTERVALS[INTERVALS.symbol == sym]
    for r in sub.itertuples(index=False):
        if pd.isna(r.exit_date):
            continue
        gap = (r.exit_date - pd.Timestamp(exp)).days
        rows.append(dict(symbol=sym, pit_exit=r.exit_date.date(), expected=exp, gap_days=gap,
                         reason=r.exit_reason, verdict="EXACT" if gap == 0 else
                         ("WITHIN 1 REVIEW CYCLE" if abs(gap) <= 20 else "CHECK"), note=note))
c5 = pd.DataFrame(rows)
c5.to_csv(OUT / "check5_events.csv", index=False)
print(c5.to_string(index=False))
