from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
REPO = BACKTEST.parent
for path in (BACKTEST,):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import wf_swing_methods as swing  # noqa: E402


def test_default_mtfrs_sector_map_is_the_labelled_hybrid() -> None:
    mapping = swing.repo_sector_map()

    assert isinstance(mapping, pd.DataFrame)
    assert {"official_pit", "static_unsynced_entity_fallback"} <= set(
        mapping["quality_status"]
    )
    assert mapping.loc[mapping["quality_status"].eq("official_pit"), "is_causal"].all()
    assert not mapping.loc[
        mapping["quality_status"].str.startswith("static_unsynced"), "is_causal"
    ].any()
    posture = swing.sector_data_posture()
    assert posture["data_posture"] == "noncausal-research"
    assert posture["sector_data_posture"] == "official-pit-with-static-unsynced-fallback"


def test_accurate_mtfrs_rejects_static_sector_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "sectors.parquet"
    pd.DataFrame({"ticker": ["A.NS"], "sector_final": ["Industrials"]}).to_parquet(path)

    with pytest.raises(swing.StaticSectorMapError, match="static, non-PIT"):
        swing._load_pit_sector_intervals(path)


def test_static_sector_map_requires_explicit_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(swing, "load_sector_map", lambda: {"A": "Industrials"})
    static = swing.repo_sector_map(allow_static_sector_map=True)

    assert isinstance(static, pd.Series)
    assert static.to_dict() == {"A": "Industrials"}
    posture = swing.sector_output_posture(True)
    assert posture["data_posture"] == "noncausal-diagnostic"
    assert "not eligible" in posture["accuracy_claim"]


def test_official_sector_mode_contains_no_fallback_rows() -> None:
    exact = swing.repo_sector_map(sector_mode="official-pit")

    assert isinstance(exact, pd.DataFrame)
    assert set(exact["quality_status"]) == {"official_pit"}
    assert exact["is_causal"].all()
    posture = swing.sector_output_posture(False, sector_mode="official-pit")
    assert posture["data_posture"] == "causal"


def test_official_sector_mode_excludes_missing_eligible_classification() -> None:
    date = pd.Timestamp("2020-01-02")
    panels = {
        "member": pd.DataFrame({"NOT_IN_ARCHIVE": [True]}, index=[date]),
    }
    with pytest.raises(swing.StaticSectorMapError, match="no exactly classified"):
        swing.enforce_official_sector_coverage(panels, pd.DatetimeIndex([date]))


def test_dated_sector_gate_uses_classification_active_on_each_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    modules = swing.load_strategy_modules(allow_static_sector_map=True)
    mtfrs = modules["mtfrs"]
    dates = pd.DatetimeIndex(pd.bdate_range("2024-01-01", periods=3), name="date")
    history = pd.DataFrame(
        {
            "symbol": ["A", "A", "B", "C"],
            "sector": ["X", "Y", "X", "Y"],
            "effective_from": [dates[0], dates[2], dates[0], dates[0]],
            "effective_to": [dates[1], pd.NaT, pd.NaT, pd.NaT],
        }
    )
    monkeypatch.setattr(mtfrs.data, "sector_map", lambda: history)
    close = pd.DataFrame(
        {
            "A": [100.0, 110.0, 110.0],
            "B": [100.0, 100.0, 120.0],
            "C": [100.0, 101.0, 101.0],
        },
        index=dates,
    )

    member = pd.DataFrame(True, index=dates, columns=close.columns)
    gate = mtfrs.group_gate(close, member, sector_lb=1, top_k=1)

    # On day two A belongs to X, whose A+B average beats Y.
    assert bool(gate.at[dates[1], "A"])
    assert bool(gate.at[dates[1], "B"])
    assert not bool(gate.at[dates[1], "C"])
    # On day three A has moved to Y; only B's X sector leads.
    assert not bool(gate.at[dates[2], "A"])
    assert bool(gate.at[dates[2], "B"])


def test_dedicated_dispatcher_forwards_diagnostic_flag() -> None:
    path = REPO / "strategies" / "multi_timeframe_rs_swing" / "strategy.py"
    spec = importlib.util.spec_from_file_location("mtfrs_dedicated_strategy_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    cmd = module.command(
        module.DEFAULT_GRID,
        module.COSTS,
        "outputs/diagnostic",
        allow_static_sector_map=True,
    )

    assert "--allow-static-sector-map" in cmd

    exact_cmd = module.command(
        module.DEFAULT_GRID,
        module.COSTS,
        "outputs/exact",
        sector_mode="official-pit",
    )
    assert exact_cmd[exact_cmd.index("--sector-mode") + 1] == "official-pit"
