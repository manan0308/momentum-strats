#!/usr/bin/env python3
"""Inventory and safely clean generated repository clutter.

Dry-run is the default. ``--apply`` permanently removes only reproducible
Python/test caches and the disposable QA virtual environment. Larger or
potentially useful generated artifacts are moved to an adjacent, timestamped
quarantine with SHA-256 hashes and original restore paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


REPO = Path(__file__).resolve().parents[1]
POLICY_PATH = Path(__file__).with_name("cleanup_policy.json")
DEFAULT_QUARANTINE = REPO.parent / f"{REPO.name} quarantine"


@dataclass(frozen=True)
class Target:
    path: Path
    action: str


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO.resolve())
        return True
    except ValueError:
        return False


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO.resolve()).as_posix()


def _load_policy() -> dict:
    policy = json.loads(POLICY_PATH.read_text())
    if policy.get("schema_version") != 1:
        raise RuntimeError("unsupported cleanup policy schema")
    return policy


def _has_protected_prefix(relative: str, protected: Iterable[str]) -> bool:
    rel = Path(relative)
    return any(rel == Path(prefix) or Path(prefix) in rel.parents for prefix in protected)


def discover(policy: dict) -> list[Target]:
    """Resolve policy targets once, rejecting broad or protected paths."""
    protected = policy["protected_path_prefixes"]
    targets: dict[str, Target] = {}

    def add(path: Path, action: str) -> None:
        if not path.exists() and not path.is_symlink():
            return
        if not _inside_repo(path):
            raise RuntimeError(f"cleanup target escapes repository: {path}")
        relative = _relative(path)
        if relative in {"", "."} or _has_protected_prefix(relative, protected):
            raise RuntimeError(f"cleanup target is protected: {relative}")
        previous = targets.get(relative)
        if previous and previous.action != action:
            raise RuntimeError(f"target has conflicting actions: {relative}")
        targets[relative] = Target(path, action)

    delete = policy["delete_rebuildable"]
    ignored_roots = {
        (REPO / rel).resolve()
        for rel in policy["quarantine_recoverable"] + delete["paths"] + protected
        if (REPO / rel).exists()
    }
    names = set(delete["directory_names"])
    for path in REPO.rglob("*"):
        if not path.is_dir() or path.name not in names:
            continue
        resolved = path.resolve()
        if any(root == resolved or root in resolved.parents for root in ignored_roots):
            continue
        # Do not emit nested caches twice.
        if any(parent.name in names for parent in path.parents):
            continue
        add(path, "delete_rebuildable")
    for relative in delete["paths"]:
        add(REPO / relative, "delete_rebuildable")
    for relative in policy["quarantine_recoverable"]:
        add(REPO / relative, "quarantine_recoverable")
    return sorted(targets.values(), key=lambda item: _relative(item.path))


def _walk_files(path: Path) -> Iterable[Path]:
    if path.is_file() or path.is_symlink():
        yield path
        return
    for child in sorted(path.rglob("*")):
        if child.is_file() or child.is_symlink():
            yield child


def _logical_stats(path: Path) -> tuple[int, int]:
    files = 0
    size = 0
    for child in _walk_files(path):
        files += 1
        if child.is_symlink():
            size += len(os.readlink(child).encode())
        else:
            size += child.stat().st_size
    return files, size


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory(targets: list[Target], include_hashes: bool = False) -> dict:
    rows = []
    totals = {"files": 0, "logical_bytes": 0}
    for target in targets:
        files, size = _logical_stats(target.path)
        row = {
            "action": target.action,
            "original_path": _relative(target.path),
            "files": files,
            "logical_bytes": size,
        }
        if include_hashes and target.action == "quarantine_recoverable":
            members = []
            for child in _walk_files(target.path):
                relative_member = child.relative_to(target.path).as_posix()
                if child.is_symlink():
                    members.append({
                        "path": relative_member,
                        "type": "symlink",
                        "target": os.readlink(child),
                    })
                else:
                    members.append({
                        "path": relative_member,
                        "type": "file",
                        "size": child.stat().st_size,
                        "sha256": _sha256(child),
                    })
            row["members"] = members
        rows.append(row)
        totals["files"] += files
        totals["logical_bytes"] += size
    return {"targets": rows, "totals": totals}


def _print_inventory(report: dict) -> None:
    for row in report["targets"]:
        print(
            f"{row['action']:<24} {row['files']:>7,} files "
            f"{row['logical_bytes']:>15,} bytes  {row['original_path']}"
        )
    totals = report["totals"]
    print(f"TOTAL {totals['files']:,} files {totals['logical_bytes']:,} logical bytes")


def _validate_preserved(policy: dict) -> list[str]:
    errors = []
    for relative in policy["preserve_required"]:
        if not (REPO / relative).exists():
            errors.append(f"missing protected path: {relative}")
    # The current immutable generation must remain resolvable.
    pointer = REPO / "data/db/current_generation.json"
    if pointer.exists():
        payload = json.loads(pointer.read_text())
        generation_id = payload.get("generation_id") or payload.get("id")
        if not generation_id:
            errors.append("current_generation.json has no generation id")
        elif not (REPO / "data/db/generations" / str(generation_id) / "manifest.json").exists():
            errors.append(f"current generation is incomplete: {generation_id}")
    return errors


def validate(policy: dict, expect_clean: bool) -> int:
    errors = _validate_preserved(policy)
    if expect_clean:
        remaining = discover(policy)
        if remaining:
            errors.extend(f"cleanup target remains: {_relative(t.path)}" for t in remaining)
    if errors:
        print("VALIDATION FAILED", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("VALIDATION PASSED: protected evidence/data present" + (
        "; cleanup targets absent" if expect_clean else ""
    ))
    return 0


def apply_cleanup(policy: dict, targets: list[Target], quarantine_root: Path) -> Path:
    if quarantine_root.resolve() == REPO.resolve() or _inside_repo(quarantine_root):
        raise RuntimeError("quarantine must be outside the repository")
    quarantine_root.mkdir(parents=True, exist_ok=True)
    if REPO.stat().st_dev != quarantine_root.stat().st_dev:
        raise RuntimeError("quarantine must be on the same filesystem for atomic moves")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run_root = quarantine_root / stamp
    if run_root.exists():
        raise RuntimeError(f"quarantine run already exists: {run_root}")
    run_root.mkdir(parents=True)

    report = inventory(targets, include_hashes=True)
    report.update({
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "repository": str(REPO),
        "quarantine_root": str(run_root),
        "policy": str(POLICY_PATH.relative_to(REPO)),
    })
    manifest = run_root / "manifest.json"
    manifest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

    for target in targets:
        if target.action != "quarantine_recoverable":
            continue
        destination = run_root / "payload" / _relative(target.path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(target.path, destination)

    for target in targets:
        if target.action != "delete_rebuildable" or not target.path.exists():
            continue
        if target.path.is_dir() and not target.path.is_symlink():
            shutil.rmtree(target.path)
        else:
            target.path.unlink()

    restore = run_root / "RESTORE.md"
    restore.write_text(
        "# Repository cleanup quarantine\n\n"
        "Recover quarantined paths only (deleted caches are reproducible):\n\n"
        f"```bash\npython3 {REPO / 'maintenance/repo_cleanup.py'} "
        f"--restore {manifest}\n```\n"
    )
    print(f"cleanup manifest: {manifest}")
    return manifest


def restore(manifest_path: Path) -> int:
    payload = json.loads(manifest_path.read_text())
    run_root = Path(payload["quarantine_root"])
    if manifest_path.resolve().parent != run_root.resolve():
        raise RuntimeError("manifest quarantine_root does not match its location")
    restored = 0
    for row in payload["targets"]:
        if row["action"] != "quarantine_recoverable":
            continue
        destination = REPO / row["original_path"]
        source = run_root / "payload" / row["original_path"]
        if not source.exists():
            raise RuntimeError(f"quarantined payload missing: {source}")
        if destination.exists():
            raise RuntimeError(f"restore destination already exists: {destination}")
        for member in row.get("members", []):
            candidate = source / member["path"]
            if member["type"] == "file" and _sha256(candidate) != member["sha256"]:
                raise RuntimeError(f"quarantine hash mismatch: {candidate}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, destination)
        restored += 1
    print(f"restored {restored} quarantined paths")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="perform policy actions")
    mode.add_argument("--validate", action="store_true", help="verify protected paths and cleanliness")
    mode.add_argument("--restore", type=Path, help="restore a prior quarantine manifest")
    parser.add_argument("--quarantine-root", type=Path, default=DEFAULT_QUARANTINE)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    policy = _load_policy()
    if args.restore:
        return restore(args.restore)
    if args.validate:
        return validate(policy, expect_clean=True)
    targets = discover(policy)
    report = inventory(targets)
    _print_inventory(report)
    if not args.apply:
        print("DRY RUN: no files changed; pass --apply to execute")
        return validate(policy, expect_clean=False)
    manifest = apply_cleanup(policy, targets, args.quarantine_root)
    result = validate(policy, expect_clean=True)
    if result == 0:
        print(f"restore command: {sys.executable} {Path(__file__).resolve()} --restore {manifest}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
