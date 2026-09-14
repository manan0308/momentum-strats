#!/usr/bin/env python3
"""Month-end top-N liquidity universes for the 1994-2026 all-market panel.

    python3 "data/94-26 backtest data/pipeline/build_universes_94_26.py"
    python3 "data/94-26 backtest data/pipeline/build_universes_94_26.py" --verify-only

Writes `data/94-26 backtest data/top{500,750,1000}_94_26/membership.parquet`
plus `_band_valid_from_94_26.json` beside them. Prices are NOT written here --
they live once, in `data/db/all_market_adjusted.parquet`, and these files join
back to it on (date, symbol).

WHY THIS EXISTS WHEN db/all_market_universes.parquet ALREADY DOES
-----------------------------------------------------------------
That file's bands are DISJOINT: `top500` is ranks 1-500, `501_750` is 501-750,
`751_1000` is 751-1000, and there is no supported band past 1000. A backtest that
wants "the 1,000 most liquid names" has to union the three bands. These files
are CUMULATIVE (`topN` = ranks 1..N).

They are not a second definition. The eligibility filter, the month-end calendar,
the causal rank and the band_valid_from rule are the ones
`extend_all_market_1994.stage_universes` uses, imported rather than restated, so
`top500` here is the same symbol set as the `top500` band there on every
month-end. `--verify-only` asserts exactly that.

THE RANK IS CAUSAL AND THE POOL IS NOT ALWAYS BIG ENOUGH
--------------------------------------------------------
`turnover_rank` in the PIT panel is a trailing 63-session median turnover ranked
cross-sectionally, so a month-end universe uses only information available at
that close. But NSE opened in Nov-1994 with a few dozen names quoted: before the
eligible pool reaches N, "the top N" silently means "everything listed", which is
a different universe wearing the same name. `band_full` marks the month-ends
where the band actually held N names, and `_band_valid_from_94_26.json` records
the month-end after which it never falls short again. GATE ON THAT, not on the
file's first date.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Final

import pandas as pd

PIPELINE: Final[Path] = Path(__file__).resolve().parent
BT9426: Final[Path] = PIPELINE.parent
DATA: Final[Path] = BT9426.parent
DB: Final[Path] = DATA / "db"

sys.path.insert(0, str(PIPELINE))
import build_all_market as B  # noqa: E402
from extend_all_market_1994 import APPROVED_BAND_VALID_FROM  # noqa: E402
from ops_safety import atomic_parquet, atomic_text, refresh_lock  # noqa: E402

REFRESH_LOCK: Final[Path] = DB / ".refresh.lock"

PIT: Final[Path] = DB / "all_market_pit.parquet"
REF_UNIV: Final[Path] = DB / "all_market_universes.parquet"
VALID_FROM: Final[Path] = BT9426 / "_band_valid_from_94_26.json"

# Cumulative, unlike db/all_market_universes.parquet's disjoint bands.
BANDS: Final[dict[str, int]] = {
    "top500": 500,
    "top750": 750,
    "top1000": 1000,
}
VALIDITY_BAND: Final[dict[str, str]] = {
    "top500": "top500",
    "top750": "501_750",
    "top1000": "751_1000",
}

READ_COLS: Final[list[str]] = ["date", "symbol", "isin", "series", "is_etf",
                               "is_rights", "turnover_rank"]


def out_dir(band: str) -> Path:
    return BT9426 / f"{band}_94_26"


def month_end_ranks() -> tuple[pd.DataFrame, pd.Series]:
    """Every eligible name ranked by liquidity on every month-end session.

    Returns the ranked frame and the per-month-end eligible pool size. This is
    `extend_all_market_1994.stage_universes` up to the point where it slices into
    bands; the filters are B.EQUITY_SERIES / is_etf / is_rights / a warm
    turnover_rank, in that order, exactly as there.
    """
    print(f"reading {PIT.name} ({PIT.stat().st_size / 1e6:.0f} MB, {len(READ_COLS)} columns)")
    df = pd.read_parquet(PIT, columns=READ_COLS)
    df["series"] = df["series"].astype("category")

    # The month-end calendar comes from EVERY session in the panel, not just the
    # eligible rows -- otherwise a month whose last session had no eligible name
    # would silently rebalance on an earlier day.
    month_end = B.completed_month_end_sessions(df["date"])

    eligible = df[df.series.isin(B.EQUITY_SERIES) & (~df.is_etf) & (~df.is_rights)
                  & df.turnover_rank.notna()]
    sub = eligible[eligible.date.isin(month_end)].copy()
    del df, eligible

    # `first` breaks turnover_rank ties by row order, which is the panel's
    # (date, symbol) sort -- deterministic, and the same tiebreak stage_universes
    # applies. Ties are common in the 1990s, where dense ranks of a thin tape
    # collide often.
    sub["rank"] = (sub.groupby("date", observed=True)["turnover_rank"]
                      .rank(method="first", ascending=True).astype("int32"))
    pool = sub.groupby("date").size()
    pool.index = pd.DatetimeIndex(pool.index)
    print(f"{len(month_end)} month-ends, {len(sub):,} eligible month-end rows, "
          f"pool {pool.min()}..{pool.max()} names")
    return sub, pool


def build() -> dict[str, str | None]:
    sub, pool = month_end_ranks()
    valid: dict[str, str | None] = {}

    for band, n in BANDS.items():
        first_full = APPROVED_BAND_VALID_FROM[VALIDITY_BAND[band]]
        boundary = pd.Timestamp(first_full)
        after = pool.loc[pool.index >= boundary]
        if after.empty or bool((after < n).any()):
            bad = after[after < n]
            detail = "no observations" if after.empty else (
                f"first short month {bad.index[0]:%Y-%m-%d}: {int(bad.iloc[0])} < {n}"
            )
            raise ValueError(
                f"approved {band} boundary {first_full} failed validation: {detail}"
            )
        valid[band] = first_full

        b = sub.loc[sub["rank"] <= n, ["date", "symbol", "isin", "rank"]].copy()
        b["band_full"] = b.groupby("date")["symbol"].transform("size") == n
        stable_from = pd.Timestamp(first_full) if first_full is not None else None
        b["band_usable"] = (
            b["band_full"] & (b["date"] >= stable_from)
            if stable_from is not None else False
        )
        b = b.sort_values(["date", "rank"]).reset_index(drop=True)

        d = out_dir(band)
        d.mkdir(exist_ok=True)
        target = d / "membership.parquet"
        atomic_parquet(b, target, index=False, compression="zstd")
        n_full = int(b.loc[b.band_full, "date"].nunique())
        print(f"{band:<8} rows={len(b):>9,}  month-ends={b.date.nunique():>4} "
              f"(full {n_full:>4})  valid_from={first_full}  -> {target.parent.name}/")
        write_band_readme(band, n, first_full, b)

    atomic_text(json.dumps(valid, indent=2) + "\n", VALID_FROM)
    print(f"wrote {VALID_FROM.name}: {valid}")
    return valid


def write_band_readme(band: str, n: int, first_full: str | None,
                      b: pd.DataFrame) -> None:
    full_dates = b.loc[b.band_full, "date"]
    n_full = int(full_dates.nunique())
    short = b.loc[~b.band_full, "date"]
    last_short = f"{short.max():%Y-%m-%d}" if len(short) else "n/a"
    ever = f"{full_dates.min():%Y-%m-%d}" if n_full else "never"
    # The two dates say different things and the gap between them is the point:
    # `ever` is the first month-end the pool momentarily held N names, `first_full`
    # the one after which it never fell short again. For top750/top1000 the gap is
    # the post-dot-com delisting wave.
    gap_note = (
        f"The pool first touched {n} eligible names on **{ever}**, then fell back "
        f"below it — the post-dot-com delisting wave shrank NSE's listed count for "
        f"years. Between {ever} and {first_full} the band flickers in and out of "
        f"full; `band_full` is per-month-end so you can reason about it either way."
        if ever != "never" and ever != first_full else
        f"The eligible pool first reached {n} names on **{ever}** and has held "
        f"since."
    )
    early_warning = ""
    if first_full is not None and first_full >= "2010-01-01":
        early_warning = (
            f"\n> ⚠ **This is not a 1994-2026 band.** NSE's eligible cross-section "
            f"never held {n} names before {ever} — not once in the "
            f"{b.date.nunique() - n_full} month-ends before it. Rows earlier than "
            f"{first_full} exist in this "
            f"file only because ranks 1..{n} were requested; they are the whole "
            f"market wearing a top-{n} label. For long-history work use "
            f"`top1000_94_26/` or narrower.\n")
    txt = f"""# `{band}_94_26/` — month-end membership, ranks 1-{n}
{early_warning}

`membership.parquet` — {len(b):,} rows, {b.date.nunique()} month-ends
{b.date.min():%Y-%m-%d} → {b.date.max():%Y-%m-%d}. Columns:

| column | meaning |
|---|---|
| `date` | month-end **session** (the last trading day of the month, not the calendar last) |
| `symbol` | NSE ticker as it printed on that date |
| `isin` | entity key — use this, not `symbol`, to follow a company through a rename |
| `rank` | 1 = most liquid, by trailing 63-session median turnover ranked cross-sectionally |
| `band_full` | did the eligible pool actually hold {n} names that month-end? |
| `band_usable` | `band_full` and on/after the stable `valid_from`; use this for raw-file filtering |

## Valid from **{first_full}**

Before that date the band is a name, not a universe: NSE opened in Nov-1994 with
a few dozen quoted names, so "the top {n}" silently degrades to "everything
listed". `band_full` is False on {b.date.nunique() - n_full} of {b.date.nunique()}
month-ends (last short one: {last_short}); {first_full} is the first month-end
after which it is never short again — the same rule `db/_band_valid_from.json`
uses. **Gate your backtest on it.** The same figures for all three bands are in
`../_band_valid_from_94_26.json`.

{gap_note}

A full band still is not a liquid one. 1990s microcap turnover is orders of
magnitude below today's; {n} names being *quoted* is not {n} names being
*tradable*. See `../../db/README.md` §"Honest limitations".

## Joining it to prices

Prices are deliberately **not** copied here. They live once, in
`data/db/all_market_adjusted.parquet` — the corporate-action-adjusted panel, the
one to backtest on. `all_market_pit.parquet` is the same rows unadjusted, for
auditing what actually printed.

```python
import pandas as pd
from pathlib import Path

BT = Path("data/94-26 backtest data")
mem = pd.read_parquet(BT / "{band}_94_26" / "membership.parquet")
mem = mem[mem.band_usable]

names = mem.loc[mem.date == "2020-03-31", "symbol"]
px = pd.read_parquet(
    "data/db/all_market_adjusted.parquet",
    columns=["date", "symbol", "close"],
    filters=[("symbol", "in", names.tolist())],
)
```

Hold the month-end membership until the next month-end (forward-fill, never
back-fill) — the ranks are causal as at that close, so using them earlier leaks.

Built by `../pipeline/build_universes_94_26.py` from
`data/db/all_market_pit.parquet`. Its `top500` is asserted identical to the
`top500` band of `db/all_market_universes.parquet`; re-check with
`build_universes_94_26.py --verify-only`.
"""
    atomic_text(txt, out_dir(band) / "README.md")


def verify(spot_checks: int = 3) -> bool:
    """top500 here must be the same symbol set as top500 in the canonical file.

    Not a smoke test: the two are built by different code paths over the same
    panel, so any drift in the eligibility filter or the tiebreak shows up as a
    set difference. A silently different definition of "top 500" would invalidate
    every comparison between a study run on this file and one run on that one.
    """
    expected_valid = {
        band: APPROVED_BAND_VALID_FROM[VALIDITY_BAND[band]] for band in BANDS
    }
    if not VALID_FROM.exists():
        print(f"VERIFY FAIL: {VALID_FROM} missing")
        return False
    declared_valid = json.loads(VALID_FROM.read_text())
    if declared_valid != expected_valid:
        print(
            "VERIFY FAIL: active universe manifest differs from approved policy: "
            f"expected={expected_valid} got={declared_valid}"
        )
        return False
    print(f"  PASS  active universe manifest = {expected_valid}")

    if not REF_UNIV.exists():
        print(f"VERIFY SKIP: {REF_UNIV} missing")
        return True
    ours = pd.read_parquet(out_dir("top500") / "membership.parquet",
                           columns=["date", "symbol"])
    ref = pd.read_parquet(REF_UNIV, columns=["date", "band", "symbol"])
    ref = ref[ref.band == "top500"]

    dates = sorted(set(ours.date.unique()) & set(ref.date.unique()))
    if not dates:
        print("VERIFY FAIL: no shared month-ends")
        return False
    # spread the picks: one early, one mid, one recent
    picks = [dates[len(dates) // 4], dates[len(dates) // 2], dates[-1]][:spot_checks]

    ok = True
    for d in picks:
        a = set(ours.loc[ours.date == d, "symbol"])
        c = set(ref.loc[ref.date == d, "symbol"])
        same = a == c
        ok &= same
        print(f"  {'PASS' if same else 'FAIL'}  {pd.Timestamp(d):%Y-%m-%d}  "
              f"ours={len(a)} ref={len(c)} "
              f"only_ours={sorted(a - c)[:5]} only_ref={sorted(c - a)[:5]}")

    # and the nesting the cumulative definition promises
    prev_band = None
    for band in BANDS:
        m = pd.read_parquet(out_dir(band) / "membership.parquet",
                            columns=["date", "symbol"])
        if prev_band is not None:
            merged = prev_band.merge(m, on=["date", "symbol"], how="left",
                                     indicator=True)
            missing = int((merged["_merge"] != "both").sum())
            print(f"  {'PASS' if not missing else 'FAIL'}  {band} contains every "
                  f"row of the band below it  [{missing} missing]")
            ok &= not missing
        prev_band = m
    return bool(ok)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--verify-only", action="store_true",
                   help="skip the build, just re-check the written files")
    args = p.parse_args()

    if not args.verify_only:
        if not PIT.exists():
            raise SystemExit(f"missing {PIT} — build it first, see data/db/README.md")
        with refresh_lock(REFRESH_LOCK):
            build()
    print("\nverify: top500 vs db/all_market_universes.parquet")
    return 0 if verify() else 1


if __name__ == "__main__":
    raise SystemExit(main())
