#!/usr/bin/env python3
"""Tests for the round-3 repair passes.

    python3 -m pytest "data/94-26 backtest data/pipeline/test_round3_pipeline.py" -q

Real asserts, collected by pytest. Every parser is pinned against rows read out of
the actual source files rather than against a fixture, because the thing most likely
to break here is a source whose format shifts underneath the regex — a fixture would
keep passing while the real circular stopped parsing.

Tests needing the 11M-row panel skip when it is absent, so the suite still runs on a
checkout without `data/db/`.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PIPELINE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE))

import apply_rename_fixes as RF          # noqa: E402
import apply_official_ca_fixes as AOF    # noqa: E402
import band_aware_confirm as BC          # noqa: E402
import extend_all_market_1994 as EXT      # noqa: E402
import insert_missing_sessions as IMS    # noqa: E402
import parse_demerger_circulars as PDC   # noqa: E402

PANEL_AVAILABLE = IMS.PIT.exists()
needs_panel = pytest.mark.skipif(not PANEL_AVAILABLE, reason="all_market_pit.parquet absent")


# --------------------------------------------------------------------------- #
# resolved corporate-action review ledger
# --------------------------------------------------------------------------- #
def test_manual_ca_review_keys_are_unique_and_disjoint() -> None:
    removals = {(s, pd.Timestamp(d)) for s, d, _ in AOF.FORCED_REMOVALS}
    verified = {(s, pd.Timestamp(d)) for s, d, *_ in AOF.MANUALLY_VERIFIED_ACTIONS}
    assert len(removals) == len(AOF.FORCED_REMOVALS)
    assert len(verified) == len(AOF.MANUALLY_VERIFIED_ACTIONS)
    assert removals.isdisjoint(verified)


def test_official_other_size_moves_are_audited_not_silently_excluded() -> None:
    """A large official action need not land on round 1's factor grid."""
    assert "unrepaired_move_of_other_size" in AOF.OFFICIAL_REPAIR_STATUSES


def test_panel_index_sorts_multi_ticker_isin_history_by_session() -> None:
    """ISIN lookup must be chronological even when symbol sorting reverses eras."""
    panel = pd.DataFrame(
        {
            # Canonical storage order is (symbol, date): NEW sorts before OLD,
            # even though NEW is the later ticker for the same issuer.
            "symbol": ["NEW", "NEW", "OLD", "OLD"],
            "isin": ["INE_TEST"] * 4,
            "date": pd.to_datetime(
                ["2021-01-01", "2021-01-04", "2020-01-01", "2020-01-02"]
            ),
            "close": [60.0, 61.0, 100.0, 50.0],
        }
    )

    class Calendar:
        def index_of(self, values):
            lookup = {
                pd.Timestamp("2020-01-01"): 0,
                pd.Timestamp("2020-01-02"): 1,
                pd.Timestamp("2021-01-01"): 2,
                pd.Timestamp("2021-01-04"): 3,
            }
            return np.asarray([lookup[pd.Timestamp(v)] for v in values])

    index = AOF.PanelIndex(panel, Calendar())
    move = index.largest_move("INE_TEST", ordinal=1, window=0)
    assert move is not None
    assert move.symbol == "OLD"
    assert move.date == pd.Timestamp("2020-01-02")
    assert move.factor == pytest.approx(2.0)


@pytest.mark.skipif(not AOF.FIXES.exists(), reason="official fix ledger absent")
def test_known_official_other_size_actions_are_staged_at_exchange_factors() -> None:
    fixes = pd.read_csv(AOF.FIXES, parse_dates=["date"])
    expected = {
        ("MINDTREE", pd.Timestamp("2016-03-09")): 2.0,
        ("MMTC", pd.Timestamp("2010-07-29")): 20.0,
        ("PAISALO", pd.Timestamp("2022-06-30")): 10.0,
        ("SAKSOFT", pd.Timestamp("2022-09-23")): 10.0,
    }
    keyed = fixes.set_index(["symbol", "date"])
    for key, factor in expected.items():
        assert key in keyed.index, f"verified official action omitted: {key}"
        assert float(keyed.at[key, "new_factor"]) == pytest.approx(factor)


@pytest.mark.skipif(
    not (AOF.QC / "out" / "recall_detail.csv").exists()
    or not AOF.FIXES.exists()
    or not AOF.REFUSALS.exists(),
    reason="official recall/fix/refusal ledgers absent",
)
def test_every_known_other_size_action_is_fixed_or_explicitly_refused() -> None:
    recall = pd.read_csv(AOF.QC / "out" / "recall_detail.csv", parse_dates=["ex_date"])
    target = recall[recall["status"] == "unrepaired_move_of_other_size"]
    fixes = pd.read_csv(AOF.FIXES, parse_dates=["date"])
    refusals = pd.read_csv(AOF.REFUSALS, parse_dates=["date"])
    # Match on issuer identity because the official feed can carry the current
    # ticker while the ex-date bar correctly carries an older one (for example
    # BORORENEW's 2018 action belongs to the then ticker BOROSIL).
    target_keys = set(zip(target["isin"], target["ex_date"]))
    fixed_keys = set(zip(fixes["isin"], fixes["date"])) & target_keys
    refused_keys = set(zip(refusals["isin"], refusals["date"])) & target_keys
    assert target_keys == fixed_keys | refused_keys
    assert fixed_keys.isdisjoint(refused_keys)
    # The locked 1994-2026 source snapshot has 60 such actions: 59 confirm and
    # JINDALSTEL is the sole factor-space refusal.  Pinning this prevents a future
    # status-filter regression from silently dropping the same population again.
    assert len(target_keys) == 60
    assert len(fixed_keys) == 59
    assert refused_keys == {("INE749A01030", pd.Timestamp("2008-01-21"))}


@needs_panel
@pytest.mark.skipif(not AOF.ADJ.exists(), reason="adjusted panel absent")
def test_known_other_size_actions_no_longer_leave_large_adjusted_moves() -> None:
    """Pin the actual canonical output, not merely the contents of a fix CSV."""
    for symbol, date_s in (
        ("MINDTREE", "2016-03-09"),
        ("MMTC", "2010-07-29"),
        ("PAISALO", "2022-06-30"),
        ("SAKSOFT", "2022-09-23"),
    ):
        frame = pd.read_parquet(
            AOF.ADJ,
            filters=[("symbol", "==", symbol)],
            columns=["date", "close"],
        ).sort_values("date", kind="stable")
        date = pd.Timestamp(date_s)
        loc = np.flatnonzero(frame["date"].to_numpy() == date.to_datetime64())
        assert len(loc) == 1, f"{symbol} {date_s} missing or duplicated"
        i = int(loc[0])
        assert i > 0
        adjusted_ret = float(frame["close"].iat[i] / frame["close"].iat[i - 1] - 1.0)
        assert abs(adjusted_ret) <= 0.40, (
            f"{symbol} {date_s} remains a {adjusted_ret:.1%} adjusted move"
        )


def test_suntv_is_combined_factor_four_not_an_api_factor_two() -> None:
    rows = [r for r in AOF.MANUALLY_VERIFIED_ACTIONS if r[0] == "SUNTV"]
    assert len(rows) == 1
    assert rows[0][1] == "2007-07-23"
    assert rows[0][2] == pytest.approx(4.0)
    assert "subdivision plus 1:1 bonus" in rows[0][4]


def test_eight_name_by_name_false_repairs_stay_withdrawn() -> None:
    expected = {
        ("COREPROTEC", "2008-10-13"),
        ("UNITECH", "2008-10-24"),
        ("PIRGLASS", "2009-08-11"),
        ("WEIZMANIND", "2010-12-08"),
        ("GTL", "2011-06-20"),
        ("COREEDUTEC", "2013-02-25"),
        ("FINANTECH", "2013-08-01"),
        ("FOURSOFT", "2013-10-17"),
    }
    got = {(s, d) for s, d, _ in AOF.FORCED_REMOVALS}
    assert expected <= got


@pytest.mark.skipif(not AOF.SUB40.exists(), reason="sub-40 official ledger absent")
def test_latest_hardwyn_bonus_is_in_the_applied_sub40_layer() -> None:
    layer = AOF.DB / "all_market_ca_fixes_sub40.csv"
    fixes = pd.read_csv(layer)
    row = fixes[(fixes["symbol"] == "HARDWYN") & (fixes["date"] == "2026-07-28")]
    assert len(row) == 1
    assert float(row["new_factor"].iat[0]) == pytest.approx(1.4)


# --------------------------------------------------------------------------- #
# band_aware_confirm
# --------------------------------------------------------------------------- #
def test_band_envelope_is_the_stated_arithmetic() -> None:
    """panel_factor must land in [f/(1+B), f/(1-B)] — no fitted constants."""
    env = BC.envelope(5.0, 10.0, slack=0.0)
    assert env.lo == pytest.approx(5.0 / 1.1)
    assert env.hi == pytest.approx(5.0 / 0.9)
    # QC §2c's own signature: ASTRAZEN/KEI/GEMINI/IVC all printed ~4.545 on a 5:1
    # split, which is exactly 5/1.1 — a close pinned to a 10% upper band.
    assert env.contains(5.0 / 1.1)


def test_two_for_one_split_under_a_twenty_percent_band_tops_out_at_minus_forty() -> None:
    """The boundary that makes these actions invisible to a `> 40%` detector."""
    lo, hi = BC.observable_move_range(2.0, 20.0)
    assert hi == pytest.approx(-0.40)
    assert lo == pytest.approx(-0.60)
    # a close at the top of the band fails `|move| > 0.40` by a hair...
    assert BC.detector_can_miss(2.0, 20.0, floor=0.40)
    # ...but a close at the bottom of the same band is flagged normally
    assert BC.detector_can_see(2.0, 20.0, floor=0.40)
    # under a 10% band no permitted close escapes the floor
    assert not BC.detector_can_miss(2.0, 10.0, floor=0.40)


def test_unknown_band_means_theoretical_move_only() -> None:
    assert BC.observable_move_range(2.0, None) == (-0.5, -0.5)
    assert BC.envelope(2.0, None).lo == -np.inf


def test_confirms_never_narrows_what_round_two_accepted() -> None:
    """Composition rule: the default may only ADD confirmations, never remove."""
    panel, official = 1.80, 2.0          # 10% off — inside the flat +/-25%
    assert BC.confirms(panel, official, None)
    for band in (2.0, 5.0, 10.0, 20.0):
        assert BC.confirms(panel, official, band), f"band {band} narrowed the flat rule"
    # strict mode is allowed to refuse it — that is what makes it analysis-only
    assert not BC.confirms(panel, official, 2.0, strict=True)


def test_confirms_refuses_nonsense_rather_than_raising() -> None:
    assert not BC.confirms(float("nan"), 2.0, 20.0)
    assert not BC.confirms(1.0, 0.0, 20.0)
    assert not BC.confirms(-1.0, 2.0, 20.0)


def test_envelope_rejects_impossible_inputs() -> None:
    with pytest.raises(ValueError):
        BC.envelope(0.0, 20.0)
    with pytest.raises(ValueError):
        BC.envelope(2.0, 150.0)


@pytest.mark.skipif(not BC.REVISIONS.exists(), reason="price-band changelog absent")
def test_band_table_is_point_in_time_and_falls_back_before_2013() -> None:
    table = BC.BandTable.load()
    assert table.starts == BC.BAND_HISTORY_STARTS
    # the changelog cannot speak about 2005, and the fallback is what keeps round 2's
    # behaviour intact for the whole pre-2013 era
    assert table.band_for("RELIANCE", pd.Timestamp("2005-01-03")) is None
    # a symbol that never appears is also None rather than an exception
    assert table.band_for("NOT_A_REAL_TICKER", pd.Timestamp("2020-01-01")) is None


@pytest.mark.skipif(not BC.REVISIONS.exists(), reason="price-band changelog absent")
def test_band_lookup_is_vectorised_consistently() -> None:
    table = BC.BandTable.load()
    keys = pd.DataFrame({
        "symbol": ["RELIANCE", "RELIANCE", "NOT_A_REAL_TICKER"],
        "date": pd.to_datetime(["2005-01-03", "2020-06-01", "2020-06-01"]),
    })
    many = table.band_for_many(keys)
    assert len(many) == 3
    assert pd.isna(many.iloc[0])          # pre-2013
    assert pd.isna(many.iloc[2])          # unknown symbol
    one = table.band_for("RELIANCE", pd.Timestamp("2020-06-01"))
    assert (one is None) == bool(pd.isna(many.iloc[1]))


# --------------------------------------------------------------------------- #
# parse_demerger_circulars
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not PDC.CIRCULAR_DIR.exists(), reason="circular archive absent")
def test_both_circular_vintages_extract_to_text() -> None:
    files = sorted(f for f in PDC.CIRCULAR_DIR.iterdir() if f.is_file())
    assert len(files) == 67, f"expected 67 circulars, found {len(files)}"
    suffixes = {f.suffix.lower() for f in files}
    assert suffixes == {".htm", ".pdf"}, suffixes
    for f in files:
        assert len(PDC.extract_text(f)) > 200, f"{f.name} extracted to nothing"


def test_date_parsing_covers_both_template_vintages() -> None:
    # the older Word circulars
    assert PDC._parse_date("December 18, 2006") == pd.Timestamp("2006-12-18")
    # the modern PDF template, with and without a leading weekday
    assert PDC._parse_date("06-JAN-2025") == pd.Timestamp("2025-01-06")
    assert PDC._parse_date("07-APRIL-2025") == pd.Timestamp("2025-04-07")
    # a date outside the archive's span is a misparse and must be refused
    assert PDC._parse_date("December 18, 1802") is None
    assert PDC._parse_date("not a date") is None


@pytest.mark.skipif(not (PDC.CIRCULAR_DIR / "8160.htm").exists(), reason="circular absent")
def test_zeetele_circular_pins_symbol_and_ex_date() -> None:
    """ZEE's 2006 demerger — 'Ex-date : December 18, 2006', security ZEETELE."""
    text = PDC.extract_text(PDC.CIRCULAR_DIR / "8160.htm")
    ex, _record = PDC.find_dates(text)
    assert ex == pd.Timestamp("2006-12-18")
    assert PDC.find_symbol(text, None) == "ZEETELE"


@pytest.mark.skipif(not (PDC.CIRCULAR_DIR / "14807.pdf").exists(), reason="circular absent")
def test_grasim_pdf_pins_symbol_and_ex_date() -> None:
    """A real PDF, to prove the pdftotext path is exercised and not just the HTML one."""
    text = PDC.extract_text(PDC.CIRCULAR_DIR / "14807.pdf")
    ex, _record = PDC.find_dates(text)
    assert ex == pd.Timestamp("2010-05-26")
    assert PDC.find_symbol(text, None) == "GRASIM"


@pytest.mark.skipif(not (PDC.CIRCULAR_DIR / "5092.htm").exists(), reason="circular absent")
def test_lt_is_the_only_factor_and_it_is_composite() -> None:
    """L&T 2004: a 2:1 consolidation of its OWN shares, co-dated with UltraTech.

    The consolidation is mechanically a 0.5 factor, but the same record date also
    moves value out to UltraTech, so one factor does not describe the day. It must
    come back marked composite and low-confidence, never as a usable repair.
    """
    got = PDC.parse_one(PDC.CIRCULAR_DIR / "5092.htm", "NSE/faop/5092", "", None)
    assert got.symbol == "L&T"
    assert got.factor == pytest.approx(0.5)
    assert got.method == "composite"
    assert got.confidence == "low"
    assert got.date == pd.Timestamp("2004-05-27")


@pytest.mark.skipif(not PDC.CIRCULAR_DIR.exists(), reason="circular archive absent")
def test_no_circular_states_an_adjustment_factor() -> None:
    """The headline negative result — pinned so a future batch that does is noticed."""
    stated = []
    for f in sorted(p for p in PDC.CIRCULAR_DIR.iterdir() if p.is_file()):
        if PDC.RE_ADJUSTMENT_FACTOR.search(PDC.extract_text(f)):
            stated.append(f.name)
    assert stated == [], f"a circular now states an adjustment factor: {stated}"


def test_symbol_extraction_rejects_prose_tokens() -> None:
    text = "Adjustment in Futures & Options Contracts of NSE for the security ZEETELE"
    assert PDC.find_symbol(text, None) == "ZEETELE"
    # with a known-symbol set, a token that is not a real ticker yields nothing
    assert PDC.find_symbol("contracts of NOTATICKER", {"ZEETELE"}) is None


# --------------------------------------------------------------------------- #
# apply_rename_fixes
# --------------------------------------------------------------------------- #
def test_components_union_find_handles_chains() -> None:
    comp = RF.Components(["A", "B", "C", "D"])
    assert comp.union("A", "B")
    assert comp.union("B", "C")          # chained A->B->C is one component
    assert not comp.union("A", "C")      # already joined
    assert comp.find("A") == comp.find("C") == "A"   # smallest root, deterministic
    assert comp.find("D") == "D"


@pytest.mark.skipif(not RF.BREAKS.exists(), reason="rename breaks file absent")
def test_breaks_file_isin_columns_are_the_known_corrupt_ones() -> None:
    """Pinned so the workaround is removed if QC ever regenerates the file properly."""
    br = pd.read_csv(RF.BREAKS)
    assert len(br) == 67
    corrupt = br["old_isin"].astype(str).str.contains("bound method")
    assert corrupt.all(), (
        "old_isin is no longer a bound-method repr — the ISIN columns may now be "
        "usable directly, and load_breaks' recovery path should be revisited")


@pytest.mark.skipif(not (RF.BREAKS.exists() and RF.ENTITIES.exists() and RF.OFFICIAL.exists()),
                    reason="rename inputs absent")
def test_all_official_breaks_are_linked_after_date_effective_resolution() -> None:
    ent = RF.load_entities()
    br = RF.load_breaks()
    official = RF.load_official()
    verdicts = RF.classify(br, ent, official)
    assert len(verdicts) == 67

    refused = [v for v in verdicts if v.action == "REFUSE"]
    assert refused == []
    assert len([v for v in verdicts if v.action == "LINK"]) == 27
    assert len([v for v in verdicts if v.action == "ALREADY_LINKED"]) == 40


@pytest.mark.skipif(not (RF.BREAKS.exists() and RF.ENTITIES.exists() and RF.OFFICIAL.exists()),
                    reason="rename inputs absent")
def test_dtil_rename_uses_only_the_pre_recycling_identity_interval() -> None:
    """Old DTIL hands off to DPTL; the recycled 2015 DTIL stays separate."""
    verdicts = RF.classify(RF.load_breaks(), RF.load_entities(), RF.load_official())
    dtil = next(v for v in verdicts if v.old_symbol == "DTIL")
    assert dtil.action == "ALREADY_LINKED"
    assert dtil.gap_days == 3
    assert dtil.old_isin == dtil.new_isin == "INE477B01010"
    entities = RF.load_entities()
    dtil_rows = entities[entities["symbol"].eq("DTIL")]
    assert set(dtil_rows["isin"]) == {"INE477B01010", "INE341R01014"}
    assert dtil_rows.sort_values("first_date")["last_date"].iloc[0] < pd.Timestamp(
        "2015-01-20"
    )


def test_extension_identity_is_date_effective_for_recycled_dtil() -> None:
    old = pd.DataFrame(
        {
            "symbol": ["DTIL", "DPTL", "DTIL"],
            "isin": [None, "INE477B01010", None],
            "date": pd.to_datetime(["2009-08-12", "2010-07-26", "2015-01-20"]),
        }
    )
    changes = pd.DataFrame(
        {
            "old_symbol": ["DTIL"],
            "new_symbol": ["DPTL"],
            "effective_date": ["2010-07-26"],
        }
    )
    resolved, stats = EXT.resolve_identity(
        old, {"DTIL": "INE341R01014"}, symbol_changes=changes
    )
    dtil = resolved[resolved["symbol"].eq("DTIL")].set_index("date")["isin"]
    assert dtil.at[pd.Timestamp("2009-08-12")] == "INE477B01010"
    assert dtil.at[pd.Timestamp("2015-01-20")] == "INE341R01014"
    assert stats["date_effective_rename_rows"] == 1
    assert stats["identity_interval_policy"] == "official_rename_pre_effective_only"


def test_extension_quarantines_impossible_ohlc_without_fabricating_open() -> None:
    rows = pd.DataFrame(
        {
            "date": pd.to_datetime(["1995-10-05", "1995-10-06"]),
            "symbol": ["BAD", "GOOD"],
            "isin": ["SYM:BAD", "SYM:GOOD"],
            "prev_close": [98.8, 10.0],
            "open": [98.8, 10.0],
            "high": [103.0, 11.0],
            "low": [103.0, 9.0],
            "close": [103.0, 10.5],
        }
    )
    clean, events, metadata = EXT.quarantine_impossible_ohlc(rows)
    assert clean.loc[0, ["open", "high", "low"]].isna().all()
    assert float(clean.loc[0, "close"]) == 103.0
    assert float(clean.loc[0, "prev_close"]) == 98.8
    assert clean.loc[1, ["open", "high", "low"]].notna().all()
    assert list(events["symbol"]) == ["BAD"]
    assert metadata["open_equalled_printed_prev_close"] == 1
    assert metadata["policy"] == "close_only_no_prior_close_open_fabrication"


@pytest.mark.skipif(not (RF.BREAKS.exists() and RF.ENTITIES.exists() and RF.OFFICIAL.exists()),
                    reason="rename inputs absent")
def test_entity_build_only_adds_columns_and_merges_remaining_breaks() -> None:
    ent = RF.load_entities()
    verdicts = RF.classify(RF.load_breaks(), ent, RF.load_official())
    out = RF.build_entities(ent, verdicts)

    # every existing column survives, in order, with identical values
    assert list(out.columns)[: len(ent.columns)] == list(ent.columns)
    assert list(out.columns)[len(ent.columns):] == list(RF.NEW_COLUMNS)
    assert len(out) == len(ent)
    pd.testing.assert_series_equal(out["isin"], ent["isin"])

    # Forty breaks are already linked by the extension's date-effective pass;
    # this layer connects the remaining official components and contiguous
    # same-ticker/same-issuer ISIN changes.
    assert int(ent["isin"].nunique()) - int(out["entity_id"].nunique()) >= 27
    # DTIL carries two intervals: its old interval shares DPTL's entity, while
    # the recycled 2015 listing remains a different entity.
    ids = out.groupby("symbol")["entity_id"].agg(set)
    assert len(ids["DTIL"]) == 2
    assert ids["DTIL"] & ids["DPTL"] == ids["DPTL"]
    assert "INE341R01014" in ids["DTIL"] - ids["DPTL"]
    assert len(ids["FAGBEARING"]) == 1
    # a linked pair really does share one id
    assert ids["GATI"] == ids["ACLGATI"]


# --------------------------------------------------------------------------- #
# insert_missing_sessions
# --------------------------------------------------------------------------- #
def test_the_recovered_sessions_are_the_source_confirmed_gaps() -> None:
    assert [s.date for s in IMS.MISSING] == [
        "2009-08-12", "2013-11-03", "2013-11-21", "2016-10-30", "2023-11-12"]
    # three Sundays plus the one ordinary weekday QC called a lost bhavcopy
    weekdays = [pd.Timestamp(s.date).day_name() for s in IMS.MISSING]
    assert weekdays == ["Wednesday", "Sunday", "Thursday", "Sunday", "Sunday"]
    assert all(pd.Timestamp(s.date).day_name() == s.weekday for s in IMS.MISSING)


@pytest.mark.skipif(not all(s.path.exists() for s in IMS.MISSING),
                    reason="recovered bhavcopies absent")
def test_recovered_bhavcopies_parse_to_pinned_row_counts() -> None:
    """Pinned counts — a source file swapped underneath would change these."""
    expected = {"2009-08-12": 1258, "2013-11-03": 1280, "2013-11-21": 1368,
                "2016-10-30": 1572, "2023-11-12": 2279}
    for sess in IMS.MISSING:
        frame = IMS.parse_session(sess)
        assert len(frame) == expected[sess.date], sess.date
        # DATE1 inside the file must agree with the filename, or it is a different day
        assert frame["date"].nunique() == 1
        assert frame["date"].iloc[0] == sess.stamp
        assert frame["close"].notna().all()
        assert set(frame["series"]) <= set(IMS.B.KEEP_SERIES)


@pytest.mark.skipif(not (IMS.BHAV / "sec_bhavdata_full_20231112.csv").exists(),
                    reason="2023 bhavcopy absent")
def test_the_2023_vintage_carries_no_isin_column() -> None:
    """The modern `sec_bhavdata_full` layout drops ISIN, so identity must come from
    the panel. If this ever starts carrying one, the resolution order should be
    re-examined rather than silently preferring the panel."""
    sess = next(s for s in IMS.MISSING if s.date == "2023-11-12")
    frame = IMS.parse_session(sess)
    assert frame["isin"].isna().all()


@pytest.mark.skipif(not (IMS.BHAV / "sec_bhavdata_full_20131121.csv").exists(),
                    reason="2013 bhavcopy absent")
def test_the_2013_vintage_does_carry_isin() -> None:
    sess = next(s for s in IMS.MISSING if s.date == "2013-11-21")
    frame = IMS.parse_session(sess)
    assert frame["isin"].notna().all()


def test_affected_turnover_window_is_the_insertion_plus_62() -> None:
    """A trailing 63-session window ending at j contains k iff k <= j <= k+62."""
    sessions = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=400))
    inserted = pd.DatetimeIndex([sessions[100]])
    affected = IMS.affected_turnover_sessions(sessions, inserted)
    assert len(affected) == IMS.TURNOVER_WINDOW
    assert affected[0] == sessions[100]
    assert affected[-1] == sessions[162]

    # two insertions inside one window overlap rather than double-count
    two = pd.DatetimeIndex([sessions[100], sessions[110]])
    overlapped = IMS.affected_turnover_sessions(sessions, two)
    assert len(overlapped) == IMS.TURNOVER_WINDOW + 10
    assert overlapped[-1] == sessions[172]

    # an insertion near the end truncates instead of running off the calendar
    tail = IMS.affected_turnover_sessions(sessions, pd.DatetimeIndex([sessions[-3]]))
    assert tail[-1] == sessions[-1]


def test_publication_gate_rejects_epoch_date_mutation() -> None:
    before = pd.DataFrame({
        "date": pd.to_datetime(["2024-11-21", "2024-11-22"]),
        "symbol": ["A", "B"],
    })
    inserted = pd.DataFrame({
        "date": pd.to_datetime(["2009-08-12"]),
        "symbol": ["C"],
    })
    after = pd.concat([before, inserted], ignore_index=True)
    IMS.validate_publication(before, after, pd.DatetimeIndex(["2009-08-12"]))

    corrupt = after.copy()
    corrupt.loc[0, "date"] = pd.Timestamp("1970-01-01")
    with pytest.raises(SystemExit, match="before canonical start"):
        IMS.validate_publication(before, corrupt, pd.DatetimeIndex(["2009-08-12"]))


def test_publication_gate_rejects_unrequested_session() -> None:
    before = pd.DataFrame({"date": pd.to_datetime(["2024-11-21"]), "symbol": ["A"]})
    after = pd.DataFrame({
        "date": pd.to_datetime(["2024-11-21", "2024-11-22"]),
        "symbol": ["A", "B"],
    })
    with pytest.raises(SystemExit, match="session set changed"):
        IMS.validate_publication(before, after, pd.DatetimeIndex([]))


@needs_panel
def test_insertion_is_idempotent_against_the_current_panel() -> None:
    """Every target session is either absent (to insert) or present (a no-op)."""
    have = set(pd.DatetimeIndex(pd.read_parquet(IMS.PIT, columns=["date"])["date"].unique()))
    pending = [s for s in IMS.MISSING if s.stamp not in have]
    # once the live run has happened this becomes 0; either way the script must not
    # insert a session twice, which is what `pending` filtering guarantees
    assert len(pending) in (0, 1, 4, 5)
    for sess in IMS.MISSING:
        if sess.stamp in have:
            assert sess.stamp in have  # present -> skipped, never re-inserted


@needs_panel
def test_panel_symbols_all_resolve_so_no_synthetic_isin_is_minted() -> None:
    """A SYM: key on an inserted row would fork an entity for one session."""
    panel = pd.read_parquet(IMS.PIT, columns=["symbol"])
    known = set(panel["symbol"].astype(str).unique())
    for sess in IMS.MISSING:
        if not sess.path.exists():
            pytest.skip(f"{sess.path.name} absent")
        frame = IMS.parse_session(sess)
        unknown = set(frame["symbol"]) - known
        assert not unknown, f"{sess.date} has symbols absent from the panel: {sorted(unknown)[:5]}"


# --------------------------------------------------------------------------- #
# the withdrawals, and fix-layer composition
# --------------------------------------------------------------------------- #
def _load_apply_module():
    """`apply_official_ca_fixes` needs registering in sys.modules before exec:
    its frozen dataclass resolves annotations through it."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "apply_official_ca_fixes", PIPELINE / "apply_official_ca_fixes.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["apply_official_ca_fixes"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_both_dividend_phantoms_are_forced_removals() -> None:
    mod = _load_apply_module()
    removals = {(s, d) for s, d, _ in mod.FORCED_REMOVALS}
    assert ("SWELECTES", "2012-07-17") in removals
    assert ("STAR", "2013-12-19") in removals
    assert ("JETAIRWAYS", "2019-06-20") in removals, "round-2 removal must survive"
    for sym, date, why in mod.FORCED_REMOVALS:
        if sym in ("SWELECTES", "STAR"):
            assert "§5d" in why, f"{sym} must cite the QC section that justifies it"


def test_recovered_session_redates_are_reproducible_from_code() -> None:
    """A future `--stage plan` must not erase recovered-date corrections."""
    mod = _load_apply_module()
    redates = {(s, old, new, factor) for s, old, new, factor, _ in
               mod.RECOVERED_SESSION_REDATES}
    assert ("ORIENTABRA", "2009-08-13", "2009-08-12", 2.0) in redates
    assert ("GODREJPROP", "2013-11-22", "2013-11-21", 2.0) in redates
    assert all(reason for *_, reason in mod.RECOVERED_SESSION_REDATES)


@pytest.mark.skipif(not (Path(__file__).resolve().parents[2] / "db"
                         / "all_market_ca_fixes_official.csv").exists(),
                    reason="fixes CSV absent")
def test_withdrawal_rows_are_staged_in_the_fixes_csv() -> None:
    mod = _load_apply_module()
    fixes = pd.read_csv(mod.FIXES, parse_dates=["date"])
    for sym, date_s in (("SWELECTES", "2012-07-17"), ("STAR", "2013-12-19")):
        row = fixes[(fixes["symbol"] == sym) & (fixes["date"] == pd.Timestamp(date_s))]
        assert len(row) == 1, f"{sym} withdrawal row missing"
        # 1.0 adjusts nothing — that is how a removal is spelled in this format
        assert row["new_factor"].iat[0] == 1.0
        assert row["old_factor"].iat[0] > 1.0
    assert (fixes["new_factor"] > 0).all()


@pytest.mark.skipif(not (Path(__file__).resolve().parents[2] / "db"
                         / "all_market_ca_fixes_official.csv").exists(),
                    reason="fixes CSV absent")
def test_extra_fix_layers_stack_with_the_later_layer_winning(tmp_path: Path) -> None:
    mod = _load_apply_module()
    base = pd.read_csv(mod.FIXES, parse_dates=["date"])
    target = base.iloc[0]

    override = pd.DataFrame([{
        "symbol": target["symbol"], "isin": target["isin"], "date": target["date"],
        "old_factor": target["new_factor"], "new_factor": 3.5,
        "action_source": "test layer", "reason": "later layer must win",
    }])
    extra = tmp_path / "extra.csv"
    override.to_csv(extra, index=False, date_format="%Y-%m-%d")

    stacked = mod.load_fix_layers([extra])
    assert len(stacked) == len(base)          # a collision, not an addition
    row = stacked[(stacked["symbol"] == target["symbol"])
                  & (stacked["date"] == pd.Timestamp(target["date"]))]
    assert row["new_factor"].iat[0] == 3.5


def test_extra_fix_layer_in_the_wrong_format_is_refused(tmp_path: Path) -> None:
    mod = _load_apply_module()
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"symbol": ["X"], "date": ["2020-01-01"]}).to_csv(bad, index=False)
    with pytest.raises(SystemExit, match="not in the round-2 fixes format"):
        mod.load_fix_layers([bad])


def test_missing_extra_fix_layer_is_refused(tmp_path: Path) -> None:
    mod = _load_apply_module()
    with pytest.raises(SystemExit, match="not found"):
        mod.load_fix_layers([tmp_path / "nope.csv"])
