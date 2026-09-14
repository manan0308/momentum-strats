from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

BACKTEST = Path(__file__).resolve().parents[2]
REPO = BACKTEST.parent
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

import run_strategy
from pipeline.registry import RegistryError, discover_strategies, resolve_strategy, validate_strategy


def test_registry_discovers_11_native_and_5_custom_without_a_name_list() -> None:
    records = discover_strategies()
    assert len(records) == 16
    assert sum(record.style == "native" for record in records) == 11
    assert sum(record.style == "custom" for record in records) == 5
    assert {record.engine for record in records} == {"unified", "dedicated"}
    assert "classic_12_1_momentum" in {record.name for record in records}
    classic = resolve_strategy("classic_12_1_momentum", records)
    assert classic.runtime_name == "momentum_pit"


def test_every_discovered_strategy_validates() -> None:
    for record in discover_strategies():
        validate_strategy(record)


def test_resolve_supports_registry_name_folder_and_path() -> None:
    records = discover_strategies()
    expected = resolve_strategy("classic_12_1_momentum", records)
    assert resolve_strategy(expected.path.parent.name, records) == expected
    assert resolve_strategy(expected.runtime_name, records) == expected
    assert resolve_strategy(expected.path, records) == expected
    with pytest.raises(RegistryError, match="unknown strategy"):
        resolve_strategy("does_not_exist", records)


def test_command_routes_native_and_custom_without_copying_rules() -> None:
    records = discover_strategies()
    native = resolve_strategy("classic_12_1_momentum", records)
    custom = resolve_strategy("gold_diversifier_overlay", records)
    native_cmd = run_strategy.command_for(native, ["--validate-only"])
    custom_cmd = run_strategy.command_for(custom, ["--dry-run"])
    assert Path(native_cmd[1]).resolve() == BACKTEST / "pipeline" / "run.py"
    assert Path(native_cmd[2]).resolve() == native.path
    assert native_cmd[-1] == "--validate-only"
    assert Path(custom_cmd[1]).resolve() == custom.path
    assert custom_cmd[-1] == "--dry-run"


def test_list_json_is_machine_readable() -> None:
    done = subprocess.run(
        [sys.executable, str(BACKTEST / "run_strategy.py"), "list", "--json"],
        cwd=REPO, capture_output=True, text=True, check=True,
    )
    payload = json.loads(done.stdout)
    assert len(payload) == 16
    assert {row["style"] for row in payload} == {"native", "custom"}


def test_front_door_passes_help_to_custom_runner() -> None:
    done = subprocess.run(
        [
            sys.executable,
            str(BACKTEST / "run_strategy.py"),
            "run",
            "gold_diversifier_overlay",
            "--help",
        ],
        cwd=REPO, capture_output=True, text=True,
    )
    assert done.returncode == 0
    assert "--fixed" in done.stdout
    assert "dedicated runner" in done.stdout


def test_custom_gold_commands_use_canonical_index_asset_not_legacy_overlay_csv() -> None:
    gold = resolve_strategy("gold_diversifier_overlay")
    blend = resolve_strategy("champion_blend_lowvol_gold")

    gold_source = gold.path.read_text(encoding="utf-8")
    blend_source = blend.path.read_text(encoding="utf-8")
    assert "data/db/indices.parquet" in gold_source
    assert 'GOLD_ASSET = "index:ETF_GOLDBEES"' in blend_source
    assert "data/overlays/GOLDBEES.csv" not in gold_source
    assert "data/overlays/GOLDBEES.csv" not in blend_source


def test_champion_legacy_override_is_explicit_and_never_leaks_to_v2_source(tmp_path) -> None:
    runner = resolve_strategy("champion_blend_lowvol_gold").path
    legacy = subprocess.run(
        [sys.executable, str(runner), "--legacy-fixed-comparator", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--allow-legacy-components" in legacy.stdout
    assert "--research-posture fixed-research-selected-comparator" in legacy.stdout

    strict_source = tmp_path / "strict-v2-source"
    strict_source.mkdir()
    strict = subprocess.run(
        [
            sys.executable,
            str(runner),
            "--equity-sleeve",
            str(strict_source),
            "--dry-run",
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--allow-legacy-components" not in strict.stdout
    assert "--research-posture fixed-research-selected-comparator" in strict.stdout
