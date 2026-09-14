"""Process-wide binding to one immutable canonical market-data generation.

Importing this module reads ``data/db/current_generation.json`` exactly once.
Every canonical loader imports the same module object, so prices, membership,
entity lineage and validity metadata cannot cross a concurrent refresh boundary.
Repositories that have not yet published their first generation retain the
legacy ``data/db/<name>`` layout until the migration command is run.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Final, Mapping


REPO: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path] = REPO / "data"
DB_DIR: Final[Path] = DATA_DIR / "db"
if str(DATA_DIR) not in sys.path:
    sys.path.insert(0, str(DATA_DIR))

from ops_safety import DataGeneration, bind_data_generation  # noqa: E402


def enforce_expected_data_generation(
    generation: DataGeneration, environment: Mapping[str, str] = os.environ
) -> None:
    """Fail closed when an orchestrator pins an exact data generation.

    Modal images set these variables for every paid worker. This closes the gap
    between a one-time Volume smoke test and a later job: even a complete,
    internally valid newer pointer is rejected until code and data are advanced
    together deliberately.
    """
    expected_id = environment.get("MOMENTUM_EXPECTED_DATA_GENERATION")
    if expected_id and generation.generation_id != expected_id:
        raise RuntimeError(
            "canonical data generation mismatch: "
            f"expected {expected_id}, got {generation.generation_id}"
        )
    expected_manifest = environment.get("MOMENTUM_EXPECTED_DATA_MANIFEST_SHA256")
    if expected_manifest and generation.manifest_sha256 != expected_manifest:
        raise RuntimeError(
            "canonical data manifest mismatch: "
            f"expected {expected_manifest}, got {generation.manifest_sha256}"
        )


DATA_GENERATION: Final[DataGeneration] = bind_data_generation(
    DB_DIR,
    allow_legacy=True,
    # Refresh orchestration uses this only inside its isolated validation child
    # process, after every builder has stopped and while publication is pending.
    use_pointer=os.environ.get("MOMENTUM_DATA_COMPATIBILITY_VIEW") != "1",
)
enforce_expected_data_generation(DATA_GENERATION)


def canonical_db_file(name: str) -> Path:
    """Resolve an inventoried file inside this process's bound generation."""
    return DATA_GENERATION.file(name)


__all__ = [
    "DATA_GENERATION",
    "DB_DIR",
    "canonical_db_file",
    "enforce_expected_data_generation",
]
