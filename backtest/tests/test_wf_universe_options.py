"""Universe routing for the dedicated walk-forward strategy runners."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
REPO = BACKTEST.parent
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

import wf_family  # noqa: E402
import collect_all_metrics as collector  # noqa: E402
import run_backtest  # noqa: E402
from all_market_data import load_band_membership  # noqa: E402
from artifact_contract import finalize_staged_run_v2  # noqa: E402
from pipeline.data import DEFAULTS  # noqa: E402
from wf_ram15 import RunSettings, fold_edges  # noqa: E402


WRAPPERS = (
    REPO / "strategies" / "gold_diversifier_overlay" / "strategy.py",
    REPO / "strategies" / "kaufman_adaptive_swing" / "strategy.py",
    REPO / "strategies" / "multi_timeframe_rs_swing" / "strategy.py",
    REPO / "strategies" / "weinstein_stage2_swing" / "strategy.py",
)


def test_shared_dedicated_parser_defaults_to_official_nifty500() -> None:
    parser = argparse.ArgumentParser()
    wf_family.add_common_args(parser, default_grid="x=1")
    args = parser.parse_args(["--out", "unused"])
    assert args.universe == "nifty500"
    assert wf_family.DEDICATED_UNIVERSES == (
        "nifty500", "top500", "top750", "top1000",
    )


def test_canonical_top500_is_full_width_before_2013() -> None:
    membership = load_band_membership("top500")
    pre_2013 = membership.loc[membership["date"] < pd.Timestamp("2013-01-01")]
    assert DEFAULTS["top500"].train_start == "1995-05-31"
    assert not pre_2013.empty
    assert pd.Timestamp(pre_2013["date"].min()) == pd.Timestamp("1995-05-31")
    assert int(pre_2013.groupby("date").size().loc[pd.Timestamp("2012-12-31")]) == 500


def test_synthetic_universe_boundary_is_checked_before_loading(monkeypatch) -> None:
    import pipeline.data as data

    monkeypatch.setattr(
        data,
        "_load_all_market",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("price load ran before boundary validation")
        ),
    )
    with pytest.raises(ValueError, match="top750 is accurate only from 2004-07-30"):
        data.get_universe_loader(
            "top750", "2004-01-01", "2010-01-01", verbose=False,
        )


def test_engine_cli_prints_clean_boundary_error(capsys) -> None:
    code = run_backtest.main([
        "--mode", "portfolio",
        "--signals", "mom126_top15",
        "--universe", "top1000",
        "--start", "2005-01-01",
        "--end", "2010-01-01",
        "--out", "unused-boundary-refusal",
    ])
    assert code == 2
    error = capsys.readouterr().err
    assert error.startswith("CONFIG ERROR: top1000 is accurate only from 2007-01-31")
    assert "Use top750, which is accurate from 2004-07-30" in error


@dataclass(frozen=True)
class _Params:
    value: int = 1

    @property
    def label(self) -> str:
        return f"value{self.value}"

    def as_dict(self) -> dict[str, int]:
        return {"value": self.value}


def test_walkforward_artifacts_name_the_synthetic_universe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = pd.bdate_range("2010-01-01", "2011-12-30")
    data_generations = tmp_path / "data-generations"
    generation_manifest = data_generations / "test-generation" / "manifest.json"
    generation_manifest.parent.mkdir(parents=True)
    generation_manifest.write_bytes(b"{}\n")
    manifest_sha256 = hashlib.sha256(generation_manifest.read_bytes()).hexdigest()
    current_generation = tmp_path / "current_generation.json"
    current_generation.write_text(json.dumps({
        "generation_id": "test-generation",
        "manifest_sha256": manifest_sha256,
    }))
    monkeypatch.setattr(collector, "CURRENT_DATA_GENERATION", current_generation)
    monkeypatch.setattr(collector, "DATA_GENERATIONS", data_generations)

    remote_generation = tmp_path / "remote-generation"
    remote_generation.mkdir()
    adjusted = remote_generation / "all_market_adjusted.parquet"
    universes = remote_generation / "all_market_universes.parquet"
    adjusted.write_bytes(b"synthetic adjusted prices\n")
    universes.write_bytes(b"synthetic top500 membership\n")
    stage = tmp_path / ".synthetic-top500.staging-build"
    ctx = wf_family.Context(
        store=SimpleNamespace(),
        universe=SimpleNamespace(label="all_market_top500(top500);identity=entity_id"),
        sessions=sessions,
        folds=fold_edges(sessions, "2011-01-01", 12),
        settings=RunSettings("monthly", "flat", 0.0, 0.0, 1_000_000.0),
        coverage={
            "price_path": "data/db/all_market_adjusted.parquet",
                "data_generation_id": "test-generation",
                "data_manifest_sha256": manifest_sha256,
                "data_generation_legacy": False,
            },
        glitch_dropped=[],
        universe_name="top500",
        input_paths=(adjusted, universes),
    )
    args = argparse.Namespace(
        train_start="2010-01-01", end="2011-12-30", test_months=12,
        select_by="sharpe", causal_glitch_filter=False, glitch_filter=False,
        full_reference=True, subslice_start="2011-06-01", out=stage,
        min_turnover_cr=1.0, turnover_window=63, legacy_pit_prices=False,
        cost_model="flat", cost_bps=0.0, slippage_bps=0.0,
        capital=1_000_000.0, rebalance="monthly", grid="value=1",
        first_test_start="2011-01-01",
    )

    def curve(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        index = sessions[(sessions >= start) & (sessions <= end)]
        return pd.Series(np.linspace(1_000_000.0, 1_200_000.0, len(index)), index=index)

    run_ranges: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    def fixed_run(params: _Params, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        run_ranges.append((pd.Timestamp(start), pd.Timestamp(end)))
        nav = curve(start, end)
        # Reproduce the dedicated-simulator shape that exposed this regression:
        # training runs are valid, but one fixed full-OOS candidate is ruined.
        if params.value == 0 and pd.Timestamp(start) == pd.Timestamp("2010-12-31"):
            nav.iloc[-1] = np.inf
        return nav

    wf_family.walk_forward(
        ctx,
        args,
        strategy="synthetic_top500_test",
        combos=[_Params(0), _Params(1)],
        run=fixed_run,
        run_schedule=lambda _schedule, start, end: curve(start, end),
        param_fields={"value": lambda params: params.value},
    )
    finalize_staged_run_v2(stage, "walkforward", producer="test/synthetic-top500")
    run = tmp_path / "synthetic-top500"
    stage.rename(run)
    summary = json.loads((run / "summary.json").read_text())
    config = json.loads((run / "config.json").read_text())
    published = pd.read_csv(run / "equity_curve.csv")
    assert float(published.iloc[0]["nav"]) == 1.0
    assert float(published["nav"].max()) < 2.0
    assert 0.0 < float(summary["oos_fold_returns_pct"][0]) < 100.0
    assert summary["universe_name"] == "top500"
    assert summary["universe"].startswith("all_market_top500")
    assert config["universe_name"] == "top500"
    assert config["price_source"] == "data/db/all_market_adjusted.parquet"
    assert config["oos_normalization"]["hidden_seed_nav_raw"] == 1_000_000.0
    assert run_ranges[-1][0] == pd.Timestamp("2010-12-31")
    reference = pd.read_csv(run / "full_period_reference_curve.csv")
    assert reference.iloc[0]["date"] == "2011-01-03"
    assert float(reference.iloc[0]["nav"]) == 1.0
    assert summary["full_period_reference"]["params"] == {"value": 1}
    assert summary["full_period_reference"]["n_invalid_candidates_excluded"] == 1
    assert summary["full_period_reference"]["invalid_candidates_excluded"] == [{
        "params": "value0",
        "reason": "continuous OOS run returned negative or non-finite NAV",
    }]
    inputs = config["provenance"]["data"]["inputs"]
    canonical = [row for row in inputs.values() if Path(row["path"]).name == adjusted.name]
    assert len(canonical) == 1
    assert config["provenance"] == summary["provenance"]

    # Modal and local absolute paths may differ; the collector keys the source
    # by filename and verifies its content hash against the local canonical file.
    monkeypatch.setattr(collector, "CANONICAL_PRICE_SOURCE", adjusted)
    collector._sha256.cache_clear()
    assert collector._current_data_attestation(run) == (True, "")
    accepted, reason, status = collector.validate_metric_source(run / "summary.json")
    assert accepted, reason
    assert status == collector.FINALIZED_STATUS

    config["provenance"]["data"]["inputs"][next(
        key for key, row in inputs.items() if Path(row["path"]).name == adjusted.name
    )]["sha256"] = "0" * 64
    (run / "config.json").write_text(json.dumps(config, indent=2))
    current, reason = collector._current_data_attestation(run)
    assert not current
    assert "stale canonical data hash" in reason

    all_bad_args = argparse.Namespace(**{
        **vars(args),
        "out": tmp_path / ".all-invalid-reference.staging-build",
    })

    def all_bad_run(
        _params: _Params, start: pd.Timestamp, end: pd.Timestamp,
    ) -> pd.Series:
        nav = curve(start, end)
        if pd.Timestamp(start) == pd.Timestamp("2010-12-31"):
            nav.iloc[-1] = np.nan
        return nav

    with pytest.raises(
        ValueError,
        match="every full-period fixed reference candidate returned an invalid NAV",
    ):
        wf_family.walk_forward(
            ctx,
            all_bad_args,
            strategy="synthetic_top500_all_invalid_reference",
            combos=[_Params(0), _Params(1)],
            run=all_bad_run,
            run_schedule=lambda _schedule, start, end: curve(start, end),
            param_fields={"value": lambda params: params.value},
        )


@pytest.mark.parametrize("wrapper", WRAPPERS, ids=lambda path: path.parent.name)
def test_dedicated_wrappers_forward_requested_universe(wrapper: Path) -> None:
    done = subprocess.run(
        [sys.executable, str(wrapper), "--universe", "top500", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--universe top500" in done.stdout


@pytest.mark.parametrize("wrapper", WRAPPERS, ids=lambda path: path.parent.name)
def test_dedicated_wrapper_default_remains_official(wrapper: Path) -> None:
    done = subprocess.run(
        [sys.executable, str(wrapper), "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "--universe nifty500" in done.stdout
