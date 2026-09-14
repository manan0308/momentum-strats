"""The g14 batch is exact, dependency-gated, and crash-auditable."""
from __future__ import annotations

import json
import inspect
import sys
import tempfile
from pathlib import Path

BACKTEST = Path(__file__).resolve().parents[1]
REPO = BACKTEST.parent
sys.path.insert(0, str(REPO))

from backtest.batch.g14_common_window import (  # noqa: E402
    BATCH_ID,
    DATA_GENERATION_ID,
    END,
    FIRST_OOS_SESSION,
    FIRST_TEST_START,
    TRAIN_START,
    WARMUP_START,
    build_manifest,
    code_snapshot,
    launch_phase,
    load_and_validate_manifest,
    prepare_manifest,
)


class _Call:
    def __init__(self, object_id: str) -> None:
        self.object_id = object_id
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class _FakeFunction:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.spawned: list[_Call] = []

    def spawn(self, **kwargs: object) -> _Call:
        self.calls.append(kwargs)
        call = _Call(f"fc-test-{len(self.calls):02d}")
        self.spawned.append(call)
        return call


def test_manifest_is_exactly_21_independent_plus_3_blends() -> None:
    manifest = build_manifest()
    assert manifest["batch_id"] == BATCH_ID
    assert manifest["n_rows"] == 24
    assert manifest["data_generation_id"] == DATA_GENERATION_ID
    assert manifest["window"] == {
        "dedicated_warmup_start": WARMUP_START,
        "load_and_train_start": TRAIN_START,
        "first_test_start": FIRST_TEST_START,
        "first_actual_oos_session": FIRST_OOS_SESSION,
        "end": END,
    }
    rows = manifest["rows"]
    assert len([row for row in rows if row["phase"] == "independent"]) == 21
    assert len([row for row in rows if row["phase"] == "downstream_blend"]) == 3
    assert len({row["job_id"] for row in rows}) == 24
    assert len({row["output_name"] for row in rows}) == 24
    assert {row["universe"] for row in rows} == {"top500", "top750", "top1000"}
    for row in rows[:21]:
        assert row["strategy_args"][row["strategy_args"].index("--train-start") + 1] == TRAIN_START
        assert row["strategy_args"][row["strategy_args"].index("--first-test-start") + 1] == FIRST_TEST_START
        assert row["strategy_args"][row["strategy_args"].index("--end") + 1] == END
        if row["runner_style"] == "dedicated":
            assert row["strategy_args"][row["strategy_args"].index("--warmup-start") + 1] == WARMUP_START
    for row in rows[21:]:
        assert row["dependencies"] == [f"momentum_low_volatility__{row['universe']}"]
        assert row["output_name"].startswith("canonical_g14_champion_blend_lowvol_gold40_")
        assert "quote-ineligible" in row["research_posture"]
    mtfrs = [row for row in rows if row["strategy"] == "multi_timeframe_rs_swing"]
    assert len(mtfrs) == 3
    assert all(row["research_posture"] == "noncausal-research" for row in mtfrs)


def test_preview_never_spawns_and_execute_persists_every_call_id() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest_path = root / "manifest.json"
        registry_path = root / "calls.json"
        prepare_manifest(manifest_path)
        fake = _FakeFunction()

        preview = launch_phase(
            "independent", fake,
            manifest_path=manifest_path, registry_path=registry_path, execute=False,
        )
        assert len(preview) == 21
        assert fake.calls == []
        assert not registry_path.exists()

        launched = launch_phase(
            "independent", fake,
            manifest_path=manifest_path, registry_path=registry_path, execute=True,
        )
        registry = json.loads(registry_path.read_text())
        assert len(launched) == len(fake.calls) == len(registry["calls"]) == 21
        assert {row["call_id"] for row in launched} == {
            record["call_id"] for record in registry["calls"].values()
        }
        assert all(record["status"] == "running" for record in registry["calls"].values())
        assert all(
            call["expected_code_snapshot_sha256"] == registry["code_snapshot_sha256"]
            for call in fake.calls
        )
        assert {call["expected_output_name"] for call in fake.calls} == {
            row["output_name"] for row in preview
        }


def test_blends_cannot_launch_until_matching_lowvol_calls_succeed() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest_path = root / "manifest.json"
        registry_path = root / "calls.json"
        prepare_manifest(manifest_path)
        fake = _FakeFunction()
        try:
            launch_phase(
                "downstream_blend", fake,
                manifest_path=manifest_path, registry_path=registry_path, execute=True,
            )
        except RuntimeError as exc:
            assert "dependency-gated" in str(exc)
        else:
            raise AssertionError("blend phase launched without completed low-volatility sleeves")
        assert fake.calls == []


def test_spawn_is_cancelled_if_call_id_cannot_be_persisted(monkeypatch) -> None:
    import backtest.batch.g14_common_window as batch

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest_path = root / "manifest.json"
        registry_path = root / "calls.json"
        prepare_manifest(manifest_path)
        fake = _FakeFunction()
        real_write = batch._write_json_atomic
        writes = 0

        def fail_on_returned_id(path, payload):
            nonlocal writes
            writes += 1
            if writes == 3:
                raise OSError("simulated fsync failure")
            real_write(path, payload)

        monkeypatch.setattr(batch, "_write_json_atomic", fail_on_returned_id)
        try:
            launch_phase(
                "independent", fake,
                manifest_path=manifest_path, registry_path=registry_path, execute=True,
            )
        except OSError as exc:
            assert "simulated fsync failure" in str(exc)
        else:
            raise AssertionError("launch continued after call-ID persistence failed")
        assert len(fake.spawned) == 1
        assert fake.spawned[0].cancelled is True
        registry = json.loads(registry_path.read_text())
        assert registry["calls"]["calm_and_fresh_momentum__top500"]["status"] == "spawning"


def test_prepared_manifest_revalidates_current_code_snapshot() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "manifest.json"
        prepared = prepare_manifest(path)
        loaded = load_and_validate_manifest(path)
        assert loaded["code_snapshot"]["sha256"] == prepared["code_snapshot"]["sha256"]


def test_code_snapshot_excludes_generated_output_copies() -> None:
    paths = {record["path"] for record in code_snapshot()["files"]}
    assert "backtest/outputs/verify_sw_port.py" not in paths
    assert not any(path.startswith("backtest/outputs/") for path in paths)


def test_modal_entrypoint_accepts_monitor_and_hyphenated_launch_actions() -> None:
    import modal_backtests

    raw_entrypoint = modal_backtests.g14_batch.info.raw_f
    signature = inspect.signature(raw_entrypoint)
    assert signature.parameters["action"].default == "plan"
    assert signature.parameters["execute"].default is False
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        manifest = root / "manifest.json"
        registry = root / "calls.json"
        prepare_manifest(manifest)
        raw_entrypoint(
            action="launch-independent",
            manifest=str(manifest), registry=str(registry), execute=False,
        )
        raw_entrypoint(
            action="status", manifest=str(manifest), registry=str(registry), execute=False,
        )
        try:
            raw_entrypoint(
                action="launch-blends",
                manifest=str(manifest), registry=str(registry), execute=False,
            )
        except RuntimeError as exc:
            assert "dependency-gated" in str(exc)
        else:
            raise AssertionError("blend action bypassed dependency gate")
