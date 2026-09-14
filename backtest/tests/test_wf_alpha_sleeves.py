"""Pinned rows for every scorer in ``wf_alpha_sleeves``, plus the causality check.

Each sleeve here is a formula copied out of a paper, and a formula copied wrong
would still produce a plausible-looking equity curve. So every scorer is fed a
cross-section whose answer was worked out by hand before the code ran:

  * the frog-in-the-pan ID of a series with a known count of up and down days,
  * a stock built as ``alpha + beta * market + e`` where ``e`` is constructed
    orthogonal to the regressors, so OLS must return that ``e`` exactly,
  * the echo and the 6-2 leg read off two pinned prices,
  * inverse-vol weights at a cap that binds and a cap that does not,
  * a turn-of-month schedule over a calendar whose month boundaries are known.

The last test is the one that protects everything else: features computed at a
date must not move when the future is rewritten.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

BACKTEST = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKTEST))
sys.path.insert(0, str(BACKTEST / "studies"))

from engine import MarketView, OhlcvStore  # noqa: E402
from wf_alpha_sleeves import (  # noqa: E402
    BLOCK,
    EchoParams,
    Features,
    FipParams,
    LowVolScaledParams,
    ResidualParams,
    TomParams,
    apply_exposure,
    compute_features,
    echo_weights,
    fip_weights,
    information_discreteness,
    lowvol_volscaled_weights,
    residual_momentum,
    residual_weights,
    turn_of_month_exposure,
)

TOL = 1e-9


def _price_frame(returns: np.ndarray, symbol: str = "AAA") -> pd.DataFrame:
    """A price column whose successive returns are exactly ``returns``."""
    prices = 100.0 * np.cumprod(np.concatenate([[1.0], 1.0 + returns]))
    index = pd.bdate_range("2015-01-01", periods=len(prices))
    return pd.DataFrame({symbol: prices}, index=index)


# --------------------------------------------------------------------------- #
# 1. frog in the pan -- Da, Gurun & Warachka (2014)
# --------------------------------------------------------------------------- #
def test_information_discreteness_hand_counted() -> None:
    """231 formation days: 150 up, 60 down, 21 flat, and the total return positive.

    ID = sign(PRET) x (%neg - %pos) = +1 x (60 - 150) / 231 = -0.38961...
    """
    n = 320
    rets = np.zeros(n - 1)
    # The 12-1 window is exactly returns at positions -252..-22 of the window.
    slice_start, slice_end = n - 252, n - 21          # rows [68, 299) of the frame
    pattern = np.concatenate([
        np.full(150, 0.01), np.full(60, -0.01), np.zeros(21),
    ])
    assert len(pattern) == slice_end - slice_start == 231
    rets[slice_start - 1 : slice_end - 1] = pattern   # returns frame is shifted by one

    window = _price_frame(rets)
    mom = window.iloc[-1 - 21] / window.iloc[-1 - 252] - 1.0
    assert float(mom.iloc[0]) > 0.0, "the pinned sign of PRET"

    ident = information_discreteness(window, mom)
    assert float(ident.iloc[0]) == np.float64(-90.0 / 231.0)


def test_fip_keeps_the_smooth_names_and_the_diagnostic_mirrors_it() -> None:
    """Same momentum pool; the filter picks by ID and the two sides are disjoint."""
    names = [f"S{i}" for i in range(8)]
    f = Features(
        eligible=tuple(names),
        mom=pd.Series([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2], index=names),
        vol=pd.Series([0.01] * 4 + [0.09] * 4, index=names),   # calm half = S0..S3
        echo=pd.Series(dtype=float),
        recent=pd.Series(dtype=float),
        fip_id=pd.Series([0.30, -0.20, 0.10, -0.40, 0.0, 0.0, 0.0, 0.0], index=names),
        resid_sum=pd.Series(dtype=float),
        resid_t=pd.Series(dtype=float),
        n_resid=0,
    )
    smooth = fip_weights(f, FipParams(pool_n=4, top_n=2, side="continuous"))
    jumpy = fip_weights(f, FipParams(pool_n=4, top_n=2, side="discrete"))
    assert sorted(smooth.index) == ["S1", "S3"]      # the two lowest IDs
    assert sorted(jumpy.index) == ["S0", "S2"]       # the two highest
    assert set(smooth.index) & set(jumpy.index) == set()
    assert float(smooth.iloc[0]) == 0.5


# --------------------------------------------------------------------------- #
# 2. residual momentum -- Blitz, Huij & Martens (2011)
# --------------------------------------------------------------------------- #
def _compound(monthly: np.ndarray, base: float, rows: int) -> np.ndarray:
    """A price path whose 21-session block returns are exactly ``monthly``.

    ``residual_momentum`` samples at positions -1 - 21i, so only those rows
    matter; the rows between them repeat the block's closing price.
    """
    out = np.empty(rows)
    out[0] = base
    # Index 0 is the oldest sample point; the monthly arrays are most-recent-first.
    for i, r in enumerate(monthly[::-1], start=1):
        out[(i - 1) * BLOCK + 1 : i * BLOCK + 1] = out[(i - 1) * BLOCK] * (1.0 + r)
    return out


def _residual_panel(stocks: dict[str, np.ndarray], market_monthly: np.ndarray):
    rows = len(market_monthly) * BLOCK + 1
    index = pd.bdate_range("2012-01-02", periods=rows)
    frame = pd.DataFrame(
        {name: _compound(m, 100.0, rows) for name, m in stocks.items()}, index=index
    )
    return frame, pd.Series(_compound(market_monthly, 1000.0, rows), index=index)


def test_residual_momentum_recovers_a_constructed_residual() -> None:
    """``r = 0.001 + 1.5 m + e`` with ``e`` orthogonal to (1, m) returns that ``e``.

    ``m`` alternates +/-2% and ``e`` runs ++--, so ``sum(e) = 0`` and
    ``sum(e m) = 0`` over every four-month cycle and OLS residuals equal ``e``.
    Formation months are 1..11, which hold five +0.01s and six -0.01s, so the
    12-1 residual return is exactly -0.01 and its t-stat is -0.9574271.
    """
    idx = np.arange(36)
    market = np.where(idx % 2 == 0, 0.02, -0.02)
    resid = np.where(idx % 4 < 2, 0.01, -0.01)
    assert abs(resid.sum()) < TOL and abs(float(resid @ market)) < TOL

    window, mkt = _residual_panel(
        {"NOISY": 0.001 + 1.5 * market + resid, "CLONE": 2.0 * market}, market
    )
    total, tstat, n = residual_momentum(window, mkt)

    form = resid[1:12]
    assert n == 2
    assert abs(float(total["NOISY"]) + 0.01) < 1e-12
    assert abs(float(total["NOISY"]) - form.sum()) < 1e-12
    # -0.01 / std([+-0.01] x 5 up, 6 down, ddof=1) = -0.01 / 0.01044466
    assert abs(float(tstat["NOISY"]) + 0.95742711) < 1e-7
    assert abs(float(tstat["NOISY"]) - form.sum() / form.std(ddof=1)) < 1e-9

    # A pure beta-2 clone is fully explained by the market and has no residual
    # momentum at all -- which, when the other name's residual is negative,
    # makes doing nothing idiosyncratic the better rank.
    assert abs(float(total["CLONE"])) < 1e-12
    f = Features(
        eligible=("NOISY", "CLONE"), mom=pd.Series(dtype=float),
        vol=pd.Series({"NOISY": 0.01, "CLONE": 0.01}), echo=pd.Series(dtype=float),
        recent=pd.Series(dtype=float), fip_id=pd.Series(dtype=float),
        resid_sum=total, resid_t=tstat, n_resid=n,
    )
    assert list(residual_weights(f, ResidualParams(1, "sum", "none")).index) == ["CLONE"]


def test_residual_short_history_is_dropped_not_estimated() -> None:
    """Fewer than MIN_RESID_BLOCKS usable months means no score, not a noisy one."""
    market = np.where(np.arange(36) % 2 == 0, 0.02, -0.02)
    window, mkt = _residual_panel({"AAA": 0.5 * market}, market)
    window = window.copy()
    window.iloc[: 20 * BLOCK] = np.nan          # only ~16 months of history left
    total, _, n = residual_momentum(window, mkt)
    assert n == 0 and not np.isfinite(float(total.iloc[0]))


def test_residual_weights_respect_the_low_vol_screen() -> None:
    names = [f"S{i}" for i in range(6)]
    f = Features(
        eligible=tuple(names),
        mom=pd.Series(dtype=float),
        vol=pd.Series([0.10, 0.09, 0.08, 0.01, 0.02, 0.03], index=names),
        echo=pd.Series(dtype=float),
        recent=pd.Series(dtype=float),
        fip_id=pd.Series(dtype=float),
        resid_sum=pd.Series([0.9, 0.8, 0.7, 0.6, 0.5, 0.4], index=names),
        resid_t=pd.Series([0.1, 0.2, 0.3, 0.4, 0.5, 0.9], index=names),
        n_resid=6,
    )
    assert sorted(residual_weights(f, ResidualParams(2, "sum", "none")).index) == ["S0", "S1"]
    # The calm half is S3, S4, S5, so the same score picks different names.
    assert sorted(residual_weights(f, ResidualParams(2, "sum", "median")).index) == ["S3", "S4"]
    assert sorted(residual_weights(f, ResidualParams(1, "tstat", "none")).index) == ["S5"]


# --------------------------------------------------------------------------- #
# 3. the echo -- Novy-Marx (2012)
# --------------------------------------------------------------------------- #
def test_echo_and_recent_legs_are_read_off_pinned_prices() -> None:
    rows = 400
    prices = np.full(rows, 100.0)
    prices[rows - 253] = 100.0      # t-12
    prices[rows - 148] = 150.0      # t-7   => echo = +50%
    prices[rows - 127] = 200.0      # t-6
    prices[rows - 43] = 160.0       # t-2   => recent = -20%
    index = pd.bdate_range("2014-01-01", periods=rows)
    window = pd.DataFrame({"AAA": prices}, index=index)

    echo = window.iloc[-1 - 252 + 105] / window.iloc[-1 - 252] - 1.0
    assert abs(float(echo.iloc[0]) - 0.5) < TOL
    recent = window.iloc[-1 - 42] / window.iloc[-1 - 126] - 1.0
    assert abs(float(recent.iloc[0]) + 0.2) < TOL


def test_echo_double_sort_averages_percentile_ranks() -> None:
    names = ["A", "B", "C", "D"]
    f = Features(
        eligible=tuple(names),
        mom=pd.Series(dtype=float),
        vol=pd.Series([0.01, 0.02, 0.03, 0.04], index=names),
        echo=pd.Series([0.40, 0.30, 0.20, 0.10], index=names),     # ranks 1.0 .. 0.25
        recent=pd.Series([-0.50, 0.60, 0.55, 0.50], index=names),  # ranks 0.25 .. 0.75
        fip_id=pd.Series(dtype=float),
        resid_sum=pd.Series(dtype=float),
        resid_t=pd.Series(dtype=float),
        n_resid=0,
    )
    # Blended ranks: A (1.0+0.25)/2 = 0.625, B (0.75+1.0)/2 = 0.875,
    # C (0.5+0.75)/2 = 0.625, D (0.25+0.5)/2 = 0.375.
    assert list(echo_weights(f, EchoParams("echo", 1, "none")).index) == ["A"]
    assert list(echo_weights(f, EchoParams("echo_recent", 1, "none")).index) == ["B"]
    # The low-vol half is A, B; the echo leg alone then still prefers A.
    assert list(echo_weights(f, EchoParams("echo", 1, "median")).index) == ["A"]


# --------------------------------------------------------------------------- #
# 4. inverse-volatility sizing
# --------------------------------------------------------------------------- #
def test_volscaled_weights_uncapped_are_inverse_vol() -> None:
    names = [f"S{i}" for i in range(8)]
    vols = np.array([0.01, 0.02, 0.04, 0.05, 0.20, 0.21, 0.22, 0.23])
    f = Features(
        eligible=tuple(names),
        mom=pd.Series([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2], index=names),
        vol=pd.Series(vols, index=names),
        echo=pd.Series(dtype=float), recent=pd.Series(dtype=float),
        fip_id=pd.Series(dtype=float), resid_sum=pd.Series(dtype=float),
        resid_t=pd.Series(dtype=float), n_resid=0,
    )
    w = lowvol_volscaled_weights(f, LowVolScaledParams(top_n=4, vol_split="median", cap=1.0))
    inv = 1.0 / vols[:4]
    expected = inv / inv.sum()
    assert list(w.index) == ["S0", "S1", "S2", "S3"]
    assert np.allclose(w.to_numpy(), expected)
    assert abs(float(w.sum()) - 1.0) < TOL
    assert abs(float(w.iloc[0]) - 100.0 / 195.0) < TOL   # 1/0.01 over the sum


def test_volscaled_cap_collapses_a_narrow_book_to_equal_weight() -> None:
    """8 x 0.15 = 1.2, so the 15% cap leaves almost no room at the champion's width."""
    names = [f"S{i}" for i in range(16)]
    vols = np.concatenate([np.linspace(0.01, 0.08, 8), np.full(8, 0.30)])
    f = Features(
        eligible=tuple(names),
        mom=pd.Series(np.linspace(0.9, 0.1, 16), index=names),
        vol=pd.Series(vols, index=names),
        echo=pd.Series(dtype=float), recent=pd.Series(dtype=float),
        fip_id=pd.Series(dtype=float), resid_sum=pd.Series(dtype=float),
        resid_t=pd.Series(dtype=float), n_resid=0,
    )
    capped = lowvol_volscaled_weights(f, LowVolScaledParams(8, "median", 0.15))
    free = lowvol_volscaled_weights(f, LowVolScaledParams(8, "median", 1.0))
    assert float(capped.max()) <= 0.15 + TOL
    assert float(free.max()) > 0.30          # uncapped, the calmest name dominates
    assert float(capped.max()) - float(capped.min()) < 0.10
    assert float(free.max()) - float(free.min()) > 0.25


def test_short_book_stays_under_invested() -> None:
    names = ["A", "B"]
    f = Features(
        eligible=tuple(names),
        mom=pd.Series([0.5, 0.4], index=names),
        vol=pd.Series([0.01, 0.02], index=names),
        echo=pd.Series(dtype=float), recent=pd.Series(dtype=float),
        fip_id=pd.Series(dtype=float), resid_sum=pd.Series(dtype=float),
        resid_t=pd.Series(dtype=float), n_resid=0,
    )
    w = lowvol_volscaled_weights(f, LowVolScaledParams(top_n=8, vol_split="median", cap=1.0))
    assert len(w) == 1 and abs(float(w.sum()) - 1.0 / 8.0) < TOL


# --------------------------------------------------------------------------- #
# 5. turn of month -- Ariel (1987), Lakonishok & Smidt (1988)
# --------------------------------------------------------------------------- #
def test_turn_of_month_window_is_the_calendar_and_nothing_else() -> None:
    sessions = pd.DatetimeIndex(
        list(pd.bdate_range("2020-01-01", "2020-01-31"))
        + list(pd.bdate_range("2020-02-03", "2020-02-28"))
    )
    e = turn_of_month_exposure(sessions, TomParams(pre=1, post=3, mid=0.4))
    jan = e.loc["2020-01"]
    feb = e.loc["2020-02"]
    assert list(jan.iloc[:3]) == [1.0, 1.0, 1.0]      # first three of January
    assert float(jan.iloc[-1]) == 1.0                 # last session of January
    assert float(jan.iloc[-2]) == 0.4                 # the day before is mid
    assert list(feb.iloc[:3]) == [1.0, 1.0, 1.0]
    assert set(np.unique(e.to_numpy())) == {0.4, 1.0}

    wide = turn_of_month_exposure(sessions, TomParams(pre=2, post=5, mid=0.0))
    assert list(wide.loc["2020-01"].iloc[-2:]) == [1.0, 1.0]
    assert float(wide.loc["2020-01"].iloc[5]) == 0.0


def test_control_exposure_leaves_the_curve_alone() -> None:
    sessions = pd.bdate_range("2020-01-01", periods=60)
    nav = pd.Series(np.linspace(1.0, 1.5, 60), index=sessions)
    flat = turn_of_month_exposure(sessions, TomParams(pre=1, post=3, mid=1.0))
    assert np.allclose(apply_exposure(nav, flat).to_numpy(), nav.to_numpy())

    half = pd.Series(0.5, index=sessions)
    scaled = apply_exposure(nav, half)
    daily = nav.pct_change().fillna(0.0)
    assert np.allclose(scaled.pct_change().fillna(0.0).to_numpy(), (daily * 0.5).to_numpy())


# --------------------------------------------------------------------------- #
# 6. causality
# --------------------------------------------------------------------------- #
def _synthetic_store(seed: int, n_days: int = 900, n_names: int = 12):
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2012-01-02", periods=n_days)
    frames = {}
    for i in range(n_names):
        rets = rng.normal(0.0005, 0.015, n_days)
        close = 100.0 * np.cumprod(1.0 + rets)
        frames[f"S{i}"] = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close,
             "volume": np.full(n_days, 1e6)},
            index=index,
        )
    return OhlcvStore(frames, normalize=False), index


def test_features_do_not_move_when_the_future_is_rewritten() -> None:
    """The whole protocol rests on this: a score at ``t`` may only read up to ``t``."""
    store, index = _synthetic_store(seed=7)
    as_of = index[860]   # past the 757 sessions the 36-month regression needs
    names = tuple(store.symbols)
    market = pd.Series(
        100.0 * np.cumprod(1.0 + np.random.default_rng(3).normal(0.0004, 0.01, len(index))),
        index=index,
    )

    view = MarketView(store, as_of, names, calendar=store.calendar())
    before = compute_features(view, names, market)

    rewritten = {}
    for symbol in store.symbols:
        frame = store.frame(symbol).copy()
        after = frame.index > as_of
        frame.loc[after, ["open", "high", "low", "close"]] *= 3.7
        rewritten[symbol] = frame
    future_store = OhlcvStore(rewritten, normalize=False)
    future_market = market.copy()
    future_market.loc[future_market.index > as_of] *= 0.4

    view2 = MarketView(future_store, as_of, names, calendar=future_store.calendar())
    after_features = compute_features(view2, names, future_market)

    for field in ("mom", "vol", "echo", "recent", "fip_id", "resid_sum", "resid_t"):
        left = getattr(before, field)
        right = getattr(after_features, field)
        assert list(left.index) == list(right.index), field
        assert np.allclose(left.to_numpy(), right.to_numpy(), equal_nan=True), field
    assert before.n_resid == after_features.n_resid > 0


def test_features_are_populated_on_a_realistic_panel() -> None:
    """A guard against every scorer quietly returning an empty series."""
    store, index = _synthetic_store(seed=11)
    names = tuple(store.symbols)
    market = pd.Series(
        100.0 * np.cumprod(1.0 + np.random.default_rng(5).normal(0.0004, 0.01, len(index))),
        index=index,
    )
    view = MarketView(store, index[850], names, calendar=store.calendar())
    f = compute_features(view, names, market)
    for field in ("mom", "vol", "echo", "recent", "fip_id", "resid_sum", "resid_t"):
        series = getattr(f, field)
        assert len(series) == len(names), field
        assert series.notna().all(), field
    assert f.fip_id.between(-1.0, 1.0).all()
