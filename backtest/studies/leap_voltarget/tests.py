"""Checks that have to pass before any number in the report is believable.

Three things can silently ruin a vol-targeting study, and each gets a test that
would actually catch it:

1. **A peeking sigma_hat.** ``test_sigma_hat_is_causal`` perturbs one session's
   return and asserts that no leverage on or before that session changes. A
   missing ``.shift(1)`` fails it.
2. **A clip that does not clip.** ``test_clip_enforced`` feeds a volatility path
   that swings from 1% to 200% and asserts the exposure never leaves [0.5, 2.0].
3. **Financing arithmetic.** ``test_financing_hand_check`` builds a case whose
   answer can be worked out on paper and compares to the decimal.

    python3 backtest/studies/leap_voltarget/tests.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from blend import build_blend, rebalance_decision_dates, sleeve_returns  # noqa: E402
from voltarget import (  # noqa: E402
    FINANCING,
    LEVERAGE_CAP,
    LEVERAGE_FLOOR,
    TRADING_DAYS,
    VOL_SPAN,
    ex_ante_vol,
    lever,
    leverage_path,
)
from walkforward import BLIND_START, run_walkforward  # noqa: E402

PASSED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        raise AssertionError(f"FAILED {name}: {detail}")
    PASSED.append(name)
    print(f"  ok  {name}" + (f"  ({detail})" if detail else ""))


def _synthetic(n: int = 800, seed: int = 0) -> pd.Series:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2015-01-01", periods=n)
    return pd.Series(rng.normal(0.0005, 0.011, n), index=dates)


# --------------------------------------------------------------------- causality
def test_sigma_hat_is_causal() -> None:
    base = _synthetic()
    dates = base.index
    hit = 400

    bumped = base.copy()
    bumped.iloc[hit] += 0.15   # a 15% shock, impossible to miss

    lev_a = leverage_path(ex_ante_vol(base), 0.15)
    lev_b = leverage_path(ex_ante_vol(bumped), 0.15)

    upto = np.abs(lev_a.iloc[: hit + 1] - lev_b.iloc[: hit + 1]).max()
    after = np.abs(lev_a.iloc[hit + 1:] - lev_b.iloc[hit + 1:]).max()
    check("sigma_hat causal: nothing at or before the shock moves",
          upto < 1e-12, f"max abs diff {upto:.2e}")
    check("sigma_hat responsive: the very next session does move",
          after > 1e-6, f"max abs diff after {after:.4f}")

    # The same, one level up: the monthly path must not react before execution.
    decisions = rebalance_decision_dates(dates)
    monthly_a = leverage_path(ex_ante_vol(base), 0.15, decision_dates=decisions)
    monthly_b = leverage_path(ex_ante_vol(bumped), 0.15, decision_dates=decisions)
    upto_m = np.abs(monthly_a.iloc[: hit + 1] - monthly_b.iloc[: hit + 1]).max()
    check("monthly cadence causal too", upto_m < 1e-12, f"max abs diff {upto_m:.2e}")


def test_walkforward_is_blind() -> None:
    """A fold's choice must not move when post-fold returns are replaced by noise."""
    blend = build_blend()
    decisions = rebalance_decision_dates(blend.dates)
    sigma_hat = ex_ante_vol(blend.returns)

    _, folds_real = run_walkforward(blend.returns, sigma_hat, "futures",
                                    decision_dates=decisions, roll_dates=decisions)

    scrambled = blend.returns.copy()
    mask = scrambled.index >= pd.Timestamp("2022-01-01")
    rng = np.random.default_rng(7)
    scrambled[mask] = rng.normal(-0.002, 0.03, int(mask.sum()))
    sigma_scrambled = ex_ante_vol(scrambled)
    _, folds_fake = run_walkforward(scrambled, sigma_scrambled, "futures",
                                    decision_dates=decisions, roll_dates=decisions)

    early = [(a.chosen_sigma_target, b.chosen_sigma_target)
             for a, b in zip(folds_real, folds_fake) if a.test_start.year <= 2021]
    check("walk-forward blind: 2020/2021 choices survive scrambling 2022+",
          all(a == b for a, b in early), f"{early}")


# -------------------------------------------------------------------------- clip
def test_clip_enforced() -> None:
    dates = pd.bdate_range("2015-01-01", periods=600)
    # Volatility that goes absurd in both directions.
    sigma = pd.Series(np.concatenate([
        np.full(200, 0.01), np.full(200, 2.00), np.full(200, 0.15)]), index=dates)

    for target in (0.12, 0.15, 0.18, 0.22):
        lev = leverage_path(sigma, target)
        check(f"clip holds at target {target:.0%}",
              bool((lev >= LEVERAGE_FLOOR - 1e-12).all() and (lev <= LEVERAGE_CAP + 1e-12).all()),
              f"[{lev.min():.4f}, {lev.max():.4f}]")

    lev = leverage_path(sigma, 0.15)
    check("clip binds at the cap when vol collapses",
          bool(np.isclose(lev.iloc[100], LEVERAGE_CAP)), f"L={lev.iloc[100]:.4f}")
    check("clip binds at the floor when vol explodes",
          bool(np.isclose(lev.iloc[300], LEVERAGE_FLOOR)), f"L={lev.iloc[300]:.4f}")
    check("clip is inactive in the middle",
          bool(np.isclose(lev.iloc[500], 1.0)), f"L={lev.iloc[500]:.4f}")

    # Warm-up NaNs must become 1.0, never NaN and never a wild number.
    warm = ex_ante_vol(_synthetic())
    lev_warm = leverage_path(warm, 0.15)
    check("warm-up sessions sit unlevered",
          bool(lev_warm.iloc[:VOL_SPAN].eq(1.0).all() and lev_warm.notna().all()),
          f"first {VOL_SPAN} sessions all 1.0")

    # And lever() refuses anything outside the clip, however it was built.
    try:
        lever(pd.Series(0.0, index=dates), pd.Series(3.0, index=dates), "futures")
    except ValueError:
        check("lever() rejects out-of-clip exposure", True)
    else:
        check("lever() rejects out-of-clip exposure", False, "it accepted L=3.0")


# --------------------------------------------------------------------- financing
def test_financing_hand_check() -> None:
    """Constant L, constant return, no rolls -- the answer is worked out on paper."""
    n = 252
    dates = pd.bdate_range("2015-01-01", periods=n)
    rb = pd.Series(0.0, index=dates)          # a book that does nothing
    lev = pd.Series(2.0, index=dates)

    res = lever(rb, lev, "mtf")               # 12%/yr, 15bps resize
    # Held at L=2 all year on a flat book. Financing: 1.0 borrowed * 12%/252 per
    # session, 252 sessions. Resize: |2.0 - 1.0| once, at 15bps.
    expected_financing = 1.0 * 0.12 / TRADING_DAYS * n
    expected_trading = 1.0 * 15.0 / 1e4
    check("mtf financing total", np.isclose(res.financing_paid.sum(), expected_financing),
          f"{res.financing_paid.sum():.6f} vs {expected_financing:.6f}")
    check("mtf resize cost charged once", np.isclose(res.overlay_cost.sum(), expected_trading),
          f"{res.overlay_cost.sum():.6f} vs {expected_trading:.6f}")
    # NAV by hand: session 0 pays financing AND the one-off 15bps resize; every
    # later session pays financing only.
    daily = 1.0 - 0.12 / TRADING_DAYS
    expected_nav = (daily - 0.0015) * daily ** (n - 1)
    check("mtf NAV on a flat book equals compounded financing",
          np.isclose(res.nav.iloc[-1], expected_nav, atol=1e-12),
          f"{res.nav.iloc[-1]:.8f} vs {expected_nav:.8f}")

    # Futures: 5.5%/yr plus a 2bps roll each month on |L-1|.
    rolls = pd.DatetimeIndex([d for d in dates if d.month != (d + pd.Timedelta(days=1)).month])
    res_f = lever(rb, lev, "futures", roll_dates=rolls)
    expected_f = 1.0 * 0.055 / TRADING_DAYS * n
    expected_cost_f = 1.0 * 2.0 / 1e4 + len(rolls) * 1.0 * 2.0 / 1e4
    check("futures financing total", np.isclose(res_f.financing_paid.sum(), expected_f),
          f"{res_f.financing_paid.sum():.6f} vs {expected_f:.6f}")
    check("futures roll costs: one resize + one per roll",
          np.isclose(res_f.overlay_cost.sum(), expected_cost_f),
          f"{res_f.overlay_cost.sum():.6f} vs {expected_cost_f:.6f} over {len(rolls)} rolls")

    # De-levered: idle cash must earn, and nothing may be financed.
    res_c = lever(rb, pd.Series(0.5, index=dates), "futures")
    expected_cash = 0.5 * 0.065 / TRADING_DAYS * n
    check("cash credit at L=0.5", np.isclose(res_c.cash_earned.sum(), expected_cash),
          f"{res_c.cash_earned.sum():.6f} vs {expected_cash:.6f}")
    check("nothing financed below L=1", np.isclose(res_c.financing_paid.sum(), 0.0))

    # L=1 must reproduce the book exactly, gross of nothing.
    rb_live = _synthetic(400)
    res_1 = lever(rb_live, pd.Series(1.0, index=rb_live.index), "futures")
    check("L=1 is the identity",
          np.allclose(res_1.returns.to_numpy(), rb_live.to_numpy(), atol=1e-15),
          f"max diff {np.abs(res_1.returns - rb_live).max():.2e}")

    # A levered book on a *positive* constant return: paper answer.
    rb_up = pd.Series(0.001, index=dates)
    res_u = lever(rb_up, pd.Series(1.5, index=dates), "mtf")
    per_session = 1.5 * 0.001 - 0.5 * 0.12 / TRADING_DAYS
    check("levered daily return arithmetic",
          np.isclose(res_u.returns.iloc[-1], per_session),
          f"{res_u.returns.iloc[-1]:.8f} vs {per_session:.8f}")


# ------------------------------------------------------------------- the blend
def test_blend_sanity() -> None:
    rets, bench = sleeve_returns()
    check("sleeve panel has no NaN", bool(rets.notna().all().all()))
    check("cash accrues at 6.5%/yr",
          np.isclose(rets["cash"].iloc[0] * TRADING_DAYS, 0.065),
          f"{rets['cash'].iloc[0]*TRADING_DAYS:.6f}")
    check("equity sleeve is live on session one",
          abs(rets["equity"].iloc[0]) > 0, f"{rets['equity'].iloc[0]:.6f}")
    check("benchmark aligned", bool(bench.notna().all() and len(bench) == len(rets)))

    blend = build_blend()
    check("blend NAV strictly positive", bool((blend.nav > 0).all()))
    check("weights sum to 1 every session",
          bool(np.allclose(blend.weights.sum(axis=1), 1.0)),
          f"max dev {np.abs(blend.weights.sum(axis=1)-1).max():.2e}")
    check("weights drift between rebalances",
          float(blend.weights["equity"].std()) > 0.005,
          f"equity weight sd {blend.weights['equity'].std():.4f}")
    check("blind window opens 2020",
          bool(blend.dates[blend.dates >= BLIND_START][0].year == 2020))

    # A zero-cost blend must beat a costed one, and by roughly turnover*bps.
    free = build_blend(cost_bps=0.0)
    gap = float(free.nav.iloc[-1] / blend.nav.iloc[-1] - 1.0)
    implied = float(blend.turnover.sum() * 10.0 / 1e4)
    check("cost drag matches turnover x bps",
          0.5 * implied < gap < 2.0 * implied,
          f"NAV gap {gap:.4f} vs turnover-implied {implied:.4f}")

    # The blend must sit between its sleeves, not outside them.
    eq_total = float((1 + rets["equity"]).prod())
    gold_total = float((1 + rets["gold"]).prod())
    check("blend total return sits between its sleeves",
          min(eq_total, gold_total) < float(blend.nav.iloc[-1]) < max(eq_total, gold_total),
          f"blend {blend.nav.iloc[-1]:.2f}, equity {eq_total:.2f}, gold {gold_total:.2f}")


def main() -> None:
    print("leap_voltarget tests")
    for fn in (test_blend_sanity, test_sigma_hat_is_causal, test_clip_enforced,
               test_financing_hand_check, test_walkforward_is_blind):
        print(f"\n{fn.__name__}")
        fn()
    print(f"\nall {len(PASSED)} checks passed")


if __name__ == "__main__":
    main()
