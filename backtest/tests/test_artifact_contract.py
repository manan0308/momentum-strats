"""Regression tests for the versioned run-artifact contract."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BACKTEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKTEST))

from artifact_contract import (  # noqa: E402
    ARTIFACT_CONTRACT_VERSION,
    CONTRACTS,
    MANIFEST_NAME,
    finalize_staged_run_v2,
    validate_run_dir,
    write_artifact_manifest,
)
from pipeline.publication import run_publication_lock  # noqa: E402


def _write(path: Path, text: str) -> None:
    path.write_text(text)


def _walkforward_summary(*, maxdd: float = -20.0) -> dict[str, object]:
    return {
        "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
        "run_type": "walkforward",
        "strategy": "test",
        "mode": "portfolio",
        "start": "2020-01-01",
        "end": "2021-01-01",
        "universe": "fixture",
        "cagr_pct": 10.0,
        "sharpe": 1.0,
        "max_drawdown_pct": maxdd,
        "n_folds": 1,
    }


class ArtifactContractTests(unittest.TestCase):
    def _run(self, root: Path, *, maxdd: float = -20.0, folds: bool = True) -> Path:
        run = root / "wf_fixture"
        run.mkdir()
        _write(run / "summary.json", json.dumps(_walkforward_summary(maxdd=maxdd)))
        _write(
            run / "config.json",
            json.dumps(
                {
                    "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
                    "run_type": "walkforward",
                }
            ),
        )
        _write(run / "equity_curve.csv", "date,nav\n2020-01-01,1\n2021-01-01,1.1\n")
        if folds:
            _write(
                run / "folds.csv",
                "fold,test_start,test_end\n1,2020-01-01,2021-01-01\n",
            )
        return run

    def test_strict_walkforward_contract_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(
                run / "benchmark_curve.csv",
                "date,nav\n2020-01-01,1\n2021-01-01,1.08\n",
            )
            report = validate_run_dir(run, compatibility="strict")
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(report.run_type, "walkforward")
            self.assertEqual(report.schema_version, ARTIFACT_CONTRACT_VERSION)

    def test_standard_publisher_artifacts_are_allowed_for_every_run_type(self) -> None:
        """Keep strict allowlists aligned with the files standard writers emit."""
        published = {
            "engine": {
                "equity_curve.csv", "summary.json", "config.json", "trades.csv",
                "yearly_returns.csv", "monthly_returns.csv", "exposure.csv",
                "trades_detail.csv", "signals.csv", "open_positions.csv",
                "candidates.csv", "benchmark.csv", "excluded_glitches.csv",
            },
            "walkforward": {
                "equity_curve.csv", "summary.json", "config.json", "folds.csv",
                "benchmark_curve.csv", "full_period_reference_curve.csv",
            },
            "combine": {
                "equity_curve.csv", "summary.json", "config.json", "components.csv",
                "attribution.csv", "yearly_returns.csv",
            },
            "study_aggregate": {"summary.json"},
        }
        self.assertEqual(set(published), set(CONTRACTS))
        for run_type, artifacts in published.items():
            with self.subTest(run_type=run_type):
                self.assertFalse(artifacts - CONTRACTS[run_type].allowed)

    def test_walkforward_manifest_accepts_emitted_benchmark_curve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(
                run / "benchmark_curve.csv",
                "date,nav\n2020-01-01,1\n2021-01-01,1.08\n",
            )
            manifest = write_artifact_manifest(
                run,
                "walkforward",
                producer="tests/test_artifact_contract.py:walkforward",
            )

            payload = json.loads(manifest.read_text())
            self.assertIn("benchmark_curve.csv", {row["path"] for row in payload["artifacts"]})
            self.assertTrue(validate_run_dir(run, compatibility="strict").ok)

    def test_v2_missing_required_artifact_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp), folds=False)
            report = validate_run_dir(run, compatibility="legacy")
            self.assertFalse(report.ok)
            self.assertIn("missing_artifact", {issue.code for issue in report.errors})

    def test_implicit_v1_missing_artifact_is_a_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "wf_legacy"
            run.mkdir()
            summary = _walkforward_summary()
            summary.pop("artifact_contract_version")
            summary.pop("run_type")
            _write(run / "summary.json", json.dumps(summary))
            _write(run / "equity_curve.csv", "date,nav\n2020-01-01,1\n2021-01-01,1.1\n")
            report = validate_run_dir(run, "walkforward", compatibility="legacy")
            self.assertTrue(report.ok)
            self.assertIn("missing_artifact", {issue.code for issue in report.warnings})

    def test_legacy_curve_is_not_rewritten_or_subject_to_v2_nav_unit_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "legacy_units"
            run.mkdir()
            summary = _walkforward_summary()
            summary.pop("artifact_contract_version")
            summary.pop("run_type")
            _write(run / "summary.json", json.dumps(summary))
            _write(run / "equity_curve.csv", "date,nav\n2020-01-01,1\n2020-01-02,1000000\n")
            report = validate_run_dir(run, "walkforward", compatibility="legacy")
            self.assertNotIn(
                "nav_unit_discontinuity",
                {issue.code for issue in (*report.errors, *report.warnings)},
            )

    def test_positive_max_drawdown_is_rejected_in_v2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp), maxdd=20.0)
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("positive_max_drawdown", {issue.code for issue in report.errors})

    def test_strict_v2_allows_severe_crash_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(
                run / "equity_curve.csv",
                "date,nav\n2020-01-01,1\n2020-03-23,0.05\n2021-01-01,0.9\n",
            )
            report = validate_run_dir(run, compatibility="strict")
            self.assertTrue(report.ok, report.errors)

    def test_finalizer_rejects_nav_unit_discontinuity_before_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / ".wf_corrupt.staging-test"
            stage.mkdir()
            summary = _walkforward_summary()
            summary.pop("artifact_contract_version")
            summary.pop("run_type")
            _write(stage / "summary.json", json.dumps(summary))
            _write(stage / "config.json", "{}\n")
            _write(
                stage / "equity_curve.csv",
                "date,nav\n2020-01-01,1\n2020-01-02,1000000\n",
            )
            _write(stage / "folds.csv", "fold,test_start,test_end\n1,2020-01-01,2021-01-01\n")

            with self.assertRaisesRegex(ValueError, "nav_unit_discontinuity"):
                finalize_staged_run_v2(
                    stage,
                    "walkforward",
                    producer="tests/reject-corrupt-nav",
                )
            self.assertFalse((stage / MANIFEST_NAME).exists())

    def test_strict_v2_rejects_malformed_curve_chronology_and_ruin_recovery(self) -> None:
        curves = {
            "duplicate dates": (
                "date,nav\n2020-01-01,1\n2020-01-01,1.1\n",
                "non_increasing_curve_dates",
            ),
            "recovery after zero": (
                "date,nav\n2020-01-01,1\n2020-06-01,0\n2021-01-01,0.2\n",
                "nav_recovery_after_zero",
            ),
            "one row": (
                "date,nav\n2020-01-01,1\n",
                "insufficient_curve_rows",
            ),
        }
        for label, (curve, expected) in curves.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                run = self._run(Path(tmp))
                _write(run / "equity_curve.csv", curve)
                report = validate_run_dir(run, compatibility="strict")
                self.assertIn(expected, {issue.code for issue in report.errors})

    def test_strict_v2_rejects_summary_curve_window_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            summary = json.loads((run / "summary.json").read_text())
            summary["end"] = "2020-12-31"
            _write(run / "summary.json", json.dumps(summary))
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("curve_window_mismatch", {issue.code for issue in report.errors})

    def test_strict_v2_rejects_symlinks_before_publication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            (run / "report").mkdir()
            (run / "report" / "report.html").symlink_to(run / "summary.json")
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("artifact_symlink", {issue.code for issue in report.errors})
            with self.assertRaisesRegex(ValueError, "artifact_symlink"):
                write_artifact_manifest(run, "walkforward", producer="tests/symlink")

    def test_unknown_v2_artifact_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(run / "mystery.bin", "not in the v2 contract")
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("unknown_artifact", {issue.code for issue in report.errors})

    def test_strict_v2_rejects_malformed_config_and_manifest_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(run / "config.json", "[]\n")
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("invalid_config", {issue.code for issue in report.errors})

        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            _write(run / MANIFEST_NAME, "[]\n")
            report = validate_run_dir(run, compatibility="strict")
            self.assertIn("invalid_manifest", {issue.code for issue in report.errors})

    def test_manifest_is_hashed_and_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run = self._run(Path(tmp))
            report_dir = run / "report"
            report_dir.mkdir()
            _write(report_dir / "report.html", "<h1>evidence</h1>\n")
            manifest = write_artifact_manifest(
                run,
                "walkforward",
                producer="tests/test_artifact_contract.py",
            )
            self.assertEqual(manifest.name, MANIFEST_NAME)
            payload = json.loads(manifest.read_text())
            self.assertEqual(payload["artifact_contract_version"], ARTIFACT_CONTRACT_VERSION)
            self.assertEqual(payload["run_type"], "walkforward")
            self.assertIn("report/report.html", {row["path"] for row in payload["artifacts"]})
            self.assertTrue(all(len(row["sha256"]) == 64 for row in payload["artifacts"]))
            self.assertFalse(manifest.with_suffix(".json.tmp").exists())
            self.assertTrue(validate_run_dir(run, compatibility="strict").ok)

            payload = json.loads(manifest.read_text())
            payload["artifact_contract_version"] = 1
            _write(manifest, json.dumps(payload))
            wrong_version = validate_run_dir(run, compatibility="legacy")
            self.assertIn("manifest_version", {issue.code for issue in wrong_version.errors})
            write_artifact_manifest(
                run,
                "walkforward",
                producer="tests/restore-manifest-version",
                overwrite=True,
            )
            with run_publication_lock(run):
                with self.assertRaisesRegex(RuntimeError, "another publisher"):
                    write_artifact_manifest(
                        run,
                        "walkforward",
                        producer="tests/concurrent",
                        overwrite=True,
                    )

            _write(run / "summary.json", (run / "summary.json").read_text() + " ")
            tampered = validate_run_dir(run, compatibility="strict")
            self.assertIn("manifest_size", {issue.code for issue in tampered.errors})
            write_artifact_manifest(
                run,
                "walkforward",
                producer="tests/finalise",
                overwrite=True,
            )
            self.assertTrue(validate_run_dir(run, compatibility="strict").ok)

    def test_legacy_shaped_output_can_only_be_finalised_inside_private_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ordinary = self._run(root)
            with self.assertRaisesRegex(ValueError, "private .staging-"):
                finalize_staged_run_v2(
                    ordinary,
                    "walkforward",
                    producer="tests/forbidden-in-place",
                )

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / ".wf_fixture.staging-test"
            stage.mkdir()
            summary = _walkforward_summary()
            summary.pop("artifact_contract_version")
            summary.pop("run_type")
            _write(stage / "summary.json", json.dumps(summary))
            _write(stage / "config.json", "{}\n")
            _write(stage / "equity_curve.csv", "date,nav\n2020-01-01,1\n2021-01-01,1.1\n")
            _write(stage / "folds.csv", "fold,test_start,test_end\n1,2020-01-01,2021-01-01\n")

            manifest = finalize_staged_run_v2(
                stage,
                "walkforward",
                producer="tests/staged-finaliser",
            )

            self.assertEqual(manifest, (stage / MANIFEST_NAME).resolve())
            self.assertTrue(validate_run_dir(stage, "walkforward", compatibility="strict").ok)
            self.assertEqual(json.loads((stage / "config.json").read_text())["run_type"], "walkforward")

if __name__ == "__main__":
    unittest.main()
