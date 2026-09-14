"""Direct report loaders must honor the collector's quote-eligibility gate."""
from __future__ import annotations

import json
import sys
from pathlib import Path


BACKTEST = Path(__file__).resolve().parents[1]
STUDIES = BACKTEST / "studies"
for location in (BACKTEST, STUDIES):
    if str(location) not in sys.path:
        sys.path.insert(0, str(location))

import report_all_market  # noqa: E402
import report_top_matrix  # noqa: E402


def test_top_matrix_refuses_inventory_only_finalized_result(
    tmp_path: Path, monkeypatch,
) -> None:
    run = tmp_path / "fixed-comparator"
    run.mkdir()
    (run / "summary.json").write_text("{}\n")
    monkeypatch.setattr(report_top_matrix, "OUTPUTS", tmp_path)
    monkeypatch.setattr(
        report_top_matrix,
        "validate_quotable_metric_source",
        lambda _path: (False, "inventory-only", "finalized_v2"),
    )
    assert report_top_matrix.read_metrics(run.name) is None


def test_top_matrix_refuses_finalized_result_outside_g14_common_window(
    tmp_path: Path, monkeypatch,
) -> None:
    run = tmp_path / "wrong-window"
    run.mkdir()
    (run / "summary.json").write_text(json.dumps({
        "start": "2017-01-02",
        "end": "2026-07-24",
        "cagr_pct": 99,
        "sharpe": 9,
        "max_drawdown_pct": -1,
        "research_label": "research-selected",
    }))
    monkeypatch.setattr(report_top_matrix, "OUTPUTS", tmp_path)
    monkeypatch.setattr(
        report_top_matrix,
        "validate_quotable_metric_source",
        lambda _path: (True, "", "finalized_v2"),
    )
    assert report_top_matrix.read_metrics(run.name) is None


def test_frozen_g14_reader_refuses_unpinned_generation(
    tmp_path: Path, monkeypatch,
) -> None:
    run = tmp_path / "wrong-generation"
    run.mkdir()
    (run / "summary.json").write_text(json.dumps({
        "start": "2012-01-02",
        "end": "2026-07-24",
        "cagr_pct": 99,
        "sharpe": 9,
        "max_drawdown_pct": -1,
        "data_generation_id": "not-g14",
        "data_manifest_sha256": "not-g14",
    }))
    monkeypatch.setattr(report_top_matrix, "OUTPUTS", tmp_path)
    monkeypatch.setattr(
        report_top_matrix,
        "validate_run_dir",
        lambda *_args, **_kwargs: type("Report", (), {"ok": True})(),
    )
    assert report_top_matrix.read_frozen_g14_metrics(run.name) is None


def test_all_market_report_refuses_inventory_only_finalized_result(
    tmp_path: Path, monkeypatch,
) -> None:
    run = tmp_path / "wf_momentum_top500"
    run.mkdir()
    (run / "summary.json").write_text("{}\n")
    monkeypatch.setattr(
        report_all_market,
        "validate_quotable_metric_source",
        lambda _path: (False, "inventory-only", "finalized_v2"),
    )
    assert report_all_market.load_run("momentum", "top500", tmp_path) is None
