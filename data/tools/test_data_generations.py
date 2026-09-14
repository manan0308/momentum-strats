from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "data"))

from ops_safety import (  # noqa: E402
    GENERATION_POINTER,
    atomic_csv,
    atomic_parquet,
    atomic_text,
    bind_data_generation,
    publish_data_generation,
    refresh_lock,
    sha256_file,
)


TEST_REQUIRED = (
    "all_market_pit.parquet",
    "all_market_adjusted.parquet",
    "all_market_universes.parquet",
    "all_market_entities.csv",
    "_band_valid_from.json",
)


def _publish(db: Path, **kwargs):
    return publish_data_generation(
        db, required_files=TEST_REQUIRED, optional_files=(), **kwargs
    )


def _bind(db: Path, **kwargs):
    return bind_data_generation(db, required_files=TEST_REQUIRED, **kwargs)


def _write_candidate(db: Path, *, marker: float, mismatched_adjusted: bool = False) -> None:
    sessions = pd.to_datetime(["2024-01-02", "2024-01-03"])
    panel = pd.DataFrame(
        {
            "date": sessions,
            "symbol": ["SAFE", "SAFE"],
            "close": [marker, marker + 1.0],
        }
    )
    adjusted = panel.iloc[:1].copy() if mismatched_adjusted else panel.copy()
    universe = pd.DataFrame(
        {
            "date": [sessions[-1]],
            "band": ["top500"],
            "symbol": ["SAFE"],
            "band_full": [True],
            "band_usable": [True],
        }
    )
    entities = pd.DataFrame({"symbol": ["SAFE"], "entity_id": ["ISIN:SAFE"]})
    atomic_parquet(panel, db / "all_market_pit.parquet", index=False)
    atomic_parquet(adjusted, db / "all_market_adjusted.parquet", index=False)
    atomic_parquet(universe, db / "all_market_universes.parquet", index=False)
    atomic_csv(entities, db / "all_market_entities.csv", index=False)
    atomic_text(json.dumps({"top500": "2024-01-03"}), db / "_band_valid_from.json")


def test_reader_binding_never_crosses_an_atomic_pointer_swap(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    first = _publish(db, producer="test", generation_id="first")
    assert pd.read_parquet(first.file("all_market_adjusted.parquet"))["close"].tolist() == [
        10.0,
        11.0,
    ]

    # Builders may replace every compatibility file while the old pointer is
    # live. Both an existing binding and a new reader still see generation one.
    _write_candidate(db, marker=20.0)
    during_refresh = _bind(db)
    assert during_refresh.generation_id == "first"
    assert pd.read_parquet(during_refresh.file("all_market_pit.parquet"))["close"].tolist() == [
        10.0,
        11.0,
    ]

    second = _publish(db, producer="test", generation_id="second")
    assert _bind(db).generation_id == "second"
    assert pd.read_parquet(second.file("all_market_pit.parquet"))["close"].tolist() == [
        20.0,
        21.0,
    ]
    # A process that already bound generation one remains internally coherent.
    assert pd.read_parquet(first.file("all_market_adjusted.parquet"))["close"].tolist() == [
        10.0,
        11.0,
    ]


def test_failed_generation_validation_preserves_previous_pointer(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    _publish(db, producer="test", generation_id="good")
    pointer_before = (db / GENERATION_POINTER).read_bytes()

    _write_candidate(db, marker=20.0, mismatched_adjusted=True)
    with pytest.raises(RuntimeError, match="row counts differ"):
        _publish(db, producer="test", generation_id="bad")

    assert (db / GENERATION_POINTER).read_bytes() == pointer_before
    assert _bind(db).generation_id == "good"
    assert not (db / "generations" / "bad").exists()


def test_reader_rejects_file_tampering_even_when_size_is_unchanged(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    generation = _publish(db, producer="test", generation_id="sealed")
    artifact = generation.file("_band_valid_from.json")
    original = artifact.read_bytes()
    replacement = original.replace(b"2024-01-03", b"2024-01-04")
    assert len(replacement) == len(original)
    artifact.write_bytes(replacement)

    with pytest.raises(RuntimeError, match="artifact hash mismatch"):
        _bind(db)


def test_compatibility_view_is_explicit_and_does_not_move_pointer(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    _publish(db, producer="test", generation_id="published")
    _write_candidate(db, marker=30.0)

    candidate = _bind(db, use_pointer=False)
    assert candidate.legacy is True
    assert pd.read_parquet(candidate.file("all_market_pit.parquet"))["close"].tolist() == [
        30.0,
        31.0,
    ]
    assert _bind(db).generation_id == "published"


def test_partial_hybrid_sector_pair_cannot_be_published(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    pd.DataFrame({"symbol": ["SAFE"], "sector": ["Industrials"]}).to_parquet(
        db / "sector_classification_intervals.parquet", index=False
    )

    with pytest.raises(RuntimeError, match="asset and provenance manifest"):
        publish_data_generation(
            db,
            producer="test",
            generation_id="partial-sector",
            required_files=TEST_REQUIRED,
            optional_files=(
                "sector_classification_intervals.parquet",
                "sector_classification_manifest.json",
            ),
        )
    assert not (db / GENERATION_POINTER).exists()


def test_default_publication_refuses_a_runtime_incomplete_generation(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)

    with pytest.raises(FileNotFoundError, match="indices.parquet"):
        publish_data_generation(db, producer="test", generation_id="not-runtime-complete")
    assert not (db / GENERATION_POINTER).exists()


def test_default_publication_requires_ca_risk_ledger(tmp_path: Path) -> None:
    from ops_safety import CORE_GENERATION_FILES

    assert "all_market_ca_risk_events.csv" in CORE_GENERATION_FILES
    # This isolates the CA contract from the other runtime assets: every other
    # required name is represented by a non-empty placeholder, so publication
    # must identify the missing CA ledger itself before staging anything.
    db = tmp_path / "db"
    db.mkdir()
    for name in CORE_GENERATION_FILES:
        if name == "all_market_ca_risk_events.csv":
            continue
        path = db / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"placeholder")
    with pytest.raises(FileNotFoundError, match="all_market_ca_risk_events.csv"):
        publish_data_generation(db, producer="test", generation_id="missing-ca-risk")
    assert not (db / GENERATION_POINTER).exists()


def test_equity_session_inventory_is_bound_to_adjusted_tape_hash(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.mkdir()
    _write_candidate(db, marker=10.0)
    source_hash = sha256_file(db / "all_market_adjusted.parquet")
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "n_symbols": [20, 20],
            "source_adjusted_sha256": [source_hash, source_hash],
        }
    ).to_parquet(db / "equity_sessions.parquet", index=False)
    required = (*TEST_REQUIRED, "equity_sessions.parquet")
    publish_data_generation(
        db, producer="test", generation_id="sessions-good",
        required_files=required, optional_files=(),
    )

    frame = pd.read_parquet(db / "equity_sessions.parquet")
    frame["source_adjusted_sha256"] = "0" * 64
    frame.to_parquet(db / "equity_sessions.parquet", index=False)
    with pytest.raises(RuntimeError, match="not derived from staged"):
        publish_data_generation(
            db, producer="test", generation_id="sessions-bad",
            required_files=required, optional_files=(),
        )


def test_refresh_lock_refuses_a_competing_publisher(tmp_path: Path) -> None:
    lock = tmp_path / ".refresh.lock"
    with refresh_lock(lock):
        with pytest.raises(RuntimeError, match="another data refresh"):
            with refresh_lock(lock):
                pytest.fail("non-reentrant refresh lock unexpectedly succeeded")
