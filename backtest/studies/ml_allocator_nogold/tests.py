"""Correctness pins for the allocator. Run as a plain script: prints PASS/FAIL.

The two that matter most:

* ``test_torch_loss_matches_simulator`` -- the objective the model is trained on
  must be the same number the evaluator reports, or every result is measuring a
  different portfolio than the one that was optimised.
* ``test_no_lookahead_in_features`` -- truncating the future must not change any
  feature in the past. This is the same argument ``backtest/tests/test_engine.py``
  makes for the main engine.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import torch

from features import build_feature_cube, first_warm_row
from models import Allocator, AllocatorConfig, capped_softmax
from portfolio import (
    simulate,
    simulate_reference,
    weekly_decision_days,
)
from sleeves import load_sleeve_panel
from train import chain_returns, make_chain, standardise

PASS, FAIL = "PASS", "FAIL"
_results: list[tuple[str, str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    _results.append((PASS if ok else FAIL, name, detail))
    print(f"  [{PASS if ok else FAIL}] {name}" + (f" -- {detail}" if detail else ""))


def _random_weights(panel, rng):
    raw = rng.random(panel.returns.shape) * panel.available.to_numpy()
    return raw / raw.sum(axis=1, keepdims=True)


def test_simulator_matches_reference(panel):
    rng = np.random.default_rng(7)
    w = _random_weights(panel, rng)
    dec = weekly_decision_days(panel.dates)
    dec = dec[dec >= 300]
    worst = 0.0
    for bps in (0.0, 10.0, 50.0):
        fast = simulate(w, panel.returns.to_numpy(), panel.dates, dec, bps)
        slow = simulate_reference(w, panel.returns.to_numpy(), panel.dates, dec, bps)
        worst = max(worst, float(np.abs(fast.nav.to_numpy() - slow.to_numpy()).max()))
    check("vectorised simulator == day-by-day reference", worst < 1e-10, f"max diff {worst:.2e}")


def test_torch_loss_matches_simulator(panel):
    rng = np.random.default_rng(11)
    dates = panel.dates
    returns = panel.returns.to_numpy()
    dec = weekly_decision_days(dates)
    dec = dec[dec >= 300]

    k = dec.size
    raw = rng.random((k, returns.shape[1])) * panel.available.to_numpy()[dec]
    w_dec = raw / raw.sum(axis=1, keepdims=True)

    full = np.zeros_like(returns)
    full[dec] = w_dec

    for bps in (0.0, 10.0, 50.0):
        ref = simulate(full, returns, dates, dec, bps)
        chain = make_chain(returns, dec)
        got = chain_returns(torch.from_numpy(w_dec).float(), chain, bps).numpy()
        start = int(chain.exec_idx[0])
        want = ref.returns.to_numpy()[start:]
        diff = float(np.abs(got - want).max())
        check(
            f"torch chain_returns == simulate ({bps:.0f}bps)",
            diff < 2e-6,
            f"max diff {diff:.2e}",
        )


def test_loss_gradient_flows(panel):
    returns = panel.returns.to_numpy()
    dec = weekly_decision_days(panel.dates)
    dec = dec[dec >= 300]
    chain = make_chain(returns, dec)
    logits = torch.zeros(dec.size, returns.shape[1], requires_grad=True)
    avail = torch.from_numpy(panel.available.to_numpy()[dec]).bool()
    w = capped_softmax(logits, avail, 0.5)
    r = chain_returns(w, chain, 10.0)
    loss = -np.sqrt(252.0) * r.mean() / (r.std(unbiased=False) + 1e-8)
    loss.backward()
    g = logits.grad
    check(
        "Sharpe loss produces finite, non-zero gradients",
        g is not None and torch.isfinite(g).all() and float(g.abs().sum()) > 0,
        f"|grad| sum {float(g.abs().sum()):.4f}",
    )


def test_cap_and_mask_hold(panel):
    torch.manual_seed(3)
    n = len(panel.names)
    model = Allocator(AllocatorConfig(arch="transformer", n_features=12, cap=0.5))
    x = torch.randn(8, 63, n, 12) * 3.0
    avail = torch.ones(8, 63, n, dtype=torch.bool)
    avail[:, :, -2] = False
    w = model(x, avail)
    check("weights sum to 1", torch.allclose(w.sum(-1), torch.ones(8, 63), atol=1e-5))
    check("50% cap respected", float(w.max()) <= 0.5 + 1e-5, f"max {float(w.max()):.4f}")
    check("masked sleeve gets zero", float(w[:, :, -2].abs().max()) == 0.0)


def test_no_lookahead_in_features(panel):
    """Recomputing features on a truncated panel must not change the past."""
    cut = 1800
    full_cube, _, _ = build_feature_cube(panel.returns, panel.navs)
    trunc_cube, _, _ = build_feature_cube(
        panel.returns.iloc[:cut], panel.navs.iloc[:cut]
    )
    a = full_cube[:cut]
    b = trunc_cube
    both = np.isfinite(a) & np.isfinite(b)
    same_nan = (np.isfinite(a) == np.isfinite(b)).all()
    diff = float(np.abs(a[both] - b[both]).max()) if both.any() else 0.0
    check(
        "features are causal (truncating the future changes nothing)",
        same_nan and diff < 1e-9,
        f"max diff {diff:.2e}",
    )


def test_standardisation_uses_training_rows_only(panel):
    cube, _, _ = build_feature_cube(panel.returns, panel.navs)
    rows = np.arange(300, 900)
    a = standardise(cube, rows)
    poisoned = cube.copy()
    poisoned[1500:] *= 100.0  # wreck the future only
    b = standardise(poisoned, rows)
    diff = float(np.abs(a[:1500] - b[:1500]).max())
    check(
        "fold standardisation ignores post-training rows",
        diff < 1e-12,
        f"max diff {diff:.2e}",
    )


def test_execution_lag_is_real(panel):
    """A weight set on a decision day must not earn that day's or the next day's return."""
    returns = np.zeros_like(panel.returns.to_numpy())
    dec = weekly_decision_days(panel.dates)
    dec = dec[dec >= 300]
    d = int(dec[5])
    returns[d, 0] = 0.5      # decision-day move
    returns[d + 1, 0] = 0.5  # execution-day move
    returns[d + 2, 0] = 0.5  # first return the new weights should capture

    w = np.zeros_like(returns)
    w[dec, -1] = 1.0   # cash everywhere...
    w[d, -1] = 0.0
    w[d, 0] = 1.0      # ...except all-in on sleeve 0 at this one decision

    res = simulate(w, returns, panel.dates, dec, 0.0)
    r = res.returns
    ok = (
        abs(float(r.iloc[d])) < 1e-12
        and abs(float(r.iloc[d + 1])) < 1e-12
        and abs(float(r.iloc[d + 2]) - 0.5) < 1e-9
    )
    check(
        "2-session execution lag (decision t, traded t+1, earns from t+2)",
        ok,
        f"r[d]={float(r.iloc[d]):.4f} r[d+1]={float(r.iloc[d+1]):.4f} r[d+2]={float(r.iloc[d+2]):.4f}",
    )


def test_turnover_costs_bite(panel):
    rng = np.random.default_rng(5)
    dec = weekly_decision_days(panel.dates)
    dec = dec[dec >= 300]
    churn = _random_weights(panel, rng)
    steady = np.zeros_like(churn)
    steady[:, 0] = 1.0
    rets = panel.returns.to_numpy()
    c10 = simulate(churn, rets, panel.dates, dec, 10.0)
    c0 = simulate(churn, rets, panel.dates, dec, 0.0)
    s10 = simulate(steady, rets, panel.dates, dec, 10.0)
    s0 = simulate(steady, rets, panel.dates, dec, 0.0)
    churn_drag = 1 - c10.nav.iloc[-1] / c0.nav.iloc[-1]
    steady_drag = 1 - s10.nav.iloc[-1] / s0.nav.iloc[-1]
    check(
        "turnover cost scales with churn",
        churn_drag > 20 * steady_drag,
        f"churn drag {churn_drag:.2%} vs buy-and-hold drag {steady_drag:.4%}",
    )


def main() -> int:
    print("loading sleeve panel...")
    panel = load_sleeve_panel()
    print(f"  {len(panel.dates)} sessions, {len(panel.names)} sleeves\n")
    test_simulator_matches_reference(panel)
    test_torch_loss_matches_simulator(panel)
    test_loss_gradient_flows(panel)
    test_cap_and_mask_hold(panel)
    test_no_lookahead_in_features(panel)
    test_standardisation_uses_training_rows_only(panel)
    test_execution_lag_is_real(panel)
    test_turnover_costs_bite(panel)

    failed = [r for r in _results if r[0] == FAIL]
    print(f"\n{len(_results) - len(failed)}/{len(_results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
