"""Pins for metric discovery and legacy convention normalisation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BACKTEST = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKTEST))

import collect_all_metrics as collector  # noqa: E402
from artifact_contract import finalize_staged_run_v2  # noqa: E402


class CollectAllMetricsTests(unittest.TestCase):
    def test_every_discovered_source_exists_and_omd_is_current(self) -> None:
        sources = collector.summary_sources()
        self.assertTrue(sources)
        self.assertTrue(all(path.is_file() for path in sources))
        omd = [path for path in sources if "wf_omd_chains" in str(path)]
        self.assertEqual(len(omd), 9)

    def test_relocated_ml_evidence_uses_studies_paths(self) -> None:
        relative = {str(path.relative_to(collector.REPO)) for path in collector.summary_sources()}
        expected = {
            "backtest/studies/ml_ranker_v2/outputs/ctl_mom121_buf60/summary.json",
            "backtest/studies/ml_ranker_v2/outputs/lowvol_v2_rank_n8/summary.json",
            "backtest/studies/dmn_stock/outputs/summary.json",
            "backtest/studies/ml_ranker/outputs/summary.json",
        }
        self.assertTrue(expected <= relative)
        self.assertFalse(any(path.startswith("backtest/ml_ranker") for path in relative))
        self.assertFalse(any(path.startswith("backtest/dmn_stock") for path in relative))

    def test_max_drawdown_is_canonical_non_positive(self) -> None:
        value, metadata = collector._canonical_max_drawdown({"max_drawdown_pct": 12.5})
        self.assertEqual(value, -12.5)
        self.assertEqual(metadata["max_drawdown_pct_as_published"], 12.5)
        value, metadata = collector._canonical_max_drawdown({"max_drawdown_pct": -12.5})
        self.assertEqual(value, -12.5)
        self.assertNotIn("max_drawdown_pct_as_published", metadata)

    def test_aggregate_summary_is_not_a_metric_record(self) -> None:
        path = collector.OUTPUTS / "era_study_2000_2016" / "summary.json"
        records = collector.read_summary(path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["error"], "no cagr_pct found at any level")

    def test_nested_metric_summary_is_inventoried_as_an_aggregate(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            path = Path(tmp) / "summary.json"
            payload = {
                "variant_a": {"blind": {
                    "cagr_pct": 10.0, "sharpe": 1.0, "max_drawdown_pct": -20.0,
                }},
                "variant_b": {"cagr_pct": 8.0, "sharpe": 0.8, "max_drawdown_pct": -15.0},
            }
            path.write_text(json.dumps(payload))
            record = collector._aggregate_inventory_record(path, payload)
        self.assertEqual(record["run_type"], "study_aggregate")
        self.assertEqual(record["metric_variants"], ["variant_a", "variant_b"])

    def test_benchmark_normalises_duplicate_sessions_explicitly(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            path = Path(tmp) / "benchmark.csv"
            path.write_text(
                "date,close\n"
                "2017-01-02,100\n"
                "2017-01-03,101\n"
                "2017-01-03,102\n"
                "2017-01-04,103\n"
            )
            record = collector.score_benchmark("duplicate", path)
        self.assertEqual(record["duplicate_sessions_dropped"], 1)
        self.assertEqual(record["n_sessions"], 3)

    def test_discovery_excludes_hidden_and_staging_summaries(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            root = Path(tmp)
            public = root / "published"
            staging = root / ".published.staging-deadbeef"
            hidden = root / "visible" / ".cache"
            invalidated = root / "invalidated_fold_handoff_20260810" / "published"
            for directory in (public, staging, hidden, invalidated):
                directory.mkdir(parents=True)
                (directory / "summary.json").write_text("{}")
            found = collector.summary_sources(root, ())
        self.assertEqual(found, [public.resolve() / "summary.json"])

    def test_incomplete_legacy_run_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp) / "broken_run"
            run.mkdir()
            (run / "summary.json").write_text(json.dumps({
                "cagr_pct": 10.0,
                "sharpe": 1.0,
                "max_drawdown_pct": -20.0,
            }))
            accepted, reason, status = collector.validate_metric_source(run / "summary.json")
        self.assertFalse(accepted)
        self.assertEqual(status, "invalid")
        self.assertIn("missing_artifact", reason)

    def test_complete_legacy_run_is_inventory_only_and_claim_is_suppressed(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp) / "legacy_wf"
            run.mkdir()
            summary = {
                "strategy": "fixture",
                "mode": "portfolio-walkforward",
                "start": "2020-01-01",
                "end": "2021-01-01",
                "universe": "top500",
                "cagr_pct": 10.0,
                "sharpe": 1.0,
                "max_drawdown_pct": -20.0,
                "n_folds": 2,
                "research_label": "prospective untouched holdout",
            }
            (run / "summary.json").write_text(json.dumps(summary))
            (run / "config.json").write_text("{}")
            (run / "equity_curve.csv").write_text("date,nav\n2020-01-01,1\n2021-01-01,1.1\n")
            (run / "folds.csv").write_text(
                "fold,test_start,test_end\n1,2020-01-01,2020-06-30\n2,2020-07-01,2021-01-01\n"
            )
            accepted, reason, status = collector.validate_metric_source(run / "summary.json")
            record = collector.read_summary(run / "summary.json")[0]
        self.assertTrue(accepted, reason)
        self.assertEqual(status, collector.LEGACY_STATUS)
        self.assertEqual(record["research_label"], "prospective untouched holdout")
        self.assertTrue(record["stale_research_claim_suppressed"])
        self.assertFalse(record["quote_eligible"])

    def test_non_finite_headline_metric_fails_closed(self) -> None:
        complete, reason = collector._metric_payload_is_complete({
            "cagr_pct": 10.0,
            "sharpe": float("nan"),
            "max_drawdown_pct": -20.0,
        })
        self.assertFalse(complete)
        self.assertIn("sharpe", reason)

    def test_finalized_noncausal_result_is_not_quote_eligible(self) -> None:
        posture = collector._posture(
            {
                "research_label": "fold-causal walk-forward estimate",
                "research_posture": "noncausal-sector-fallback-authorized",
                "data_posture": "noncausal-research",
            },
            collector.FINALIZED_STATUS,
        )
        self.assertTrue(posture["research_posture_explicit"])
        self.assertFalse(posture["quote_eligible"])

    def test_fixed_hindsight_comparator_is_not_quote_eligible(self) -> None:
        for label in ("fixed_hindsight", "fixed-research-selected-comparator"):
            with self.subTest(label=label):
                posture = collector._posture(
                    {"research_posture": label}, collector.FINALIZED_STATUS
                )
                self.assertFalse(posture["quote_eligible"])

    def test_duplicate_generations_require_one_explicit_canonical_marker(self) -> None:
        candidates = [
            {"name": "old", "path": "old/summary.json", "canonical_run_id": "strategy-a"},
            {"name": "new", "path": "new/summary.json", "canonical_run_id": "strategy-a"},
        ]
        selected, excluded = collector.select_canonical_generations(candidates)
        self.assertEqual(selected, [])
        self.assertEqual(len(excluded), 2)
        self.assertTrue(all(item["publication_status"] == "ambiguous_v2" for item in excluded))

        candidates[1]["is_canonical_generation"] = True
        selected, excluded = collector.select_canonical_generations(candidates)
        self.assertEqual([item["name"] for item in selected], ["new"])
        self.assertEqual([item["name"] for item in excluded], ["old"])

    def test_exact_reruns_are_deduplicated_across_output_tags(self) -> None:
        candidates = [
            {"name": "tag_b", "path": "z/summary.json", "canonical_evidence_id": "same"},
            {"name": "tag_a", "path": "a/summary.json", "canonical_evidence_id": "same"},
        ]
        selected, excluded = collector.select_canonical_generations(candidates)
        self.assertEqual([item["name"] for item in selected], ["tag_a"])
        self.assertEqual([item["name"] for item in excluded], ["tag_b"])
        self.assertIn("exact duplicate evidence", excluded[0]["reason"])

    def test_data_attestation_rejects_mixed_summary_and_config_generations(self) -> None:
        pointer = json.loads(collector.CURRENT_DATA_GENERATION.read_text())
        common = {
            "data_generation_id": pointer["generation_id"],
            "data_manifest_sha256": pointer["manifest_sha256"],
            "data_generation_legacy": False,
        }
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp)
            config = {
                **common,
                "provenance": {"data": {"inputs": {
                    "prices": {
                        "path": str(collector.CANONICAL_PRICE_SOURCE),
                        "sha256": collector._sha256(collector.CANONICAL_PRICE_SOURCE),
                    }
                }}},
            }
            (run / "config.json").write_text(json.dumps(config))
            accepted, reason = collector._current_data_attestation(run, common)
            self.assertTrue(accepted, reason)

            mixed = {**common, "data_generation_id": "different-generation"}
            accepted, reason = collector._current_data_attestation(run, mixed)
            self.assertFalse(accepted)
            self.assertIn("stale or mixed", reason)

    def test_data_attestation_accepts_native_full_period_coverage_location(self) -> None:
        pointer = json.loads(collector.CURRENT_DATA_GENERATION.read_text())
        coverage = {
            "data_generation_id": pointer["generation_id"],
            "data_manifest_sha256": pointer["manifest_sha256"],
            "data_generation_legacy": False,
        }
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp)
            config = {
                "coverage": coverage,
                "provenance": {"data": {"inputs": {
                    "prices": {
                        "path": str(collector.CANONICAL_PRICE_SOURCE),
                        "sha256": collector._sha256(collector.CANONICAL_PRICE_SOURCE),
                    }
                }}},
            }
            (run / "config.json").write_text(json.dumps(config))
            accepted, reason = collector._current_data_attestation(run, {})
        self.assertTrue(accepted, reason)

    def test_data_attestation_rejects_partial_generation_declaration(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp)
            (run / "config.json").write_text(json.dumps({
                "coverage": {"data_generation_id": "partial"},
            }))
            accepted, reason = collector._current_data_attestation(run, {})
        self.assertFalse(accepted)
        self.assertIn("partial", reason)

    def test_finalized_native_full_period_run_is_collector_accepted(self) -> None:
        pointer = json.loads(collector.CURRENT_DATA_GENERATION.read_text())
        coverage = {
            "data_generation_id": pointer["generation_id"],
            "data_manifest_sha256": pointer["manifest_sha256"],
            "data_generation_legacy": False,
        }
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            root = Path(tmp)
            stage = root / ".engine.staging-test"
            stage.mkdir()
            (stage / "equity_curve.csv").write_text(
                "date,nav\n2020-01-01,1\n2020-06-01,0.95\n2021-01-01,1.1\n"
            )
            metrics = collector._calendar_cagr(stage)
            self.assertIsNotNone(metrics)
            summary = {
                "strategy": "fixture", "mode": "portfolio",
                "start": "2020-01-01", "end": "2021-01-01", "universe": "top500",
                "cost_bps": 0.0, "n_trades": 0,
                "cagr_pct": metrics["cagr_pct"], "sharpe": metrics["sharpe"],
                "sortino": 0.0, "max_drawdown_pct": metrics["max_drawdown_pct"],
                "calmar": 0.0, "win_rate_pct": 0.0, "profit_factor": 0.0,
                "exposure_avg": 0.0, "cagr_gross_pct": metrics["cagr_pct"],
                "total_cost_pct": 0.0, "cost_breakdown": {}, "cost_model": "none",
                "slippage_bps": 0.0, "capital": 1.0, "rebalance_mode": "daily",
                "research_label": "full-period in-sample",
            }
            (stage / "summary.json").write_text(json.dumps(summary))
            (stage / "config.json").write_text(json.dumps({
                "coverage": coverage,
                "provenance": {"data": {"inputs": {
                    "prices": {
                        "path": str(collector.CANONICAL_PRICE_SOURCE),
                        "sha256": collector._sha256(collector.CANONICAL_PRICE_SOURCE),
                    }
                }}},
            }))
            (stage / "trades.csv").write_text("entry_date,exit_date\n")
            finalize_staged_run_v2(stage, "engine", producer="test/full-period")
            published = root / "engine"
            stage.rename(published)
            accepted, reason, status = collector.validate_metric_source(
                published / "summary.json"
            )
        self.assertTrue(accepted, reason)
        self.assertEqual(status, collector.FINALIZED_STATUS)

    def test_combine_dag_requires_content_addressed_component_edges(self) -> None:
        with tempfile.TemporaryDirectory(dir=collector.REPO) as tmp:
            run = Path(tmp)
            (run / "config.json").write_text(json.dumps({"components": [{
                "source_posture": "strict-v2",
                "source_artifact_id": "run:fixture/equity_curve.csv",
                "source_artifact_sha256": "a" * 64,
            }]}))
            accepted, reason = collector._combine_component_attestation(run)
            self.assertFalse(accepted)
            self.assertIn("source_manifest_sha256", reason)

            (run / "config.json").write_text(json.dumps({"components": [{
                "source_posture": "strict-v2",
                "source_artifact_id": "run:fixture/equity_curve.csv",
                "source_artifact_sha256": "a" * 64,
                "source_manifest_sha256": "b" * 64,
            }]}))
            accepted, reason = collector._combine_component_attestation(run)
        self.assertTrue(accepted, reason)


if __name__ == "__main__":
    unittest.main()
