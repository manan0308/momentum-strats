#!/usr/bin/env python3
"""Validate and atomically import already-downloaded Modal run artifacts.

This command never contacts Modal and never reads credentials. Download a
Volume snapshot with Modal's own CLI, then point ``--source`` at either one run
directory or a tree containing finalized v2 run directories. The default is a
read-only audit; ``--commit`` is required before anything is copied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Iterable

from artifact_contract import MANIFEST_NAME, validate_run_dir
from collect_all_metrics import (
    FINALIZED_STATUS,
    REPO,
    is_private_artifact_path,
    validate_metric_source,
)


DEFAULT_DESTINATION: Final[Path] = REPO / "backtest" / "outputs"
DEFAULT_REGISTRY: Final[Path] = REPO / "results" / "modal_import_registry.json"
SAFE_RUN_NAME: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover(source: Path) -> list[Path]:
    """Find finalized run directories, excluding hidden/staging paths and symlinks."""
    source = source.expanduser().resolve()
    if not source.is_dir():
        raise NotADirectoryError(f"source directory not found: {source}")
    if is_private_artifact_path(source, root=REPO):
        raise ValueError(f"refusing invalidated/private artifact source: {source}")
    manifests = [source / MANIFEST_NAME] if (source / MANIFEST_NAME).is_file() else list(
        source.rglob(MANIFEST_NAME)
    )
    found: list[Path] = []
    for manifest in sorted(manifests):
        relative = manifest.relative_to(source)
        if is_private_artifact_path(manifest, root=source):
            continue
        run_dir = manifest.parent
        if any(path.is_symlink() for path in run_dir.rglob("*")):
            raise ValueError(f"refusing symlink inside imported artifact: {run_dir}")
        report = validate_run_dir(run_dir, compatibility="strict")
        if not report.ok:
            detail = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
            raise ValueError(f"invalid finalized run {run_dir}: {detail}")
        summary = run_dir / "summary.json"
        accepted, reason, status = validate_metric_source(summary)
        if not accepted or status != FINALIZED_STATUS:
            raise ValueError(
                f"run is not current publishable evidence: {run_dir}: "
                f"{reason or status}"
            )
        if not SAFE_RUN_NAME.fullmatch(run_dir.name):
            raise ValueError(f"unsafe run directory name: {run_dir.name!r}")
        found.append(run_dir)
    if not found:
        raise ValueError(f"no manifest-verified v2 runs found under {source}")
    names = [path.name for path in found]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"duplicate run names in import: {', '.join(duplicates)}")
    return found


def _same_manifest(source: Path, destination: Path) -> bool:
    left = source / MANIFEST_NAME
    right = destination / MANIFEST_NAME
    return right.is_file() and _sha256(left) == _sha256(right)


def _write_registry(registry: Path, entries: Iterable[dict[str, Any]]) -> None:
    current: dict[str, Any] = {"schema_version": 1, "imports": []}
    if registry.is_file():
        try:
            loaded = json.loads(registry.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("imports"), list):
                current = loaded
        except (OSError, json.JSONDecodeError):
            raise ValueError(f"refusing to overwrite unreadable registry: {registry}") from None
    by_name = {
        str(item.get("run_name")): item
        for item in current["imports"]
        if isinstance(item, dict) and item.get("run_name")
    }
    for entry in entries:
        by_name[str(entry["run_name"])] = entry
    payload = {"schema_version": 1, "imports": [by_name[key] for key in sorted(by_name)]}
    registry.parent.mkdir(parents=True, exist_ok=True)
    temporary = registry.with_name(f".{registry.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}")
    try:
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temporary, registry)
    finally:
        temporary.unlink(missing_ok=True)


def import_runs(
    source: Path,
    destination_root: Path = DEFAULT_DESTINATION,
    *,
    registry: Path = DEFAULT_REGISTRY,
    commit: bool = False,
) -> list[dict[str, Any]]:
    """Audit or atomically import finalized runs; existing differing runs fail."""
    runs = discover(source)
    destination_root = destination_root.expanduser().resolve()
    rows: list[dict[str, Any]] = []
    for run_dir in runs:
        destination = destination_root / run_dir.name
        action = "would_import"
        if destination.exists():
            if not destination.is_dir() or not _same_manifest(run_dir, destination):
                raise FileExistsError(
                    f"destination already exists with different content: {destination}"
                )
            destination_report = validate_run_dir(destination, compatibility="strict")
            accepted, reason, status = validate_metric_source(destination / "summary.json")
            if not destination_report.ok or not accepted or status != FINALIZED_STATUS:
                contract_detail = "; ".join(
                    f"{issue.code}: {issue.message}" for issue in destination_report.errors
                )
                raise ValueError(
                    f"existing destination is corrupt or stale: {destination}: "
                    f"{contract_detail or reason or status}"
                )
            action = "already_present"
        row = {
            "run_name": run_dir.name,
            "source": str(run_dir),
            "destination": str(destination),
            "manifest_sha256": _sha256(run_dir / MANIFEST_NAME),
            "action": action,
        }
        rows.append(row)
        if not commit or action == "already_present":
            continue
        destination_root.mkdir(parents=True, exist_ok=True)
        stage = destination_root / f".{run_dir.name}.staging-import-{uuid.uuid4().hex}"
        try:
            shutil.copytree(run_dir, stage, symlinks=False)
            report = validate_run_dir(stage, compatibility="strict")
            if not report.ok:
                detail = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
                raise ValueError(f"copied artifact failed validation: {detail}")
            os.replace(stage, destination)
            row["action"] = "imported"
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    if commit:
        now = datetime.now(timezone.utc).isoformat()
        _write_registry(
            registry,
            ({**row, "imported_at_utc": now} for row in rows if row["action"] in {"imported", "already_present"}),
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination-root", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--commit", action="store_true", help="copy after validation; default is audit only")
    args = parser.parse_args()
    rows = import_runs(
        args.source,
        args.destination_root,
        registry=args.registry,
        commit=args.commit,
    )
    for row in rows:
        print(f"{row['action']:>15}  {row['run_name']}  {row['manifest_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
