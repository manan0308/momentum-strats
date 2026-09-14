#!/usr/bin/env python3
"""Regression tests for causal EVENT-mode execution.

These cases deliberately use sparse or adversarial daily bars.  The ordinary
engine suite covers the happy path well; this file pins the ordering boundaries
where a daily-bar replay can otherwise spend future proceeds or liquidate using
knowledge that a symbol will stop printing.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parent.parent
if str(_BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKTEST_DIR))

from data_api import OhlcvStore  # noqa: E402
from engine import (  # noqa: E402
    EventConfig,
    EventConfigPeriod,
    normalize_signals,
    run_event_backtest,
)
from run_backtest import build_parser  # noqa: E402


def _dates(n: int) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=n), name="date")


def _frame(
    index: pd.DatetimeIndex,
    bars: list[tuple[float, float, float, float]],
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [bar[0] for bar in bars],
            "high": [bar[1] for bar in bars],
            "low": [bar[2] for bar in bars],
            "close": [bar[3] for bar in bars],
            "volume": [1_000_000.0] * len(bars),
        },
        index=index,
    )


def _flat(index: pd.DatetimeIndex, price: float = 100.0) -> pd.DataFrame:
    return _frame(index, [(price, price + 1.0, price - 1.0, price)] * len(index))


def _cfg(**overrides: object) -> EventConfig:
    values: dict[str, object] = {
        "strategy": "event_regression",
        "entry_valid_days": 1,
        "max_hold_days": 20,
        "target_r": 10.0,
        "max_stop_pct": 0.20,
        "slots": 1,
        "cost_model": "flat",
        "cost_bps": 0.0,
        "slippage_bps": 0.0,
    }
    values.update(overrides)
    return EventConfig(**values)


def test_open_gap_through_target_precedes_intraday_stop_ambiguity() -> None:
    """A resting target crossed at the open fills before a later intraday low."""
    dates = _dates(4)
    frame = _frame(
        dates,
        [
            (100.0, 101.0, 99.0, 100.0),  # signal; next-open entry is 100
            (100.0, 101.0, 99.0, 100.0),  # entry; stop 95, target 110
            (120.0, 125.0, 90.0, 100.0),  # target crossed at open, stop later in range
            (100.0, 101.0, 99.0, 100.0),
        ],
    )
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 95.0}]
    )

    result = run_event_backtest(
        OhlcvStore({"AAA": frame}),
        signals,
        _cfg(target_r=2.0, max_stop_pct=0.08),
    )

    row = result.trades.iloc[0]
    assert row["exit_reason"] == "target"
    assert np.isclose(float(row["exit_price"]), 120.0)
    assert np.isclose(float(row["net_return_pct"]), 20.0)


def test_close_exit_does_not_fund_an_entry_earlier_that_session() -> None:
    """A time-stop at today's close cannot fund another trade at today's open."""
    dates = _dates(6)
    store = OhlcvStore({"OLD": _flat(dates), "NEW": _flat(dates)})
    signals = pd.DataFrame(
        [
            {"signal_date": dates[0], "symbol": "OLD", "trigger": 100.0, "stop": 90.0},
            {"signal_date": dates[1], "symbol": "NEW", "trigger": 100.0, "stop": 90.0},
        ]
    )

    result = run_event_backtest(store, signals, _cfg(max_hold_days=2))

    assert list(result.trades["symbol"]) == ["OLD"]
    old = result.trades.iloc[0]
    assert old["exit_reason"] == "time_stop"
    assert old["exit_date"] == str(dates[2].date())
    assert int(result.config_extra["n_plans_skipped_no_slot"]) == 1


def test_suspended_time_stop_waits_for_next_executable_bar() -> None:
    """A missing deadline bar cannot liquidate at the prior stale close."""
    dates = _dates(7)
    # Entry is dates[1], nominal two-session time stop is dates[2], but AAA is
    # suspended there and returns only on dates[4]. MARKET supplies the calendar.
    aaa_dates = dates[[0, 1, 4, 5, 6]]
    aaa = _frame(
        aaa_dates,
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (110.0, 111.0, 109.0, 110.0),
            (110.0, 111.0, 109.0, 110.0),
            (110.0, 111.0, 109.0, 110.0),
        ],
    )
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 80.0}]
    )
    result = run_event_backtest(
        OhlcvStore({"AAA": aaa, "MARKET": _flat(dates, 50.0)}),
        signals,
        _cfg(max_hold_days=2, max_stale_sessions=5),
    )

    row = result.trades_detail.iloc[0]
    assert row["exit_reason"] == "time_stop"
    assert row["exit_date"] == str(dates[4].date())
    assert bool(row["exit_executed"]) is True
    assert np.isclose(float(row["raw_exit_price"]), 110.0)
    # The frozen holding remains in exposure and cannot be spent during the gap.
    assert float(result.exposure.loc[dates[2]]) > 0.0
    assert float(result.exposure.loc[dates[3]]) > 0.0


def test_symbol_tail_is_not_liquidated_before_the_global_period_end() -> None:
    """The last symbol-local quote is not a clairvoyant early liquidation date."""
    dates = _dates(6)
    # AAA stops printing after date[2], while MARKET keeps the global calendar alive.
    store = OhlcvStore({"AAA": _flat(dates[:3]), "MARKET": _flat(dates, 50.0)})
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 90.0}]
    )

    result = run_event_backtest(store, signals, _cfg(), end=dates[-1])

    row = result.trades.iloc[0]
    assert row["exit_reason"] == "period_end"
    assert row["exit_date"] == str(dates[-1].date())
    # Until the actual global end, the slot remains occupied and the stale mark is
    # explicit rather than being converted into cash on the last symbol-local bar.
    assert float(result.exposure.loc[dates[-2]]) > 0.0


def test_explicit_zero_recovery_can_represent_portfolio_ruin() -> None:
    """A causal stale write-off may lose 100%; zero NAV is a result, not an exception."""
    dates = _dates(8)
    store = OhlcvStore({"AAA": _flat(dates[:2]), "MARKET": _flat(dates, 50.0)})
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 90.0}]
    )

    result = run_event_backtest(
        store,
        signals,
        _cfg(
            fractional_shares=True,
            max_stale_sessions=1,
            stale_recovery_pct=0.0,
        ),
    )

    row = result.trades.iloc[0]
    assert row["exit_reason"] == "stale_writeoff"
    assert np.isclose(float(row["net_return_pct"]), -100.0)
    assert np.isclose(float(result.nav.iloc[-1]), 0.0)


def test_entry_validity_counts_global_sessions_not_symbol_rows() -> None:
    """Missing symbol bars consume order-validity sessions."""
    dates = _dates(6)
    sparse_dates = dates[[0, 3, 4, 5]]
    sparse = _frame(
        sparse_dates,
        [
            (99.0, 99.0, 98.0, 99.0),
            (99.0, 101.0, 98.0, 100.0),  # first later symbol bar, three sessions late
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
        ],
    )
    store = OhlcvStore({"AAA": sparse, "MARKET": _flat(dates, 50.0)})
    signals = pd.DataFrame(
        [{"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 90.0}]
    )

    result = run_event_backtest(store, signals, _cfg(entry_valid_days=1))

    assert result.trades.empty
    assert int(result.config_extra["n_candidate_plans"]) == 0


def test_external_signal_levels_must_be_finite_and_positive() -> None:
    """CSV-style input cannot bypass the invariants enforced by ``Signal``."""
    dates = _dates(4)
    signals = pd.DataFrame(
        [
            {"signal_date": dates[0], "symbol": "ZERO", "trigger": 0.0, "stop": -1.0},
            {"signal_date": dates[0], "symbol": "INF", "trigger": np.inf, "stop": 90.0},
            {"signal_date": dates[0], "symbol": "NAN", "trigger": 100.0, "stop": np.nan},
        ]
    )

    normalized = normalize_signals(signals)

    assert normalized.empty


def test_skip_reason_counters_do_not_call_symbol_cap_a_slot_shortage() -> None:
    """Admission counters are mutually exclusive and reconcile with plan count."""
    dates = _dates(7)
    store = OhlcvStore({"AAA": _flat(dates)})
    signals = pd.DataFrame(
        [
            {"signal_date": dates[0], "symbol": "AAA", "trigger": 100.0, "stop": 90.0},
            {"signal_date": dates[1], "symbol": "AAA", "trigger": 100.0, "stop": 90.0},
        ]
    )

    result = run_event_backtest(
        store,
        signals,
        _cfg(slots=5, max_positions_per_symbol=1, max_hold_days=6),
    )

    extra = result.config_extra
    assert len(result.trades) == 1
    assert int(extra["n_candidate_plans"]) == 2
    assert int(extra["n_plans_skipped_symbol_cap"]) == 1
    assert int(extra["n_plans_skipped_no_slot"]) == 0
    assert int(extra.get("n_plans_skipped_no_cash", 0)) == 0
    assert int(extra["n_candidate_plans"]) == (
        len(result.trades)
        + int(extra["n_plans_skipped_symbol_cap"])
        + int(extra["n_plans_skipped_no_slot"])
        + int(extra.get("n_plans_skipped_no_cash", 0))
    )


def test_event_schedule_keeps_position_and_entry_fold_rules_across_boundary() -> None:
    """A later fold neither liquidates nor reconfigures an already-open trade."""
    dates = _dates(8)
    store = OhlcvStore({"OLD": _flat(dates), "NEW": _flat(dates)})
    signals = pd.DataFrame(
        [
            {"signal_date": dates[2], "symbol": "OLD", "trigger": 99.0, "stop": 90.0},
            {"signal_date": dates[3], "symbol": "NEW", "trigger": 99.0, "stop": 90.0},
        ]
    )
    old_rules = _cfg(
        strategy="old_fold",
        max_hold_days=5,
        target_r=50.0,
        slots=2,
        fractional_shares=True,
    )
    new_rules = _cfg(
        strategy="new_fold",
        max_hold_days=1,
        target_r=50.0,
        slots=5,
        sizing="risk",
        risk_per_trade_pct=1.0,
        max_weight=0.20,
        fractional_shares=True,
    )

    result = run_event_backtest(
        store,
        signals,
        old_rules,
        dates[0],
        dates[-1],
        config_schedule=[
            EventConfigPeriod(dates[0], dates[2], old_rules),
            EventConfigPeriod(dates[3], dates[-1], new_rules),
        ],
    )

    trades = result.trades_detail.set_index("symbol")
    # OLD fired on fold one's final decision date, entered inside fold two, and
    # still retained fold one's five-session hold. Dispatching by entry date
    # would incorrectly apply the new fold's one-session rule.
    assert trades.at["OLD", "entry_date"] == str(dates[3].date())
    assert trades.at["OLD", "exit_date"] == str(dates[7].date())
    assert trades.at["OLD", "exit_reason"] == "time_stop"
    # NEW uses the second fold's one-session exit and risk sizing. The two open
    # positions coexist, proving the first book was not reset at the boundary.
    assert trades.at["NEW", "entry_date"] == str(dates[4].date())
    assert trades.at["NEW", "exit_date"] == str(dates[4].date())
    assert np.isclose(float(trades.at["OLD", "weight_at_entry"]), 0.5)
    assert np.isclose(float(trades.at["NEW", "weight_at_entry"]), 0.1)
    assert int(result.config_extra["event_config_schedule_periods"]) == 2


def test_close_below_sma_is_confirmed_then_filled_at_next_open() -> None:
    """A moving close exit cannot use the close that first reveals the breach."""
    dates = _dates(7)
    frame = _frame(
        dates,
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (105.0, 106.0, 104.0, 105.0),  # signal close
            (105.0, 106.0, 104.0, 105.0),  # next-open entry; above SMA3
            (95.0, 96.0, 89.0, 90.0),      # close confirms breach
            (80.0, 82.0, 79.0, 81.0),      # only now can the sell execute
        ],
    )
    result = run_event_backtest(
        OhlcvStore({"AAA": frame}),
        pd.DataFrame(
            [{"signal_date": dates[3], "symbol": "AAA", "trigger": 100.0, "stop": 70.0}]
        ),
        _cfg(
            max_hold_days=None,
            target_r=None,
            max_stop_pct=0.50,
            close_below_sma_window=3,
            close_below_sma_min_periods=3,
        ),
    )

    row = result.trades_detail.iloc[0]
    assert row["entry_date"] == str(dates[4].date())
    assert row["exit_date"] == str(dates[6].date())
    assert row["exit_reason"] == "close_below_sma"
    assert row["exit_phase"] == "open"
    assert np.isclose(float(row["exit_price"]), 80.0)
    assert result.holding_rules["target_r"] is None
    assert result.holding_rules["max_hold_days"] is None
    assert result.holding_rules["close_below_sma_window"] == 3


def test_weinstein_stage2_config_uses_literal_sma150_exit() -> None:
    """The dedicated sleeve must not retain its former target/time proxy."""
    from wf_fable_swings import EXIT_POLICY, SwingRunner, SwingWfParams

    runner = object.__new__(SwingRunner)
    runner._sleeve = "stage2"
    runner._policy = EXIT_POLICY["stage2"]
    runner._settings = SimpleNamespace(
        cost_model="flat",
        cost_bps=0.0,
        capital=1_000_000.0,
        slippage_bps=0.0,
    )
    cfg = runner._config(SwingWfParams("stage2", 63.0, 1.3, 1.0))

    assert cfg.target_r is None
    assert cfg.max_hold_days is None
    assert cfg.close_below_sma_window == 150
    assert cfg.close_below_sma_min_periods == 100
    assert EXIT_POLICY["stage2"].not_represented == ()


def test_cli_exposes_share_and_stale_price_execution_policy(tmp_path: Path) -> None:
    """Both execution modes receive explicit, user-visible realism controls."""
    parser = build_parser()
    defaults = parser.parse_args(["--out", str(tmp_path)])
    assert defaults.fractional_shares is True
    assert defaults.max_stale_sessions == 5
    assert np.isclose(defaults.stale_recovery_pct, 0.0)

    selected = parser.parse_args(
        [
            "--out",
            str(tmp_path),
            "--no-fractional-shares",
            "--max-stale-sessions",
            "3",
            "--stale-recovery-pct",
            "0.25",
        ]
    )
    assert selected.fractional_shares is False
    try:
        EventConfig(fractional_shares=selected.fractional_shares)
    except ValueError as exc:
        assert "fully back-adjusted" in str(exc)
    else:
        raise AssertionError("CLI allowed whole shares on adjusted prices")
    assert selected.max_stale_sessions == 3
    assert np.isclose(selected.stale_recovery_pct, 0.25)
