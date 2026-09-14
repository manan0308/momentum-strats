"""Corporate-action uncertainty is quarantined causally, never fabricated."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest


BACKTEST = Path(__file__).resolve().parents[1]
REPO = BACKTEST.parent
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from data_api import (  # noqa: E402
    CA_RISK_POLICY_ALL_FLAGGED,
    CorporateActionRiskUniverse,
    OhlcvStore,
    Universe,
    load_ca_risk_events,
)


def _risk_rows() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["OLD", "BROAD"],
            "entity_id": ["ENTITY_A", "ENTITY_B"],
            "date": pd.to_datetime(["2020-01-03", "2020-01-06"]),
            "quarantine_through": pd.to_datetime(["2020-01-07", "2020-01-08"]),
            "quarantine_sessions": [3, 3],
            "risk_class": ["refused_official", "pre2010_residual_large_move"],
            "enforced_by_default": [True, False],
            "evidence": ["factor mismatch", "ambiguous residual"],
            "source_ledger": ["refused.csv", "residual.csv"],
        }
    )


def _store() -> OhlcvStore:
    index = pd.bdate_range("2020-01-01", periods=7)
    close = list(range(100, 107))
    frame = pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1_000,
        },
        index=index,
    )
    return OhlcvStore(
        {"RENAMED": frame, "BROAD": frame.copy()},
        required_price_columns=("close",),
        identity_by_symbol={"RENAMED": "ENTITY_A", "BROAD": "ENTITY_B"},
    )


def test_known_policy_uses_entity_identity_and_never_erases_the_prefix() -> None:
    store = _store()
    base = Universe(store)
    gate = CorporateActionRiskUniverse(base, store, _risk_rows())

    assert gate.is_eligible("RENAMED", "2020-01-02")
    assert not gate.is_eligible("RENAMED", "2020-01-03")
    assert not gate.is_eligible("RENAMED", "2020-01-07")
    assert gate.is_eligible("RENAMED", "2020-01-08")
    # The broad residual set is a sensitivity population, not a claim that every
    # old crash was a missed split.
    assert gate.is_eligible("BROAD", "2020-01-06")
    assert list(gate.ca_risk_events["runtime_symbols"]) == ["RENAMED"]


def test_all_flagged_policy_adds_the_pre2010_sensitivity_population() -> None:
    store = _store()
    gate = CorporateActionRiskUniverse(
        Universe(store), store, _risk_rows(), CA_RISK_POLICY_ALL_FLAGGED
    )
    assert not gate.is_eligible("BROAD", "2020-01-06")
    assert gate.is_eligible("BROAD", "2020-01-03")
    assert len(gate.ca_risk_events) == 2


def test_risk_ledger_loader_fails_closed_on_inverted_intervals(tmp_path: Path) -> None:
    rows = _risk_rows().iloc[:1].copy()
    rows["quarantine_through"] = pd.Timestamp("2020-01-02")
    path = tmp_path / "risk.csv"
    rows.to_csv(path, index=False)
    with pytest.raises(ValueError, match="inverted"):
        load_ca_risk_events(path)


def test_builder_keeps_ambiguous_residuals_out_of_default_policy() -> None:
    path = (
        REPO / "data" / "94-26 backtest data" / "pipeline" / "build_ca_risk_ledger.py"
    )
    spec = importlib.util.spec_from_file_location("build_ca_risk_ledger_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    sessions = pd.bdate_range("2008-01-01", periods=300)
    event_date = sessions[5]
    broad_date = sessions[10]
    entities = pd.DataFrame(
        {
            "symbol": ["KNOWN", "BROAD"],
            "isin": ["ISIN_A", "ISIN_B"],
            "entity_id": ["ENTITY_A", "ENTITY_B"],
            "effective_from": [sessions[0], sessions[0]],
            "effective_to": [sessions[-1], sessions[-1]],
        }
    )
    refused = pd.DataFrame(
        {"symbol": ["KNOWN"], "isin": ["ISIN_A"], "date": [event_date]}
    )
    unverified = pd.DataFrame(columns=["symbol", "isin", "date"])
    residual = pd.DataFrame(
        {
            "symbol": ["KNOWN", "BROAD"],
            "date": [event_date, broad_date],
            "series": ["EQ", "EQ"],
            "credible": [True, True],
            "is_etf": [False, False],
        }
    )

    ledger = module.build_ledger(refused, unverified, residual, entities, sessions)
    known = ledger.set_index("symbol").loc["KNOWN"]
    broad = ledger.set_index("symbol").loc["BROAD"]
    assert bool(known["enforced_by_default"])
    assert not bool(broad["enforced_by_default"])
    assert known["quarantine_through"] == sessions[5 + 251]
    assert len(ledger) == 2  # explicit event de-duplicates the residual row


def test_clean_pipeline_exposes_the_broad_sensitivity_policy() -> None:
    from pipeline.run import build_arg_parser

    parser = build_arg_parser()
    defaults = parser.parse_args(["strategy.py"])
    sensitivity = parser.parse_args(
        ["strategy.py", "--ca-risk-policy", "all_flagged"]
    )
    assert defaults.ca_risk_policy == "known_only"
    assert sensitivity.ca_risk_policy == "all_flagged"


def test_pipeline_never_falls_back_to_a_mutable_unversioned_risk_ledger(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from ops_safety import DataGeneration
    from pipeline import data

    # Even if a mutable compatibility-view file happens to exist, a pinned
    # generation without the ledger must fail closed instead of mixing epochs.
    (tmp_path / "all_market_ca_risk_events.csv").write_text("symbol\nBAD\n")
    generation = DataGeneration(
        db_root=tmp_path,
        root=tmp_path / "generations" / "old",
        generation_id="old",
        files={},
        manifest_sha256="0" * 64,
        legacy=False,
    )
    monkeypatch.setattr(data, "DATA_GENERATION", generation)
    with pytest.raises(FileNotFoundError, match="not inventoried"):
        data._ca_risk_events_path()  # noqa: SLF001 - fail-closed boundary


def test_ca_risk_gate_cannot_add_event_only_dates_to_calendar() -> None:
    store = _store()
    base = Universe(store)
    events = _risk_rows().iloc[:1].copy()
    # A source ledger can contain a non-session ex-date (for example an
    # announcement date). It must not become a trading date merely because it
    # falls inside the recorded interval.
    events["date"] = pd.Timestamp("2020-01-04")  # Saturday
    events["quarantine_through"] = pd.Timestamp("2020-01-08")
    before_calendar = store.calendar()
    before_index = base.eligible_panel.index.copy()

    gate = CorporateActionRiskUniverse(base, store, events)

    pd.testing.assert_index_equal(store.calendar(), before_calendar)
    pd.testing.assert_index_equal(gate.eligible_panel.index, before_index)
    assert pd.Timestamp("2020-01-04") not in gate.eligible_panel.index
    assert not gate.is_eligible("RENAMED", "2020-01-06")


def _engine_risk_gate(store: OhlcvStore, event_date: pd.Timestamp) -> CorporateActionRiskUniverse:
    next_sessions = store.calendar()[store.calendar() > event_date]
    rows = pd.DataFrame(
        {
            "symbol": ["AAA"],
            "entity_id": ["ENTITY_A"],
            "date": [event_date],
            "quarantine_through": [next_sessions[-1]],
            "quarantine_sessions": [len(next_sessions)],
            "risk_class": ["refused_official"],
            "enforced_by_default": [True],
            "evidence": ["factor mismatch"],
            "source_ledger": ["fixture.csv"],
        }
    )
    return CorporateActionRiskUniverse(Universe(store), store, rows)


def test_event_holding_exits_next_session_after_mid_hold_risk_event() -> None:
    from engine import EventConfig, run_event_backtest

    dates = pd.bdate_range("2020-01-02", periods=15)
    prices = [100.0] * len(dates)
    frame = pd.DataFrame(
        {"open": prices, "high": prices, "low": prices, "close": prices, "volume": 1_000},
        index=dates,
    )
    store = OhlcvStore(
        {"AAA": frame}, identity_by_symbol={"AAA": "ENTITY_A"}
    )
    event_date = dates[5]
    gate = _engine_risk_gate(store, event_date)
    signals = pd.DataFrame(
        [{"symbol": "AAA", "signal_date": dates[0], "trigger": 100.0, "stop": 50.0}]
    )
    result = run_event_backtest(
        store,
        signals,
        EventConfig(target_r=None, max_hold_days=None, no_chase_pct=0.0),
        universe=gate,
    )
    trade = result.trades_detail.iloc[0]
    assert trade["exit_reason"] == "ca_risk_exit"
    assert trade["exit_date"] == str(dates[6].date())
    assert trade["exit_phase"] == "open"


def test_portfolio_holding_exits_next_session_not_next_month_end() -> None:
    from engine import PortfolioConfig, run_portfolio_backtest

    dates = pd.bdate_range("2020-01-02", "2020-03-31")
    prices = [100.0] * len(dates)
    frame = pd.DataFrame(
        {"open": prices, "high": prices, "low": prices, "close": prices, "volume": 1_000},
        index=dates,
    )
    store = OhlcvStore(
        {"AAA": frame}, identity_by_symbol={"AAA": "ENTITY_A"}
    )
    event_date = pd.Timestamp("2020-02-12")
    gate = _engine_risk_gate(store, event_date)

    result = run_portfolio_backtest(
        store,
        PortfolioConfig(rebalance="monthly", top_n=1, cost_model="flat", cost_bps=0.0,
                        slippage_bps=0.0),
        weight_fn=lambda view: (
            pd.Series({"AAA": 1.0}) if "AAA" in view.eligible else pd.Series(dtype=float)
        ),
        universe=gate,
    )
    trade = result.trades_detail.iloc[0]
    assert trade["entry_date"] == "2020-02-03"
    assert trade["exit_reason"] == "ca_risk_exit"
    assert trade["exit_date"] == "2020-02-13"
