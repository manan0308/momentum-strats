"""Find likely-unadjusted corporate actions in prices/dhan: a large one-way step
whose magnitude matches a clean split/bonus ratio and does not revert."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
PR = REPO / "data/pit/pit_nifty500_package/prices/dhan"
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")
iv = pd.read_csv(REF / "nifty500_membership_intervals.csv", parse_dates=["entry_date", "exit_date"])
symref = pd.read_csv(REF / "pit_symbol_reference.csv")
DL = symref.dropna(subset=["download_symbol"]).set_index("symbol")["download_symbol"].to_dict()
used = {DL.get(s, s) for s in iv.symbol} | set(iv.symbol)

CLEAN = np.array([2, 2.5, 3, 4, 5, 6, 10, 1.5, 20, 1.25, 1.33, 1.67, 7.5])
rows = []
for f in sorted(PR.glob("*.csv")):
    if f.stem not in used:
        continue
    try:
        df = pd.read_csv(f, usecols=["date", "close"], parse_dates=["date"])
    except Exception:
        continue
    df = df.dropna().sort_values("date")
    c = df.close.values
    if len(c) < 25:
        continue
    r = c[1:] / c[:-1]
    for i in np.where((r < 0.62) | (r > 1.6))[0]:
        if i < 10 or i > len(c) - 11:
            continue
        pre, post = np.median(c[i - 10:i + 1]), np.median(c[i + 1:i + 12])
        fac = pre / post
        step = fac > 1.6 or fac < 0.62
        if not step:
            continue  # reverted -> not a persistent step
        k = fac if fac > 1 else 1 / fac
        near = np.min(np.abs(CLEAN - k) / CLEAN)
        rows.append(dict(file=f.name, date=str(df.date.iloc[i + 1].date()),
                         ret_pct=round(100 * (r[i] - 1), 1), implied_factor=round(k, 3),
                         nearest_clean=float(CLEAN[np.argmin(np.abs(CLEAN - k) / CLEAN)]),
                         rel_err=round(near, 3),
                         likely_missed_CA=bool(near < 0.04)))
res = pd.DataFrame(rows)
res.to_csv(OUT / "check12_missed_ca.csv", index=False)
print(f"persistent >{60}% single-bar steps in universe-reachable files: {len(res)}")
if len(res):
    ca = res[res.likely_missed_CA]
    print(f"of which match a clean split/bonus ratio within 4% (LIKELY MISSED CORPORATE ACTION): {len(ca)}")
    print(f"distinct files affected: {ca.file.nunique()}")
    print("\n", ca.sort_values("date").to_string(index=False))
    print("\nnon-clean steps (likely genuine crashes / demergers):", len(res) - len(ca))
    print(res[~res.likely_missed_CA].sort_values("date").head(15).to_string(index=False))
