#!/usr/bin/env python3
"""Tests for the RAM-15 walk-forward harness.

Runnable either way::

    python3 tests/test_wf_ram15.py
    pytest tests/test_wf_ram15.py

The synthetic tests pin the score algebra and the fold layout. The end-to-end
test runs a deliberately small sweep (2 combos, 2 folds) on the real PIT price
package and checks the output contract plus the property that makes the study
worth anything: the parameters written into ``folds.csv`` come from the grid,
and the stitched curve is finite and ordered.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parent.parent
if str(_BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKTEST_DIR))

import walkforward as generic_wf  # noqa: E402
from wf_all_market import build_family as build_all_market_family  # noqa: E402
from wf_family import ScheduledParams  # noqa: E402
from data_api import OhlcvStore, Universe, UniverseSpec  # noqa: E402
from engine import MarketView  # noqa: E402
from wf_ram15 import (  # noqa: E402
    CrossSectionCache,
    Ram15Params,
    RunSettings,
    _splice_tail,
    fold_edges,
    fold_metadata,
    parse_grid,
    ram15_weight_fn,
    run_schedule,
    stitch,
)


def _ramp_store(n_symbols: int = 8, n_days: int = 500) -> OhlcvStore:
    """Symbols with distinct, monotone trends so the ranking is predictable."""
    dates = pd.bdate_range("2020-01-01", periods=n_days)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(n_symbols):
        drift = 1.0 + 0.0002 * (i + 1)
        close = 100.0 * np.power(drift, np.arange(n_days, dtype=float))
        frames[f"SYM{i:02d}"] = pd.DataFrame(
            {
                "open": close,
                "high": close * 1.001,
                "low": close * 0.999,
                "close": close,
                "volume": np.full(n_days, 1e7),
            },
            index=dates,
        )
    return OhlcvStore(frames)


def _view(store: OhlcvStore) -> MarketView:
    calendar = store.calendar()
    return MarketView(store, calendar[-1], store.symbols, calendar=calendar)


def test_parse_grid_builds_the_cartesian_product() -> None:
    combos = parse_grid("w6m=0.5,0.9;n_hold=10,15")
    assert len(combos) == 4
    assert {c.w6m for c in combos} == {0.5, 0.9}
    assert {c.n_hold for c in combos} == {10, 15}
    assert all(np.isclose(c.w3m, 1.0 - c.w6m) for c in combos)
    for bad in ("w6m=0.5", "lookback=63;n_hold=10", ""):
        try:
            parse_grid(bad)
        except ValueError:
            continue
        raise AssertionError(f"parse_grid accepted {bad!r}")


def test_weight_fn_picks_the_strongest_names_equal_weight() -> None:
    store = _ramp_store()
    params = Ram15Params(w6m=0.7, n_hold=3)
    weights = ram15_weight_fn(params)(_view(store))
    assert len(weights) == 3
    assert np.isclose(weights.sum(), 1.0)
    assert np.allclose(weights.to_numpy(), 1.0 / 3.0)
    # Drift rises with the symbol index, so the fastest three must be the book.
    assert sorted(weights.index) == ["SYM05", "SYM06", "SYM07"]


def test_short_book_leaves_the_balance_in_cash() -> None:
    """Only two names clear the trend gate, so exposure must be 2 / n_hold."""
    dates = pd.bdate_range("2020-01-01", periods=500)
    up = 100.0 * np.power(1.001, np.arange(500, dtype=float))
    down = 100.0 * np.power(0.999, np.arange(500, dtype=float))
    frames = {}
    for i in range(6):
        close = up if i < 2 else down
        frames[f"SYM{i:02d}"] = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close,
             "volume": np.full(500, 1e7)},
            index=dates,
        )
    store = OhlcvStore(frames)
    weights = ram15_weight_fn(Ram15Params(w6m=0.5, n_hold=5))(_view(store))
    assert len(weights) == 2
    assert np.isclose(weights.sum(), 2.0 / 5.0)


def test_cross_section_cache_reuses_a_date_across_params() -> None:
    store = _ramp_store()
    cache = CrossSectionCache()
    view = _view(store)
    first = ram15_weight_fn(Ram15Params(w6m=0.5, n_hold=3), cache)(view)
    second = ram15_weight_fn(Ram15Params(w6m=0.9, n_hold=3), cache)(view)
    assert cache.misses == 1 and cache.hits == 1
    assert not first.empty and not second.empty


def test_cross_section_cache_rejects_a_changed_eligible_set() -> None:
    store = _ramp_store()
    cache = CrossSectionCache()
    calendar = store.calendar()
    date = calendar[-1]
    ram15_weight_fn(Ram15Params(w6m=0.5, n_hold=3), cache)(
        MarketView(store, date, store.symbols, calendar=calendar)
    )
    try:
        ram15_weight_fn(Ram15Params(w6m=0.5, n_hold=3), cache)(
            MarketView(store, date, store.symbols[:4], calendar=calendar)
        )
    except RuntimeError:
        return
    raise AssertionError("cache served a section computed for a different universe")


def test_weight_fn_cannot_see_past_its_as_of_date() -> None:
    """Truncating the store after the decision date must not move the book."""
    store = _ramp_store(n_days=600)
    calendar = store.calendar()
    date = calendar[400]
    full = ram15_weight_fn(Ram15Params(w6m=0.7, n_hold=3))(
        MarketView(store, date, store.symbols, calendar=calendar)
    )
    cut = store.truncate(date)
    truncated = ram15_weight_fn(Ram15Params(w6m=0.7, n_hold=3))(
        MarketView(cut, date, cut.symbols, calendar=cut.calendar())
    )
    assert sorted(full.index) == sorted(truncated.index)


def test_fold_edges_tile_the_test_span_without_overlap() -> None:
    sessions = pd.DatetimeIndex(pd.bdate_range("2014-01-01", "2026-07-24"))
    folds = fold_edges(sessions, "2017-01-01", 12)
    assert len(folds) == 10
    assert all(train_start == sessions[0] for train_start, _, _ in folds)
    assert str(folds[0][1].date()) == "2017-01-01"
    assert str(folds[0][2].date()) == "2017-12-31"
    for (_, _, prev_end), (_, next_start, _) in zip(folds, folds[1:]):
        assert next_start == prev_end + pd.Timedelta(days=1)
    assert folds[-1][2] <= sessions[-1]


def test_fold_metadata_marks_truncated_final_fold() -> None:
    sessions = pd.DatetimeIndex(pd.bdate_range("2025-01-01", "2026-07-24"))
    complete = fold_metadata(
        sessions, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31"), 12
    )
    partial = fold_metadata(
        sessions, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-07-24"), 12
    )
    assert complete["is_complete"] is True
    assert partial["is_complete"] is False
    assert partial["test_sessions"] < complete["test_sessions"]


def test_generic_fold_edges_are_disjoint_and_validate_lengths() -> None:
    sessions = pd.DatetimeIndex(pd.bdate_range("2020-01-01", "2023-07-31"))
    folds = generic_wf.fold_edges(sessions, 2.0, 6)
    for (_, _, prev_end), (_, next_start, _) in zip(folds, folds[1:]):
        assert next_start == prev_end + pd.Timedelta(days=1)
    for train_years, test_months in ((0.0, 6), (2.0, 0)):
        try:
            generic_wf.fold_edges(sessions, train_years, test_months)
        except ValueError:
            continue
        raise AssertionError("generic fold_edges accepted a non-positive span")


def test_stitch_chains_segments_multiplicatively() -> None:
    a = pd.Series([1.0, 1.1], index=pd.to_datetime(["2020-01-01", "2020-01-02"]))
    b = pd.Series([5.0, 10.0], index=pd.to_datetime(["2020-01-02", "2020-01-03"]))
    curve = stitch([a, b])
    assert np.isclose(curve.iloc[0], 1.0)
    assert np.isclose(curve.iloc[-1], 2.2)  # 1.1 rebased then doubled
    assert curve.index.is_monotonic_increasing


def test_stitch_keeps_first_session_of_disjoint_fold() -> None:
    a = pd.Series([1.0, 1.1], index=pd.to_datetime(["2020-01-01", "2020-01-02"]))
    b = pd.Series([5.0, 10.0], index=pd.to_datetime(["2020-01-03", "2020-01-04"]))
    curve = stitch([a, b])
    assert curve.index.tolist() == list(pd.to_datetime([
        "2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"
    ]))
    assert np.allclose(curve.to_numpy(), [1.0, 1.1, 1.1, 2.2])


def test_continuous_schedule_keeps_live_book_across_fold_boundary() -> None:
    store = _ramp_store(n_days=500)
    universe = Universe(store, UniverseSpec(min_turnover_cr=0.0))
    dates = store.calendar()
    boundary = dates[350]
    schedule = [
        (Ram15Params(0.5, 3), dates[1], boundary - pd.Timedelta(days=1)),
        (Ram15Params(0.9, 3), boundary, dates[-1]),
    ]
    nav = run_schedule(
        store,
        universe,
        schedule,
        RunSettings("monthly", "flat", 0.0, 0.0, 1_000_000.0),
        CrossSectionCache(),
    )
    assert nav.index.equals(dates[1:])
    # A restarted fold records a flat 1.0 here.  The uninterrupted run remains
    # invested and earns the boundary session's return before the new fold's
    # first rebalance decision.
    assert not np.isclose(float(nav.pct_change().loc[boundary]), 0.0)


def test_all_market_portfolio_family_exposes_continuous_schedule() -> None:
    store = _ramp_store(n_days=500)
    universe = Universe(store, UniverseSpec(min_turnover_cr=0.0))
    dates = store.calendar()
    settings = RunSettings("monthly", "flat", 0.0, 0.0, 1_000_000.0)
    combos, _run, _fields, _tie, _extra, scheduled = build_all_market_family(
        "momentum", "lookback=63;top_n=3", store, universe, settings, dates
    )
    assert scheduled is not None
    boundary = dates[350]
    locked = [
        ScheduledParams(combos[0], dates[0], boundary - pd.Timedelta(days=1)),
        ScheduledParams(combos[0], boundary, dates[-1]),
    ]
    nav = scheduled(locked, dates[0], dates[-1])
    assert nav.index.equals(dates)
    assert not np.isclose(float(nav.pct_change().loc[boundary]), 0.0)


def test_splice_tail_rescales_the_extension_to_the_joint() -> None:
    idx = pd.to_datetime(["2026-04-22", "2026-04-23", "2026-04-24"])
    head = pd.DataFrame(
        {"open": 100.0, "high": 100.0, "low": 100.0, "close": [98.0, 99.0, 100.0],
         "volume": 1.0},
        index=idx,
    )
    tail_idx = pd.to_datetime(["2026-04-23", "2026-04-24", "2026-04-27"])
    tail = pd.DataFrame(
        {"open": 50.0, "high": 50.0, "low": 50.0, "close": [49.5, 50.0, 55.0],
         "volume": 1.0},
        index=tail_idx,
    )
    merged, extended = _splice_tail(head, tail)
    assert extended
    assert len(merged) == 4
    # 10% up in the tail source must arrive as 10% up on the spliced level.
    assert np.isclose(float(merged["close"].iloc[-1]), 110.0)


def test_walkforward_end_to_end_on_real_data() -> None:
    """Two combos, two folds, real PIT prices: check the run contract."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "wf"
        proc = subprocess.run(
            [
                sys.executable, str(_BACKTEST_DIR / "wf_ram15.py"),
                "--grid", "w6m=0.5,0.9;n_hold=10",
                "--train-start", "2014-01-01",
                "--first-test-start", "2017-01-01",
                "--end", "2018-12-31",
                "--out", str(out),
            ],
            capture_output=True, text=True, timeout=2400,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

        folds = pd.read_csv(out / "folds.csv")
        assert len(folds) == 2
        assert set(folds["chosen_w6m"]) <= {0.5, 0.9}
        assert set(folds["chosen_n_hold"]) == {10}
        assert folds["test_start"].tolist() == ["2017-01-01", "2018-01-01"]

        curve = pd.read_csv(out / "equity_curve.csv", parse_dates=["date"])
        assert list(curve.columns) == ["date", "nav"]
        assert curve["date"].is_monotonic_increasing
        assert curve["date"].is_unique
        assert np.isfinite(curve["nav"]).all()
        assert (curve["nav"] > 0.0).all()
        assert np.isclose(float(curve["nav"].iloc[0]), 1.0)

        summary = json.loads((out / "summary.json").read_text())
        assert summary["n_folds"] == 2
        assert summary["mode"] == "portfolio-walkforward"
        assert summary["oos_execution"] == "continuous-live"
        assert len(summary["chosen_params_by_fold"]) == 2
        assert summary["sharpe"] is not None
        assert summary["full_period_reference"]["start"] == summary["start"]
        assert summary["full_period_reference"]["end"] == summary["end"]
        assert summary["n_complete_folds"] == 2
        assert summary["n_partial_folds"] == 0
        assert summary["research_label"] == (
            "fold-causal, research-selected walk-forward estimate"
        )
        assert summary["benchmark"]["name"] == "NIFTY500"
        assert (out / "benchmark_curve.csv").exists()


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
