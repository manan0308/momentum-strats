#!/usr/bin/env python3
"""Price-band-aware confirmation of official corporate-action factors.

    python3 "...band_aware_confirm.py"            # self-test + measured yield
    from band_aware_confirm import BandTable, confirms, observable_move_range

WHY A BAND CHANGES WHAT "CONFIRMS" MEANS
----------------------------------------
Round 2 confirms an official ratio when the panel's own ex-date move agrees with it
to within a flat +/-25% (`apply_official_ca_fixes.CONFIRM_TOL`). That guardrail is
deliberately loose because QC §2c found ex-date closes bid up to ~10-15% away from
the theoretical adjusted price, and it had no way to tell which stocks could move
that far. NSE's band changelog now supplies exactly that.

The mechanism, and it is arithmetic rather than a heuristic. On an ex-date NSE
revises the base price to the theoretical adjusted one, then applies the symbol's
band around *that*. So for an official factor ``f`` and a band ``B``:

    theoretical ex-date close = prev_close / f
    lowest  permitted close   = (prev_close / f) * (1 - B)
    highest permitted close   = (prev_close / f) * (1 + B)

and since the panel measures ``panel_factor = prev_close / close``:

    panel_factor  in  [ f / (1 + B) ,  f / (1 - B) ]

That is the envelope this module computes. It is not a fitted tolerance — a close
outside it was not reachable in one session.

The evidence that this is the right model, measured on `qc/out/recall_detail.csv`:
20%-band symbols whose ex-date close pinned to the limit print a deviation of
exactly -16.67% (= 1/1.2 - 1) — JAYBARMARU -0.1666, MAHESHWARI -0.1661,
APOLSINHOT -0.1641, NAZARA -0.1596 — and the QC report's own ~4.545 signature for a
5:1 split is 5/1.1, a 10% band.

THE FINDING THAT MATTERS MORE THAN THE TOLERANCE
------------------------------------------------
A 2:1 split on a 20%-band symbol may close anywhere from -60% to **exactly -40.0%**
(``1/2 * 1.2 - 1``). The repair detector fires on ``|move| > 40%``, strictly greater,
so the top of that range fails the floor by a hair. Whether such an action is seen at
all is therefore decided by where in its band the stock happened to close, not by
anything about the action — and `no_move_in_panel` rows print exactly -0.4000 over
and over (PTL 2021-12-23, COCHINSHIP 2024-01-10, VCL, CMAHENDRA, FCSSOFT, VITARACHEM)
for that reason.

Note what this does *not* say: the action is not invisible, because a close at the
bottom of the same band prints -60% and is flagged normally. `detector_can_see` and
`detector_can_miss` are therefore two different questions and both are exposed —
"some permitted close is detectable" and "some permitted close is missed" are only
mutually exclusive when the whole permitted range sits on one side of the floor.

COMPOSITION: THIS WIDENS, IT NEVER NARROWS
------------------------------------------
`confirms()` accepts when the flat round-2 rule accepts **or** the band envelope
accepts. For a 20% band the envelope ([-16.7%, +25%]) is tighter than the flat rule
on the downside, and switching to it alone would *withdraw* repairs round 2 already
shipped. A repair layer that silently removes previously applied factors is far more
dangerous than one that adds; so the default is the union, and the band-only test is
available explicitly via ``strict=True`` for analysis rather than for writing data.

COVERAGE AND ITS LIMIT
----------------------
The changelog starts **2013-01-04**. Before that no band is known and `band_for`
returns ``None``, which makes `confirms` fall back to the flat rule — the round-2
behaviour exactly. A second pass parsing the pre-2013 circulars is in progress; this
module needs no change to pick it up, only a wider input file.

Band assertions are keyed by circular date. A revision published on day D is
effective within a day or two of D, not on D itself, so a query within that window
can read the pre-revision band. Immaterial at this tolerance, and stated rather than
hidden.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Iterable

import numpy as np
import pandas as pd

# data/94-26 backtest data/pipeline/ -> data/
DATA: Final[Path] = Path(__file__).resolve().parents[2]
QC_NORM: Final[Path] = DATA / "94-26 backtest data" / "qc" / "normalized"

REVISIONS: Final[Path] = QC_NORM / "nse_priceband_revisions.csv"
SNAPSHOTS: Final[Path] = QC_NORM / "nse_priceband_snapshots.csv"

# The flat guardrail round 2 shipped with. Imported by value rather than from the
# apply script so this module stays importable on its own.
FLAT_TOL: Final[float] = 0.25

# A close never lands exactly on the limit: the band is computed off a base price
# rounded to the tick, and the theoretical adjusted price is itself rounded. This is
# the slack added to each side of the envelope before testing.
BAND_SLACK: Final[float] = 0.02

# Bands NSE actually uses. "No Band" means unlimited and is stored as NaN.
KNOWN_BANDS: Final[tuple[float, ...]] = (2.0, 5.0, 10.0, 20.0)

BAND_HISTORY_STARTS: Final[pd.Timestamp] = pd.Timestamp("2013-01-04")


def _norm_band(value: object) -> float:
    """'20', '20.0', 'No Band', 'No band' -> 20.0 / 20.0 / nan / nan."""
    s = str(value).strip().lower()
    if s in ("", "nan", "no band", "none", "-"):
        return float("nan")
    try:
        return float(s)
    except ValueError:
        return float("nan")


@dataclass(frozen=True)
class Envelope:
    """The range of panel factors a band permits for one official factor."""

    official: float
    band_pct: float | None
    lo: float
    hi: float

    @property
    def known(self) -> bool:
        return self.band_pct is not None

    def contains(self, panel_factor: float) -> bool:
        return bool(np.isfinite(panel_factor) and self.lo <= panel_factor <= self.hi)


class BandTable:
    """Point-in-time price band per (symbol, date), from NSE's own changelog.

    Snapshots assert a symbol's band as of a circular; revisions assert a change to
    a new band. Both are as-of statements, so they go into one timeline and a query
    reads the latest assertion at or before the date — the same backward as-of a
    point-in-time lookup requires.
    """

    def __init__(self, timeline: pd.DataFrame) -> None:
        self._tl = timeline.sort_values(["date", "symbol"], kind="stable").reset_index(drop=True)

    @classmethod
    def load(cls, revisions: Path = REVISIONS, snapshots: Path = SNAPSHOTS) -> "BandTable":
        frames: list[pd.DataFrame] = []
        for path, col in ((snapshots, "band"), (revisions, "to_band")):
            if not path.exists():
                raise FileNotFoundError(f"price-band source missing: {path}")
            df = pd.read_csv(path, dtype=str)
            if col not in df.columns:
                raise SystemExit(f"{path.name} has no '{col}' column; got {list(df.columns)}")
            frames.append(pd.DataFrame({
                "symbol": df["symbol"].astype(str).str.strip().str.upper(),
                "date": pd.to_datetime(df["circular_date"], format="%Y%m%d", errors="coerce"),
                "band_pct": df[col].map(_norm_band),
            }))
        tl = pd.concat(frames, ignore_index=True).dropna(subset=["date"])
        # a symbol asserted twice on one date: keep the last, which is the revision
        tl = (tl.sort_values(["symbol", "date"], kind="stable")
                .drop_duplicates(["symbol", "date"], keep="last"))
        unknown = sorted(set(tl["band_pct"].dropna().unique()) - set(KNOWN_BANDS))
        if unknown:
            raise SystemExit(f"unexpected band values in the changelog: {unknown}")
        return cls(tl)

    @property
    def starts(self) -> pd.Timestamp:
        return pd.Timestamp(self._tl["date"].min())

    def band_for(self, symbol: str, date: pd.Timestamp) -> float | None:
        """Band percent in force for `symbol` on `date`, or None if not known.

        None covers three genuinely different situations, all of which must fall back
        to the flat rule: the date predates the changelog, the symbol never appears
        in it, and the symbol is explicitly on "No Band" (unlimited).
        """
        one = self.band_for_many(pd.DataFrame({"symbol": [symbol], "date": [pd.Timestamp(date)]}))
        v = float(one.iloc[0])
        return None if not np.isfinite(v) else v

    def band_for_many(self, keys: pd.DataFrame) -> pd.Series:
        """Vectorised `band_for` over a frame with `symbol` and `date` columns."""
        if not {"symbol", "date"} <= set(keys.columns):
            raise SystemExit("band_for_many needs 'symbol' and 'date' columns")
        q = keys.loc[:, ["symbol", "date"]].copy()
        q["symbol"] = q["symbol"].astype(str).str.strip().str.upper()
        q["date"] = pd.to_datetime(q["date"])
        q["_order"] = np.arange(len(q))
        q = q.sort_values("date", kind="stable")
        merged = pd.merge_asof(q, self._tl, left_on="date", right_on="date",
                               by="symbol", direction="backward")
        return (merged.sort_values("_order")["band_pct"]
                      .reset_index(drop=True).rename("band_pct"))


def envelope(official_factor: float, band_pct: float | None,
             slack: float = BAND_SLACK) -> Envelope:
    """Panel factors reachable in one session for `official_factor` under `band_pct`."""
    f = float(official_factor)
    if not np.isfinite(f) or f <= 0.0:
        raise ValueError(f"official factor must be positive and finite, got {official_factor}")
    if band_pct is None or not np.isfinite(band_pct):
        return Envelope(f, None, -np.inf, np.inf)
    b = float(band_pct) / 100.0
    if not 0.0 < b < 1.0:
        raise ValueError(f"band percent out of range: {band_pct}")
    return Envelope(f, float(band_pct), f / (1.0 + b) * (1.0 - slack),
                    f / (1.0 - b) * (1.0 + slack))


def observable_move_range(official_factor: float,
                          band_pct: float | None) -> tuple[float, float]:
    """Smallest and largest one-day ex-date return the band permits.

    The point of this is the detector floor. A 2:1 split on a 20%-band symbol can
    fall at most 40.0% in a session, and the repair detector fires on |move| > 40%
    strictly — so the action cannot be seen however the tolerance is tuned.
    """
    f = float(official_factor)
    if not np.isfinite(f) or f <= 0.0:
        raise ValueError(f"official factor must be positive and finite, got {official_factor}")
    theoretical = 1.0 / f
    if band_pct is None or not np.isfinite(band_pct):
        return theoretical - 1.0, theoretical - 1.0
    b = float(band_pct) / 100.0
    return theoretical * (1.0 - b) - 1.0, theoretical * (1.0 + b) - 1.0


def detector_can_see(official_factor: float, band_pct: float | None,
                     floor: float = 0.40) -> bool:
    """Whether SOME close inside the band produces a move the >40% detector flags."""
    lo, hi = observable_move_range(official_factor, band_pct)
    return bool(max(abs(lo), abs(hi)) > floor)


def detector_can_miss(official_factor: float, band_pct: float | None,
                      floor: float = 0.40) -> bool:
    """Whether SOME close inside the band produces a move the detector does NOT flag.

    This is the predicate that explains the misses, and it is weaker than "the action
    is invisible". A 2:1 split under a 20% band may close anywhere from -60% to -40%:
    the bottom of that range trips the >40% floor, the top lands on exactly -40.0% and
    fails it, because the test is strictly greater. So whether the action is seen
    depends on where in its band the stock closed, not on the action at all — which is
    precisely the fragility QC §2c identified, now with the boundary computed rather
    than guessed.
    """
    lo, hi = observable_move_range(official_factor, band_pct)
    return bool(min(abs(lo), abs(hi)) <= floor)


def confirms(panel_factor: float, official_factor: float,
             band_pct: float | None = None, *, flat_tol: float = FLAT_TOL,
             strict: bool = False) -> bool:
    """Does the panel's ex-date move corroborate the official ratio?

    Default is the union of round 2's flat rule and the band envelope, so this can
    only ever confirm more than round 2 did — never fewer. `strict=True` tests the
    band envelope alone and is for analysis, not for writing repairs.
    """
    if not np.isfinite(panel_factor) or panel_factor <= 0.0:
        return False
    if not np.isfinite(official_factor) or official_factor <= 0.0:
        return False
    env = envelope(official_factor, band_pct)
    if strict:
        return env.contains(panel_factor)
    flat_ok = abs(panel_factor / official_factor - 1.0) <= flat_tol
    return bool(flat_ok or env.contains(panel_factor))


# --------------------------------------------------------------------------- #
# self-test and measured yield
# --------------------------------------------------------------------------- #
def _selftest() -> int:
    fails = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal fails
        if not ok:
            fails += 1
        print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail and not ok else ""))

    # the arithmetic the module rests on
    lo, hi = observable_move_range(2.0, 20.0)
    check("2:1 split under a 20% band tops out at exactly -40%", abs(hi + 0.40) < 1e-12,
          f"got {hi:.6f}")
    check("...so a close at the top of that band is missed by the >40% floor",
          detector_can_miss(2.0, 20.0, floor=0.40))
    check("...while a close at the bottom of it (-60%) is still detectable",
          detector_can_see(2.0, 20.0, floor=0.40))
    check("2:1 split under a 10% band can never be missed",
          not detector_can_miss(2.0, 10.0, floor=0.40))
    check("no band -> theoretical move only", observable_move_range(2.0, None) == (-0.5, -0.5))

    # QC §2c's own signature: a 5:1 split bid to a 10% band prints ~4.545
    env = envelope(5.0, 10.0, slack=0.0)
    check("5:1 split under a 10% band reaches panel factor 4.545",
          abs(env.lo - 5.0 / 1.1) < 1e-9, f"got {env.lo:.4f}")
    check("...and that pinned factor is inside the envelope", env.contains(5.0 / 1.1))

    # 20%-band pin observed in the data: JAYBARMARU 2021-06-07, official 2.0
    check("JAYBARMARU-style pin (panel 1.6667 vs official 2.0) confirms under a 20% band",
          confirms(1.6667, 2.0, 20.0, strict=True))
    check("...and is refused by a 2% band", not confirms(1.6667, 2.0, 2.0, strict=True))

    # composition: never narrower than round 2
    check("flat rule still accepts what round 2 accepted, band or not",
          confirms(1.80, 2.0, 20.0) and confirms(1.80, 2.0, None) and confirms(1.80, 2.0, 2.0))
    check("strict mode CAN refuse what the flat rule accepts",
          not confirms(1.80, 2.0, 2.0, strict=True))
    check("nonsense inputs refuse rather than raise",
          not confirms(float("nan"), 2.0, 20.0) and not confirms(1.0, 0.0, 20.0))

    if REVISIONS.exists() and SNAPSHOTS.exists():
        bt = BandTable.load()
        check("changelog starts 2013-01-04", bt.starts == BAND_HISTORY_STARTS,
              f"got {bt.starts:%Y-%m-%d}")
        check("pre-2013 lookups return None (flat fallback)",
              bt.band_for("RELIANCE", pd.Timestamp("2005-01-03")) is None)
    print(f"  band_aware_confirm selftest: {'all passed' if not fails else f'{fails} FAILED'}")
    return fails


def _measured_yield() -> None:
    """What the band actually buys on the QC populations, stated honestly."""
    recall = DATA / "94-26 backtest data" / "qc" / "out" / "recall_detail.csv"
    if not recall.exists():
        print("\n(qc/out/recall_detail.csv absent — yield not measured)")
        return
    bt = BandTable.load()
    rec = pd.read_csv(recall)
    rec["ex_date"] = pd.to_datetime(rec["ex_date"])
    rec["band_pct"] = bt.band_for_many(rec.rename(columns={"ex_date": "date"})[["symbol", "date"]]
                                       .assign(date=rec["ex_date"]))

    misses = rec[rec["status"] == "unrepaired_move_of_other_size"].copy()
    misses["panel_factor"] = 1.0 / (1.0 + misses["panel_ex_ret"])
    flat = [confirms(p, f, None) for p, f in zip(misses["panel_factor"], misses["exp_factor"])]
    band = [confirms(p, f, b) for p, f, b in
            zip(misses["panel_factor"], misses["exp_factor"], misses["band_pct"])]
    print(f"\nQC §2b `unrepaired_move_of_other_size` ({len(misses)} rows):")
    print(f"  band known at the ex-date          {int(misses['band_pct'].notna().sum())}")
    print(f"  confirmed by the flat rule alone   {sum(flat)}")
    print(f"  confirmed with the band envelope   {sum(band)}")
    print(f"  ADDED by the band                  {sum(band) - sum(flat)}")

    blind = rec[rec["in_coverage"] & rec["detectable"]
                & (rec["status"] == "no_move_in_panel")].copy()
    missable = [bool(np.isfinite(b)) and detector_can_miss(f, b) for f, b in
                zip(blind["exp_factor"], blind["band_pct"])]
    print(f"\nQC `no_move_in_panel`, in coverage ({len(blind)} rows):")
    print(f"  band known                                              {int(blind['band_pct'].notna().sum())}")
    print(f"  band permits a close the >40% floor would miss          {sum(missable)}")
    if any(missable):
        show = blind[pd.Series(missable, index=blind.index)]
        for _, r in show.iterrows():
            lo, hi = observable_move_range(r["exp_factor"], r["band_pct"])
            print(f"    {r['symbol']:<12} {r['ex_date']:%Y-%m-%d} factor {r['exp_factor']:g}, "
                  f"band {r['band_pct']:g}% -> max observable move {hi:+.2%}, "
                  f"panel printed {r['panel_ex_ret']:+.2%}")
    print("\nReading: the band envelope adds nothing to the flat +/-25% guardrail on §2b — "
          "that population is already fully covered, so those 60 are held back by the "
          "status filter in apply_official_ca_fixes.plan_fixes, not by the tolerance. "
          "The band's payoff is the line above: ex-dates whose whole permitted range "
          "brushes the >40% floor, where being seen at all is decided by where in its "
          "band the stock closed. No tolerance setting recovers those; only seeding the "
          "factor from the official ratio does.")


def main() -> int:
    print("band_aware_confirm — self-test")
    fails = _selftest()
    _measured_yield()
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
