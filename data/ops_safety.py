"""Operational safety primitives for data refresh commands.

Refresh jobs in this repository publish large files that are read directly by
backtests.  A half-written parquet is therefore worse than a failed refresh:
readers can observe it immediately.  This module keeps writes on the same
filesystem and replaces the destination only after the writer has completed.

The advisory lock is intentionally process-wide and non-reentrant.  Every
top-level refresh command should hold it for its full transaction so two manual
or scheduled refreshes cannot publish competing generations.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Final, Iterator, Mapping, Sequence


DATA_GENERATION_CONTRACT: Final[str] = "momentum-data-generation"
DATA_GENERATION_VERSION: Final[int] = 1
GENERATION_POINTER: Final[str] = "current_generation.json"
GENERATIONS_DIRECTORY: Final[str] = "generations"
CORE_GENERATION_FILES: Final[tuple[str, ...]] = (
    "all_market_pit.parquet",
    "all_market_adjusted.parquet",
    "equity_sessions.parquet",
    "all_market_ca_risk_events.csv",
    "all_market_universes.parquet",
    "all_market_entities.csv",
    "_band_valid_from.json",
    "indices.parquet",
    "nifty500_membership.parquet",
    "nifty500_sector_intervals.parquet",
    "sector_classification_intervals.parquet",
    "sector_classification_manifest.json",
)
OPTIONAL_GENERATION_FILES: Final[tuple[str, ...]] = (
    "mcap_classification.parquet",
    "all_market_universes_mcap.parquet",
)


@contextmanager
def refresh_lock(lock_path: Path, *, timeout_s: float = 0.0) -> Iterator[None]:
    """Hold an exclusive advisory lock, failing clearly when another job owns it."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                handle.close()
                raise RuntimeError(
                    f"another data refresh holds {lock_path}; wait for it to finish"
                ) from None
            time.sleep(0.2)
    try:
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid={os.getpid()} acquired={time.time():.6f}\n")
        handle.flush()
        os.fsync(handle.fileno())
        yield
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


@contextmanager
def atomic_target(destination: Path) -> Iterator[Path]:
    """Yield a same-directory temporary path and atomically publish it on success."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}"
    )
    try:
        yield temporary
        if not temporary.is_file():
            raise RuntimeError(f"writer did not create staged output {temporary}")
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_parquet(frame: object, destination: Path, **kwargs: object) -> None:
    """Publish parquet only after reopening and validating the staged file.

    A successful writer return is not sufficient evidence: a production refresh
    once passed all in-memory guards but persisted one 2,048-row date chunk as
    the Unix epoch.  Row/schema checks plus exact date-vector parity make that
    class of serialization corruption fail before ``os.replace``.
    """
    with atomic_target(destination) as staged:
        frame.to_parquet(staged, **kwargs)  # type: ignore[attr-defined]
        _validate_staged_parquet(frame, staged)


def _validate_staged_parquet(frame: object, staged: Path) -> None:
    """Reopen a staged parquet and compare cheap structural/source invariants."""
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(staged)
    expected_rows = len(frame)  # type: ignore[arg-type]
    if parquet.metadata.num_rows != expected_rows:
        raise RuntimeError(
            f"staged parquet row count changed {expected_rows:,} -> "
            f"{parquet.metadata.num_rows:,}: {staged}"
        )
    expected_columns = list(frame.columns)  # type: ignore[attr-defined]
    if parquet.schema_arrow.names != expected_columns:
        raise RuntimeError(
            f"staged parquet schema changed {expected_columns} -> "
            f"{parquet.schema_arrow.names}: {staged}"
        )
    if "date" not in expected_columns:
        return
    expected = pd.to_datetime(frame["date"]).to_numpy(dtype="datetime64[ns]")  # type: ignore[index]
    actual = pd.read_parquet(staged, columns=["date"])["date"]
    actual_values = pd.to_datetime(actual).to_numpy(dtype="datetime64[ns]")
    if not np.array_equal(expected, actual_values, equal_nan=True):
        mismatch = int(np.count_nonzero(expected != actual_values))
        raise RuntimeError(
            f"staged parquet date vector changed on {mismatch:,} rows: {staged}"
        )


def atomic_csv(frame: object, destination: Path, **kwargs: object) -> None:
    """Publish ``frame.to_csv`` without exposing a partial destination."""
    with atomic_target(destination) as staged:
        frame.to_csv(staged, **kwargs)  # type: ignore[attr-defined]


def atomic_text(text: str, destination: Path, *, encoding: str = "utf-8") -> None:
    """Atomically publish a text file."""
    with atomic_target(destination) as staged:
        staged.write_text(text, encoding=encoding)


def cleanup_staged_files(root: Path) -> int:
    """Remove abandoned temporary publications left by killed refresh processes."""
    removed = 0
    if not root.is_dir():
        return removed
    for path in root.glob(".*.tmp-*"):
        if path.is_file():
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def sha256_file(path: Path, *, chunk_size: int = 4 * 1024 * 1024) -> str:
    """Return a streaming SHA-256 without reading a large panel into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative_file(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError(f"unsafe generation file path: {value!r}")
    if any(part in ("", ".") for part in path.parts):
        raise ValueError(f"unsafe generation file path: {value!r}")
    return path


def _fsync_directory(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _validate_generation_artifact(path: Path) -> Mapping[str, object]:
    """Reopen one staged artifact and return cheap structural metadata."""
    if not path.is_file() or path.stat().st_size <= 0:
        raise RuntimeError(f"generation artifact is absent or empty: {path}")
    metadata: dict[str, object] = {}
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq

        parquet = pq.ParquetFile(path)
        if parquet.metadata.num_rows <= 0 or not parquet.schema_arrow.names:
            raise RuntimeError(f"generation parquet is structurally empty: {path}")
        metadata.update(
            rows=int(parquet.metadata.num_rows),
            columns=list(parquet.schema_arrow.names),
        )
        if path.name == "equity_sessions.parquet":
            import pandas as pd

            frame = pd.read_parquet(
                path, columns=["date", "n_symbols", "source_adjusted_sha256"]
            )
            dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], errors="coerce"))
            hashes = frame["source_adjusted_sha256"].dropna().astype(str).unique()
            if dates.hasnans or dates.has_duplicates or not dates.is_monotonic_increasing:
                raise RuntimeError("equity session inventory dates are invalid")
            if (pd.to_numeric(frame["n_symbols"], errors="coerce") < 20).any():
                raise RuntimeError("equity session inventory contains a below-quality date")
            if len(hashes) != 1 or len(hashes[0]) != 64:
                raise RuntimeError("equity session inventory has no unique source hash")
            metadata["source_adjusted_sha256"] = str(hashes[0])
            metadata["first_date"] = str(dates.min().date())
            metadata["last_date"] = str(dates.max().date())
    elif path.suffix == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"invalid generation JSON {path}: {exc}") from exc
    elif path.suffix == ".csv":
        # Reading only the header catches empty/truncated entity ledgers without
        # loading millions of rows from unrelated diagnostic CSVs.
        import pandas as pd

        columns = list(pd.read_csv(path, nrows=0).columns)
        if not columns:
            raise RuntimeError(f"generation CSV has no header: {path}")
        metadata["columns"] = columns
    return metadata


def _validate_core_generation_contract(entries: Mapping[str, Mapping[str, object]]) -> None:
    """Validate relationships that make a core market-data set one generation."""
    pit = entries.get("all_market_pit.parquet")
    adjusted = entries.get("all_market_adjusted.parquet")
    if pit is not None and adjusted is not None:
        if pit.get("rows") != adjusted.get("rows"):
            raise RuntimeError(
                "PIT/adjusted row counts differ inside staged generation: "
                f"{pit.get('rows')} != {adjusted.get('rows')}"
            )
        if pit.get("columns") != adjusted.get("columns"):
            raise RuntimeError("PIT/adjusted schemas differ inside staged generation")
    entities = entries.get("all_market_entities.csv")
    if entities is not None:
        columns = set(entities.get("columns", ()))
        missing = {"symbol", "entity_id"}.difference(columns)
        if missing:
            raise RuntimeError(
                f"all_market_entities.csv lacks required columns: {sorted(missing)}"
            )
    sessions = entries.get("equity_sessions.parquet")
    if sessions is not None:
        columns = set(sessions.get("columns", ()))
        missing = {"date", "n_symbols", "source_adjusted_sha256"}.difference(columns)
        if missing:
            raise RuntimeError(
                f"equity_sessions.parquet lacks required columns: {sorted(missing)}"
            )
        if adjusted is not None and sessions.get("source_adjusted_sha256") != adjusted.get(
            "sha256"
        ):
            raise RuntimeError(
                "equity session inventory is not derived from staged all_market_adjusted.parquet"
            )


def _validate_sector_generation_contract(
    root: Path, entries: Mapping[str, Mapping[str, object]]
) -> None:
    """Bind the hybrid sector asset to its own evidence and core inputs."""
    asset_key = "sector_classification_intervals.parquet"
    manifest_key = "sector_classification_manifest.json"
    present = {key for key in (asset_key, manifest_key) if key in entries}
    if not present:
        return
    if present != {asset_key, manifest_key}:
        raise RuntimeError(
            "hybrid sector generation is incomplete; asset and provenance manifest "
            "must be published together"
        )
    for dependency in ("nifty500_sector_intervals.parquet", "all_market_entities.csv"):
        if dependency not in entries:
            raise RuntimeError(
                f"hybrid sector generation lacks bound dependency {dependency}"
            )
    try:
        provenance = json.loads((root / manifest_key).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid hybrid sector provenance manifest: {exc}") from exc
    if provenance.get("contract") != "sector-classification-import" or provenance.get(
        "version"
    ) != 1:
        raise RuntimeError("unsupported hybrid sector provenance contract")
    expected_asset_hash = (provenance.get("asset") or {}).get("sha256")
    if expected_asset_hash != entries[asset_key].get("sha256"):
        raise RuntimeError("hybrid sector asset hash disagrees with provenance manifest")
    compact_hash = (provenance.get("compact_source") or {}).get("sha256")
    if not isinstance(compact_hash, str) or len(compact_hash) != 64:
        raise RuntimeError("hybrid sector provenance lacks compact source hash")
    by_repo_name = {
        Path(str(source.get("repo_path"))).name: source.get("sha256")
        for source in provenance.get("sources") or []
        if isinstance(source, dict) and source.get("repo_path")
    }
    for dependency in ("nifty500_sector_intervals.parquet", "all_market_entities.csv"):
        if by_repo_name.get(dependency) != entries[dependency].get("sha256"):
            raise RuntimeError(
                f"hybrid sector provenance does not match bound {dependency}"
            )


@dataclass(frozen=True)
class DataGeneration:
    """One reader-bound, content-verified market-data generation."""

    db_root: Path
    root: Path
    generation_id: str
    files: Mapping[str, Mapping[str, object]]
    manifest_sha256: str | None
    legacy: bool = False

    def file(self, relative: str | Path) -> Path:
        key = _safe_relative_file(str(relative)).as_posix()
        if not self.legacy and key not in self.files:
            raise FileNotFoundError(
                f"{key} is not inventoried by data generation {self.generation_id}"
            )
        path = self.root / key
        if not path.is_file():
            raise FileNotFoundError(
                f"data generation {self.generation_id} is missing {key}: {path}"
            )
        return path


def _manifest_entries(payload: Mapping[str, object]) -> dict[str, Mapping[str, object]]:
    raw = payload.get("files")
    if not isinstance(raw, list) or not raw:
        raise RuntimeError("data generation manifest files must be a non-empty list")
    entries: dict[str, Mapping[str, object]] = {}
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise RuntimeError("invalid data generation manifest file entry")
        key = _safe_relative_file(str(item["path"])).as_posix()
        if key in entries:
            raise RuntimeError(f"duplicate data generation manifest path: {key}")
        entries[key] = item
    return entries


def bind_data_generation(
    db_root: Path,
    *,
    required_files: Sequence[str] = CORE_GENERATION_FILES,
    verify_hashes: bool = True,
    allow_legacy: bool = True,
    use_pointer: bool = True,
) -> DataGeneration:
    """Read the pointer once and bind every subsequent read to that generation.

    The pointer is the only mutable publication object.  It is read before the
    manifest and files, and the pointer pins the manifest hash; a concurrent
    publication therefore yields either the complete old generation or the
    complete new one, never a cross-generation mixture.
    """
    db_root = Path(db_root).resolve()
    pointer_path = db_root / GENERATION_POINTER
    if not use_pointer or not pointer_path.exists():
        if not allow_legacy:
            raise FileNotFoundError(f"data generation pointer not found: {pointer_path}")
        missing = [name for name in required_files if not (db_root / name).is_file()]
        if missing:
            raise FileNotFoundError(f"legacy canonical data files missing: {missing}")
        return DataGeneration(
            db_root=db_root,
            root=db_root,
            generation_id="legacy-unversioned",
            files={},
            manifest_sha256=None,
            legacy=True,
        )

    try:
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid data generation pointer {pointer_path}: {exc}") from exc
    if pointer.get("contract") != DATA_GENERATION_CONTRACT:
        raise RuntimeError(f"invalid data generation pointer contract: {pointer_path}")
    generation_id = str(pointer.get("generation_id") or "")
    if not generation_id or generation_id in {".", ".."} or "/" in generation_id:
        raise RuntimeError(f"unsafe data generation id in {pointer_path}: {generation_id!r}")
    root = db_root / GENERATIONS_DIRECTORY / generation_id
    manifest_path = root / "manifest.json"
    expected_manifest_hash = str(pointer.get("manifest_sha256") or "")
    actual_manifest_hash = sha256_file(manifest_path)
    if not expected_manifest_hash or actual_manifest_hash != expected_manifest_hash:
        raise RuntimeError(
            f"data generation manifest hash mismatch for {generation_id}: "
            f"expected {expected_manifest_hash}, got {actual_manifest_hash}"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (
        manifest.get("contract") != DATA_GENERATION_CONTRACT
        or manifest.get("contract_version") != DATA_GENERATION_VERSION
        or manifest.get("generation_id") != generation_id
    ):
        raise RuntimeError(f"invalid data generation manifest: {manifest_path}")
    entries = _manifest_entries(manifest)
    missing = [name for name in required_files if name not in entries]
    if missing:
        raise RuntimeError(
            f"data generation {generation_id} lacks required artifacts: {missing}"
        )
    for key, entry in entries.items():
        artifact = root / key
        if not artifact.is_file():
            raise RuntimeError(f"data generation artifact missing: {artifact}")
        expected_size = entry.get("size_bytes")
        if not isinstance(expected_size, int) or artifact.stat().st_size != expected_size:
            raise RuntimeError(f"data generation artifact size mismatch: {artifact}")
        expected_hash = entry.get("sha256")
        if verify_hashes and (
            not isinstance(expected_hash, str) or sha256_file(artifact) != expected_hash
        ):
            raise RuntimeError(f"data generation artifact hash mismatch: {artifact}")
    _validate_core_generation_contract(entries)
    _validate_sector_generation_contract(root, entries)
    return DataGeneration(
        db_root=db_root,
        root=root,
        generation_id=generation_id,
        files=entries,
        manifest_sha256=actual_manifest_hash,
    )


def _copy_generation_artifact(source: Path, destination: Path) -> None:
    """Snapshot an atomically-replaced canonical file efficiently.

    Hard links are safe here because every canonical writer in this repository
    publishes with ``os.replace``.  A later refresh creates a new inode while
    the generation retains the validated old inode.  Filesystems without hard
    link support fall back to a physical copy.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def publish_data_generation(
    db_root: Path,
    *,
    source_root: Path | None = None,
    required_files: Sequence[str] = CORE_GENERATION_FILES,
    optional_files: Sequence[str] = OPTIONAL_GENERATION_FILES,
    producer: str = "manual",
    generation_id: str | None = None,
) -> DataGeneration:
    """Stage, validate and publish a complete generation with one pointer swap."""
    db_root = Path(db_root).resolve()
    source_root = db_root if source_root is None else Path(source_root).resolve()
    generation_id = generation_id or (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ") + f"-{uuid.uuid4().hex[:12]}"
    )
    if generation_id in {"", ".", ".."} or "/" in generation_id:
        raise ValueError(f"unsafe data generation id: {generation_id!r}")
    generations = db_root / GENERATIONS_DIRECTORY
    generations.mkdir(parents=True, exist_ok=True)
    stage = generations / f".staging-{generation_id}-{uuid.uuid4().hex}"
    destination = generations / generation_id
    if destination.exists():
        raise FileExistsError(f"data generation already exists: {destination}")
    names = list(dict.fromkeys([*required_files, *optional_files]))
    absent = [name for name in required_files if not (source_root / name).is_file()]
    if absent:
        raise FileNotFoundError(f"cannot publish generation; required files missing: {absent}")
    stage.mkdir()
    try:
        entries: dict[str, dict[str, object]] = {}
        for name in names:
            relative = _safe_relative_file(name)
            source = source_root / relative
            if not source.is_file():
                continue
            target = stage / relative
            _copy_generation_artifact(source, target)
            structural = dict(_validate_generation_artifact(target))
            entries[relative.as_posix()] = {
                "path": relative.as_posix(),
                "size_bytes": target.stat().st_size,
                "sha256": sha256_file(target),
                **structural,
            }
        _validate_core_generation_contract(entries)
        _validate_sector_generation_contract(stage, entries)
        manifest = {
            "contract": DATA_GENERATION_CONTRACT,
            "contract_version": DATA_GENERATION_VERSION,
            "generation_id": generation_id,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "producer": producer,
            "files": [entries[name] for name in sorted(entries)],
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        with manifest_path.open("rb") as handle:
            os.fsync(handle.fileno())
        _fsync_directory(stage)
        os.replace(stage, destination)
        _fsync_directory(generations)
        manifest_hash = sha256_file(destination / "manifest.json")
        pointer = {
            "contract": DATA_GENERATION_CONTRACT,
            "contract_version": DATA_GENERATION_VERSION,
            "generation_id": generation_id,
            "manifest_sha256": manifest_hash,
        }
        atomic_text(json.dumps(pointer, indent=2) + "\n", db_root / GENERATION_POINTER)
        return bind_data_generation(db_root, required_files=required_files)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def cleanup_staged_generations(db_root: Path) -> int:
    """Remove only abandoned, never-published generation staging directories."""
    generations = Path(db_root) / GENERATIONS_DIRECTORY
    removed = 0
    if not generations.is_dir():
        return removed
    for stage in generations.glob(".staging-*"):
        if stage.is_dir():
            shutil.rmtree(stage)
            removed += 1
    return removed
