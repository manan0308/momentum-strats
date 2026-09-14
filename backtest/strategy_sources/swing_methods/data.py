"""Universe loaders for the swing-strategy benchmark.

Every loader returns a dict of daily panels (rows = dates, cols = symbols,
float32): open/high/low/close/volume, plus:
  "member"  bool panel — entry eligibility (point-in-time where the dataset
            supports it, else all-True with the bias documented)
  "label"   dataset name for reports

Universes:
  n500full  dhan_nifty500 (union of all PIT Nifty-500 members incl. delisted,
            CA-adjusted, 2000..now). No membership gating -> mild inclusion
            bias but no survivorship at the price level.
  pit       same prices, entries gated by nifty500_membership_intervals.csv
            (true point-in-time Nifty 500, valid 2014+). Symbols missing from
            dhan_nifty500 fall back to the pit-package price cache.
  allnse    dhan_all_nse (2,735 currently-listed NSE names) — SURVIVORSHIP
            BIASED at the tails; use with a liquidity gate.
  n100/mid150/small250/micro250
            union of NSE constituent snapshots for that index — survivorship
            biased (current membership known in hindsight); prices from
            dhan_all_nse with dhan_nifty500 fallback.

Benchmarks: NIFTY500_PRICE index and the sector index CSVs, as single
instruments. All data is local — nothing external is fetched.
"""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE_DIR = Path(__file__).resolve().parent / "_cache"
CACHE_DIR.mkdir(exist_ok=True)

SNAP_DIRS = {
    "n100": "nifty100", "mid150": "midcap150",
    "small250": "smallcap250", "micro250": "microcap250",
}
FIELDS = ("open", "high", "low", "close", "volume")
MIN_ROWS = 260


def _read_csv(path: Path) -> pd.DataFrame | None:
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = df[df["close"] > 0]
    return df if len(df) >= MIN_ROWS else None


def _build(sym_paths: dict[str, Path]) -> dict:
    cols: dict[str, dict[str, pd.Series]] = {f: {} for f in FIELDS}
    for sym, path in sorted(sym_paths.items()):
        df = _read_csv(path)
        if df is None:
            continue
        for f in FIELDS:
            cols[f][sym] = df[f].astype(np.float32)
    panels = {f: pd.DataFrame(cols[f]).sort_index() for f in FIELDS}
    return panels


def _cached(name: str, builder, refresh: bool):
    p = CACHE_DIR / f"{name}.pkl"
    if p.exists() and not refresh:
        with open(p, "rb") as f:
            return pickle.load(f)
    out = builder()
    with open(p, "wb") as f:
        pickle.dump(out, f)
    return out


def _paths_for(dirname: str) -> dict[str, Path]:
    # glob() on a missing directory returns nothing, which used to hand the caller an
    # empty panel and a silently meaningless backtest. `dhan_nifty500` in particular was
    # retired on 2026-08-02 (see data/README.md); rebuild it with
    # `python3 data/tools/export_columbia_layout.py` if you need to run these loaders.
    root = DATA / dirname
    if not root.is_dir():
        raise FileNotFoundError(f"price store not found: {root}")
    return {p.stem: p for p in root.glob("*.csv")
            if not p.stem.startswith("_")}


def load_n500full(refresh: bool = False) -> dict:
    def build():
        panels = _build(_paths_for("dhan_nifty500"))
        panels["member"] = panels["close"].notna()
        panels["label"] = "n500full"
        return panels
    return _cached("n500full", build, refresh)


def _membership_panel(intervals: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """Return entry eligibility using half-open ``[entry_date, exit_date)`` spans.

    Index changes are effective on ``exit_date``: the outgoing constituent is
    already ineligible while an incoming constituent whose ``entry_date`` is
    that session is eligible.  Keeping the boundary rule here prevents the
    legacy swing loader from briefly holding 501+ eligible names at rebalance
    seams.
    """
    member = pd.DataFrame(False, index=close.index, columns=close.columns)
    for row in intervals.itertuples():
        if row.symbol not in member.columns:
            continue
        eligible = member.index >= row.entry_date
        if pd.notna(row.exit_date):
            eligible &= member.index < row.exit_date
        member.loc[eligible, row.symbol] = True
    return member & close.notna()


def load_pit(refresh: bool = False) -> dict:
    def build():
        paths = _paths_for("dhan_nifty500")
        pit_prices = DATA / "pit_nifty500_package/prices/dhan"
        iv = pd.read_csv(DATA / "pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv",
                         parse_dates=["entry_date", "exit_date"])
        for sym in iv["symbol"].unique():
            if sym not in paths and (pit_prices / f"{sym}.csv").exists():
                paths[sym] = pit_prices / f"{sym}.csv"
        panels = _build(paths)
        panels["member"] = _membership_panel(iv, panels["close"])
        panels["label"] = "pit"
        return panels
    return _cached("pit", build, refresh)


def load_allnse(refresh: bool = False) -> dict:
    def build():
        panels = _build(_paths_for("dhan_all_nse"))
        # sanity gate: trailing 126d median daily traded value >= ₹2cr
        value = (panels["close"] * panels["volume"]).rolling(126, min_periods=126).median()
        panels["member"] = panels["close"].notna() & (value >= 2e7)
        panels["label"] = "allnse"
        return panels
    return _cached("allnse", build, refresh)


def load_index_universe(key: str, refresh: bool = False) -> dict:
    """key in n100/mid150/small250/micro250 — union of snapshot members."""
    def build():
        snap_dir = DATA / "nse_constituent_snapshots" / SNAP_DIRS[key]
        syms: set[str] = set()
        for f in snap_dir.glob("*.csv"):
            df = pd.read_csv(f)
            col = "Symbol" if "Symbol" in df.columns else "symbol"
            syms |= set(df[col].astype(str))
        all_nse = _paths_for("dhan_all_nse")
        n500 = _paths_for("dhan_nifty500")
        paths = {s: (all_nse.get(s) or n500.get(s)) for s in syms}
        paths = {s: p for s, p in paths.items() if p is not None}
        panels = _build(paths)
        panels["member"] = panels["close"].notna()
        panels["label"] = key
        return panels
    return _cached(f"iu_{key}", build, refresh)


def load_universe(name: str, refresh: bool = False) -> dict:
    if name == "n500full":
        return load_n500full(refresh)
    if name == "pit":
        return load_pit(refresh)
    if name == "allnse":
        return load_allnse(refresh)
    if name in SNAP_DIRS:
        return load_index_universe(name, refresh)
    raise ValueError(name)


def load_benchmark_instruments() -> dict[str, pd.DataFrame]:
    """NIFTY500 price index + sector indices as single instruments."""
    bdir = DATA / "pit_nifty500_package/benchmarks"
    out = {}
    for p in sorted(bdir.glob("*.csv")):
        if "close" not in pd.read_csv(p, nrows=0).columns or \
                len(pd.read_csv(p, nrows=1).columns) < 6:
            continue  # TRI files are close-only — skip
        df = _read_csv(p)
        if df is not None:
            out[p.stem] = df
    return out


def nifty500_index() -> pd.Series:
    df = pd.read_csv(DATA / "pit_nifty500_package/benchmarks/NIFTY500_PRICE.csv",
                     parse_dates=["date"]).set_index("date").sort_index()
    return df["close"]


def sector_map() -> pd.Series:
    """symbol -> sector. PIT-package map first, snapshot Industry fallback."""
    sm = pd.read_csv(DATA / "pit_nifty500_package/universe/reference/sector_map.csv")
    base = sm.set_index("symbol")["sector"]
    extra = {}
    snap_root = DATA / "nse_constituent_snapshots"
    for sub in SNAP_DIRS.values():
        for f in (snap_root / sub).glob("*.csv"):
            df = pd.read_csv(f)
            if "Symbol" in df.columns and "Industry" in df.columns:
                for s, ind in zip(df["Symbol"], df["Industry"]):
                    extra.setdefault(str(s), str(ind))
    fallback = pd.Series(extra)
    return base.combine_first(fallback)


def ew_index(panels: dict) -> pd.Series:
    """Equal-weight universe buy-hold index (daily), for benchmarks."""
    rets = panels["close"].pct_change(fill_method=None)
    return 100.0 * (1.0 + rets.mean(axis=1).fillna(0.0)).cumprod()
