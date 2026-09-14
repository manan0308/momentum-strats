"""Pinned financing arithmetic for ``wf_leverage_ladder``.

A leverage study is arithmetic pretending to be research: if the interest accrues
on the wrong base, or the resize cost lands on the wrong side of the reset, the
equity curve still looks like an equity curve. So every mechanic here is checked
against a closed form written out by hand *before* the loop is allowed to answer:

  * three sessions of pure drift at L=1.25 under 12% funding, where the answer is
    ``L x P x prod(1+r) - (L-1) x P x (1+f/252)^3`` and nothing else;
  * the same three sessions with a month-end reset landing on the third, where
    the resize cost is charged to NAV before the borrowed amount is re-struck;
  * a flat book held for a year, where NAV must be ``(1 - (L-1)f/252)^252``.

Two structural checks protect the rest. At ``L=1`` the ladder must return the
input curve unchanged, to the last bit -- no financing, no resize, no drift. And
at daily cadence with the resize turned off it must agree with
``leap_voltarget.voltarget.lever``, which is separately tested and already
published, so the two independent implementations of "borrow the slice, pay for
it" have to meet.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKTEST))
sys.path.insert(0, str(BACKTEST / "studies"))
sys.path.insert(0, str(BACKTEST / "studies" / "leap_voltarget"))

from wf_leverage_ladder import (  # noqa: E402
    TRADING_DAYS,
    calendar_year_returns,
    cushion_stats,
    lever_constant,
    reset_schedule,
)

TOL = 1e-12


def _returns(values, dates) -> pd.Series:
    return pd.Series(values, index=pd.DatetimeIndex(dates), dtype=float)


# --------------------------------------------------------------------------- #
# 1. three sessions of pure drift, hand-computed
# --------------------------------------------------------------------------- #
def test_three_day_drift_matches_hand_arithmetic():
    """No reset fires, so debt compounds alone and assets ride the book."""
    L, rate, resize_bps = 1.25, 0.12, 15.0
    r = [0.02, -0.03, 0.01]
    # All three sessions sit inside January, so the only month-end is the last
    # session and its reset would execute one session later -- off the end.
    returns = _returns(r, ["2020-01-02", "2020-01-03", "2020-01-06"])

    path = lever_constant(returns, L, rate, cadence="monthly", resize_bps=resize_bps)
    assert len(path.reset_sessions) == 0

    f = rate / TRADING_DAYS
    principal = 1.0 - (L - 1.0) * (resize_bps / 1e4)     # opening trade, paid once
    assets = L * principal * 1.02 * 0.97 * 1.01
    debt = (L - 1.0) * principal * (1.0 + f) ** 3
    expected_nav = assets - debt

    assert path.nav.iloc[-1] == pytest.approx(expected_nav, abs=TOL)
    assert path.cushion.iloc[-1] == pytest.approx(expected_nav / assets, abs=TOL)
    assert path.effective_leverage.iloc[-1] == pytest.approx(assets / expected_nav, abs=TOL)
    # Interest is charged on the debt, never on the assets: three days of it.
    # The series is reported as a fraction of the NAV that paid it, so multiply
    # back through to recover the rupees the closed form describes.
    assert (path.financing_paid * path.nav).sum() == pytest.approx(
        (L - 1.0) * principal * ((1.0 + f) ** 3 - 1.0), abs=TOL
    )
    assert path.resize_cost.sum() == pytest.approx(0.0, abs=TOL)


# --------------------------------------------------------------------------- #
# 2. the same three sessions, with the reset landing on the third
# --------------------------------------------------------------------------- #
def test_reset_charges_the_resize_before_restriking_the_loan():
    L, rate, resize_bps = 1.25, 0.12, 15.0
    returns = _returns([0.02, -0.03, 0.01], ["2020-01-30", "2020-01-31", "2020-02-03"])

    path = lever_constant(returns, L, rate, cadence="monthly", resize_bps=resize_bps)
    # January's last session is 2020-01-31; the reset executes the next session.
    assert list(path.reset_sessions) == [pd.Timestamp("2020-02-03")]

    f = rate / TRADING_DAYS
    principal = 1.0 - (L - 1.0) * (resize_bps / 1e4)
    assets_pre = L * principal * 1.02 * 0.97 * 1.01
    debt = (L - 1.0) * principal * (1.0 + f) ** 3
    nav_pre = assets_pre - debt
    cost = abs(L * nav_pre - assets_pre) * (resize_bps / 1e4)
    expected_nav = nav_pre - cost

    assert path.nav.iloc[-1] == pytest.approx(expected_nav, abs=TOL)
    assert path.resize_cost.iloc[-1] == pytest.approx(cost / expected_nav, abs=TOL)
    # After the reset the cushion is exactly 1/L again, whatever happened before.
    assert path.cushion.iloc[-1] == pytest.approx(1.0 / L, abs=TOL)
    assert path.effective_leverage.iloc[-1] == pytest.approx(L, abs=TOL)


# --------------------------------------------------------------------------- #
# 3. a flat book held for a year is pure financing
# --------------------------------------------------------------------------- #
def test_flat_book_for_a_year_is_the_closed_form():
    L, rate = 1.40, 0.095
    index = pd.bdate_range("2021-01-04", periods=TRADING_DAYS)
    path = lever_constant(_returns(np.zeros(TRADING_DAYS), index), L, rate,
                          cadence="daily", resize_bps=0.0)
    expected = (1.0 - (L - 1.0) * rate / TRADING_DAYS) ** TRADING_DAYS
    assert path.nav.iloc[-1] == pytest.approx(expected, abs=1e-12)
    # 40% borrowed at 9.5% is 3.8% a year, and compounding shaves a basis point.
    assert 1.0 - path.nav.iloc[-1] == pytest.approx(0.03727, abs=5e-5)


# --------------------------------------------------------------------------- #
# 4. L = 1 must be the identity
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("cadence", ["monthly", "daily"])
@pytest.mark.parametrize("rate", [0.0, 0.095, 0.12])
def test_unlevered_reproduces_the_input_exactly(cadence, rate):
    rng = np.random.default_rng(7)
    index = pd.bdate_range("2019-01-01", periods=400)
    returns = _returns(rng.normal(0.0006, 0.013, len(index)), index)
    path = lever_constant(returns, 1.0, rate, cadence=cadence)
    expected = (1.0 + returns).cumprod()
    assert np.abs(path.nav.to_numpy() - expected.to_numpy()).max() < 1e-14
    assert path.financing_paid.sum() == 0.0
    assert path.resize_cost.sum() == 0.0
    assert np.allclose(path.cushion.to_numpy(), 1.0)


# --------------------------------------------------------------------------- #
# 5. daily cadence must agree with the published voltarget implementation
# --------------------------------------------------------------------------- #
def test_daily_cadence_agrees_with_leap_voltarget_lever():
    from voltarget import lever  # noqa: E402  -- backtest/studies/leap_voltarget/

    rng = np.random.default_rng(19)
    index = pd.bdate_range("2018-06-01", periods=500)
    returns = _returns(rng.normal(0.0005, 0.015, len(index)), index)
    L, rate = 1.40, 0.12       # 'mtf' in that module is 12%, which is this cell

    mine = lever_constant(returns, L, rate, cadence="daily", resize_bps=0.0)
    theirs = lever(returns, pd.Series(L, index=index), "mtf")
    # Both charge 15bps on the ₹0.4 borrowed at inception, but they place it
    # differently: this module pays it before the book earns anything, that one
    # subtracts it inside the first session's return. So the two curves are
    # compared from the second session, where every mechanic that matters lives
    # and where both must be an exact cumulative product of L*r - (L-1)*f/252.
    a = (mine.nav / mine.nav.iloc[0]).to_numpy()[1:]
    b = (theirs.nav / theirs.nav.iloc[0]).to_numpy()[1:]
    assert np.abs(a - b).max() < 1e-12

    step = 1.0 + L * returns.to_numpy() - (L - 1.0) * rate / TRADING_DAYS
    assert np.abs(a - np.cumprod(step[1:])).max() < 1e-12


# --------------------------------------------------------------------------- #
# 6. between resets, a falling book levers itself up
# --------------------------------------------------------------------------- #
def test_monthly_leverage_drifts_up_in_a_drawdown():
    L = 1.40
    index = pd.bdate_range("2020-02-03", periods=20)   # one clean month, no reset
    returns = _returns(np.full(len(index), -0.01), index)
    path = lever_constant(returns, L, 0.12, cadence="monthly")
    assert path.effective_leverage.is_monotonic_increasing
    assert path.cushion.is_monotonic_decreasing
    assert path.effective_leverage.iloc[-1] > L
    # Daily resets hold it flat instead.
    daily = lever_constant(returns, L, 0.12, cadence="daily")
    assert np.allclose(daily.effective_leverage.to_numpy(), L, atol=1e-12)


def test_cushion_stats_count_the_near_misses():
    index = pd.bdate_range("2020-01-01", periods=6)
    path = lever_constant(_returns(np.zeros(6), index), 1.25, 0.0, cadence="daily")
    stats = cushion_stats(path)
    assert stats["min_cushion_pct"] == pytest.approx(80.0, abs=1e-6)
    assert stats["days_within_10pp_of_25pct_line"] == 0
    assert stats["days_within_10pp_of_50pct_line"] == 0
    assert stats["breached_25pct_line"] is False
    assert stats["breached_50pct_line"] is False


def test_wipeout_raises_rather_than_compounding_through_zero():
    index = pd.bdate_range("2020-03-02", periods=3)
    returns = _returns([-0.5, -0.5, 0.1], index)
    with pytest.raises(RuntimeError, match="non-positive"):
        lever_constant(returns, 1.40, 0.12, cadence="monthly")


# --------------------------------------------------------------------------- #
# 7. the reporting helpers
# --------------------------------------------------------------------------- #
def test_reset_schedule_lags_each_month_end_by_one_session():
    index = pd.bdate_range("2020-01-01", "2020-03-31")
    monthly = reset_schedule(index, "monthly")
    # Jan and Feb month-ends get a next session; March's does not.
    assert list(monthly) == [pd.Timestamp("2020-02-03"), pd.Timestamp("2020-03-02")]
    assert list(reset_schedule(index, "daily")) == list(index)
    with pytest.raises(ValueError):
        reset_schedule(index, "weekly")


def test_calendar_year_returns_are_first_to_last_within_the_year():
    index = pd.DatetimeIndex(["2020-01-02", "2020-12-31", "2021-01-04", "2021-12-31"])
    nav = pd.Series([1.0, 1.5, 1.5, 1.2], index=index)
    years = calendar_year_returns(nav)
    assert years[2020] == pytest.approx(50.0)
    assert years[2021] == pytest.approx(-20.0)


def test_ladder_refuses_to_delever_or_to_pay_negative_interest():
    index = pd.bdate_range("2020-01-01", periods=5)
    returns = _returns(np.zeros(5), index)
    with pytest.raises(ValueError, match="levers up"):
        lever_constant(returns, 0.9, 0.12)
    with pytest.raises(ValueError, match="non-negative"):
        lever_constant(returns, 1.25, -0.01)
