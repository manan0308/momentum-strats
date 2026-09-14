"""Pinned tests for the weekly Bollinger-extreme rule and its driver.

Run with the rest of the backtest suite from anywhere:

    python3 -m pytest backtest/tests/test_bband_extreme.py -q
    python3 run_tests.py -k backtest

Three things are pinned, and they are the three that would silently change every
number in ``results/reports/BBAND_EXTREME_REPORT.md`` if they drifted:

1. THE ENTRY ARITHMETIC. The band level on a hand-checkable 55-week series, to
   five decimals, so a change of ``ddof``, of ``min_periods``, or of which 55
   closes go into the window fails here rather than in a CAGR nobody can audit.
2. EXIT PRECEDENCE. The spec lists three legs and says the first wins; a week
   that breaches two of them must be booked as the earlier one, because that is
   what the sleeve comparisons count.
3. THE EXECUTION MODEL END TO END, on a synthetic panel built so the answer is
   known by hand: the fill is the NEXT session's open, and a stop that gaps
   through books the loss the gap actually delivered rather than the 20% the
   rule asked for.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from data_api import OhlcvStore, Universe, UniverseSpec  # noqa: E402

from bband_extreme.strategy import BbandConfig, build_panels, simulate  # noqa: E402
from strategies.bollinger_extreme_weekly.strategy import (  # noqa: E402
    META,
    _is_week_end_session,
    bollinger_upper,
    entry_mask,
    exit_reason,
    relative_strength,
    week_end_sessions,
    weekly_closes,
)


# --------------------------------------------------------------------------- #
# 1. entry arithmetic
# --------------------------------------------------------------------------- #
def _weekly_index(n: int) -> pd.DatetimeIndex:
    """``n`` consecutive Fridays starting 2015-01-02."""
    return pd.DatetimeIndex(pd.date_range("2015-01-02", periods=n, freq="W-FRI"))


def test_upper_band_is_the_sample_sd_of_the_last_55_closes() -> None:
    """54 closes at 100 and one at 110 put the 3.7-sigma band at 105.17090.

    Worked by hand: mean = 5510/55 = 100.181818..., sample variance =
    98.181818.../54 = 1.818181..., sd = 1.3483997..., and
    100.181818 + 3.7 * 1.3483997 = 105.1708972. The number is pinned rather
    than recomputed with numpy inside the test, which would only assert that
    pandas agrees with itself.
    """
    closes = pd.Series([100.0] * 54 + [110.0], index=_weekly_index(55))
    upper = bollinger_upper(closes, ma_weeks=55, sd_mult=3.7)
    assert upper.iloc[-1] == pytest.approx(105.1708972, abs=1e-6)
    # One bar short of the window is not scored off a partial history.
    assert np.isnan(upper.iloc[-2])


def test_entry_fires_only_when_the_close_clears_the_band() -> None:
    closes = pd.Series([100.0] * 54 + [110.0], index=_weekly_index(55))
    assert bool(entry_mask(closes, 55, 3.7).iloc[-1]) is True
    # At 8 sigma the same 110 close is an ordinary week: 100.1818 + 8 * 1.3484
    # = 110.969, which 110 does not clear.
    assert bool(entry_mask(closes, 55, 8.0).iloc[-1]) is False


def test_relative_strength_is_the_return_difference() -> None:
    """The reading of "55 RS setting": own 55-week return minus the index's."""
    idx = _weekly_index(60)
    stock = pd.Series(np.linspace(100.0, 200.0, 60), index=idx)
    bench = pd.Series(np.linspace(100.0, 150.0, 60), index=idx)
    rs = relative_strength(stock, bench, rs_weeks=55)
    own = stock.iloc[-1] / stock.iloc[-56] - 1.0
    index_move = bench.iloc[-1] / bench.iloc[-56] - 1.0
    assert rs.iloc[-1] == pytest.approx(own - index_move)


# --------------------------------------------------------------------------- #
# 2. exit precedence
# --------------------------------------------------------------------------- #
def test_initial_stop_wins_when_both_legs_breach() -> None:
    """A week 25% down and below the trend average is an initial stop, not a
    trend stop. The ordering is the spec's and it decides the exit attribution
    the sleeves are compared on."""
    assert exit_reason(75.0, entry_price=100.0, trend_ma=90.0, stop_pct=0.20) == "initial_stop"


def test_each_leg_fires_alone() -> None:
    assert exit_reason(85.0, 100.0, 90.0, 0.20) == "trend_stop"
    assert exit_reason(95.0, 100.0, 90.0, 0.20) is None
    # The ambiguous ATR leg is last: it only decides a week the other two passed.
    assert exit_reason(95.0, 100.0, 90.0, 0.20, chandelier_level=96.0) == "chandelier"
    assert exit_reason(95.0, 100.0, 90.0, 0.20, chandelier_level=94.0) is None


def test_a_missing_trend_average_does_not_exit() -> None:
    """Before the 34-week average exists, the trend leg abstains rather than
    firing on a NaN comparison (which is False in numpy but True under a naive
    ``not close >= ma`` spelling)."""
    assert exit_reason(95.0, 100.0, float("nan"), 0.20) is None
    assert exit_reason(70.0, 100.0, float("nan"), 0.20) == "initial_stop"


# --------------------------------------------------------------------------- #
# 3. the weekly grid
# --------------------------------------------------------------------------- #
def test_week_end_is_the_last_session_not_the_calendar_friday() -> None:
    """A week whose Friday is a holiday ends on the Thursday."""
    sessions = pd.DatetimeIndex(
        [
            "2021-01-04", "2021-01-05", "2021-01-06", "2021-01-07", "2021-01-08",  # full week
            "2021-01-11", "2021-01-12", "2021-01-13", "2021-01-14",                # no Friday
            "2021-01-18", "2021-01-19",
        ]
    )
    ends = week_end_sessions(sessions)
    assert list(ends.strftime("%Y-%m-%d")) == ["2021-01-08", "2021-01-14", "2021-01-19"]


def test_dropin_week_end_uses_the_market_calendar_on_a_friday_holiday() -> None:
    sessions = pd.DatetimeIndex(
        ["2021-01-11", "2021-01-12", "2021-01-13", "2021-01-14", "2021-01-18"]
    )
    assert _is_week_end_session(pd.Timestamp("2021-01-14"), sessions)
    assert not _is_week_end_session(pd.Timestamp("2021-01-13"), sessions)


def test_dropin_signal_cache_keys_every_signal_payload_axis() -> None:
    """Changing stop_pct changes the stop stored in the cached signal frame."""
    assert META["signal_axes"] == ["ma_weeks", "sd_mult", "stop_pct"]


def test_a_hole_is_filled_but_a_dead_symbol_is_not_carried_forward() -> None:
    """The two halves of the same rule.

    A symbol that missed the exact week-end session but traded earlier in the
    week keeps its last print -- otherwise ordinary interior holes would delete
    weeks from a live name's average. A symbol that has stopped printing gets
    nothing, because forward-filling past its last bar would let it be held
    forever at a frozen mark, which is how a delisting turns into a free option.
    """
    idx = pd.bdate_range("2021-01-04", periods=15)      # Jan 4 .. Jan 22
    hole = [100.0] * 15
    hole[9] = np.nan                                    # Jan 15, a week-end session
    dead = [100.0] * 10 + [np.nan] * 5                  # last print Jan 15
    weekly = weekly_closes(
        pd.DataFrame({"HOLE": hole, "DEAD": dead}, index=idx), week_end_sessions(idx)
    )
    assert weekly["HOLE"].notna().all()
    assert weekly["HOLE"].iloc[1] == 100.0              # carried from Jan 14
    assert weekly["DEAD"].notna().sum() == 2            # the two weeks it traded
    assert bool(weekly["DEAD"].isna().iloc[-1])


# --------------------------------------------------------------------------- #
# 4. the execution model, end to end on a hand-built panel
# --------------------------------------------------------------------------- #
WEEKS = 70
ENTRY_WEEK = 60          # the week whose close fires the signal
CRASH_WEEK = 62          # the week whose close breaches the 20% stop
GAP_OPEN = 60.0          # the Monday after it opens far below the stop level


def _synthetic_bundle():
    """One symbol whose story is known in advance.

    Weeks 0-59 alternate 99/101, so the 55-week band sits near 103.7. Week 60
    closes at 130 and fires. Week 61 trades flat at 130 (the entry week). Week
    62 closes at 100, which is below 0.8 * 130 = 104, so the initial stop fires.
    The Monday of week 63 opens at 60 -- a gap the rule never asked for and the
    fill has to take.
    """
    sessions = pd.bdate_range("2020-01-06", periods=WEEKS * 5)
    levels = []
    for w in range(WEEKS):
        if w < ENTRY_WEEK:
            levels.append(99.0 if w % 2 else 101.0)
        elif w < CRASH_WEEK:
            levels.append(130.0)
        else:
            levels.append(100.0)
    close = np.repeat(np.array(levels), 5)
    open_ = close.copy()
    # the gap: the first session of the week after the stop week
    gap_at = (CRASH_WEEK + 1) * 5
    open_[gap_at] = GAP_OPEN
    close[gap_at] = GAP_OPEN
    frame = pd.DataFrame(
        {
            "open": open_,
            "high": np.maximum(open_, close),
            "low": np.minimum(open_, close),
            "close": close,
            "volume": 1e6,
        },
        index=sessions,
    )
    # A second, inert name so the panel is not a single column.
    flat = frame.copy()
    for col in ("open", "high", "low", "close"):
        flat[col] = 50.0
    store = OhlcvStore({"AAA": frame, "FLAT": flat})
    gate = Universe(store, UniverseSpec())

    class _Bundle:
        pass

    bundle = _Bundle()
    bundle.store = store
    bundle.universe = gate
    bench = pd.Series(1000.0, index=sessions)
    return bundle, bench, sessions


def test_fill_is_the_next_open_and_a_gapped_stop_books_the_gap() -> None:
    bundle, bench, sessions = _synthetic_bundle()
    panels = build_panels(bundle, bench)
    cfg = BbandConfig(label="test", slots=5)
    result, _ = simulate(panels, cfg, sessions[56 * 5], sessions[-1])

    trades = result.trades_detail
    trade = trades[trades["symbol"] == "AAA"]
    assert len(trade) == 1, f"expected one AAA trade, got {len(trade)}"
    row = trade.iloc[0]

    # Entry: the signal is week 60's close, the fill is the FIRST session of
    # week 61 -- not week 60's close, which the decision already used.
    assert row["signal_date"] == str(sessions[ENTRY_WEEK * 5 + 4].date())
    assert row["entry_date"] == str(sessions[(ENTRY_WEEK + 1) * 5].date())
    assert float(row["entry_price"]) == pytest.approx(130.0 * 1.0005, rel=1e-9)

    # Exit: week 62's close of 100 is under 0.8 * 130.065 = 104.05, so the
    # initial stop fires and the fill is the next session's open of 60.
    assert row["exit_reason"] == "initial_stop"
    assert row["exit_date"] == str(sessions[(CRASH_WEEK + 1) * 5].date())
    assert float(row["exit_price"]) == pytest.approx(GAP_OPEN * 0.9995, rel=1e-9)

    # The honest part: the rule asked for -20% and the market delivered -54%.
    assert float(row["net_return_pct"]) < -50.0


def test_the_trend_stop_fires_when_the_initial_stop_does_not() -> None:
    """Same panel, a 60% initial stop the crash never reaches. The 34-week
    average is still near 101, so week 62's close of 100 exits on the trend leg
    instead -- the same week, a different attribution."""
    bundle, bench, sessions = _synthetic_bundle()
    panels = build_panels(bundle, bench)
    cfg = BbandConfig(label="test", slots=5, stop_pct=0.60)
    result, _ = simulate(panels, cfg, sessions[56 * 5], sessions[-1])
    trade = result.trades_detail[result.trades_detail["symbol"] == "AAA"].iloc[0]
    assert trade["exit_reason"] == "trend_stop"
    assert trade["exit_date"] == str(sessions[(CRASH_WEEK + 1) * 5].date())


def test_fixed_rupee_sizing_ignores_nav_growth() -> None:
    """The literal spec: every entry is 4% of the ORIGINAL capital. On this
    panel that is exactly ₹40,000 of a ₹10,00,000 book, whatever NAV has done
    since."""
    bundle, bench, sessions = _synthetic_bundle()
    panels = build_panels(bundle, bench)
    cfg = BbandConfig(label="test", slots=5)
    result, _ = simulate(panels, cfg, sessions[56 * 5], sessions[-1])
    notional = result.trades_detail["entry_notional_inr"].astype(float)
    assert np.allclose(notional.to_numpy(), 0.04 * cfg.capital)
