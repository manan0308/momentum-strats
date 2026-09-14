#!/usr/bin/env python3
"""Download, verify and install the frozen canonical data generation."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request


REPO = Path(__file__).resolve().parents[1]
RELEASE_FILE = REPO / "dataset" / "RELEASE.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_generation(root: Path, release: dict[str, object]) -> Path:
    generation = str(release["generation_id"])
    directory = root / "data" / "db" / "generations" / generation
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"missing generation manifest: {manifest_path}")
    expected_manifest = str(release["generation_manifest_sha256"])
    if sha256(manifest_path) != expected_manifest:
        raise RuntimeError("generation manifest SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text())
    for entry in manifest["files"]:
        path = directory / entry["path"]
        if not path.is_file():
            raise RuntimeError(f"missing generation asset: {entry['path']}")
        if path.stat().st_size != int(entry["size_bytes"]):
            raise RuntimeError(f"size mismatch: {entry['path']}")
        if sha256(path) != entry["sha256"]:
            raise RuntimeError(f"SHA-256 mismatch: {entry['path']}")
    return directory


def compatibility_links(root: Path, directory: Path) -> None:
    db = root / "data" / "db"
    manifest = json.loads((directory / "manifest.json").read_text())
    for entry in manifest["files"]:
        source = directory / entry["path"]
        target = db / entry["path"]
        if target.exists():
            if target.stat().st_size == source.stat().st_size and sha256(target) == entry["sha256"]:
                continue
            raise RuntimeError(f"refusing to overwrite different existing file: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(source, target)
        except OSError:
            shutil.copy2(source, target)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="use an already downloaded release archive")
    parser.add_argument("--root", type=Path, default=REPO, help="installation repository root")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    release = json.loads(RELEASE_FILE.read_text())
    root = args.root.resolve()

    if args.verify_only:
        directory = verify_generation(root, release)
        print(f"verified {release['generation_id']} at {directory}")
        return 0

    with tempfile.TemporaryDirectory(prefix="momentum-data-") as temporary:
        archive = args.archive.resolve() if args.archive else Path(temporary) / str(release["archive"])
        if args.archive is None:
            print(f"downloading {release['download_url']}")
            urllib.request.urlretrieve(str(release["download_url"]), archive)
        if archive.stat().st_size != int(release["archive_size_bytes"]):
            raise RuntimeError("release archive size mismatch")
        if sha256(archive) != release["archive_sha256"]:
            raise RuntimeError("release archive SHA-256 mismatch")
        root.mkdir(parents=True, exist_ok=True)
        subprocess.run(["tar", "-xf", str(archive), "-C", str(root)], check=True)

    directory = verify_generation(root, release)
    compatibility_links(root, directory)
    print(f"installed and verified {release['generation_id']} at {directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
