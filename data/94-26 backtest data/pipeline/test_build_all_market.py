#!/usr/bin/env python3
"""Invariant tests for build_all_market.py.

    python3 "data/94-26 backtest data/pipeline/test_build_all_market.py"
    python3 run_tests.py -k build_all_market

Half the tests are pure unit tests on the CA / rank logic; the rest assert
structural invariants on whatever has actually been built into data/db/. The
parser test reads the real bhavcopies in
`data/94-26 backtest data/bhavcopies_raw/`.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_all_market as B  # noqa: E402
from ops_safety import atomic_target, refresh_lock  # noqa: E402

FAILURES: list[str] = []
_STRICT = "pytest" in sys.modules


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    if not cond:
        FAILURES.append(name)
        if _STRICT:
            raise AssertionError(f"{name}: {detail}" if detail else name)


# ------------------------------------------------------------ clean CA factors

def test_factors() -> None:
    f, ok = B.nearest_factor(np.array([0.5, 0.1, 0.2, 0.25, 2.0, 5.0]))
    check("exact split/bonus ratios are recognised", bool(ok.all()),
          f"factors={f.tolist()}")

    # a 1:1 bonus on a day the stock also moved 4% still resolves to 0.5
    f, ok = B.nearest_factor(np.array([0.52, 0.48]))
    check("clean factor tolerated within 8%", bool(ok.all()) and set(f) == {0.5})

    # a genuine crash that is not near any split ratio must NOT be called a CA
    f, ok = B.nearest_factor(np.array([0.44, 0.62, 0.29, 1.6, 3.5]))
    check("non-CA large moves are rejected", not ok.any(),
          f"nearest={np.round(f,3).tolist()} ok={ok.tolist()}")

    # the factor grid must be sparse enough that rejection is possible at all
    grid = np.array(B.FACTORS)
    rel = np.diff(grid) / grid[:-1]
    check("factor grid is sparser than 2x the match tolerance", bool((rel > 0.16).all()),
          f"min gap={rel.min():.3f}")


def test_ca_guards() -> None:
    """Penny-tick moves and long gaps must not be flagged as corporate actions."""
    dates = pd.bdate_range("2020-01-01", periods=8)
    rows = []
    # penny stock ticking 0.05 -> 0.10 (a +100% "2:1 reverse split" that is not one)
    for i, d in enumerate(dates):
        rows.append(dict(date=d, symbol="PENNY", series="EQ", isin="X",
                         close=0.05 if i < 4 else 0.10, prev_close=np.nan))
    # real 1:1 bonus on a Rs 400 stock
    for i, d in enumerate(dates):
        rows.append(dict(date=d, symbol="REAL", series="EQ", isin="Y",
                         close=400.0 if i < 4 else 200.0, prev_close=np.nan))
    # illiquid stock whose only two prints are 6 sessions apart and doubled
    rows.append(dict(date=dates[0], symbol="GAPPY", series="EQ", isin="Z",
                     close=100.0, prev_close=np.nan))
    rows.append(dict(date=dates[7], symbol="GAPPY", series="EQ", isin="Z",
                     close=200.0, prev_close=np.nan))

    out = B.add_ca_flags(pd.DataFrame(rows))
    g = out.set_index(["symbol", "date"])["ca_flag"]
    check("penny-tick move is not flagged", not g.loc["PENNY"].any())
    check("genuine 1:1 bonus is flagged", bool(g.loc["REAL"].any()),
          f"factor={out.loc[out.ca_flag & out.symbol.eq('REAL'), 'ca_implied_factor'].tolist()}")
    check("move across a 7-session gap is not flagged", not g.loc["GAPPY"].any())


def test_turnover_rank_is_causal() -> None:
    """Rank must depend only on the trailing window, never on the future."""
    dates = pd.bdate_range("2020-01-01", periods=40)
    base = []
    for s, t in [("BIG", 1e9), ("MID", 1e7), ("SMALL", 1e5)]:
        for d in dates:
            base.append(dict(date=d, symbol=s, turnover=t))
    df = pd.DataFrame(base)
    ranked = B.add_turnover_rank(df.copy(), window=10, min_periods=5)
    last = ranked[ranked.date == dates[-1]].set_index("symbol")["turnover_rank"]
    check("most liquid name ranks 1", last["BIG"] == 1)
    check("rank orders by turnover", last["BIG"] < last["MID"] < last["SMALL"])

    # blowing up the future must not change any earlier rank
    fut = df.copy()
    fut.loc[(fut.symbol == "SMALL") & (fut.date >= dates[30]), "turnover"] = 1e12
    r2 = B.add_turnover_rank(fut, window=10, min_periods=5)
    a = ranked[ranked.date <= dates[25]].sort_values(["date", "symbol"])["turnover_rank"]
    b = r2[r2.date <= dates[25]].sort_values(["date", "symbol"])["turnover_rank"]
    check("future turnover does not leak into past ranks",
          bool(a.reset_index(drop=True).equals(b.reset_index(drop=True))))


def test_partial_terminal_month_is_not_a_month_end() -> None:
    dates = pd.to_datetime(["2026-07-30", "2026-07-31", "2026-08-03", "2026-08-07"])
    ends = B.completed_month_end_sessions(dates)
    check(
        "partial terminal month is excluded from universe rebalances",
        list(ends) == [pd.Timestamp("2026-07-31")],
        str(list(ends)),
    )
    closed = B.completed_month_end_sessions(dates.append(pd.DatetimeIndex(["2026-08-31"])))
    check(
        "closed terminal month is included in universe rebalances",
        list(closed) == [pd.Timestamp("2026-07-31"), pd.Timestamp("2026-08-31")],
        str(list(closed)),
    )


def test_publication_safety() -> None:
    """Interrupted writes preserve old data; short raw coverage cannot replace history."""
    with tempfile.TemporaryDirectory() as raw_tmp:
        root = Path(raw_tmp)
        target = root / "panel.parquet"
        target.write_text("old")
        try:
            with atomic_target(target) as staged:
                staged.write_text("partial")
                raise RuntimeError("simulated crash")
        except RuntimeError:
            pass
        check("interrupted atomic write preserves old destination", target.read_text() == "old")
        with atomic_target(target) as staged:
            staged.write_text("new")
        check("successful atomic write replaces destination", target.read_text() == "new")

        lock = root / ".refresh.lock"
        blocked = False
        with refresh_lock(lock):
            try:
                with refresh_lock(lock):
                    pass
            except RuntimeError:
                blocked = True
        check("concurrent refresh is refused", blocked)

        bhav = root / "bhav"
        bhav.mkdir()
        (bhav / "sec_bhavdata_full_20260725.csv").touch()
        pit = root / "all_market_pit.parquet"
        pd.DataFrame({"date": pd.to_datetime(["1994-11-03", "2026-07-24"])}).to_parquet(pit)
        old_bhav, old_pit = B.BHAV, B.PIT
        B.BHAV, B.PIT = bhav, pit
        try:
            refused = False
            try:
                B.refuse_truncating_rebuild()
            except RuntimeError:
                refused = True
            check("truncated raw rebuild is refused", refused)
            B.refuse_truncating_rebuild(allow_truncated=True)
            check("explicit partial rebuild override is accepted", True)
        finally:
            B.BHAV, B.PIT = old_bhav, old_pit


def test_parser_handles_both_vintages() -> None:
    files = sorted(B.BHAV.glob("sec_bhavdata_full_*.csv"))
    if not files:
        # The raw bhavcopies are a re-downloadable input, not an artefact. Re-fetch
        # with `python3 "data/94-26 backtest data/pipeline/fetch_bhavcopies.py"`.
        message = f"parser vintages unavailable: no raw bhavcopies under {B.BHAV}"
        if _STRICT:
            sys.modules["pytest"].skip(message)
        print(f"SKIP  {message}")
        return
    with_isin = without = None
    for f in files:
        head = f.open().readline().upper()
        if "ISIN" in head and with_isin is None:
            with_isin = f
        if "ISIN" not in head and without is None:
            without = f
        if with_isin and without:
            break
    # Only one vintage is present on disk today: the 2016+ sec_bhavdata files were
    # deleted after the original build, so bhavcopies_raw/ holds the 1994-2015
    # legacy era only, and every one of those carries an ISIN column. Say so
    # rather than dropping the missing half of the test on the floor.
    for label, f in [("legacy (has ISIN)", with_isin), ("sec_bhavdata (no ISIN)", without)]:
        if f is None:
            print(f"SKIP  parses {label} (no such vintage in {B.BHAV.name}/)")
            continue
        raw = pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""])
        out = B._norm_frame(raw, pd.Timestamp(f.stem.split("_")[-1]))
        ok = (out is not None and len(out) > 100
              and out.series.isin(B.KEEP_SERIES).all()
              and out.close.notna().mean() > 0.9
              and not out.symbol.str.startswith(" ").any())
        check(f"parses {label}", bool(ok),
              f"{f.name} rows={0 if out is None else len(out)}")


# ---------------------------------------------------- invariants on built files

def test_built_outputs() -> None:
    if not B.PIT.exists():
        check("all_market_pit.parquet exists", False)
        return
    df = pd.read_parquet(B.PIT)
    check("one row per (date, symbol)", not df.duplicated(["date", "symbol"]).any())
    check("no null closes", bool(df.close.notna().all()))
    check("no null ISIN", bool(df["isin"].notna().all()))
    check("only expected series", set(df.series.unique()) <= set(B.KEEP_SERIES),
          str(sorted(df.series.unique())))
    # Early exchange archives sometimes provide previous close in the open field
    # and an impossible intraday envelope.  The canonical builder quarantines
    # those observations as honest close-only rows: O/H/L must be either all
    # present and executable, or all absent.  Close-to-close studies may retain
    # the latter; open/stop/target consumers exclude them.
    ohl = df[["open", "high", "low"]]
    executable = ohl.notna().all(axis=1)
    close_only = ohl.isna().all(axis=1)
    check("OHLC is executable or explicitly close-only",
          bool((executable | close_only).all()))
    check("high >= low on executable rows",
          bool((df.loc[executable, "high"] >= df.loc[executable, "low"]).all()))
    check("close within [low, high] on executable rows",
          bool(df.loc[executable, "close"].between(
              df.loc[executable, "low"], df.loc[executable, "high"]
          ).all()))
    check("turnover is non-negative", bool((df.turnover.fillna(0) >= 0).all()))
    # NSE does run a handful of weekend sessions (Diwali muhurat, disaster-recovery
    # drills). They are real, so assert they are rare and fully attended rather than absent.
    wk = df[df.date.dt.dayofweek >= 5]
    n_wk = wk.date.nunique()
    check("weekend sessions are rare", n_wk <= 12, f"{n_wk} weekend sessions")
    check("weekend sessions are real (most names actually traded)",
          bool(wk.empty or (wk.groupby("date")["volume"].apply(lambda s: (s > 0).mean()) > 0.8).all()))

    ranked = df[df.turnover_rank.notna()]
    per_day = ranked.groupby("date")["turnover_rank"].agg(["min", "nunique", "size"])
    # The rank pool is every symbol with a warm trailing median, but only symbols that
    # actually printed that day have a row. So when the most liquid name does not trade,
    # the lowest rank ON THE TAPE is not 1. That is correct behaviour and it does happen:
    # NSE's file for 1997-06-02 is a short session that omits SBIN and RELIANCE outright.
    off = per_day[per_day["min"] != 1]
    check("every session's tape includes a top-10-liquidity name",
          len(off) <= 0.01 * len(per_day) and bool((off["min"] <= 10).all()),
          f"{len(off)}/{len(per_day)} sessions start above rank 1, worst "
          f"{off['min'].max() if len(off) else 1}")

    check("all_market_universes.parquet exists", B.UNIV.exists())
    if B.UNIV.exists():
        u = pd.read_parquet(B.UNIV)
        # Bands can only be full once enough names are listed to fill them: NSE opened
        # in Nov-1994 with a few dozen. `band_full` marks the month-ends where the band
        # reached its nominal size; the size assertions apply there.
        full = u[u["band_full"]] if "band_full" in u.columns else u
        # a band with no full month-end at all leaves NaN in the pivot, which is a
        # different statement from "the band is the wrong size" -- drop those
        sizes = full.groupby(["date", "band"]).size().unstack()
        check("top500 band holds 500 names wherever it is marked full",
              bool((sizes["top500"].dropna() == 500).all()),
              str(sizes["top500"].value_counts().to_dict()))
        check("501_750 band holds 250 names wherever it is marked full",
              bool((sizes["501_750"].dropna() == 250).all()),
              str(sizes["501_750"].value_counts().to_dict()))
        if "band_full" in u.columns:
            # A band is allowed to be short only before its own band_valid_from -- the
            # month-end after which it stays full forever. Asserting against that,
            # rather than a hardcoded year, is what makes the two files consistent:
            # 751_1000 is still filling up in 2006 because NSE's listed count fell back
            # through the post-dot-com delisting wave.
            vf_path = B.DB / "_band_valid_from.json"
            vf = json.loads(vf_path.read_text()) if vf_path.exists() else {}
            late = []
            for band, first_full in vf.items():
                if first_full is None:
                    continue
                p = u[(u.band == band) & (~u["band_full"])
                      & (u.date >= pd.Timestamp(first_full))]
                if not p.empty:
                    late.append(f"{band}:{p['date'].nunique()} after {first_full}")
            check("no band is short on or after its own band_valid_from",
                  not late, "; ".join(late) or f"band_valid_from={vf}")
            check("band_usable column exists", "band_usable" in u.columns)
            if "band_usable" in u.columns:
                expected = u["band_full"].fillna(False).astype(bool)
                stable = u["band"].map(vf)
                expected &= stable.notna() & (u["date"] >= pd.to_datetime(stable))
                check("band_usable is full and on/after stable valid_from",
                      u["band_usable"].fillna(False).astype(bool).equals(expected))
        check("bands do not overlap",
              not u.duplicated(["date", "symbol"]).any())
        merged = u.drop(columns=["series"]).merge(
            df[["date", "symbol", "is_etf", "is_rights", "series"]],
            on=["date", "symbol"], how="left")
        check("no ETFs in the universe bands", not merged.is_etf.any(),
              str(merged.loc[merged.is_etf, "symbol"].unique()[:5]))
        check("no rights entitlements in the universe bands", not merged.is_rights.any())
        # fund units carry INF... ISINs; company shares carry INE...
        check("no fund/ETF ISINs in the universe bands",
              not u["isin"].str.startswith("INF").any(),
              str(u.loc[u["isin"].str.startswith("INF"), "symbol"].unique()[:5]))
        check("universe is EQ/BE only",
              set(merged.series.dropna().unique()) <= set(B.EQUITY_SERIES))

    # AMC-branded fund tickers with no "ETF" token in the name -- these defeat any
    # name heuristic and are caught only by the INF... ISIN range.
    funds = ["AXISGOLD", "AXISILVER", "AXISNIFTY", "AXISVALUE", "AXSENSEX", "GOLDIWIN",
             "IDBIGOLD", "KOTAKGOLD", "KOTAKNIFTY", "LOWVOLIWIN", "NIFMID150",
             "SENSEXIWIN", "UTINEXT50"]
    seen = df.drop_duplicates("symbol").set_index("symbol")
    missed = [s for s in funds if s in seen.index and not bool(seen.loc[s, "is_etf"])]
    check("AMC-branded fund units are flagged as ETFs", not missed, str(missed))

    # the mirror image: real companies a GOLD/VALUE/ETF substring rule would wrongly kill
    real = ["SHANTIGOLD", "IVALUE", "JETFREIGHT", "FELDVR", "JISLDVREQS", "GATECHDVR"]
    wrong = [s for s in real if s in seen.index and bool(seen.loc[s, "is_etf"])]
    check("real companies and DVR lines are not misclassified as ETFs", not wrong, str(wrong))

    if B.CA_CSV.exists():
        ca = pd.read_csv(B.CA_CSV)
        if len(ca):
            check("every CA candidate moved more than 40%",
                  bool((ca.ret.abs() > 0.40).all()))
            check("every CA candidate has an implied factor",
                  bool(ca.implied_factor.notna().all()))
            check("CA candidates respect the penny-price floor",
                  bool((ca.prev_close_from_series >= B.MIN_PREV_CLOSE).all()))


if __name__ == "__main__":
    for fn in [test_factors, test_ca_guards, test_turnover_rank_is_causal,
               test_partial_terminal_month_is_not_a_month_end,
               test_publication_safety,
               test_parser_handles_both_vintages, test_built_outputs]:
        print(f"\n--- {fn.__name__} ---")
        fn()
    print(f"\n{'ALL PASS' if not FAILURES else f'{len(FAILURES)} FAILED: {FAILURES}'}")
    sys.exit(1 if FAILURES else 0)
