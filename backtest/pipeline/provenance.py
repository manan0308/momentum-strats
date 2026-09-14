"""Deterministic content fingerprints for run provenance and cache invalidation.

The helpers are deliberately stdlib-only so the web app can use them before it
imports pandas or the backtest engine.  A directory digest is a Merkle-like hash
of every included relative path and file digest; changing bytes, adding a file,
removing a file, or renaming a file therefore changes the aggregate.
"""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

FINGERPRINT_VERSION: Final[str] = "sha256-tree-v1"
_CHUNK_SIZE: Final[int] = 1024 * 1024
_EXCLUDED_PARTS: Final[frozenset[str]] = frozenset(
    {".git", ".pytest_cache", "__pycache__"}
)
_EXCLUDED_SUFFIXES: Final[tuple[str, ...]] = (".pyc", ".pyo")


@lru_cache(maxsize=8192)
def _sha256_file_cached(
    path_text: str, size: int, mtime_ns: int, ctime_ns: int, inode: int
) -> str:
    """Hash one immutable stat snapshot; the stat fields make the cache safe."""
    del size, mtime_ns, ctime_ns, inode
    digest = hashlib.sha256()
    with Path(path_text).open("rb") as handle:
        while chunk := handle.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: Path | str) -> str:
    """SHA-256 of a regular file, streamed rather than loaded into memory."""
    file = Path(path).expanduser().resolve()
    stat = file.stat()
    if not file.is_file():
        raise ValueError(f"not a regular file: {file}")
    return _sha256_file_cached(
        str(file), int(stat.st_size), int(stat.st_mtime_ns),
        int(stat.st_ctime_ns), int(stat.st_ino),
    )


def _included(relative: Path) -> bool:
    return (
        not any(part in _EXCLUDED_PARTS for part in relative.parts)
        and not relative.name.endswith(_EXCLUDED_SUFFIXES)
    )


def _path_record(path: Path) -> dict[str, object]:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        return {
            "path": str(resolved), "kind": "missing", "sha256": None,
            "bytes": 0, "files": 0,
        }
    if resolved.is_file():
        stat = resolved.stat()
        return {
            "path": str(resolved), "kind": "file", "sha256": sha256_file(resolved),
            "bytes": int(stat.st_size), "files": 1,
        }
    if not resolved.is_dir():
        raise ValueError(f"unsupported fingerprint input: {resolved}")

    digest = hashlib.sha256()
    total_bytes = 0
    files = 0
    for file in sorted((p for p in resolved.rglob("*") if p.is_file()),
                       key=lambda p: p.relative_to(resolved).as_posix()):
        relative = file.relative_to(resolved)
        if not _included(relative):
            continue
        stat = file.stat()
        file_hash = sha256_file(file)
        name = relative.as_posix().encode("utf-8")
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(bytes.fromhex(file_hash))
        total_bytes += int(stat.st_size)
        files += 1
    return {
        "path": str(resolved), "kind": "directory", "sha256": digest.hexdigest(),
        "bytes": total_bytes, "files": files,
    }


def content_fingerprint(paths: Mapping[str, Path | str]) -> dict[str, object]:
    """Content-address ``label -> path`` inputs into one JSON-safe record.

    Labels are part of the aggregate so swapping two equally-sized inputs cannot
    preserve a cache key. Missing paths are represented rather than ignored: a
    later-created dependency must invalidate the old fingerprint.
    """
    inputs = {label: _path_record(Path(path)) for label, path in sorted(paths.items())}
    digest = hashlib.sha256()
    digest.update(FINGERPRINT_VERSION.encode("ascii"))
    for label, record in inputs.items():
        digest.update(label.encode("utf-8"))
        digest.update(str(record["kind"]).encode("ascii"))
        digest.update(str(record["sha256"] or "missing").encode("ascii"))
    return {
        "version": FINGERPRINT_VERSION,
        "aggregate_sha256": digest.hexdigest(),
        "inputs": inputs,
    }


def code_fingerprint(paths: Sequence[Path | str]) -> dict[str, object]:
    """Convenience wrapper using stable positional labels for code inputs."""
    return content_fingerprint({f"code_{i:03d}": path for i, path in enumerate(paths)})


def _frame_content_sha256(frame: Any) -> str:
    """Order-independent digest of a typed tabular research snapshot."""
    import pandas as pd

    columns = sorted(str(column) for column in frame.columns)
    normalized = frame.loc[:, columns].copy()
    for column in columns:
        if pd.api.types.is_datetime64_any_dtype(normalized[column]):
            normalized[column] = normalized[column].dt.strftime("%Y-%m-%dT%H:%M:%S.%f")
    row_hashes = pd.util.hash_pandas_object(normalized, index=False).to_numpy()
    row_hashes.sort()
    digest = hashlib.sha256()
    digest.update("\0".join(columns).encode("utf-8"))
    digest.update(row_hashes.tobytes())
    return digest.hexdigest()


def research_data_snapshot_sha256(
    paths: Sequence[Path | str], cutoff: object,
) -> str:
    """Hash only data knowable at the research cutoff.

    Appending genuine future holdout rows must not invalidate preregistration,
    while any revision to the adjusted prices, membership or identity mapping
    that selected the champion must do so.
    """
    import pandas as pd

    boundary = pd.Timestamp(cutoff).normalize()
    aggregate = hashlib.sha256()
    aggregate.update(b"research-data-prefix-v1")
    for position, raw_path in enumerate(paths):
        path = Path(raw_path).expanduser().resolve()
        aggregate.update(f"{position}:{path.name}".encode("utf-8"))
        if not path.is_file() or path.suffix.lower() not in {".parquet", ".csv"}:
            aggregate.update(str(_path_record(path)["sha256"] or "missing").encode("ascii"))
            continue
        frame = (
            pd.read_parquet(path)
            if path.suffix.lower() == ".parquet"
            else pd.read_csv(path, low_memory=False)
        )
        for column in (
            "date", "entry_date", "exit_date", "first_date", "last_date",
            "effective_from", "effective_to",
        ):
            if column in frame.columns:
                frame[column] = pd.to_datetime(frame[column], errors="coerce").dt.normalize()
        start_column = next(
            (name for name in ("date", "entry_date", "first_date", "effective_from")
             if name in frame.columns),
            None,
        )
        if start_column is not None:
            frame = frame.loc[frame[start_column].notna() & frame[start_column].le(boundary)].copy()
        for end_column in ("exit_date", "last_date", "effective_to"):
            if end_column in frame.columns:
                frame.loc[frame[end_column].gt(boundary), end_column] = pd.NaT
        # These identity summaries grow when future aliases/sessions arrive;
        # the stable issuer/entity assignment and its first-known date are the
        # research choices that need locking.
        if {"entity_id", "first_date"}.issubset(frame.columns):
            stable = [
                name for name in (
                    "isin", "symbol", "first_date", "entity_id", "issuer",
                    "lineage_source", "lineage_note",
                ) if name in frame.columns
            ]
            frame = frame.loc[:, stable]
        aggregate.update(bytes.fromhex(_frame_content_sha256(frame)))
    return aggregate.hexdigest()


__all__ = [
    "FINGERPRINT_VERSION", "code_fingerprint", "content_fingerprint",
    "research_data_snapshot_sha256", "sha256_file",
]
