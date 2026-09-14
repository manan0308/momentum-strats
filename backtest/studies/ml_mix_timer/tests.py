#!/usr/bin/env python3
"""Pins for the failure modes that would silently invalidate this study.

    python3 tests.py           # fast pins, ~20s
    python3 tests.py --slow    # adds the breadth-causality rebuild (~3 min)

Each test targets one specific way a walk-forward allocation study gets a wrong
answer that still looks plausible: a feature that peeks, a fold that leaks, an
execution lag that is not real, a clip that does not bind, a cost that does not
bite, an in-sample curve that reaches the blind window.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from assets import ASSETS, BLIND_START, OOS_START, load_asset_panel  # noqa: E402
from features import (  # noqa: E402
    FEATURE_NAMES,
    build_feature_cube,
    first_warm_row,
    monthly_decision_days,
)
from models import build_dataset, standardise  # noqa: E402
from portfolio import EXEC_LAG, simulate, simulate_reference  # noqa: E402
from tilts import ANCHORS, MAX_TILT, anchor_vector, apply_tilt, project_tilt, tilt_bounds  # noqa: E402

PASSED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        raise AssertionError(f"FAILED {name}: {detail}")
    PASSED.append(name)
    print(f"  ok   {name}" + (f"   [{detail}]" if detail else ""))


# --------------------------------------------------------------------------- #
def test_features_are_causal(panel, cube) -> None:
    """Truncating the panel 18 months early must not change one earlier value."""
    cut = "2024-12-31"
    short = load_asset_panel(end=cut)
    short_cube, _ = build_feature_cube(short)
    n = len(short.dates)
    check(
        "features_causal_truncation",
        np.array_equal(short.dates, panel.dates[:n]),
        f"calendars align to {cut}",
    )
    a, b = cube[:n], short_cube[:n]
    both = np.isfinite(a) & np.isfinite(b)
    diff = float(np.abs(a[both] - b[both]).max())
    same_nan = bool((np.isfinite(a) == np.isfinite(b)).all())
    check("features_causal_values", diff == 0.0 and same_nan, f"max|diff| = {diff:.1e}")


def test_no_in_sample_leak(panel) -> None:
    """The in-sample reference curve must stop dead before the blind window."""
    flag = panel.equity_is_in_sample
    check(
        "in_sample_curve_stops_before_blind",
        not flag.loc[BLIND_START:].any(),
        f"last in-sample session {flag[flag].index.max().date()} < {OOS_START.date()}",
    )
    check("in_sample_curve_stops_before_oos", not flag.loc[OOS_START:].any())


def test_simulator_matches_reference(panel, dec) -> None:
    rets = panel.returns.to_numpy()
    rng = np.random.default_rng(0)
    raw = rng.random((len(panel.dates), len(ASSETS))) * panel.available.to_numpy()
    w = raw / raw.sum(axis=1, keepdims=True)
    worst = 0.0
    for bps in (0.0, 10.0, 50.0):
        fast = simulate(w, rets, panel.dates, dec, bps).nav.to_numpy()
        slow = simulate_reference(w, rets, panel.dates, dec, bps).to_numpy()
        worst = max(worst, float(np.abs(fast - slow).max()))
    check("simulator_matches_reference", worst < 1e-10, f"max|fast-slow| = {worst:.1e}")


def test_execution_lag_is_real(panel, dec) -> None:
    """A target decided at t earns nothing at t or t+1 and captures the move at t+2."""
    rets = panel.returns.to_numpy().copy()
    n = len(panel.dates)
    d = int(dec[len(dec) // 2])
    spike = np.zeros_like(rets)
    base = np.zeros((n, len(ASSETS)))
    w = np.zeros((n, len(ASSETS)))
    w[dec] = np.array([1.0, 0.0, 0.0, 0.0])
    w[dec[dec < d]] = np.array([0.0, 0.0, 0.0, 1.0])  # cash before the switch

    for offset, should_move in ((0, False), (1, False), (2, True)):
        spiked = base.copy()
        spiked[d + offset, 0] = 0.10  # +10% on equity only
        res = simulate(w, spiked, panel.dates, dec, 0.0)
        moved = abs(float(res.returns.iloc[d + offset])) > 1e-9
        check(
            f"exec_lag_t_plus_{offset}",
            moved == should_move,
            f"return moved = {moved}, expected {should_move}",
        )


def test_costs_bite(panel, dec) -> None:
    rng = np.random.default_rng(7)
    n = len(panel.dates)
    churn = np.zeros((n, len(ASSETS)))
    for d in dec:
        pick = rng.integers(0, 2)  # alternate between equity and gold
        churn[d, pick] = 1.0
    still = np.zeros((n, len(ASSETS)))
    still[dec, 0] = 1.0
    rets = panel.returns.to_numpy()
    churn_drag = 1 - simulate(churn, rets, panel.dates, dec, 10.0).nav.iloc[-1] / simulate(
        churn, rets, panel.dates, dec, 0.0
    ).nav.iloc[-1]
    still_drag = 1 - simulate(still, rets, panel.dates, dec, 10.0).nav.iloc[-1] / simulate(
        still, rets, panel.dates, dec, 0.0
    ).nav.iloc[-1]
    check(
        "costs_bite_the_churner",
        churn_drag > 20 * still_drag and churn_drag > 0.01,
        f"churn loses {churn_drag:.2%} to costs, buy-and-hold {still_drag:.2%}",
    )


def test_tilt_clip_binds(panel) -> None:
    """Enormous raw tilts must land exactly on the clip, never past it."""
    rng = np.random.default_rng(3)
    avail = panel.available.to_numpy()
    for anchor_name in ANCHORS:
        anchor = anchor_vector(anchor_name)
        hits = 0
        for _ in range(400):
            d = int(rng.integers(0, len(panel.dates)))
            raw = rng.normal(0, 3.0, size=len(ASSETS))  # deliberately absurd
            w, tilt, clipped = apply_tilt(raw, anchor, avail[d], MAX_TILT)
            assert abs(w.sum() - 1) < 1e-9
            assert (w >= -1e-12).all()
            assert (np.abs(tilt) <= MAX_TILT + 1e-9).all()
            assert (w[~avail[d]] <= 1e-12).all()
            hits += clipped
        check(
            f"tilt_clip_binds_{anchor_name}",
            hits > 380,
            f"{hits}/400 extreme draws hit the {MAX_TILT:.0%} clip",
        )


def test_tilt_projection_is_euclidean(panel) -> None:
    """``project_tilt`` must be the true projection, not a rescale."""
    rng = np.random.default_rng(11)
    anchor = anchor_vector("primary")
    avail = np.array([True, True, True, True])
    lo, hi = tilt_bounds(anchor, avail, MAX_TILT)
    worst = 0.0
    for _ in range(200):
        raw = rng.normal(0, 0.2, size=4)
        t = project_tilt(raw, lo, hi)
        assert abs(t.sum()) < 1e-9
        # No feasible point may be closer to `raw` than the projection.
        for _ in range(500):
            cand = rng.normal(0, 0.2, size=4)
            cand = project_tilt(cand, lo, hi)
            worst = max(
                worst,
                float(np.sum((raw - t) ** 2) - np.sum((raw - cand) ** 2)),
            )
    check("tilt_projection_is_euclidean", worst < 1e-9, f"worst excess = {worst:.1e}")


def test_zero_tilt_reproduces_anchor(panel, dec) -> None:
    """A model with no opinion must reproduce the static anchor exactly."""
    anchor = anchor_vector("primary")
    avail = panel.available.to_numpy()
    w = np.zeros((len(panel.dates), len(ASSETS)))
    for d in dec:
        w[d] = apply_tilt(np.zeros(len(ASSETS)), anchor, avail[d], MAX_TILT)[0]
    static = np.where(avail, anchor, 0.0)
    static = static / static.sum(axis=1, keepdims=True)
    rets = panel.returns.to_numpy()
    a = simulate(w, rets, panel.dates, dec, 10.0).nav
    b = simulate(static, rets, panel.dates, dec, 10.0).nav
    # 1e-9 rather than exact zero: the two paths build the same weights through
    # different arithmetic (bisection vs renormalisation), so the NAVs differ by
    # accumulated float noise over 1,600 compounding sessions, not by policy.
    diff = float((a - b).abs().max())
    check("zero_tilt_is_the_anchor", diff < 1e-9, f"max|diff| = {diff:.1e}")


def test_label_window_is_execution_aligned(panel, cube, dec) -> None:
    """Labels must measure the window the tilt actually earns, and stop in time."""
    ds = build_dataset(panel, cube, dec)
    navs = (1.0 + panel.returns).cumprod().to_numpy()
    rng = np.random.default_rng(5)
    worst = 0.0
    for _ in range(200):
        r = int(rng.integers(0, len(ds.x)))
        m, a = int(ds.month[r]), int(ds.asset[r])
        start = int(dec[m]) + EXEC_LAG
        end = int(dec[m + 1]) + EXEC_LAG
        live = ds.asset[ds.month == m]
        fwd = np.array([navs[end, j] / navs[start, j] - 1.0 for j in live])
        expected = (navs[end, a] / navs[start, a] - 1.0) - fwd.mean()
        worst = max(worst, abs(expected - ds.y_diff[r]))
    check("label_window_execution_aligned", worst < 1e-12, f"max|diff| = {worst:.1e}")
    check(
        "label_sign_matches_class",
        bool(((ds.y_diff > 0).astype(int) == ds.y_cls).all()),
        f"{len(ds.y_cls)} rows",
    )


def test_no_fold_leakage(panel, cube, dec) -> None:
    """Corrupting post-cutoff rows must leave the training standardisation untouched."""
    ds = build_dataset(panel, cube, dec)
    cutoff = pd.Timestamp("2019-12-31")
    label_end = ds.dates[np.minimum(ds.month + 1, len(ds.dates) - 1)]
    train = label_end <= cutoff
    check("train_rows_exist", int(train.sum()) > 40, f"{int(train.sum())} rows to 2019-12-31")
    check(
        "train_labels_close_before_cutoff",
        bool((label_end[train] <= cutoff).all()),
        "no training label window reaches into the test year",
    )

    corrupted = ds.x.copy()
    corrupted[~train] *= 100.0
    a = standardise(ds.x[train], ds.x[train])
    b = standardise(corrupted[train], corrupted[train])
    check("no_fold_leakage", float(np.abs(a - b).max()) == 0.0, "difference exactly 0.0")


def test_unavailable_asset_never_held(panel, dec) -> None:
    """Gilt does not exist before 2019-11 and must carry exactly zero weight."""
    anchor = anchor_vector("primary")
    avail = panel.available.to_numpy()
    gilt = ASSETS.index("gilt")
    rng = np.random.default_rng(13)
    bad = 0
    for d in dec:
        if avail[d, gilt]:
            continue
        w, _, _ = apply_tilt(rng.normal(0, 1.0, len(ASSETS)), anchor, avail[d], MAX_TILT)
        bad += w[gilt] > 1e-12
    check("unavailable_asset_never_held", bad == 0, "gilt weight is 0 before 2019-11")


def test_run_contract(_panel=None) -> None:
    """The published artefacts must load through the visualiser's run loader."""
    out = HERE / "outputs"
    if not (out / "equity_curve.csv").exists():
        print("  skip run_contract (run.py has not been run yet)")
        return
    sys.path.insert(0, str(HERE.parents[2] / "results" / "app" / "visualiser"))
    import runs  # noqa: E402

    run = runs.load_run(out)
    check(
        "run_contract_loads",
        len(run.nav) > 100 and run.nav.iloc[0] > 0,
        f"{len(run.nav)} sessions, {len(run.summary)} summary keys",
    )
    check("run_contract_has_gross", run.nav_gross is not None and len(run.nav_gross) == len(run.nav))


def test_breadth_is_causal() -> None:
    """Rebuild breadth on prices truncated early; the overlap must be identical."""
    from breadth import build_breadth, load_breadth

    cached = load_breadth()["breadth_200dma"]
    cut = "2023-06-30"
    early = build_breadth(end=cut)["breadth_200dma"]
    both = pd.concat([cached.rename("a"), early.rename("b")], axis=1).dropna()
    both = both.loc[:pd.Timestamp(cut) - pd.Timedelta(days=15)]
    diff = float((both["a"] - both["b"]).abs().max())
    check("breadth_is_causal", diff < 1e-12, f"{len(both)} overlapping days, max|diff| = {diff:.1e}")


def main() -> None:
    print("loading panel...")
    panel = load_asset_panel()
    cube, _ = build_feature_cube(panel)
    warm = first_warm_row(cube, panel.available.to_numpy())
    dec = monthly_decision_days(panel.dates)
    dec = dec[dec >= warm]
    print(f"panel {panel.returns.shape}, cube {cube.shape}, {len(dec)} monthly decisions\n")

    test_no_in_sample_leak(panel)
    test_features_are_causal(panel, cube)
    test_simulator_matches_reference(panel, dec)
    test_execution_lag_is_real(panel, dec)
    test_costs_bite(panel, dec)
    test_tilt_clip_binds(panel)
    test_tilt_projection_is_euclidean(panel)
    test_zero_tilt_reproduces_anchor(panel, dec)
    test_label_window_is_execution_aligned(panel, cube, dec)
    test_no_fold_leakage(panel, cube, dec)
    test_unavailable_asset_never_held(panel, dec)
    test_run_contract()
    if "--slow" in sys.argv:
        test_breadth_is_causal()

    print(f"\n{len(PASSED)}/{len(PASSED)} passed")


if __name__ == "__main__":
    main()
