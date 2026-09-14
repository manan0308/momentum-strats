from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))
if str(BACKTEST.parent / "data") not in sys.path:
    sys.path.insert(0, str(BACKTEST.parent / "data"))

import sector_data as sector_module  # noqa: E402
from sector_data import (  # noqa: E402
    SECTOR_COMPACT_SOURCE,
    SectorClassificationError,
    load_sector_classification_history,
    official_pit_sector_history,
    official_sector_posture,
    resolve_sector_classifications,
    sector_classification_panel,
    sector_data_posture,
)
from ops_safety import publish_data_generation  # noqa: E402


DATA = BACKTEST.parent / "data"
DB = DATA / "db"


def _row(symbol: str, sector: str, start: str, end: str | None, quality: str, precedence: int) -> dict:
    return {
        "symbol": symbol,
        "entity_id": f"ENTITY:{symbol}",
        "sector": sector,
        "effective_from": start,
        "effective_to": end,
        "observation_date": start,
        "publication_date": start,
        "source_kind": "official" if precedence == 100 else "desktop",
        "quality_status": quality,
        "precedence": precedence,
        "is_causal": precedence == 100,
        "source_ref": "fixture",
        "provenance_sha256": "a" * 64,
    }


def test_official_interval_wins_then_static_fallback_resumes() -> None:
    frame = pd.DataFrame(
        [
            _row("A", "Static", "1994-01-01", None, "static_unsynced_entity_fallback", 10),
            _row("A", "Exact", "2020-01-01", "2020-12-31", "official_pit", 100),
        ]
    )
    before = resolve_sector_classifications(frame, "2019-06-01").set_index("symbol")
    exact = resolve_sector_classifications(frame, "2020-06-01").set_index("symbol")
    after = resolve_sector_classifications(frame, "2021-06-01").set_index("symbol")
    assert before.at["A", "sector"] == "Static"
    assert exact.at["A", "sector"] == "Exact"
    assert exact.at["A", "quality_status"] == "official_pit"
    assert bool(exact.at["A", "is_causal"])
    assert after.at["A", "sector"] == "Static"
    assert after.at["A", "quality_status"].startswith("static_unsynced")


def test_unknown_symbols_remain_explicitly_unknown() -> None:
    frame = pd.DataFrame(
        [_row("A", "Exact", "2020-01-01", None, "official_pit", 100)]
    )
    resolved = resolve_sector_classifications(
        frame, "2020-06-01", symbols=["A", "MISSING"], include_unknown=True
    ).set_index("symbol")
    assert resolved.at["MISSING", "sector"] == "Unknown"
    assert resolved.at["MISSING", "quality_status"] == "unclassified"
    assert not bool(resolved.at["MISSING", "is_causal"])


def test_panel_applies_the_same_precedence_policy() -> None:
    frame = pd.DataFrame(
        [
            _row("A", "Static", "1994-01-01", None, "static_unsynced_entity_fallback", 10),
            _row("A", "Exact", "2020-01-02", "2020-01-03", "official_pit", 100),
        ]
    )
    dates = pd.DatetimeIndex(pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-06"]))
    sectors = sector_classification_panel(frame, dates, ["A", "B"])
    quality = sector_classification_panel(frame, dates, ["A", "B"], field="quality_status")
    assert sectors["A"].tolist() == ["Static", "Exact", "Static"]
    assert quality["A"].tolist() == [
        "static_unsynced_entity_fallback", "official_pit", "static_unsynced_entity_fallback"
    ]
    assert sectors["B"].eq("Unknown").all()


def test_official_only_view_excludes_every_fallback_tier() -> None:
    frame = pd.DataFrame(
        [
            _row("A", "Desktop", "1994-01-01", None, "static_unsynced_entity_fallback", 10),
            _row("A", "Observed", "2019-01-01", None, "official_observed_stale_forward", 30),
            _row("A", "Exact", "2020-01-01", "2020-12-31", "official_pit", 100),
        ]
    )
    frame.loc[frame["quality_status"].ne("official_pit"), "is_causal"] = False
    exact = official_pit_sector_history(frame)

    assert exact["quality_status"].tolist() == ["official_pit"]
    assert exact["sector"].tolist() == ["Exact"]
    posture = official_sector_posture()
    assert posture["data_posture"] == "causal"
    assert posture["sector_data_posture"] == "official-pit-exact-bounded"


def test_equal_precedence_conflicts_fail_closed() -> None:
    frame = pd.DataFrame(
        [
            _row("A", "One", "2020-01-01", None, "official_pit", 100),
            _row("A", "Two", "2020-01-01", None, "official_pit", 100),
        ]
    )
    with pytest.raises(SectorClassificationError, match="equal-precedence"):
        resolve_sector_classifications(frame, "2020-06-01")


def test_missing_publication_date_cannot_be_labelled_official_pit() -> None:
    frame = pd.DataFrame(
        [_row("A", "Exact", "2020-01-01", None, "official_pit", 100)]
    )
    frame.loc[0, "publication_date"] = None
    with pytest.raises(SectorClassificationError, match="missing/unparseable"):
        resolve_sector_classifications(frame, "2020-06-01")


def test_committed_asset_has_verified_provenance_and_both_quality_tiers() -> None:
    # Validate the compatibility build outputs explicitly. Runtime defaults are
    # tested against an isolated immutable generation below, so this test does
    # not depend on which generation pointer happens to be live during a rebuild.
    frame = load_sector_classification_history(
        DB / "sector_classification_intervals.parquet",
        manifest_path=DB / "sector_classification_manifest.json",
    )
    assert {"official_pit", "static_unsynced_entity_fallback"} <= set(frame["quality_status"])
    assert frame.loc[frame["quality_status"].eq("official_pit"), "is_causal"].all()
    assert not frame.loc[frame["quality_status"].str.startswith("static_unsynced"), "is_causal"].any()
    posture = sector_data_posture()
    assert posture["sector_data_posture"] == "official-pit-with-static-unsynced-fallback"
    assert posture["data_posture"] == "noncausal-research"
    assert posture["research_posture"] == "noncausal-sector-fallback-authorized"
    assert posture["sector_taxonomy_posture"].startswith("mixed-official-nifty")
    assert "not a pure causal" in str(posture["sector_accuracy_claim"])


def test_runtime_sector_loader_is_bound_to_one_data_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_db = tmp_path / "db"
    temp_db.mkdir()
    generation = publish_data_generation(
        temp_db,
        source_root=DB,
        producer="test-sector-generation-binding",
        generation_id="sector-bound",
    )
    monkeypatch.setattr(sector_module, "DATA_GENERATION", generation)

    frame = sector_module.load_sector_classification_history()
    expected_rows = json.loads(
        (DB / "sector_classification_manifest.json").read_text(encoding="utf-8")
    )["asset"]["rows"]
    assert len(frame) == expected_rows
    assert generation.file("sector_classification_intervals.parquet").parent == generation.root
    assert generation.file("sector_classification_manifest.json").parent == generation.root
    posture = sector_module.sector_data_posture()
    assert posture["sector_data_generation_id"] == "sector-bound"
    assert posture["sector_data_manifest_sha256"] == generation.manifest_sha256


def test_asset_hash_mismatch_fails_closed(tmp_path: Path) -> None:
    asset = tmp_path / "intervals.parquet"
    pd.DataFrame([_row("A", "Exact", "2020-01-01", None, "official_pit", 100)]).to_parquet(asset)
    compact_hash = hashlib.sha256(SECTOR_COMPACT_SOURCE.read_bytes()).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "contract": "sector-classification-import",
                "version": 1,
                "asset": {"sha256": "0" * 64},
                "compact_source": {"sha256": compact_hash},
                "sources": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(SectorClassificationError, match="asset hash"):
        load_sector_classification_history(asset, manifest_path=manifest)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ({"is_causal": True}, "static fallback rows must be marked noncausal"),
        ({"provenance_sha256": "b" * 64}, "fallback provenance"),
        ({"precedence": 100}, "must use precedence 10"),
    ],
)
def test_manifest_bound_static_fallback_cannot_masquerade_as_causal(
    tmp_path: Path, mutation: dict[str, object], message: str
) -> None:
    compact_hash = hashlib.sha256(SECTOR_COMPACT_SOURCE.read_bytes()).hexdigest()
    row = _row(
        "A", "Static", "1994-01-01", None,
        "static_unsynced_entity_fallback", 10,
    )
    row["is_causal"] = False
    row["provenance_sha256"] = compact_hash
    row.update(mutation)
    asset = tmp_path / "intervals.parquet"
    pd.DataFrame([row]).to_parquet(asset)
    asset_hash = hashlib.sha256(asset.read_bytes()).hexdigest()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "contract": "sector-classification-import",
                "version": 1,
                "asset": {
                    "sha256": asset_hash,
                    "rows": 1,
                    "official_rows": 0,
                    "fallback_rows": 1,
                },
                "compact_source": {"sha256": compact_hash},
                "sources": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(SectorClassificationError, match=message):
        load_sector_classification_history(asset, manifest_path=manifest)


def test_manifest_bound_official_row_cannot_predate_publication(tmp_path: Path) -> None:
    compact_hash = hashlib.sha256(SECTOR_COMPACT_SOURCE.read_bytes()).hexdigest()
    row = _row("A", "Official", "2020-01-01", "2020-01-31", "official_pit", 100)
    row["publication_date"] = "2020-01-02"
    asset = tmp_path / "intervals.parquet"
    pd.DataFrame([row]).to_parquet(asset)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "contract": "sector-classification-import",
                "version": 1,
                "asset": {
                    "sha256": hashlib.sha256(asset.read_bytes()).hexdigest(),
                    "rows": 1,
                    "official_rows": 1,
                    "fallback_rows": 0,
                },
                "compact_source": {"sha256": compact_hash},
                "sources": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(SectorClassificationError, match="before publication"):
        load_sector_classification_history(asset, manifest_path=manifest)
