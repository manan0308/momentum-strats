#!/usr/bin/env python3
"""Tests for the fast-reversion / changepoint-blend harness.

Runnable either way::

    python3 tests/test_fastrev.py
    pytest tests/test_fastrev.py

The synthetic tests pin the three things that could silently make this study
worthless: the fast score really does rank oversold-inside-an-uptrend (and
refuses everything below the trend gate), the book rule's exits actually fire,
and nothing anywhere reads a bar dated after the decision date. The end-to-end
test runs a deliberately small sweep on the real PIT price package and checks
the output contract.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

_LEAP_DIR = Path(__file__).resolve().parent.parent
_BACKTEST_DIR = _LEAP_DIR.parents[1]
for _p in (str(_BACKTEST_DIR), str(_LEAP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from data_api import OhlcvStore  # noqa: E402
from engine import MarketView  # noqa: E402
from sleeves import (  # noqa: E402
    RevCrossSection,
    RevParams,
    RevSectionCache,
    _sessions_since,
    blend_weight_fn,
    build_cpd_gate,
    compute_rev_cross_section,
    cpd_score,
    reversion_weight_fn,
)
from wf_family import ScheduledParams  # noqa: E402
from wf_fastrev import LeapParams, build_grid, scheduled_weight_fn, trade_diagnosis  # noqa: E402
from wf_rotate3 import Rotate3Params  # noqa: E402


# --------------------------------------------------------------------------- #
# synthetic panels
# --------------------------------------------------------------------------- #
def _frame(close: np.ndarray, dates: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": close,
            "high": close * 1.001,
            "low": close * 0.999,
            "close": close,
            "volume": np.full(len(close), 1e7),
        },
        index=dates,
    )


def _dip_store(n_symbols: int = 8, n_days: int = 500, drift: float = 0.0015) -> OhlcvStore:
    """Eight strong uptrends; SYM07 just dipped hardest, SYM00 not at all.

    The dip is applied over the final ten bars as a linear ramp down to
    ``1 - 0.01 * i``, so both the 5- and the 10-session return fall monotonically
    in the symbol index while every name stays comfortably above its EMA200.
    """
    dates = pd.bdate_range("2020-01-01", periods=n_days)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(n_symbols):
        close = 100.0 * np.power(1.0 + drift, np.arange(n_days, dtype=float))
        ramp = np.linspace(0.0, 0.01 * i, 10)
        close[-10:] = close[-10:] * (1.0 - ramp)
        frames[f"SYM{i:02d}"] = _frame(close, dates)
    return OhlcvStore(frames)


def _view(store: OhlcvStore, offset: int = -1) -> MarketView:
    calendar = store.calendar()
    return MarketView(store, calendar[offset], store.symbols, calendar=calendar)


class _StubView:
    """Minimal stand-in so book-rule tests can script the cross-section."""

    def __init__(self, as_of: pd.Timestamp, eligible: list[str]) -> None:
        self.as_of = pd.Timestamp(as_of)
        self.eligible = eligible


class _StubCache:
    """Serves a scripted section per date, so only the book rule is under test."""

    def __init__(self, sections: dict[pd.Timestamp, RevCrossSection]) -> None:
        self._sections = sections

    def section(self, view: _StubView) -> RevCrossSection:
        return self._sections[view.as_of]


def _section(
    weakness: dict[str, float], ret10: dict[str, float], gated: set[str]
) -> RevCrossSection:
    names = sorted(set(weakness) | set(ret10) | gated)
    return RevCrossSection(
        weakness=pd.Series(weakness, dtype=float).sort_values(ascending=False),
        ret10=pd.Series(ret10, dtype=float).reindex(names),
        gate=pd.Series({n: n in gated for n in names}, dtype=bool),
        eligible=tuple(names),
    )


# --------------------------------------------------------------------------- #
# the fast score
# --------------------------------------------------------------------------- #
def test_fast_score_ranks_the_deepest_dip_inside_an_uptrend_first() -> None:
    store = _dip_store()
    section = compute_rev_cross_section(_view(store), tuple(store.symbols))
    assert not section.empty
    # Every name is in an uptrend, so the gate must pass all eight.
    assert bool(section.gate.all()), "the trend gate rejected a name that is above its EMA200"
    assert list(section.weakness.index[:3]) == ["SYM07", "SYM06", "SYM05"]
    assert section.weakness.index[-1] == "SYM00"
    # Weakness must be monotone in the dip depth, not merely correctly ordered
    # at the ends.
    ordered = [float(section.weakness[f"SYM{i:02d}"]) for i in range(8)]
    assert all(a < b for a, b in zip(ordered, ordered[1:]))


def test_fast_score_refuses_names_below_the_slow_trend_gate() -> None:
    """A crashing stock is the most oversold name in the panel and must be skipped."""
    dates = pd.bdate_range("2020-01-01", periods=500)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(4):
        close = 100.0 * np.power(1.0015, np.arange(500, dtype=float))
        close[-10:] = close[-10:] * (1.0 - np.linspace(0.0, 0.01 * i, 10))
        frames[f"UP{i:02d}"] = _frame(close, dates)
    for i in range(2):
        close = 100.0 * np.power(0.999, np.arange(500, dtype=float))
        close[-10:] = close[-10:] * (1.0 - np.linspace(0.0, 0.25, 10))
        frames[f"DOWN{i:02d}"] = _frame(close, dates)
    store = OhlcvStore(frames)
    section = compute_rev_cross_section(_view(store), tuple(store.symbols))
    assert not any(s.startswith("DOWN") for s in section.weakness.index)
    assert set(section.weakness.index) == {"UP00", "UP01", "UP02", "UP03"}
    assert section.weakness.index[0] == "UP03"


def test_fast_score_cannot_see_past_its_as_of_date() -> None:
    """Truncating the store after the decision date must not move the ranking."""
    store = _dip_store(n_days=600)
    calendar = store.calendar()
    date = calendar[400]
    full = compute_rev_cross_section(
        MarketView(store, date, store.symbols, calendar=calendar), tuple(store.symbols)
    )
    cut = store.truncate(date)
    truncated = compute_rev_cross_section(
        MarketView(cut, date, cut.symbols, calendar=cut.calendar()), tuple(cut.symbols)
    )
    assert list(full.weakness.index) == list(truncated.weakness.index)
    assert np.allclose(full.weakness.to_numpy(), truncated.weakness.to_numpy())


def test_rev_weight_fn_cannot_see_past_its_as_of_date() -> None:
    store = _dip_store(n_days=600)
    calendar = store.calendar()
    date = calendar[400]
    params = RevParams(n_rev=3, max_hold=5)
    full = reversion_weight_fn(params, RevSectionCache(), calendar)(
        MarketView(store, date, store.symbols, calendar=calendar)
    )
    cut = store.truncate(date)
    truncated = reversion_weight_fn(params, RevSectionCache(), cut.calendar())(
        MarketView(cut, date, cut.symbols, calendar=cut.calendar())
    )
    assert sorted(full.index) == sorted(truncated.index)


def test_rev_weight_fn_holds_a_short_book_in_cash() -> None:
    """Two candidates for a five-name book means 2/5 invested, not 1/2 each."""
    store = _dip_store(n_symbols=2)
    weights = reversion_weight_fn(RevParams(n_rev=5, max_hold=5), RevSectionCache(),
                                  store.calendar())(_view(store))
    assert len(weights) == 2
    assert np.isclose(weights.sum(), 2.0 / 5.0)


def test_rev_section_cache_rejects_a_changed_eligible_set() -> None:
    store = _dip_store()
    cache = RevSectionCache()
    calendar = store.calendar()
    date = calendar[-1]
    fn = reversion_weight_fn(RevParams(n_rev=3, max_hold=5), cache, calendar)
    fn(MarketView(store, date, store.symbols, calendar=calendar))
    try:
        fn(MarketView(store, date, store.symbols[:4], calendar=calendar))
    except RuntimeError:
        return
    raise AssertionError("cache served a section computed for a different universe")


def test_rev_section_cache_reuses_a_date_across_params() -> None:
    store = _dip_store()
    cache = RevSectionCache()
    calendar = store.calendar()
    view = _view(store)
    a = reversion_weight_fn(RevParams(n_rev=2, max_hold=5), cache, calendar)(view)
    b = reversion_weight_fn(RevParams(n_rev=4, max_hold=10), cache, calendar)(view)
    assert cache.misses == 1 and cache.hits == 1
    assert len(a) == 2 and len(b) == 4


# --------------------------------------------------------------------------- #
# the book rule
# --------------------------------------------------------------------------- #
def test_sessions_since_counts_trading_sessions_only() -> None:
    calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-06", periods=10))
    assert _sessions_since(calendar, calendar[0], calendar[0]) == 0
    assert _sessions_since(calendar, calendar[0], calendar[1]) == 1
    # Friday to the following Monday is one session, not three days.
    assert _sessions_since(calendar, calendar[4], calendar[5]) == 1
    assert _sessions_since(calendar, calendar[0], calendar[9]) == 9


def test_book_retires_a_holding_once_max_hold_sessions_pass() -> None:
    """The deepest dip stays the top pick throughout, so only age can remove it."""
    calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-06", periods=12))
    weakness = {"A": 3.0, "B": 2.0, "C": 1.0}
    ret10 = {"A": -0.10, "B": -0.08, "C": -0.05}
    gated = {"A", "B", "C"}
    sections = {d: _section(weakness, ret10, gated) for d in calendar}
    fn = reversion_weight_fn(RevParams(n_rev=1, max_hold=5), _StubCache(sections), calendar)

    books = [sorted(fn(_StubView(d, list(gated))).index) for d in calendar]
    assert books[0] == ["A"]
    assert all(b == ["A"] for b in books[:5]), "A left before its five sessions were up"
    # Session 5 is the first call at which A is five sessions old: it must be
    # retired AND barred from the same call's refill, so B takes the slot.
    assert books[5] == ["B"], f"max_hold did not bind: {books[5]}"
    # B is now a legitimate holding of its own, so A does not simply barge back
    # in the moment its bar lifts - it waits for B to age out in turn.
    assert books[6] == ["B"]
    assert books[10] == ["A"], f"A never returned after B aged out: {books[10]}"


def test_book_retires_a_holding_when_the_snapback_completes() -> None:
    calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-06", periods=3))
    gated = {"A", "B"}
    sections = {
        calendar[0]: _section({"A": 2.0, "B": 1.0}, {"A": -0.09, "B": -0.04}, gated),
        # A's ten-session return has turned positive: the reversion it was bought
        # for has been paid out, so it leaves even though it is only one session old.
        calendar[1]: _section({"A": 2.0, "B": 1.0}, {"A": 0.03, "B": -0.04}, gated),
        calendar[2]: _section({"A": 2.0, "B": 1.0}, {"A": -0.02, "B": -0.04}, gated),
    }
    fn = reversion_weight_fn(RevParams(n_rev=1, max_hold=20), _StubCache(sections), calendar)
    assert sorted(fn(_StubView(calendar[0], list(gated))).index) == ["A"]
    assert sorted(fn(_StubView(calendar[1], list(gated))).index) == ["B"]


def test_book_retires_a_holding_when_the_trend_gate_breaks() -> None:
    calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-06", periods=2))
    sections = {
        calendar[0]: _section({"A": 2.0, "B": 1.0}, {"A": -0.09, "B": -0.04}, {"A", "B"}),
        # A fell through its EMA200, so it is no longer a dip inside an uptrend.
        calendar[1]: _section({"B": 1.0}, {"A": -0.15, "B": -0.04}, {"B"}),
    }
    fn = reversion_weight_fn(RevParams(n_rev=1, max_hold=20), _StubCache(sections), calendar)
    assert sorted(fn(_StubView(calendar[0], ["A", "B"])).index) == ["A"]
    assert sorted(fn(_StubView(calendar[1], ["B"])).index) == ["B"]


def test_walkforward_fold_boundary_preserves_fast_sleeve_incumbent() -> None:
    """A new fold must not erase the live entry-age/holding book."""
    calendar = pd.DatetimeIndex(pd.bdate_range("2024-12-30", periods=3))
    gated = {"A", "B"}
    sections = {
        calendar[0]: _section({"A": 2.0, "B": 1.0}, {"A": -0.1, "B": -0.1}, gated),
        # B becomes the best fresh candidate on the first date of fold two. A
        # should nevertheless remain because its live reversion lot has neither
        # completed, broken trend, nor reached max_hold.
        calendar[1]: _section({"B": 3.0, "A": 1.0}, {"A": -0.1, "B": -0.1}, gated),
        calendar[2]: _section({"B": 3.0, "A": 1.0}, {"A": -0.1, "B": -0.1}, gated),
    }
    params = LeapParams(rev=RevParams(n_rev=1, max_hold=20), w_rev=1.0)
    schedule = [
        ScheduledParams(params, calendar[0], calendar[0]),
        ScheduledParams(params, calendar[1], calendar[-1]),
    ]

    class _Caches:
        rev = _StubCache(sections)
        rot = object()

    callback = scheduled_weight_fn(
        schedule,
        _Caches(),
        calendar,
        Rotate3Params(keep_rank=40, max_keep=5, book=10),
        object(),
    )
    assert list(callback(_StubView(calendar[0], list(gated))).index) == ["A"]
    assert list(callback(_StubView(calendar[1], list(gated))).index) == ["A"]


# --------------------------------------------------------------------------- #
# changepoint gate
# --------------------------------------------------------------------------- #
def test_cpd_score_is_causal() -> None:
    """The score at t must be identical whether or not the future exists."""
    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2020-01-01", periods=400)
    returns = pd.Series(rng.normal(0.0, 0.01, len(dates)), index=dates)
    full = cpd_score(returns, 63)
    for cut in (dates[200], dates[300]):
        truncated = cpd_score(returns.loc[:cut], 63)
        assert np.isclose(float(full.loc[cut]), float(truncated.loc[cut]))


def test_cpd_score_rises_at_a_regime_break() -> None:
    dates = pd.bdate_range("2020-01-01", periods=300)
    returns = pd.Series(0.0005, index=dates)
    returns.iloc[200:] = -0.004  # the regime flips from grind-up to sell-off
    returns += pd.Series(
        np.random.default_rng(1).normal(0.0, 0.0005, len(dates)), index=dates
    )
    score = cpd_score(returns, 42)
    calm = float(score.iloc[150])
    broken = float(score.iloc[210])
    assert broken > calm, f"cpd did not react to the break: {calm:.3f} -> {broken:.3f}"
    assert 0.0 <= broken < 1.0


def test_cpd_gate_state_reads_only_past_severity() -> None:
    dates = pd.bdate_range("2015-01-01", periods=1500)
    rng = np.random.default_rng(2)
    close = pd.Series(100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, len(dates))), index=dates)
    gate = build_cpd_gate(close, lookback=63, quantile=0.8, w_low=0.2, w_high=0.6)
    cut = dates[1200]
    truncated = build_cpd_gate(close.loc[:cut], lookback=63, quantile=0.8, w_low=0.2, w_high=0.6)
    assert gate.state_on(cut) == truncated.state_on(cut)
    w, fired = gate.state_on(cut)
    assert w in (0.2, 0.6)
    assert (w == 0.6) == fired


def test_cpd_gate_fires_on_a_reasonable_fraction_of_dates() -> None:
    """A quantile threshold must fire near 1 - q of the time, or it is inert."""
    dates = pd.bdate_range("2012-01-01", periods=2500)
    rng = np.random.default_rng(3)
    close = pd.Series(100.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.01, len(dates))), index=dates)
    gate = build_cpd_gate(close, lookback=63, quantile=0.8, w_low=0.2, w_high=0.6)
    trace = gate.trace(pd.DatetimeIndex(dates[1500:]))
    share = float(trace["fired"].mean())
    assert 0.05 < share < 0.45, f"gate fired on {share:.1%} of dates"


# --------------------------------------------------------------------------- #
# blend
# --------------------------------------------------------------------------- #
def test_blend_is_the_convex_mix_and_nets_overlapping_names() -> None:
    fast = lambda _v: pd.Series({"A": 0.5, "B": 0.5})  # noqa: E731
    slow = lambda _v: pd.Series({"B": 0.5, "C": 0.5})  # noqa: E731
    out = blend_weight_fn(fast, slow, w_rev=0.4)(_StubView(pd.Timestamp("2020-01-01"), []))
    assert np.isclose(out["A"], 0.4 * 0.5)
    assert np.isclose(out["B"], 0.4 * 0.5 + 0.6 * 0.5)
    assert np.isclose(out["C"], 0.6 * 0.5)
    assert np.isclose(out.sum(), 1.0)


def test_blend_never_exceeds_full_investment_with_short_sleeves() -> None:
    fast = lambda _v: pd.Series({"A": 0.2})  # noqa: E731
    slow = lambda _v: pd.Series(dtype=float)  # noqa: E731
    out = blend_weight_fn(fast, slow, w_rev=0.4)(_StubView(pd.Timestamp("2020-01-01"), []))
    assert np.isclose(out.sum(), 0.4 * 0.2)


def test_blend_evaluates_both_sleeves_even_at_zero_weight() -> None:
    """The unweighted sleeve carries a book; skipping its call would stale it."""
    calls = {"fast": 0, "slow": 0}

    def fast(_v):
        calls["fast"] += 1
        return pd.Series({"A": 1.0})

    def slow(_v):
        calls["slow"] += 1
        return pd.Series({"B": 1.0})

    blend_weight_fn(fast, slow, w_rev=0.0)(_StubView(pd.Timestamp("2020-01-01"), []))
    assert calls == {"fast": 1, "slow": 1}


def test_blend_requires_exactly_one_source_of_the_mix() -> None:
    fast = lambda _v: pd.Series(dtype=float)  # noqa: E731
    gate = build_cpd_gate(
        pd.Series(100.0, index=pd.bdate_range("2020-01-01", periods=400)),
        lookback=21, quantile=0.8, w_low=0.2, w_high=0.6,
    )
    for kwargs in ({}, {"w_rev": 0.3, "gate": gate}):
        try:
            blend_weight_fn(fast, fast, **kwargs)
        except ValueError:
            continue
        raise AssertionError(f"blend accepted {kwargs}")


# --------------------------------------------------------------------------- #
# grid and diagnostics
# --------------------------------------------------------------------------- #
def test_build_grid_matches_what_each_mode_claims_to_search() -> None:
    rev = build_grid("rev", [5, 10], [5, 10], [0.2], [21], [0.7])
    assert len(rev) == 4 and {p.w_rev for p in rev} == {1.0}
    rot = build_grid("rot", [5], [5], [0.2], [21], [0.7])
    assert len(rot) == 1 and rot[0].w_rev == 0.0
    static = build_grid("blend-static", [5, 10], [5, 10], [0.2, 0.4], [21], [0.7])
    assert len(static) == 8 and {p.w_rev for p in static} == {0.2, 0.4}
    cpd = build_grid("blend-cpd", [5, 10], [5, 10], [0.2], [21, 63], [0.7, 0.85])
    assert len(cpd) == 16 and all(p.w_rev is None for p in cpd)
    assert {p.cpd_lookback for p in cpd} == {21, 63}


def test_leap_params_rejects_a_double_specified_mix() -> None:
    for kwargs in ({}, {"w_rev": 0.3, "cpd_lookback": 21, "cpd_quantile": 0.8}):
        try:
            LeapParams(rev=RevParams(n_rev=5, max_hold=5), **kwargs)
        except ValueError:
            continue
        raise AssertionError(f"LeapParams accepted {kwargs}")


def test_trade_diagnosis_reports_the_numbers_it_claims() -> None:
    trades = pd.DataFrame(
        {"net_return_pct": [10.0, -5.0, 4.0, -1.0], "hold_sessions": [5, 5, 10, 10]}
    )
    stats = trade_diagnosis(trades)
    assert stats["n_trades"] == 4
    assert np.isclose(stats["win_rate_pct"], 50.0)
    assert np.isclose(stats["avg_win_pct"], 7.0)
    assert np.isclose(stats["avg_loss_pct"], -3.0)
    assert np.isclose(stats["profit_factor"], round(14.0 / 6.0, 3))
    assert np.isclose(stats["avg_hold_sessions"], 7.5)
    assert trade_diagnosis(pd.DataFrame())["n_trades"] == 0


# --------------------------------------------------------------------------- #
# end to end
# --------------------------------------------------------------------------- #
def test_extending_the_window_does_not_change_the_past_on_real_data() -> None:
    """The strongest no-lookahead check available: run the same config twice.

    Once ending 2016-06-30 and once ending 2016-12-31. If anything in the
    sleeves, the caches, the changepoint gate or the universe screen could see
    forward, the longer run's NAV would differ from the shorter one's over the
    span they share. Compared only up to the shorter window's final ISO week,
    because the last rebalance date of a window is by definition that window's
    last session and so legitimately differs between the two.
    """
    from data_api import Universe, UniverseSpec, load_index, load_pit_membership
    from wf_fastrev import GateFactory, LeapParams, run_combo
    from wf_ram15 import RunSettings, load_pit_price_store
    from wf_rotate3 import Rotate3Params, ScoreCache
    from sleeves import SleeveCaches

    membership = load_pit_membership()
    store, _ = load_pit_price_store(membership.symbols, "2012-01-01", "2016-12-31")
    universe = Universe(
        store,
        UniverseSpec(pit_nifty500=True, min_turnover_cr=1.0, turnover_window=63),
        membership=membership,
    )
    calendar = store.calendar()
    settings = RunSettings(rebalance="weekly", cost_model="groww", cost_bps=10.0,
                           slippage_bps=5.0, capital=1_000_000.0)
    gates = GateFactory(index_close=load_index("NIFTY500")["close"], w_low=0.2, w_high=0.6)
    rot_params = Rotate3Params(keep_rank=40, max_keep=5, book=10)
    params = LeapParams(rev=RevParams(n_rev=5, max_hold=10), cpd_lookback=63,
                        cpd_quantile=0.8)

    start = pd.Timestamp("2015-01-01")
    navs = []
    for end in (pd.Timestamp("2016-06-30"), pd.Timestamp("2016-12-31")):
        # A FRESH cache per run: sharing one would make the test tautological,
        # since the second run would simply be handed the first run's numbers.
        caches = SleeveCaches(rev=RevSectionCache(), rot=ScoreCache())
        navs.append(
            run_combo(store, universe, params, start, end, settings, caches,
                      calendar, rot_params, gates).nav
        )
    short, long = navs
    # Drop the shorter run's final week: its last session is a rebalance date
    # there and an ordinary session in the longer run.
    cutoff = short.index[-1] - pd.Timedelta(days=7)
    a = short.loc[:cutoff]
    b = long.reindex(a.index)
    assert len(a) > 300, f"too short a comparison to mean anything: {len(a)} sessions"
    assert b.notna().all(), "the longer run is missing sessions the shorter one had"
    worst = float((a / b - 1.0).abs().max())
    assert worst < 1e-9, f"extending the window changed the past by {worst:.2e}"



def test_walkforward_end_to_end_on_real_data() -> None:
    """Two combos, two folds, real PIT prices: check the run contract."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "wf"
        proc = subprocess.run(
            [
                sys.executable, str(_LEAP_DIR / "wf_fastrev.py"),
                "--mode", "blend-static",
                "--n-rev", "5",
                "--max-hold", "5",
                "--w-rev", "0.2,0.4",
                "--train-start", "2014-01-01",
                "--first-test-start", "2017-01-01",
                "--end", "2018-12-31",
                "--no-full-reference",
                "--out", str(out),
            ],
            capture_output=True, text=True, timeout=3600,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

        folds = pd.read_csv(out / "folds.csv")
        assert len(folds) == 2
        assert set(folds["w_rev"]) <= {0.2, 0.4}
        assert folds["test_start"].tolist() == ["2017-01-01", "2018-01-01"]
        assert (folds["oos_turnover_annual"] > 0.0).all()

        curve = pd.read_csv(out / "equity_curve.csv", parse_dates=["date"])
        assert list(curve.columns) == ["date", "nav"]
        assert curve["date"].is_monotonic_increasing
        assert curve["date"].is_unique
        assert np.isfinite(curve["nav"]).all()
        assert (curve["nav"] > 0.0).all()
        assert np.isclose(float(curve["nav"].iloc[0]), 1.0)

        gross = pd.read_csv(out / "equity_curve_gross.csv", parse_dates=["date"])
        assert len(gross) == len(curve)

        summary = json.loads((out / "summary.json").read_text())
        assert summary["n_folds"] == 2
        assert summary["mode"] == "portfolio-walkforward"
        assert summary["sleeve_mode"] == "blend-static"
        assert summary["sharpe"] is not None
        assert summary["turnover_annual_oos_mean"] > 0.0
        # Friction can only subtract, so the gross curve must lead the net one.
        assert summary["cost_drag_pct_per_year"] > 0.0
        assert summary["trade_diagnosis"]["n_trades"] > 0


def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_")]
    failures: list[str] = []
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - report every failure, not the first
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
