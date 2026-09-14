"""Quality-labelled sector/industry history with official-over-fallback precedence."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Final, Iterable

import pandas as pd
from pandas.api.types import is_bool_dtype

from canonical_data import DATA_GENERATION

REPO: Final[Path] = Path(__file__).resolve().parent.parent
SECTOR_REFERENCE_DIR: Final[Path] = REPO / "data" / "reference" / "sector_rotation_import"
# These paths deliberately point inside the process-bound generation even when
# an older pointer has not inventoried them yet. Runtime loading then fails
# closed instead of falling back to a newer file under data/reference.
SECTOR_CLASSIFICATION_PARQUET: Final[Path] = (
    DATA_GENERATION.root / "sector_classification_intervals.parquet"
)
SECTOR_CLASSIFICATION_MANIFEST: Final[Path] = (
    DATA_GENERATION.root / "sector_classification_manifest.json"
)
SECTOR_COMPACT_SOURCE: Final[Path] = SECTOR_REFERENCE_DIR / "desktop_stock_industry_snapshot.parquet"

REQUIRED_COLUMNS: Final[frozenset[str]] = frozenset(
    {
        "symbol", "entity_id", "sector", "effective_from", "effective_to",
        "observation_date", "publication_date", "source_kind", "quality_status",
        "precedence", "is_causal", "source_ref", "provenance_sha256",
    }
)
UNKNOWN_SECTOR: Final[str] = "Unknown"
OFFICIAL_COVERAGE_START: Final[pd.Timestamp] = pd.Timestamp("2013-04-30")
OFFICIAL_COVERAGE_END: Final[pd.Timestamp] = pd.Timestamp("2022-04-29")


class SectorClassificationError(ValueError):
    """The hybrid sector asset or its provenance contract is invalid."""


def sector_data_posture() -> dict[str, object]:
    """Stable audit fields consumers should copy into run summaries/configs."""
    return {
        "sector_data_posture": "official-pit-with-static-unsynced-fallback",
        "data_posture": "noncausal-research",
        "research_posture": "noncausal-sector-fallback-authorized",
        "sector_taxonomy_posture": "mixed-official-nifty-and-2026-thewrap-industry",
        "sector_quality_precedence": [
            "official_pit",
            "official_observed_stale_forward",
            "official_observed_future_backfill",
            "static_unsynced_entity_fallback",
            "static_unsynced_symbol_fallback",
            "static_unsynced_unlinked_fallback",
            "unclassified",
        ],
        "sector_accuracy_claim": (
            "PIT-exact only on official_pit rows; observed-edge and Desktop "
            "fallback-assisted dates are runnable research, not a pure causal "
            "sector backtest"
        ),
        "sector_noncausal_reason": (
            "fallback rows either carry/backfill a dated official observation or "
            "use a 2026 industry snapshot; historical change dates are unsynchronised"
        ),
        "sector_comparability_warning": (
            "official Nifty classifications and the finer TheWrap industry taxonomy "
            "coexist on fallback-assisted dates"
        ),
        "sector_data_generation_id": DATA_GENERATION.generation_id,
        "sector_data_manifest_sha256": DATA_GENERATION.manifest_sha256,
    }


def _sha256(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_manifest(path: Path, manifest_path: Path) -> dict[str, object]:
    if not manifest_path.is_file():
        raise SectorClassificationError(f"sector provenance manifest not found: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SectorClassificationError(f"invalid sector provenance manifest: {exc}") from exc
    if manifest.get("contract") != "sector-classification-import" or manifest.get("version") != 1:
        raise SectorClassificationError("unsupported sector provenance contract")
    expected = (manifest.get("asset") or {}).get("sha256")
    if not isinstance(expected, str) or expected != _sha256(path):
        raise SectorClassificationError("sector classification asset hash does not match manifest")
    compact_expected = (manifest.get("compact_source") or {}).get("sha256")
    if not isinstance(compact_expected, str) or len(compact_expected) != 64:
        raise SectorClassificationError("sector manifest lacks compact-source provenance hash")
    for source in manifest.get("sources") or []:
        if not isinstance(source, dict) or not isinstance(source.get("repo_path"), str):
            continue
        name = Path(str(source["repo_path"])).name
        if name not in {"nifty500_sector_intervals.parquet", "all_market_entities.csv"}:
            continue
        try:
            current = DATA_GENERATION.file(name)
        except FileNotFoundError as exc:
            raise SectorClassificationError(
                f"sector generation lacks bound provenance input: {name}"
            ) from exc
        expected_source_hash = source.get("sha256")
        if not current.is_file() or expected_source_hash != _sha256(current):
            raise SectorClassificationError(
                f"sector input differs from its bound generation: {name}; rebuild the hybrid asset"
            )
    return manifest


def normalise_sector_intervals(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate and normalise a hybrid interval frame without resolving overlaps."""
    missing = sorted(REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        raise SectorClassificationError(f"sector interval asset missing columns: {missing}")
    if not is_bool_dtype(frame["is_causal"]):
        raise SectorClassificationError("sector interval is_causal must be boolean")
    out = frame[list(sorted(REQUIRED_COLUMNS))].copy()
    out["symbol"] = (
        out["symbol"].astype(str).str.replace(".NS", "", regex=False).str.strip().str.upper()
    )
    out["sector"] = out["sector"].astype(str).str.strip()
    for column in ("effective_from", "effective_to", "observation_date", "publication_date"):
        out[column] = pd.to_datetime(out[column], errors="coerce").dt.normalize()
    out["precedence"] = pd.to_numeric(out["precedence"], errors="coerce")
    out["is_causal"] = out["is_causal"].astype(bool)
    if out[
        [
            "symbol", "sector", "effective_from", "observation_date",
            "publication_date", "precedence",
        ]
    ].isna().any().any():
        raise SectorClassificationError("sector interval asset has missing/unparseable values")
    if out["sector"].str.lower().isin({"", "nan", "none", "unknown"}).any():
        raise SectorClassificationError("sector interval asset has blank/unknown classifications")
    if (out["effective_to"].notna() & (out["effective_to"] < out["effective_from"])).any():
        raise SectorClassificationError("sector interval asset has inverted intervals")
    if not out["provenance_sha256"].astype(str).str.fullmatch(r"[0-9a-f]{64}").all():
        raise SectorClassificationError("sector interval asset has malformed provenance hashes")
    return out.sort_values(
        ["symbol", "effective_from", "precedence"], ascending=[True, True, False]
    ).reset_index(drop=True)


def load_sector_classification_history(
    path: Path | None = None,
    *,
    manifest_path: Path | None = None,
    verify_provenance: bool = True,
) -> pd.DataFrame:
    """Load the combined official-PIT plus explicitly static-fallback intervals."""
    try:
        source = (
            DATA_GENERATION.file("sector_classification_intervals.parquet")
            if path is None else Path(path)
        )
        provenance_path = (
            DATA_GENERATION.file("sector_classification_manifest.json")
            if manifest_path is None else Path(manifest_path)
        )
    except FileNotFoundError as exc:
        raise SectorClassificationError(
            "bound data generation does not contain the hybrid sector asset and manifest"
        ) from exc
    if not source.is_file():
        raise SectorClassificationError(f"sector classification asset not found: {source}")
    manifest = _verify_manifest(source, provenance_path) if verify_provenance else None
    out = normalise_sector_intervals(pd.read_parquet(source))
    if manifest is not None:
        asset = manifest.get("asset") or {}
        official = out["quality_status"].eq("official_pit")
        observed_fallback = out["quality_status"].str.startswith("official_observed_")
        fallback = out["quality_status"].str.startswith("static_unsynced")
        unknown_quality = out.loc[
            ~(official | observed_fallback | fallback), "quality_status"
        ].unique().tolist()
        if unknown_quality:
            raise SectorClassificationError(
                f"sector asset has unrecognised quality tiers: {unknown_quality[:8]}"
            )
        if not out.loc[official, "is_causal"].all():
            raise SectorClassificationError("official_pit rows must be marked causal")
        if (
            out.loc[official, "publication_date"]
            > out.loc[official, "effective_from"]
        ).any():
            raise SectorClassificationError(
                "official_pit rows cannot be effective before publication"
            )
        if out.loc[observed_fallback, "is_causal"].any():
            raise SectorClassificationError(
                "official-observed fallback rows must be marked noncausal"
            )
        if out.loc[fallback, "is_causal"].any():
            raise SectorClassificationError("static fallback rows must be marked noncausal")
        expected_precedence = {
            "official_pit": 100,
            "official_observed_stale_forward": 30,
            "official_observed_future_backfill": 20,
            "static_unsynced_entity_fallback": 10,
            "static_unsynced_symbol_fallback": 5,
            "static_unsynced_unlinked_fallback": 1,
        }
        actual_precedence = out.groupby("quality_status")["precedence"].unique()
        for quality, expected in expected_precedence.items():
            if quality in actual_precedence.index and set(actual_precedence[quality]) != {expected}:
                raise SectorClassificationError(
                    f"{quality} rows must use precedence {expected}"
                )
        compact_hash = str((manifest.get("compact_source") or {}).get("sha256", ""))
        fallback_hashes = set(out.loc[fallback, "provenance_sha256"].astype(str))
        if fallback.any() and fallback_hashes != {compact_hash}:
            raise SectorClassificationError(
                "static fallback provenance does not match the vendored compact snapshot"
            )
        expected_counts = {
            "rows": len(out),
            "official_rows": int(official.sum()),
            "official_observed_fallback_rows": int(observed_fallback.sum()),
            "desktop_fallback_rows": int(fallback.sum()),
            "fallback_rows": int(fallback.sum()),
        }
        # Version-1 manifests originally used fallback_rows for every non-PIT
        # row. Preserve that contract while checking the more useful split when
        # it is present in newly staged/published manifests.
        expected_counts["fallback_rows"] = int((observed_fallback | fallback).sum())
        for key, actual in expected_counts.items():
            if key not in asset and key in {
                "official_observed_fallback_rows", "desktop_fallback_rows"
            }:
                continue
            if asset.get(key) != actual:
                raise SectorClassificationError(
                    f"sector manifest {key}={asset.get(key)!r} disagrees with asset {actual}"
                )
    out.attrs["data_posture"] = "official-pit-with-static-unsynced-fallback"
    out.attrs["highest_precedence_wins"] = True
    out.attrs["manifest"] = manifest
    return out


def official_pit_sector_history(frame: pd.DataFrame) -> pd.DataFrame:
    """Return only exact dated official rows for a bounded causal study."""
    history = normalise_sector_intervals(frame)
    exact = history.loc[history["quality_status"].eq("official_pit")].copy()
    if exact.empty or not exact["is_causal"].all():
        raise SectorClassificationError("exact official PIT sector history is unavailable")
    return exact.reset_index(drop=True)


def official_sector_posture() -> dict[str, object]:
    """Permitted claims for a date-bounded, fully covered official-only run."""
    return {
        "sector_data_posture": "official-pit-exact-bounded",
        "data_posture": "causal",
        "research_posture": "causal-official-sector-history",
        "sector_taxonomy_posture": "official-nifty-industry-as-published",
        "sector_accuracy_claim": (
            "exact official Nifty 500 industry classifications, with every "
            "eligible symbol/date intersected with the dated sector archive "
            "inside its verified window"
        ),
        "sector_universe_posture": "nifty500-membership-intersect-official-sector-snapshot",
        "sector_official_coverage_start": OFFICIAL_COVERAGE_START.date().isoformat(),
        "sector_official_coverage_end": OFFICIAL_COVERAGE_END.date().isoformat(),
        "sector_data_generation_id": DATA_GENERATION.generation_id,
        "sector_data_manifest_sha256": DATA_GENERATION.manifest_sha256,
    }


def resolve_sector_classifications(
    frame: pd.DataFrame,
    as_of: str | pd.Timestamp,
    *,
    symbols: Iterable[str] | None = None,
    include_unknown: bool = False,
) -> pd.DataFrame:
    """Resolve one date; exact official rows win over every static fallback row."""
    history = normalise_sector_intervals(frame)
    date = pd.Timestamp(as_of).normalize()
    active = history.loc[
        history["effective_from"].le(date)
        & (history["effective_to"].isna() | history["effective_to"].ge(date))
    ].copy()
    wanted: list[str] | None = None
    if symbols is not None:
        wanted = list(
            dict.fromkeys(
                str(value).replace(".NS", "").strip().upper() for value in symbols
            )
        )
        active = active.loc[active["symbol"].isin(wanted)]
    if not active.empty:
        top = active.groupby("symbol")["precedence"].transform("max")
        winners = active.loc[active["precedence"].eq(top)]
        conflicts = winners.groupby("symbol")["sector"].nunique()
        bad = conflicts[conflicts.gt(1)]
        if not bad.empty:
            raise SectorClassificationError(
                f"equal-precedence sector conflicts on {date.date()}: {bad.index.tolist()[:8]}"
            )
        winners = winners.sort_values(
            ["symbol", "observation_date", "provenance_sha256"],
            ascending=[True, False, True],
        ).drop_duplicates("symbol", keep="first")
    else:
        winners = history.iloc[0:0].copy()
    winners["as_of"] = date
    if include_unknown and wanted is not None:
        missing = [symbol for symbol in wanted if symbol not in set(winners["symbol"])]
        if missing:
            unknown = pd.DataFrame(
                {
                    "symbol": missing,
                    "sector": UNKNOWN_SECTOR,
                    "quality_status": "unclassified",
                    "source_kind": "none",
                    "precedence": 0,
                    "is_causal": False,
                    "as_of": date,
                }
            )
            winners = pd.concat([winners, unknown], ignore_index=True, sort=False)
    return winners.sort_values("symbol").reset_index(drop=True)


def sector_classification_panel(
    frame: pd.DataFrame,
    dates: pd.DatetimeIndex,
    symbols: Iterable[str],
    *,
    field: str = "sector",
) -> pd.DataFrame:
    """Build a date x symbol panel for a classification or quality field."""
    if field not in {"sector", "quality_status", "source_kind", "is_causal"}:
        raise ValueError(f"unsupported sector panel field: {field}")
    index = pd.DatetimeIndex(pd.to_datetime(dates)).tz_localize(None).normalize()
    names = list(
        dict.fromkeys(str(value).replace(".NS", "").strip().upper() for value in symbols)
    )
    default: object = False if field == "is_causal" else UNKNOWN_SECTOR if field == "sector" else "unclassified"
    panel = pd.DataFrame(default, index=index, columns=names)
    history = normalise_sector_intervals(frame)
    history = history.loc[history["symbol"].isin(names)]
    # Low precedence is painted first; exact official classifications overwrite
    # the static snapshot only on the sessions where the official interval is live.
    history = history.sort_values(["precedence", "observation_date"])
    winning_precedence = pd.DataFrame(-1.0, index=index, columns=names)
    for row in history.itertuples(index=False):
        mask = index >= row.effective_from
        if pd.notna(row.effective_to):
            mask &= index <= row.effective_to
        current = winning_precedence.loc[mask, row.symbol]
        equal = current.eq(float(row.precedence))
        if bool(equal.any()):
            existing = panel.loc[mask, row.symbol].loc[equal]
            value = getattr(row, field)
            if field == "sector" and bool(existing.ne(value).any()):
                raise SectorClassificationError(
                    f"equal-precedence sector conflict for {row.symbol}"
                )
        replace = current.le(float(row.precedence))
        chosen_dates = current.index[replace]
        panel.loc[chosen_dates, row.symbol] = getattr(row, field)
        winning_precedence.loc[chosen_dates, row.symbol] = float(row.precedence)
    panel.index.name = "date"
    panel.columns.name = "symbol"
    panel.attrs["data_posture"] = "official-pit-with-static-unsynced-fallback"
    return panel
