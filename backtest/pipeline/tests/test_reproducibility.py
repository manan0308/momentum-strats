"""Publication and content-addressing regressions for the drop-in pipeline."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[2]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from pipeline.provenance import (  # noqa: E402
    content_fingerprint,
    research_data_snapshot_sha256,
    sha256_file,
)
from pipeline.publication import atomic_run_directory  # noqa: E402


def test_content_fingerprint_tracks_bytes_names_and_missing_inputs(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    tree.mkdir()
    first = tree / "a.txt"
    first.write_text("one", encoding="utf-8")
    before = content_fingerprint({"source": tree, "future": tmp_path / "missing.csv"})
    assert before["inputs"]["future"]["kind"] == "missing"

    first.write_text("two", encoding="utf-8")
    changed = content_fingerprint({"source": tree, "future": tmp_path / "missing.csv"})
    assert changed["aggregate_sha256"] != before["aggregate_sha256"]

    first.rename(tree / "renamed.txt")
    renamed = content_fingerprint({"source": tree, "future": tmp_path / "missing.csv"})
    assert renamed["aggregate_sha256"] != changed["aggregate_sha256"]


def test_fingerprint_excludes_transient_python_caches(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "main.py").write_text("VALUE = 1\n", encoding="utf-8")
    before = content_fingerprint({"code": source})["aggregate_sha256"]
    cache = source / "__pycache__"
    cache.mkdir()
    (cache / "main.pyc").write_bytes(b"unstable")
    assert content_fingerprint({"code": source})["aggregate_sha256"] == before
    assert len(sha256_file(source / "main.py")) == 64


def test_file_hash_does_not_trust_size_and_mtime_alone(tmp_path: Path) -> None:
    source = tmp_path / "same-stat.txt"
    source.write_text("one", encoding="utf-8")
    stat = source.stat()
    before = sha256_file(source)
    source.write_text("two", encoding="utf-8")  # same byte length
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert sha256_file(source) != before


def test_research_snapshot_ignores_appended_holdout_but_detects_past_revision(
    tmp_path: Path,
) -> None:
    source = tmp_path / "prices.parquet"
    original = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-07-24", "2026-07-27"]),
            "symbol": ["A", "A"],
            "close": [100.0, 101.0],
        }
    )
    original.to_parquet(source, index=False)
    before = research_data_snapshot_sha256([source], "2026-07-24")

    appended = pd.concat(
        [
            original,
            pd.DataFrame(
                {"date": [pd.Timestamp("2026-07-28")], "symbol": ["A"], "close": [102.0]}
            ),
        ],
        ignore_index=True,
    )
    appended.to_parquet(source, index=False)
    assert research_data_snapshot_sha256([source], "2026-07-24") == before

    appended.loc[0, "close"] = 99.0
    appended.to_parquet(source, index=False)
    assert research_data_snapshot_sha256([source], "2026-07-24") != before


def test_atomic_publication_removes_stale_optional_files(tmp_path: Path) -> None:
    out = tmp_path / "run"
    out.mkdir()
    (out / "summary.json").write_text("old", encoding="utf-8")
    (out / "signals.csv").write_text("stale", encoding="utf-8")

    with atomic_run_directory(out) as stage:
        (stage / "summary.json").write_text("new", encoding="utf-8")

    assert (out / "summary.json").read_text(encoding="utf-8") == "new"
    assert not (out / "signals.csv").exists()
    assert not list(tmp_path.glob(".run.staging-*"))
    assert not list(tmp_path.glob(".run.backup-*"))


def test_failed_atomic_publication_preserves_previous_complete_run(tmp_path: Path) -> None:
    out = tmp_path / "run"
    out.mkdir()
    (out / "summary.json").write_text("old", encoding="utf-8")

    with pytest.raises(RuntimeError, match="stop"):
        with atomic_run_directory(out) as stage:
            (stage / "summary.json").write_text("partial", encoding="utf-8")
            raise RuntimeError("stop")

    assert (out / "summary.json").read_text(encoding="utf-8") == "old"


def test_concurrent_publication_of_same_run_is_rejected(tmp_path: Path) -> None:
    out = tmp_path / "run"
    with atomic_run_directory(out) as first_stage:
        (first_stage / "summary.json").write_text("first", encoding="utf-8")
        with pytest.raises(RuntimeError, match="another publisher"):
            with atomic_run_directory(out):
                pass

    assert (out / "summary.json").read_text(encoding="utf-8") == "first"


def test_next_publication_recovers_interrupted_backup_window(tmp_path: Path) -> None:
    out = tmp_path / "run"
    backup = tmp_path / ".run.backup-interrupted"
    backup.mkdir()
    (backup / "summary.json").write_text("last-complete", encoding="utf-8")
    stale_stage = tmp_path / ".run.staging-interrupted"
    stale_stage.mkdir()
    (stale_stage / "summary.json").write_text("partial", encoding="utf-8")

    with pytest.raises(RuntimeError, match="stop-before-commit"):
        with atomic_run_directory(out) as stage:
            assert (out / "summary.json").read_text(encoding="utf-8") == "last-complete"
            assert not stale_stage.exists()
            (stage / "summary.json").write_text("new-partial", encoding="utf-8")
            raise RuntimeError("stop-before-commit")

    assert (out / "summary.json").read_text(encoding="utf-8") == "last-complete"


def test_full_pipeline_publishes_strict_manifest_and_complete_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The helpers are exercised at the real publication boundary, not in isolation."""
    from artifact_contract import validate_run_dir
    from engine import BacktestResult, empty_trades
    from pipeline.contract import load_dropin
    from pipeline.data import UniverseBundle, UniverseDefaults
    import pipeline.runner as runner

    strategy = tmp_path / "strategy.py"
    strategy.write_text(
        "META = {'name': 'publication_probe', 'mode': 'portfolio'}\n"
        "def build(view, params):\n    return None\n"
        "def result_metadata():\n"
        "    return {'data_posture': 'noncausal-research', "
        "'sector_data_posture': 'official-pit-with-static-unsynced-fallback'}\n",
        encoding="utf-8",
    )
    data_input = tmp_path / "prices.parquet"
    data_input.write_bytes(b"stable-test-data")
    sessions = pd.bdate_range("2020-01-01", periods=40)

    class Store:
        def __len__(self) -> int:
            return 2

    bundle = UniverseBundle(
        name="top500",
        store=Store(),  # type: ignore[arg-type]
        universe=object(),
        sessions=sessions,
        label="canonical-top500",
        price_source=str(data_input),
        defaults=UniverseDefaults("2019-01-01", "2020-01-01", "2020-02-01"),
        start="2020-01-01",
        end=str(sessions[-1].date()),
        coverage={"loaded_from": "2019-01-01", "glitch_dropped": []},
        load_seconds=0.0,
        input_paths=(data_input,),
    )
    nav = pd.Series([1.0 + i / 1000.0 for i in range(len(sessions))], index=sessions)
    result = BacktestResult(
        mode="portfolio",
        strategy="publication_probe",
        nav=nav,
        trades=empty_trades(),
        trades_detail=pd.DataFrame(),
        exposure=pd.Series(1.0, index=sessions),
        universe=bundle.label,
        cost_bps=10.0,
        start=str(sessions[0].date()),
        end=str(sessions[-1].date()),
        nav_gross=nav,
        cost_model="groww",
        slippage_bps=5.0,
        rebalance_mode="monthly",
    )
    monkeypatch.setattr(runner, "run_once", lambda *args, **kwargs: result)

    out = tmp_path / "published"
    out.mkdir()
    (out / "signals.csv").write_text("stale", encoding="utf-8")
    payload = runner.run_full_period(
        load_dropin(strategy), bundle, runner.Costs(), out,
        argv=[str(strategy), "--universe", "top500"],
    )

    assert payload["out_dir"] == out
    assert not (out / "signals.csv").exists()
    assert validate_run_dir(out, "engine", compatibility="strict").ok
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    config = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert summary["research_label"] == "full-period in-sample diagnostic"
    assert config["in_sample_note"].endswith(
        "it is not an untouched holdout."
    )
    assert "blind number" not in config["in_sample_note"]
    assert config["argv"][-2:] == ["--universe", "top500"]
    assert summary["data_posture"] == config["data_posture"] == "noncausal-research"
    assert (
        summary["sector_data_posture"]
        == config["sector_data_posture"]
        == "official-pit-with-static-unsynced-fallback"
    )
    assert config["provenance"]["strategy"]["aggregate_sha256"]
    assert config["provenance"]["data"]["inputs"]["data_00"]["sha256"]

    report = out / "report" / "report.html"
    report.parent.mkdir()
    report.write_text("<html>verified</html>", encoding="utf-8")
    from pipeline.run import _refresh_manifest

    _refresh_manifest(out)
    assert validate_run_dir(out, "engine", compatibility="strict").ok
    manifest = json.loads((out / "artifact_manifest.json").read_text(encoding="utf-8"))
    assert "report/report.html" in {item["path"] for item in manifest["artifacts"]}


def test_walkforward_pipeline_publishes_actual_glitch_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from artifact_contract import validate_run_dir
    from pipeline.contract import load_dropin
    from pipeline.data import UniverseBundle, UniverseDefaults
    import pipeline.runner as runner

    strategy = tmp_path / "strategy.py"
    strategy.write_text(
        "META = {'name': 'wf_probe', 'mode': 'portfolio', "
        "'grid': {'top_n': [1, 2]}, 'default_params': {'top_n': 1}}\n"
        "def build(view, params):\n    return None\n",
        encoding="utf-8",
    )
    data_input = tmp_path / "prices.parquet"
    data_input.write_bytes(b"wf-test-data")
    sessions = pd.bdate_range("2019-01-01", "2021-12-31")

    class Store:
        def __len__(self) -> int:
            return 3

        def sessions(self, start, end) -> pd.DatetimeIndex:
            return sessions[(sessions >= pd.Timestamp(start)) & (sessions <= pd.Timestamp(end))]

    bundle = UniverseBundle(
        name="nifty500",
        store=Store(),  # type: ignore[arg-type]
        universe=object(),
        sessions=sessions,
        label="legacy-pit-nifty500",
        price_source=str(data_input),
        defaults=UniverseDefaults("2018-01-01", "2019-01-01", "2020-01-01"),
        start="2019-01-01",
        end="2021-12-31",
        coverage={"loaded_from": "2018-01-01", "glitch_dropped": ["BAD1", "BAD2"]},
        load_seconds=0.0,
        input_paths=(data_input,),
    )

    seen_schedules: list[object] = []

    def fake_walk_forward(
        ctx, args, *, strategy, combos, run, run_schedule, param_fields,
        tie_break, extra_summary,
    ):
        del run, param_fields, tie_break
        seen_schedules.append(run_schedule)
        extra = extra_summary()
        summary = {
            "strategy": strategy,
            "mode": "portfolio-walkforward",
            "start": "2020-01-01",
            "end": "2021-12-31",
            "universe": bundle.label,
            "cagr_pct": 1.0,
            "sharpe": 0.5,
            "max_drawdown_pct": -2.0,
            "n_folds": len(ctx.folds),
            "oos_execution": "continuous-live" if callable(run_schedule) else "fold-restart-diagnostic",
            "glitch_filter": bool(args.glitch_filter),
            "n_glitch_dropped": len(ctx.glitch_dropped),
            **extra,
        }
        args.out.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"date": ["2020-01-01", "2021-12-31"], "nav": [1.0, 1.1]}).to_csv(
            args.out / "equity_curve.csv", index=False
        )
        pd.DataFrame(
            {"fold": [1], "test_start": ["2020-01-01"], "test_end": ["2020-12-31"]}
        ).to_csv(args.out / "folds.csv", index=False)
        (args.out / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
        (args.out / "config.json").write_text(json.dumps({"folds": []}), encoding="utf-8")
        return summary

    monkeypatch.setattr(runner.wf_family, "walk_forward", fake_walk_forward)
    out = tmp_path / "wf_published"
    payload = runner.run_walkforward(
        load_dropin(strategy), bundle, runner.Costs(), out,
        train_start="2019-01-01",
        first_test_start="2020-01-01",
        test_months=12,
        full_reference=False,
        argv=[str(strategy), "--glitch-filter"],
    )

    assert payload["out_dir"] == out
    assert validate_run_dir(out, "walkforward", compatibility="strict").ok
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    config = json.loads((out / "config.json").read_text(encoding="utf-8"))
    assert summary["glitch_filter"] is True
    assert summary["n_glitch_dropped"] == 2
    assert summary["oos_execution"] == "continuous-live"
    assert summary["execution_claim"] == "continuous-live"
    assert callable(seen_schedules[0])
    assert config["argv"][-1] == "--glitch-filter"
    assert config["oos_execution"] == "continuous-live"
    assert config["provenance"]["data"]["aggregate_sha256"]

    event_strategy = tmp_path / "event_strategy.py"
    event_strategy.write_text(
        "META = {'name': 'event_probe', 'mode': 'event', "
        "'grid': {'target_r': [1.0, 2.0]}, 'default_params': {'target_r': 1.0}}\n"
        "def signal(symbol, hist, params):\n    return None\n",
        encoding="utf-8",
    )
    event_out = tmp_path / "event_wf_published"
    event_payload = runner.run_walkforward(
        load_dropin(event_strategy), bundle, runner.Costs(), event_out,
        train_start="2019-01-01",
        first_test_start="2020-01-01",
        test_months=12,
        full_reference=False,
        argv=[str(event_strategy)],
    )
    assert callable(seen_schedules[1])
    assert event_payload["summary"]["oos_execution"] == "continuous-live"
    assert event_payload["summary"]["execution_claim"] == "continuous-live"
    event_config = json.loads((event_out / "config.json").read_text(encoding="utf-8"))
    assert event_config["oos_execution"] == "continuous-live"
