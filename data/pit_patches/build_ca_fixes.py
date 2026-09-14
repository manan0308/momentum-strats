#!/usr/bin/env python3
"""Derive a verified corporate-action patch table for the PIT price layer.

Why this exists
---------------
``results/record/provenance/pit_validation/REPORT.md`` flagged ~25 one-day drops inside the PIT
Nifty-500 price files that match clean split/bonus ratios and are probably
missed corporate actions (``results/check12_missed_ca.csv``,
``check13_inwindow_ca.csv``). Those CSVs guess the factor from a single day's
return, ``close(t-1) / close(t)``, which is contaminated by whatever the stock
actually did that day - so the guess is only as good as the assumption that the
real move was zero.

The measurement that replaces the guess
---------------------------------------
``data/equities_csv`` is a second, independently fetched, corporate-action
adjusted series. For a symbol present in both sources define

    r(t) = pit_close(t) / eq_close(t)

If neither source is missing anything, ``r`` is a constant (the two series can
differ by an overall level and that cancels out of every return). A corporate
action that one source adjusted for and the other did not turns ``r`` into a
step function, and the size of the step **is** the adjustment factor - measured
to five decimals, not inferred. So this script does not test the candidates from
check12/13 one at a time; it sweeps every symbol for ratio steps and then reports
which of the check12/13 candidates the sweep confirms, refutes, or cannot reach.

Reading the direction of a step
-------------------------------
Back-adjustment rescales the *past*. A source that missed a factor-``f`` action
therefore carries a past that is ``f`` times too high:

    step = r_before / r_after > 1  =>  PIT's past is too high  =>  PIT missed it
    step < 1                       =>  equities_csv's past is too high

Only ``step > 1`` is repairable here, and only that direction is written to
``ca_fixes.csv``. The ``step < 1`` cases are recorded as ``EQ_SUSPECT``: they are
evidence about ``data/equities_csv``, not about the PIT layer, and patching the
PIT layer to match a broken reference would corrupt the good series.

What a patch means
------------------
``(symbol, date, factor)`` means: every PIT bar strictly *before* ``date`` is
divided by ``factor`` (OHLC) and its volume multiplied by ``factor``, so that
rupee turnover - which the universe filter thresholds at Rs 1 cr - is unchanged.
``date`` is the ex-date: the first session already quoted on the new basis.

Outputs
-------
``ca_fixes.csv``            symbol, date, factor, evidence - the patch table
``ca_candidates_audit.csv`` every check12/13 candidate with its verdict
``ca_steps_all.csv``        every ratio step the sweep found, both directions
"""
from __future__ import annotations

import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Iterator

import numpy as np
import pandas as pd

DATA_DIR: Final[Path] = Path(__file__).resolve().parents[1]
REPO: Final[Path] = DATA_DIR.parent
PIT_DIR: Final[Path] = DATA_DIR / "pit" / "pit_nifty500_package" / "prices" / "dhan"
EQ_DIR: Final[Path] = DATA_DIR / "equities_csv"
CHECKS: Final[Path] = (REPO / "results" / "record" / "provenance"
                       / "pit_validation" / "results")
OUT_DIR: Final[Path] = Path(__file__).resolve().parent
sys.path.insert(0, str(DATA_DIR))
from ops_safety import atomic_csv, refresh_lock  # noqa: E402

REFRESH_LOCK: Final[Path] = DATA_DIR / "db" / ".refresh.lock"

MIN_OVERLAP: Final[int] = 120     # common sessions needed to trust a ratio
SMOOTH: Final[int] = 7            # centred median window; kills isolated bad prints
LEVEL_WINDOW: Final[int] = 20     # sessions used to measure a level
LEVEL_GAP: Final[int] = 5         # sessions skipped either side of a change point
GROUP_GAP: Final[int] = 10        # change points closer than this are one event
# 1% is above the noise floor of the ratio (the quietest symbols wander by about
# 0.3% on rounding alone) and low enough to catch rights-issue factors, which is
# where the small real events live: ABFRL 2020 at 1.0145, Tata Motors 2015 at
# 1.0107. Nothing spurious appeared between 2% and 1%.
MIN_STEP: Final[float] = 0.01
LEVEL_TOL: Final[float] = 0.005   # a session sits "at" a level within 0.5%
STABLE_FRAC: Final[float] = 0.90  # share of a window that must sit at its level
# Rounding-noise tolerance for snapping a measured step onto an exact ratio.
# Deliberately tiny. Genuine splits and bonuses measure to within 0.08% here
# (worst case ASHOKLEY 2011 at 2.00079), so snapping buys almost nothing on
# them - while the events that miss a clean ratio by 1-2% are exactly the ones
# where no clean ratio exists: demergers and rights issues, whose factor is set
# by relative valuations. Snapping those to 5/3 or 3/2 would replace a measured
# number with a wrong one, so the window is kept below where they live.
SNAP_TOL: Final[float] = 0.001

# Ratios Indian splits and bonuses actually use, as exact fractions.
CLEAN_RATIOS: Final[tuple[float, ...]] = (
    1.2, 1.25, 4 / 3, 1.4, 1.5, 5 / 3, 1.75, 2.0, 2.5, 3.0, 10 / 3, 4.0, 5.0,
    6.0, 7.5, 10.0, 20.0,
)

# Symbols the PIT layer knows under a pre-rename ticker. Every entry is checked
# below by ``_is_same_series``: the two files must agree up to a piecewise
# constant, which no unrelated company would.
ALIASES: Final[dict[str, str]] = {
    "TATAMOTORS": "TMPV",       # renamed on the 2025 CV/PV demerger
    "SRTRANSFIN": "SHRIRAMFIN",  # Shriram Transport -> Shriram Finance, 2022
    "MINDAIND": "UNOMINDA",     # Minda Industries -> Uno Minda, 2022
}


@dataclass(frozen=True)
class Step:
    symbol: str
    eq_symbol: str
    date: str
    step: float
    factor: float
    r_pre: float
    r_post: float
    n_pre: int
    n_post: int
    direction: str


def load_close(path: Path) -> pd.Series:
    frame = pd.read_csv(path, usecols=["date", "close"], parse_dates=["date"])
    frame = frame[frame["close"] > 0.0].drop_duplicates("date", keep="last")
    return frame.set_index("date")["close"].sort_index().astype(float)


def snap(value: float) -> float:
    best = min(CLEAN_RATIOS, key=lambda c: abs(c / value - 1.0))
    return best if abs(best / value - 1.0) <= SNAP_TOL else value


def _level(window: pd.Series) -> tuple[float, bool]:
    """Median of a ratio window and whether the window really sits at it."""
    if len(window) < 5:
        return float("nan"), False
    level = float(window.median())
    if not np.isfinite(level) or level <= 0.0:
        return float("nan"), False
    at_level = float(((window / level - 1.0).abs() < LEVEL_TOL).mean())
    return level, at_level >= STABLE_FRAC


def _groups(flags: np.ndarray) -> Iterator[tuple[int, int]]:
    """Indices where ``flags`` is True, merged when within ``GROUP_GAP``."""
    hits = np.flatnonzero(flags)
    if hits.size == 0:
        return
    start = prev = int(hits[0])
    for idx in hits[1:]:
        if int(idx) - prev > GROUP_GAP:
            yield start, prev
            start = int(idx)
        prev = int(idx)
    yield start, prev


def find_steps(symbol: str, eq_symbol: str, pit: pd.Series, eq: pd.Series) -> list[Step]:
    """Every persistent level change in ``pit / eq``, with its exact ex-date."""
    common = pit.index.intersection(eq.index)
    if len(common) < MIN_OVERLAP:
        return []
    ratio = (pit.loc[common] / eq.loc[common]).astype(float)
    ratio = ratio[np.isfinite(ratio) & (ratio > 0.0)]
    if len(ratio) < MIN_OVERLAP:
        return []

    # A centred median makes a one-day bad print in either source invisible,
    # which matters: those fire the raw change detector twice and would
    # otherwise be read as a step out and a step back.
    smooth = ratio.rolling(SMOOTH, center=True, min_periods=4).median()
    changed = np.abs(smooth.shift(1).to_numpy() / smooth.to_numpy() - 1.0) > MIN_STEP
    changed = np.nan_to_num(changed, nan=False).astype(bool)

    steps: list[Step] = []
    for first, last in _groups(changed):
        pre_slice = ratio.iloc[max(0, first - LEVEL_GAP - LEVEL_WINDOW): max(0, first - LEVEL_GAP)]
        post_slice = ratio.iloc[last + LEVEL_GAP: last + LEVEL_GAP + LEVEL_WINDOW]
        r_pre, pre_ok = _level(pre_slice)
        r_post, post_ok = _level(post_slice)
        if not (pre_ok and post_ok):
            continue
        value = r_pre / r_post
        if abs(value - 1.0) <= MIN_STEP:
            continue

        # The ex-date is the first PIT session no longer on the old basis. It is
        # found from the last session that still sits at the old level rather
        # than the first that sits at the new one, because the ex-date itself is
        # sometimes missing from equities_csv (ASHOKLEY 2025-07-16), which would
        # otherwise push the boundary a day late and corrupt one more return.
        window = ratio.iloc[max(0, first - LEVEL_GAP): last + LEVEL_GAP + 1]
        at_old = window.index[(window / r_pre - 1.0).abs() < LEVEL_TOL]
        last_old = at_old[-1] if len(at_old) else ratio.index[max(0, first - 1)]
        later = pit.index[pit.index > last_old]
        if len(later) == 0:
            continue
        ex_date = later[0]

        steps.append(Step(
            symbol=symbol,
            eq_symbol=eq_symbol,
            date=str(ex_date.date()),
            step=round(value, 5),
            factor=round(snap(value), 6) if value > 1.0 else float("nan"),
            r_pre=round(r_pre, 5),
            r_post=round(r_post, 5),
            n_pre=len(pre_slice),
            n_post=len(post_slice),
            direction="pit_missed_ca" if value > 1.0 else "eq_suspect",
        ))
    return steps


def _is_same_series(pit: pd.Series, eq: pd.Series) -> bool:
    """True when two files track one company: ratio piecewise constant."""
    common = pit.index.intersection(eq.index)
    if len(common) < MIN_OVERLAP:
        return False
    ratio = (pit.loc[common] / eq.loc[common]).astype(float)
    level = ratio.rolling(21, center=True, min_periods=5).median()
    return bool(((ratio / level - 1.0).abs() < LEVEL_TOL).mean() >= 0.95)


def sweep() -> tuple[list[Step], list[str]]:
    steps: list[Step] = []
    unreachable: list[str] = []
    for path in sorted(PIT_DIR.glob("*.csv")):
        symbol = path.stem
        eq_symbol = ALIASES.get(symbol, symbol)
        eq_path = EQ_DIR / f"{eq_symbol}.csv"
        if not eq_path.exists():
            unreachable.append(symbol)
            continue
        pit, eq = load_close(path), load_close(eq_path)
        if symbol in ALIASES and not _is_same_series(pit, eq):
            raise RuntimeError(f"alias {symbol} -> {eq_symbol} is not the same series")
        found = find_steps(symbol, eq_symbol, pit, eq)
        if not found and len(pit.index.intersection(eq.index)) < MIN_OVERLAP:
            unreachable.append(symbol)
            continue
        steps.extend(found)
    return steps, unreachable


# --------------------------------------------------------------------------- #
# reconciliation with the candidates the validation report raised
# --------------------------------------------------------------------------- #
def candidates() -> list[dict[str, str]]:
    rows = list(csv.DictReader((CHECKS / "check12_missed_ca.csv").open()))
    inwindow = {
        (r["file"][:-4], r["date"]) for r in csv.DictReader((CHECKS / "check13_inwindow_ca.csv").open())
    }
    out = []
    for row in rows:
        stem = row["file"][:-4]
        out.append({
            "symbol": stem,
            "date": row["date"],
            "ret_pct": row["ret_pct"],
            "implied_factor": row["implied_factor"],
            "flagged_clean": row["likely_missed_CA"],
            "in_membership_window": str((stem, row["date"]) in inwindow),
        })
    return out


def reconcile(cands: list[dict[str, str]], steps: list[Step], unreachable: set[str]) -> pd.DataFrame:
    by_symbol: dict[str, list[Step]] = {}
    for step in steps:
        by_symbol.setdefault(step.symbol, []).append(step)

    rows = []
    for cand in cands:
        symbol, date = cand["symbol"], pd.Timestamp(cand["date"])
        near = [
            s for s in by_symbol.get(symbol, [])
            if abs((pd.Timestamp(s.date) - date).days) <= 10
        ]
        if near:
            step = near[0]
            verdict = "CONFIRMED" if step.direction == "pit_missed_ca" else "EQ_SUSPECT"
            note = (f"ratio step {step.step:g} at {step.date} "
                    f"({step.r_pre:g} -> {step.r_post:g}); implied was {cand['implied_factor']}")
        elif symbol in unreachable:
            verdict = "UNREACHABLE"
            note = "no equities_csv counterpart (delisted or merged); cannot be verified or patched"
        else:
            verdict = "REFUTED"
            note = "equities_csv shows the same move: real price action, not a missed adjustment"
        rows.append({**cand, "verdict": verdict, "note": note})
    return pd.DataFrame(rows)


def build() -> int:
    steps, unreachable_list = sweep()
    unreachable = set(unreachable_list)
    cands = candidates()
    audit = reconcile(cands, steps, unreachable)

    all_steps = pd.DataFrame([s.__dict__ for s in steps]).sort_values(["symbol", "date"])
    atomic_csv(all_steps, OUT_DIR / "ca_steps_all.csv", index=False)
    atomic_csv(audit, OUT_DIR / "ca_candidates_audit.csv", index=False)

    flagged = {(c["symbol"], c["date"]) for c in cands if c["flagged_clean"] == "True"}
    patches = all_steps[all_steps["direction"] == "pit_missed_ca"].copy()
    patches["evidence"] = [
        f"pit/equities_csv({row.eq_symbol}) ratio {row.r_pre:g} over {row.n_pre} sessions before "
        f"-> {row.r_post:g} over {row.n_post} after; step {row.step:g}"
        + (f" snapped to {row.factor:g}" if abs(row.factor - row.step) > 1e-9 else "")
        + ("; flagged by check12" if (row.symbol, row.date) in flagged else "; found by ratio sweep only")
        for row in patches.itertuples()
    ]
    atomic_csv(
        patches[["symbol", "date", "factor", "evidence"]],
        OUT_DIR / "ca_fixes.csv",
        index=False,
    )

    print(f"symbols swept: {len(list(PIT_DIR.glob('*.csv')))}, "
          f"unreachable (no equities_csv): {len(unreachable)}")
    print(f"ratio steps found: {len(all_steps)} "
          f"({int((all_steps['direction'] == 'pit_missed_ca').sum())} PIT-missed, "
          f"{int((all_steps['direction'] == 'eq_suspect').sum())} equities_csv-suspect)")
    print(f"patches written: {len(patches)} across {patches['symbol'].nunique()} symbols")
    print("\ncheck12/13 candidate verdicts (clean-ratio rows only):")
    clean = audit[audit["flagged_clean"] == "True"]
    print(clean["verdict"].value_counts().to_string())
    print("\nall check12 rows:")
    print(audit["verdict"].value_counts().to_string())
    return 0


def main() -> int:
    with refresh_lock(REFRESH_LOCK):
        return build()


if __name__ == "__main__":
    raise SystemExit(main())
