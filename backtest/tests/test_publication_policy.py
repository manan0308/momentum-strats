"""Static guardrails for the audited v2/data publication boundaries."""

from __future__ import annotations

from pathlib import Path


REPO = Path(__file__).resolve().parents[2]


def _source(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def test_every_active_v2_directory_writer_uses_transactional_publication() -> None:
    required = {
        "backtest/pipeline/runner.py": "atomic_run_directory(out_dir)",
        "backtest/run_backtest.py": "atomic_run_directory(args.out)",
        "backtest/combine/combine.py": "atomic_run_directory(out_dir)",
    }
    for relative, boundary in required.items():
        text = _source(relative)
        assert boundary in text, f"{relative} lost its transactional directory boundary"
        assert "write_artifact_manifest(" in text, f"{relative} lost strict final-manifest publication"


def test_all_dedicated_dispatchers_publish_transactional_strict_v2() -> None:
    wrappers = {
        "strategies/champion_blend_lowvol_gold/strategy.py": "validate_run_dir(stage, \"combine\"",
        "strategies/gold_diversifier_overlay/strategy.py": "finalize_staged_run_v2(",
        "strategies/kaufman_adaptive_swing/strategy.py": "finalize_staged_run_v2(",
        "strategies/multi_timeframe_rs_swing/strategy.py": "finalize_staged_run_v2(",
        "strategies/weinstein_stage2_swing/strategy.py": "finalize_staged_run_v2(",
    }
    for relative, finalizer in wrappers.items():
        text = _source(relative)
        assert "atomic_run_directory(final_out)" in text
        assert finalizer in text


def test_nested_champion_uses_atomic_study_aggregate_publication() -> None:
    text = _source("backtest/studies/wf_champion_nested.py")
    assert "atomic_run_directory(final_out)" in text
    assert 'finalize_staged_run_v2(\n            stage,\n            "study_aggregate"' in text


def test_legacy_direct_writers_cannot_be_promoted_in_place() -> None:
    production = [
        path
        for path in (REPO / "backtest").rglob("*.py")
        if "tests" not in path.parts and path.name != "artifact_contract.py"
    ]
    offenders = [str(path.relative_to(REPO)) for path in production if "promote_run_to_v2(" in path.read_text()]
    assert offenders == []
    assert "promote" not in _source("backtest/artifact_contract.py").split("def main", 1)[1]


def test_canonical_parquet_writes_use_reopened_atomic_publication() -> None:
    allowed_direct = {
        # This session-repair path performs a stronger full date/symbol-key
        # reopen validation inside atomic_target before replacement.
        "data/94-26 backtest data/pipeline/insert_missing_sessions.py",
        # The shared primitive itself must call the serializer.
        "data/ops_safety.py",
    }
    offenders = []
    for path in (REPO / "data").rglob("*.py"):
        relative = str(path.relative_to(REPO))
        if path.name.startswith("test_") or "/tests/" in relative:
            continue
        if ".to_parquet(" in path.read_text() and relative not in allowed_direct:
            offenders.append(relative)
    assert offenders == []
    safety = _source("data/ops_safety.py")
    assert "_validate_staged_parquet(frame, staged)" in safety
    assert "np.array_equal(expected, actual_values" in safety


def test_active_canonical_compatibility_writers_hold_refresh_lock() -> None:
    for relative in (
        "data/tools/build_db.py",
        "data/pit_patches/build_ca_fixes.py",
        "data/tools/validate_index_assets.py",
    ):
        text = _source(relative)
        assert "refresh_lock(" in text, f"{relative} can publish without a refresh lock"
        assert "atomic_" in text, f"{relative} can publish without an atomic primitive"
