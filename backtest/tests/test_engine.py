#!/usr/bin/env python3
"""Tests for the unified backtest engine.

Runnable either way::

    python3 tests/test_engine.py
    pytest tests/test_engine.py

The synthetic tests pin execution semantics (no lookahead, cost accounting,
stop-first ambiguity). The last two run the shipped demo strategies on the real
repo data and check the output contract the visualiser depends on.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parent.parent
if str(_BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKTEST_DIR))

import run_backtest  # noqa: E402
from costs import FlatBpsCosts, GrowwDeliveryCosts  # noqa: E402
from builtin_strategies import (  # noqa: E402
    DONCHIAN,
    build_donchian_signals,
    donchian_signal_fn,
    momentum_rank_fn,
)
from data_api import GLITCH_COLUMNS, OhlcvStore, find_scale_glitches, load_ohlcv  # noqa: E402
from all_market_data import load_all_market_store  # noqa: E402
from engine import (  # noqa: E402
    EQUITY_COLUMNS,
    SUMMARY_KEYS,
    TRADE_COLUMNS,
    EventConfig,
    PortfolioConfig,
    Signal,
    benchmark_curve,
    generate_signals,
    monthly_returns,
    performance_metrics,
    rebalance_dates,
    run_event_backtest,
    run_portfolio_backtest,
    yearly_returns,
)

REAL_START = "2026-01-01"
REAL_END = "2026-07-24"
_PROBE_SYMBOLS = [
    "RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC", "SBIN", "TATAMOTORS", "TITAN",
    "HINDALCO", "AXISBANK", "MARUTI", "SUNPHARMA", "WIPRO", "BHARTIARTL", "LT",
]


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _dates(n: int, start: str = "2024-01-01") -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.bdate_range(start, periods=n), name="date")


def _frame(bars: list[tuple[float, float, float, float]], start: str = "2024-01-01") -> pd.DataFrame:
    idx = _dates(len(bars), start)
    return pd.DataFrame(
        {
            "open": [b[0] for b in bars],
            "high": [b[1] for b in bars],
            "low": [b[2] for b in bars],
            "close": [b[3] for b in bars],
            "volume": [1_000_000.0] * len(bars),
        },
        index=idx,
    )


def _flat_frame(closes: list[float], start: str = "2024-01-01") -> pd.DataFrame:
    return _frame([(c, c, c, c) for c in closes], start)


class _SpecSignals:
    """Signal source driven by a {(symbol, date): (trigger, stop)} table.

    Also records what each callback was allowed to see, which is what makes the
    lookahead assertion meaningful.
    """

    def __init__(self, spec: dict[tuple[str, pd.Timestamp], tuple[float, float]]) -> None:
        self.spec = spec
        self.seen: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []

    def __call__(self, symbol: str, hist: pd.DataFrame) -> Signal | None:
        decision_date = pd.Timestamp(hist.index[-1])
        self.seen.append((symbol, decision_date, pd.Timestamp(hist.index.max())))
        assert hist.index.max() == decision_date, "callback saw a bar after the decision date"
        entry = self.spec.get((symbol, decision_date))
        if entry is None:
            return None
        trigger, stop = entry
        return Signal(symbol=symbol, signal_date=decision_date, trigger=trigger, stop=stop, score=1.0)


# --------------------------------------------------------------------------- #
# (a) no lookahead
# --------------------------------------------------------------------------- #
def test_no_lookahead_entry_window() -> None:
    """A signal that only triggers after its entry window must produce no trade.

    ``LATE`` breaks out on day 7, two sessions after the entry window closed, so
    an engine peeking past ``t + entry_valid_days`` would book a trade here. The
    honest engine books nothing. ``FILLED`` triggers inside the window and pins
    the exact fill.
    """
    dates = _dates(10)
    late = _frame(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (105.0, 109.0, 104.0, 108.0),  # day 4: signal, trigger 110 not touched
            (100.0, 105.0, 98.0, 100.0),   # day 5: high below trigger
            (101.0, 106.0, 99.0, 102.0),   # day 6: high below trigger -> window closes
            (110.0, 120.0, 109.0, 119.0),  # day 7: only a lookahead engine sees this
            (119.0, 125.0, 118.0, 124.0),
            (124.0, 126.0, 123.0, 125.0),
        ]
    )
    filled = _frame(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (105.0, 109.0, 104.0, 108.0),  # day 4: signal, trigger 110
            (105.0, 112.0, 104.0, 111.0),  # day 5: trigger touched -> fill at 110
            (111.0, 113.0, 110.0, 112.0),
            (112.0, 114.0, 111.0, 113.0),
            (113.0, 115.0, 112.0, 114.0),
            (114.0, 116.0, 113.0, 115.0),
        ]
    )
    store = OhlcvStore({"LATE": late, "FILLED": filled})
    source = _SpecSignals(
        {
            ("LATE", dates[4]): (110.0, 90.0),
            ("FILLED", dates[4]): (110.0, 100.0),
        }
    )
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    assert len(signals) == 2, signals

    assert source.seen, "signal_fn was never called"
    assert all(seen_max == decision for _, decision, seen_max in source.seen)

    cfg = EventConfig(strategy="spec", entry_valid_days=2, max_hold_days=5, slots=2,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0)
    result = run_event_backtest(store, signals, cfg)
    trades = result.trades
    assert set(trades["symbol"]) == {"FILLED"}, "LATE must not trade: it triggered too late"
    row = trades.iloc[0]
    assert row["entry_date"] == str(dates[5].date())
    assert np.isclose(float(row["entry_price"]), 110.0)


def test_no_lookahead_signal_slice_is_causal() -> None:
    """Every callback slice ends exactly on its decision date."""
    frame = _flat_frame([100.0 + i for i in range(30)])
    store = OhlcvStore({"AAA": frame})
    source = _SpecSignals({})
    generate_signals(store, source, store.calendar(), min_history=5)
    assert len(source.seen) == len(frame) - 4
    for _, decision, seen_max in source.seen:
        assert seen_max == decision


# --------------------------------------------------------------------------- #
# (b) cost accounting
# --------------------------------------------------------------------------- #
def test_event_cost_accounting_matches_hand_computation() -> None:
    """Fill prices, per-trade net return and NAV all match arithmetic by hand."""
    dates = _dates(8)
    frame = _frame(
        [
            (95.0, 96.0, 94.0, 95.0),
            (95.0, 96.0, 94.0, 95.0),
            (95.0, 96.0, 94.0, 95.0),
            (95.0, 96.0, 94.0, 95.0),
            (95.0, 96.0, 94.0, 95.0),   # day 4: signal, trigger 100
            (98.0, 101.0, 97.0, 100.0),  # day 5: fill at max(open, trigger) = 100
            (105.0, 110.0, 104.0, 108.0),
            (108.0, 112.0, 107.0, 110.0),  # day 7: time stop at close 110
        ]
    )
    store = OhlcvStore({"AAA": frame})
    source = _SpecSignals({("AAA", dates[4]): (100.0, 90.0)})
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(
        strategy="cost", entry_valid_days=2, max_hold_days=3, slots=1,
        cost_model="flat", cost_bps=10.0, slippage_bps=5.0, target_r=2.0, max_stop_pct=0.08,
    )
    result = run_event_backtest(store, signals, cfg)

    entry_price = 100.0 * (1.0 + 5.0 / 1e4)
    exit_price = 110.0 * (1.0 - 5.0 / 1e4)
    # flat 10 bps is charged per leg on that leg's traded value, expressed on
    # the entry basis (matches the NAV reconstruction below)
    cost_rupees = 10.0 / 1e4 * (entry_price + exit_price)
    expected_net_pct = (exit_price / entry_price - 1.0) * 100.0 - cost_rupees / entry_price * 100.0
    effective_stop = max(90.0, entry_price * 0.92)
    expected_net_r = (exit_price - entry_price - cost_rupees) / (entry_price - effective_stop)

    assert len(result.trades) == 1
    row = result.trades.iloc[0]
    assert row["exit_reason"] == "time_stop"
    assert np.isclose(float(row["entry_price"]), entry_price)
    assert np.isclose(float(row["exit_price"]), exit_price)
    assert np.isclose(float(row["net_return_pct"]), expected_net_pct)
    assert np.isclose(float(row["net_r"]), expected_net_r)

    # One slot, all cash deployed: notional solves notional * (1 + cost) = 1.0.
    notional = 1.0 / (1.0 + 10.0 / 1e4)
    qty = notional / entry_price
    expected_final_nav = qty * exit_price * (1.0 - 10.0 / 1e4)
    assert np.isclose(float(result.nav.iloc[0]), 1.0)
    assert np.isclose(float(result.nav.iloc[-1]), expected_final_nav)


def test_portfolio_cost_accounting_matches_hand_computation() -> None:
    """Single holding, one round of turnover: NAV = (1 - cost) x price growth."""
    closes = [100.0] * 10 + [110.0] * 5
    store = OhlcvStore({"AAA": _flat_frame(closes)})
    cfg = PortfolioConfig(strategy="hand", rebalance="weekly", top_n=1, cost_model="flat",
                            cost_bps=10.0, slippage_bps=0.0)

    def weight_fn(view) -> pd.Series:
        return pd.Series({"AAA": 1.0})

    result = run_portfolio_backtest(store, cfg, rank_fn=None, weight_fn=weight_fn)
    expected = (1.0 - 10.0 / 1e4) * (110.0 / 100.0)
    assert np.isclose(float(result.nav.iloc[0]), 1.0)
    assert np.isclose(float(result.nav.iloc[-1]), expected), (result.nav.iloc[-1], expected)
    # Whole-share execution leaves the sub-share residual in cash.
    assert np.isclose(float(result.exposure.iloc[-1]), 1.0, atol=2e-6)


# --------------------------------------------------------------------------- #
# (c) stop-first ambiguity
# --------------------------------------------------------------------------- #
def test_stop_first_on_ambiguous_bar() -> None:
    """A bar spanning stop and target books the stop; gaps fill at the open."""
    dates = _dates(8)
    prelude = [(99.0, 99.5, 98.5, 99.0)] * 4

    both = _frame(prelude + [
        (99.0, 99.5, 98.5, 99.0),        # day 4: signal, trigger 100, stop 95
        (99.5, 101.0, 99.0, 100.5),      # day 5: fill at 100 -> stop 95, target 110
        (100.0, 115.0, 90.0, 112.0),     # day 6: spans both levels
        (112.0, 113.0, 111.0, 112.0),
    ])
    target_only = _frame(prelude + [
        (99.0, 99.5, 98.5, 99.0),
        (99.5, 101.0, 99.0, 100.5),
        (100.0, 115.0, 96.0, 112.0),     # day 6: target only
        (112.0, 113.0, 111.0, 112.0),
    ])
    gap_down = _frame(prelude + [
        (99.0, 99.5, 98.5, 99.0),
        (99.5, 101.0, 99.0, 100.5),
        (80.0, 82.0, 78.0, 79.0),        # day 6: gapped through the stop
        (79.0, 80.0, 78.0, 79.0),
    ])
    store = OhlcvStore({"BOTH": both, "TARGET": target_only, "GAP": gap_down})
    source = _SpecSignals({(sym, dates[4]): (100.0, 95.0) for sym in ("BOTH", "TARGET", "GAP")})
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(strategy="ambiguity", entry_valid_days=2, max_hold_days=5, slots=3,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0, target_r=2.0)
    result = run_event_backtest(store, signals, cfg)
    trades = result.trades.set_index("symbol")
    assert len(trades) == 3

    assert trades.at["BOTH", "exit_reason"] == "stop"
    assert np.isclose(float(trades.at["BOTH", "exit_price"]), 95.0)
    assert trades.at["TARGET", "exit_reason"] == "target"
    assert np.isclose(float(trades.at["TARGET", "exit_price"]), 110.0)
    assert trades.at["GAP", "exit_reason"] == "stop"
    assert np.isclose(float(trades.at["GAP", "exit_price"]), 80.0), "gap must fill at the open"


def test_same_bar_stop_releases_its_slot() -> None:
    """A trade that stops out on its entry bar must free the slot immediately.

    Regression: same-day exits were settled before the entry pass, so such
    positions were never closed and permanently silted up the slot portfolio.
    """
    dates = _dates(12)
    prelude = [(99.0, 99.5, 98.5, 99.0)] * 4
    stops_on_entry_bar = _frame(prelude + [
        (99.0, 99.5, 98.5, 99.0),      # day 4: signal, trigger 100, stop 95
        (99.5, 101.0, 90.0, 92.0),     # day 5: fills at 100 then breaks the stop
        (92.0, 93.0, 91.0, 92.0),
        (92.0, 93.0, 91.0, 92.0),
        (92.0, 93.0, 91.0, 92.0),
        (92.0, 93.0, 91.0, 92.0),
        (92.0, 93.0, 91.0, 92.0),
        (92.0, 93.0, 91.0, 92.0),
    ])
    later = _frame(prelude + [
        (99.0, 99.5, 98.5, 99.0),
        (99.0, 99.5, 98.5, 99.0),
        (99.0, 99.5, 98.5, 99.0),
        (99.0, 99.5, 98.5, 99.0),
        (99.0, 99.5, 98.5, 99.0),      # day 8: signal, trigger 100, stop 95
        (99.5, 101.0, 99.0, 100.5),    # day 9: fills at 100
        (101.0, 102.0, 100.0, 101.0),
        (101.0, 102.0, 100.0, 101.0),
    ])
    store = OhlcvStore({"EARLY": stops_on_entry_bar, "LATER": later})
    source = _SpecSignals(
        {("EARLY", dates[4]): (100.0, 95.0), ("LATER", dates[8]): (100.0, 95.0)}
    )
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(strategy="slot_leak", entry_valid_days=2, max_hold_days=5, slots=1,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0)
    result = run_event_backtest(store, signals, cfg)
    trades = result.trades.set_index("symbol")
    assert set(trades.index) == {"EARLY", "LATER"}, "the freed slot was not reused"
    assert trades.at["EARLY", "entry_date"] == trades.at["EARLY", "exit_date"]
    assert trades.at["EARLY", "exit_reason"] == "stop"
    # Slot freed on day 5, so exposure must fall back to zero before the next entry.
    assert float(result.exposure.loc[dates[6]]) == 0.0


def test_entry_bar_never_books_a_pre_fill_price() -> None:
    """Audit P0-1: the entry bar's open printed before our fill.

    In the trigger branch entry is intrabar at max(open, trigger). A bar whose
    open and low sit far below that fill must not produce an exit at the open —
    that price was unreachable. Repro from the audit: open=92, low=90, high=112,
    close=111, trigger=110, stop=98, where the old code booked 92 (-16.4%).

    The engine books the stop LEVEL (98, -10.9%), not the audit's suggested
    +0.9% no-stop outcome: a daily bar cannot prove the low of 90 preceded our
    fill, so stop-first pessimism still applies. What it may never do is fill
    below the level at a pre-fill price. ``max_stop_pct`` is widened here so the
    signal's raw stop of 98 survives the 8% floor and the arithmetic is explicit.
    """
    dates = _dates(8)
    frame = _frame([(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.0, 99.5, 98.5, 99.0),          # day 4: signal, trigger 110, stop 98
        (92.0, 112.0, 90.0, 111.0),        # day 5: fills at 110 intrabar
        (111.0, 112.0, 110.0, 111.0),
        (111.0, 112.0, 110.0, 111.0),
    ])
    store = OhlcvStore({"AAA": frame})
    source = _SpecSignals({("AAA", dates[4]): (110.0, 98.0)})
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(strategy="prefill", entry_valid_days=2, max_hold_days=5, slots=1,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0, max_stop_pct=0.15)
    result = run_event_backtest(store, signals, cfg)
    row = result.trades.iloc[0]
    assert np.isclose(float(row["entry_price"]), 110.0)
    assert row["exit_reason"] == "stop"
    assert np.isclose(float(row["exit_price"]), 98.0), "booked a pre-fill price"
    assert np.isclose(float(row["net_return_pct"]), (98.0 / 110.0 - 1.0) * 100.0)
    assert float(row["net_return_pct"]) > -16.0, "still worse than the old 92 fill"

    # A gap through the stop on a LATER bar still fills at that bar's open.
    later = _frame([(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.0, 99.5, 98.5, 99.0),
        (109.0, 112.0, 108.0, 111.0),      # day 5: clean fill at 110
        (95.0, 96.0, 90.0, 91.0),          # day 6: gaps below the stop
        (91.0, 92.0, 90.0, 91.0),
    ])
    store2 = OhlcvStore({"BBB": later})
    src2 = _SpecSignals({("BBB", dates[4]): (110.0, 98.0)})
    sig2 = generate_signals(store2, src2, store2.calendar(), min_history=1)
    r2 = run_event_backtest(store2, sig2, EventConfig(
        strategy="gap", entry_valid_days=2, max_hold_days=5, slots=1,
        cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0, max_stop_pct=0.15))
    assert np.isclose(float(r2.trades.iloc[0]["exit_price"]), 95.0)


def test_no_chase_is_measured_against_the_expected_fill() -> None:
    """Audit P1-2: no-chase must not reject on breakout SIZE.

    ``BIG`` closes 8% above its trigger and opens flat next session — no gap, so
    it must be accepted even though the fill is far above the trigger. ``GAP``
    closes at its trigger and then gaps 8% above the close, so it is a genuine
    chase and must be rejected.
    """
    dates = _dates(8)
    tail = [(0.0, 0.0, 0.0, 0.0)]  # placeholder, replaced below
    big = _frame([(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (100.0, 108.5, 99.5, 108.0),   # day 4: close 108 vs trigger 100
        (108.0, 109.0, 107.0, 108.5),  # day 5: opens flat -> not a chase
        (108.5, 109.0, 108.0, 108.5),
        (108.5, 109.0, 108.0, 108.5),
    ])
    gap = _frame([(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.5, 100.5, 99.0, 100.0),    # day 4: close 100 == trigger
        (108.0, 109.0, 107.5, 108.5),  # day 5: opens 8% above the close -> chase
        (108.5, 109.0, 108.0, 108.5),
        (108.5, 109.0, 108.0, 108.5),
    ])
    assert tail  # keep the literal above from being mistaken for real data
    store = OhlcvStore({"BIG": big, "GAP": gap})
    source = _SpecSignals({
        ("BIG", dates[4]): (100.0, 95.0),
        ("GAP", dates[4]): (100.0, 95.0),
    })
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    assert len(signals) == 2
    cfg = EventConfig(strategy="nochase", entry_valid_days=2, max_hold_days=5, slots=2,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.04)
    result = run_event_backtest(store, signals, cfg)
    traded = set(result.trades["symbol"])
    assert "BIG" in traded, "rejected on breakout size, not on chasing"
    assert "GAP" not in traded, "an 8% gap above the signal close is a chase"


def test_weight_validation_rejects_shorts_before_filtering() -> None:
    """Audit P1-3: the long-only guard must run before small weights are dropped."""
    store = OhlcvStore({"AAA": _flat_frame([100.0] * 15), "BBB": _flat_frame([100.0] * 15)})
    cfg = PortfolioConfig(strategy="guard", rebalance="weekly", top_n=2, cost_model="flat", cost_bps=0.0)

    def shorting(view) -> pd.Series:
        return pd.Series({"AAA": 1.0, "BBB": -0.5})

    try:
        run_portfolio_backtest(store, cfg, weight_fn=shorting)
    except ValueError as exc:
        assert "long-only" in str(exc)
    else:
        raise AssertionError("a negative weight was silently dropped")

    def over_levered(view) -> pd.Series:
        return pd.Series({"AAA": 0.9, "BBB": 0.9})

    try:
        run_portfolio_backtest(store, cfg, weight_fn=over_levered)
    except ValueError as exc:
        assert "gross exposure" in str(exc)
    else:
        raise AssertionError("gross exposure above 1 was accepted")


def test_entry_valid_days_scans_later_bars() -> None:
    """Audit P2-6: the trigger branch must genuinely scan the window."""
    dates = _dates(9)
    bars = [(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.0, 99.5, 98.5, 99.0),        # day 4: signal, trigger 105, close below
        (99.0, 101.0, 98.0, 100.0),      # day 5: high 101 < trigger
        (100.0, 106.0, 99.0, 105.5),     # day 6: high reaches the trigger
        (105.5, 107.0, 105.0, 106.0),
        (106.0, 107.0, 105.0, 106.0),
    ]
    store = OhlcvStore({"AAA": _frame(bars)})
    source = _SpecSignals({("AAA", dates[4]): (105.0, 95.0)})
    signals = generate_signals(store, source, store.calendar(), min_history=1)

    got = run_event_backtest(store, signals, EventConfig(
        strategy="scan2", entry_valid_days=2, max_hold_days=5, slots=1,
        cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0))
    assert len(got.trades) == 1, "bar-2 trigger touch was not scanned"
    assert got.trades.iloc[0]["entry_date"] == str(dates[6].date())
    assert np.isclose(float(got.trades.iloc[0]["entry_price"]), 105.0)

    none = run_event_backtest(store, signals, EventConfig(
        strategy="scan1", entry_valid_days=1, max_hold_days=5, slots=1,
        cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0))
    assert none.trades.empty, "entry_valid_days=1 must not reach bar 2"


def test_per_symbol_position_cap() -> None:
    """Audit P2-7: one symbol must not quietly occupy several slots."""
    dates = _dates(12)
    bars = [(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.0, 99.5, 98.5, 99.0),        # day 4: first signal
        (99.5, 101.0, 99.0, 100.5),      # day 5: fill
        (100.5, 101.5, 100.0, 101.0),
        (101.0, 102.0, 100.5, 101.5),    # day 7: second signal
        (101.5, 103.0, 101.0, 102.5),    # day 8: would fill again
        (102.5, 103.5, 102.0, 103.0),
        (103.0, 104.0, 102.5, 103.5),
        (103.5, 104.5, 103.0, 104.0),
    ]
    store = OhlcvStore({"AAA": _frame(bars)})
    source = _SpecSignals({
        ("AAA", dates[4]): (100.0, 95.0),
        ("AAA", dates[7]): (102.0, 97.0),
    })
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    assert len(signals) == 2

    base = dict(entry_valid_days=2, max_hold_days=20, slots=5,
                cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0)
    capped = run_event_backtest(store, signals, EventConfig(
        strategy="cap1", max_positions_per_symbol=1, **base))
    assert len(capped.trades) == 1, "the same symbol took two slots under a cap of 1"

    doubled = run_event_backtest(store, signals, EventConfig(
        strategy="cap2", max_positions_per_symbol=2, **base))
    assert len(doubled.trades) == 2, "raising the cap should allow the second lot"


def test_benchmark_does_not_fabricate_missing_history() -> None:
    """Audit P1-4: a late-starting index must not be back-filled to 1.0."""
    sessions = _dates(10)
    late = pd.Series(
        [100.0, 110.0, 121.0], index=pd.DatetimeIndex([sessions[7], sessions[8], sessions[9]])
    )
    frame, meta = benchmark_curve(late, sessions)
    assert tuple(frame.columns) == ("date", "nav")
    nav = pd.to_numeric(frame["nav"])
    assert nav.iloc[:7].isna().all(), "fabricated history before the index existed"
    assert np.isclose(float(nav.iloc[7]), 1.0), "must rebase at first real observation"
    assert np.isclose(float(nav.iloc[9]), 1.21)
    assert meta["benchmark_partial"] is True
    assert meta["benchmark_sessions_missing"] == 7
    assert meta["benchmark_first_date"] == str(sessions[7].date())

    full = pd.Series(100.0, index=sessions)
    _, meta_full = benchmark_curve(full, sessions)
    assert meta_full["benchmark_partial"] is False


def test_risk_sizing_is_either_live_or_refused() -> None:
    """Audit P2-5: risk sizing must not silently equal equal-weighting."""
    try:
        EventConfig(sizing="risk", risk_per_trade_pct=1.0, max_stop_pct=0.08, slots=10)
    except ValueError as exc:
        assert "inert" in str(exc)
    else:
        raise AssertionError("the degenerate risk-sizing config was accepted")

    # A valid configuration must actually produce different weights than equal.
    store = load_ohlcv(symbols=_PROBE_SYMBOLS)
    sessions = store.sessions("2022-01-01", REAL_END)
    signals = build_donchian_signals(store, sessions)
    shared = dict(cost_bps=10.0, slots=10, max_weight=0.10)
    equal = run_event_backtest(store, signals, EventConfig(
        strategy="eq", sizing="equal", **shared), "2022-01-01", REAL_END)
    risk = run_event_backtest(store, signals, EventConfig(
        strategy="rk", sizing="risk", risk_per_trade_pct=0.25, **shared),
        "2022-01-01", REAL_END)
    weights = risk.trades_detail["weight_at_entry"]
    assert weights.nunique() > 5, "risk sizing produced a single weight"
    assert float(weights.max()) <= 0.10 + 1e-9, "the cap was breached"
    assert abs(float(risk.nav.iloc[-1]) - float(equal.nav.iloc[-1])) > 1e-6, (
        "risk sizing is still bit-identical to equal sizing"
    )


def test_glitch_filter_excludes_scale_breaks() -> None:
    """An unadjusted-split-sized move removes the symbol; disabling it brings it back."""
    dates = _dates(12)
    head = [(99.0, 99.5, 98.5, 99.0)] * 4 + [
        (99.0, 99.5, 98.5, 99.0),        # day 4: signal, trigger 100, stop 95
        (99.5, 101.0, 99.0, 100.5),      # day 5: fill at 100
        (100.5, 101.5, 100.0, 101.0),
        (101.0, 102.0, 100.5, 101.5),
    ]
    tail_clean = [(101.5, 102.5, 101.0, 102.0)] * 4
    # A 60% single-session collapse: an unadjusted split, not a real return.
    tail_split = [(40.6, 41.0, 40.0, 40.8)] + [(40.8, 41.2, 40.4, 41.0)] * 3
    store = OhlcvStore({
        "CLEAN": _frame(head + tail_clean),
        "SPLIT": _frame(head + tail_split),
    })

    found = find_scale_glitches(store, allow_noncausal=True)
    assert tuple(found.columns) == GLITCH_COLUMNS
    assert list(found["symbol"]) == ["SPLIT"]
    assert 59.0 < float(found.iloc[0]["max_abs_1d_move_pct"]) < 61.0
    assert found.iloc[0]["glitch_date"] == str(dates[8].date())
    assert int(found.iloc[0]["n_jumps"]) == 1

    source = _SpecSignals({(sym, dates[4]): (100.0, 95.0) for sym in ("CLEAN", "SPLIT")})
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(strategy="glitch", entry_valid_days=2, max_hold_days=20, slots=5,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0, no_chase_pct=0.0)

    unfiltered = run_event_backtest(store, signals, cfg)
    assert set(unfiltered.trades["symbol"]) == {"CLEAN", "SPLIT"}

    # Same exclusion expression the CLI applies.
    kept = [s for s in store.symbols if s not in set(found["symbol"])]
    filtered = run_event_backtest(store.subset(kept), signals, cfg)
    assert set(filtered.trades["symbol"]) == {"CLEAN"}, "the split symbol was not excluded"

    # A clean-only store must trip nothing.
    assert find_scale_glitches(store.subset(["CLEAN"]), allow_noncausal=True).empty
    # And a threshold above the move keeps it.
    assert find_scale_glitches(store, threshold=0.70, allow_noncausal=True).empty


def test_groww_costs_itemised_to_the_paisa() -> None:
    """Every Groww component on a ₹1,00,000 delivery round trip, hand-checked."""
    model = GrowwDeliveryCosts()
    value = 100_000.0

    buy = model.order_cost(value, "buy")
    assert buy.brokerage == 20.0            # min(₹20, 0.1% x 100000 = ₹100)
    assert buy.stt == 100.0                 # 0.1% delivery STT
    assert buy.stamp == 15.0                # 0.015%, buy only
    assert np.isclose(buy.exchange_txn, 3.0699)  # Rs306.99/crore from 2026-03-01
    assert np.isclose(buy.sebi, 0.10)            # 0.0001%
    assert np.isclose(buy.ipft, 0.0001)          # Rs0.01/crore from 2026-03-01
    assert buy.dp == 0.0                    # sell-side charge only
    assert np.isclose(buy.gst, 0.18 * (20.0 + 3.0699 + 0.10 + 0.0001))
    assert np.isclose(buy.gst, 4.1706)
    assert np.isclose(buy.total, 142.3406)

    sell = model.order_cost(value, "sell")
    assert sell.brokerage == 20.0
    assert sell.stt == 100.0
    assert sell.stamp == 0.0                # buy only
    assert np.isclose(sell.exchange_txn, 3.0699)
    assert np.isclose(sell.sebi, 0.10)
    assert np.isclose(sell.ipft, 0.0001)
    assert sell.dp == 20.0                  # ₹16.5 Groww + ₹3.5 depository
    assert np.isclose(sell.gst, 0.18 * (20.0 + 3.0699 + 0.10 + 0.0001 + 20.0))
    assert np.isclose(sell.gst, 7.7706)
    assert np.isclose(sell.total, 150.9406)

    assert np.isclose(buy.total + sell.total, 293.2812)
    assert np.isclose(model.round_trip_bps(value), 29.32812)
    assert np.isclose(model.effective_bps(value, "buy"), 14.23406)

    # Rupee-fixed components dominate small orders: this is why --capital matters.
    assert model.effective_bps(1_000.0, "sell") > 100.0
    assert model.order_cost(50.0, "sell").dp == 3.5, "depository debit remains below ₹100"
    assert model.order_cost(50.0, "buy").brokerage == 1.25, "2.5% regulatory cap"
    assert model.order_cost(1_000.0, "buy").brokerage == 5.0, "₹5 brokerage floor"
    assert model.effective_bps(500_000.0, "buy") < model.effective_bps(100_000.0, "buy")

    flat = FlatBpsCosts(10.0)
    assert np.isclose(flat.order_cost(value, "buy").total, 100.0)
    assert np.isclose(flat.order_cost(value, "buy").flat_bps, 100.0)
    assert np.isclose(flat.round_trip_bps(value), 20.0)


def test_gross_and_net_nav_consistency() -> None:
    """Net ≤ gross always, and identical when every friction is switched off."""
    store = load_ohlcv(symbols=_PROBE_SYMBOLS)
    sessions = store.sessions("2022-01-01", REAL_END)
    signals = build_donchian_signals(store, sessions)

    frictionless = run_event_backtest(
        store, signals,
        EventConfig(strategy="free", cost_model="flat", cost_bps=0.0, slippage_bps=0.0, slots=5),
        "2022-01-01", REAL_END,
    )
    net = pd.Series(frictionless.nav)
    gross = frictionless.gross_nav()
    pd.testing.assert_series_equal(net, gross, check_names=False, atol=1e-12)
    assert frictionless.total_cost_inr() == 0.0
    assert frictionless.summary()["total_cost_pct"] == 0.0

    charged = run_event_backtest(
        store, signals,
        EventConfig(strategy="charged", cost_model="groww", slippage_bps=5.0, slots=5),
        "2022-01-01", REAL_END,
    )
    net_c = pd.Series(charged.nav)
    gross_c = charged.gross_nav()
    assert (net_c <= gross_c + 1e-9).all(), "net NAV exceeded gross somewhere"
    assert float(net_c.iloc[-1]) < float(gross_c.iloc[-1]), "costs had no effect"
    assert charged.total_cost_inr() > 0.0
    summary = charged.summary()
    assert summary["total_cost_pct"] > 0.0
    assert summary["cagr_gross_pct"] > summary["cagr_pct"]
    breakdown = summary["cost_breakdown"]
    for key in ("brokerage", "stt", "stamp", "exchange_txn", "sebi", "ipft", "dp", "gst", "slippage"):
        assert key in breakdown, f"cost_breakdown missing {key}"
    assert breakdown["stt"] > 0.0 and breakdown["slippage"] > 0.0
    assert np.isclose(
        sum(v for k, v in breakdown.items()), charged.total_cost_inr(), rtol=1e-6
    )

    # Same check in portfolio mode.
    pf = run_portfolio_backtest(
        store, PortfolioConfig(strategy="pf", top_n=3, rebalance="monthly",
                               cost_model="groww", slippage_bps=5.0),
        "2022-01-01", REAL_END, rank_fn=momentum_rank_fn(126),
    )
    assert (pd.Series(pf.nav) <= pf.gross_nav() + 1e-9).all()
    assert pf.summary()["total_cost_pct"] > 0.0


def test_quarterly_rebalance_dates() -> None:
    """Quarterly picks the last session of each calendar quarter."""
    sessions = pd.DatetimeIndex(pd.bdate_range("2024-01-01", "2024-12-31"))
    quarterly = rebalance_dates(sessions, "quarterly")
    assert [str(d.date()) for d in quarterly] == [
        "2024-03-29", "2024-06-28", "2024-09-30", "2024-12-31",
    ]
    monthly = rebalance_dates(sessions, "monthly")
    assert len(monthly) == 12
    assert set(quarterly).issubset(set(monthly)), "quarter ends must be month ends too"
    assert len(rebalance_dates(sessions, "weekly")) > len(monthly)

    store = load_ohlcv(symbols=_PROBE_SYMBOLS)
    result = run_portfolio_backtest(
        store, PortfolioConfig(strategy="q", top_n=3, rebalance="quarterly"),
        "2022-01-01", REAL_END, rank_fn=momentum_rank_fn(126),
    )
    summary = result.summary()
    assert summary["rebalance_mode"] == "quarterly"
    # 2022-01-01 -> 2026-07-24 spans 18 full quarters + the trailing partial
    assert 17 <= int(summary["n_rebalance_decisions"]) <= 20, summary["n_rebalance_decisions"]


def test_event_slot_cap_is_respected() -> None:
    """With one slot, a second concurrent candidate is skipped, not queued."""
    dates = _dates(8)
    bars = [(99.0, 99.5, 98.5, 99.0)] * 5 + [
        (99.5, 101.0, 99.0, 100.5),
        (101.0, 102.0, 100.0, 101.0),
        (101.0, 102.0, 100.0, 101.0),
    ]
    store = OhlcvStore({"AAA": _frame(bars), "BBB": _frame(bars)})
    source = _SpecSignals({(sym, dates[4]): (100.0, 95.0) for sym in ("AAA", "BBB")})
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    cfg = EventConfig(strategy="slots", entry_valid_days=2, max_hold_days=5, slots=1,
                      cost_model="flat", cost_bps=0.0, slippage_bps=0.0)
    result = run_event_backtest(store, signals, cfg)
    assert len(result.trades) == 1
    assert float(result.exposure.max()) <= 1.0 + 1e-9


def test_portfolio_stale_holding_is_written_off_not_sold_at_last_quote() -> None:
    """A vanished holding gets a bounded recovery event, never a stale-price fill."""
    dates = _dates(15)
    live = dates[:6]  # first weekly decision date[4], execution date[5], then no quotes
    store = OhlcvStore({
        "AAA": _flat_frame([100.0] * len(live)).set_axis(live),
        "MARKET": _flat_frame([50.0] * len(dates)).set_axis(dates),
    })
    cfg = PortfolioConfig(
        strategy="stale",
        rebalance="weekly",
        top_n=2,
        cost_model="flat",
        cost_bps=0.0,
        slippage_bps=0.0,
        max_stale_sessions=1,
        stale_recovery_pct=0.0,
    )

    def weights(view) -> pd.Series:
        return pd.Series({"AAA": 0.5}) if "AAA" in view.eligible else pd.Series(dtype=float)

    result = run_portfolio_backtest(store, cfg, weight_fn=weights)
    row = result.trades_detail.iloc[0]
    assert row["exit_reason"] == "stale_writeoff"
    assert row["exit_date"] == str(dates[7].date())
    assert float(row["exit_price"]) == 0.0
    assert row["exit_executed"] is False or bool(row["exit_executed"]) is False
    assert float(result.nav.loc[dates[7]]) == 0.5


def test_portfolio_episode_includes_partial_rebalance_friction() -> None:
    """One holding episode aggregates entry, trim, final exit and all slippage."""
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-01", "2024-04-05"), name="date")
    closes = np.where(
        dates < pd.Timestamp("2024-03-01"),
        100.0,
        np.where(dates < pd.Timestamp("2024-04-01"), 110.0, 121.0),
    )
    frame = pd.DataFrame(
        {"open": closes, "high": closes, "low": closes, "close": closes, "volume": 1e6},
        index=dates,
    )
    store = OhlcvStore({"AAA": frame})

    def weights(view) -> pd.Series:
        if view.as_of.month == 1:
            return pd.Series({"AAA": 1.0})
        if view.as_of.month == 2:
            return pd.Series({"AAA": 0.5})
        return pd.Series(dtype=float)

    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="partial",
            rebalance="monthly",
            top_n=1,
            cost_model="flat",
            cost_bps=100.0,
            slippage_bps=10.0,
            fractional_shares=True,
        ),
        weight_fn=weights,
    )
    assert len(result.trades_detail) == 1
    row = result.trades_detail.iloc[0]
    assert float(row["shares_sold"]) > 0.0
    assert np.isclose(float(row["total_friction_inr"]), result.total_cost_inr(), rtol=1e-9)
    expected_pnl = (
        float(row["sell_value_inr"])
        - float(row["buy_value_inr"])
        - float(row["total_friction_inr"])
    )
    assert np.isclose(float(row["net_pnl_inr"]), expected_pnl)


def test_portfolio_whole_shares_are_refused_without_raw_execution_ledger() -> None:
    dates = _dates(12)
    store = OhlcvStore({"AAA": _flat_frame([333.0] * len(dates))})
    base = dict(
        strategy="shares", rebalance="weekly", top_n=1, capital=1_000.0,
        cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
    )
    fn = lambda view: pd.Series({"AAA": 1.0})
    try:
        PortfolioConfig(**base, fractional_shares=False)
    except ValueError as exc:
        assert "fully back-adjusted" in str(exc)
    else:
        raise AssertionError("adjusted-price whole-share execution was accepted")

    fractional = run_portfolio_backtest(
        store, PortfolioConfig(**base, fractional_shares=True), weight_fn=fn
    )
    assert np.isclose(float(fractional.exposure.iloc[-1]), 1.0)


def test_adjusted_price_configs_default_to_safe_fractional_execution() -> None:
    assert EventConfig().fractional_shares is True
    assert PortfolioConfig().fractional_shares is True
    for config in (EventConfig, PortfolioConfig):
        try:
            config(fractional_shares=False)
        except ValueError as exc:
            assert "Raw point-in-time execution prices" in str(exc)
            assert "no whole-share override" in str(exc)
        else:
            raise AssertionError(f"{config.__name__} accepted adjusted whole shares")


def test_portfolio_gross_book_uses_its_own_zero_friction_weights() -> None:
    """Fees reduce net exposure, but must not leak into the gross ledger."""
    dates = _dates(12)
    closes = [100.0] * 6 + [200.0] * 6
    store = OhlcvStore({"AAA": _flat_frame(closes)})
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="gross_independent",
            rebalance="weekly",
            top_n=1,
            capital=1_000.0,
            cost_model="flat",
            cost_bps=1_000.0,
            slippage_bps=0.0,
        ),
        weight_fn=lambda _view: pd.Series({"AAA": 1.0}),
    )
    # First target executes on dates[5] at 100, then the next bar doubles. The
    # independent zero-cost book is exactly fully invested and therefore 2x.
    assert np.isclose(float(result.gross_nav().iloc[6]), 2.0)
    assert float(result.nav.iloc[6]) < float(result.gross_nav().iloc[6])
    assert result.config_extra["gross_book_accounting"] == "independent_zero_friction"


def test_callback_cannot_target_outside_date_local_universe() -> None:
    dates = _dates(12)
    store = OhlcvStore(
        {
            "IN": _flat_frame([100.0] * len(dates)),
            "OUT": _flat_frame([100.0] * len(dates)),
        }
    )

    class OnlyIn:
        label = "only_in"

        @staticmethod
        def eligible_on(_date: pd.Timestamp) -> list[str]:
            return ["IN"]

    for callback_name, kwargs in (
        ("weight_fn", {"weight_fn": lambda _view: pd.Series({"OUT": 1.0})}),
        ("rank_fn", {"rank_fn": lambda _view: pd.Series({"OUT": 2.0, "IN": 1.0})}),
    ):
        try:
            run_portfolio_backtest(
                store,
                PortfolioConfig(
                    strategy="eligibility_guard", rebalance="weekly", top_n=1,
                    cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
                ),
                universe=OnlyIn(),  # type: ignore[arg-type]
                **kwargs,
            )
        except ValueError as exc:
            assert "outside the date-local eligible universe" in str(exc), callback_name
            assert "OUT" in str(exc), callback_name
        else:
            raise AssertionError(f"{callback_name} bought an ineligible security")


def test_declared_external_asset_can_bypass_equity_eligibility_by_exact_label() -> None:
    dates = _dates(12)
    store = OhlcvStore({
        "IN": _flat_frame([100.0] * len(dates)),
        "GOLDBEES": _flat_frame([50.0] * len(dates)),
    })

    class OnlyIn:
        label = "only_in"

        @staticmethod
        def eligible_on(_date: pd.Timestamp) -> list[str]:
            return ["IN"]

    seen_eligible: list[tuple[str, ...]] = []

    def overlay_weights(view) -> pd.Series:
        seen_eligible.append(tuple(view.eligible))
        return pd.Series({"IN": 0.5, "GOLDBEES": 0.5})

    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="declared_gold_overlay", rebalance="weekly", top_n=2,
            cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
        ),
        weight_fn=overlay_weights,
        universe=OnlyIn(),  # type: ignore[arg-type]
        declared_external_assets=("GOLDBEES",),
    )

    assert set(result.open_positions["symbol"]) == {"IN", "GOLDBEES"}
    assert seen_eligible and all(names == ("IN",) for names in seen_eligible)
    assert result.config_extra["declared_external_assets"] == ["GOLDBEES"]


def test_undeclared_external_asset_is_still_rejected() -> None:
    dates = _dates(12)
    store = OhlcvStore({
        "IN": _flat_frame([100.0] * len(dates)),
        "GOLDBEES": _flat_frame([50.0] * len(dates)),
    })

    class OnlyIn:
        label = "only_in"

        @staticmethod
        def eligible_on(_date: pd.Timestamp) -> list[str]:
            return ["IN"]

    try:
        run_portfolio_backtest(
            store,
            PortfolioConfig(
                strategy="undeclared_gold_overlay", rebalance="weekly", top_n=2,
                cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
            ),
            weight_fn=lambda _view: pd.Series({"IN": 0.5, "GOLDBEES": 0.5}),
            universe=OnlyIn(),  # type: ignore[arg-type]
        )
    except ValueError as exc:
        assert "outside the date-local eligible universe" in str(exc)
        assert "GOLDBEES" in str(exc)
    else:
        raise AssertionError("undeclared GOLDBEES bypassed equity eligibility")


def test_external_allowlist_does_not_weaken_the_rest_of_the_universe() -> None:
    dates = _dates(12)
    store = OhlcvStore({
        "IN": _flat_frame([100.0] * len(dates)),
        "GOLDBEES": _flat_frame([50.0] * len(dates)),
        "OUT": _flat_frame([75.0] * len(dates)),
    })

    class OnlyIn:
        label = "only_in"

        @staticmethod
        def eligible_on(_date: pd.Timestamp) -> list[str]:
            return ["IN"]

    try:
        run_portfolio_backtest(
            store,
            PortfolioConfig(
                strategy="narrow_gold_overlay", rebalance="weekly", top_n=3,
                cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
            ),
            weight_fn=lambda _view: pd.Series({"IN": 0.4, "GOLDBEES": 0.3, "OUT": 0.3}),
            universe=OnlyIn(),  # type: ignore[arg-type]
            declared_external_assets=("GOLDBEES",),
        )
    except ValueError as exc:
        assert "outside the date-local eligible universe" in str(exc)
        assert "OUT" in str(exc)
        assert "GOLDBEES" not in str(exc)
    else:
        raise AssertionError("declaring GOLDBEES weakened eligibility for OUT")


def test_market_view_receives_live_weights_and_money_profit_factor() -> None:
    dates = _dates(15)
    store = OhlcvStore({"AAA": _flat_frame([100.0] * len(dates))})
    seen: list[pd.Series] = []

    def weights(view) -> pd.Series:
        seen.append(view.current_weights)
        return pd.Series({"AAA": 0.5})

    run_portfolio_backtest(
        store,
        PortfolioConfig(strategy="state", rebalance="weekly", top_n=2,
                        cost_model="flat", cost_bps=0.0, slippage_bps=0.0),
        weight_fn=weights,
    )
    assert seen[0].empty
    assert any(float(item.get("AAA", 0.0)) > 0.0 for item in seen[1:])

    nav = pd.Series([1.0, 1.01, 1.0], index=_dates(3))
    trades = pd.DataFrame({
        "net_return_pct": [10.0, -5.0],
        "net_pnl_inr": [10.0, -50.0],
    })
    assert np.isclose(performance_metrics(nav, trades)["profit_factor"], 0.2)


class _RenameUniverse:
    """Tiny PIT universe that changes only the external ticker of one entity."""

    label = "synthetic_rename"

    def __init__(self, effective: str, old: str = "OLD", new: str = "NEW") -> None:
        self.effective = pd.Timestamp(effective)
        self.old = old
        self.new = new

    def eligible_on(self, date: pd.Timestamp) -> list[str]:
        return [self.new if pd.Timestamp(date) >= self.effective else self.old]


def test_portfolio_identity_survives_ticker_rename_without_second_lot_or_turnover() -> None:
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-01", "2024-04-05"), name="date")
    frame = pd.DataFrame(
        {"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1e6},
        index=dates,
    )
    store = OhlcvStore(
        {"OLD": frame, "NEW": frame},
        identity_by_symbol={"OLD": "ENTITY-1", "NEW": "ENTITY-1"},
    )
    live_books: list[pd.Series] = []

    def weights(view) -> pd.Series:
        live_books.append(view.current_weights)
        return pd.Series({view.eligible[0]: 1.0})

    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="rename",
            rebalance="monthly",
            top_n=1,
            cost_model="flat",
            cost_bps=10.0,
            slippage_bps=0.0,
            fractional_shares=True,
        ),
        weight_fn=weights,
        universe=_RenameUniverse("2024-02-15"),  # type: ignore[arg-type]
    )

    assert result.trades_detail.empty, "a ticker rename manufactured a closed trade"
    assert len(result.open_positions) == 1
    lot = result.open_positions.iloc[0]
    assert lot["entity_id"] == "ENTITY-1"
    assert lot["entry_symbol"] == "OLD"
    assert lot["symbol"] == "NEW"
    assert np.isclose(float(lot["buy_cost_inr"]), result.total_cost_inr())
    assert any(list(book.index) == ["NEW"] for book in live_books if not book.empty)
    assert result.config_extra["portfolio_identity"] == "entity_id"


def test_portfolio_duplicate_alias_targets_collapse_to_one_entity_lot() -> None:
    dates = _dates(15)
    frame = _flat_frame([100.0] * len(dates))
    store = OhlcvStore(
        {"OLD": frame, "NEW": frame},
        identity_by_symbol={"OLD": "ENTITY-1", "NEW": "ENTITY-1"},
    )
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="duplicate_alias",
            rebalance="weekly",
            top_n=2,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            fractional_shares=True,
        ),
        weight_fn=lambda _view: pd.Series({"OLD": 0.5, "NEW": 0.5}),
    )
    assert len(result.open_positions) == 1
    assert result.open_positions.iloc[0]["entity_id"] == "ENTITY-1"
    assert np.isclose(float(result.exposure.iloc[-1]), 1.0)


def test_portfolio_capacity_caps_orders_and_charges_square_root_impact() -> None:
    dates = _dates(70)
    frame = pd.DataFrame(
        {
            "open": 100.0,
            "high": 100.0,
            "low": 100.0,
            "close": 100.0,
            "volume": 1_000.0,
        },
        index=dates,
    )
    store = OhlcvStore({"AAA": frame})
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="capacity",
            rebalance="monthly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            capital=100_000.0,
            max_participation_pct=1.0,
            impact_coefficient_bps=100.0,
            impact_cap_bps=0.0,
            adv_window=20,
        ),
        weight_fn=lambda _view: pd.Series({"AAA": 1.0}),
    )
    summary = result.summary()
    assert summary["capacity_model_enabled"] is True
    assert summary["capacity_constrained_orders"] >= 1
    assert summary["capacity_unfilled_notional_inr"] > 0.0
    assert 0.0 < summary["max_realized_participation_pct"] <= 1.0 + 1e-9
    assert summary["market_impact_inr"] > 0.0
    assert np.isclose(summary["base_slippage_inr"], 0.0, atol=1e-8)
    assert np.isclose(
        summary["cost_breakdown"]["slippage"], summary["market_impact_inr"], atol=0.02
    )
    assert summary["capacity_retry_sessions"] > 0
    assert summary["capacity_superseded_residual_targets"] > 0
    assert float(result.exposure.iloc[-1]) > 0.10, "residual orders were not retried daily"
    assert float(result.exposure.iloc[-1]) < 1.0, "participation cap was not applied"


def test_portfolio_capacity_fails_closed_without_complete_adv() -> None:
    frame = _flat_frame([100.0] * 35)
    store = OhlcvStore({"AAA": frame})
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="missing_adv",
            rebalance="weekly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            max_participation_pct=1.0,
            adv_window=50,
        ),
        weight_fn=lambda _view: pd.Series({"AAA": 1.0}),
    )
    assert result.config_extra["capacity_missing_adv_orders"] > 0
    assert result.open_positions.empty
    assert np.isclose(float(result.nav.iloc[-1]), 1.0)


def test_portfolio_capacity_defaults_do_not_require_adv() -> None:
    frame = _flat_frame([100.0] * 15)
    store = OhlcvStore({"AAA": frame})
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="capacity_off",
            rebalance="weekly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            adv_window=10_000,
        ),
        weight_fn=lambda _view: pd.Series({"AAA": 1.0}),
    )
    assert result.config_extra["capacity_model_enabled"] is False
    assert result.config_extra["capacity_missing_adv_orders"] == 0
    assert len(result.open_positions) == 1
    assert np.isclose(float(result.exposure.iloc[-1]), 1.0)


def test_portfolio_capacity_uses_loaded_prestart_adv_warmup() -> None:
    dates = _dates(45)
    frame = pd.DataFrame(
        {
            "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
            "volume": 10_000.0,
        },
        index=dates,
    )
    store = OhlcvStore({"AAA": frame})
    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="prestart_adv",
            rebalance="weekly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            max_participation_pct=1.0,
            adv_window=20,
        ),
        start=dates[25],
        end=dates[-1],
        weight_fn=lambda _view: pd.Series({"AAA": 1.0}),
    )
    assert result.config_extra["capacity_missing_adv_orders"] == 0
    assert len(result.open_positions) == 1


def test_portfolio_capacity_config_validation() -> None:
    for kwargs in (
        {"max_participation_pct": -1.0},
        {"max_participation_pct": 101.0},
        {"impact_coefficient_bps": -1.0},
        {"impact_cap_bps": -1.0},
        {"adv_window": 0},
    ):
        try:
            PortfolioConfig(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid capacity configuration was accepted: {kwargs}")


def test_event_capacity_charges_impact_and_records_participation() -> None:
    dates = _dates(45)
    frame = pd.DataFrame(
        {
            "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
            "volume": 1_000.0,
        },
        index=dates,
    )
    store = OhlcvStore({"AAA": frame})
    signals = pd.DataFrame(
        [{"signal_date": dates[25], "symbol": "AAA", "trigger": 100.0,
          "stop": 90.0, "score": 1.0}]
    )
    result = run_event_backtest(
        store,
        signals,
        EventConfig(
            strategy="event_capacity",
            slots=2,
            max_hold_days=2,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            capital=100_000.0,
            max_participation_pct=100.0,
            impact_coefficient_bps=25.0,
            adv_window=20,
        ),
        start=dates[20],
        end=dates[-1],
    )
    summary = result.summary()
    assert len(result.trades) == 1
    assert summary["capacity_model_enabled"] is True
    assert summary["market_impact_inr"] > 0.0
    assert 0.0 < summary["max_realized_participation_pct"] <= 100.0
    assert summary["capacity_rejected_entries"] == 0


def test_event_capacity_rejects_entry_instead_of_inventing_partial_trade() -> None:
    dates = _dates(45)
    frame = pd.DataFrame(
        {
            "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
            "volume": 1_000.0,
        },
        index=dates,
    )
    store = OhlcvStore({"AAA": frame})
    signals = pd.DataFrame(
        [{"signal_date": dates[25], "symbol": "AAA", "trigger": 100.0,
          "stop": 90.0, "score": 1.0}]
    )
    result = run_event_backtest(
        store,
        signals,
        EventConfig(
            strategy="event_capacity_reject",
            slots=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            capital=1_000_000.0,
            max_participation_pct=1.0,
            adv_window=20,
        ),
        start=dates[20],
        end=dates[-1],
    )
    assert result.trades.empty
    assert result.summary()["capacity_rejected_entries"] == 1
    assert np.isclose(float(result.nav.iloc[-1]), 1.0)


def test_real_gati_rename_is_one_continuous_entity_position() -> None:
    store = load_all_market_store(["GATI", "ACLGATI"], "2023-10-01", "2024-01-15")
    assert store.identity_by_symbol["GATI"] == store.identity_by_symbol["ACLGATI"]

    result = run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="real_rename",
            rebalance="monthly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
            fractional_shares=True,
        ),
        weight_fn=lambda view: pd.Series({view.eligible[0]: 1.0}),
        universe=_RenameUniverse(
            "2023-11-30", old="GATI", new="ACLGATI"
        ),  # type: ignore[arg-type]
    )

    assert result.trades_detail.empty
    assert len(result.open_positions) == 1
    lot = result.open_positions.iloc[0]
    assert lot["entity_id"] == store.identity_by_symbol["GATI"]
    assert lot["entry_symbol"] == "GATI"
    assert lot["symbol"] == "ACLGATI"


def test_event_aliases_share_the_same_position_cap() -> None:
    dates = _dates(10)
    frame = _flat_frame([100.0] * len(dates))
    store = OhlcvStore(
        {"OLD": frame, "NEW": frame},
        identity_by_symbol={"OLD": "ENTITY-1", "NEW": "ENTITY-1"},
    )
    source = _SpecSignals(
        {(symbol, dates[4]): (100.0, 90.0) for symbol in ("OLD", "NEW")}
    )
    signals = generate_signals(store, source, store.calendar(), min_history=1)
    result = run_event_backtest(
        store,
        signals,
        EventConfig(
            strategy="event_alias",
            entry_valid_days=1,
            max_hold_days=3,
            slots=2,
            max_positions_per_symbol=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
        ),
    )
    assert len(result.trades) == 1
    assert result.config_extra["n_plans_skipped_symbol_cap"] == 1


# --------------------------------------------------------------------------- #
# (d) demo strategies on real repo data
# --------------------------------------------------------------------------- #
def _assert_contract(out: Path, mode: str, expect_trades: bool) -> dict[str, object]:
    for name in ("equity_curve.csv", "trades.csv", "summary.json", "config.json"):
        assert (out / name).exists(), f"missing contract file {name} in {out}"

    equity = pd.read_csv(out / "equity_curve.csv")
    assert tuple(equity.columns) == EQUITY_COLUMNS, equity.columns
    assert len(equity) > 1
    nav = pd.to_numeric(equity["nav"], errors="coerce")
    assert np.isfinite(nav).all(), "NAV contains non-finite values"
    assert (nav > 0).all(), "NAV went non-positive"
    assert np.isclose(float(nav.iloc[0]), 1.0), "NAV must start at 1.0"
    dates = pd.to_datetime(equity["date"])
    assert dates.is_monotonic_increasing and dates.is_unique

    trades = pd.read_csv(out / "trades.csv")
    assert tuple(trades.columns) == TRADE_COLUMNS, trades.columns
    if expect_trades:
        assert len(trades) > 0, "expected at least one trade on real data"
        for col in ("signal_date", "entry_date", "exit_date"):
            parsed = pd.to_datetime(trades[col], errors="coerce")
            assert parsed.notna().all(), f"unparseable dates in {col}"
        assert (pd.to_datetime(trades["entry_date"]) > pd.to_datetime(trades["signal_date"])).all()
        assert (pd.to_datetime(trades["exit_date"]) >= pd.to_datetime(trades["entry_date"])).all()
        assert np.isfinite(pd.to_numeric(trades["net_return_pct"])).all()
        assert (pd.to_numeric(trades["entry_price"]) > 0).all()

    summary = json.loads((out / "summary.json").read_text())
    missing = [k for k in SUMMARY_KEYS if k not in summary]
    assert not missing, f"summary.json missing {missing}"
    assert summary["mode"] == mode
    json.loads((out / "config.json").read_text())
    return summary


def test_demo_event_strategy_on_real_data() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bt_event_"))
    try:
        out = tmp / "event"
        code = run_backtest.main(
            [
                "--mode", "event",
                "--signals", "donchian20_above200",
                "--start", REAL_START,
                "--end", REAL_END,
                "--pit",
                "--no-glitch-filter",
                "--cost-bps", "10",
                "--out", str(out),
            ]
        )
        assert code == 0
        summary = _assert_contract(out, "event", expect_trades=True)
        assert summary["universe"].startswith("pit_nifty500;")
        assert "history>=201d" in summary["universe"]
        assert summary["glitch_filter"] is False
        assert int(summary["n_glitch_excluded"]) == 0
        assert summary["n_trades"] > 0
        assert 0.0 <= float(summary["exposure_avg"]) <= 1.0 + 1e-9
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_demo_portfolio_strategy_on_real_data() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bt_portfolio_"))
    try:
        out = tmp / "portfolio"
        code = run_backtest.main(
            [
                "--mode", "portfolio",
                "--signals", "mom126_top15",
                "--start", REAL_START,
                "--end", REAL_END,
                "--pit",
                "--no-glitch-filter",
                "--cost-bps", "10",
                "--top-n", "15",
                "--rebalance", "monthly",
                "--out", str(out),
            ]
        )
        assert code == 0
        summary = _assert_contract(out, "portfolio", expect_trades=True)
        assert summary["universe"].startswith("pit_nifty500;")
        assert "history>=127d" in summary["universe"]
        assert summary["glitch_filter"] is False
        assert int(summary["n_glitch_excluded"]) == 0
        assert (out / "yearly_returns.csv").exists()
        assert (out / "monthly_returns.csv").exists()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_callable_and_vectorized_donchian_agree_on_real_data() -> None:
    """The per-bar callable and the vectorised builder must be identical."""
    symbols = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC", "SBIN", "TATAMOTORS", "TITAN"]
    store = load_ohlcv(symbols=symbols)
    sessions = store.sessions("2025-01-01", REAL_END)
    slow = generate_signals(
        store, donchian_signal_fn(DONCHIAN), sessions, min_history=DONCHIAN.min_history
    )
    fast = build_donchian_signals(store, sessions)
    key = ["signal_date", "symbol"]
    slow = slow.sort_values(key).reset_index(drop=True)
    fast = fast.sort_values(key).reset_index(drop=True)
    assert len(slow) > 0, "no breakout signals produced on real data"
    pd.testing.assert_frame_equal(slow, fast, check_dtype=False, atol=1e-9)


def test_truncating_the_future_does_not_change_the_past() -> None:
    """The decisive lookahead probe, run on real data.

    If any future information leaked into a decision, physically deleting the
    tail of the dataset would change the earlier results. Both modes are run
    twice — once with data through 2026-07-24, once with the store truncated at
    2025-01-31 — and the overlap must be bit-identical.
    """
    cut, safe = "2025-01-31", pd.Timestamp("2024-12-01")
    full = load_ohlcv(symbols=_PROBE_SYMBOLS)
    short = full.truncate(cut)

    def portfolio(store, end):
        return run_portfolio_backtest(
            store,
            PortfolioConfig(strategy="probe", top_n=5, rebalance="monthly", cost_bps=10.0),
            "2021-06-01", end, rank_fn=momentum_rank_fn(126),
        )

    def event(store, end):
        signals = build_donchian_signals(store, store.sessions("2021-06-01", end))
        return run_event_backtest(
            store, signals, EventConfig(strategy="probe", cost_bps=10.0, slots=5),
            "2021-06-01", end,
        )

    for runner in (portfolio, event):
        long_run, short_run = runner(full, REAL_END), runner(short, cut)
        a = long_run.nav[long_run.nav.index <= safe]
        b = short_run.nav[short_run.nav.index <= safe]
        assert a.index.equals(b.index), "session grids diverged"
        assert len(a) > 500, "probe window too short to be meaningful"
        assert float((a - b).abs().max()) == 0.0, (
            f"{runner.__name__}: removing the future changed the past -> lookahead"
        )

    long_run, short_run = event(full, REAL_END), event(short, cut)
    key = ["symbol", "entry_date", "exit_date"]
    for frame_name in ("trades", "signals"):
        left = getattr(long_run, frame_name)
        right = getattr(short_run, frame_name)
        cols = key if frame_name == "trades" else ["signal_date", "symbol"]
        stamp = "exit_date" if frame_name == "trades" else "signal_date"
        left = left[pd.to_datetime(left[stamp]) <= safe].sort_values(cols).reset_index(drop=True)
        right = right[pd.to_datetime(right[stamp]) <= safe].sort_values(cols).reset_index(drop=True)
        assert len(left) > 0
        pd.testing.assert_frame_equal(left, right, check_dtype=False, atol=1e-9)


def test_yearly_and_monthly_splits_reconcile() -> None:
    """Compounded year splits must reproduce the total return of the curve."""
    store = load_ohlcv(symbols=["RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC"])
    cfg = PortfolioConfig(strategy="splits", rebalance="monthly", top_n=3, cost_bps=10.0)

    def rank_fn(view) -> pd.Series:
        panel = view.panel("close")
        return panel.iloc[-1] / panel.iloc[-64] - 1.0

    result = run_portfolio_backtest(store, cfg, "2021-01-01", REAL_END, rank_fn=rank_fn)
    years = yearly_returns(result.nav)
    months = monthly_returns(result.nav)
    assert list(years.columns) == ["year", "net_return_pct"]
    assert list(months.columns) == ["month", "net_return_pct"]
    total = float(result.nav.iloc[-1] / result.nav.iloc[0])
    from_years = float((1.0 + years["net_return_pct"] / 100.0).prod())
    from_months = float((1.0 + months["net_return_pct"] / 100.0).prod())
    assert np.isclose(from_years, total, rtol=1e-9)
    assert np.isclose(from_months, total, rtol=1e-9)


def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_")]
    failures: list[str] = []
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - test harness reports every failure
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
        else:
            print(f"PASS {name}", flush=True)
    print(f"\n{len(tests) - len(failures)}/{len(tests)} passed")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
