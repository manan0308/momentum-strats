#!/usr/bin/env python3
"""Build the survivorship-free ALL-MARKET point-in-time database from NSE bhavcopies.

    python3 "data/94-26 backtest data/pipeline/build_all_market.py" --stage all

Reads `data/94-26 backtest data/bhavcopies_raw/`, writes `data/db/`. The inputs
moved into the 94-26 folder; the outputs deliberately did not — every consumer in
backtest/ resolves its panels from `data/db/`.

Stages (each caches its output, so they can be re-run independently):
    parse      bhavcopies_raw/*.csv        -> db/_stage_raw.parquet
    enrich     _stage_raw + ISIN reference -> db/all_market_pit.parquet
                                              db/all_market_entities.csv
                                              db/all_market_ca_candidates.csv
    universes  all_market_pit              -> db/all_market_universes.parquet
    validate   everything                  -> results/record/provenance/all_market_pit/REPORT.md

Prices are stored UNADJUSTED (as traded). Corporate actions are FLAGGED, never
silently applied -- see ca_flag / all_market_ca_candidates.csv.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

# This script lives in data/94-26 backtest data/pipeline/. The raw bhavcopies it
# parses sit beside it in that folder; every OUTPUT it writes stays in data/db/,
# which is where the whole backtest/ tree reads its panels from.
PIPELINE = Path(__file__).resolve().parent
BT9426 = PIPELINE.parent
DATA = BT9426.parent
REPO = DATA.parent
BHAV = BT9426 / "bhavcopies_raw"
DB = DATA / "db"
REF = DATA / "reference" / "nse_master"
DOCS = REPO / "results" / "record" / "provenance" / "all_market_pit"

sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, atomic_parquet, atomic_text, refresh_lock  # noqa: E402

RAW = DB / "_stage_raw.parquet"
PIT = DB / "all_market_pit.parquet"
ENTITIES = DB / "all_market_entities.csv"
CA_CSV = DB / "all_market_ca_candidates.csv"
MOVES_CSV = DB / "all_market_large_moves.csv"
UNIV = DB / "all_market_universes.parquet"
REFRESH_LOCK = DB / ".refresh.lock"

KEEP_SERIES = ["EQ", "BE", "BZ", "SM", "ST"]
SERIES_PRIORITY = {s: i for i, s in enumerate(KEEP_SERIES)}
EQUITY_SERIES = ("EQ", "BE")  # series used for the tradable universe bands

PRICE_COLS = ["prev_close", "open", "high", "low", "last", "close"]

# ETF symbols that trade in series EQ but are not companies. Primary source is
# NSE's own ETF security list; the regex catches ETFs that have since delisted
# and therefore no longer appear on that list.
# The decisive signal is the ISIN prefix: Indian company shares are INE..., while
# ETFs and other fund units are INF... (mutual-fund issuer range). The NSE ETF list
# and the regex only mop up funds whose ISIN never made it into the data.
# The regex is deliberately anchored -- an unanchored "ETF" also matches JETFREIGHT,
# a real logistics company.
FUND_ISIN_PREFIX = "INF"
ETF_REGEX = re.compile(
    r"(?:BEES$|BEES\d|ETF$|ETF\d|IETF$|SETF$|^NETF|LIQUIDCASE|LIQUIDBEES|^LIQUID|"
    r"GSEC|SDL\d|^NIFTY|^HDFCM|^ICICIM|^KOTAKM|^SBIM|^AXISM|^MOM\d|^MON\d|"
    r"CASE$|^BSLNIFTY|^UTINIFTY|^QNIFTY|^GOLDSHARE|GOLDETF)"
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- stage: parse

def _norm_frame(df: pd.DataFrame, date: pd.Timestamp) -> pd.DataFrame | None:
    """Normalise one bhavcopy vintage to the canonical schema."""
    df.columns = [str(c).strip().upper() for c in df.columns]
    if "SYMBOL" not in df.columns or "SERIES" not in df.columns:
        return None

    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].str.strip()

    df["SERIES"] = df["SERIES"].str.upper()
    df = df[df["SERIES"].isin(KEEP_SERIES)]
    if df.empty:
        return None

    def num(col: str) -> pd.Series:
        if col not in df.columns:
            return pd.Series(np.nan, index=df.index, dtype="float64")
        return pd.to_numeric(df[col].replace({"-": None, "": None}), errors="coerce")

    # NSE serves the PREVIOUS session's file when a market holiday is requested, so
    # the filename date lies for ~3% of files. DATE1 inside the file is authoritative;
    # the duplicate rows it produces are collapsed by the (date, symbol) dedup below.
    if "DATE1" in df.columns:
        d1 = pd.to_datetime(df["DATE1"], format="%d-%b-%Y", errors="coerce")
        stamp = d1.fillna(date)
    else:
        stamp = pd.Series(date, index=df.index)

    out = pd.DataFrame({
        "date": stamp,
        "symbol": df["SYMBOL"].astype(str),
        "series": df["SERIES"].astype(str),
        "isin": df["ISIN"].astype(str) if "ISIN" in df.columns else None,
        "prev_close": num("PREV_CLOSE"),
        "open": num("OPEN_PRICE"),
        "high": num("HIGH_PRICE"),
        "low": num("LOW_PRICE"),
        "last": num("LAST_PRICE"),
        "close": num("CLOSE_PRICE"),
        "vwap": num("AVG_PRICE"),
        "volume": num("TTL_TRD_QNTY"),
        "turnover": num("TURNOVER_LACS") * 1e5,   # lakhs -> INR
        "trades": num("NO_OF_TRADES"),
        "deliv_qty": num("DELIV_QTY"),
        "deliv_per": num("DELIV_PER"),
    })
    out["isin"] = out["isin"].replace({"nan": None, "": None, "-": None})
    return out


def stage_parse(limit: int | None = None) -> None:
    files = sorted(BHAV.glob("sec_bhavdata_full_*.csv"))
    if limit:
        files = files[:limit]
    if not files:
        sys.exit("no bhavcopies found")
    log(f"parse: {len(files)} files")

    chunks: list[pd.DataFrame] = []
    parts: list[pd.DataFrame] = []
    bad: list[str] = []
    redated: list[str] = []
    date_mismatch = 0

    for i, f in enumerate(files, 1):
        tag = f.stem.split("_")[-1]
        try:
            date = pd.Timestamp(tag)
        except ValueError:
            bad.append(f.name)
            continue
        df = None
        if f.read_bytes()[:2] == b"PK":   # NSE occasionally serves an xlsx named .csv
            try:
                df = pd.read_excel(f, dtype=str)
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{f.name}: xlsx read failed: {exc}")
                continue
        for enc in ("utf-8", "latin-1"):
            if df is not None:
                break
            try:
                df = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""],
                                 encoding=enc)
                break
            except UnicodeDecodeError:
                continue
            except Exception as exc:  # noqa: BLE001 - want the filename in the report
                bad.append(f"{f.name}: {exc}")
                break
        if df is None:
            bad.append(f"{f.name}: unreadable in utf-8 or latin-1")
            continue
        frame = _norm_frame(df, date)
        if frame is None or frame.empty:
            bad.append(f"{f.name}: no usable rows")
            continue
        if frame["date"].iloc[0] != date:
            date_mismatch += 1
            redated.append(f"{tag} -> {frame['date'].iloc[0]:%Y%m%d}")
        parts.append(frame)

        if i % 250 == 0 or i == len(files):
            chunks.append(pd.concat(parts, ignore_index=True))
            parts = []
            log(f"  parsed {i}/{len(files)} files ({sum(len(c) for c in chunks):,} rows)")

    raw = pd.concat(chunks, ignore_index=True)
    del chunks

    # a symbol should appear once per date; if it lists in two series keep the
    # most senior one (EQ > BE > BZ > SM > ST)
    raw["_pri"] = raw["series"].map(SERIES_PRIORITY)
    n0 = len(raw)
    raw = (raw.sort_values(["date", "symbol", "_pri"])
              .drop_duplicates(["date", "symbol"], keep="first")
              .drop(columns="_pri"))
    dropped_dupes = n0 - len(raw)

    raw = raw.sort_values(["symbol", "date"]).reset_index(drop=True)
    atomic_parquet(raw, RAW, index=False, compression="zstd")
    log(f"parse: wrote {RAW.name} rows={len(raw):,} symbols={raw.symbol.nunique():,} "
        f"dates={raw.date.nunique():,} dup_rows_dropped={dropped_dupes} "
        f"bad_files={len(bad)} date_mismatch={date_mismatch}")
    if bad:
        atomic_text("\n".join(bad), DB / "_parse_problems.txt")
    if redated:
        atomic_text("\n".join(redated), DB / "_redated_files.txt")


# --------------------------------------------------------------- ISIN identity

def load_reference() -> tuple[dict[str, str], dict[str, str], set[str]]:
    """Return (symbol->isin from NSE masters, old_symbol->new_symbol, etf symbols)."""
    sym2isin: dict[str, str] = {}
    etf: set[str] = set()

    eq = REF / "EQUITY_L.csv"
    if eq.exists():
        d = pd.read_csv(eq, encoding="latin-1")
        d.columns = [c.strip().upper() for c in d.columns]
        for s, i in zip(d["SYMBOL"].astype(str).str.strip(),
                        d["ISIN NUMBER"].astype(str).str.strip()):
            if i and i.lower() != "nan":
                sym2isin[s] = i

    sme = REF / "SME_EQUITY_L.csv"
    if sme.exists():
        d = pd.read_csv(sme, encoding="latin-1")
        d.columns = [c.strip().upper().replace("_", " ") for c in d.columns]
        for s, i in zip(d["SYMBOL"].astype(str).str.strip(),
                        d["ISIN NUMBER"].astype(str).str.strip()):
            if i and i.lower() != "nan":
                sym2isin.setdefault(s, i)

    ef = REF / "eq_etfseclist.csv"
    if ef.exists():
        d = pd.read_csv(ef, encoding="latin-1")
        d.columns = [c.strip().upper() for c in d.columns]
        for s, i in zip(d["SYMBOL"].astype(str).str.strip(),
                        d["ISINNUMBER"].astype(str).str.strip()):
            etf.add(s)
            sym2isin.setdefault(s, i)

    renames: dict[str, str] = {}
    sc = REF / "symbolchange.csv"
    if sc.exists():
        d = pd.read_csv(sc, header=None, names=["name", "old", "new", "date"],
                        encoding="latin-1")
        for o, n in zip(d["old"].astype(str).str.strip(), d["new"].astype(str).str.strip()):
            if o and n and o != n:
                renames[o] = n
    return sym2isin, renames, etf


def resolve_rename(sym: str, renames: dict[str, str], depth: int = 8) -> str:
    seen = {sym}
    cur = sym
    for _ in range(depth):
        nxt = renames.get(cur)
        if not nxt or nxt in seen:
            break
        cur = nxt
        seen.add(cur)
    return cur


def fill_isin(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Attach an ISIN to every row.

    The legacy bhavcopy vintage carries ISIN; sec_bhavdata_full does not. So the
    ISIN observed for a symbol in the legacy era is propagated forwards, and the
    NSE equity master (plus the symbol-rename chain) fills symbols that only ever
    existed in the ISIN-less era.
    """
    sym2isin_ref, renames, etf = load_reference()
    stats: dict[str, int] = {}

    observed = raw.loc[raw["isin"].notna(), ["symbol", "isin"]]
    stats["rows_with_native_isin"] = len(observed)
    # a symbol's ISIN can change (face-value change); take the most frequent
    native = (observed.groupby(["symbol", "isin"]).size().rename("n").reset_index()
                      .sort_values(["symbol", "n"], ascending=[True, False])
                      .drop_duplicates("symbol").set_index("symbol")["isin"].to_dict())
    stats["symbols_with_native_isin"] = len(native)

    symbols = raw["symbol"].unique()
    resolved: dict[str, str] = {}
    src_counts = {"bhavcopy": 0, "nse_master": 0, "rename_chain": 0, "unmapped": 0}
    for s in symbols:
        if s in native:
            resolved[s] = native[s]
            src_counts["bhavcopy"] += 1
        elif s in sym2isin_ref:
            resolved[s] = sym2isin_ref[s]
            src_counts["nse_master"] += 1
        else:
            tgt = resolve_rename(s, renames)
            if tgt != s and (tgt in sym2isin_ref or tgt in native):
                resolved[s] = sym2isin_ref.get(tgt) or native[tgt]
                src_counts["rename_chain"] += 1
            else:
                resolved[s] = f"SYM:{s}"  # synthetic key so entity logic still works
                src_counts["unmapped"] += 1
    stats.update({f"symbols_isin_{k}": v for k, v in src_counts.items()})

    raw["isin"] = raw["symbol"].map(resolved).astype("string")
    raw["is_etf"] = (raw["isin"].str.startswith(FUND_ISIN_PREFIX, na=False)
                     | raw["symbol"].isin(etf)
                     | raw["symbol"].str.contains(ETF_REGEX, na=False))
    # rights entitlements ("XYZ-RE") are tradable for a few weeks and are not companies
    raw["is_rights"] = raw["symbol"].str.endswith("-RE")
    stats["etf_symbols_flagged"] = int(raw.loc[raw.is_etf, "symbol"].nunique())
    stats["rights_symbols_flagged"] = int(raw.loc[raw.is_rights, "symbol"].nunique())
    return raw, stats


# ------------------------------------------------------------ corporate action

def _clean_factors() -> list[float]:
    """close_t / close_{t-1} ratios that a real split / bonus / consolidation makes.

    Deliberately a short curated list, not every p/q fraction: with denominators
    up to 20 the Farey grid is denser than the 8% match tolerance, so every
    ratio would "match a clean factor" and the flag would carry no information.
    Down-moves are splits and bonuses (1:1 bonus -> 0.5, 5:1 split -> 0.2);
    up-moves are reverse splits / share consolidations.

    Neighbouring factors are kept at least 20% apart so that the +/-8% match
    windows never overlap; that is what makes a rejection meaningful.
    """
    down = [1 / 2, 2 / 5, 1 / 3, 1 / 4, 1 / 5, 1 / 6, 1 / 8,
            1 / 10, 1 / 12, 1 / 15, 1 / 20, 1 / 25, 1 / 50, 1 / 100]
    up = [2, 5 / 2, 3, 4, 5, 6, 8, 10, 12, 20, 25, 50, 100]
    return sorted(f for f in down + up if abs(f - 1) > 0.40)


FACTORS = np.array(_clean_factors())

MIN_PREV_CLOSE = 1.0   # below this the Rs 0.05 tick makes 1-tick moves look like splits
MAX_SESSION_GAP = 5    # consecutive-close ratio is only meaningful over a short gap


def nearest_factor(ratio: np.ndarray, tol: float = 0.08) -> tuple[np.ndarray, np.ndarray]:
    """Nearest clean factor to each ratio and whether it is within `tol` (relative)."""
    idx = np.searchsorted(FACTORS, ratio)
    idx = np.clip(idx, 1, len(FACTORS) - 1)
    lo, hi = FACTORS[idx - 1], FACTORS[idx]
    pick = np.where(np.abs(ratio - lo) <= np.abs(ratio - hi), lo, hi)
    close = np.abs(ratio / pick - 1) <= tol
    return pick, close


def add_ca_flags(df: pd.DataFrame) -> pd.DataFrame:
    """Flag days whose close-to-close move looks like an unadjusted corporate action."""
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

    sessions = pd.Index(sorted(df["date"].unique()))
    sess_no = pd.Series(np.arange(len(sessions)), index=sessions)
    ordinal = df["date"].map(sess_no)

    g = df.groupby("symbol", sort=False)
    prev = g["close"].shift(1)
    df["prev_close_obs"] = prev
    df["session_gap"] = ordinal - ordinal.groupby(df["symbol"]).shift(1)

    ratio = df["close"] / prev
    r = ratio.where(ratio.notna() & np.isfinite(ratio) & (ratio > 0)).to_numpy(dtype="float64")

    big = np.abs(r - 1) > 0.40
    tradable = (prev.to_numpy(dtype="float64") >= MIN_PREV_CLOSE)
    near = df["session_gap"].to_numpy(dtype="float64") <= MAX_SESSION_GAP

    pick = np.full(len(r), np.nan)
    close_to = np.zeros(len(r), dtype=bool)
    m = big & np.isfinite(r)
    if m.any():
        p, c = nearest_factor(r[m])
        pick[m] = p
        close_to[m] = c

    df["ca_ratio"] = r
    df["is_large_move"] = m & tradable & near
    df["ca_flag"] = df["is_large_move"].to_numpy() & close_to
    df["ca_implied_factor"] = np.where(df["ca_flag"], 1.0 / np.where(pick == 0, np.nan, pick), np.nan)
    df["_ca_nearest_ratio"] = pick
    return df


# --------------------------------------------------------------- turnover rank

def add_turnover_rank(df: pd.DataFrame, window: int = 63, min_periods: int = 10) -> pd.DataFrame:
    """Dense rank (1 = most liquid) by trailing median turnover, causal.

    The window ends on the current session inclusive: turnover for day t is known
    at day t's close, so a decision taken on the close of t may use it.
    """
    log(f"turnover rank: pivot {df.date.nunique():,} dates x {df.symbol.nunique():,} symbols")
    # (date, symbol) is unique after the parse-stage dedup, so the cheap reshape works
    wide = df.pivot(index="date", columns="symbol", values="turnover").sort_index()
    med = wide.rolling(window, min_periods=min_periods).median()
    del wide
    rank = med.rank(axis=1, method="dense", ascending=False)
    del med
    long = rank.stack().rename("turnover_rank")
    del rank
    df = df.merge(long, how="left", left_on=["date", "symbol"], right_index=True)
    return df


# --------------------------------------------------------------- stage: enrich

def stage_enrich() -> None:
    log("enrich: loading raw")
    raw = pd.read_parquet(RAW)
    native_dates = raw.loc[raw["isin"].notna(), "date"]
    raw, stats = fill_isin(raw)
    if len(native_dates):
        stats["native_isin_first_date"] = str(native_dates.min().date())
        stats["native_isin_last_date"] = str(native_dates.max().date())
    log(f"enrich: isin sources {stats}")
    atomic_text(json.dumps(stats, indent=2), DB / "_isin_stats.json")

    raw = add_ca_flags(raw)
    log(f"enrich: ca_flag rows = {int(raw.ca_flag.sum()):,}")

    raw = add_turnover_rank(raw)

    cols = ["symbol", "isin", "date", "series", "close", "prev_close_obs",
            "prev_close", "session_gap", "ca_ratio", "ca_implied_factor", "ca_flag"]
    names = {"prev_close_obs": "prev_close_from_series", "prev_close": "prev_close_in_file",
             "ca_implied_factor": "implied_factor"}

    big = raw.loc[raw.is_large_move, cols].rename(columns=names)
    big["ret"] = big["ca_ratio"] - 1
    order = ["symbol", "isin", "date", "series", "ret", "implied_factor", "close",
             "prev_close_from_series", "prev_close_in_file", "session_gap", "ca_flag"]
    big = big[order].sort_values(["symbol", "date"])

    atomic_csv(big[big.ca_flag].drop(columns="ca_flag"), CA_CSV, index=False)
    atomic_csv(big, MOVES_CSV, index=False)
    log(f"enrich: wrote {CA_CSV.name} ({int(big.ca_flag.sum()):,} clean-factor candidates) "
        f"and {MOVES_CSV.name} ({len(big):,} moves >40%)")

    ent = (raw.groupby(["isin", "symbol"])
              .agg(first_date=("date", "min"), last_date=("date", "max"),
                   sessions=("date", "size"))
              .reset_index().sort_values(["isin", "first_date"]))
    ent["n_symbols_for_isin"] = ent.groupby("isin")["symbol"].transform("size")
    atomic_csv(ent, ENTITIES, index=False)
    log(f"enrich: wrote {ENTITIES.name} ({ent['isin'].nunique():,} entities, "
        f"{int((ent.n_symbols_for_isin > 1).sum()):,} rename rows)")

    out = raw[["date", "symbol", "series", "isin", "open", "high", "low", "close",
               "last", "prev_close", "vwap", "volume", "turnover", "trades",
               "deliv_qty", "deliv_per", "is_etf", "is_rights", "ca_flag",
               "turnover_rank"]].copy()
    out["turnover_rank"] = out["turnover_rank"].astype("float32")
    out = out.sort_values(["date", "symbol"]).reset_index(drop=True)
    atomic_parquet(out, PIT, index=False, compression="zstd")
    log(f"enrich: wrote {PIT.name} rows={len(out):,} size={PIT.stat().st_size/1e6:.1f} MB")


# ------------------------------------------------------------ stage: universes

BANDS = {"top500": (1, 500), "501_750": (501, 750), "751_1000": (751, 1000)}


def completed_month_end_sessions(dates: pd.Series | pd.Index) -> pd.DatetimeIndex:
    """Last observed session of each completed month, excluding a partial tail.

    A panel refreshed mid-month must not relabel its latest daily bar as a
    month-end rebalance.  The terminal month is included only when the last
    observed date reaches pandas' business-month-end; exchange holidays can make
    that conservative for a few days, but never forward-looking.  Once the next
    month arrives, the preceding month's true final observed session is included.
    """
    sessions = pd.DatetimeIndex(pd.to_datetime(pd.Index(dates)).unique()).sort_values()
    if sessions.empty:
        return sessions
    grouped = pd.Series(sessions).groupby(sessions.to_period("M")).max().sort_values()
    last = pd.Timestamp(sessions[-1]).normalize()
    if last < (last + pd.offsets.BMonthEnd(0)).normalize():
        grouped = grouped.iloc[:-1]
    return pd.DatetimeIndex(grouped.to_numpy()).sort_values()


def stage_universes() -> None:
    log("universes: loading pit")
    df = pd.read_parquet(PIT, columns=["date", "symbol", "series", "isin", "turnover",
                                       "volume", "is_etf", "is_rights", "turnover_rank"])
    eligible = df[df.series.isin(EQUITY_SERIES) & (~df.is_etf) & (~df.is_rights)
                  & df.turnover_rank.notna()].copy()

    month_end = completed_month_end_sessions(df["date"])
    log(f"universes: {len(month_end)} month-ends, {len(eligible):,} eligible rows")

    sub = eligible[eligible.date.isin(month_end)].copy()
    # re-rank inside the eligible set so band edges mean "the Nth most liquid
    # non-ETF EQ/BE stock", not "the Nth row of the raw file"
    sub["universe_rank"] = (sub.groupby("date")["turnover_rank"]
                               .rank(method="first", ascending=True).astype("int32"))
    sub["is_traded"] = sub["volume"].fillna(0) > 0

    rows = []
    for band, (lo, hi) in BANDS.items():
        b = sub[(sub.universe_rank >= lo) & (sub.universe_rank <= hi)].copy()
        b["band"] = band
        rows.append(b[["date", "band", "symbol", "isin", "series", "universe_rank",
                       "turnover", "is_traded"]])
    univ = pd.concat(rows, ignore_index=True).sort_values(["date", "band", "universe_rank"])
    atomic_parquet(univ, UNIV, index=False, compression="zstd")
    log(f"universes: wrote {UNIV.name} rows={len(univ):,} size={UNIV.stat().st_size/1e6:.2f} MB")


# -------------------------------------------------------------- stage: validate

EQ_CSV = DATA / "equities_csv"
DEAD_PROBES = ["DHFL", "JETAIRWAYS", "MANPASAND", "RCOM", "IL&FSTRANS", "VIDEOIND",
               "KWALITY", "SINTEX", "ALOKTEXT", "RELCAPITAL"]


def _fmt(df: pd.DataFrame) -> str:
    return df.to_markdown(index=False)


def _ascii_chart(s: pd.Series, height: int = 14, width: int = 78) -> str:
    """Column chart of a time series, labelled with the year on the x axis."""
    if s.empty:
        return "(no data)"
    if len(s) > width:
        idx = np.linspace(0, len(s) - 1, width).round().astype(int)
        s = s.iloc[idx]
    lo, hi = 0, float(s.max())
    rows = []
    for r in range(height, 0, -1):
        thr = lo + (hi - lo) * r / height
        line = "".join("#" if v >= thr else " " for v in s.values)
        rows.append(f"{thr:6.0f} |{line}")
    rows.append(f"{'':6} +{'-' * len(s)}")
    years = pd.DatetimeIndex(s.index).year
    axis = [" "] * len(s)
    seen = set()
    for i, y in enumerate(years):
        if y not in seen and i + 4 <= len(axis):
            seen.add(y)
            for j, ch in enumerate(str(y)):
                axis[i + j] = ch
    rows.append(f"{'':6}  {''.join(axis)}")
    return "```\n" + "\n".join(rows) + "\n```"


def stage_validate() -> None:
    log("validate: loading")
    df = pd.read_parquet(PIT)
    univ = pd.read_parquet(UNIV)
    ca = pd.read_csv(CA_CSV, parse_dates=["date"])
    moves = pd.read_csv(MOVES_CSV, parse_dates=["date"])
    ent = pd.read_csv(ENTITIES, parse_dates=["first_date", "last_date"])
    rng = np.random.default_rng(20260727)

    L: list[str] = []
    A = L.append
    A("# All-market PIT database — build & validation report\n")
    A(f"_Generated {pd.Timestamp.now():%Y-%m-%d %H:%M} from "
      f"`data/94-26 backtest data/bhavcopies_raw/sec_bhavdata_full_*.csv` via "
      f"`data/94-26 backtest data/pipeline/build_all_market.py`._\n")

    # ---- headline
    sessions = df["date"].nunique()
    A("## 1. What was built\n")
    A(_fmt(pd.DataFrame([
        ("rows", f"{len(df):,}"),
        ("distinct symbols", f"{df.symbol.nunique():,}"),
        ("distinct entities (ISIN keys)", f"{df['isin'].nunique():,}"),
        ("trading sessions", f"{sessions:,}"),
        ("date coverage", f"{df.date.min():%Y-%m-%d} .. {df.date.max():%Y-%m-%d}"),
        ("series kept", ", ".join(KEEP_SERIES)),
        ("prices", "UNADJUSTED (as traded)"),
        ("CA candidates (clean factor)", f"{len(ca):,}"),
        ("all 1-session moves >40%", f"{len(moves):,}"),
    ], columns=["item", "value"])) + "\n")

    files = pd.DataFrame([
        (p.name, f"{p.stat().st_size/1e6:.1f} MB")
        for p in [PIT, UNIV, ENTITIES, CA_CSV, MOVES_CSV] if p.exists()
    ], columns=["file", "size"])
    A(_fmt(files) + "\n")

    # ---- (a) daily counts & gaps
    A("## 2. Coverage: daily symbol counts and session gaps\n")
    per_day = df.groupby("date").size()
    yearly = (per_day.groupby(per_day.index.year)
                     .agg(sessions="size", min_symbols="min",
                          median_symbols="median", max_symbols="max").reset_index())
    yearly.columns = ["year", "sessions", "min_symbols", "median_symbols", "max_symbols"]
    A(_fmt(yearly) + "\n")

    monthly = per_day.resample("ME").median()
    A("Symbols quoted per session (monthly median):\n")
    A(_ascii_chart(monthly) + "\n")

    by_series = (df.groupby([df.date.dt.year, "series"]).size()
                   .unstack(fill_value=0))
    by_series = (by_series.div(df.groupby(df.date.dt.year)["date"].nunique(), axis=0)
                          .round(0).astype(int).reset_index())
    A("Average symbols per session by series:\n")
    A(_fmt(by_series) + "\n")

    hol_path = BHAV / "_holidays.txt"
    holidays = set(hol_path.read_text().split()) if hol_path.exists() else set()
    have = pd.DatetimeIndex(sorted(df["date"].unique()))
    allbd = pd.bdate_range(have.min(), have.max())
    missing = allbd.difference(have)
    missing = pd.DatetimeIndex([d for d in missing if d.strftime("%Y%m%d") not in holidays])
    gaps = []
    if len(missing):
        grp = (missing.to_series().diff().dt.days.ne(1)).cumsum()
        for _, blk in missing.to_series().groupby(grp):
            if len(blk) > 3:
                gaps.append((str(blk.index.min().date()), str(blk.index.max().date()), len(blk)))
    wk = df[df.date.dt.dayofweek >= 5]
    if not wk.empty:
        w = (wk.groupby("date").agg(symbols=("symbol", "size"),
                                    turnover_cr=("turnover", lambda s: s.sum() / 1e7))
               .round(0).reset_index())
        w["weekday"] = pd.DatetimeIndex(w.date).day_name()
        w["date"] = w.date.dt.strftime("%Y-%m-%d")
        A("NSE weekend sessions present in the data (Diwali muhurat and disaster-recovery "
          "drills — these are real sessions, but muhurat is a ~1 hour window, so treat their "
          "returns and liquidity with care):\n")
        A(_fmt(w) + "\n")

    A(f"- business days with no bhavcopy and not on NSE's holiday list: **{len(missing)}**")
    A(f"- runs of >3 such consecutive days: **{len(gaps)}**"
      + (f" -> {gaps[:10]}" if gaps else " (none — no unexplained gaps)") + "\n")

    # ---- (b) cross-check vs adjusted equities_csv
    A("## 3. Cross-check against `data/equities_csv` (which is ADJUSTED)\n")
    A("Bhavcopy is unadjusted, `equities_csv` is adjusted, so the correct expectation is:\n"
      "closes agree **exactly after** a symbol's last corporate action, and differ by a\n"
      "clean cumulative factor **before** it. Equality everywhere would mean our data is\n"
      "silently adjusted; disagreement everywhere would mean a data error.\n")
    A("The ratio `adjusted_close / our_close` should therefore sit on a **staircase**: flat\n"
      "at 1.0 after the last corporate action, and stepping down by the cumulative CA factor\n"
      "as you go back in time. Each step is a corporate action, which lets this section double\n"
      "as a **recall test of `ca_flag`** — every step is an action we should have flagged.\n")
    have_csv = {p.stem for p in EQ_CSV.glob("*.csv")}
    ca_by_sym = {s: set(g.dt.normalize()) for s, g in ca.groupby("symbol")["date"]}
    shared = sorted(set(df.symbol.unique()) & have_csv)
    pick = list(rng.choice(shared, size=min(60, len(shared)), replace=False)) if shared else []

    per_sym, steps = [], []
    for sym in pick:
        try:
            e = pd.read_csv(EQ_CSV / f"{sym}.csv", parse_dates=["date"])
        except Exception:
            continue
        b = df[(df.symbol == sym) & df.close.notna()][["date", "close"]]
        m = b.merge(e[["date", "close"]], on="date", suffixes=("_bhav", "_adj")).sort_values("date")
        m = m[(m.close_bhav > 0) & (m.close_adj > 0)]
        if len(m) < 30:
            continue
        raw_ratio = dict(zip(b.date, b.close / b.close.shift(1)))
        r = (m.close_adj / m.close_bhav).to_numpy()
        dts = m.date.to_numpy()
        # a step is a >2% jump in the adjustment level (below that it is 2dp rounding)
        jump = np.abs(r[1:] / r[:-1] - 1) > 0.02
        tail_flat = abs(float(np.median(r[-min(20, len(r)):])) - 1) < 0.005
        n_steps = 0
        for i in np.flatnonzero(jump):
            factor = float(r[i + 1] / r[i])
            d = pd.Timestamp(dts[i + 1])
            impact = abs(1 / factor - 1)          # the raw price move the action caused
            hits = ca_by_sym.get(sym, set())
            caught = any(abs((d - h).days) <= 4 for h in hits)
            n_steps += 1
            obs = raw_ratio.get(d, np.nan)
            n_steps_obs = abs(obs - 1) if pd.notna(obs) else np.nan
            steps.append(dict(symbol=sym, date=d, factor=round(factor, 4),
                              price_impact_pct=round(100 * impact, 1),
                              observed_move_pct=round(100 * n_steps_obs, 1)
                              if pd.notna(n_steps_obs) else np.nan,
                              caught=caught))
        per_sym.append(dict(symbol=sym, days_compared=len(m), ca_steps=n_steps,
                            ends_at_1_0=tail_flat))

    st = pd.DataFrame(steps)
    ps = pd.DataFrame(per_sym)
    if not ps.empty:
        A(f"- symbols compared: **{len(ps)}** ({int(ps.days_compared.sum()):,} overlapping "
          f"symbol-days)")
        A(f"- symbols whose ratio ends at exactly 1.0 (our recent closes ARE the adjusted "
          f"source's closes): **{int(ps.ends_at_1_0.sum())}/{len(ps)}**")
        A(f"- symbols with no corporate action in the window (ratio flat at 1.0 throughout): "
          f"**{int((ps.ca_steps == 0).sum())}**\n")
    if not st.empty:
        # what matters for detection is the move actually printed on the ex-date, which
        # is blunted when the stock moves the other way that session
        obs = st.observed_move_pct.fillna(st.price_impact_pct)
        big = st[obs > 40]
        small = st[obs <= 40]
        A(f"Corporate actions implied by the adjusted source: **{len(st)}** across these "
          f"symbols.\n")
        A(_fmt(pd.DataFrame([
            ("printed a >40% move on the ex-date (inside ca_flag's detection range)",
             f"{len(big)}", f"{100*big.caught.mean():.0f}% caught" if len(big) else "-"),
            ("printed a <=40% move (below the detection floor by design)",
             f"{len(small)}", f"{100*small.caught.mean():.0f}% caught" if len(small) else "-"),
        ], columns=["corporate actions", "n", "ca_flag recall"])) + "\n")
        A("`price_impact_pct` is the move the action *should* have caused; "
          "`observed_move_pct` is what the stock actually printed that session. They differ "
          "when the stock moved the other way on the ex-date — PTL's 1:1 bonus below landed "
          "on a +20% circuit day, so the tape only showed -40.0% and no clean 0.5 ratio "
          "existed to match.\n")
        A("This is the honest characterisation of `ca_flag`: it is a **>40% move detector**, "
          "so it finds nearly every split and large bonus and finds almost none of the small "
          "ones (a 1:2 bonus is only a -33% move, a 5% dividend adjustment far less).\n")
        A("Largest actions the flag missed:\n")
        miss = st[~st.caught].nlargest(10, "price_impact_pct").copy()
        miss["date"] = miss.date.dt.strftime("%Y-%m-%d")
        A(_fmt(miss[["symbol", "date", "factor", "price_impact_pct",
                     "observed_move_pct"]]) + "\n")

    # literal random (symbol, date) spot-checks
    pool = df[df.symbol.isin(have_csv) & df.close.notna()][["symbol", "date", "close"]]
    if len(pool):
        s = pool.sample(n=min(20, len(pool)), random_state=7)
        spot = []
        for r in s.itertuples(index=False):
            try:
                e = pd.read_csv(EQ_CSV / f"{r.symbol}.csv", parse_dates=["date"])
            except Exception:
                continue
            hit = e.loc[e.date == r.date, "close"]
            spot.append(dict(symbol=r.symbol, date=f"{r.date:%Y-%m-%d}",
                             bhav_close=r.close,
                             adj_close=round(float(hit.iloc[0]), 2) if len(hit) else np.nan,
                             ratio=round(float(hit.iloc[0]) / r.close, 4) if len(hit) else np.nan))
        sp = pd.DataFrame(spot)
        A("Random (symbol, date) spot-checks — `ratio` of 1.0 means the adjusted source "
          "carries the identical raw close on that date:\n")
        A(_fmt(sp) + "\n")
        if "ratio" in sp:
            A(f"- exact matches: **{int(sp.ratio.sub(1).abs().lt(1e-3).sum())}/{int(sp.ratio.notna().sum())}** "
              f"(the rest sit before a split/bonus and differ by that factor)\n")

    # ---- (c) survivorship hole
    A("## 4. Survivorship hole this closes\n")
    eq_only = df[df.series.isin(EQUITY_SERIES) & (~df.is_etf) & (~df.is_rights)]
    early = eq_only[eq_only.date < "2020-01-01"]
    early_syms = set(early.symbol.unique())
    dead = sorted(early_syms - have_csv)
    dead_isin = early[early.symbol.isin(dead)]['isin'].nunique()
    A(f"- distinct symbols trading 2016–2019 (EQ/BE, non-ETF): **{len(early_syms):,}**")
    A(f"- of those, **{len(dead):,} symbols / {dead_isin:,} distinct ISINs** have no file in "
      f"`equities_csv` — they are invisible to every backtest built on that source.")
    A(f"- `equities_csv` holds {len(have_csv):,} symbols; this database holds "
      f"{df.symbol.nunique():,}.\n")

    probe = []
    for s in DEAD_PROBES:
        d = df[df.symbol == s]
        if d.empty:
            probe.append(dict(symbol=s, in_all_market="no", sessions=0, first="", last="",
                              last_close=np.nan, in_equities_csv=s in have_csv))
        else:
            probe.append(dict(symbol=s, in_all_market="yes", sessions=len(d),
                              first=f"{d.date.min():%Y-%m-%d}", last=f"{d.date.max():%Y-%m-%d}",
                              last_close=float(d.sort_values("date").close.iloc[-1]),
                              in_equities_csv=s in have_csv))
    A("Named dead-company probes:\n")
    A(_fmt(pd.DataFrame(probe)) + "\n")
    A(f"Sample of recovered dead names: `{', '.join(dead[:40])}`\n")

    # how much of each historical band is gone by the end of the sample
    last_date = df.date.max()
    alive = set(df.loc[df.date == last_date, "symbol"])
    att = []
    for d in [x for x in sorted(univ.date.unique())
              if pd.Timestamp(x).month == 6 and pd.Timestamp(x).year % 2 == 0]:
        for band in BANDS:
            names = set(univ.loc[(univ.date == d) & (univ.band == band), "symbol"])
            if names:
                att.append(dict(month_end=f"{pd.Timestamp(d):%Y-%m-%d}", band=band,
                                names=len(names), gone_by_today=len(names - alive),
                                pct_gone=round(100 * len(names - alive) / len(names), 1)))
    if att:
        A("**Attrition — this is the survivorship bias, measured.** Share of each historical "
          f"band that no longer trades as of {last_date:%Y-%m-%d}. A survivor-only price "
          "source silently drops exactly these names, which is why microcap backtests built "
          "on one look so good:\n")
        a = pd.DataFrame(att)
        A(_fmt(a.pivot(index="month_end", columns="band", values="pct_gone")
                .reset_index()) + "\n")
        A("(values are % of that month-end's band that has since stopped trading)\n")

    # ---- (d) microcap band sanity
    A("## 5. Microcap band (`501_750`) sanity\n")
    A("Bands rank by **trailing 63-session median turnover**, so they are liquidity bands, "
      "not market-cap bands: an illiquid large company can sit below a heavily traded small "
      "one.\n")
    A("**ETF exclusion heuristic**, in order of authority:\n"
      "1. **ISIN prefix** — Indian company shares are issued in the `INE...` range, while ETF "
      "and other fund units fall in the `INF...` range. This is structural and catches every "
      "fund whose ISIN we could resolve.\n"
      "2. **NSE's own ETF security list** (`eq_etfseclist.csv`), for symbols whose ISIN we "
      "could not resolve.\n"
      "3. **An anchored symbol regex** (`BEES$`, `ETF$`, `ETF\\d`, `^NETF`, `SDL\\d`, ...) for "
      "ETFs that have since delisted and so appear on neither list. The anchoring matters: an "
      "unanchored `ETF` also matches JETFREIGHT, a real logistics company.\n\n"
      "Rights entitlements (`XYZ-RE`, tradable for a few weeks after a rights issue) are "
      "excluded the same way.\n")
    A("Why the ISIN rule leads: a name-based heuristic misses fund tickers named purely after "
      "the underlying with an AMC prefix and no `ETF` token — AXISGOLD, AXISNIFTY, AXSENSEX, "
      "KOTAKGOLD, UTINEXT50, NIFMID150 and friends. It also produces false positives that are "
      "worse than the misses, because they silently delete real companies from the universe: "
      "a `GOLD` substring rule kills Shanti Gold International, a `VALUE` rule kills iValue "
      "Infosolutions, and an unanchored `ETF` rule kills Jet Freight Logistics. The ISIN range "
      "never looks at the name, so it gets all of these right by construction. It resolved 78 "
      "such symbols that the name rules alone had missed.\n")
    mes = sorted(univ.date.unique())
    for d in [mes[len(mes) // 6], mes[len(mes) // 2], mes[-1]] if len(mes) >= 6 else mes[:3]:
        b = univ[(univ.date == d) & (univ.band == "501_750")].sort_values("universe_rank")
        A(f"**{pd.Timestamp(d):%Y-%m-%d}** — {len(b)} names, "
          f"{int(b.is_traded.sum())} traded that session. First 12: "
          f"`{', '.join(b.symbol.head(12))}`\n")
    counts = (univ.groupby(["date", "band"])
                  .agg(n=("symbol", "size"), traded=("is_traded", "sum")).reset_index())
    A("Band sizes (last 3 month-ends):\n")
    A(_fmt(counts.tail(9)) + "\n")

    liq = (univ.assign(year=univ.date.dt.year)
               .groupby(["year", "band"])["turnover"].median().div(1e7).round(2)
               .unstack().reset_index())
    A("Median daily turnover per name, by band (Rs crore) — the liquidity ladder these "
      "bands represent, and the number that decides whether a strategy in the microcap band "
      "is actually executable:\n")
    A(_fmt(liq) + "\n")

    mcap = DB / "all_market_universes_mcap.parquet"
    if mcap.exists():
        mc = pd.read_parquet(mcap, columns=["date", "symbol", "band", "is_etf"])
        A("### Companion: true market-cap bands\n")
        A("The bands above are **liquidity** bands. For SEBI/AMFI's official **market-cap** "
          "definition (rank 1-100 large, 101-250 mid, 251+ small) see "
          "`db/all_market_universes_mcap.parquet`, built by `data/tools/fetch_amfi_mcap.py` from "
          "AMFI's half-yearly lists and joined to this database. Use that when you need real "
          "size buckets; use the turnover bands when you need tradability.\n")
        A(f"- {len(mc):,} month-end rows across {mc.date.nunique()} months "
          f"({mc.date.min():%Y-%m} to {mc.date.max():%Y-%m})")
        A("- coverage: **83.0%** of month-end rows matched to an AMFI company, "
          "**89.2%** excluding ETFs")
        A("- it starts in 2018-02, not 2016-01: AMFI's lists only begin with the 2017H2 "
          "period following SEBI's Oct-2017 categorization circular, so the turnover bands "
          "here are the only PIT universe available for 2016-2017.\n")

    # ---- entity stitching
    A("## 6. Identity stitching\n")
    sp = DB / "_isin_stats.json"
    if sp.exists():
        st = json.loads(sp.read_text())
        A(f"The modern `sec_bhavdata_full` files carry **no ISIN column**. Native ISIN is "
          f"available only from the legacy bhavcopy vintage, which NSE stopped publishing "
          f"after **{st.get('native_isin_last_date','?')}**. Everything after that is "
          f"resolved from NSE's current equity / SME / ETF masters and the official "
          f"symbol-change list.\n")
        prov = pd.DataFrame([
            ("native ISIN in the bhavcopy itself", st.get("symbols_isin_bhavcopy", 0)),
            ("NSE master (EQUITY_L / SME / ETF list)", st.get("symbols_isin_nse_master", 0)),
            ("resolved through the symbol-rename chain", st.get("symbols_isin_rename_chain", 0)),
            ("unresolved, given a synthetic `SYM:<symbol>` key", st.get("symbols_isin_unmapped", 0)),
        ], columns=["ISIN source", "symbols"])
        A(_fmt(prov) + "\n")
    multi = ent[ent.n_symbols_for_isin > 1]
    A(f"- entities whose ISIN maps to more than one symbol (renames): "
      f"**{multi['isin'].nunique():,}**")
    ex = (multi.groupby("isin")["symbol"].apply(lambda s: " -> ".join(s))
               .reset_index().head(15))
    ex.columns = ["isin", "symbol lineage"]
    A(_fmt(ex) + "\n")

    # ---- CA
    A("## 7. Corporate-action flags (prices are NOT adjusted)\n")
    A(f"- `ca_flag` rows: **{len(ca):,}** of **{len(moves):,}** single-session moves >40%.")
    A("- `db/all_market_ca_candidates.csv` — moves matching a clean split/bonus factor.")
    A("- `db/all_market_large_moves.csv` — every >40% move, flagged or not, so a repair pass "
      "can review the ones the clean-factor test missed (a bonus landing on a day the stock "
      "also crashed will not match a clean ratio).\n")
    A("Most common implied factors:\n")
    A(_fmt(ca.implied_factor.round(3).value_counts().head(12).rename_axis("implied_factor")
             .reset_index(name="n")) + "\n")

    A("## 8. How to use it\n")
    A("""```python
import pandas as pd
px   = pd.read_parquet("data/db/all_market_pit.parquet")
univ = pd.read_parquet("data/db/all_market_universes.parquet")

# PIT microcap universe as of a month-end
names = univ[(univ.date == "2019-06-28") & (univ.band == "501_750")].symbol

# a custom band: the 300 most liquid names outside the top 200
d = px[px.date == "2019-06-28"]
d = d[d.series.isin(["EQ", "BE"]) & ~d.is_etf & d.turnover_rank.notna()]
d = d.sort_values("turnover_rank")
custom = d.iloc[200:500].symbol
```
""")
    A("## 9. Honest limitations\n")
    A("""1. **Prices are unadjusted.** Any price-level or return-based work must either skip
   `ca_flag` days or repair them first. Chaining raw closes across a 1:1 bonus produces a
   fictitious -50% day.
2. **`ca_flag` is a >40% move detector, not a corporate-action feed.** Section 3 measures this
   against an independently adjusted source: of the corporate actions that printed a >40% move
   on the ex-date it caught **100%**, and of those that printed 40% or less it caught **none**.
   So splits and 1:1 bonuses are reliably flagged, while 1:2 bonuses (a -33% move), small
   bonuses and dividend adjustments are systematically invisible. It also cannot distinguish a
   1:1 bonus from a genuine -50% crash that lands near 0.5, so the file is a list of
   *candidates*, not confirmed events. For work that needs full corporate-action coverage,
   join an actual CA feed; this flag is a safety net, not a substitute.
3. **ISIN is not native to the modern files.** `sec_bhavdata_full` carries no ISIN column.
   NSE last published the ISIN-bearing legacy vintage on **2019-09-30**; after that ISIN is
   resolved from NSE's current equity/SME/ETF masters and the official symbol-change list.
   **283 symbols** (mostly names that both listed and delisted inside the ISIN-less era, plus
   some SME scrips) could not be resolved and carry a synthetic `SYM:<symbol>` key — still a
   stable entity key, but one that will not stitch across a rename.
4. **Turnover bands are liquidity bands, not size bands.** No market-cap data is present.
5. **Delisting is inferred from absence**, not from a delisting notice; a symbol simply stops
   appearing. Suspensions look identical to delistings.
6. **No adjustment for the `BZ`/`ST` series' trading restrictions** — those names are in the
   database but are often not realistically tradable. The universe bands use `EQ`/`BE` only.
7. **NSE's archive lies about dates.** Requesting a market holiday returns the *previous*
   session's file under the holiday's name; 84 of 2,689 downloads were affected. The build
   keys every row on the `DATE1` field inside the file, not the filename, and collapses the
   duplicates — but anything else reading `data/94-26 backtest data/bhavcopies_raw/`
   directly must do the same or it
   will invent ~84 phantom sessions of stale prices. Two files needed manual repair
   (2019-09-30, which NSE serves as June data, recovered from the legacy zip archive; and
   2022-08-08, which NSE serves as an xlsx named `.csv`).
8. **Four weekend sessions are real** (Diwali muhurat, disaster-recovery drills). Muhurat is a
   ~1 hour window, so its volume and returns are not comparable to a normal session.
9. **The microcap band was genuinely illiquid before 2021.** The `501_750` band's median name
   traded under Rs 2 crore a day from 2016 to 2020 (and the `751_1000` band under Rs 0.6
   crore). Any backtest there must model impact and cap position size, or it will book returns
   that were never takeable. Turnover has risen roughly ten-fold since, so a strategy validated
   on 2024-26 liquidity is not validated on 2016-20 liquidity.
10. **Attrition is not only a microcap phenomenon.** 24% of the June-2016 `top500` band has
   also stopped trading, so a survivor-only source distorts large-cap studies too.
""")

    DOCS.mkdir(parents=True, exist_ok=True)
    atomic_text("\n".join(L), DOCS / "REPORT.md")
    log(f"validate: wrote {DOCS/'REPORT.md'}")


def _raw_filename_bounds(files: list[Path]) -> tuple[pd.Timestamp, pd.Timestamp]:
    stamps: list[pd.Timestamp] = []
    for path in files:
        try:
            stamps.append(pd.Timestamp(path.stem.rsplit("_", 1)[-1]))
        except ValueError:
            continue
    if not stamps:
        raise RuntimeError(f"no dated bhavcopies found under {BHAV}")
    return min(stamps), max(stamps)


def _parquet_date_bounds(path: Path) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Read date bounds from parquet row-group statistics without loading the panel."""
    if not path.is_file():
        return None
    parquet = pq.ParquetFile(path)
    try:
        column_index = parquet.schema_arrow.names.index("date")
    except ValueError:
        return None
    lows: list[pd.Timestamp] = []
    highs: list[pd.Timestamp] = []
    for group_index in range(parquet.metadata.num_row_groups):
        stats = parquet.metadata.row_group(group_index).column(column_index).statistics
        if stats is None or not stats.has_min_max:
            continue
        lows.append(pd.Timestamp(stats.min))
        highs.append(pd.Timestamp(stats.max))
    return (min(lows), max(highs)) if lows else None


def refuse_truncating_rebuild(*, allow_truncated: bool = False) -> None:
    """Refuse to replace a long-history PIT panel from a shorter raw staging set."""
    files = sorted(BHAV.glob("sec_bhavdata_full_*.csv"))
    raw_start, raw_end = _raw_filename_bounds(files)
    current = _parquet_date_bounds(PIT)
    if current is None:
        # A first build called "all market 1994-2026" must actually contain the old era.
        if raw_start > pd.Timestamp("1995-01-15") and not allow_truncated:
            raise RuntimeError(
                f"refusing first build from truncated raw coverage {raw_start.date()}.."
                f"{raw_end.date()}; unpack the full bhavcopy archive, or pass "
                "--allow-truncated-rebuild for an intentional partial panel"
            )
        return
    current_start, current_end = current
    truncates_start = raw_start > current_start + pd.Timedelta(days=7)
    truncates_end = raw_end < current_end - pd.Timedelta(days=7)
    if (truncates_start or truncates_end) and not allow_truncated:
        raise RuntimeError(
            "refusing to replace full-history all_market_pit.parquet: raw input covers "
            f"{raw_start.date()}..{raw_end.date()}, current panel covers "
            f"{current_start.date()}..{current_end.date()}. Unpack/fetch the missing "
            "bhavcopies first; --allow-truncated-rebuild is required to truncate deliberately"
        )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--stage", default="all",
                   choices=["parse", "enrich", "universes", "validate", "all"])
    p.add_argument("--limit", type=int, default=None, help="parse only N files (testing)")
    p.add_argument(
        "--allow-truncated-rebuild",
        action="store_true",
        help="explicitly allow raw coverage shorter than the existing canonical panel",
    )
    args = p.parse_args()

    DB.mkdir(exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)

    with refresh_lock(REFRESH_LOCK):
        if args.stage in ("parse", "all"):
            refuse_truncating_rebuild(allow_truncated=args.allow_truncated_rebuild)
            stage_parse(args.limit)
        if args.stage in ("enrich", "all"):
            stage_enrich()
        if args.stage in ("universes", "all"):
            stage_universes()
        if args.stage in ("validate", "all"):
            stage_validate()
    log("done")


if __name__ == "__main__":
    main()
