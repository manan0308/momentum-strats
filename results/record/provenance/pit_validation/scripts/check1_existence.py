"""Check 1: every PIT member on a sampled date must trade in that date's raw NSE bhavcopy."""
from pathlib import Path
import pandas as pd

REPO = Path("/Users/mananagarwal/Desktop/consolidated momentum")
REF = REPO / "data/pit/pit_nifty500_package/universe/reference"
LOCAL_BHAV = Path("/Users/mananagarwal/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/cache/ssr_maverick_bhavcopies")
DL_BHAV = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/bhav")
OUT = Path("/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/pit_check/out")
OUT.mkdir(exist_ok=True)

INTERVALS = pd.read_csv(REF / "nifty500_membership_intervals.csv", parse_dates=["entry_date", "exit_date"])
SYMREF = pd.read_csv(REF / "pit_symbol_reference.csv")
ISIN_TO_SYMS = SYMREF.dropna(subset=["isin"]).groupby("isin")["symbol"].apply(set).to_dict()


def members_on(date: pd.Timestamp) -> pd.DataFrame:
    """exit_date is exclusive: the symbol is no longer a member on exit_date."""
    m = (INTERVALS.entry_date <= date) & (INTERVALS.exit_date.isna() | (INTERVALS.exit_date > date))
    return INTERVALS.loc[m, ["symbol", "isin"]]


def load_old(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame({"symbol": df.SYMBOL.str.strip(), "series": df.SERIES.str.strip(),
                         "isin_code": df.ISIN.astype(str).str.strip()})


def load_new(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame({"symbol": df.SYMBOL.str.strip(), "series": df.SERIES.str.strip(), "isin_code": None})


def bhav_for(date_str: str):
    d = pd.Timestamp(date_str)
    old = DL_BHAV / f"cm{d.strftime('%d%b%Y').upper()}bhav.csv"
    if old.exists():
        return load_old(old), "old(archive,ISIN)"
    # local cache names files YYYYMMDD; NSE archive names them DDMMYYYY
    for base, fmt in ((LOCAL_BHAV, "%Y%m%d"), (DL_BHAV, "%d%m%Y")):
        new = base / f"sec_bhavdata_full_{d.strftime(fmt)}.csv"
        if new.exists():
            return load_new(new), ("local(sec_bhavdata)" if base is LOCAL_BHAV else "dl(sec_bhavdata)")
    return None, None


DATES = ["2014-06-30", "2014-12-31", "2015-06-30", "2015-12-31", "2016-06-30", "2017-01-02",
         "2017-06-30", "2018-06-29", "2018-10-04", "2019-02-01", "2019-06-28", "2020-03-31",
         "2020-06-30", "2021-06-30", "2022-06-30", "2022-10-09", "2022-12-30", "2023-06-30",
         "2024-01-02", "2024-02-07", "2024-06-28", "2025-06-19", "2025-10-09", "2026-01-22",
         "2026-04-16", "2026-04-23"]

rows, misses = [], []
for ds in DATES:
    bh, src = bhav_for(ds)
    if bh is None:
        rows.append(dict(date=ds, source="MISSING")); continue
    d = pd.Timestamp(ds)
    mem = members_on(d)
    tradable = bh[bh.series.isin(["EQ", "BE", "BZ", "SM", "ST"])]
    sym_set = set(tradable.symbol)
    isin_set = set(tradable.isin_code.dropna()) if tradable.isin_code.notna().any() else set()
    isin_to_bhavsym = {}
    if isin_set:
        isin_to_bhavsym = tradable.dropna(subset=["isin_code"]).set_index("isin_code").symbol.to_dict()

    direct = alias = isin_m = 0
    for sym, isin in mem.itertuples(index=False):
        if sym in sym_set:
            direct += 1; continue
        if isin_to_bhavsym and isin in isin_to_bhavsym:
            isin_m += 1
            misses.append(dict(date=ds, symbol=sym, isin=isin, kind="isin_match",
                               bhav_symbol=isin_to_bhavsym[isin])); continue
        # try alias symbols sharing the same ISIN in the package's own symbol reference
        alias_hit = next((a for a in ISIN_TO_SYMS.get(isin, set()) if a in sym_set), None)
        if alias_hit:
            alias += 1
            misses.append(dict(date=ds, symbol=sym, isin=isin, kind="alias_match", bhav_symbol=alias_hit)); continue
        present_other_series = sym in set(bh.symbol)
        misses.append(dict(date=ds, symbol=sym, isin=isin,
                           kind="other_series" if present_other_series else "absent", bhav_symbol=""))
    n = len(mem)
    absent = sum(1 for m in misses if m["date"] == ds and m["kind"] in ("absent", "other_series"))
    rows.append(dict(date=ds, source=src, bhav_rows=len(bh), members=n, direct=direct,
                     isin_match=isin_m, alias_match=alias, unmatched=absent,
                     match_pct=round(100 * (n - absent) / n, 2)))

summary = pd.DataFrame(rows)
detail = pd.DataFrame(misses)
summary.to_csv(OUT / "check1_summary.csv", index=False)
detail.to_csv(OUT / "check1_detail.csv", index=False)
print(summary.to_string(index=False))
print("\nUnmatched by symbol (absent/other_series):")
if len(detail):
    bad = detail[detail.kind.isin(["absent", "other_series"])]
    print(bad.groupby(["symbol", "kind"]).date.agg(["count", "min", "max"]).sort_values("count", ascending=False).head(40).to_string())
    print("\nrename/ISIN matches sample:")
    print(detail[detail.kind.isin(["isin_match", "alias_match"])].head(25).to_string(index=False))
