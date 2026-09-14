#!/usr/bin/env python3
"""Unit tests for the joint mom-lowvol / gold champion study."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_BACKTEST = Path(__file__).resolve().parent.parent
_STUDIES = _BACKTEST / "studies"
for path in (_BACKTEST, _STUDIES):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from wf_champion_nested import (  # noqa: E402
    GOLD,
    JointParams,
    build_candidate_prefix_curves,
    combine_sleeves,
    parse_grid,
    scheduled_params,
)
import wf_champion_nested  # noqa: E402
from artifact_contract import MANIFEST_NAME, validate_run_dir  # noqa: E402
from data_api import load_index_asset  # noqa: E402
from wf_family import ScheduledParams, align_extra_frames_to_equity_calendar  # noqa: E402


def test_joint_grid_is_the_full_cartesian_product() -> None:
    combos = parse_grid("top_n=8,25;vol_split=median,tercile;gold_w=0,0.4,0.6")

    assert len(combos) == 12
    assert {(p.top_n, p.vol_split, p.gold_w) for p in combos} == {
        (n, split, gold)
        for n in (8, 25)
        for split in ("median", "tercile")
        for gold in (0.0, 0.4, 0.6)
    }
    assert any(p.top_n == 25 and p.vol_split == "tercile" and p.gold_w == 0.6 for p in combos)


def test_joint_params_validate_every_axis_and_serialize_all_three() -> None:
    params = JointParams(top_n=15, vol_split="median", gold_w=0.4)
    assert params.label == "n15_median_gold0.4"
    assert params.as_dict() == {"top_n": 15, "vol_split": "median", "gold_w": 0.4}
    assert params.equity.top_n == 15 and params.equity.vol_split == "median"

    with pytest.raises(ValueError, match="top_n"):
        JointParams(top_n=0, vol_split="median", gold_w=0.4)
    with pytest.raises(ValueError, match="vol_split"):
        JointParams(top_n=8, vol_split="future", gold_w=0.4)
    with pytest.raises(ValueError, match="gold_w"):
        JointParams(top_n=8, vol_split="median", gold_w=1.0)


def test_gold_scales_equity_without_erasing_the_equity_cash_shortfall() -> None:
    # A nominal top-8 book found only six names, so its raw gross is 75%.
    equity = pd.Series(1.0 / 8.0, index=list("ABCDEF"), dtype=float)
    got = combine_sleeves(equity, 0.4, gold_is_tradable=True)

    assert np.isclose(float(got.loc[GOLD]), 0.4)
    assert np.allclose(got.drop(GOLD).to_numpy(), (1.0 / 8.0) * 0.6)
    assert np.isclose(float(got.sum()), 0.85)  # 15% remains honest cash


def test_unseasoned_gold_is_reassigned_to_equity_not_left_as_a_hole() -> None:
    equity = pd.Series({"AAA": 0.5, "BBB": 0.5})
    got = combine_sleeves(equity, 0.4, gold_is_tradable=False)

    pd.testing.assert_series_equal(got, equity)
    assert GOLD not in got.index


def test_real_gold_special_sessions_are_dropped_without_losing_cumulative_return() -> None:
    market = pd.read_parquet(
        _BACKTEST.parent / "data/db/all_market_adjusted.parquet",
        columns=["date", "is_etf", "is_rights"],
    )
    market["date"] = pd.to_datetime(market["date"])
    ordinary = market[
        (market["date"] >= pd.Timestamp("2013-01-01"))
        & ~market["is_etf"].astype(bool)
        & ~market["is_rights"].astype(bool)
    ]
    # Every ordinary equity session has thousands of rows; the threshold only
    # excludes isolated/special ETF prints and is deliberately far below the
    # top-500 calendar's normal breadth.
    counts = ordinary.groupby("date").size()
    equity_calendar = pd.DatetimeIndex(counts[counts >= 20].index)
    gold = load_index_asset(GOLD, "2013-01-01", "2026-08-07")

    aligned, report = align_extra_frames_to_equity_calendar(
        {GOLD: gold}, equity_calendar
    )
    note = report[GOLD]
    assert note["off_grid_bars_dropped"] == 7
    assert note["off_grid_dates"] == [
        "2013-05-11",
        "2014-03-22",
        "2015-02-28",
        "2020-02-01",
        "2024-03-02",
        "2025-02-01",
        "2026-02-01",
    ]
    assert aligned[GOLD].index.difference(equity_calendar).empty

    # Removing an intermediate off-grid observation changes no common-close
    # return: the next common close contains the whole intervening move.
    first_special = pd.Timestamp(note["off_grid_dates"][0])
    prior = gold.index[gold.index < first_special][-1]
    following = gold.index[gold.index > first_special][0]
    raw_common_return = float(gold.loc[following, "close"] / gold.loc[prior, "close"] - 1.0)
    aligned_return = float(
        aligned[GOLD].loc[following, "close"] / aligned[GOLD].loc[prior, "close"] - 1.0
    )
    assert np.isclose(aligned_return, raw_common_return)


def test_schedule_switches_the_complete_joint_combo_at_fold_boundaries() -> None:
    first = JointParams(25, "tercile", 0.0)
    second = JointParams(8, "median", 0.5)
    schedule = [
        ScheduledParams(first, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-31")),
        ScheduledParams(second, pd.Timestamp("2025-01-01"), pd.Timestamp("2025-12-31")),
    ]

    assert scheduled_params(schedule, pd.Timestamp("2024-12-31")) is first
    assert scheduled_params(schedule, pd.Timestamp("2025-01-01")) is second
    assert scheduled_params(schedule, pd.Timestamp("2025-09-15")).as_dict() == second.as_dict()
    with pytest.raises(ValueError, match="expected one"):
        scheduled_params(schedule, pd.Timestamp("2026-01-01"))


def test_main_publishes_one_atomic_strict_v2_study_aggregate(tmp_path, monkeypatch) -> None:
    final_out = tmp_path / "nested-result"

    def fake_run(args) -> int:
        assert ".staging-" in args.out.name
        args.out.joinpath("summary.json").write_text(json.dumps({
            "strategy": "fixture",
            "start": "2020-01-01",
            "end": "2020-01-02",
        }))
        args.out.joinpath("config.json").write_text(json.dumps({"grid": args.grid}))
        args.out.joinpath("equity_curve.csv").write_text(
            "date,nav\n2020-01-01,1\n2020-01-02,1.01\n"
        )
        args.out.joinpath("folds.csv").write_text(
            "fold,test_start,test_end\n1,2020-01-01,2020-12-31\n"
        )
        return 0

    monkeypatch.setattr(wf_champion_nested, "_run_unpublished", fake_run)
    assert wf_champion_nested.main(["--out", str(final_out)]) == 0

    report = validate_run_dir(final_out, "study_aggregate", compatibility="strict")
    assert report.ok, report.errors
    manifest = json.loads((final_out / MANIFEST_NAME).read_text())
    assert manifest["producer"] == "backtest/studies/wf_champion_nested.py"
    assert not list(tmp_path.glob(".nested-result.staging-*"))
    assert not list(tmp_path.glob(".nested-result.staging-*.publish.lock"))


def test_expanding_folds_reuse_one_causal_full_curve_per_combo(
    tmp_path, monkeypatch,
) -> None:
    """Training prefixes must not rerun a candidate once per annual fold."""
    sessions = pd.bdate_range("2010-01-01", "2013-12-31")
    params = JointParams(8, "median", 0.4)
    gate = type("Gate", (), {
        "eligible_panel": pd.DataFrame({"AAA": True}, index=sessions),
        "label": "fixture",
        "bands": ("top500",),
    })()
    ctx = type("Context", (), {
        "sessions": sessions,
        "folds": [
            (sessions[0], pd.Timestamp("2012-01-02"), pd.Timestamp("2013-01-01")),
            (sessions[0], pd.Timestamp("2013-01-02"), sessions[-1]),
        ],
        "settings": type("Settings", (), {})(),
        "store": object(),
        "universe": gate,
        "coverage": {},
        "glitch_dropped": [],
    })()
    args = wf_champion_nested._parser().parse_args([
        "--grid", "top_n=8;vol_split=median;gold_w=0.4",
        "--train-start", "2010-01-01", "--first-test-start", "2012-01-02",
        "--end", "2013-12-31", "--no-full-reference", "--out", str(tmp_path),
        "--candidate-workers", "1",
    ])
    calls = []

    monkeypatch.setattr(wf_champion_nested, "build_context", lambda args: (ctx, sessions[0], gate))
    monkeypatch.setattr(wf_champion_nested, "band_turnover_floor", lambda *a: pd.DataFrame())

    def fake_run(ctx, selected, cache, tradable_from, start, end):
        calls.append((selected, pd.Timestamp(start), pd.Timestamp(end)))
        idx = sessions[(sessions >= pd.Timestamp(start)) & (sessions <= pd.Timestamp(end))]
        return pd.Series(np.linspace(1.0, 1.5, len(idx)), index=idx)

    def fake_schedule(ctx, schedule, cache, tradable_from, start, end):
        idx = sessions[(sessions >= pd.Timestamp(start)) & (sessions <= pd.Timestamp(end))]
        return pd.Series(np.linspace(1.0, 1.4, len(idx)), index=idx)

    monkeypatch.setattr(wf_champion_nested, "_run", fake_run)
    monkeypatch.setattr(wf_champion_nested, "_run_schedule", fake_schedule)
    monkeypatch.setattr(wf_champion_nested.wf_family, "walk_forward", lambda ctx, args, **kwargs: (
        kwargs["run"](params, sessions[0], pd.Timestamp("2011-12-31")),
        kwargs["run"](params, sessions[0], pd.Timestamp("2012-12-31")),
        {"chosen_params_by_fold": []},
    )[-1])
    assert wf_champion_nested._run_unpublished(args) == 0
    assert calls == [(params, sessions[0], sessions[-1])]


def test_parallel_candidate_curves_are_bitwise_equal_and_grid_ordered(monkeypatch) -> None:
    """Fork completion order must not change a byte of any candidate curve."""
    sessions = pd.bdate_range("2020-01-01", periods=32)
    combos = parse_grid("top_n=8,15;vol_split=median;gold_w=0,0.4")

    class Cache:
        def __init__(self) -> None:
            self.misses = 0

    def fake_run(ctx, params, cache, tradable_from, start, end):
        # The first parent pass is the explicit feature precompute.  Workers
        # inherit the populated cache and may not add another miss.
        if cache.misses == 0:
            cache.misses = len(sessions)
        scale = params.top_n + params.gold_w + (0.25 if params.vol_split == "median" else 0.0)
        values = np.arange(len(sessions), dtype=np.float64) * scale
        return pd.Series(values, index=sessions, name=params.label)

    monkeypatch.setattr(wf_champion_nested, "_run", fake_run)
    serial_cache = Cache()
    parallel_cache = Cache()
    common = (object(), combos, pd.Timestamp("2020-01-01"), sessions[0], sessions[-1])
    serial = build_candidate_prefix_curves(
        common[0], common[1], serial_cache, common[2], common[3], common[4], workers=1
    )
    parallel = build_candidate_prefix_curves(
        common[0], common[1], parallel_cache, common[2], common[3], common[4], workers=3
    )

    assert list(serial) == combos
    assert list(parallel) == combos
    assert parallel_cache.misses == len(sessions)
    for params in combos:
        pd.testing.assert_series_equal(parallel[params], serial[params], check_exact=True)
