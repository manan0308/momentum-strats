"""Run canonical backtests on Modal CPU workers.

The persistent Volume contains only runtime data and published outputs. Source
code is baked into the image with large/generated folders excluded, so a code
change creates a new image while the 330 MB canonical panel stays cached.

Examples
--------
modal run modal_backtests.py::run_backtest \
  --strategy strategies/classic_12_1_momentum/strategy.py \
  --run-tag modal-v2
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import modal


APP_NAME = "consolidated-momentum-backtests"
REMOTE_REPO = Path("/opt/consolidated-momentum")
MOUNT = Path("/mnt/consolidated-momentum")

app = modal.App(APP_NAME)
volume = modal.Volume.from_name("consolidated-momentum-data")

MODAL_UNIVERSE_VALID_FROM = {
    "top500": "1995-05-31",
    "top750": "2004-07-30",
    "top1000": "2007-01-31",
}
MODAL_UNIVERSES = (*MODAL_UNIVERSE_VALID_FROM, "nifty500")


def _validate_modal_universe(
    universe: str,
    start: str,
    train_start: str = "",
    first_test_start: str = "",
    end: str = "",
) -> None:
    if universe not in MODAL_UNIVERSES:
        raise ValueError(
            f"unknown universe {universe!r}; expected one of {MODAL_UNIVERSES}"
        )
    effective_start = date.fromisoformat(start or train_start) if (start or train_start) else None
    train = date.fromisoformat(train_start) if train_start else None
    first_test = date.fromisoformat(first_test_start) if first_test_start else None
    stop = date.fromisoformat(end) if end else None
    if effective_start and train and train < effective_start:
        raise ValueError(f"train_start {train} precedes requested start {effective_start}")
    if train and first_test and not train < first_test:
        raise ValueError(f"train_start {train} must precede first_test_start {first_test}")
    if effective_start and first_test and first_test < effective_start:
        raise ValueError(f"first_test_start {first_test} precedes requested start {effective_start}")
    if first_test and stop and first_test > stop:
        raise ValueError(f"first_test_start {first_test} falls after end {stop}")
    requested_dates = [
        date.fromisoformat(value)
        for value in (start, train_start, first_test_start)
        if value
    ]
    if universe in MODAL_UNIVERSE_VALID_FROM and requested_dates:
        valid_from = date.fromisoformat(MODAL_UNIVERSE_VALID_FROM[universe])
        requested = min(requested_dates)
        if requested < valid_from:
            narrower = [
                (name, date.fromisoformat(boundary))
                for name, boundary in MODAL_UNIVERSE_VALID_FROM.items()
                if date.fromisoformat(boundary) <= requested
                and date.fromisoformat(boundary) < valid_from
            ]
            prefix = (
                f"{universe} is accurate only from {valid_from}; requested start {requested}."
            )
            if narrower:
                name, boundary = max(narrower, key=lambda item: item[1])
                raise ValueError(f"{prefix} Use {name}, which is accurate from {boundary}.")
            raise ValueError(
                f"{prefix} No supported synthetic liquidity universe is accurate that early."
            )

FROZEN_GENERATION_ID = "20260812T115652.406683Z-cc4c723088b1"
FROZEN_GENERATION_ROOT = f"data/db/generations/{FROZEN_GENERATION_ID}"
FROZEN_INPUT_SHA256 = {
    "data/db/current_generation.json": "e76229910fa40fe3df4728b33253002e005977cb27ab8186ee7b529e66d39327",
    f"{FROZEN_GENERATION_ROOT}/manifest.json": "20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf",
    f"{FROZEN_GENERATION_ROOT}/_band_valid_from.json": "c31cfb3c7d1b5699497b247c9b48f0e800320d72918e8fad9a466f505ca4413e",
    f"{FROZEN_GENERATION_ROOT}/all_market_adjusted.parquet": "6f58f1957278a0172f8cf5cdba624e2d13a058c6f90a117aec69d3e1b23f0ded",
    f"{FROZEN_GENERATION_ROOT}/all_market_pit.parquet": "37158e077072d6a24e11b5ae07ca85d65d31a719110e7fad905b7c5827c475d8",
    f"{FROZEN_GENERATION_ROOT}/all_market_universes.parquet": "01b9c3d5688f1450bfc24b305f12a03469d6e83d69c77b75c10b49195514a130",
    f"{FROZEN_GENERATION_ROOT}/all_market_entities.csv": "e33bc377580c7f05bd3725e4bffbeb27433dd9bdd6192603d8eb41d9de4b216c",
    "data/db/all_market_ca_risk_events.csv": "786af668978a07107f99a8b5141fc46cfc9c8624eff904002b28e8c444ba0642",
    f"{FROZEN_GENERATION_ROOT}/indices.parquet": "3a58022b2dc442a2f07e19dbf0abbad1ca146fd4ed2914ddd3f4dd7871d23aa4",
    f"{FROZEN_GENERATION_ROOT}/nifty500_membership.parquet": "b0492454ce583b8f8886141cd558a39de56c741e90ca950ab63417f3d0b45c89",
    f"{FROZEN_GENERATION_ROOT}/nifty500_sector_intervals.parquet": "ce8bf67ff8923c5a88f50aa19dc3c99ed073e48255e358f924cf2c9eb480a098",
    f"{FROZEN_GENERATION_ROOT}/sector_classification_intervals.parquet": "d24fe96c0c147f2bf282269da7409e6ec4ee3546840a4ec2ad7a0e1269305bd3",
    f"{FROZEN_GENERATION_ROOT}/sector_classification_manifest.json": "f84237b526460487a902ad539191d0780f2ecbe1d27646ee199a83ac393e2de4",
    f"{FROZEN_GENERATION_ROOT}/mcap_classification.parquet": "9614d83c85f8686a14e5a3f97050e8f299334ce9268b75c51e1783041570146b",
    f"{FROZEN_GENERATION_ROOT}/all_market_universes_mcap.parquet": "f85754deec4588f885826be6e1b2b58faf9c9a0eb708cfae14def3b9573cec72",
    f"{FROZEN_GENERATION_ROOT}/equity_sessions.parquet": "9b44506deada1f63b399cc7951a552ee18a50f6acc217478b2ab4d3bb7cf4ec9",
    "data/pit/pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv": "8fe67c8c677e7e17cdf0a98f7148e71178e7c6124efe10e1277b7e5b8099c47a",
}
FROZEN_MANIFEST_SHA256 = FROZEN_INPUT_SHA256[f"{FROZEN_GENERATION_ROOT}/manifest.json"]

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "pandas==2.2.3",
        "numpy==2.1.3",
        "pyarrow==23.0.1",
        "matplotlib==3.10.8",
        "scipy==1.16.3",
        "scikit-learn==1.8.0",
        "requests==2.33.0",
        "python-dateutil==2.9.0.post0",
    )
    .add_local_dir(
        Path(__file__).resolve().parent,
        str(REMOTE_REPO),
        copy=True,
        ignore=[
            ".git/**",
            ".venv/**",
            "work/**",
            "data/**",
            "backtest/outputs/**",
            "results/**",
            "**/__pycache__/**",
            "**/*.pyc",
            "*.zip",
            "*.zst",
        ],
    )
)


def _link_runtime_tree() -> None:
    """Attach Volume data/outputs at the paths expected by the local engine."""
    links = {
        REMOTE_REPO / "data": MOUNT / "data",
        REMOTE_REPO / "backtest" / "outputs": MOUNT / "outputs",
    }
    for link, target in links.items():
        target.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.is_file():
            link.unlink()
        elif link.exists():
            shutil.rmtree(link)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)


def _verify_frozen_pointer(repo_root: Path = REMOTE_REPO) -> None:
    """Cheap per-job guard that pins the Volume pointer and generation manifest."""
    for relative in (
        "data/db/current_generation.json",
        f"{FROZEN_GENERATION_ROOT}/manifest.json",
    ):
        path = repo_root / relative
        if not path.is_file():
            raise RuntimeError(f"missing frozen Modal input: {relative}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        expected = FROZEN_INPUT_SHA256[relative]
        if actual != expected:
            raise RuntimeError(
                f"Modal frozen input mismatch for {relative}: {actual} != {expected}"
            )


def _frozen_runtime_env() -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "PYTHONUNBUFFERED": "1",
            "MPLBACKEND": "Agg",
            # Candidate-level multiprocessing owns parallelism in the nested
            # study. Keep native numerical pools single-threaded so each fork
            # does not oversubscribe its allocated Modal CPU.
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "MOMENTUM_EXPECTED_DATA_GENERATION": FROZEN_GENERATION_ID,
            "MOMENTUM_EXPECTED_DATA_MANIFEST_SHA256": FROZEN_MANIFEST_SHA256,
        }
    )
    return environment


def _prepare_runtime() -> None:
    _link_runtime_tree()
    _verify_frozen_pointer()


def _verify_code_snapshot(expected_sha256: str | None) -> None:
    if not expected_sha256:
        return
    # Modal invokes functions from its own task working directory.  The image
    # contains the repository at REMOTE_REPO, but that location is not
    # automatically importable until we add it explicitly.
    remote_repo = str(REMOTE_REPO)
    if remote_repo not in sys.path:
        sys.path.insert(0, remote_repo)
    from backtest.batch.g14_common_window import code_snapshot

    actual = code_snapshot(REMOTE_REPO)["sha256"]
    if actual != expected_sha256:
        raise RuntimeError(
            f"Modal code snapshot mismatch: {actual} != {expected_sha256}"
        )


@app.function(
    image=image,
    volumes={str(MOUNT): volume},
    cpu=1.0,
    memory=4_096,
    timeout=15 * 60,
)
def validate_runtime(strategy: str = "strategies/classic_12_1_momentum/strategy.py") -> str:
    """Cheap image/data/contract smoke test before launching paid long runs."""
    _prepare_runtime()
    command = ["python3", "backtest/run_strategy.py", "validate", "all"]
    process = subprocess.run(
        command,
        cwd=REMOTE_REPO,
        env=_frozen_runtime_env(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.returncode:
        raise RuntimeError(process.stdout)
    required = {REMOTE_REPO / relative: expected for relative, expected in FROZEN_INPUT_SHA256.items()}
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError(f"missing Modal Volume inputs: {missing}")
    bad_hashes: list[str] = []
    for path, expected in required.items():
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual != expected:
            bad_hashes.append(f"{path.relative_to(REMOTE_REPO)}: {actual} != {expected}")
    if bad_hashes:
        raise RuntimeError("Modal Volume generation mismatch:\n" + "\n".join(bad_hashes))

    import pyarrow.parquet as pq

    expected_rows = {
        f"{FROZEN_GENERATION_ROOT}/all_market_adjusted.parquet": 11_054_059,
        f"{FROZEN_GENERATION_ROOT}/all_market_pit.parquet": 11_054_059,
        f"{FROZEN_GENERATION_ROOT}/all_market_universes.parquet": 358_075,
        f"{FROZEN_GENERATION_ROOT}/indices.parquet": 188_934,
        f"{FROZEN_GENERATION_ROOT}/nifty500_sector_intervals.parquet": 54_072,
        f"{FROZEN_GENERATION_ROOT}/sector_classification_intervals.parquet": 76_529,
        f"{FROZEN_GENERATION_ROOT}/nifty500_membership.parquet": 1_837,
        f"{FROZEN_GENERATION_ROOT}/mcap_classification.parquet": 91_681,
        f"{FROZEN_GENERATION_ROOT}/all_market_universes_mcap.parquet": 219_089,
        f"{FROZEN_GENERATION_ROOT}/equity_sessions.parquet": 7_856,
    }
    for relative, rows in expected_rows.items():
        actual = pq.ParquetFile(REMOTE_REPO / relative).metadata.num_rows
        if actual != rows:
            raise RuntimeError(f"{relative}: {actual} rows, expected {rows}")
    return process.stdout + "\nFrozen Modal inputs: hashes and row counts verified.\n"


@app.function(
    image=image,
    volumes={str(MOUNT): volume},
    cpu=1.0,
    memory=16_384,
    timeout=18 * 60 * 60,
    retries=0,
    max_containers=12,
)
def run_strategy_job(
    strategy: str,
    strategy_args: list[str] | None = None,
    job_tag: str = "catalog-v2",
    expected_code_snapshot_sha256: str | None = None,
    expected_output_name: str | None = None,
) -> dict[str, object]:
    """Run any native or dedicated strategy through the single dispatcher."""
    _prepare_runtime()
    _verify_code_snapshot(expected_code_snapshot_sha256)
    expected_output = MOUNT / "outputs" / str(expected_output_name or "")
    if expected_output_name and expected_output.exists():
        raise RuntimeError(f"refusing to overwrite existing g14 output: {expected_output_name}")
    command = [
        "python3",
        "backtest/run_strategy.py",
        "run",
        strategy,
        *(strategy_args or []),
    ]
    env = _frozen_runtime_env()
    process = subprocess.Popen(
        command,
        cwd=REMOTE_REPO,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", flush=True)
        lines.append(line)
        if len(lines) > 500:
            lines.pop(0)
    return_code = process.wait()
    if return_code:
        raise RuntimeError(
            f"strategy job exited {return_code}:\n" + "".join(lines[-80:])
        )
    if expected_output_name:
        from backtest.artifact_contract import validate_run_dir

        report = validate_run_dir(expected_output, compatibility="strict")
        if not report.ok:
            detail = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
            raise RuntimeError(
                f"g14 output {expected_output_name} failed strict validation: {detail}"
            )
    volume.commit()
    return {
        "return_code": return_code,
        "strategy": strategy,
        "strategy_args": strategy_args or [],
        "job_tag": job_tag,
        "code_snapshot_sha256": expected_code_snapshot_sha256,
        "output_name": expected_output_name,
        "tail": "".join(lines[-30:]),
    }


@app.local_entrypoint()
def g14_batch(
    action: str = "plan",
    manifest: str = "backtest/batch/g14_common_window.json",
    registry: str = "work/modal_g14_calls.json",
    execute: bool = False,
) -> None:
    """Prepare, preview, launch, or monitor the dependency-gated g14 batch."""
    import json
    from backtest.batch.g14_common_window import (
        launch_phase,
        load_and_validate_manifest,
        prepare_manifest,
        refresh_status,
    )

    manifest_path = Path(manifest).expanduser().resolve()
    registry_path = Path(registry).expanduser().resolve()
    if action == "prepare":
        payload = prepare_manifest(manifest_path)
        print(
            f"prepared {payload['n_rows']} rows at {manifest_path}; "
            f"code={payload['code_snapshot']['sha256']}"
        )
        return
    if action == "plan":
        payload = load_and_validate_manifest(manifest_path)
        print(json.dumps({
            "batch_id": payload["batch_id"],
            "n_rows": payload["n_rows"],
            "window": payload["window"],
            "code_snapshot_sha256": payload["code_snapshot"]["sha256"],
            "data_generation_id": payload["data_generation_id"],
            "outputs": [row["output_name"] for row in payload["rows"]],
        }, indent=2))
        return
    if action == "status":
        payload = refresh_status(
            modal.FunctionCall,
            manifest_path=manifest_path,
            registry_path=registry_path,
        )
        print(json.dumps(payload, indent=2))
        return
    phase_by_action = {
        "launch-independent": "independent",
        "launch-blends": "downstream_blend",
    }
    if action not in phase_by_action:
        raise ValueError(
            "action must be prepare, plan, status, launch-independent, or launch-blends"
        )
    rows = launch_phase(
        phase_by_action[action],
        run_strategy_job,
        manifest_path=manifest_path,
        registry_path=registry_path,
        execute=execute,
    )
    verb = "launched" if execute else "would launch"
    print(f"{verb} {len(rows)} rows")
    print(json.dumps(rows, indent=2))


@app.function(
    image=image,
    volumes={str(MOUNT): volume},
    cpu=6.0,
    memory=32_768,
    timeout=18 * 60 * 60,
    retries=0,
    max_containers=2,
)
def run_nested_champion(
    out: str = "backtest/outputs/canonical_g15_champion_nested_top500_wf_2012_2026",
    train_start: str = "2007-01-31",
    first_test_start: str = "2012-01-02",
    end: str = "2026-07-24",
    expected_code_snapshot_sha256: str | None = None,
    full_reference: bool = False,
    candidate_workers: int = 6,
) -> dict[str, object]:
    """Run the genuinely nested equity-parameter and gold-weight study."""
    _prepare_runtime()
    _verify_code_snapshot(expected_code_snapshot_sha256)
    expected_output = MOUNT / "outputs" / Path(out).name
    if expected_output.exists():
        raise RuntimeError(f"refusing to overwrite nested output: {expected_output.name}")
    command = [
        "python3",
        "backtest/studies/wf_champion_nested.py",
        "--train-start",
        train_start,
        "--first-test-start",
        first_test_start,
        "--end",
        end,
        "--out",
        out,
        "--candidate-workers",
        str(candidate_workers),
    ]
    command.append("--full-reference" if full_reference else "--no-full-reference")
    env = _frozen_runtime_env()
    process = subprocess.Popen(
        command,
        cwd=REMOTE_REPO,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", flush=True)
        lines.append(line)
        if len(lines) > 500:
            lines.pop(0)
    return_code = process.wait()
    if return_code:
        raise RuntimeError(
            f"nested champion exited {return_code}:\n" + "".join(lines[-80:])
        )
    from backtest.artifact_contract import validate_run_dir

    report = validate_run_dir(expected_output, "study_aggregate", compatibility="strict")
    if not report.ok:
        detail = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
        raise RuntimeError(f"nested output failed strict validation: {detail}")
    volume.commit()
    return {
        "return_code": return_code,
        "out": out,
        "train_start": train_start,
        "first_test_start": first_test_start,
        "end": end,
        "code_snapshot_sha256": expected_code_snapshot_sha256,
        "full_reference": full_reference,
        "candidate_workers": candidate_workers,
        "tail": "".join(lines[-30:]),
    }


@app.function(
    image=image,
    volumes={str(MOUNT): volume},
    cpu=1.0,
    memory=16_384,
    timeout=18 * 60 * 60,
    retries=0,
    max_containers=12,
)
def run_backtest(
    strategy: str,
    universe: str = "top500",
    mode: str = "walkforward",
    start: str = "",
    train_start: str = "2014-01-01",
    first_test_start: str = "2017-01-01",
    end: str = "2026-07-24",
    run_tag: str = "modal-v2",
) -> dict[str, object]:
    _validate_modal_universe(
        universe,
        start,
        train_start if mode in {"walkforward", "both"} else "",
        first_test_start if mode in {"walkforward", "both"} else "",
        end,
    )
    _prepare_runtime()
    pipeline_source = (REMOTE_REPO / "backtest" / "pipeline" / "run.py").read_bytes()
    if mode in {"full", "both"} and b"FULL_PERIOD_IN_SAMPLE_LABEL" not in pipeline_source:
        raise RuntimeError(
            "refusing full-period run: Modal image predates the in-sample label guard"
        )
    pipeline_sha256 = hashlib.sha256(pipeline_source).hexdigest()
    command = [
        "python3",
        "backtest/pipeline/run.py",
        strategy,
        "--universe",
        universe,
        "--mode",
        mode,
    ]
    if start:
        command.extend(["--start", start])
    command.extend([
        "--train-start",
        train_start,
        "--first-test-start",
        first_test_start,
        "--end",
        end,
        "--run-tag",
        run_tag,
    ])
    env = _frozen_runtime_env()
    process = subprocess.Popen(
        command,
        cwd=REMOTE_REPO,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", flush=True)
        lines.append(line)
        if len(lines) > 500:
            lines.pop(0)
    return_code = process.wait()
    volume.commit()
    if return_code:
        raise RuntimeError(
            f"backtest exited {return_code}:\n" + "".join(lines[-80:])
        )
    return {
        "return_code": return_code,
        "strategy": strategy,
        "universe": universe,
        "mode": mode,
        "start": start or None,
        "end": end,
        "run_tag": run_tag,
        "pipeline_run_sha256": pipeline_sha256,
        "tail": "".join(lines[-30:]),
    }
