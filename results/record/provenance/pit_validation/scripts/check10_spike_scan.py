"""Cache-wide scan for mixed-scale contamination: a big move immediately reversed
(price teleports to another scale for 1-2 bars, then returns)."""
from pathlib import Path
import pandas as pd, numpy as np

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
PRICES = REPO / "data/pit/pit_nifty500_package/prices/dhan"
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")

iv = pd.read_csv(REF / "nifty500_membership_intervals.csv", parse_dates=["entry_date", "exit_date"])
symref = pd.read_csv(REF / "pit_symbol_reference.csv")
DL = symref.dropna(subset=["download_symbol"]).set_index("symbol")["download_symbol"].to_dict()
# every file that any membership interval can resolve to
targets = set()
for r in iv.itertuples(index=False):
    targets.add(DL.get(r.symbol, r.symbol)); targets.add(r.symbol)

rows = []
for f in sorted(PRICES.glob("*.csv")):
    try:
        df = pd.read_csv(f)
    except Exception:
        continue
    if "close" not in df.columns or len(df) < 5:
        continue
    d = pd.to_datetime(df["date"], errors="coerce", format="mixed")
    c = pd.to_numeric(df["close"], errors="coerce")
    ok = d.notna() & c.notna() & (c > 0)
    d, c = d[ok].reset_index(drop=True), c[ok].reset_index(drop=True)
    if len(c) < 5:
        continue
    lr = np.log(c).diff()
    # round-trip spike: big move reversed next bar, net ~flat over the two bars
    a, b = lr.shift(-1), lr
    spike = (b.abs() > 0.25) & (a.abs() > 0.25) & (np.sign(a) != np.sign(b)) & ((a + b).abs() < 0.12)
    n_spike = int(spike.sum())
    big = int((lr.abs() > 0.45).sum())
    if n_spike or big:
        idx = spike[spike].index
        rows.append(dict(file=f.name, in_universe=f.stem in targets, rows=len(c),
                         first=d.iloc[0].date(), last=d.iloc[-1].date(),
                         roundtrip_spikes=n_spike, moves_gt45pct=big,
                         max_abs_move_pct=round(100 * (np.exp(lr.abs().max()) - 1), 1),
                         spike_dates=",".join(str(d.iloc[i].date()) for i in idx[:6])))
res = pd.DataFrame(rows)
res.to_csv(OUT / "check10_spike_scan.csv", index=False)
tot_files = len(list(PRICES.glob("*.csv")))
print(f"price files scanned: {tot_files}")
print(f"files with >=1 round-trip spike: {(res.roundtrip_spikes>0).sum()}")
print(f"  of which reachable from the PIT universe: {((res.roundtrip_spikes>0)&res.in_universe).sum()}")
print(f"files with >=1 move >45%: {(res.moves_gt45pct>0).sum()}")
print(f"total round-trip spike events: {res.roundtrip_spikes.sum()}")
print("\ntop 25 contaminated files by spike count:")
print(res.nlargest(25, "roundtrip_spikes")[["file", "in_universe", "rows", "roundtrip_spikes",
                                            "moves_gt45pct", "max_abs_move_pct", "spike_dates"]].to_string(index=False))
sev = res[res.roundtrip_spikes >= 3]
print(f"\nfiles with >=3 spikes: {len(sev)} -> {sorted(sev.file.str.replace('.csv','',regex=False))}")
