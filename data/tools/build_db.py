#!/usr/bin/env python3
"""Build the legacy/current compatibility DBs in data/db/.

    all_stocks.parquet      every NSE symbol, one validated daily series each
    nifty500_pit.parquet    the same prices filtered to ever-members, plus a
                            membership table (nifty500_membership.parquet)
    nifty500_pit_patched.parquet
                            alias-resolved and canonically CA-patched Nifty view
    indices.parquet         every index + TRI benchmark series, long format

Canonical series rule, per symbol: the PIT package's validated prices win
through 2026-04-24 (they include delisted names and survived independent
validation), spliced with the live Dhan store (equities_csv) afterwards;
symbols without a PIT file use equities_csv alone. A `source` column records
the lineage of every row. Legacy folders are untouched. The survivorship-free
1994-2026 all-market adjusted panel remains the primary research source; these
outputs support live/current-symbol and official-index compatibility workflows.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent
BACKTEST = DATA.parent / "backtest"
sys.path.insert(0, str(BACKTEST))
sys.path.insert(0, str(DATA))

from data_sources import (  # noqa: E402
    apply_canonical_pit_patches,
    apply_official_pit_membership_patches,
    resolve_pit_price_symbol,
)
from ops_safety import atomic_parquet, refresh_lock  # noqa: E402
DB = DATA / "db"
REFRESH_LOCK = DB / ".refresh.lock"
PIT_PRICES = DATA / "pit/pit_nifty500_package/prices/dhan"
PIT_SPLICE_END = pd.Timestamp("2026-04-24")
COLS = ["date", "open", "high", "low", "close", "volume"]


def read_csv_prices(path: Path) -> pd.DataFrame | None:
    try:
        df = pd.read_csv(path)
    except Exception as exc:
        print(f"  SKIP {path.name}: {exc}", file=sys.stderr)
        return None
    df.columns = [c.lower().strip() for c in df.columns]
    if "date" not in df.columns or "close" not in df.columns:
        return None
    for col in COLS[1:]:
        if col not in df.columns:
            df[col] = float("nan")
    out = df[COLS].copy()
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out = out.dropna(subset=["date", "close"]).sort_values("date")
    return out.drop_duplicates(subset="date", keep="last")


def build_symbol(symbol: str) -> pd.DataFrame | None:
    live_path = DATA / "equities_csv" / f"{symbol}.csv"
    pit_path = PIT_PRICES / f"{symbol}.csv"
    live = read_csv_prices(live_path) if live_path.exists() else None
    pit = read_csv_prices(pit_path) if pit_path.exists() else None
    if pit is not None:
        pit_clip = pit[pit["date"] <= PIT_SPLICE_END].assign(source="pit_validated")
        tail = None
        if live is not None:
            tail = live[live["date"] > PIT_SPLICE_END].assign(source="dhan_live")
            # A corporate action after the splice date re-bases Dhan's whole
            # history, leaving the live tail in a different adjustment scale
            # than the validated head (e.g. CUB's post-April bonus). Rescale
            # the tail onto the pit scale using the last overlapping session.
            overlap = pit.merge(live, on="date", suffixes=("_pit", "_live"))
            overlap = overlap[overlap["date"] <= PIT_SPLICE_END]
            if not overlap.empty and not tail.empty:
                last = overlap.iloc[-1]
                if last["close_live"] > 0:
                    ratio = float(last["close_pit"] / last["close_live"])
                    if abs(ratio - 1.0) > 0.005:
                        for col in ("open", "high", "low", "close"):
                            tail[col] = tail[col] * ratio
                        tail["volume"] = tail["volume"] / ratio
                        tail["source"] = "dhan_live_rescaled"
        frame = pd.concat([x for x in (pit_clip, tail) if x is not None], ignore_index=True)
    elif live is not None:
        frame = live.assign(source="dhan_live")
    else:
        return None
    if frame.empty:
        return None
    frame.insert(0, "symbol", symbol)
    return frame


def build_pit_compatibility_layer(
    all_stocks: pd.DataFrame, membership: pd.DataFrame
) -> pd.DataFrame:
    """Alias-resolved, CA-patched official-index compatibility panel.

    The survivorship-free all-market database is the primary research source.
    This narrower panel exists for studies that specifically require historical
    Nifty-500 membership and therefore preserves the membership ticker as the
    external key while sourcing prices through ``download_symbol``.
    """
    grouped = {str(symbol): group for symbol, group in all_stocks.groupby("symbol")}
    frames: list[pd.DataFrame] = []
    for symbol in sorted(membership["symbol"].astype(str).unique()):
        price_symbol = resolve_pit_price_symbol(symbol)
        source = grouped.get(price_symbol)
        if source is None:
            source = grouped.get(symbol)
            price_symbol = symbol
        if source is None:
            continue
        frame = source.drop(columns="symbol").set_index("date").sort_index()
        frame = apply_canonical_pit_patches(
            frame, requested_symbol=symbol, price_symbol=price_symbol
        )
        frame = frame.reset_index()
        frame.insert(0, "symbol", symbol)
        frame["source"] = frame["source"].astype(str) + "|pit_alias_ca_canonical"
        frames.append(frame)
    if not frames:
        raise ValueError("no PIT compatibility symbols resolved to a price lineage")
    return pd.concat(frames, ignore_index=True).sort_values(["symbol", "date"])


def build() -> None:
    DB.mkdir(exist_ok=True)

    symbols = sorted(
        {p.stem for p in (DATA / "equities_csv").glob("*.csv") if not p.name.startswith("_")}
        | {p.stem for p in PIT_PRICES.glob("*.csv") if not p.name.startswith("_")}
    )
    print(f"building all_stocks from {len(symbols)} symbols…")
    frames = []
    for i, symbol in enumerate(symbols, 1):
        frame = build_symbol(symbol)
        if frame is not None:
            frames.append(frame)
        if i % 500 == 0:
            print(f"  {i}/{len(symbols)}")
    all_stocks = pd.concat(frames, ignore_index=True)
    atomic_parquet(all_stocks, DB / "all_stocks.parquet", index=False)
    print(f"all_stocks.parquet: {len(all_stocks):,} rows, "
          f"{all_stocks['symbol'].nunique()} symbols, "
          f"{all_stocks['date'].min().date()} → {all_stocks['date'].max().date()}")

    membership = apply_official_pit_membership_patches(
        pd.read_csv(
            DATA / "pit/pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv"
        )
    )
    atomic_parquet(membership, DB / "nifty500_membership.parquet", index=False)
    ever = set(membership["symbol"])
    n500 = all_stocks[all_stocks["symbol"].isin(ever)]
    atomic_parquet(n500, DB / "nifty500_pit.parquet", index=False)
    print(f"nifty500_pit.parquet: {len(n500):,} rows, {n500['symbol'].nunique()} ever-members "
          f"(+ nifty500_membership.parquet, {len(membership)} intervals)")
    canonical_n500 = build_pit_compatibility_layer(all_stocks, membership)
    atomic_parquet(canonical_n500, DB / "nifty500_pit_patched.parquet", index=False)
    print(
        f"nifty500_pit_patched.parquet: {len(canonical_n500):,} rows, "
        f"{canonical_n500['symbol'].nunique()} alias-resolved CA-patched symbols"
    )

    # Build the benchmark/asset DB through its dedicated atomic builder.  It
    # overlays maintained official extensions on the frozen PIT evidence and
    # validates uniqueness/price sanity before publication.
    from build_indices_db import build as build_indices  # noqa: E402

    build_indices()
    print("done — canonical layer at data/db/")


def main() -> None:
    with refresh_lock(REFRESH_LOCK):
        build()


if __name__ == "__main__":
    main()
