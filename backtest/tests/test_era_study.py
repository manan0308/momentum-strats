#!/usr/bin/env python3
"""Tests for the pieces of ``wf_era_study`` that are NEW code.

    python3 tests/test_era_study.py        # plain script, prints PASS/FAIL
    python3 -m pytest tests/test_era_study.py -q

The scoring itself is imported unchanged from ``leap_cagrfirst.skipmom``,
``wf_csmom_variants`` and ``wf_rotate3``, so it is already covered by those
families' own tests. What this file pins is the four things the era study
adds: the gold blend, the pass-through picks recorder, the corporate-action
exclusion window, and the delisted-name count.

The stored ``wf_rotate3_top500`` result predates later repairs to the canonical
all-market panel. Its old fold values are preserved as an explicitly labelled
provenance fixture; they are not treated as expected returns for today's data.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "studies"))

import wf_era_study as era  # noqa: E402
from data_api import OhlcvStore  # noqa: E402

REPO = HERE.parent.parent
FAILURES: list[str] = []
_STRICT = "pytest" in sys.modules


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"PASS  {name}")
    else:
        FAILURES.append(name)
        print(f"FAIL  {name}  {detail}")
        if _STRICT:
            raise AssertionError(f"{name}: {detail}" if detail else name)


# --------------------------------------------------------------------------- #
# the gold blend
# --------------------------------------------------------------------------- #
def test_gold_blend_splits_the_book() -> None:
    picks = ["A", "B", "C", "D"]
    weights = era._gold_blend(picks, 0.4, denominator=None)
    check("gold blend sums to 1", abs(float(weights.sum()) - 1.0) < 1e-12,
          f"got {float(weights.sum())}")
    check("gold blend holds exactly 40% gold",
          abs(float(weights[era.GOLD]) - 0.4) < 1e-12)
    check("gold blend splits the rest equally",
          all(abs(float(weights[s]) - 0.15) < 1e-12 for s in picks))


def test_gold_blend_is_pure_equity_before_the_etf_exists() -> None:
    weights = era._gold_blend(["A", "B"], 0.0, denominator=None)
    check("no gold weight leaves no gold row", era.GOLD not in weights.index)
    check("no gold weight is fully invested in equity",
          abs(float(weights.sum()) - 1.0) < 1e-12)


def test_gold_blend_short_book_leaves_cash_not_concentration() -> None:
    """A pinned denominator must leave the shortfall in cash, never rescale gold."""
    weights = era._gold_blend(["A", "B"], 0.4, denominator=8)
    check("short book stays under-invested", float(weights.sum()) < 1.0)
    check("short book still holds exactly 40% gold",
          abs(float(weights[era.GOLD]) - 0.4) < 1e-12)
    check("short book weights each name at (1-w)/denominator",
          all(abs(float(weights[s]) - 0.6 / 8.0) < 1e-12 for s in ("A", "B")))


def test_empty_book_holds_nothing() -> None:
    check("no picks and no gold is an empty book",
          era._gold_blend([], 0.0, denominator=None).empty)
    gold_only = era._gold_blend([], 0.4, denominator=None)
    check("no picks with gold on holds gold alone",
          list(gold_only.index) == [era.GOLD] and abs(float(gold_only.iloc[0]) - 0.4) < 1e-12)


# --------------------------------------------------------------------------- #
# the picks recorder must not change what the engine sees
# --------------------------------------------------------------------------- #
class _View:
    def __init__(self, as_of: pd.Timestamp) -> None:
        self.as_of = as_of


def test_recorders_are_pass_through() -> None:
    stamp = pd.Timestamp("2008-10-31")
    scores = pd.Series({"A": 0.3, "B": 0.9, "C": 0.1})
    log = era.PicksLog()
    wrapped = era._record_ranks(log, lambda _v: scores, top_n=2)
    out = wrapped(_View(stamp))
    check("rank recorder returns the identical series", out.equals(scores))
    check("rank recorder logs the top n in score order",
          sorted(log.frame()["symbol"]) == ["A", "B"])

    weights = pd.Series({"X": 0.3, era.GOLD: 0.4})
    wlog = era.PicksLog()
    wrapped_w = era._record_weights(wlog, lambda _v: weights)
    out_w = wrapped_w(_View(stamp))
    check("weight recorder returns the identical series", out_w.equals(weights))
    check("weight recorder excludes gold from the equity picks",
          list(wlog.frame()["symbol"]) == ["X"])


def test_picks_log_dedupes_and_sorts() -> None:
    log = era.PicksLog()
    log.record(pd.Timestamp("2004-05-31"), ["B", "A"])
    log.record(pd.Timestamp("2004-05-31"), ["A"])
    frame = log.frame()
    check("picks log dedupes a repeated (date, symbol)", len(frame) == 2,
          f"got {len(frame)} rows")
    check("picks log sorts by date then symbol", list(frame["symbol"]) == ["A", "B"])


# --------------------------------------------------------------------------- #
# the corporate-action exclusion window
# --------------------------------------------------------------------------- #
def test_ca_exclusion_blocks_exactly_the_window(tmp_path: Path | None = None) -> None:
    tmp = Path(tmp_path) if tmp_path else Path(os.environ.get("TMPDIR", "/tmp"))
    sessions = pd.date_range("2008-01-01", periods=10, freq="B")
    eligible = pd.DataFrame(True, index=sessions, columns=["A", "B"])
    flags = pd.DataFrame({
        "symbol": ["A", "B"],
        "date": [sessions[3], sessions[8]],
        "ca_flag": [True, True],
    })
    path = tmp / "test_era_ca_flags.parquet"
    flags.to_parquet(path)

    out, stats = era.ca_exclusion_mask(eligible, 3, path=path)
    check("ca exclusion reports it applied", stats["applied"] is True)
    check("ca exclusion blocks the flag day and the two after",
          not out["A"].iloc[3] and not out["A"].iloc[4] and not out["A"].iloc[5])
    check("ca exclusion leaves the day before the flag alone", bool(out["A"].iloc[2]))
    check("ca exclusion releases the symbol after the window", bool(out["A"].iloc[6]))
    check("ca exclusion does not touch an unflagged symbol on those days",
          bool(out["B"].iloc[3]) and bool(out["B"].iloc[4]))
    check("ca exclusion truncates a window running off the end",
          not out["B"].iloc[8] and not out["B"].iloc[9])
    check("ca exclusion counts the name-days it removed",
          stats["removed_name_days"] == 5, f"got {stats['removed_name_days']}")
    path.unlink()


def test_ca_exclusion_off_is_a_no_op() -> None:
    sessions = pd.date_range("2008-01-01", periods=5, freq="B")
    eligible = pd.DataFrame(True, index=sessions, columns=["A"])
    out, stats = era.ca_exclusion_mask(eligible, 0)
    check("ca exclusion at 0 days returns the panel untouched", out.equals(eligible))
    check("ca exclusion at 0 days reports not applied", stats["applied"] is False)


# --------------------------------------------------------------------------- #
# the delisted-name count
# --------------------------------------------------------------------------- #
def _synthetic_store() -> OhlcvStore:
    alive = pd.date_range("2000-01-03", "2016-12-30", freq="B")
    dead = pd.date_range("2000-01-03", "2008-06-30", freq="B")
    frames = {}
    for symbol, index in (("ALIVE", alive), ("DEAD", dead)):
        frames[symbol] = pd.DataFrame(
            {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1e5},
            index=index,
        )
    return OhlcvStore(frames)


def test_survivorship_finds_the_name_that_stopped_printing() -> None:
    store = _synthetic_store()
    picks = pd.DataFrame({
        "date": pd.to_datetime(["2005-01-31"] * 2 + ["2006-01-31"]),
        "symbol": ["ALIVE", "DEAD", "DEAD"],
    })
    stats = era.survivorship(picks, store, pd.Timestamp("2016-12-30"), gap_days=90)
    check("survivorship counts every symbol the books held", stats["held_symbols"] == 2)
    check("survivorship counts the delisted one", stats["dead_symbols"] == 1)
    check("survivorship names the delisted one", stats["dead_names"] == ["DEAD"])
    check("survivorship counts book-months spent in dead names",
          stats["book_slot_months_in_dead_names"] == 2)
    check("survivorship reports the dead share of book-months",
          abs(stats["book_slot_months_in_dead_names_pct"] - 66.67) < 0.01)


def test_survivorship_handles_an_empty_book() -> None:
    stats = era.survivorship(pd.DataFrame(columns=["date", "symbol"]),
                             _synthetic_store(), pd.Timestamp("2016-12-30"), 90)
    check("survivorship on an empty book reports zeros",
          stats["held_symbols"] == 0 and stats["dead_symbols"] == 0)


# --------------------------------------------------------------------------- #
# the verdict must not state a floor-dependent ranking as fact
# --------------------------------------------------------------------------- #
def _verdict_fixture(alt_lowvol: float) -> tuple[dict, dict]:
    """Primary run where lowvol beats mom121; alt run where ``alt_lowvol`` decides."""
    def entry(now: float, then: float) -> dict:
        return {
            "passes": {"primary": {"cagr_pct": now, "sharpe": 1.0,
                                   "max_drawdown_pct": -50.0}},
            "validated_2017_2026": {"cagr_pct": then, "sharpe": 1.0,
                                    "max_drawdown_pct": -30.0},
        }
    primary = {
        "protocol": {"min_turnover_cr": 1.0},
        "benchmarks": {"NIFTY500_FULL": {"cagr_pct": 10.0, "sharpe": 0.5}},
        "strategies": {
            "mom121": entry(11.0, 24.0),
            "mom_lowvol": entry(14.0, 29.0),
            "rotate3": entry(22.0, 18.0),
        },
    }
    alt = {
        "protocol": {"min_turnover_cr": 0.25},
        "strategies": {
            "mom121": entry(14.4, 24.0),
            "mom_lowvol": entry(alt_lowvol, 29.0),
            "rotate3": entry(21.8, 18.0),
        },
    }
    return primary, alt


def test_verdict_flags_a_ranking_that_flips_with_the_liquidity_floor() -> None:
    import report_era_study as rep  # noqa: PLC0415

    primary, alt = _verdict_fixture(alt_lowvol=12.2)   # lowvol falls below mom121
    text = rep.verdict(primary, alt)
    check("verdict warns the order is not robust to the floor",
          "not robust to the liquidity gate" in text)
    check("verdict names the order under the looser floor",
          "12-1 momentum > mom_lowvol" in text, text[:300])
    check("verdict still credits the strategy that wins at both floors",
          "finishes first at both floors" in text)
    check("verdict refuses to rank the two momentum sleeves",
          "cannot be reliably ranked" in text)


def test_verdict_stays_quiet_when_the_ranking_survives_the_floor() -> None:
    import report_era_study as rep  # noqa: PLC0415

    primary, alt = _verdict_fixture(alt_lowvol=16.0)   # lowvol keeps second place
    text = rep.verdict(primary, alt)
    check("verdict adds no floor caveat when the order is unchanged",
          "not robust to the liquidity gate" not in text)


def test_verdict_without_an_alt_run_makes_no_floor_claim() -> None:
    import report_era_study as rep  # noqa: PLC0415

    primary, _ = _verdict_fixture(alt_lowvol=12.2)
    text = rep.verdict(primary, None)
    check("verdict with no alt run says nothing about floors",
          "floor" not in text.lower() and "liquidity gate" not in text)


# --------------------------------------------------------------------------- #
# no section may derive a claim by re-parsing its own formatted output
# --------------------------------------------------------------------------- #
def _runs_for_precision(a: float, b: float) -> tuple[dict, dict]:
    """Two strategies whose CAGRs differ below the display rounding.

    ``num()`` renders to two decimals and ``signed()`` to one, so a section that
    re-parses its own cells sees these as identical and falls back to input
    order. A section reading the raw numbers ranks them correctly.
    """
    def entry(now: float) -> dict:
        return {"passes": {"primary": {"cagr_pct": now, "sharpe": 1.0,
                                       "max_drawdown_pct": -50.0}},
                "validated_2017_2026": {"cagr_pct": 20.0, "sharpe": 1.0,
                                        "max_drawdown_pct": -30.0}}
    base = {
        "protocol": {"min_turnover_cr": 1.0},
        "universe_breadth": {"thin_years": [], "widest_book": 20,
                             "max_book_share_pct": 10.0,
                             "eligible_names_by_year": {"2001": {"median": 400}}},
        "strategies": {"mom121": entry(10.0), "mom_lowvol": entry(10.0),
                       "rotate3": entry(30.0)},
    }
    alt = {
        "protocol": {"min_turnover_cr": 0.25},
        "universe_breadth": {"thin_years": [], "widest_book": 20,
                             "max_book_share_pct": 10.0,
                             "eligible_names_by_year": {"2001": {"median": 500}}},
        "strategies": {"mom121": entry(a), "mom_lowvol": entry(b),
                       "rotate3": entry(30.0)},
    }
    return base, alt


def test_turnover_ranking_uses_raw_numbers_not_rendered_cells() -> None:
    """A rank flip too small to render must still be seen.

    The two sleeves swap places between the gates by 0.004 points — real in the
    data, invisible once ``num()`` rounds to two decimals. Code that re-parsed
    its own cells would see a tie, let the stable sort return input order for
    both gates, and conclude the ranking is floor-independent. That is the
    false-negative this pins: the verdict must say the ranking CHANGES.
    """
    import report_era_study as rep  # noqa: PLC0415

    # Both render as "12.00%": the flip is real in the data, invisible on screen.
    base, alt = _runs_for_precision(a=12.0009, b=12.0001)
    base["strategies"]["mom121"]["passes"]["primary"]["cagr_pct"] = 12.0001
    base["strategies"]["mom_lowvol"]["passes"]["primary"]["cagr_pct"] = 12.0009
    alt["strategies"]["mom121"]["passes"]["primary"]["cagr_pct"] = 12.0009
    alt["strategies"]["mom_lowvol"]["passes"]["primary"]["cagr_pct"] = 12.0001
    text = rep.turnover_section(base, alt)
    check("turnover section renders", bool(text))
    check("a sub-rounding rank flip is still reported as a change",
          "changes with the floor" in text, text[-400:])
    check("the reported alt order puts 12-1 momentum ahead of mom_lowvol",
          text.rfind("12-1 momentum") < text.rfind("mom_lowvol")
          or "12-1 momentum, top 20 > mom_lowvol" in text, text[-400:])


def test_residual_verdict_reports_the_true_worst_delta() -> None:
    """The bug 7e161b2 fixed: a delta of 0.14 must not be reported as 0.10."""
    import report_era_study as rep  # noqa: PLC0415

    def entry(now: float) -> dict:
        return {"passes": {"primary": {"cagr_pct": now, "sharpe": 1.0,
                                       "max_drawdown_pct": -50.0}},
                "validated_2017_2026": {"cagr_pct": 20.0, "sharpe": 1.0}}
    base = {"protocol": {"min_turnover_cr": 1.0},
            "strategies": {"rotate3": entry(22.4629)}}
    resid = {"residual_move_exclusion": {"threshold_pct": 40.0, "window_days": 21,
                                         "move_events": 3982, "events_in_window": 3982,
                                         "events_while_eligible": 77,
                                         "events_while_eligible_pct": 1.93},
             "strategies": {"rotate3": entry(22.6057)}}
    text = rep.ca_section(base, None, resid)
    check("residual verdict states the true worst delta (0.14, not 0.10)",
          "0.14 points" in text, text[-400:])


# --------------------------------------------------------------------------- #
# provenance of the legacy published run
# --------------------------------------------------------------------------- #
LEGACY_FIXTURE = HERE / "fixtures" / "legacy_rotate3_top500.json"


def test_legacy_rotate3_top500_fixture_has_explicit_provenance() -> None:
    """Pin the old output as a labelled artifact, not as today's replay result.

    ``all_market_adjusted.parquet`` was repaired after the stored
    ``wf_rotate3_top500`` output was produced. Replaying today's canonical panel
    against those old returns therefore tests two different data snapshots. The
    fixture preserves what the legacy file said and why it must not be promoted
    to a current expected-value test.
    """
    fixture = json.loads(LEGACY_FIXTURE.read_text())
    check("rotate3 fixture is explicitly labelled legacy",
          fixture["status"] == "legacy_pre_ca_round3")
    check("legacy fixture records its source commit",
          fixture["source_commit"] == "ae502e3")

    published = REPO / "backtest" / "outputs" / "wf_rotate3_top500" / "summary.json"
    check("legacy wf_rotate3_top500 summary exists", published.exists())
    reference = json.loads(published.read_text())
    stored_returns = {
        row["test_start"]: ret
        for row, ret in zip(reference["chosen_params_by_fold"],
                            reference["oos_fold_returns_pct"])
        if (row["keep_rank"], row["max_keep"], row["book"]) == (40, 5, 10)
    }
    check("legacy fixture matches the stored legacy fold returns",
          stored_returns == fixture["oos_return_pct_by_test_start"],
          f"stored={stored_returns}")

    expected = fixture["run_contract"]
    actual = {key: reference.get(key) for key in expected}
    check("legacy fixture pins the stored run contract", actual == expected,
          f"actual={actual}")
    check("legacy summary names the adjusted-panel input",
          Path(reference["price_source"]).name == "all_market_adjusted.parquet")
    check("today's canonical adjusted panel exists",
          (REPO / "data" / "db" / "all_market_adjusted.parquet").exists())
# --------------------------------------------------------------------------- #
def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001 — a crashing test is a failing test
            FAILURES.append(test.__name__)
            print(f"ERROR {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(FAILURES)} failure(s)" if FAILURES else "\nall tests passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
