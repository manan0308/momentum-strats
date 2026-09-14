"""Regression tests for canonical price identity, adjustment and universe rules."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from all_market_data import (  # noqa: E402
    AllMarketUniverse,
    load_all_market_store,
    load_band_membership,
    qualify_recycled_membership_symbols,
    runtime_entity_label,
    universe_valid_from,
)
from data_api import (  # noqa: E402
    CausalGlitchUniverse,
    INDEX_ASSET_PARQUET,
    OhlcvStore,
    Universe,
    UniverseSpec,
    available_indices,
    causal_scale_glitch_mask,
    find_scale_glitches,
    load_index,
    load_index_asset,
    load_ohlcv_csv,
    load_pit_membership,
    normalize_frame,
)
from data_sources import (  # noqa: E402
    PIT_MEMBERSHIP_PATCH_CSV,
    PIT_PRICE_DIR,
    all_market_identity_intervals,
    apply_official_pit_membership_patches,
    assign_all_market_entity_ids,
    entities_for_symbol_window,
    stitch_entity_history,
)
from wf_capatch import _patches_for_mode  # noqa: E402
from wf_ram15 import load_pit_price_store  # noqa: E402


def _frame(close: list[float], volume: list[float] | None = None) -> pd.DataFrame:
    index = pd.bdate_range("2020-01-01", periods=len(close))
    values = np.asarray(close, dtype=float)
    return pd.DataFrame(
        {
            "open": values,
            "high": values,
            "low": values,
            "close": values,
            "volume": np.asarray(volume if volume is not None else [1.0] * len(close)),
        },
        index=index,
    )


def test_close_only_mode_preserves_legacy_bar_without_inventing_ohlc() -> None:
    raw = pd.DataFrame(
        {"open": [0.0], "high": [0.0], "low": [0.0], "close": [12.5], "volume": [100]},
        index=[pd.Timestamp("2002-02-12")],
    )
    assert normalize_frame(raw).empty
    close_only = normalize_frame(raw, required_price_columns=("close",))
    assert float(close_only.iloc[0]["close"]) == 12.5
    assert close_only.iloc[0][["open", "high", "low"]].isna().all()


def test_impossible_ohlc_envelope_is_quarantined_not_repaired_from_prior_close() -> None:
    date = pd.Timestamp("1995-10-05")
    raw = pd.DataFrame(
        {
            # 98.8 is a prior-close placeholder outside the day's true 103..103
            # range. It must never survive as an executable open.
            "open": [98.8], "high": [103.0], "low": [103.0],
            "close": [103.0], "volume": [100.0],
        },
        index=[date],
    )
    assert normalize_frame(raw).empty
    close_only = normalize_frame(raw, required_price_columns=("close",))
    assert float(close_only.at[date, "close"]) == 103.0
    assert close_only.loc[date, ["open", "high", "low"]].isna().all()
    assert close_only.attrs["data_quality"] == {
        "impossible_ohlc_envelopes": 1,
        "quarantine_policy": "close_only_no_prior_close_open_fabrication",
        "first_quarantined_date": "1995-10-05",
        "last_quarantined_date": "1995-10-05",
        "required_price_columns": ("close",),
    }


def _write_identity_fixture(path: Path) -> None:
    pd.DataFrame(
        {
            "symbol": ["DTIL", "DPTL", "DTIL"],
            "effective_from": ["2008-01-01", "2010-07-26", "2015-01-20"],
            "effective_to": ["2009-08-12", "2014-11-11", "2026-12-31"],
            "entity_id": ["INE477B01010", "INE477B01010", "INE341R01014"],
        }
    ).to_csv(path, index=False)


def test_date_effective_identity_intervals_keep_recycled_dtil_separate(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "entities.csv"
    _write_identity_fixture(ledger)
    intervals = all_market_identity_intervals(ledger)
    rows = pd.DataFrame(
        {
            "symbol": ["DTIL", "DPTL", "DTIL"],
            "date": pd.to_datetime(["2009-08-12", "2010-07-26", "2015-01-20"]),
            "isin": [pd.NA, "INE477B01010", "INE341R01014"],
        }
    )
    assert list(assign_all_market_entity_ids(rows, intervals=intervals)) == [
        "INE477B01010", "INE477B01010", "INE341R01014",
    ]
    assert entities_for_symbol_window(
        "DTIL", "2008-01-01", "2010-12-31", path=ledger
    ) == ("INE477B01010",)
    assert set(entities_for_symbol_window("DTIL", None, None, path=ledger)) == {
        "INE477B01010", "INE341R01014",
    }


def test_all_market_loader_fails_closed_when_recycled_ticker_spans_entities(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "entities.csv"
    _write_identity_fixture(ledger)
    price_path = tmp_path / "adjusted.parquet"
    pd.DataFrame(
        {
            "symbol": ["DTIL", "DPTL", "DTIL"],
            "isin": ["INE477B01010", "INE477B01010", "INE341R01014"],
            "date": pd.to_datetime(["2009-08-12", "2010-07-26", "2015-01-20"]),
            "open": [100.0, 101.0, 50.0], "high": [101.0, 102.0, 51.0],
            "low": [99.0, 100.0, 49.0], "close": [100.5, 101.5, 50.5],
            "volume": [10.0, 11.0, 20.0],
        }
    ).to_parquet(price_path, index=False)

    old = load_all_market_store(
        ["DTIL"], "2008-01-01", "2010-12-31",
        path=price_path, identity_path=ledger,
    )
    assert old.identity_by_symbol["DTIL"] == "INE477B01010"
    assert list(old.frame("DTIL").index) == [
        pd.Timestamp("2009-08-12"), pd.Timestamp("2010-07-26")
    ]
    modern = load_all_market_store(
        ["DTIL"], "2015-01-01", "2020-01-01",
        path=price_path, identity_path=ledger,
    )
    assert modern.identity_by_symbol["DTIL"] == "INE341R01014"
    assert list(modern.frame("DTIL").index) == [pd.Timestamp("2015-01-20")]
    with pytest.raises(ValueError, match="recycled ticker DTIL"):
        load_all_market_store(
            ["DTIL"], "2008-01-01", "2020-01-01",
            path=price_path, identity_path=ledger,
        )


def test_entity_requests_load_recycled_ticker_as_two_stable_assets(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "entities.csv"
    _write_identity_fixture(ledger)
    price_path = tmp_path / "adjusted.parquet"
    pd.DataFrame(
        {
            "symbol": ["DTIL", "DPTL", "DTIL"],
            "isin": ["INE477B01010", "INE477B01010", "INE341R01014"],
            "date": pd.to_datetime(["2009-08-12", "2010-07-26", "2015-01-20"]),
            "open": [100.0, 101.0, 50.0], "high": [101.0, 102.0, 51.0],
            "low": [99.0, 100.0, 49.0], "close": [100.5, 101.5, 50.5],
            "volume": [10.0, 11.0, 20.0],
        }
    ).to_parquet(price_path, index=False)

    entities = entities_for_symbol_window("DTIL", None, None, path=ledger)
    old_key = runtime_entity_label("DTIL", "INE477B01010", entities)
    new_key = runtime_entity_label("DTIL", "INE341R01014", entities)
    store = load_all_market_store(
        None, "2008-01-01", "2020-01-01",
        path=price_path, identity_path=ledger,
        entity_requests={old_key: "INE477B01010", new_key: "INE341R01014"},
    )

    assert old_key != new_key
    assert store.identity_by_symbol == {
        old_key: "INE477B01010", new_key: "INE341R01014",
    }
    assert list(store.frame(old_key).index) == [
        pd.Timestamp("2009-08-12"), pd.Timestamp("2010-07-26")
    ]
    assert list(store.frame(new_key).index) == [pd.Timestamp("2015-01-20")]


def test_recycled_membership_keys_are_date_local_and_slice_stable(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "entities.csv"
    _write_identity_fixture(ledger)
    membership = pd.DataFrame(
        {
            "date": pd.to_datetime(["2009-08-31", "2015-01-30"]),
            "symbol": ["DTIL", "DTIL"],
            "entity_id": ["INE477B01010", "INE341R01014"],
        }
    )
    full = qualify_recycled_membership_symbols(
        membership, "2008-01-01", "2020-01-01", identity_path=ledger
    )
    modern = qualify_recycled_membership_symbols(
        membership.iloc[[1]], "2015-01-01", "2020-01-01", identity_path=ledger
    )
    assert list(full["printed_symbol"]) == ["DTIL", "DTIL"]
    assert full.iloc[0]["symbol"] != full.iloc[1]["symbol"]
    assert modern.iloc[0]["symbol"] == full.iloc[1]["symbol"]


def test_canonical_index_loader_resolves_etf_alias_without_pre_inception_fill() -> None:
    gold = load_index_asset("GOLDBEES")
    assert gold.index.min() == pd.Timestamp("2007-03-19")
    assert gold.index.max() >= pd.Timestamp("2026-08-07")
    assert gold.attrs["index_asset_name"] == "ETF_GOLDBEES"
    assert gold.attrs["canonical_price_source"] == str(INDEX_ASSET_PARQUET)
    assert (gold["close"] > 0).all()


def test_load_index_defaults_to_canonical_parquet_and_legacy_csv_is_explicit(
    tmp_path: Path,
) -> None:
    canonical = load_index("NIFTY500")
    assert canonical.attrs["index_asset_name"] == "NIFTY500"
    assert "ETF_GOLDBEES" in available_indices()

    legacy = pd.DataFrame(
        {
            "date": ["2024-01-01", "2024-01-02"],
            "open": [1.0, 2.0], "high": [1.0, 2.0], "low": [1.0, 2.0],
            "close": [1.0, 2.0], "volume": [10.0, 20.0],
        }
    )
    legacy.to_csv(tmp_path / "NIFTY500.csv", index=False)
    loaded = load_index("NIFTY500", directory=tmp_path)
    assert loaded.attrs["legacy_price_source"].endswith("NIFTY500.csv")
    assert list(loaded["close"]) == [1.0, 2.0]


def test_turnover_floor_is_trailing_median_not_mean() -> None:
    # One enormous print lifts the 63-session mean above Rs 1cr, while the true
    # median remains Rs 0.5cr. The name must stay ineligible.
    volume = [5_000_000.0] * 69 + [500_000_000.0]
    store = OhlcvStore({"SPIKY": _frame([1.0] * 70, volume)})
    gate = Universe(
        store,
        UniverseSpec(min_turnover_cr=1.0, turnover_window=63),
    )
    assert not gate.is_eligible("SPIKY", store.calendar()[-1])


def test_min_history_counts_observed_symbol_bars_not_market_sessions() -> None:
    """A sparse/new listing becomes eligible only on its Nth actual close."""
    frame = _frame([10.0, 11.0, 12.0, 13.0])
    frame.loc[frame.index[1], "close"] = float("nan")
    store = OhlcvStore({"NEW": frame}, required_price_columns=("open",))
    gate = Universe(store, UniverseSpec(min_history_days=3))
    eligible = gate.eligible_panel["NEW"]
    assert list(eligible) == [False, False, False, True]


def test_all_market_history_gate_is_applied_before_membership() -> None:
    frame = _frame([10.0, 11.0, 12.0, 13.0])
    store = OhlcvStore({"NEW": frame})
    membership = pd.DataFrame(
        {
            "date": [frame.index[0]], "symbol": ["NEW"],
            "entity_id": ["NEW"], "universe_rank": [1],
        }
    )
    gate = AllMarketUniverse(
        store, "top500", min_turnover_cr=0.0, min_history_days=3,
        membership=membership,
    )
    assert list(gate.eligible_panel["NEW"]) == [False, False, True, True]
    assert "history>=3bars" in gate.label


def test_explicit_session_index_is_invariant_to_future_symbol_set() -> None:
    sessions = pd.date_range("2000-01-03", periods=5, freq="B", name="date")
    old = _frame([10.0] * 5)
    old.index = sessions
    future = _frame([20.0, 21.0])
    future.index = pd.date_range("2026-01-01", periods=2, freq="B", name="date")
    short = OhlcvStore({"OLD": old}, session_index=sessions)
    long = OhlcvStore({"OLD": old, "FUTURE": future}, session_index=sessions)
    assert short.calendar().equals(long.calendar())
    assert short.panel("close").index.equals(long.panel("close").index)


def test_top500_2000_calendar_is_prefix_of_2026_generation_calendar() -> None:
    from all_market_data import canonical_equity_sessions

    short = canonical_equity_sessions("1995-05-31", "2000-12-31")
    long = canonical_equity_sessions("1995-05-31", "2026-07-24")
    assert short.equals(long[long <= pd.Timestamp("2000-12-31")])
    assert pd.Timestamp("1995-08-18") in short
    assert pd.Timestamp("1995-10-25") in short
    assert pd.Timestamp("2014-03-22") not in long
    assert pd.Timestamp("2015-02-28") not in long


def test_equity_session_inventory_is_bound_to_active_generation() -> None:
    from all_market_data import EQUITY_SESSIONS_PARQUET, canonical_equity_sessions
    from canonical_data import DATA_GENERATION

    frame = pd.read_parquet(EQUITY_SESSIONS_PARQUET)
    assert frame["source_adjusted_sha256"].nunique() == 1
    assert frame["source_adjusted_sha256"].iloc[0] == (
        DATA_GENERATION.files["all_market_adjusted.parquet"]["sha256"]
    )
    assert canonical_equity_sessions(None, None).equals(
        pd.DatetimeIndex(frame["date"], name="date")
    )


def test_noncausal_glitch_exclusion_fails_closed() -> None:
    store = OhlcvStore({"SPLIT": _frame([100.0, 40.0, 41.0])})
    with pytest.raises(ValueError, match="noncausal"):
        find_scale_glitches(store)
    found = find_scale_glitches(store, allow_noncausal=True)
    assert list(found["symbol"]) == ["SPLIT"]


def test_causal_glitch_filter_does_not_erase_the_pre_glitch_prefix() -> None:
    split = _frame([100.0, 101.0, 102.0, 103.0, 40.0, 41.0, 42.0])
    clean = _frame([100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0])
    store = OhlcvStore({"SPLIT": split, "CLEAN": clean})
    gate = CausalGlitchUniverse(Universe(store), store)
    glitch_date = split.index[4]

    assert gate.is_eligible("SPLIT", split.index[3])
    assert not gate.is_eligible("SPLIT", glitch_date)
    assert not gate.is_eligible("SPLIT", split.index[-1])
    assert gate.is_eligible("CLEAN", split.index[-1])
    assert gate.glitch_events.iloc[0]["quarantine_date"] == str(glitch_date.date())
    signals = pd.DataFrame(
        {
            "symbol": ["SPLIT", "SPLIT", "CLEAN"],
            "signal_date": [split.index[3], glitch_date, glitch_date],
        }
    )
    kept = gate.filter_signals(signals)
    assert list(zip(kept["symbol"], kept["signal_date"])) == [
        ("SPLIT", split.index[3]),
        ("CLEAN", glitch_date),
    ]


def test_causal_glitch_mask_is_prefix_invariant_to_a_future_jump() -> None:
    full_frame = _frame([100.0, 101.0, 102.0, 103.0, 104.0, 40.0, 41.0])
    full = OhlcvStore({"LATER_BAD": full_frame})
    cutoff = full_frame.index[4]
    prefix = OhlcvStore({"LATER_BAD": full_frame.loc[:cutoff]})

    pd.testing.assert_frame_equal(
        causal_scale_glitch_mask(full).loc[:cutoff],
        causal_scale_glitch_mask(prefix),
    )
    assert bool(causal_scale_glitch_mask(full).at[cutoff, "LATER_BAD"])
    assert not bool(causal_scale_glitch_mask(full).at[full_frame.index[5], "LATER_BAD"])


def test_pit_loader_resolves_download_symbol_and_applies_ca_once() -> None:
    alias = load_ohlcv_csv(
        ["CADILAHC"], start="2020-01-01", end="2020-02-01", directory=PIT_PRICE_DIR
    )
    assert "CADILAHC" in alias
    assert alias.identity_by_symbol["CADILAHC"] == "ZYDUSLIFE"
    assert alias.frame("CADILAHC").attrs["ca_patched"] is True

    # AXISBANK's missed 2014 5:1 split is in the verified patch table. The
    # canonical loader must divide pre-ex-date price and multiply volume once.
    raw_path = PIT_PRICE_DIR / "AXISBANK.csv"
    raw = pd.read_csv(raw_path, parse_dates=["date"]).set_index("date")
    patched = load_ohlcv_csv(
        ["AXISBANK"], start="2014-07-25", end="2014-07-28", directory=PIT_PRICE_DIR
    ).frame("AXISBANK")
    before = pd.Timestamp("2014-07-25")
    assert np.isclose(float(raw.at[before, "close"]) / float(patched.at[before, "close"]), 5.0)
    assert np.isclose(float(patched.at[before, "volume"]) / float(raw.at[before, "volume"]), 5.0)


def test_official_membership_price_loader_defaults_to_canonical_and_reports_gaps() -> None:
    membership = load_pit_membership()
    store, coverage = load_pit_price_store(
        membership.symbols, "2012-01-01", "2026-07-24"
    )
    assert coverage["source"] == "canonical_all_market_adjusted"
    assert coverage["legacy_pit_prices"] is False
    assert coverage["missing"] == 9
    assert coverage["missing_aliases"] == [
        "DUMMYABFRL", "DUMMYHDLVR", "DUMMYITC", "DUMMYRAYMD", "DUMMYRAYMN",
        "DUMMYSANOF", "DUMMYSIEMS", "DUMMYSKFIN", "DUMMYTATAM",
    ]
    # The authoritative Apr-Dec 2013 Nifty Indices snapshots add 23 genuine
    # historical aliases to the ever-member set. All 1,089 non-placeholder
    # aliases resolve on the canonical tape; only the nine DUMMY rows above do not.
    assert len(membership.symbols) == 1098
    assert len(store) == 1089


def test_generic_universe_allows_unmasked_lineage_aliases() -> None:
    frame = _frame([100.0, 101.0, 102.0])
    store = OhlcvStore(
        {"OLD": frame, "NEW": frame},
        identity_by_symbol={"OLD": "ENTITY", "NEW": "ENTITY"},
    )
    universe = Universe(store, UniverseSpec())
    assert universe.eligible_panel.loc[:, ["OLD", "NEW"]].all().all()


def test_all_market_membership_collapses_duplicate_entity_aliases_by_rank() -> None:
    frame = _frame([100.0, 101.0, 102.0])
    store = OhlcvStore(
        {"OLD": frame, "NEW": frame},
        identity_by_symbol={"OLD": "ENTITY", "NEW": "ENTITY"},
    )
    first = frame.index[0]
    membership = pd.DataFrame(
        {
            "date": [first, first],
            "symbol": ["OLD", "NEW"],
            "entity_id": ["ENTITY", "ENTITY"],
            "universe_rank": [1, 2],
        }
    )
    universe = AllMarketUniverse(
        store, "top500", min_turnover_cr=0.0, membership=membership,
    )
    assert universe.is_eligible("OLD", first)
    assert not universe.is_eligible("NEW", first)
    identities = store.identity_by_symbol
    for _, row in universe.eligible_panel.iterrows():
        live = [str(symbol) for symbol in row.index[row.to_numpy()]]
        assert len({identities[symbol] for symbol in live}) == len(live)


def test_all_market_store_stitches_ticker_history_by_entity_id() -> None:
    store = load_all_market_store(["TATASTLBSL"], "2017-01-01", "2019-01-31")
    frame = store.frame("TATASTLBSL")
    assert store.identity_by_symbol["TATASTLBSL"] == "INE824B01021"
    # TATASTLBSL began printing only in Dec-2018; earlier rows are its same-ISIN
    # BHUSANSTL history and are required for a causal long lookback at the rename.
    assert frame.index.min() < pd.Timestamp("2018-12-10")
    assert pd.Timestamp("2018-12-07") in frame.index


def test_entity_stitch_repairs_clean_scale_seam_but_preserves_real_return() -> None:
    rows = pd.DataFrame(
        {
            "symbol": ["OLD", "OLD", "NEW", "NEW"],
            "date": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06"]),
            "open": [990.0, 1000.0, 102.0, 105.0],
            "high": [990.0, 1000.0, 102.0, 105.0],
            "low": [990.0, 1000.0, 102.0, 105.0],
            "close": [990.0, 1000.0, 102.0, 105.0],
            "volume": [10.0, 10.0, 100.0, 100.0],
        }
    )
    stitched = stitch_entity_history(rows)
    # The 10:1 quotation change is removed with the clean factor 0.1, leaving
    # the genuine +2% rename-day return and preserving price*volume turnover.
    assert np.isclose(stitched.loc["2020-01-02", "close"], 100.0)
    assert np.isclose(stitched.loc["2020-01-02", "volume"], 100.0)
    assert np.isclose(stitched.loc["2020-01-03", "close"] / stitched.loc["2020-01-02", "close"] - 1, 0.02)
    assert stitched.attrs["entity_scale_events"][0]["factor"] == 0.1


def test_real_rename_scale_seam_is_continuous() -> None:
    store = load_all_market_store(["ANGELONE"], "2021-11-01", "2021-11-20")
    close = store.frame("ANGELONE")["close"]
    seam_return = float(close.loc["2021-11-11"] / close.loc["2021-11-10"] - 1.0)
    assert abs(seam_return) < 0.40

    # Full-lineage normalization happens before the requested date slice, so
    # the same old close cannot change with the backtest's end date.
    truncated = load_all_market_store(["ANGELONE"], "2021-11-01", "2021-11-10")
    assert np.isclose(
        truncated.frame("ANGELONE").loc["2021-11-10", "close"],
        close.loc["2021-11-10"],
    )


@pytest.mark.parametrize(
    ("universe", "expected"),
    [
        ("top500", "1995-05-31"),
        ("top750", "2004-07-30"),
        ("top1000", "2007-01-31"),
    ],
)
def test_universe_membership_starts_only_when_band_is_full(
    universe: str, expected: str
) -> None:
    valid = pd.Timestamp(expected)
    membership = load_band_membership(universe)
    assert universe_valid_from(universe) == valid
    assert membership["date"].min() == valid
    assert membership["band_full"].all()
    assert membership["band_usable"].all()
    assert membership.attrs["identity"] == "entity_id"


def test_legacy_capatch_cannot_double_patch_canonical_loader() -> None:
    class MustNotLoad:
        def load_patches(self):  # pragma: no cover - failure path assertion
            raise AssertionError("legacy patch table was read despite canonical patching")

    patches, canonical = _patches_for_mode(True, MustNotLoad())
    assert canonical is True
    assert patches == {}
    with pytest.raises(ValueError, match="CA-patched by default"):
        _patches_for_mode(False, MustNotLoad())


def test_official_nifty500_ad_hoc_replacement_is_applied_half_open() -> None:
    membership = load_pit_membership()
    before = membership.members_on("2026-05-11")
    effective = membership.members_on("2026-05-12")
    assert "GSPL" in before
    assert "CIEINDIA" not in before
    assert "GSPL" not in effective
    assert "CIEINDIA" in effective
    assert len(before) == 500
    assert len(effective) == 500

    gspl = membership.intervals.query("symbol == 'GSPL'").iloc[-1]
    cie = membership.intervals.query("symbol == 'CIEINDIA'").iloc[-1]
    assert gspl["exit_date"] == pd.Timestamp("2026-05-12")
    assert cie["entry_date"] == pd.Timestamp("2026-05-12")


@pytest.mark.parametrize(
    ("before_date", "effective_date", "excluded", "included"),
    [
        ("2020-07-30", "2020-07-31", "VEDL", "SBICARD"),
        ("2022-05-02", "2022-05-04", "AARTIIND", "GMRINFRA"),
    ],
)
def test_official_historical_ad_hoc_dates_override_bad_frozen_dates(
    before_date: str, effective_date: str, excluded: str, included: str
) -> None:
    membership = load_pit_membership()
    before = membership.members_on(before_date)
    effective = membership.members_on(effective_date)
    assert excluded in before and included not in before
    assert excluded not in effective and included in effective


def test_membership_patch_ledger_is_idempotent_and_authoritatively_sourced() -> None:
    frozen = pd.read_csv(
        BACKTEST.parent
        / "data/pit/pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv"
    )
    once = apply_official_pit_membership_patches(frozen)
    twice = apply_official_pit_membership_patches(once)
    pd.testing.assert_frame_equal(once, twice)
    patches = pd.read_csv(PIT_MEMBERSHIP_PATCH_CSV)
    assert patches["source_url"].str.startswith("https://www.niftyindices.com/").all()
