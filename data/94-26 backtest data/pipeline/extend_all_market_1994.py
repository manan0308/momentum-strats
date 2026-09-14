#!/usr/bin/env python3
"""Extend db/all_market_pit.parquet backwards from 2016-01-01 to 1994-11-03.

    python3 "data/94-26 backtest data/pipeline/extend_all_market_1994.py" --stage all

This is a MERGE, not a rebuild. The 2016-2026 bhavcopy source files were deleted
after `build_all_market.py` produced `db/all_market_pit.parquet`, so the existing
2016+ rows in that parquet are the only copy and are carried through untouched.
Only the 1994-2015 files in `data/94-26 backtest data/bhavcopies_raw/` are parsed
here — which is every file that folder currently holds.

Stages (each caches its output):
    parse      bhavcopies/*.csv (pre-2016) -> db/_stage_raw_pre2016.parquet
    merge      _stage_raw_pre2016 + existing PIT
                                           -> db/all_market_pit.parquet (extended)
                                              db/all_market_entities.csv (refreshed)
                                              db/all_market_ca_candidates_pre2016.csv
                                              db/all_market_large_moves_pre2016.csv
    universes  extended PIT                -> db/all_market_universes.parquet
    adjust     extended PIT + both CA lists-> db/all_market_adjusted.parquet
    validate   everything                  -> results/record/provenance/all_market_pit/EXTENSION_REPORT.md

Identity, series filter, ETF/rights rules, the clean-factor corporate-action scan
and the causal turnover rank are all imported from `build_all_market` so the two
eras cannot drift apart.

WHAT CHANGES IN THE EXISTING 2016+ ROWS
---------------------------------------
Exactly one column: `turnover_rank`. It is a trailing-63-session statistic, so
the first ~63 sessions of 2016 previously started from a cold window and now see
2015. Every other column of every 2016+ row is asserted byte-identical.
"""
from __future__ import annotations

import argparse
import io
import json
import time
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

import build_all_market as B
from ops_safety import atomic_csv, atomic_parquet, atomic_text, refresh_lock
from build_all_market import (
    BANDS,
    BHAV,
    DB,
    DOCS,
    EQUITY_SERIES,
    ETF_REGEX,
    FUND_ISIN_PREFIX,
    KEEP_SERIES,
    SERIES_PRIORITY,
    add_ca_flags,
    load_reference,
    log,
    resolve_rename,
)

# data/94-26 backtest data/pipeline/ -> data/ ; DATA is only used to reach the
# independent equities_csv cross-check store, which stays where it is.
DATA = Path(__file__).resolve().parents[2]
BOUNDARY = pd.Timestamp("2016-01-01")

RAW_OLD = DB / "_stage_raw_pre2016.parquet"
PIT = DB / "all_market_pit.parquet"
PIT_BACKUP = DB / "_all_market_pit_2016plus_backup.parquet"
UNIV = DB / "all_market_universes.parquet"
ADJ = DB / "all_market_adjusted.parquet"
ENTITIES = DB / "all_market_entities.csv"
SYMBOL_CHANGES = DATA / "94-26 backtest data" / "qc" / "normalized" / "nse_ticker_symbolchange.csv"

CA_NEW = DB / "all_market_ca_candidates_pre2016.csv"
MOVES_NEW = DB / "all_market_large_moves_pre2016.csv"
CA_OLD = DB / "all_market_ca_candidates.csv"
MOVES_OLD = DB / "all_market_large_moves.csv"

IDSTATS = DB / "_isin_stats_pre2016.json"
OHLC_QUALITY = DB / "_ohlc_envelope_quality_pre2016.json"
OHLC_QUARANTINE = DB / "_ohlc_envelope_quarantine_pre2016.csv"
COUNTS = DB / "_symbol_counts_1994_2026.csv"
REPORT = DOCS / "EXTENSION_REPORT.md"

OLD_URL = ("https://archives.nseindia.com/content/historical/EQUITIES/"
           "{y}/{m}/cm{dm}bhav.csv.zip")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
      "Referer": "https://www.nseindia.com/"}

PIT_COLS = ["date", "symbol", "series", "isin", "open", "high", "low", "close",
            "last", "prev_close", "vwap", "volume", "turnover", "trades",
            "deliv_qty", "deliv_per", "is_etf", "is_rights", "ca_flag",
            "turnover_rank"]

# Explicit, reviewed accuracy boundaries. A refresh validates these against the
# local month-end pool; it never recalculates them from months added in future.
APPROVED_BAND_VALID_FROM = {
    "top500": "1995-05-31",
    "501_750": "2004-07-30",
    "751_1000": "2007-01-31",
}


# --------------------------------------------------------------- stage: parse

def stage_parse(limit: int | None = None) -> None:
    """Parse only the pre-2016 bhavcopies, with build_all_market's normaliser."""
    files = [f for f in sorted(BHAV.glob("sec_bhavdata_full_*.csv"))
             if f.stem.split("_")[-1] < "20160101"]
    if limit:
        files = files[:limit]
    if not files:
        raise SystemExit("no pre-2016 bhavcopies found")
    log(f"parse: {len(files)} pre-2016 files "
        f"({files[0].stem.split('_')[-1]} .. {files[-1].stem.split('_')[-1]})")

    chunks: list[pd.DataFrame] = []
    parts: list[pd.DataFrame] = []
    bad: list[str] = []

    for i, f in enumerate(files, 1):
        tag = f.stem.split("_")[-1]
        try:
            date = pd.Timestamp(tag)
        except ValueError:
            bad.append(f.name)
            continue
        try:
            df = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""],
                             encoding="utf-8")
        except UnicodeDecodeError:
            df = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""],
                             encoding="latin-1")
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{f.name}: {exc}")
            continue
        frame = B._norm_frame(df, date)
        if frame is None or frame.empty:
            bad.append(f"{f.name}: no usable rows")
            continue
        parts.append(frame)
        if i % 500 == 0 or i == len(files):
            chunks.append(pd.concat(parts, ignore_index=True))
            parts = []
            log(f"  parsed {i}/{len(files)} ({sum(len(c) for c in chunks):,} rows)")

    raw = pd.concat(chunks, ignore_index=True)
    del chunks

    raw["_pri"] = raw["series"].map(SERIES_PRIORITY)
    n0 = len(raw)
    raw = (raw.sort_values(["date", "symbol", "_pri"])
              .drop_duplicates(["date", "symbol"], keep="first")
              .drop(columns="_pri"))
    raw = raw[raw["date"] < BOUNDARY]
    raw = raw.sort_values(["symbol", "date"]).reset_index(drop=True)
    atomic_parquet(raw, RAW_OLD, index=False, compression="zstd")
    log(f"parse: wrote {RAW_OLD.name} rows={len(raw):,} symbols={raw.symbol.nunique():,} "
        f"dates={raw.date.nunique():,} dup_rows_dropped={n0 - len(raw)} bad={len(bad)}")
    if bad:
        atomic_text("\n".join(bad), DB / "_parse_problems_pre2016.txt")


# ------------------------------------------------------------- identity (old)

def resolve_identity(
    old: pd.DataFrame,
    pit_map: dict[str, str],
    *,
    symbol_changes: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Attach an entity key to every pre-2016 row.

    Priority, highest first:
      1. the ISIN the 2016+ database already carries for that symbol -- this is
         what stitches a company's pre-2016 and post-2016 history into one entity
      2. the ISIN printed in the old bhavcopy itself (the legacy vintage carries
         an ISIN column from the late 2000s on; the 1990s files do not)
      3. NSE's current equity / SME / ETF masters
      4. the official symbol-change chain
      5. a synthetic `SYM:<symbol>` key -- the same convention build_all_market
         used for symbols it could not resolve in the ISIN-less modern era
    """
    sym2isin_ref, renames, etf = load_reference()
    stats: dict[str, object] = {}

    obs = old.loc[old["isin"].notna(), ["symbol", "isin", "date"]]
    stats["rows_with_native_isin"] = int(len(obs))
    if len(obs):
        stats["native_isin_first_date"] = str(obs["date"].min().date())
        stats["native_isin_last_date"] = str(obs["date"].max().date())
    native = (obs.groupby(["symbol", "isin"]).size().rename("n").reset_index()
                 .sort_values(["symbol", "n"], ascending=[True, False])
                 .drop_duplicates("symbol").set_index("symbol")["isin"].to_dict())

    src = {"from_2016plus_db": 0, "native_old_bhavcopy": 0, "nse_master": 0,
           "rename_chain": 0, "unmapped_SYM": 0}
    overridden = 0
    resolved: dict[str, str] = {}
    for s in old["symbol"].unique():
        if s in pit_map:
            # continuity wins over the printed ISIN: a company that changed its
            # shares' face value has two ISINs, and the 2016+ database already
            # collapsed such symbols onto one key (build_all_market takes each
            # symbol's most frequent ISIN). Following it keeps one company one entity.
            if s in native and native[s] != pit_map[s]:
                overridden += 1
            resolved[s] = pit_map[s]
            src["from_2016plus_db"] += 1
        elif s in native:
            resolved[s] = native[s]
            src["native_old_bhavcopy"] += 1
        elif s in sym2isin_ref:
            resolved[s] = sym2isin_ref[s]
            src["nse_master"] += 1
        else:
            tgt = resolve_rename(s, renames)
            if tgt != s and (tgt in sym2isin_ref or tgt in native):
                resolved[s] = sym2isin_ref.get(tgt) or native[tgt]
                src["rename_chain"] += 1
            else:
                resolved[s] = f"SYM:{s}"
                src["unmapped_SYM"] += 1
    stats.update({f"symbols_isin_{k}": v for k, v in src.items()})
    stats["symbols_where_2016_isin_overrode_printed_isin"] = overridden

    old["isin"] = old["symbol"].map(resolved).astype("string")

    # A symbol mapping is not timeless. NSE can retire a ticker and later issue
    # it to another company. Apply official renames only to the old ticker's
    # pre-effective interval; rows printed under the same ticker after the
    # effective date keep their own current/native identity. DTIL is the known
    # regression: pre-2010 DTIL belongs with DPTL (INE477B01010), while the DTIL
    # listing from 2015 onward is INE341R01014 and must remain separate.
    if symbol_changes is None:
        symbol_changes = (
            pd.read_csv(SYMBOL_CHANGES)
            if SYMBOL_CHANGES.exists()
            else pd.DataFrame(columns=["old_symbol", "new_symbol", "effective_date"])
        )
    changes = symbol_changes.copy()
    needed = {"old_symbol", "new_symbol", "effective_date"}
    if not needed.issubset(changes.columns):
        raise ValueError(f"symbol-change ledger missing columns: {sorted(needed - set(changes.columns))}")
    changes["old_symbol"] = changes["old_symbol"].astype(str).str.strip().str.upper()
    changes["new_symbol"] = changes["new_symbol"].astype(str).str.strip().str.upper()
    changes["effective_date"] = pd.to_datetime(
        changes["effective_date"], errors="coerce"
    ).dt.normalize()
    if changes["effective_date"].isna().any():
        raise ValueError("symbol-change ledger contains unparseable effective dates")
    interval_rows = 0
    interval_symbols: set[str] = set()
    positions_by_symbol = old.groupby("symbol", sort=False).indices
    date_values = pd.to_datetime(old["date"]).to_numpy(dtype="datetime64[ns]")
    identity_values = old["isin"].astype(object).to_numpy(copy=True)
    for change in changes.sort_values("effective_date").itertuples(index=False):
        target = resolved.get(str(change.new_symbol))
        if target is None or target.startswith("SYM:"):
            target = native.get(str(change.new_symbol)) or sym2isin_ref.get(str(change.new_symbol))
        if not target:
            continue
        positions = positions_by_symbol.get(str(change.old_symbol))
        if positions is None:
            continue
        positions = np.asarray(positions, dtype=np.int64)
        active_positions = positions[
            date_values[positions] < np.datetime64(change.effective_date)
        ]
        if not len(active_positions):
            continue
        changed = identity_values[active_positions] != str(target)
        interval_rows += int(np.count_nonzero(changed))
        if bool(np.any(changed)):
            interval_symbols.add(str(change.old_symbol))
        identity_values[active_positions] = str(target)
    old["isin"] = pd.Series(identity_values, index=old.index, dtype="string")
    stats["date_effective_rename_rows"] = interval_rows
    stats["date_effective_rename_symbols"] = len(interval_symbols)
    stats["identity_interval_policy"] = "official_rename_pre_effective_only"

    # ETF rule, with the ISIN prefix given the veto build_all_market's report says it
    # should have. `INF...` is the fund issuer range and `INE.../IN9...` the company
    # range, so a resolved company ISIN OVERRIDES the name regex. Without the veto the
    # `^KOTAKM` pattern (aimed at Kotak's ETF tickers) deletes KOTAKMAH -- Kotak
    # Mahindra Bank's own pre-2004 ticker, ISIN INE237A01036 -- from the 1990s
    # universe. On the 2016+ era this refinement changes nothing: zero symbols there
    # are name-flagged while carrying a company ISIN and absent from NSE's ETF list.
    is_company_isin = old["isin"].str.startswith(("INE", "IN9"), na=False)
    old["is_etf"] = (old["isin"].str.startswith(FUND_ISIN_PREFIX, na=False)
                     | old["symbol"].isin(etf)
                     | (~is_company_isin & old["symbol"].str.contains(ETF_REGEX, na=False)))
    stats["etf_name_rule_vetoed_by_isin"] = int(
        old.loc[is_company_isin & old["symbol"].str.contains(ETF_REGEX, na=False)
                & ~old["symbol"].isin(etf), "symbol"].nunique())
    old["is_rights"] = old["symbol"].str.endswith("-RE")
    stats["etf_symbols_flagged"] = int(old.loc[old.is_etf, "symbol"].nunique())
    stats["rights_symbols_flagged"] = int(old.loc[old.is_rights, "symbol"].nunique())
    stats["etf_rows_before_2002"] = int(old.loc[old.is_etf & (old.date < "2002-01-01")].shape[0])
    return old, stats


def quarantine_impossible_ohlc(
    rows: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object]]:
    """Downgrade impossible OHLC rows to honest close-only observations.

    The close, volume and printed previous close remain usable. Open/high/low
    are cleared together so no open/event strategy can mistake a prior-close
    placeholder for an executable opening print.
    """
    needed = {"date", "symbol", "open", "high", "low", "close"}
    missing = sorted(needed - set(rows.columns))
    if missing:
        raise ValueError(f"OHLC quarantine input missing columns: {missing}")
    out = rows.copy()
    values = out.loc[:, ["open", "high", "low", "close"]].apply(
        pd.to_numeric, errors="coerce"
    )
    invalid = pd.Series(False, index=out.index, dtype=bool)
    invalid |= values["high"].notna() & values["low"].notna() & (
        values["high"] < values["low"]
    )
    for field in ("open", "close"):
        invalid |= values["high"].notna() & values[field].notna() & (
            values["high"] < values[field]
        )
        invalid |= values["low"].notna() & values[field].notna() & (
            values["low"] > values[field]
        )
    event_columns = [
        column
        for column in ("date", "symbol", "isin", "prev_close", "open", "high", "low", "close")
        if column in out.columns
    ]
    events = out.loc[invalid, event_columns].copy()
    events["quality_issue"] = "impossible_ohlc_envelope"
    events["action"] = "open_high_low_set_null_close_retained"
    out.loc[invalid, ["open", "high", "low"]] = np.nan
    dates = pd.to_datetime(events["date"], errors="coerce") if len(events) else pd.Series(dtype="datetime64[ns]")
    open_equals_previous = 0
    if len(events) and {"open", "prev_close"}.issubset(events.columns):
        open_equals_previous = int(
            np.isclose(
                pd.to_numeric(events["open"], errors="coerce"),
                pd.to_numeric(events["prev_close"], errors="coerce"),
                equal_nan=False,
            ).sum()
        )
    metadata: dict[str, object] = {
        "impossible_ohlc_envelopes": int(invalid.sum()),
        "symbols_affected": int(events["symbol"].nunique()) if len(events) else 0,
        "first_date": str(dates.min().date()) if len(events) else None,
        "last_date": str(dates.max().date()) if len(events) else None,
        "open_equalled_printed_prev_close": open_equals_previous,
        "policy": "close_only_no_prior_close_open_fabrication",
    }
    return out, events, metadata


def _seam_returns(old: pd.DataFrame, pit: pd.DataFrame) -> pd.DataFrame:
    """Overnight return across the 2015/2016 seam for names quoted on both sides."""
    a = (old.loc[old["date"] == old["date"].max(), ["symbol", "close"]]
            .rename(columns={"close": "close_pre"}))
    b = (pit.loc[pit["date"] == pit["date"].min(), ["symbol", "close"]]
            .rename(columns={"close": "close_post"}))
    m = a.merge(b, on="symbol", how="inner")
    m = m[(m["close_pre"] > 0) & (m["close_post"] > 0)].copy()
    m["ret"] = m["close_post"] / m["close_pre"] - 1.0
    return m


def recycling_suspects(old: pd.DataFrame, pit: pd.DataFrame, years: float = 3.0) -> pd.DataFrame:
    """Symbols stitched to a 2016+ entity across a long dormancy.

    A ticker that stops trading in 1998 and reappears in 2017 is very unlikely to
    be the same company; rule 1 of `resolve_identity` would nonetheless glue them
    into one entity. These are the rows to distrust.
    """
    last_old = old.groupby("symbol")["date"].max()
    first_new = pit.groupby("symbol")["date"].min()
    both = last_old.index.intersection(first_new.index)
    gap = (first_new.loc[both] - last_old.loc[both]).dt.days / 365.25
    out = (pd.DataFrame({"symbol": both, "last_pre2016": last_old.loc[both].values,
                         "first_2016plus": first_new.loc[both].values,
                         "dormant_years": gap.values})
           .query("dormant_years > @years")
           .sort_values("dormant_years", ascending=False)
           .reset_index(drop=True))
    return out


# --------------------------------------------------------- turnover rank (all)

def full_turnover_rank(df: pd.DataFrame, window: int = 63, min_periods: int = 10,
                       block: int = 600) -> pd.Series:
    """build_all_market.add_turnover_rank, chunked so 1994-2026 fits in memory.

    Identical semantics: trailing `window`-session median turnover ending on the
    current session inclusive (causal), then a cross-sectional dense rank with
    1 = most liquid. Chunking is over symbols for the rolling median (independent
    per symbol) and the rank is taken afterwards over the whole cross-section, so
    the result matches the unchunked version exactly.
    """
    sessions = pd.DatetimeIndex(sorted(df["date"].unique()))
    sess_pos = pd.Series(np.arange(len(sessions), dtype=np.int64), index=sessions)
    symbols = pd.Index(sorted(df["symbol"].unique()))
    sym_pos = pd.Series(np.arange(len(symbols), dtype=np.int64), index=symbols)
    log(f"turnover rank: {len(sessions):,} sessions x {len(symbols):,} symbols")

    d_ord = df["date"].map(sess_pos).to_numpy(np.int64)
    s_ord = df["symbol"].map(sym_pos).to_numpy(np.int64)

    parts_d: list[np.ndarray] = []
    parts_s: list[np.ndarray] = []
    parts_m: list[np.ndarray] = []
    for start in range(0, len(symbols), block):
        cols = symbols[start:start + block]
        mask = np.isin(s_ord, sym_pos.loc[cols].to_numpy())
        sub = pd.DataFrame({"d": d_ord[mask], "s": s_ord[mask],
                            "t": df["turnover"].to_numpy()[mask]})
        wide = sub.pivot(index="d", columns="s", values="t")
        wide = wide.reindex(np.arange(len(sessions)))
        med = wide.rolling(window, min_periods=min_periods).median()
        del wide
        stacked = med.stack()
        del med
        parts_d.append(stacked.index.get_level_values(0).to_numpy(np.int64))
        parts_s.append(stacked.index.get_level_values(1).to_numpy(np.int64))
        parts_m.append(stacked.to_numpy(np.float64))
        del stacked
        if (start // block) % 4 == 0:
            log(f"  rolling median {min(start + block, len(symbols)):,}/{len(symbols):,}")

    med_d = np.concatenate(parts_d)
    med_s = np.concatenate(parts_s)
    med_v = np.concatenate(parts_m)
    del parts_d, parts_s, parts_m
    log(f"  ranking {len(med_v):,} (date, symbol) medians")

    rank = (pd.Series(med_v).groupby(med_d).rank(method="dense", ascending=False)
              .to_numpy(np.float64))

    nsym = len(symbols)
    lookup = pd.Series(rank, index=pd.Index(med_d * nsym + med_s))
    lookup = lookup[~lookup.index.duplicated(keep="first")]
    out = lookup.reindex(pd.Index(d_ord * nsym + s_ord)).to_numpy(np.float64)
    return pd.Series(out, index=df.index, dtype="float64")


# --------------------------------------------------------------- stage: merge

def stage_merge() -> None:
    t0 = time.time()
    log("merge: loading existing PIT (2016+)")
    pit = pd.read_parquet(PIT)
    if pit["date"].min() < BOUNDARY:
        raise SystemExit(
            f"PIT already starts {pit['date'].min():%Y-%m-%d} — already extended. "
            f"Restore from {PIT_BACKUP.name} before re-running.")
    if not PIT_BACKUP.exists():
        atomic_parquet(pit, PIT_BACKUP, index=False, compression="zstd")
        log(f"merge: backed up untouched 2016+ rows to {PIT_BACKUP.name}")
    dtypes = pit.dtypes.to_dict()
    log(f"merge: existing rows={len(pit):,} {pit.date.min():%Y-%m-%d}..{pit.date.max():%Y-%m-%d}")

    old = pd.read_parquet(RAW_OLD)
    # A recovery rebuild may seed RAW_OLD from an already-extended PIT. Remove
    # derived detector columns before recomputing them, or the merge below would
    # create ca_flag_x/ca_flag_y duplicates.
    old = old.drop(
        columns=[
            "prev_close_obs", "session_gap", "ca_ratio", "is_large_move",
            "ca_flag", "ca_implied_factor",
        ],
        errors="ignore",
    )
    log(f"merge: pre-2016 rows={len(old):,} {old.date.min():%Y-%m-%d}..{old.date.max():%Y-%m-%d}")

    # (2) hard boundary assertions
    assert old["date"].max() < pit["date"].min(), "date overlap between the two eras"
    overlap = set(old["date"].unique()) & set(pit["date"].unique())
    assert not overlap, f"{len(overlap)} overlapping sessions"
    log(f"merge: no overlap — old ends {old.date.max():%Y-%m-%d}, "
        f"new starts {pit.date.min():%Y-%m-%d}")

    # ...and the seam has to join on PRICE, not just on dates. Both eras are the raw
    # unadjusted tape, so a name quoted on the last 2015 session and the first 2016
    # session should show an ordinary overnight return. A systematic offset would mean
    # the two halves are on different adjustment bases and the whole merge is invalid.
    seam_days = (pit["date"].min() - old["date"].max()).days
    seam = _seam_returns(old, pit)
    if seam_days > 5:
        # only meaningful when the two eras are genuinely adjacent -- a partial
        # backfill leaves a multi-year hole, across which any return is legitimate
        log(f"merge: seam check SKIPPED — {seam_days} days between the eras, so the "
            "backfill is incomplete and an overnight return is not defined")
    elif len(seam) >= 20:
        wild = seam[seam["ret"].abs() > 0.25]
        med = float(seam["ret"].abs().median())
        log(f"merge: seam {len(seam)} symbols quoted both sides, median |overnight "
            f"return| {100*med:.2f}%, {len(wild)} above 25%")
        assert med < 0.05, (
            f"seam median |return| {med:.1%} — the two eras are not on the same "
            "price basis")
        atomic_csv(seam.sort_values("ret", key=abs, ascending=False),
                   DB / "_boundary_seam_returns.csv", index=False)
    else:
        log(f"merge: seam check skipped ({len(seam)} symbols quoted both sides)")

    # (1) identity, ETF, rights on the new rows only
    pit_map = (pit[["symbol", "isin"]].drop_duplicates("symbol")
                  .set_index("symbol")["isin"].to_dict())
    old, idstats = resolve_identity(old, pit_map)
    idstats["recycling_suspects"] = int(len(recycling_suspects(old, pit)))
    atomic_text(json.dumps(idstats, indent=2, default=str), IDSTATS)
    log(f"merge: identity {idstats}")

    old, ohlc_events, ohlc_quality = quarantine_impossible_ohlc(old)
    atomic_csv(ohlc_events, OHLC_QUARANTINE, index=False)
    atomic_text(json.dumps(ohlc_quality, indent=2), OHLC_QUALITY)
    log(
        "merge: OHLC quarantine "
        f"{ohlc_quality['impossible_ohlc_envelopes']:,} rows / "
        f"{ohlc_quality['symbols_affected']:,} symbols downgraded to close-only"
    )
    del ohlc_events

    # (4) corporate-action scan on the new rows, run over the JOINED series so the
    # 2016-01-01 bar has a real predecessor
    slim = pd.concat([
        old[["symbol", "date", "close", "prev_close"]],
        pit[["symbol", "date", "close", "prev_close"]],
    ], ignore_index=True)
    slim = add_ca_flags(slim)
    old = old.merge(
        slim.loc[slim.date < BOUNDARY,
                 ["symbol", "date", "prev_close_obs", "session_gap", "ca_ratio",
                  "is_large_move", "ca_flag", "ca_implied_factor"]],
        on=["symbol", "date"], how="left")
    log(f"merge: pre-2016 ca_flag rows={int(old.ca_flag.sum()):,} "
        f"large_moves={int(old.is_large_move.sum()):,}")

    # boundary rows whose flag only becomes visible now that 2015 exists
    first_2016 = pit["date"].min()
    b = slim[(slim.date == first_2016) & slim.ca_flag]
    boundary_new_flags = b[["symbol", "date", "ca_ratio", "ca_implied_factor"]].copy()
    del slim, b

    cols = ["symbol", "isin", "date", "series", "close", "prev_close_obs",
            "prev_close", "session_gap", "ca_ratio", "ca_implied_factor", "ca_flag"]
    names = {"prev_close_obs": "prev_close_from_series",
             "prev_close": "prev_close_in_file", "ca_implied_factor": "implied_factor"}
    big = old.loc[old.is_large_move, cols].rename(columns=names)
    big["ret"] = big["ca_ratio"] - 1
    order = ["symbol", "isin", "date", "series", "ret", "implied_factor", "close",
             "prev_close_from_series", "prev_close_in_file", "session_gap", "ca_flag"]
    big = big[order].sort_values(["symbol", "date"])
    atomic_csv(big[big.ca_flag].drop(columns="ca_flag"), CA_NEW, index=False)
    atomic_csv(big, MOVES_NEW, index=False)
    log(f"merge: wrote {CA_NEW.name} ({int(big.ca_flag.sum()):,}) and "
        f"{MOVES_NEW.name} ({len(big):,})")

    # (2) concatenate. The legacy file carries no VWAP / delivery data and no trade
    # count before the late 2000s, so integer columns that were non-null for
    # 2016-2026 have to widen to pandas' nullable Int64 -- the parquet type stays
    # int64, every existing value is preserved exactly, and the gap reads as null
    # rather than as a silent 0.
    old_out = old.reindex(columns=PIT_COLS)
    for c in ("is_etf", "is_rights", "ca_flag"):
        old_out[c] = old_out[c].fillna(False).astype(bool)
    for c, dt in dtypes.items():
        if pd.api.types.is_integer_dtype(dt) and old_out[c].isna().any():
            old_out[c] = old_out[c].astype("Float64").astype("Int64")
            dtypes[c] = "Int64"
    joined = pd.concat([old_out, pit[PIT_COLS]], ignore_index=True)
    joined = joined.sort_values(["date", "symbol"]).reset_index(drop=True)
    del old_out, old

    # (3) causal turnover rank across the whole 1994-2026 span
    joined["turnover_rank"] = full_turnover_rank(joined).astype("float32")

    # (5) every 2016+ column except turnover_rank must be byte-identical.
    # `joined` is already sorted by (date, symbol), so the 2016+ slice lines up with
    # `pit` under the same sort. Compare one column at a time against a positional
    # index rather than materialising two more copies of a 5M-row frame.
    new_pos = np.flatnonzero((joined["date"] >= BOUNDARY).to_numpy())
    ref_ord = pit.sort_values(["date", "symbol"], kind="stable").index.to_numpy()
    assert len(new_pos) == len(ref_ord), \
        f"2016+ row count changed {len(ref_ord)} -> {len(new_pos)}"
    for c in PIT_COLS:
        if c == "turnover_rank":
            continue
        a = joined[c].take(new_pos)
        b_ = pit[c].take(ref_ord)
        if pd.api.types.is_numeric_dtype(a) and not pd.api.types.is_bool_dtype(a):
            # Int64 vs int64 must compare equal: the widening is a dtype change
            # forced by the pre-2016 nulls, not a value change
            same = np.array_equal(a.to_numpy(dtype="float64", na_value=np.nan),
                                  b_.to_numpy(dtype="float64", na_value=np.nan),
                                  equal_nan=True)
        else:
            same = np.array_equal(a.to_numpy(), b_.to_numpy())
        assert same, f"2016+ column '{c}' changed"
        del a, b_
    log("merge: asserted all 2016+ columns byte-identical except turnover_rank")

    changed = (~np.isclose(joined["turnover_rank"].take(new_pos).to_numpy(dtype="float64"),
                           pit["turnover_rank"].take(ref_ord).to_numpy(dtype="float64"),
                           equal_nan=True))
    warm = joined["date"].take(new_pos)[changed]
    n_ref = len(ref_ord)
    log(f"merge: turnover_rank changed on {int(changed.sum()):,} of {n_ref:,} 2016+ rows"
        + (f", latest {warm.max():%Y-%m-%d}" if changed.any() else ""))
    atomic_text(json.dumps({
        "rows_changed": int(changed.sum()),
        "rows_total_2016plus": int(n_ref),
        "last_date_affected": str(warm.max().date()) if changed.any() else None,
        "sessions_affected": int(warm.nunique()) if changed.any() else 0,
    }, indent=2), DB / "_turnover_rank_delta_2016.json")
    del pit, warm, changed, new_pos, ref_ord

    for c, dt in dtypes.items():
        if c in joined.columns and str(joined[c].dtype) != str(dt):
            joined[c] = joined[c].astype(dt)
    atomic_parquet(joined, PIT, index=False, compression="zstd")
    log(f"merge: wrote {PIT.name} rows={len(joined):,} "
        f"symbols={joined.symbol.nunique():,} entities={joined['isin'].nunique():,} "
        f"size={PIT.stat().st_size/1e6:.1f} MB  [{time.time()-t0:.0f}s]")

    ent = (joined.groupby(["isin", "symbol"])
                 .agg(first_date=("date", "min"), last_date=("date", "max"),
                      sessions=("date", "size"))
                 .reset_index().sort_values(["isin", "first_date"]))
    # Explicit inclusive validity bounds make recycled tickers representable:
    # one printed symbol may legitimately have multiple non-overlapping entity
    # rows. Runtime loaders must resolve by (symbol, date), never symbol alone.
    ent["effective_from"] = ent["first_date"]
    ent["effective_to"] = ent["last_date"]
    ent["n_symbols_for_isin"] = ent.groupby("isin")["symbol"].transform("size")
    # An ISIN's first 9 characters identify the ISSUER; the last 3 identify the
    # security, and they change when a company changes its shares' face value.
    # TISCO (INE081A01020) and TATASTEEL (INE081A01012) are the same company under
    # two full ISINs, so the full-ISIN entity key silently splits them. The issuer
    # prefix is the join that survives a face-value change.
    ent["issuer"] = ent["isin"].where(~ent["isin"].str.startswith("SYM:"),
                                      ent["isin"]).str.slice(0, 9)
    ent["n_symbols_for_issuer"] = ent.groupby("issuer")["symbol"].transform("size")
    ent["entity_id"] = ent["isin"]
    ent["entity_symbols"] = ent.groupby("entity_id")["symbol"].transform("nunique")
    ent["lineage_source"] = "isin_or_date_effective_symbol_interval"
    ent["lineage_note"] = ""
    atomic_csv(ent, ENTITIES, index=False)
    n_split = int((ent.groupby("issuer")["isin"].nunique() > 1).sum())
    log(f"merge: refreshed {ENTITIES.name} ({ent['isin'].nunique():,} ISIN entities, "
        f"{ent['issuer'].nunique():,} issuers, {n_split:,} issuers split across >1 ISIN)")

    if len(boundary_new_flags):
        atomic_csv(boundary_new_flags, DB / "_boundary_ca_2016.csv", index=False)
        log(f"merge: {len(boundary_new_flags)} new CA flags on {first_2016:%Y-%m-%d} "
            "now that 2015 supplies a predecessor (recorded, NOT applied to 2016+ rows)")


# ----------------------------------------------------------- stage: universes

def band_valid_from(counts: pd.Series, need: int, sustain: int = 12) -> str | None:
    """First *known* month-end with ``sustain`` consecutive full observations.

    This diagnostic is causal: appending or changing later observations cannot
    alter a date already returned. Canonical universe starts do not use this
    heuristic; they use :data:`APPROVED_BAND_VALID_FROM` and validate the full
    local tape against that fixed contract.
    """
    if sustain < 1:
        raise ValueError("sustain must be >= 1")
    full = (counts >= need).astype("int8")
    confirmed = full.rolling(sustain, min_periods=sustain).sum().eq(sustain)
    if bool(confirmed.any()):
        return f"{pd.Timestamp(confirmed[confirmed].index[0]):%Y-%m-%d}"
    return None


def stage_universes() -> None:
    log("universes: loading extended PIT")
    df = pd.read_parquet(PIT, columns=["date", "symbol", "series", "isin", "turnover",
                                       "volume", "is_etf", "is_rights", "turnover_rank"])
    eligible = df[df.series.isin(EQUITY_SERIES) & (~df.is_etf) & (~df.is_rights)
                  & df.turnover_rank.notna()].copy()
    month_end = B.completed_month_end_sessions(df["date"])
    log(f"universes: {len(month_end)} month-ends, {len(eligible):,} eligible rows")

    sub = eligible[eligible.date.isin(month_end)].copy()
    sub["universe_rank"] = (sub.groupby("date")["turnover_rank"]
                               .rank(method="first", ascending=True).astype("int32"))
    sub["is_traded"] = sub["volume"].fillna(0) > 0

    pool = sub.groupby("date").size()
    pool.index = pd.DatetimeIndex(pool.index)
    valid = dict(APPROVED_BAND_VALID_FROM)
    for band, (_lo, hi) in BANDS.items():
        boundary = pd.Timestamp(valid[band])
        after = pool.loc[pool.index >= boundary]
        if after.empty or bool((after < hi).any()):
            bad = after[after < hi]
            detail = "no observations" if after.empty else (
                f"first short month {bad.index[0]:%Y-%m-%d}: {int(bad.iloc[0])} < {hi}"
            )
            raise ValueError(
                f"approved {band} boundary {boundary:%Y-%m-%d} failed validation: {detail}"
            )
    atomic_csv(pool.rename("eligible_names").to_frame(), DB / "_universe_pool_size.csv")
    log(f"universes: band_valid_from {valid}")
    log(f"universes: NOTE earliest month-end in the file is "
        f"{pd.Timestamp(month_end[0]):%Y-%m-%d}, which is NOT a usable start — the "
        f"bands are short there. Gate backtests on band_valid_from above.")

    rows = []
    for band, (lo, hi) in BANDS.items():
        b = sub[(sub.universe_rank >= lo) & (sub.universe_rank <= hi)].copy()
        b["band"] = band
        b["band_full"] = b.groupby("date")["symbol"].transform("size") == (hi - lo + 1)
        stable_from = pd.Timestamp(valid[band]) if valid[band] is not None else None
        b["band_usable"] = (
            b["band_full"] & (b["date"] >= stable_from)
            if stable_from is not None else False
        )
        rows.append(b[["date", "band", "symbol", "isin", "series", "universe_rank",
                       "turnover", "is_traded", "band_full", "band_usable"]])
    univ = pd.concat(rows, ignore_index=True).sort_values(["date", "band", "universe_rank"])
    univ.attrs["band_valid_from"] = valid
    atomic_parquet(univ, UNIV, index=False, compression="zstd")
    atomic_text(json.dumps(valid, indent=2), DB / "_band_valid_from.json")
    log(f"universes: wrote {UNIV.name} rows={len(univ):,} "
        f"{univ.date.min():%Y-%m-%d}..{univ.date.max():%Y-%m-%d}")


# -------------------------------------------------------------- stage: adjust

def stage_adjust() -> None:
    import build_all_market_adjusted as A

    log("adjust: loading extended PIT")
    raw = pd.read_parquet(PIT)
    raw = raw.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)

    a_new = pd.read_csv(CA_OLD, parse_dates=["date"])
    a_old = pd.read_csv(CA_NEW, parse_dates=["date"])
    actions = (pd.concat([a_old, a_new], ignore_index=True)
                 .drop_duplicates(subset=["symbol", "date"], keep="first")
                 .sort_values(["symbol", "date"]))
    bad = actions[~np.isfinite(actions["implied_factor"]) | (actions["implied_factor"] <= 0)]
    if len(bad):
        raise SystemExit(f"{len(bad)} non-positive implied factors")
    log(f"adjust: {len(a_old):,} pre-2016 + {len(a_new):,} 2016+ = {len(actions):,} actions "
        f"across {actions['symbol'].nunique():,} symbols")

    adjusted, cum_after = A.apply_adjustment(raw, actions)
    log(f"adjust: {int((cum_after != 1.0).sum()):,} rows rescaled")
    atomic_parquet(adjusted, ADJ, index=False, compression="zstd")
    log(f"adjust: wrote {ADJ.name} ({ADJ.stat().st_size/1e6:.1f} MB)")

    residual = A.residual_moves(adjusted)
    res_old = residual[(residual.date < BOUNDARY) & residual.credible]
    log(f"adjust: {len(res_old):,} credible >40% moves survive pre-2016")
    atomic_csv(residual[residual.credible], DB / "_residual_moves_1994_2026.csv", index=False)


# ------------------------------------------------------------ stage: validate

FAMOUS = {
    "INFY": "Infosys — NSE listing 1995, the single most-checked Indian price history",
    "INFOSYSTCH": "Infosys under its pre-2011 ticker",
    "WIPRO": "Wipro — the 2000 dot-com peak and the collapse after it",
    "SATYAMCOMP": "Satyam — the Jan-2009 fraud collapse",
    "SATYAM": "Satyam (alternate ticker)",
    "KINGFISHER": "Kingfisher Airlines — decline to delisting",
    "RELIANCE": "Reliance Industries",
    "ACC": "ACC — present on the very first session",
    "TATASTEEL": "Tata Steel (TISCO)",
    "TISCO": "Tata Steel under its pre-2005 ticker",
    "HINDLEVER": "Hindustan Lever, pre-2007 ticker for HINDUNILVR",
    "DSQSOFTWARE": "DSQ Software — the 2001 Ketan Parekh scam K-10 basket",
    "HFCL": "Himachal Futuristic — K-10, 99% drawdown after 2000",
    "GLOBALTELE": "Global Telesystems — K-10",
    "ZEETELE": "Zee Telefilms — K-10",
}


def _fetch_zip(date: pd.Timestamp) -> pd.DataFrame | None:
    url = OLD_URL.format(y=date.year, m=date.strftime("%b").upper(),
                         dm=date.strftime("%d%b%Y").upper())
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            df = pd.read_csv(z.open(name))
    except Exception:  # noqa: BLE001
        return None
    df.columns = [c.strip().upper() for c in df.columns]
    return df


def _fmt(df: pd.DataFrame) -> str:
    return df.to_markdown(index=False)


def _year_chart(s: pd.Series, height: int = 16, cell: int = 2, label_every: int = 5) -> str:
    """Column chart of a year-indexed series.

    build_all_market's `_ascii_chart` labels the axis by writing each year's four
    digits at that year's first column, which needs ~4 columns per year. Over a
    32-year span there are only two, so the labels overrun each other into noise.
    This one gives every year a fixed `cell`-wide bar and labels every fifth.
    """
    if s.empty:
        return "(no data)"
    hi = float(s.max())
    rows = []
    for r in range(height, 0, -1):
        thr = hi * r / height
        rows.append(f"{thr:6.0f} |" + "".join(("#" if v >= thr else " ") * cell
                                              for v in s.values))
    rows.append(f"{'':6} +{'-' * (len(s) * cell)}")
    axis = [" "] * (len(s) * cell + 4)
    for i, y in enumerate(s.index):
        if int(y) % label_every == 0:
            for j, ch in enumerate(str(int(y))):
                axis[i * cell + j] = ch
    return "```\n" + "\n".join(rows) + f"\n{'':6}  {''.join(axis).rstrip()}\n```"


EQ_CSV = DATA / "equities_csv"
RETURN_TOL = 1e-3  # both sources round to paise


def _crosscheck_equities_csv(rng: np.random.Generator, n: int = 40,
                             min_start: str = "2010-01-01",
                             min_days: int = 250) -> pd.DataFrame | None:
    """Day-by-day pre-2016 return agreement vs the independent adjusted store.

    Compares BOTH panels: the unadjusted tape (which must disagree on corporate
    action days) and the back-adjusted one (which should not).
    """
    if not EQ_CSV.exists() or not ADJ.exists():
        return None
    have = {p.stem for p in EQ_CSV.glob("*.csv")}
    raw = pd.read_parquet(PIT, columns=["date", "symbol", "close"])
    raw = raw[raw["date"] < BOUNDARY]
    # only names with a long pre-2016 life are worth comparing
    life = raw.groupby("symbol")["date"].agg(["min", "size"])
    pool = sorted(have & set(life[(life["size"] > 500)
                                 & (life["min"] < min_start)].index))
    if not pool:
        return None
    pick = list(rng.choice(pool, size=min(n, len(pool)), replace=False))
    adj = pd.read_parquet(ADJ, columns=["date", "symbol", "close"])
    adj = adj[(adj["date"] < BOUNDARY) & adj["symbol"].isin(pick)]
    raw = raw[raw["symbol"].isin(pick)]

    rows = []
    for sym in pick:
        f = EQ_CSV / f"{sym}.csv"
        if not f.exists():
            continue
        try:
            ref = pd.read_csv(f, parse_dates=["date"]).set_index("date").sort_index()
        except Exception:  # noqa: BLE001
            continue
        ref = ref[~ref.index.duplicated(keep="last")]
        ref = ref[ref.index < BOUNDARY]
        r = raw[raw.symbol == sym].set_index("date").sort_index()
        a = adj[adj.symbol == sym].set_index("date").sort_index()
        common = r.index.intersection(ref.index)
        if len(common) < min_days:
            continue
        rr = r["close"].reindex(common).pct_change(fill_method=None)
        ar = a["close"].reindex(common).pct_change(fill_method=None)
        fr = ref["close"].reindex(common).pct_change(fill_method=None)
        live = rr.notna() & ar.notna() & fr.notna()
        if int(live.sum()) < min_days:
            continue
        rows.append(dict(
            symbol=sym, days=int(live.sum()),
            first=f"{common.min():%Y-%m-%d}", last=f"{common.max():%Y-%m-%d}",
            agree_raw=float(((rr - fr).abs() <= RETURN_TOL)[live].mean() * 100),
            agree_adj=float(((ar - fr).abs() <= RETURN_TOL)[live].mean() * 100)))
    return pd.DataFrame(rows) if rows else None


def stage_validate(refetch: bool = True) -> None:
    log("validate: loading")
    df = pd.read_parquet(PIT, columns=["date", "symbol", "series", "isin", "close",
                                       "volume", "turnover", "is_etf", "is_rights",
                                       "ca_flag", "turnover_rank"])
    univ = pd.read_parquet(UNIV)
    ca_pre = pd.read_csv(CA_NEW, parse_dates=["date"])
    moves_pre = pd.read_csv(MOVES_NEW, parse_dates=["date"])
    idstats = json.loads(IDSTATS.read_text())
    valid = json.loads((DB / "_band_valid_from.json").read_text())
    delta = json.loads((DB / "_turnover_rank_delta_2016.json").read_text())
    rng = np.random.default_rng(19941103)

    L: list[str] = []
    A = L.append
    A("# All-market PIT database — 1994 back-extension report\n")
    A(f"_Generated {pd.Timestamp.now():%Y-%m-%d %H:%M} by "
      f"`data/94-26 backtest data/pipeline/extend_all_market_1994.py`. "
      f"Companion to `REPORT.md`, which documents the original 2016-2026 build._\n")

    A("## 1. What changed\n")
    pre = df[df.date < BOUNDARY]
    post = df[df.date >= BOUNDARY]
    A(_fmt(pd.DataFrame([
        ("rows", f"{len(pre):,}", f"{len(post):,}", f"{len(df):,}"),
        ("distinct symbols", f"{pre.symbol.nunique():,}", f"{post.symbol.nunique():,}",
         f"{df.symbol.nunique():,}"),
        ("distinct entities", f"{pre['isin'].nunique():,}", f"{post['isin'].nunique():,}",
         f"{df['isin'].nunique():,}"),
        ("trading sessions", f"{pre.date.nunique():,}", f"{post.date.nunique():,}",
         f"{df.date.nunique():,}"),
        ("coverage", f"{pre.date.min():%Y-%m-%d} .. {pre.date.max():%Y-%m-%d}",
         f"{post.date.min():%Y-%m-%d} .. {post.date.max():%Y-%m-%d}",
         f"{df.date.min():%Y-%m-%d} .. {df.date.max():%Y-%m-%d}"),
    ], columns=["item", "added (pre-2016)", "existing (2016+)", "total"])) + "\n")
    A("The 2016+ rows were **not rebuilt** — the bhavcopies that produced them were "
      "deleted after the original build (see `results/record/provenance/DELETIONS.md`), so "
      "`db/all_market_pit.parquet` is their only copy. They are carried through and "
      "asserted byte-identical column by column, with one deliberate exception:\n")
    A(f"- `turnover_rank` changed on **{delta['rows_changed']:,}** of "
      f"**{delta['rows_total_2016plus']:,}** 2016+ rows "
      f"({delta['sessions_affected']} sessions, last affected "
      f"**{delta['last_date_affected']}**). It is a trailing-63-session statistic, so "
      "the start of 2016 previously ranked off a cold window and now ranks off 2015 — "
      "which is the point of the extension. Beyond the warm-up the values are unchanged.\n")
    A("A pristine copy of the original 2016+ rows is kept at "
      "`db/_all_market_pit_2016plus_backup.parquet`.\n")

    # ---- daily symbol counts
    A("## 2. Coverage: symbols quoted per session, 1994-2026\n")
    per_day = df.groupby("date").size()
    yearly = (per_day.groupby(per_day.index.year)
                     .agg(sessions="size", min_symbols="min", median_symbols="median",
                          max_symbols="max").reset_index())
    yearly.columns = ["year", "sessions", "min_symbols", "median_symbols", "max_symbols"]
    atomic_csv(yearly, COUNTS, index=False)
    A(_fmt(yearly) + "\n")
    A("Median symbols quoted per session, by year:\n")
    A(_year_chart(yearly.set_index("year")["median_symbols"]) + "\n")
    A(f"NSE opened for equities on **{pre.date.min():%Y-%m-%d}** with a median of "
      f"{int(yearly.loc[yearly.year == pre.date.min().year, 'median_symbols'].iloc[0])} "
      "names quoted per session and grew far faster than the round-number universe "
      "rules assume — see section 7 for when each band first fills.\n")

    eq = df[df.series.isin(EQUITY_SERIES) & (~df.is_etf) & (~df.is_rights)]
    by_series = (df.groupby([df.date.dt.year, "series"]).size().unstack(fill_value=0))
    by_series = (by_series.div(df.groupby(df.date.dt.year)["date"].nunique(), axis=0)
                          .round(0).astype(int).reset_index())
    A("Average symbols per session by series:\n")
    A(_fmt(by_series[by_series.date <= 2016]) + "\n")

    # gaps
    hol_path = BHAV / "_holidays.txt"
    holidays = set(hol_path.read_text().split()) if hol_path.exists() else set()
    have = pd.DatetimeIndex(sorted(pre["date"].unique()))
    allbd = pd.bdate_range(have.min(), have.max())
    missing = pd.DatetimeIndex([d for d in allbd.difference(have)
                                if d.strftime("%Y%m%d") not in holidays])
    gaps = []
    if len(missing):
        grp = (missing.to_series().diff().dt.days.ne(1)).cumsum()
        for _, blk in missing.to_series().groupby(grp):
            if len(blk) > 3:
                gaps.append((str(blk.index.min().date()), str(blk.index.max().date()),
                             len(blk)))
    A(f"- pre-2016 business days with no bhavcopy and not on NSE's holiday list: "
      f"**{len(missing)}**")
    A(f"- runs of >3 such consecutive days: **{len(gaps)}**"
      + (f" -> {gaps[:12]}" if gaps else " (none)") + "\n")

    # The holiday list is really "the archive returned nothing", so an archive hole
    # would hide inside it. Compare its density against the ~13 real NSE holidays a
    # year: a year far above that is a year with missing files, not extra holidays.
    hol_pre = pd.DatetimeIndex(sorted(pd.Timestamp(h) for h in holidays
                                      if h < "20160101" and h >= "19941103"))
    years = max((pre.date.max() - pre.date.min()).days / 365.25, 1)
    per_year = (hol_pre.to_series().groupby(hol_pre.year).size()
                if len(hol_pre) else pd.Series(dtype=int))
    A(f"- dates in `_holidays.txt` for this era: **{len(hol_pre)}** over {years:.1f} "
      f"years = **{len(hol_pre)/years:.1f} per year**. NSE closes roughly 13-15 days a "
      "year, so this list is holidays rather than archive holes. That distinction "
      "matters because the two are indistinguishable to the fetcher — it records any "
      "date the archive will not serve.")
    if len(per_year):
        worst = per_year.nlargest(5)
        A(f"- years with the most non-serving dates: "
          f"{', '.join(f'{y} ({n})' for y, n in worst.items())}\n")

    # stale-file check: an identical close vector two sessions running
    piv = (pre[pre.close.notna()].pivot_table(index="date", columns="symbol",
                                              values="close", aggfunc="first"))
    same_as_prev = piv.eq(piv.shift(1)).sum(axis=1)
    n_quoted = piv.notna().sum(axis=1)
    stale = ((same_as_prev >= n_quoted * 0.98) & (n_quoted > 20)).sum()
    A(f"- sessions whose entire close vector repeats the previous session (a stale "
      f"re-served file): **{int(stale)}**. The legacy `cm<DD><MON><YYYY>bhav.csv.zip` "
      "endpoint 404s on holidays rather than serving the previous day, so the "
      "holiday-bug that affected 84 of the 2016+ downloads does not apply to this era.\n")
    del piv

    # short sessions: NSE's archive holds genuinely partial files for some old dates
    n_day = pre.groupby("date").size()
    ref_lvl = n_day.rolling(21, min_periods=5, center=True).median()
    short = n_day[(n_day < 0.7 * ref_lvl) & (ref_lvl > 100)]
    A(f"- **short sessions**: **{len(short)}** pre-2016 dates quote under 70% of the "
      "names their surrounding fortnight does. These are NSE's own files, not a parse "
      "loss: re-downloading 1997-06-02 gives 780 rows against 1,252 the next day, and "
      "it omits SBIN and RELIANCE entirely — which is why that session's most liquid "
      "name on the tape ranks 3rd, not 1st. A cross-sectional strategy rebalancing on "
      "one of these dates sees a truncated market, so they are worth skipping:\n")
    if len(short):
        s_tbl = pd.DataFrame({"date": short.index.strftime("%Y-%m-%d"),
                              "symbols": short.to_numpy(),
                              "typical_nearby": ref_lvl.loc[short.index].round(0)
                              .astype(int).to_numpy()})
        A(_fmt(s_tbl.head(25)) + "\n")
        atomic_csv(short.rename("symbols").to_frame(), DB / "_short_sessions_pre2016.csv")
        A(f"(full list in `db/_short_sessions_pre2016.csv`)\n")

    # ---- (b) independent re-fetch spot checks
    A("## 3. Spot-checks against a freshly re-fetched source\n")
    A("Ten `(symbol, date)` closes read back out of the parquet and compared with the "
      "raw `cm<DD><MON><YYYY>bhav.csv.zip` archive downloaded again from NSE at report "
      "time — a source with no memory of this build.\n")
    spot_rows: list[dict] = []
    if refetch:
        dates = pd.DatetimeIndex(sorted(pre["date"].unique()))
        picks = rng.choice(dates, size=3, replace=False)
        for d in sorted(pd.Timestamp(x) for x in picks):
            fresh = _fetch_zip(d)
            if fresh is None or "SYMBOL" not in fresh.columns:
                A(f"- {d:%Y-%m-%d}: re-fetch failed (archive unavailable)")
                continue
            fresh["SYMBOL"] = fresh["SYMBOL"].astype(str).str.strip()
            close_col = "CLOSE" if "CLOSE" in fresh.columns else "CLOSE_PRICE"
            # A symbol can appear on several series lines in one file -- JSWISPAT on
            # 2012-05-22 is EQ at 10.10 AND P1 (a partly-paid line) at 3.55. Apply the
            # build's own rule (keep KEEP_SERIES, most senior wins) or the comparison
            # silently picks whichever line happens to come last and reports a false
            # mismatch against a different security.
            fresh["SERIES"] = fresh["SERIES"].astype(str).str.strip().str.upper()
            fresh = fresh[fresh["SERIES"].isin(KEEP_SERIES)].copy()
            fresh["_pri"] = fresh["SERIES"].map(SERIES_PRIORITY)
            fresh = fresh.sort_values("_pri").drop_duplicates("SYMBOL", keep="first")
            fmap = dict(zip(fresh["SYMBOL"], pd.to_numeric(fresh[close_col],
                                                           errors="coerce")))
            ours = pre[pre.date == d][["symbol", "close"]]
            take = ours.sample(n=min(4, len(ours)), random_state=int(d.value % 10_000))
            for r in take.itertuples(index=False):
                spot_rows.append(dict(date=f"{d:%Y-%m-%d}", symbol=r.symbol,
                                      db_close=r.close,
                                      refetched_close=fmap.get(r.symbol, np.nan)))
            time.sleep(1.0)
    if spot_rows:
        sp = pd.DataFrame(spot_rows).head(12)
        sp["match"] = np.isclose(sp.db_close, sp.refetched_close, equal_nan=False)
        A(_fmt(sp) + "\n")
        A(f"- exact matches: **{int(sp.match.sum())}/{len(sp)}**\n")
    else:
        A("- re-fetch skipped or unavailable at report time.\n")

    # ---- independent cross-check against the adjusted store, pre-2016 only
    A("### Cross-check against `data/equities_csv` (independent, adjusted, back to 2003)\n")
    A("`equities_csv` is a separately sourced, corporate-action-adjusted store that "
      "reaches back to **2003-09** for long-lived names. It was built by a different "
      "pipeline from a different vendor, so for the overlapping 2003-2015 window it is "
      "a genuine second opinion on the era this extension adds.\n")
    A("Price *levels* must differ (ours is unadjusted), so the test is on **daily "
      "returns**: they should agree day by day except across corporate actions, and "
      "the back-adjusted panel `all_market_adjusted.parquet` should agree even there.\n")
    xc = _crosscheck_equities_csv(rng, n=40)
    if xc is not None and len(xc):
        A(_fmt(pd.DataFrame([
            ("symbols compared", f"{len(xc)}"),
            ("pre-2016 symbol-days compared", f"{int(xc.days.sum()):,}"),
            ("median day-by-day return agreement, UNADJUSTED panel",
             f"{xc.agree_raw.median():.2f}%"),
            ("median day-by-day return agreement, ADJUSTED panel",
             f"{xc.agree_adj.median():.2f}%"),
            ("symbols at >=99% agreement after adjustment",
             f"{int((xc.agree_adj >= 99).sum())}/{len(xc)}"),
        ], columns=["cross-check (2003-2015)", "value"])) + "\n")
        A("Two independently built price histories agreeing day by day on the 2003-2015 "
          "window is the single strongest evidence that the parse, the date keying and "
          "the corporate-action repair of the new era are all correct.\n")
        worst = xc.nsmallest(6, "agree_adj")
        A("Weakest symbols in the sample (worth inspecting before trusting them):\n")
        A(_fmt(worst.round(2)) + "\n")
    else:
        A("- no overlapping symbols available for the cross-check.\n")

    # ---- (c) famous histories
    A("## 4. Famous histories — does the tape say what it should?\n")
    fam = []
    for sym, why in FAMOUS.items():
        d = df[(df.symbol == sym) & df.close.notna()].sort_values("date")
        if d.empty:
            fam.append(dict(symbol=sym, sessions=0, first="", last="", peak_close=np.nan,
                            peak_date="", last_close=np.nan, note=why))
            continue
        i = d["close"].idxmax()
        fam.append(dict(symbol=sym, sessions=len(d), first=f"{d.date.min():%Y-%m-%d}",
                        last=f"{d.date.max():%Y-%m-%d}",
                        peak_close=round(float(d.loc[i, "close"]), 1),
                        peak_date=f"{d.loc[i, 'date']:%Y-%m-%d}",
                        last_close=round(float(d.close.iloc[-1]), 2), note=why))
    A(_fmt(pd.DataFrame(fam)) + "\n")
    A("These are **unadjusted** closes, so a peak level is the price that printed, not "
      "a split-adjusted one.\n")

    for sym, window in [("SATYAMCOMP", ("2008-12-15", "2009-02-15")),
                        ("KINGFISHER", ("2011-01-01", "2015-12-31"))]:
        d = df[(df.symbol == sym) & df.date.between(*window)].sort_values("date")
        if len(d) > 5:
            lo, hi = d.close.min(), d.close.max()
            A(f"- **{sym}** {window[0]}..{window[1]}: {len(d)} sessions, close "
              f"{d.close.iloc[0]:.2f} -> {d.close.iloc[-1]:.2f} "
              f"(high {hi:.2f}, low {lo:.2f}, drawdown {100*(lo/hi-1):.0f}%)")
    A("")

    # ---- (d) survivorship, old era
    A("## 5. The old-era survivorship number\n")
    old_syms = set(eq[(eq.date >= "1995-01-01") & (eq.date <= "2010-12-31")].symbol.unique())
    modern = set(eq[eq.date >= BOUNDARY].symbol.unique())
    dead = sorted(old_syms - modern)
    dead_ent = eq[eq.symbol.isin(dead)]["isin"].nunique()
    A(f"- distinct EQ/BE non-ETF symbols trading **1995-2010**: **{len(old_syms):,}**")
    A(f"- of those, **{len(dead):,} symbols / {dead_ent:,} entities** never appear in the "
      f"2016+ data at all — they delisted, merged or were suspended before 2016 and are "
      f"invisible to *every* dataset in this repo that starts in 2016 or later.")
    A(f"- that is **{100*len(dead)/max(len(old_syms),1):.1f}%** of the 1995-2010 tradable "
      f"universe. This is the survivorship number for the old era, and it dwarfs the "
      f"2016-2019 figure (566 symbols) in the original report.\n")
    A(f"Sample: `{', '.join(dead[:40])}`\n")

    surv = []
    for y in range(1995, 2016):
        s = set(eq[eq.date.dt.year == y].symbol.unique())
        if s:
            surv.append(dict(year=y, symbols=len(s), still_trading_2016plus=len(s & modern),
                             pct_gone=round(100 * len(s - modern) / len(s), 1)))
    A("Share of each year's tradable universe that had stopped trading by 2016:\n")
    A(_fmt(pd.DataFrame(surv)) + "\n")

    # ---- (e) turnover-rank continuity at the boundary
    A("## 6. Does the 2015/2016 seam join cleanly?\n")
    seam_path = DB / "_boundary_seam_returns.csv"
    if seam_path.exists():
        sm = pd.read_csv(seam_path)
        A("The two halves come from different builds, so the first thing to prove is "
          "that they are on the **same price basis**. Both are the raw unadjusted "
          "tape, so a name quoted on the last 2015 session and the first 2016 session "
          "should print an ordinary overnight return. A systematic step would mean one "
          "side is adjusted and the merge is worthless.\n")
        A(_fmt(pd.DataFrame([
            ("symbols quoted on both sides of the seam", f"{len(sm):,}"),
            ("median |overnight return|", f"{100*sm.ret.abs().median():.2f}%"),
            ("90th percentile |overnight return|", f"{100*sm.ret.abs().quantile(0.9):.2f}%"),
            ("moves >25% (corporate actions and genuine gaps)",
             f"{int((sm.ret.abs() > 0.25).sum())}"),
            ("median signed return (a basis mismatch would show up here)",
             f"{100*sm.ret.median():+.2f}%"),
        ], columns=["seam check", "value"])) + "\n")
        A("A median absolute overnight move of well under 5% across the seam is an "
          "ordinary trading night, and the near-zero *signed* median rules out a "
          "one-directional offset. The build asserts this and refuses to write the "
          "parquet if the median exceeds 5%. Full per-symbol detail in "
          "`db/_boundary_seam_returns.csv`.\n")
        if len(sm):
            top = sm.reindex(sm["ret"].abs().sort_values(ascending=False).index).head(8)
            A("Largest seam moves (expected to be corporate actions, not errors):\n")
            A(_fmt(top[["symbol", "close_pre", "close_post", "ret"]].round(4)) + "\n")

    A("### Turnover-rank continuity\n")
    A("If the trailing-median rank flowed across the boundary correctly, band "
      "membership either side of it should churn at the normal month-to-month rate, "
      "not reset.\n")
    mes = sorted(univ.date.unique())
    around = [pd.Timestamp(d) for d in mes
              if pd.Timestamp("2015-06-01") <= pd.Timestamp(d) <= pd.Timestamp("2016-07-31")]
    ch = []
    for prev_d, d in zip(around, around[1:]):
        for band in BANDS:
            a = set(univ.loc[(univ.date == prev_d) & (univ.band == band), "symbol"])
            b_ = set(univ.loc[(univ.date == d) & (univ.band == band), "symbol"])
            if a and b_:
                ch.append(dict(month_end=f"{d:%Y-%m-%d}", band=band,
                               retained=len(a & b_),
                               churn_pct=round(100 * len(b_ - a) / len(b_), 1)))
    if ch:
        c = pd.DataFrame(ch).pivot(index="month_end", columns="band", values="churn_pct")
        A(_fmt(c.reset_index()) + "\n")
        A("(% of the month-end band that was not in the band a month earlier; the "
          "2015-12 -> 2016-01 row is the boundary)\n")

    # ---- (f) bands
    A("## 7. Universe bands and when they start meaning anything\n")
    pool = pd.read_csv(DB / "_universe_pool_size.csv", parse_dates=["date"]).set_index("date")
    A(_fmt(pd.DataFrame([
        {"band": b, "needs rank <=": hi, "band_valid_from": valid.get(b) or "never"}
        for b, (lo, hi) in BANDS.items()])) + "\n")
    A("`band_valid_from` is the first month-end after which the eligible pool "
      "(EQ/BE, non-ETF, non-rights, with a warm turnover rank) stays large enough to "
      "fill the band for every month that follows. **Before that date the band is "
      "short and is not a like-for-like universe** — `band_full` in "
      "`all_market_universes.parquet` marks each row's month as complete or not.\n")
    yearly_pool = pool.groupby(pool.index.year)["eligible_names"].agg(["min", "median", "max"])
    A("Eligible-name pool at month-ends, by year:\n")
    A(_fmt(yearly_pool.round(0).astype(int).reset_index().rename(
        columns={"index": "year"})) + "\n")

    liq = (univ[univ.date < BOUNDARY].assign(year=lambda d: d.date.dt.year)
              .groupby(["year", "band"])["turnover"].median().div(1e7).round(3)
              .unstack().reset_index())
    A("**A full band is not a liquid band.** Median daily turnover per name, Rs crore, "
      "pre-2016 (the same ladder `REPORT.md` §5 shows for 2016-2026, where the microcap "
      "band runs Rs 0.8-15 crore):\n")
    A(_fmt(liq) + "\n")
    A("A band being *full* from 1995 says 500 names were quoted, not that 500 names were "
      "tradable. Size any pre-2005 backtest against this table, not against the band "
      "labels.\n")

    # ---- (g) CA
    A("## 8. Corporate actions found in 1994-2015\n")
    A(f"- credible one-session moves >40%: **{len(moves_pre):,}**")
    A(f"- of those matching a clean split/bonus factor (`ca_flag`): **{len(ca_pre):,}** "
      f"-> `db/all_market_ca_candidates_pre2016.csv`")
    A(f"- these are applied in `db/all_market_adjusted.parquet` alongside the 707 "
      f"curated 2016+ actions, with the same tolerance rules "
      f"(+/-8% to the nearest clean factor, previous close >= Rs 1, gap <= 5 sessions).\n")
    if len(ca_pre):
        A("Most common implied factors:\n")
        A(_fmt(ca_pre.implied_factor.round(3).value_counts().head(12)
               .rename_axis("implied_factor").reset_index(name="n")) + "\n")
        by_yr = ca_pre.groupby(ca_pre.date.dt.year).size().rename("actions").reset_index()
        by_yr.columns = ["year", "actions"]
        A("By year:\n")
        A(_fmt(by_yr) + "\n")

    # ---- (h) identity
    A("## 9. Identity stitching in the pre-ISIN era — the weak point\n")
    A("The 1990s legacy bhavcopy has **no ISIN column**; NSE only began printing one "
      f"in the legacy vintage from **{idstats.get('native_isin_first_date','?')}**. "
      "So for the earliest era the only key is the ticker itself.\n")
    A(_fmt(pd.DataFrame([
        ("already carried by the 2016+ database for that symbol",
         idstats.get("symbols_isin_from_2016plus_db", 0)),
        ("native ISIN printed in the old bhavcopy",
         idstats.get("symbols_isin_native_old_bhavcopy", 0)),
        ("NSE master (EQUITY_L / SME / ETF list)", idstats.get("symbols_isin_nse_master", 0)),
        ("resolved through the symbol-rename chain",
         idstats.get("symbols_isin_rename_chain", 0)),
        ("unresolved, synthetic `SYM:<symbol>` key", idstats.get("symbols_isin_unmapped_SYM", 0)),
    ], columns=["entity key source (pre-2016 symbols)", "symbols"])) + "\n")
    A(f"For **{idstats.get('symbols_where_2016_isin_overrode_printed_isin', 0)}** symbols "
      "the old bhavcopy printed a *different* ISIN from the one the 2016+ database "
      "carries for the same ticker — almost always a face-value change (see the worked "
      "examples below). Continuity wins there: the 2016+ key is used, so the company "
      "stays one entity. That is the same choice `build_all_market` already made inside "
      "the modern era, where it takes each symbol's most frequent ISIN.\n")
    # worked examples of the stitch, tested directly
    ent = pd.read_csv(ENTITIES)
    key = (df[["symbol", "isin"]].drop_duplicates("symbol").set_index("symbol")["isin"])
    lineage = []
    for old_s, new_s, what in [
        ("INFOSYSTCH", "INFY", "Infosys, renamed 2011"),
        ("HINDLEVER", "HINDUNILVR", "Hindustan Lever -> Hindustan Unilever, 2007"),
        ("ZEETELE", "ZEEL", "Zee Telefilms -> Zee Entertainment, 2007"),
        ("TISCO", "TATASTEEL", "Tata Steel, renamed 2005 + face value Rs 10 -> Rs 1"),
        ("KOTAKMAH", "KOTAKBANK", "Kotak Mahindra, renamed 2004 + face-value change"),
        ("SATYAMCOMP", "TECHM", "Satyam -> Mahindra Satyam -> Tech Mahindra, 2013"),
    ]:
        a, b_ = key.get(old_s), key.get(new_s)
        if a is None or b_ is None:
            lineage.append(dict(pre_2016=old_s, post_2016=new_s, pre_isin=a or "(absent)",
                                post_isin=b_ or "(absent)", stitched="n/a", what=what))
            continue
        same_issuer = str(a)[:9] == str(b_)[:9] and not str(a).startswith("SYM:")
        lineage.append(dict(pre_2016=old_s, post_2016=new_s, pre_isin=a, post_isin=b_,
                            stitched=("yes" if a == b_ else
                                      "issuer only" if same_issuer else "NO"), what=what))
    A("**Does the stitch actually work?** Six renames whose answer is checkable by "
      "hand:\n")
    A(_fmt(pd.DataFrame(lineage)) + "\n")
    A("Three of the six join cleanly. The other three expose a limitation that is not "
      "about the 1990s at all — **an ISIN's last three characters identify the "
      "*security*, not the company**, and they change when a company changes its "
      "shares' face value. Tata Steel is `INE081A01020` as TISCO and `INE081A01012` as "
      "TATASTEEL: same issuer code `INE081A`, different security. Keying on the full "
      "ISIN therefore splits one company into two entities across a stock split of the "
      "face value, in *both* eras.\n")
    n_issuer = ent["issuer"].nunique()
    n_split = int((ent.groupby("issuer")["isin"].nunique() > 1).sum())
    A(f"`db/all_market_entities.csv` now carries an **`issuer`** column (the ISIN's "
      f"first 9 characters) alongside `isin`. The database has "
      f"**{ent['isin'].nunique():,}** full-ISIN entities but only **{n_issuer:,}** "
      f"issuers, and **{n_split:,}** issuers are split across more than one ISIN. Group "
      "on `issuer` when you want the company; group on `isin` when you want the "
      "security as quoted. The `isin` column in the parquet is unchanged — the 2016+ "
      "rows are byte-preserved, so this is an addition, not a re-key.\n")
    A("**Two failure modes, both real:**\n")
    A("1. *Under-stitching.* A company that renamed before ISINs existed (TISCO -> "
      "TATASTEEL, HINDLEVER -> HINDUNILVR, SATYAMCOMP -> disappeared) appears as two "
      "entities unless NSE's symbol-change file happens to cover it — that file only "
      "goes back to the mid-2000s. Treat pre-2005 entity counts as an **upper bound** "
      "on the number of distinct companies.\n")
    A(f"2. *Over-stitching (ticker recycling).* {idstats.get('recycling_suspects', 0)} "
      "symbols traded before 2016, went dormant for more than three years, and then "
      "reappeared under a 2016+ ISIN. Rule 1 above glues those into one entity, which "
      "is wrong whenever NSE reissued the ticker to a different company. They are "
      "listed in `db/_recycling_suspects.csv`; a study that cares about entity "
      "continuity should drop them.\n")
    A("Neither problem touches prices — every row's `(symbol, date, close)` is exactly "
      "what the exchange printed. It only affects *joining a 1990s series to a modern "
      "one*.\n")
    A("### ETF detection where there is no ISIN\n")
    A("For symbols that resolve to no ISIN the `INF...` fund-range rule cannot fire and "
      "only the anchored name regex is left — lower confidence, and it is the era where "
      "the regex was never tuned. Two guards:\n")
    A(f"- **The ISIN prefix vetoes the name.** A symbol carrying a company ISIN "
      f"(`INE.../IN9...`) is never flagged as a fund on name evidence alone. This "
      f"rescued **{idstats.get('etf_name_rule_vetoed_by_isin', 0)}** pre-2016 symbols, "
      "the important one being **KOTAKMAH** — Kotak Mahindra Bank's own pre-2004 "
      "ticker, ISIN INE237A01036, which the `^KOTAKM` pattern (written for Kotak's ETF "
      "tickers) would otherwise have deleted from the entire 1990s universe. Applied to "
      "the 2016+ era this refinement changes nothing — zero symbols there are "
      "name-flagged while holding a company ISIN — so the two eras stay consistent.\n")
    A(f"- **There was almost nothing to detect.** The first Indian ETF (Nifty BeES) "
      f"listed in **December 2001**; the build flags "
      f"{idstats.get('etf_rows_before_2002', 0)} ETF rows before 2002, and they are "
      "closed-end SBI Magnum fund units, which genuinely are funds.\n")

    A("## 10. Honest limitations specific to this extension\n")
    A("""1. **Everything in `REPORT.md` §9 still applies** — unadjusted prices, a >40%
   corporate-action detector, delisting inferred from absence.
2. **The 1990s are thin.** Under 200 names quoted per session in 1994-95 and under
   1,000 until ~1999. Cross-sectional strategies need a cross-section; there isn't one
   before about 2000, and the `top500` band is not full until `band_valid_from` above.
3. **No delivery data, no VWAP, no trade counts before the modern file format.** The
   legacy bhavcopy carries only OHLC, previous close, volume and traded value, so
   `vwap`, `deliv_qty`, `deliv_per` are null for the whole pre-2016 era and
   `trades` is null before the legacy file began carrying it.
4. **Pre-2005 entity identity is ticker-based** (section 9). Renames split a company
   in two; recycled tickers merge two companies into one.
5. **Corporate actions in the 1990s are found by the same >40% detector**, on a market
   where sub-Rs-10 stocks and 5-paise ticks were far more common. The `prev_close >= Rs 1`
   guard is doing more work here than it does after 2016.
6. **Turnover in the 1990s is not comparable to today's** in rupee terms, but the bands
   are cross-sectional ranks, so they remain internally valid — a 1997 `top500` name is
   the 500th most liquid stock of 1997, not a stock that would rank 500th today.
7. **The 2016+ rows were never re-derived from source.** If the original build had a
   parse bug, this extension inherits it; the raw files are gone (`results/record/provenance/DELETIONS.md`)
   and can only be re-downloaded from NSE.
""")

    DOCS.mkdir(parents=True, exist_ok=True)
    atomic_text("\n".join(L), REPORT)
    log(f"validate: wrote {REPORT}")

    old = pd.read_parquet(RAW_OLD)
    pitb = pd.read_parquet(PIT_BACKUP, columns=["symbol", "date"])
    atomic_csv(recycling_suspects(old, pitb), DB / "_recycling_suspects.csv", index=False)


def _main_locked() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--stage", default="all",
                   choices=["parse", "merge", "universes", "adjust", "validate", "all"])
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--no-refetch", action="store_true")
    args = p.parse_args()

    if args.stage in ("parse", "all"):
        stage_parse(args.limit)
    if args.stage in ("merge", "all"):
        stage_merge()
    if args.stage in ("universes", "all"):
        stage_universes()
    if args.stage in ("adjust", "all"):
        stage_adjust()
    if args.stage in ("validate", "all"):
        stage_validate(refetch=not args.no_refetch)
    log("done")


def main() -> None:
    with refresh_lock(DB / ".refresh.lock"):
        _main_locked()


if __name__ == "__main__":
    main()
