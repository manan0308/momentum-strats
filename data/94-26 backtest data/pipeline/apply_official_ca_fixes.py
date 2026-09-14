#!/usr/bin/env python3
"""Round-2 corporate-action repair, seeded from NSE's published ratios.

    python3 "data/94-26 backtest data/pipeline/apply_official_ca_fixes.py"
    python3 "...apply_official_ca_fixes.py" --stage plan     # write the fixes CSV only
    python3 "...apply_official_ca_fixes.py" --stage apply    # rebuild the parquet only

WHY THIS EXISTS
---------------
Round 1 (``extend_all_market_1994.py --stage adjust``) infers every factor from
the price move alone and snaps it to a grid of 17 clean ratios. ``qc/QC_REPORT.md``
measured what that costs: 80 official actions the panel confirms to within 10%
were never repaired, and 39-47 more were repaired at a factor the exchange
disagrees with — which leaves a residual jump *and* marks the day handled.

The root cause is direction of inference. This pass reverses it: the factor comes
from the exchange's published ratio, and the panel's own ex-date move is used only
to CONFIRM it. A fix is written only when the panel move agrees with the official
factor to within ``CONFIRM_TOL``; everything else goes to a refusal list rather
than into the data. (QC §2c showed price-band bidding distorts the ex-date close
by up to ~10-15%, so the confirmation band is deliberately wider than the ±10%
the QC report compares at, and still far tighter than "trust the feed blindly".)

COMPOSITION, NOT REPLACEMENT
---------------------------
The 2,041 round-1 repairs in ``db/all_market_ca_candidates*.csv`` are untouched.
This script writes one new curated layer, ``db/all_market_ca_fixes_official.csv``,
and composes it over them:

    new factor present  -> that (symbol, date) is set to the official factor
    factor 1.0          -> the round-1 repair is REMOVED (1.0 adjusts nothing)
    (symbol, date) new  -> the repair is added

``db/all_market_pit.parquet`` is never written. Only ``all_market_adjusted.parquet``
is rebuilt, by the same rule the round-1 adjust stage uses: OHLC divided by the
cumulative factor still ahead of the bar, volume/deliv_qty multiplied by it,
turnover untouched.

WHAT THIS PASS DELIBERATELY DOES NOT DO
---------------------------------------
- Sub-40% official actions are handled by the separately audited round-3 layer.
  This planner does, however, repair official actions whose ex-date move exceeded
  the detector floor but whose observed size did not land on round 1's small
  hard-coded factor grid. Those rows used to be labelled
  ``unrepaired_move_of_other_size`` and silently excluded even when the exchange
  ratio and tape agreed.
- Repairs with no official counterpart are resolved name by name. Confirmed share-
  count actions are pinned in ``MANUALLY_VERIFIED_ACTIONS``; proved crashes, rights,
  demergers and cash distributions are withdrawn in ``FORCED_REMOVALS``. Anything
  genuinely unresolved remains exported to ``db/all_market_ca_unverified.csv``.
- Composite events (bonus plus rights, split plus demerger) that no single ratio
  describes stay unrepaired — snapping them to one factor would be wrong.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

# data/94-26 backtest data/pipeline/ -> data/
DATA: Final[Path] = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DATA))
from ops_safety import atomic_csv, atomic_parquet, refresh_lock  # noqa: E402

REPO: Final[Path] = DATA.parent
DB: Final[Path] = DATA / "db"
QC: Final[Path] = DATA / "94-26 backtest data" / "qc"

PIT: Final[Path] = DB / "all_market_pit.parquet"
ADJ: Final[Path] = DB / "all_market_adjusted.parquet"
CA_2016: Final[Path] = DB / "all_market_ca_candidates.csv"
CA_PRE2016: Final[Path] = DB / "all_market_ca_candidates_pre2016.csv"

FIXES: Final[Path] = DB / "all_market_ca_fixes_official.csv"
REFUSALS: Final[Path] = DB / "all_market_ca_fixes_refused.csv"
UNVERIFIED: Final[Path] = DB / "all_market_ca_unverified.csv"
SUB40: Final[Path] = DB / "all_market_ca_sub40_official.csv"
RESIDUAL: Final[Path] = DB / "_residual_moves_1994_2026.csv"
REFRESH_LOCK: Final[Path] = DB / ".refresh.lock"

# A repair is only written when the panel's own ex-date move agrees with the
# official ratio this closely. QC §2c: heavily-bid split ex-dates close at the
# +10% band, and a handful of the misses sit near 15%; beyond that the move is
# telling a different story than the feed and must not be snapped.
CONFIRM_TOL: Final[float] = 0.25

# These are the only recall outcomes the official-seeded planner may repair.  The
# third status is important: it means the move was large and the action ratio was
# parsed from the official feed, but round 1's heuristic factor grid did not accept
# the observed tape size.  It is evidence *for* checking the official ratio, not a
# reason to discard the action.  The same factor-space confirmation below is still
# mandatory, so an uncertain row is written to REFUSALS rather than adjusted.
OFFICIAL_REPAIR_STATUSES: Final[frozenset[str]] = frozenset(
    {
        "MISSED_price_move_matches_official",
        "repaired_at_different_factor",
        "unrepaired_move_of_other_size",
    }
)

# Confirmed spurious in QC §1c: JETAIRWAYS was in insolvency proceedings in June
# 2019 and the +89.9% print is a distressed rebound, not a 2:1 consolidation.
# Removed unconditionally — a factor below 1 inflates the entire pre-event history.
#
# The two 2012/2013 rows are the round-3 dividend-phantom withdrawals (QC §5d). A
# mega special dividend produces the same one-day collapse the >40% detector hunts
# for, so both were repaired as splits; but the drop is cash leaving the company,
# not a share-count change, so dividing all prior closes by 2.0 / 2.5 corrupts the
# pre-event history instead of repairing it. Dividends are out of scope for a
# share-count adjustment by construction — the only clean fix is withdrawal.
# These live here, not only in the fixes CSV, because ``--stage plan`` regenerates
# that CSV from the official feed on every run: a row appended by hand would
# survive ``--stage apply`` and then silently vanish on the next replan.
FORCED_REMOVALS: Final[tuple[tuple[str, str, str], ...]] = (
    (
        "JETAIRWAYS",
        "2019-06-20",
        "spurious reverse-split repair: +89.9% print is an insolvency-news rebound, "
        "no official action (QC_REPORT.md §1c)",
    ),
    (
        "SWELECTES",
        "2012-07-17",
        "special dividend misread as split, QC_REPORT §5d: Rs 123.00 per share on a "
        "prev_close of Rs 282.55 (43.5% yield) against a -48.0% ex-date move; the "
        "factor-2 repair is a phantom",
    ),
    (
        "STAR",
        "2013-12-19",
        "special dividend misread as split, QC_REPORT §5d: Rs 500.00 per share on a "
        "prev_close of Rs 882.30 (56.7% yield) against a -57.6% ex-date move; the "
        "factor-2.5 repair is a phantom",
    ),
    (
        "COREPROTEC",
        "2008-10-13",
        "genuine market crash misread as a factor-2.5 action: the raw bar traded "
        "from 136.65 to 163.00 to 57.60 and closed 59.85 on 23.7m shares; the same "
        "issuer's later 2013 crash was likewise lender/margin selling, and no "
        "share-count action exists on this date",
    ),
    (
        "UNITECH",
        "2008-10-24",
        "genuine Global Financial Crisis selloff misread as a factor-2 action: "
        "contemporaneous coverage records Unitech losing half its value that day, "
        "while the company's Dec-2008 filing still reports Rs 2 face value",
    ),
    (
        "PIRGLASS",
        "2009-08-11",
        "ex-rights value transfer misread as a factor-2 split: Piramal Glass issued "
        "7 rights shares for every 2 held at Rs 30; rights are not a multiplicative "
        "share-count adjustment and remain unadjusted by policy",
    ),
    (
        "WEIZMANIND",
        "2010-12-08",
        "demerger value transfer misread as a factor-3 split: Weizmann separated its "
        "forex and power businesses into Weizmann Forex and Karma Energy; a demerger "
        "is not a single multiplicative share-count action",
    ),
    (
        "GTL",
        "2011-06-20",
        "genuine 62% panic selloff misread as a factor-2.5 action; contemporaneous "
        "market reports attribute the collapse to intense selling, debt/fund-raising "
        "concerns and rumours, not a corporate action",
    ),
    (
        "COREEDUTEC",
        "2013-02-25",
        "genuine 62% pledged-share/margin crash misread as a factor-2.5 action; "
        "contemporaneous reports explicitly record the crash and lender selling",
    ),
    (
        "FINANTECH",
        "2013-08-01",
        "genuine NSEL-crisis crash misread as a factor-3 action; NSEL suspended "
        "contracts and Financial Technologies fell about 65% on the news",
    ),
    (
        "FOURSOFT",
        "2013-10-17",
        "Rs 29 special dividend plus approved 50% capital reduction misread as a "
        "factor-3 split; SEBI orders record both cash distributions and the exact "
        "Rs 42.15 to Rs 13.80 price adjustment. Dividends/capital repayments are "
        "outside the share-count adjustment policy",
    ),
)

# Name-by-name resolution of the remaining round-1 repairs that the NSE corporate-
# action API did not corroborate.  Each row is supported by an exchange/company
# filing and a clean tape factor.  Keeping the row here moves it out of the standing
# ``all_market_ca_unverified.csv`` list and makes the decision reproducible when
# ``--stage plan`` regenerates every ledger.
#
# SUNTV is also deliberately here.  NSE's normalized feed exposes only its 1:1 bonus
# (factor 2), while the company's 2006-07 BSE annual report states that the same book
# closure implemented BOTH Rs10->Rs5 subdivision and a 1:1 bonus.  The combined
# factor is 4, exactly what the raw tape printed; the old three-row refusal ledger was
# therefore incomplete, not evidence that factor 4 was unsafe.
MANUALLY_VERIFIED_ACTIONS: Final[
    tuple[tuple[str, str, float, str, str], ...]
] = (
    ("NIRMA", "2007-03-14", 2.0, "company/exchange history", "Rs10->Rs5 subdivision"),
    ("SUNTV", "2007-07-23", 4.0, "BSE annual report 2006-07", "Rs10->Rs5 subdivision plus 1:1 bonus"),
    ("MBSWITCH", "2012-12-21", 10.0, "company corporate-action history", "Rs10->Re1 subdivision"),
    ("VIKASGLOB", "2014-03-27", 10.0, "BSE/company history", "10-for-1 subdivision"),
    ("VIKASGLOB", "2014-11-13", 2.5, "BSE/company history", "3:2 bonus; total shares 2.5x"),
    ("TIDEWATER", "2016-03-16", 4.0, "company corporate-action history", "Rs10->Rs5 subdivision plus 1:1 bonus"),
    ("EXCEL", "2018-01-23", 3.0, "BSE annual report 2017-18", "2:1 bonus; total shares 3x"),
    ("PHILIPCARB", "2018-04-19", 5.0, "BSE placement document", "Rs10 share split into five Rs2 shares"),
    ("MCDOWELL-N", "2018-06-15", 5.0, "BSE annual report 2018-19", "1:5 stock split"),
    ("GUJGASLTD", "2019-01-15", 5.0, "BSE annual report 2018-19", "Rs10->Rs2 subdivision"),
    ("KARDA", "2020-07-02", 5.0, "BSE annual report 2020-21", "Rs10->Rs2 subdivision"),
    ("TIDEWATER", "2021-07-26", 5.0, "BSE annual report 2021-22", "Rs5->Rs2 subdivision plus 1:1 bonus"),
    ("KARDA", "2021-08-12", 10.0, "BSE annual report and bonus filing", "Rs2->Re1 subdivision plus 4:1 bonus"),
    ("GODHA", "2022-01-20", 2.0, "NSE/company corporate action", "1:1 bonus"),
    ("INTEGRA", "2022-02-07", 3.0, "company exchange filing", "Rs3->Re1 subdivision; tape resumes on first post-action print"),
    ("GODHA", "2022-03-24", 10.0, "NSE/CML/51627", "Rs10->Re1 subdivision"),
    ("TIPSINDLTD", "2023-04-21", 10.0, "BSE annual report 2022-23", "Rs10->Re1 subdivision"),
)

# A missing bhavcopy makes round 1 attach an action to the following session: its
# close-to-close scan cannot see the true ex-date bar. Once that session is recovered,
# the old factor must be withdrawn and re-added on the source-confirmed bar. Keep these
# moves in code so `--stage plan` reproduces them; hand-appended CSV rows would vanish
# on the next refresh.
RECOVERED_SESSION_REDATES: Final[
    tuple[tuple[str, str, str, float, str], ...]
] = (
    (
        "ORIENTABRA", "2009-08-13", "2009-08-12", 2.0,
        "NSE official bonus 1:1 ex-date 2009-08-12; recovered legacy bhavcopy "
        "prints PREV_CLOSE 42.80 -> close 21.50 on that date",
    ),
    (
        "GODREJPROP", "2013-11-22", "2013-11-21", 2.0,
        "NSE official face-value change Rs 10 -> Rs 5 ex-date 2013-11-21; "
        "recovered bhavcopy prints PREV_CLOSE 361.00 -> close 180.15 on that date",
    ),
)

FIX_COLUMNS: Final[tuple[str, ...]] = (
    "symbol",
    "isin",
    "date",
    "old_factor",
    "new_factor",
    "action_source",
    "reason",
)


def log(msg: str) -> None:
    print(msg, flush=True)


def load_qc_module():
    """Import ``qc/qc_crosscheck.py`` as a module — read-only reuse, never edited.

    Its ratio parser handles the cases that make this job correct rather than
    merely mechanical: bonus-debenture refusals, ISIN-vs-ticker matching, and
    compounding co-dated bonus+split rows into one divisor. Reimplementing it
    here would be a second thing to keep right.
    """
    path = QC / "qc_crosscheck.py"
    if not path.exists():
        raise FileNotFoundError(f"QC cross-check missing: {path}")
    spec = importlib.util.spec_from_file_location("qc_crosscheck", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qc_crosscheck"] = mod
    spec.loader.exec_module(mod)
    if mod.selftest() > 0:
        raise SystemExit("ratio parser selftest failed — refusing to write repairs")
    return mod


def load_round1_actions(qc) -> pd.DataFrame:
    """The 2,041 curated round-1 repairs.

    Loaded through QC's own reader — same concat order as ``stage_adjust`` uses —
    so the cross-check runs against exactly the rows this script composes over,
    and the ``era`` / ``source_file`` columns QC's output carries survive.
    """
    actions = qc.load_repairs()
    actions["symbol"] = actions["symbol"].astype(str).str.strip().str.upper()
    n_unique = len(actions.drop_duplicates(subset=["symbol", "date"]))
    if n_unique != len(actions):
        raise SystemExit(
            f"the two round-1 lists collide on {len(actions) - n_unique} (symbol, date) keys; "
            "stage_adjust drops the later one silently — resolve before composing"
        )
    bad = actions[~np.isfinite(actions["implied_factor"]) | (actions["implied_factor"] <= 0)]
    if len(bad):
        raise SystemExit(f"{len(bad)} non-positive implied factors in the round-1 lists")
    return actions.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)


# --------------------------------------------------------------------------- #
# planning: derive the fix list from the official feed
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PanelMove:
    """The largest single-session move the panel printed near an ex-date."""

    symbol: str
    date: pd.Timestamp
    factor: float
    ret: float


class PanelIndex:
    """Row positions of the price panel, keyed by both symbol and ISIN.

    Keyed both ways for the same reason QC's recall pass is: NSE's feed reports
    the issuer's *current* ticker, so a 2006 action on Infosys arrives as INFY
    while the panel of that era holds INFOSYSTCH. Positions rather than copies
    keep an 11M-row panel indexable without duplicating it.
    """

    def __init__(self, panel: pd.DataFrame, cal) -> None:
        self._ordinal = cal.index_of(panel["date"]).astype(np.int64)
        self._date = panel["date"].to_numpy()
        self._symbol = panel["symbol"].to_numpy()
        self._close = panel["close"].to_numpy(dtype=float)
        self._by_key: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for key in ("symbol", "isin"):
            for name, grp in panel.groupby(key, sort=False):
                name = str(name)
                if name in self._by_key:
                    continue
                pos = grp.index.to_numpy(dtype=np.int64)
                # The canonical panel is sorted by (symbol, date), not by ISIN.
                # An issuer that changes ticker therefore contributes two date
                # blocks in symbol-alphabetical order.  Sorting raw row positions
                # leaves those blocks out of chronology, which makes searchsorted
                # return an empty window and silently refuses valid ISIN-only
                # matches (BOROSIL/BORORENEW 2018-08-02 was the regression case).
                order = np.argsort(self._ordinal[pos], kind="stable")
                pos = pos[order]
                self._by_key[name] = (self._ordinal[pos], pos)

    def __contains__(self, key: str) -> bool:
        return key in self._by_key

    def largest_move(self, key: str, ordinal: int, window: int) -> PanelMove | None:
        """Biggest |one-day return| within ``window`` sessions of ``ordinal``.

        Mirrors ``qc_crosscheck.analyse_recall`` so the panel factor this script
        confirms against is the same number the QC report tabulated.
        """
        entry = self._by_key.get(key)
        if entry is None:
            return None
        ords, pos = entry
        lo = max(int(np.searchsorted(ords, ordinal - window)) - 1, 0)
        hi = int(np.searchsorted(ords, ordinal + window + 1))
        seg = pos[lo:hi]
        if len(seg) < 2:
            return None
        closes = self._close[seg]
        with np.errstate(divide="ignore", invalid="ignore"):
            rets = closes[1:] / closes[:-1] - 1.0
            ratios = closes[:-1] / closes[1:]
        ok = np.isfinite(rets) & np.isfinite(ratios)
        if not ok.any():
            return None
        j = int(np.argmax(np.where(ok, np.abs(rets), -np.inf)))
        bar = int(seg[j + 1])
        return PanelMove(
            symbol=str(self._symbol[bar]),
            date=pd.Timestamp(self._date[bar]),
            factor=float(ratios[j]),
            ret=float(rets[j]),
        )


def _confirms(panel_factor: float, official_factor: float) -> bool:
    if not np.isfinite(panel_factor) or official_factor <= 0.0:
        return False
    return abs(panel_factor / official_factor - 1.0) <= CONFIRM_TOL


def cross_check(qc, panel: pd.DataFrame, round1: pd.DataFrame) -> tuple:
    """Run QC's own precision and recall passes against a given repair list.

    Returned unchanged from ``qc_crosscheck`` so the round-2 numbers are produced
    by the same code that produced the round-1 ones in ``qc/QC_REPORT.md``.
    """
    cal = qc.Calendar(panel["date"].unique())
    ca = qc.load_official_ca()
    etf_symbols = set(panel.loc[panel["is_etf"], "symbol"].str.upper().unique())
    prec = qc.analyse_precision(round1, ca, cal, etf_symbols)
    rec = qc.analyse_recall(ca, round1, panel, qc.load_large_moves(), cal)
    return cal, prec, rec


def plan_fixes(
    qc,
    panel: pd.DataFrame,
    round1: pd.DataFrame,
    cal,
    prec: pd.DataFrame,
    rec: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (fixes, refusals), both keyed on the panel's own (symbol, date)."""
    panel_idx = PanelIndex(panel, cal)
    rep_sym, rep_isin, rep_ord = qc.build_match_keys(round1, cal, "date")

    # coverage spans, so a fix is never written outside the issuer's own history
    sym_span = panel.groupby("symbol")["date"].agg(["min", "max"])
    isin_span = panel.groupby("isin")["date"].agg(["min", "max"])

    fixes: list[dict[str, object]] = []
    refusals: list[dict[str, object]] = []
    seen: set[tuple[str, pd.Timestamp]] = set()

    # ---- source A: the recall side (QC §2d) -------------------------------- #
    target = rec[
        rec["detectable"]
        & rec["in_coverage"]
        & rec["status"].isin(OFFICIAL_REPAIR_STATUSES)
    ].sort_values(["ex_date", "symbol"], kind="stable")

    truth_ord = cal.index_of(target["ex_date"])

    for n, (_, row) in enumerate(target.iterrows()):
        sym = str(row["symbol"]).strip().upper()
        isin = str(row["isin"]).strip().upper()
        official = float(row["exp_factor"])
        ordi = int(truth_ord[n])

        by_sym = sym in sym_span.index and (
            sym_span.at[sym, "min"] <= row["ex_date"] <= sym_span.at[sym, "max"]
        )
        series_key = sym if by_sym else isin

        # an already-applied repair pins the exact bar to correct; otherwise the
        # panel's own largest move in the window is the bar the action landed on
        hits = qc.candidates_near(sym, isin, ordi, rep_sym, rep_isin, rep_ord)
        hits = sorted(hits, key=lambda p: (abs(int(rep_ord[p]) - ordi), p))
        move = panel_idx.largest_move(series_key, ordi, qc.WINDOW_SESSIONS)

        if hits:
            p = hits[0]
            fix_symbol = str(round1["symbol"].iat[p]).strip().upper()
            fix_date = pd.Timestamp(round1["date"].iat[p])
            fix_isin = str(round1["isin"].iat[p])
            old_factor = float(round1["implied_factor"].iat[p])
            # the repaired bar's own move is the sharpest evidence available
            panel_factor = 1.0 / (1.0 + float(round1["ret"].iat[p]))
        elif move is not None:
            fix_symbol = move.symbol
            fix_date = move.date
            fix_isin = isin
            old_factor = np.nan
            panel_factor = move.factor
        else:
            refusals.append(
                {
                    "symbol": sym,
                    "isin": isin,
                    "date": row["ex_date"],
                    "official_factor": official,
                    "panel_factor": np.nan,
                    "reason": "no priceable session near the ex-date",
                    "status": row["status"],
                }
            )
            continue

        if np.isfinite(old_factor) and abs(old_factor - official) < 1e-9:
            continue  # already at the official factor; nothing to change

        if not _confirms(panel_factor, official):
            refusals.append(
                {
                    "symbol": fix_symbol,
                    "isin": fix_isin,
                    "date": fix_date,
                    "official_factor": official,
                    "panel_factor": panel_factor,
                    "reason": (
                        f"panel move disagrees with official ratio by "
                        f"{abs(panel_factor / official - 1.0):.1%} (> {CONFIRM_TOL:.0%})"
                    ),
                    "status": row["status"],
                }
            )
            continue

        key = (fix_symbol, fix_date)
        if key in seen:
            continue
        seen.add(key)
        fixes.append(
            {
                "symbol": fix_symbol,
                "isin": fix_isin,
                "date": fix_date,
                "old_factor": old_factor,
                "new_factor": official,
                "action_source": f"NSE CA feed · {row['action_type']} · {row['exp_kind']}",
                "reason": (
                    f"QC §2d {row['status']}: official ex-date {row['ex_date']:%Y-%m-%d}, "
                    f"panel factor {panel_factor:.3f} confirms {official:g}"
                ),
            }
        )

    # ---- source B: the precision side (QC §1d) ----------------------------- #
    # Same phenomenon counted from the repair's end rather than the action's; the
    # two lists overlap, so ``seen`` dedupes on the panel key they share.
    mismatch = prec[
        (prec["verdict"] == "date_match_factor_mismatch") & prec["official_factor"].notna()
    ].sort_values(["date", "symbol"], kind="stable")

    for _, row in mismatch.iterrows():
        fix_symbol = str(row["symbol"]).strip().upper()
        fix_date = pd.Timestamp(row["date"])
        official = float(row["official_factor"])
        old_factor = float(row["implied_factor"])
        panel_factor = 1.0 / (1.0 + float(row["ret"]))
        key = (fix_symbol, fix_date)
        if key in seen or abs(old_factor - official) < 1e-9:
            continue
        if not _confirms(panel_factor, official):
            refusals.append(
                {
                    "symbol": fix_symbol,
                    "isin": row["isin"],
                    "date": fix_date,
                    "official_factor": official,
                    "panel_factor": panel_factor,
                    "reason": (
                        f"panel move disagrees with official ratio by "
                        f"{abs(panel_factor / official - 1.0):.1%} (> {CONFIRM_TOL:.0%})"
                    ),
                    "status": "date_match_factor_mismatch",
                }
            )
            continue
        seen.add(key)
        fixes.append(
            {
                "symbol": fix_symbol,
                "isin": row["isin"],
                "date": fix_date,
                "old_factor": old_factor,
                "new_factor": official,
                "action_source": f"NSE CA feed · {row['official_detail']}",
                "reason": (
                    f"QC §1d repaired at {old_factor:g} against official {official:g}; "
                    f"panel factor {panel_factor:.3f} confirms the official one"
                ),
            }
        )

    # ---- source C: unconditional removals ---------------------------------- #
    for sym, date_s, why in FORCED_REMOVALS:
        date = pd.Timestamp(date_s)
        match = round1[(round1["symbol"] == sym) & (round1["date"] == date)]
        if match.empty:
            log(f"plan: forced removal {sym} {date:%Y-%m-%d} not present in round 1 — skipped")
            continue
        key = (sym, date)
        if key in seen:
            raise SystemExit(f"{sym} {date:%Y-%m-%d} is both a forced removal and a fix")
        seen.add(key)
        fixes.append(
            {
                "symbol": sym,
                "isin": str(match["isin"].iat[0]),
                "date": date,
                "old_factor": float(match["implied_factor"].iat[0]),
                "new_factor": 1.0,  # 1.0 adjusts nothing — this is the removal
                "action_source": "manual · QC_REPORT.md §1c",
                "reason": why,
            }
        )

    # ---- source D: name-by-name verified actions absent/incomplete in API --- #
    verified_keys: set[tuple[str, pd.Timestamp]] = set()
    for sym, date_s, factor, source, detail in MANUALLY_VERIFIED_ACTIONS:
        date = pd.Timestamp(date_s)
        key = (sym, date)
        if key in seen:
            raise SystemExit(f"manual verification collides with another fix: {sym} {date_s}")
        match = round1[(round1["symbol"] == sym) & (round1["date"] == date)]
        if match.empty:
            raise SystemExit(
                f"verified action {sym} {date_s} has no round-1 repair to confirm"
            )
        old_factor = float(match["implied_factor"].iat[0])
        if not np.isclose(old_factor, factor, rtol=0.0, atol=1e-9):
            raise SystemExit(
                f"verified action {sym} {date_s} expected round-1 factor {factor:g}, "
                f"found {old_factor:g}"
            )
        seen.add(key)
        verified_keys.add(key)
        fixes.append(
            {
                "symbol": sym,
                "isin": str(match["isin"].iat[0]),
                "date": date,
                "old_factor": old_factor,
                "new_factor": factor,
                "action_source": f"manual verification · {source}",
                "reason": f"name-by-name review confirmed {detail}; raw tape factor {old_factor:g}",
            }
        )

    # A manual source can correct an incomplete API row (SUNTV).  Once the
    # combined action is proved, leaving the same key in the refusal ledger would
    # make the canonical audit contradict itself.
    refusals = [
        row
        for row in refusals
        if (str(row["symbol"]).strip().upper(), pd.Timestamp(row["date"]))
        not in verified_keys
    ]

    # ---- source E: action dates exposed by recovered bhavcopies ------------ #
    for sym, old_date_s, new_date_s, factor, why in RECOVERED_SESSION_REDATES:
        old_date, new_date = pd.Timestamp(old_date_s), pd.Timestamp(new_date_s)
        match = round1[(round1["symbol"] == sym) & (round1["date"] == old_date)]
        if match.empty:
            corrected = round1[
                (round1["symbol"] == sym) & (round1["date"] == new_date)
            ]
            if len(corrected) == 1 and np.isclose(
                float(corrected["implied_factor"].iat[0]), factor,
                rtol=0.0, atol=1e-9,
            ):
                log(
                    f"plan: session-recovery redate {sym} already canonical on "
                    f"{new_date:%Y-%m-%d} — no override needed"
                )
                continue
            raise SystemExit(
                f"session-recovery redate {sym} has neither the old "
                f"{old_date:%Y-%m-%d} repair nor the expected {factor:g} factor on "
                f"{new_date:%Y-%m-%d}"
            )
        old_key, new_key = (sym, old_date), (sym, new_date)
        if old_key in seen or new_key in seen:
            raise SystemExit(f"session-recovery redate collides with another fix: {sym}")
        seen.update({old_key, new_key})
        isin = str(match["isin"].iat[0])
        old_factor = float(match["implied_factor"].iat[0])
        fixes.extend(
            [
                {
                    "symbol": sym,
                    "isin": isin,
                    "date": old_date,
                    "old_factor": old_factor,
                    "new_factor": 1.0,
                    "action_source": "manual · recovered-session redate",
                    "reason": f"superseded by recovered ex-date {new_date:%Y-%m-%d}: {why}",
                },
                {
                    "symbol": sym,
                    "isin": isin,
                    "date": new_date,
                    "old_factor": np.nan,
                    "new_factor": factor,
                    "action_source": "NSE CA feed · recovered-session redate",
                    "reason": why,
                },
            ]
        )

    fix_df = (
        pd.DataFrame(fixes, columns=list(FIX_COLUMNS))
        .sort_values(["symbol", "date"], kind="stable")
        .reset_index(drop=True)
    )
    ref_df = pd.DataFrame(
        refusals,
        columns=["symbol", "isin", "date", "official_factor", "panel_factor", "reason", "status"],
    ).sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    return fix_df, ref_df


def export_review_lists(prec: pd.DataFrame, rec: pd.DataFrame) -> tuple[int, int]:
    """Write the two standing review lists. Neither changes any price."""
    removed = {(s, pd.Timestamp(d)) for s, d, _ in FORCED_REMOVALS}
    verified = {(s, pd.Timestamp(d)) for s, d, *_ in MANUALLY_VERIFIED_ACTIONS}
    resolved = removed | verified
    unex = prec[prec["uncorroborated_reason"] == "UNEXPLAINED"].copy()
    keep = [
        (s, pd.Timestamp(d)) not in resolved for s, d in zip(unex["symbol"], unex["date"])
    ]
    unex = unex[pd.Series(keep, index=unex.index)]
    unex = unex.loc[
        :, ["symbol", "isin", "date", "series", "ret", "implied_factor", "close", "era"]
    ].sort_values(["date", "symbol"], kind="stable")
    unex["comment"] = "unresolved after name-by-name review"
    atomic_csv(unex, UNVERIFIED, index=False)

    sub40 = rec[(~rec["detectable"]) & rec["in_coverage"]].loc[
        :,
        [
            "symbol",
            "isin",
            "ex_date",
            "era",
            "action_type",
            "ratio_details",
            "exp_kind",
            "exp_factor",
            "exp_move",
            "panel_ex_ret",
            "status",
        ],
    ].sort_values(["ex_date", "symbol"], kind="stable")
    sub40["comment"] = (
        "below the >40% one-day detector floor — unrepaired by design, NOT touched in "
        "round 2; changing the floor re-opens every published number"
    )
    atomic_csv(sub40, SUB40, index=False)
    return len(unex), len(sub40)


# --------------------------------------------------------------------------- #
# applying: compose the layers and rebuild the adjusted panel
# --------------------------------------------------------------------------- #
def compose_actions(round1: pd.DataFrame, fixes: pd.DataFrame) -> pd.DataFrame:
    """Round-1 repairs with the official fixes layered over them.

    Rows left at factor 1.0 are dropped: a factor of 1 divides nothing, so
    carrying it would only inflate the action count with no-ops.
    """
    out = round1.copy()
    out["symbol"] = out["symbol"].astype(str).str.strip().str.upper()
    keyed = out.set_index(["symbol", "date"])
    if keyed.index.has_duplicates:
        raise SystemExit("round-1 action list has duplicate (symbol, date) keys")

    added: list[dict[str, object]] = []
    n_changed = n_removed = 0
    for _, fix in fixes.iterrows():
        key = (str(fix["symbol"]).strip().upper(), pd.Timestamp(fix["date"]))
        new_factor = float(fix["new_factor"])
        if not np.isfinite(new_factor) or new_factor <= 0.0:
            raise SystemExit(f"fix for {key} has a non-positive factor: {new_factor}")
        if key in keyed.index:
            keyed.loc[key, "implied_factor"] = new_factor
            if new_factor == 1.0:
                n_removed += 1
            else:
                n_changed += 1
        else:
            added.append(
                {
                    "symbol": key[0],
                    "isin": fix["isin"],
                    "date": key[1],
                    "series": "",
                    "ret": np.nan,
                    "implied_factor": new_factor,
                    "close": np.nan,
                    "prev_close_from_series": np.nan,
                    "prev_close_in_file": np.nan,
                    "session_gap": np.nan,
                }
            )

    composed = keyed.reset_index()
    if added:
        composed = pd.concat([composed, pd.DataFrame(added)], ignore_index=True)
    composed = composed[composed["implied_factor"] != 1.0]
    composed = composed.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    log(
        f"compose: {len(round1):,} round-1 -> {len(composed):,} actions "
        f"({len(added)} added, {n_changed} re-factored, {n_removed} removed)"
    )
    return composed


def load_fix_layers(extra: list[Path] | None) -> pd.DataFrame:
    """The official fixes CSV with any additional round-3 layers stacked on top.

    Round 3 brings fix lists this script does not generate — sub-40% official actions,
    BSE pre-2006 corroborations, demerger factors — each produced by its own pass in
    this same seven-column format. They are layered rather than merged into
    ``all_market_ca_fixes_official.csv`` for one concrete reason: ``--stage plan``
    regenerates that file from the NSE feed on every run, so anything written into it
    by another pass would survive one apply and then silently vanish. Later layers win
    on a shared (symbol, date), which makes the ordering on the command line the
    precedence order.
    """
    if not FIXES.exists():
        raise SystemExit(f"{FIXES} missing — run --stage plan first")
    layers = [(FIXES.name, pd.read_csv(FIXES, parse_dates=["date"]))]
    for path in extra or []:
        if not path.exists():
            raise SystemExit(f"--extra-fixes layer not found: {path}")
        df = pd.read_csv(path, parse_dates=["date"])
        missing = set(FIX_COLUMNS) - set(df.columns)
        if missing:
            raise SystemExit(
                f"{path.name} is not in the round-2 fixes format; missing {sorted(missing)}")
        layers.append((path.name, df))

    stacked = pd.concat([df.loc[:, list(FIX_COLUMNS)] for _, df in layers], ignore_index=True)
    stacked["symbol"] = stacked["symbol"].astype(str).str.strip().str.upper()
    n_before = len(stacked)
    stacked = (stacked.drop_duplicates(subset=["symbol", "date"], keep="last")
                      .sort_values(["symbol", "date"], kind="stable").reset_index(drop=True))
    for name, df in layers:
        log(f"  layer {name}: {len(df)} fixes")
    if n_before != len(stacked):
        log(f"  {n_before - len(stacked)} (symbol, date) collisions across layers — "
            "the later layer wins")
    return stacked


def report_planned_changes(round1: pd.DataFrame, fixes: pd.DataFrame) -> pd.DataFrame:
    """Every factor-table change ``compose_actions`` would make, as a table.

    Same key resolution and same classification as ``compose_actions``, but it
    returns the diff instead of the composed frame, so ``--dry-run`` can print
    exactly what a live apply would do without touching a parquet.
    """
    keyed = round1.copy()
    keyed["symbol"] = keyed["symbol"].astype(str).str.strip().str.upper()
    lookup = keyed.set_index(["symbol", "date"])["implied_factor"]
    if lookup.index.has_duplicates:
        raise SystemExit("round-1 action list has duplicate (symbol, date) keys")

    rows: list[dict[str, object]] = []
    for _, fix in fixes.iterrows():
        sym = str(fix["symbol"]).strip().upper()
        date = pd.Timestamp(fix["date"])
        new_factor = float(fix["new_factor"])
        if not np.isfinite(new_factor) or new_factor <= 0.0:
            raise SystemExit(f"fix for ({sym}, {date:%Y-%m-%d}) has a non-positive factor")
        old_factor = float(lookup.get((sym, date), np.nan))
        if not np.isfinite(old_factor):
            kind = "ADD"
        elif new_factor == 1.0:
            kind = "REMOVE"
        else:
            kind = "REFACTOR"
        rows.append(
            {
                "kind": kind,
                "symbol": sym,
                "date": date,
                "old_factor": old_factor,
                "new_factor": new_factor,
                "action_source": fix["action_source"],
            }
        )
    return pd.DataFrame(
        rows, columns=["kind", "symbol", "date", "old_factor", "new_factor", "action_source"]
    ).sort_values(["kind", "symbol", "date"], kind="stable").reset_index(drop=True)


def dry_run(round1: pd.DataFrame, extra: list[Path] | None = None) -> None:
    """Print the planned factor-table diff. Writes nothing, reads the fix layers."""
    fixes = load_fix_layers(extra)
    diff = report_planned_changes(round1, fixes)
    log(f"DRY RUN — {FIXES.name} holds {len(fixes)} fixes over {len(round1):,} round-1 repairs")
    for kind, grp in diff.groupby("kind", sort=True):
        log(f"  {kind:<9} {len(grp):>4}")
    removals = diff[diff["kind"] == "REMOVE"]
    if len(removals):
        log("\nwithdrawals (round-1 repair deleted; factor 1.0 adjusts nothing):")
        for _, r in removals.iterrows():
            log(f"  {r['symbol']:<12} {r['date']:%Y-%m-%d}  factor {r['old_factor']:g} -> withdrawn"
                f"   [{r['action_source']}]")
    missing = removals[~np.isfinite(removals["old_factor"].to_numpy(dtype=float))]
    if len(missing):
        log(f"\nWARNING: {len(missing)} withdrawal(s) name a (symbol, date) with no round-1 "
            "repair to remove — they would be no-ops:")
        for _, r in missing.iterrows():
            log(f"  {r['symbol']} {r['date']:%Y-%m-%d}")
    n_rescaled = int((diff["kind"] != "REMOVE").sum())
    log(f"\nDRY RUN complete — {n_rescaled} factors would change, {len(removals)} would be "
        f"withdrawn. {ADJ.name} NOT written.")


def rebuild_adjusted(actions: pd.DataFrame) -> pd.DataFrame:
    import build_all_market_adjusted as A

    log("apply: loading PIT panel (read-only)")
    raw = pd.read_parquet(PIT)
    raw = raw.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    adjusted, cum_after = A.apply_adjustment(raw, actions)
    log(f"apply: {int((cum_after != 1.0).sum()):,} rows rescaled")
    atomic_parquet(adjusted, ADJ, index=False, compression="zstd")
    log(f"apply: wrote {ADJ.name} ({ADJ.stat().st_size / 1e6:.1f} MB)")

    residual = A.residual_moves(adjusted)
    atomic_csv(residual[residual.credible], RESIDUAL, index=False)
    log(f"apply: {int(residual.credible.sum()):,} credible >40% moves survive")
    return adjusted


# --------------------------------------------------------------------------- #
def _main_locked() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stage", default="all", choices=["plan", "apply", "all"])
    p.add_argument(
        "--extra-fixes",
        nargs="+",
        type=Path,
        default=[],
        metavar="CSV",
        help="additional fix layers in the same seven-column format (round-3 sub-40%%, "
             "BSE pre-2006, demerger); stacked over the official fixes CSV, later wins",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="print the factor-table changes the apply stage would make, then exit "
             "without writing anything",
    )
    args = p.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    qc = load_qc_module()
    round1 = load_round1_actions(qc)

    if args.dry_run:
        dry_run(round1, args.extra_fixes)
        return 0

    if args.stage in ("plan", "all"):
        log("plan: loading panel")
        panel = qc.load_panel()
        log(f"plan: {len(round1):,} round-1 repairs across {round1['symbol'].nunique():,} symbols")

        cal, prec, rec = cross_check(qc, panel, round1)
        fixes, refusals = plan_fixes(qc, panel, round1, cal, prec, rec)
        atomic_csv(fixes, FIXES, index=False, date_format="%Y-%m-%d")
        atomic_csv(refusals, REFUSALS, index=False, date_format="%Y-%m-%d")
        n_new = int(fixes["old_factor"].isna().sum())
        n_rm = int((fixes["new_factor"] == 1.0).sum())
        log(
            f"plan: wrote {FIXES.name} — {len(fixes)} fixes "
            f"({n_new} new, {len(fixes) - n_new - n_rm} re-factored, {n_rm} removed); "
            f"{len(refusals)} refused -> {REFUSALS.name}"
        )
        n_unex, n_sub40 = export_review_lists(prec, rec)
        log(f"plan: wrote {UNVERIFIED.name} ({n_unex}) and {SUB40.name} ({n_sub40})")
        del panel

    if args.stage in ("apply", "all"):
        fixes = load_fix_layers(args.extra_fixes)
        actions = compose_actions(round1, fixes)
        rebuild_adjusted(actions)

    return 0


def main() -> int:
    with refresh_lock(REFRESH_LOCK):
        return _main_locked()


if __name__ == "__main__":
    raise SystemExit(main())
