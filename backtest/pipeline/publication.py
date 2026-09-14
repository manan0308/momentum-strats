"""Transactional publication for deterministic pipeline run directories."""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid
import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def run_publication_lock(destination: Path | str) -> Iterator[None]:
    """Serialize any mutation of one deterministic run directory."""
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.parent / f".{target.name}.publish.lock"
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"another publisher owns {target}") from None
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


@contextmanager
def atomic_run_directory(destination: Path | str) -> Iterator[Path]:
    """Yield an empty sibling staging dir and atomically publish it on success.

    Reusing a deterministic run name is safe: optional artifacts from an older
    run cannot survive, and a failure before commit leaves the previous complete
    directory untouched. The brief old->backup, stage->destination rename pair
    is recoverable if the second rename fails.
    """
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not target.is_dir():
        raise ValueError(f"run destination exists and is not a directory: {target}")
    lock_path = target.parent / f".{target.name}.publish.lock"
    lock_handle = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"another publisher owns {target}") from None

        # Recover the only dangerous interruption window from a killed prior
        # publisher: old target moved aside, new stage not yet installed.
        abandoned_backups = sorted(target.parent.glob(f".{target.name}.backup-*"))
        if not target.exists() and len(abandoned_backups) == 1:
            os.replace(abandoned_backups[0], target)
            abandoned_backups = []
        elif target.exists():
            # Rename of the complete new stage succeeded and the process died
            # before deleting one or more old generations.
            for abandoned in abandoned_backups:
                shutil.rmtree(abandoned, ignore_errors=True)
            abandoned_backups = []
        if abandoned_backups:
            raise RuntimeError(
                f"multiple abandoned backups for {target}; manual audit required"
            )
        for stale in target.parent.glob(f".{target.name}.staging-*"):
            if stale.is_dir():
                shutil.rmtree(stale, ignore_errors=True)
        for stale_lock in target.parent.glob(f".{target.name}.staging-*.publish.lock"):
            stale_lock.unlink(missing_ok=True)

        stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=target.parent))
        backup = target.parent / f".{target.name}.backup-{uuid.uuid4().hex}"
        committed = False
        try:
            yield stage
            if target.exists():
                os.replace(target, backup)
            try:
                os.replace(stage, target)
                committed = True
                directory_fd = os.open(target.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except Exception:
                if backup.exists() and not target.exists():
                    os.replace(backup, target)
                raise
            if backup.exists():
                shutil.rmtree(backup)
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
            # A nested authoritative publisher may have used this private
            # stage as its destination. Its now-unlocked ephemeral lock file
            # must not accumulate beside deterministic run locks.
            (stage.parent / f".{stage.name}.publish.lock").unlink(missing_ok=True)
            if committed and backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
    finally:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        finally:
            lock_handle.close()


__all__ = ["atomic_run_directory", "run_publication_lock"]
