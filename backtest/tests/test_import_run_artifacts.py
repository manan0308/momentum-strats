"""Safe local import of finalized artifacts downloaded from Modal."""

from __future__ import annotations

import json
import hashlib
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

BACKTEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKTEST))

from artifact_contract import finalize_staged_run_v2, write_artifact_manifest  # noqa: E402
from collect_all_metrics import _calendar_cagr  # noqa: E402
from import_run_artifacts import discover, import_runs  # noqa: E402


@lru_cache(maxsize=2)
def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _finalized_walkforward(
    root: Path, name: str = "wf_fixture", *, stale_generation: bool = False,
) -> Path:
    run = root / f".{name}.staging-build"
    run.mkdir(parents=True)
    repo = BACKTEST.parent
    pointer = json.loads((repo / "data" / "db" / "current_generation.json").read_text())
    generation_id = pointer["generation_id"] if not stale_generation else "stale-generation"
    manifest_sha = pointer["manifest_sha256"] if not stale_generation else "f" * 64
    adjusted = repo / "data" / "db" / "all_market_adjusted.parquet"
    (run / "equity_curve.csv").write_text(
        "date,nav\n2020-01-01,1\n2020-06-01,0.95\n2021-01-01,1.1\n", encoding="utf-8"
    )
    metrics = _calendar_cagr(run)
    assert metrics is not None
    summary = {
        "strategy": "fixture",
        "mode": "portfolio-walkforward",
        "start": "2020-01-01",
        "end": "2021-01-01",
        "universe": "top500",
        "cagr_pct": metrics["cagr_pct"],
        "sharpe": metrics["sharpe"],
        "max_drawdown_pct": metrics["max_drawdown_pct"],
        "n_folds": 2,
        "research_posture": "historical research window",
        "data_generation_id": generation_id,
        "data_manifest_sha256": manifest_sha,
        "data_generation_legacy": False,
    }
    (run / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (run / "config.json").write_text(json.dumps({
        "data_generation_id": generation_id,
        "data_manifest_sha256": manifest_sha,
        "data_generation_legacy": False,
        "provenance": {
            "data": {
                "inputs": {
                    "prices": {"path": str(adjusted), "sha256": _file_sha256(adjusted)},
                }
            }
        },
    }), encoding="utf-8")
    (run / "folds.csv").write_text(
        "fold,test_start,test_end\n1,2020-01-01,2020-06-30\n2,2020-07-01,2021-01-01\n",
        encoding="utf-8",
    )
    finalize_staged_run_v2(run, "walkforward", producer="test")
    published = root / name
    run.rename(published)
    return published


def test_import_is_dry_run_by_default_then_atomic_on_commit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "download"
        destination = root / "outputs"
        registry = root / "registry.json"
        run = _finalized_walkforward(source)
        rows = import_runs(source, destination, registry=registry)
        assert rows[0]["action"] == "would_import"
        assert not (destination / run.name).exists()
        assert not registry.exists()

        rows = import_runs(source, destination, registry=registry, commit=True)
        assert rows[0]["action"] == "imported"
        assert (destination / run.name / "artifact_manifest.json").is_file()
        assert json.loads(registry.read_text())["imports"][0]["run_name"] == run.name


def test_import_refuses_existing_different_generation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "download"
        destination = root / "outputs"
        run = _finalized_walkforward(source)
        conflict = destination / run.name
        conflict.mkdir(parents=True)
        (conflict / "artifact_manifest.json").write_text("{}")
        try:
            import_runs(source, destination, registry=root / "registry.json", commit=True)
        except FileExistsError:
            pass
        else:
            raise AssertionError("different existing generation must not be overwritten")


def test_import_refuses_corrupt_existing_destination_even_with_same_manifest() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "download"
        destination = root / "outputs"
        run = _finalized_walkforward(source)
        import_runs(source, destination, registry=root / "registry.json", commit=True)
        copied_summary = destination / run.name / "summary.json"
        copied_summary.write_text(copied_summary.read_text() + " ")

        try:
            import_runs(source, destination, registry=root / "registry.json")
        except ValueError as exc:
            assert "existing destination is corrupt or stale" in str(exc)
        else:
            raise AssertionError("a corrupt already-present run must not be trusted")


def test_discover_ignores_private_staging_tree() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        public = _finalized_walkforward(root, "public")
        private_parent = root / ".staging-cache"
        _finalized_walkforward(private_parent, "private")
        assert discover(root) == [public.resolve()]


def test_discover_cannot_reimport_invalidated_quarantine() -> None:
    with tempfile.TemporaryDirectory(dir=BACKTEST.parent) as tmp:
        root = Path(tmp)
        quarantine = root / "invalidated_fold_handoff_20260810"
        _finalized_walkforward(quarantine, "invalid")
        try:
            discover(quarantine)
        except ValueError as exc:
            assert "invalidated/private" in str(exc)
        else:
            raise AssertionError("an explicitly invalidated artifact must not be importable")


def test_import_rejects_manifest_valid_but_stale_data_generation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "download"
        _finalized_walkforward(source, stale_generation=True)
        try:
            discover(source)
        except ValueError as exc:
            assert "stale or mixed" in str(exc)
        else:
            raise AssertionError("stale finalized artifact must not be importable")


def test_import_rejects_manifest_valid_but_mixed_summary_and_curve() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "download"
        run = _finalized_walkforward(source)
        summary_path = run / "summary.json"
        summary = json.loads(summary_path.read_text())
        summary["cagr_pct"] = float(summary["cagr_pct"]) + 1.0
        summary_path.write_text(json.dumps(summary))
        write_artifact_manifest(run, "walkforward", producer="test/mixed", overwrite=True)

        try:
            discover(source)
        except ValueError as exc:
            assert "summary/curve metric mismatch" in str(exc)
        else:
            raise AssertionError("mixed summary and curve must not be importable")
