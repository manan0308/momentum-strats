"""Fail-closed tests for the one-time prospective holdout contract."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[2]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from holdout_registry import (  # noqa: E402
    HoldoutIdentity,
    HoldoutRegistry,
    canonical_sha256,
)
from research_protocol import DEFAULT_PROTOCOL, ResearchProtocol  # noqa: E402


def _spec(*, champion: str = "final_champion", universe: str = "top500") -> dict:
    return {"champion": champion, "universe": universe, "params": {"lookback": 252}}


def _identity(*, champion: str = "final_champion", config: str | None = None) -> HoldoutIdentity:
    return HoldoutIdentity(
        champion=champion,
        champion_sha256="a" * 64,
        config_sha256=config * 64 if config else canonical_sha256(_spec(champion=champion)),
        universe="top500",
        code_sha256="c" * 64,
        data_sha256="e" * 64,
        protocol_sha256=canonical_sha256(DEFAULT_PROTOCOL.metadata()),
        holdout_start=DEFAULT_PROTOCOL.prospective_holdout_start,
        minimum_holdout_sessions=DEFAULT_PROTOCOL.minimum_holdout_sessions,
    )


def _sessions(count: int = 252) -> pd.DatetimeIndex:
    return pd.bdate_range("2026-07-27", periods=count)


def _write_complete_dummy_run(run_dir: Path) -> None:
    run_dir.mkdir(parents=True)
    (run_dir / "artifact_manifest.json").write_text("{}\n", encoding="utf-8")
    (run_dir / "config.json").write_text("{}\n", encoding="utf-8")
    (run_dir / "summary.json").write_text("{}\n", encoding="utf-8")


def test_no_registration_fails_without_creating_release_or_stage(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    with pytest.raises(RuntimeError, match="no prospective holdout preregistration"):
        with registry.release(_identity(), _sessions()):
            pytest.fail("release body must not run")
    assert not registry.root.exists()


def test_identity_mismatch_fails_before_any_release_output(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(_identity(), specification=_spec(), registered_at="2026-07-26T00:00:00+00:00")

    with pytest.raises(RuntimeError, match="identity mismatch: config_sha256"):
        with registry.release(_identity(config="d"), _sessions()):
            pytest.fail("release body must not run")

    assert not registry.release_dir.exists()
    assert not list(registry.root.glob(".release.staging-*"))


def test_insufficient_sessions_fail_before_any_release_output(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(_identity(), specification=_spec(), registered_at="2026-07-26T00:00:00+00:00")

    with pytest.raises(ValueError, match="requires exactly 252"):
        with registry.release(_identity(), _sessions(251)):
            pytest.fail("release body must not run")

    assert not registry.release_dir.exists()
    assert not list(registry.root.glob(".release.staging-*"))


def test_release_is_atomic_and_a_second_release_cannot_publish(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(_identity(), specification=_spec(), registered_at="2026-07-26T00:00:00+00:00")

    with registry.release(_identity(), _sessions()) as staged_run:
        assert not registry.release_dir.exists()
        _write_complete_dummy_run(staged_run)

    receipt_before = registry.receipt_path.read_bytes()
    receipt = json.loads(receipt_before)
    assert receipt["window"]["sessions"] == 252
    assert receipt["identity_sha256"] == _identity().aggregate_sha256
    assert registry.run_dir.is_dir()

    entered = False
    with pytest.raises(RuntimeError, match="already released"):
        with registry.release(_identity(), _sessions()) as staged_run:
            entered = True
            _write_complete_dummy_run(staged_run)
    assert not entered
    assert registry.receipt_path.read_bytes() == receipt_before
    assert not list(registry.root.glob(".release.staging-*"))


def test_preregistration_itself_is_immutable(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(_identity(), specification=_spec(), registered_at="2026-07-26T00:00:00+00:00")
    before = registry.registration_path.read_bytes()
    with pytest.raises(RuntimeError, match="already preregistered"):
        registry.preregister(_identity(), specification=_spec())
    assert registry.registration_path.read_bytes() == before


def test_preregistration_persists_and_verifies_exact_specification(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(
        _identity(), specification=_spec(), registered_at="2026-07-26T00:00:00+00:00"
    )
    payload = registry.read_registration()
    assert payload["specification"] == _spec()
    payload["specification"]["params"]["lookback"] = 1
    registry.registration_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError, match="specification digest mismatch"):
        registry.read_registration()


def test_mismatched_specification_cannot_be_preregistered(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    bad = _spec()
    bad["params"]["lookback"] = 1
    with pytest.raises(RuntimeError, match="does not match config_sha256"):
        registry.preregister(
            _identity(), specification=bad, registered_at="2026-07-26T00:00:00+00:00"
        )
    assert not registry.registration_path.exists()


def test_pipeline_missing_registration_never_calls_engine_or_normal_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The actual prospective branch validates the registry before backtesting."""
    import pipeline.run as command

    sessions = _sessions()
    bundle = SimpleNamespace(
        sessions=sessions,
        name="top500",
        label="canonical-top500",
    )
    dropin = SimpleNamespace(
        name="final_champion",
        path=tmp_path / "strategy.py",
        mode="portfolio",
        kind="rank",
        meta={},
        default_params=lambda: {"lookback": 252},
    )
    args = SimpleNamespace(
        start=str(sessions[0].date()),
        end=str(sessions[-1].date()),
        glitch_filter=False,
        causal_glitch_filter=False,
        glitch_threshold_pct=50.0,
        legacy_pit_prices=False,
        ca_risk_policy="exclude",
        purpose="prospective_holdout",
        argv=[],
        holdout_registry=tmp_path / "missing-registry",
        benchmarks=[],
        mode="full",
        run_tag="should-not-exist",
    )
    monkeypatch.setattr(command, "get_universe_loader", lambda *a, **k: bundle)
    monkeypatch.setattr(
        command,
        "run_provenance",
        lambda *a, **k: {
            "strategy": {"aggregate_sha256": "a" * 64},
            "code": {"aggregate_sha256": "c" * 64},
            "data": {"aggregate_sha256": "e" * 64},
        },
    )
    called = False

    def forbidden_engine(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("engine should not run")

    monkeypatch.setattr(command, "run_full_period", forbidden_engine)
    with pytest.raises(RuntimeError, match="no prospective holdout preregistration"):
        command.run_universe(dropin, "top500", args, command.Costs())
    assert not called
    assert not (tmp_path / "missing-registry").exists()


def test_ordinary_pipeline_defaults_to_research_and_needs_no_registry(tmp_path: Path) -> None:
    from pipeline.run import build_arg_parser

    args = build_arg_parser().parse_args([str(tmp_path / "strategy.py")])
    assert args.purpose == "research"
    assert args.mode == "both"


def test_late_preregistration_is_refused_before_writing(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    with pytest.raises(RuntimeError, match="preregistration is too late"):
        registry.preregister(
            _identity(), specification=_spec(), registered_at="2026-07-27T00:00:00+00:00"
        )
    assert not registry.registration_path.exists()


def test_status_counts_sessions_without_evaluating_performance(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    status = registry.status(
        pd.bdate_range("2026-07-27", periods=10), as_of="2026-08-12"
    )
    assert status == {
        "phase": "expired_unregistered",
        "can_release": False,
        "registration_exists": False,
        "release_exists": False,
        "holdout_start": "2026-07-27",
        "available_through": "2026-08-07",
        "sessions_observed": 10,
        "sessions_required": 252,
        "sessions_remaining": 242,
        "candidate_release_end": None,
        "performance_evaluated": False,
    }


def test_registered_future_protocol_waits_for_first_session_without_peeking(
    tmp_path: Path,
) -> None:
    future = ResearchProtocol(
        locked_at="2026-08-12",
        research_cutoff="2026-08-12",
        prospective_holdout_start="2026-08-13",
        minimum_holdout_sessions=252,
    )
    identity = HoldoutIdentity(
        champion="frozen_champion",
        champion_sha256="a" * 64,
        config_sha256=canonical_sha256(_spec(champion="frozen_champion", universe="top1000")),
        universe="top1000",
        code_sha256="c" * 64,
        data_sha256="d" * 64,
        protocol_sha256=canonical_sha256(future.metadata()),
        holdout_start=future.prospective_holdout_start,
        minimum_holdout_sessions=future.minimum_holdout_sessions,
    )
    registry = HoldoutRegistry(tmp_path / "registry")
    registry.preregister(
        identity, specification=_spec(champion="frozen_champion", universe="top1000"),
        registered_at="2026-08-12T08:00:00+00:00", protocol=future
    )
    status = registry.status(
        pd.DatetimeIndex([]), protocol=future, as_of="2026-08-12T09:00:00"
    )
    assert status["phase"] == "awaiting_next_session"
    assert status["sessions_observed"] == 0
    assert status["sessions_remaining"] == 252
    assert status["performance_evaluated"] is False


def test_identity_is_bound_to_the_exact_protocol(tmp_path: Path) -> None:
    registry = HoldoutRegistry(tmp_path / "registry")
    different = ResearchProtocol(
        locked_at="2026-08-12",
        research_cutoff="2026-08-11",
        prospective_holdout_start="2026-08-12",
        minimum_holdout_sessions=252,
    )
    with pytest.raises(RuntimeError, match="protocol mismatch"):
        registry.preregister(
            _identity(), specification=_spec(),
            registered_at="2026-08-11T00:00:00+00:00", protocol=different
        )
    assert not registry.registration_path.exists()


def test_status_cli_reads_dates_only_and_emits_no_performance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import holdout_status

    panel = tmp_path / "panel.parquet"
    pd.DataFrame({
        "date": pd.bdate_range("2026-07-27", periods=10).repeat(2),
        "close": range(20),
    }).to_parquet(panel, index=False)
    monkeypatch.setattr(
        holdout_status,
        "available_sessions",
        lambda path: pd.bdate_range("2026-07-27", periods=10),
    )
    assert holdout_status.main([
        "--panel", str(panel), "--registry", str(tmp_path / "registry")
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sessions_remaining"] == 242
    assert payload["performance_evaluated"] is False
    assert not ({"cagr", "sharpe", "max_drawdown"} & set(payload))


def test_preregister_cli_requires_confirmation_and_locks_exact_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    import holdout_preregister

    today = pd.Timestamp.now(tz="UTC").normalize().tz_localize(None)
    tomorrow = today + pd.Timedelta(days=1)
    spec = {
        "champion": "frozen_rule",
        "champion_sha256": "a" * 64,
        "universe": "top1000",
        "params": {"rule": "fixed"},
    }
    protocol = ResearchProtocol(
        locked_at=str(today.date()),
        research_cutoff=str(today.date()),
        prospective_holdout_start=str(tomorrow.date()),
        minimum_holdout_sessions=252,
    ).metadata()
    spec_path = tmp_path / "spec.json"
    protocol_path = tmp_path / "protocol.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    argv = [
        "--specification", str(spec_path), "--protocol", str(protocol_path),
        "--code-sha256", "c" * 64, "--data-sha256", "d" * 64,
        "--registry", str(tmp_path / "registry"),
    ]
    with pytest.raises(SystemExit):
        holdout_preregister.main(argv)
    assert not (tmp_path / "registry" / "preregistration.json").exists()
    assert holdout_preregister.main([*argv, "--confirm-immutable-lock"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "immutably_preregistered"
    saved = json.loads((tmp_path / "registry" / "preregistration.json").read_text())
    assert saved["specification"] == spec
    assert saved["protocol"] == protocol
