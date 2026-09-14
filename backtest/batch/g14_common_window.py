"""Prepare and safely coordinate the 24-row g14 common-window batch.

This module does not deploy or launch anything by itself. The Modal local
entrypoint in ``modal_backtests.py`` supplies the deployed function object.
Every returned call ID is written through an fsync + atomic rename before the
next job is spawned.
"""
from __future__ import annotations

import hashlib
import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Final, Mapping


REPO: Final[Path] = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST: Final[Path] = REPO / "backtest" / "batch" / "g14_common_window.json"
DEFAULT_REGISTRY: Final[Path] = REPO / "work" / "modal_g14_calls.json"
BATCH_ID: Final[str] = "g14_common_2012_2026"
TRAIN_START: Final[str] = "2007-01-31"
WARMUP_START: Final[str] = "2006-01-01"
FIRST_TEST_START: Final[str] = "2012-01-01"
FIRST_OOS_SESSION: Final[str] = "2012-01-02"
END: Final[str] = "2026-07-24"
UNIVERSES: Final[tuple[str, ...]] = ("top500", "top750", "top1000")
DATA_GENERATION_ID: Final[str] = "20260810T062449.687895Z-c32ea3375bf1"
DATA_MANIFEST_SHA256: Final[str] = (
    "6cbcd33f0577616d62cf928804b6f08ace987f463b0d6267e77e85ced1848b70"
)

# Registry name, pipeline runtime name, runner style.
STRATEGIES: Final[tuple[tuple[str, str, str], ...]] = (
    ("calm_and_fresh_momentum", "calm_fresh", "native"),
    ("changepoint_momentum", "cpd_lite", "native"),
    ("momentum_low_volatility", "mom_lowvol", "native"),
    ("volatility_scaled_momentum", "csmom_volscaled", "native"),
    ("kaufman_adaptive_swing", "kaufman_adaptive_swing", "dedicated"),
    ("multi_timeframe_rs_swing", "multi_timeframe_rs_swing", "dedicated"),
    ("weinstein_stage2_swing", "weinstein_stage2_swing", "dedicated"),
)
STRATEGY_POSTURE: Final[dict[str, tuple[str, str | None]]] = {
    "calm_and_fresh_momentum": ("fold-causal research-selected walk-forward", None),
    "changepoint_momentum": ("fold-causal research-selected walk-forward", None),
    "momentum_low_volatility": ("fold-causal research-selected walk-forward", None),
    "volatility_scaled_momentum": ("fold-causal research-selected walk-forward", None),
    "kaufman_adaptive_swing": ("fold-causal research-selected walk-forward", None),
    "multi_timeframe_rs_swing": (
        "noncausal-research",
        "sector classifications outside 2013-2022 use the approved static fallback",
    ),
    "weinstein_stage2_swing": (
        "fold-causal research-selected approximation",
        "fixed ATR stop/target/time exits approximate the named moving-SMA exit",
    ),
}


def code_snapshot(repo: Path = REPO) -> dict[str, Any]:
    """Content address executable Python source used by all 24 rows."""
    files = [repo / "modal_backtests.py"]
    files.extend(
        path
        for path in (repo / "backtest").rglob("*.py")
        # Modal deliberately excludes generated run artifacts. Some historical
        # output folders contain copied Python diagnostics; hashing them locally
        # would make the production image appear different even though no
        # executable engine source differs.
        if not path.is_relative_to(repo / "backtest" / "outputs")
    )
    files.extend((repo / "strategies").rglob("*.py"))
    files = sorted({path.resolve() for path in files if path.is_file()})
    aggregate = hashlib.sha256()
    records: list[dict[str, Any]] = []
    for path in files:
        relative = path.relative_to(repo.resolve()).as_posix()
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        aggregate.update(relative.encode("utf-8") + b"\0")
        aggregate.update(bytes.fromhex(digest))
        records.append({"path": relative, "sha256": digest, "size_bytes": len(content)})
    return {
        "algorithm": "sha256(path-NUL-file_sha256)",
        "sha256": aggregate.hexdigest(),
        "n_files": len(records),
        "files": records,
    }


def _strategy_output(strategy: str, runtime_name: str, style: str, universe: str) -> str:
    if style == "native":
        return f"dropin_{runtime_name}_{universe}_wf_{BATCH_ID}"
    return f"canonical_g14_{strategy}_{universe}_wf_2012_2026"


def _strategy_args(strategy: str, runtime_name: str, style: str, universe: str) -> list[str]:
    common = [
        "--universe", universe,
        "--train-start", TRAIN_START,
        "--first-test-start", FIRST_TEST_START,
        "--end", END,
    ]
    if style == "native":
        return [
            "--mode", "walkforward", "--start", TRAIN_START,
            *common, "--run-tag", BATCH_ID,
        ]
    return [
        *common, "--warmup-start", WARMUP_START,
        "--out", f"outputs/{_strategy_output(strategy, runtime_name, style, universe)}",
    ]


def build_manifest(repo: Path = REPO) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    ordinal = 1
    lowvol_outputs: dict[str, str] = {}
    for universe in UNIVERSES:
        for strategy, runtime_name, style in STRATEGIES:
            output = _strategy_output(strategy, runtime_name, style, universe)
            posture, limitation = STRATEGY_POSTURE[strategy]
            if strategy == "momentum_low_volatility":
                lowvol_outputs[universe] = output
            rows.append({
                "ordinal": ordinal,
                "job_id": f"{strategy}__{universe}",
                "phase": "independent",
                "strategy": strategy,
                "runner_style": style,
                "universe": universe,
                "strategy_args": _strategy_args(strategy, runtime_name, style, universe),
                "output_name": output,
                "research_posture": posture,
                "known_limitation": limitation,
                "dependencies": [],
            })
            ordinal += 1
    for universe in UNIVERSES:
        dependency = f"momentum_low_volatility__{universe}"
        output = f"canonical_g14_champion_blend_lowvol_gold40_{universe}_2012_2026"
        rows.append({
            "ordinal": ordinal,
            "job_id": f"champion_blend_lowvol_gold__{universe}",
            "phase": "downstream_blend",
            "strategy": "champion_blend_lowvol_gold",
            "runner_style": "dedicated",
            "universe": universe,
            "strategy_args": [
                "--equity-sleeve", f"outputs/{lowvol_outputs[universe]}",
                "--equity-weight", "0.6", "--gold-weight", "0.4",
                "--cost-bps", "10",
                "--out", f"outputs/{output}",
            ],
            "output_name": output,
            "research_posture": "fixed research-selected comparator; quote-ineligible",
            "known_limitation": "40% gold weight is fixed retrospectively, not nested-selected",
            "dependencies": [dependency],
        })
        ordinal += 1
    complete_snapshot = code_snapshot(repo)
    snapshot = {
        key: complete_snapshot[key]
        for key in ("algorithm", "sha256", "n_files")
    }
    return {
        "schema_version": 1,
        "batch_id": BATCH_ID,
        "prepared_for": "launch only after the repository is frozen; preparation does not deploy",
        "data_generation_id": DATA_GENERATION_ID,
        "data_manifest_sha256": DATA_MANIFEST_SHA256,
        "code_snapshot": snapshot,
        "window": {
            "dedicated_warmup_start": WARMUP_START,
            "load_and_train_start": TRAIN_START,
            "first_test_start": FIRST_TEST_START,
            "first_actual_oos_session": FIRST_OOS_SESSION,
            "end": END,
        },
        "invariants": {
            "one_code_snapshot": True,
            "one_data_generation": True,
            "launch_order": "21 independent rows, then 3 dependency-gated blends",
            "call_id_persistence": "fsync temporary JSON then os.replace after every spawn",
        },
        "n_rows": len(rows),
        "rows": rows,
    }


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.tmp-", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_manifest(path: Path = DEFAULT_MANIFEST, repo: Path = REPO) -> dict[str, Any]:
    payload = build_manifest(repo)
    _write_json_atomic(path, payload)
    return payload


def load_and_validate_manifest(path: Path = DEFAULT_MANIFEST, repo: Path = REPO) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("n_rows") != 24 or len(payload.get("rows", [])) != 24:
        raise ValueError("g14 manifest must contain exactly 24 rows")
    if payload.get("data_generation_id") != DATA_GENERATION_ID:
        raise ValueError("g14 data generation ID drift")
    if payload.get("data_manifest_sha256") != DATA_MANIFEST_SHA256:
        raise ValueError("g14 data manifest hash drift")
    expected = payload.get("code_snapshot", {}).get("sha256")
    actual = code_snapshot(repo)["sha256"]
    if expected != actual:
        raise ValueError(
            f"g14 code snapshot drift: manifest={expected} current={actual}; "
            "prepare a new manifest after freezing the tree"
        )
    rows = payload["rows"]
    if len({row["job_id"] for row in rows}) != 24:
        raise ValueError("g14 job IDs must be unique")
    if len({row["output_name"] for row in rows}) != 24:
        raise ValueError("g14 output names must be unique")
    if sum(row["phase"] == "independent" for row in rows) != 21:
        raise ValueError("g14 requires exactly 21 independent rows")
    if sum(row["phase"] == "downstream_blend" for row in rows) != 3:
        raise ValueError("g14 requires exactly 3 downstream blends")
    return payload


def _load_registry(path: Path, manifest: Mapping[str, Any]) -> dict[str, Any]:
    if path.is_file():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("batch_id") != manifest["batch_id"]:
            raise ValueError("call registry belongs to a different batch")
        if payload.get("code_snapshot_sha256") != manifest["code_snapshot"]["sha256"]:
            raise ValueError("call registry belongs to a different code snapshot")
        return payload
    return {
        "schema_version": 1,
        "batch_id": manifest["batch_id"],
        "code_snapshot_sha256": manifest["code_snapshot"]["sha256"],
        "data_generation_id": manifest["data_generation_id"],
        "calls": {},
    }


def launch_phase(
    phase: str,
    run_function: Any,
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    registry_path: Path = DEFAULT_REGISTRY,
    execute: bool = False,
) -> list[dict[str, Any]]:
    """Preview or launch one phase; never silently launches without execute=True."""
    manifest = load_and_validate_manifest(manifest_path)
    rows = [row for row in manifest["rows"] if row["phase"] == phase]
    if phase not in {"independent", "downstream_blend"}:
        raise ValueError("phase must be independent or downstream_blend")
    registry = _load_registry(registry_path, manifest)
    if phase == "downstream_blend":
        incomplete = sorted({
            dependency
            for row in rows for dependency in row["dependencies"]
            if registry["calls"].get(dependency, {}).get("status") != "succeeded"
        })
        if incomplete:
            raise RuntimeError(
                "downstream blends are dependency-gated; not succeeded: " + ", ".join(incomplete)
            )
    if not execute:
        return rows

    # Persist the empty registry before the first remote mutation.
    _write_json_atomic(registry_path, registry)
    launched: list[dict[str, Any]] = []
    for row in rows:
        job_id = row["job_id"]
        existing = registry["calls"].get(job_id)
        if existing:
            raise RuntimeError(f"refusing duplicate launch for {job_id}: {existing}")
        registry["calls"][job_id] = {"status": "spawning", "output_name": row["output_name"]}
        _write_json_atomic(registry_path, registry)
        call = run_function.spawn(
            strategy=row["strategy"],
            strategy_args=row["strategy_args"],
            job_tag=manifest["batch_id"],
            expected_code_snapshot_sha256=manifest["code_snapshot"]["sha256"],
            expected_output_name=row["output_name"],
        )
        record = {
            "call_id": call.object_id,
            "status": "running",
            "output_name": row["output_name"],
            "phase": phase,
        }
        registry["calls"][job_id] = record
        try:
            _write_json_atomic(registry_path, registry)
        except Exception:
            # If ordinary local I/O cannot durably record the returned ID, do
            # not leave a paid orphan running. A process kill between spawn and
            # this handler is the irreducible cross-system crash window; the
            # prewritten `spawning` tombstone forbids an automatic relaunch.
            try:
                call.cancel()
            finally:
                raise
        launched.append({"job_id": job_id, **record})
    return launched


def refresh_status(
    function_call_type: Any,
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    registry_path: Path = DEFAULT_REGISTRY,
) -> dict[str, Any]:
    manifest = load_and_validate_manifest(manifest_path)
    registry = _load_registry(registry_path, manifest)
    for job_id, record in registry["calls"].items():
        if record.get("status") not in {"running"}:
            continue
        call = function_call_type.from_id(record["call_id"])
        try:
            result = call.get(timeout=0)
        except TimeoutError:
            continue
        except Exception as exc:  # remote exception is evidence and must persist
            record["status"] = "failed"
            record["error"] = f"{type(exc).__name__}: {exc}"
        else:
            record["status"] = "succeeded"
            record["return_code"] = result.get("return_code") if isinstance(result, dict) else None
        _write_json_atomic(registry_path, registry)
    return registry


__all__ = [
    "DEFAULT_MANIFEST", "DEFAULT_REGISTRY", "build_manifest", "code_snapshot",
    "launch_phase", "load_and_validate_manifest", "prepare_manifest", "refresh_status",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("prepare", "validate", "plan"), nargs="?", default="plan")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    if args.action == "prepare":
        payload = prepare_manifest(args.manifest)
    else:
        payload = load_and_validate_manifest(args.manifest)
    print(json.dumps({
        "manifest": str(args.manifest),
        "batch_id": payload["batch_id"],
        "n_rows": payload["n_rows"],
        "code_snapshot_sha256": payload["code_snapshot"]["sha256"],
        "data_generation_id": payload["data_generation_id"],
        "window": payload["window"],
        "outputs": [row["output_name"] for row in payload["rows"]],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
