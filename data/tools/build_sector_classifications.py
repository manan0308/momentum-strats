#!/usr/bin/env python3
"""Import the Desktop sector-rotation snapshot and build one labelled resolver asset.

The official Nifty 500 monthly intervals remain the highest-quality source.  The
Desktop snapshot is deliberately a lower-priority, static/unsynchronised
fallback: it can fill years and symbols the public official archive does not
cover, but it must never masquerade as point-in-time industry history.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Final

import pandas as pd

REPO: Final[Path] = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from data.ops_safety import atomic_parquet, atomic_text, refresh_lock, sha256_file  # noqa: E402

DATA: Final[Path] = REPO / "data"
DB: Final[Path] = DATA / "db"
REFERENCE: Final[Path] = DATA / "reference" / "sector_rotation_import"
COMPACT_SOURCE: Final[Path] = REFERENCE / "desktop_stock_industry_snapshot.parquet"
INTERVALS: Final[Path] = REFERENCE / "sector_classification_intervals.parquet"
MANIFEST: Final[Path] = REFERENCE / "manifest.json"
CANONICAL_INTERVALS: Final[Path] = DB / "sector_classification_intervals.parquet"
CANONICAL_MANIFEST: Final[Path] = DB / "sector_classification_manifest.json"
README: Final[Path] = REFERENCE / "README.md"
OFFICIAL: Final[Path] = DB / "nifty500_sector_intervals.parquet"
ENTITIES: Final[Path] = DB / "all_market_entities.csv"
LOCK: Final[Path] = DB / ".refresh.lock"
DEFAULT_DESKTOP: Final[Path] = Path(
    "/Users/mananagarwal/Desktop/sector rotation/Codex/outputs/stock_sector_mapping.parquet"
)
DEFAULT_DESKTOP_CSV: Final[Path] = Path(
    "/Users/mananagarwal/Desktop/sector rotation/Codex/outputs/Stock Sector Mapping.csv"
)
OG_CLAUDE: Final[Path] = Path("/Users/mananagarwal/Desktop/sector rotation/OG Claude")
PANEL_START: Final[pd.Timestamp] = pd.Timestamp("1994-11-03")
OFFICIAL_STALE_PRECEDENCE: Final[int] = 30
OFFICIAL_FUTURE_PRECEDENCE: Final[int] = 20

COMPACT_COLUMNS: Final[dict[str, str]] = {
    "symbol": "source_symbol",
    "dhan_trading_symbol": "current_symbol",
    "dhan_isin": "isin",
    "company_name": "company_name",
    "industry": "industry",
    "subindustry": "subindustry",
    "industry_usable": "industry_usable",
    "source_timestamp": "observed_at",
    "source_series": "source_series",
    "dhan_instrument_match_status": "instrument_match_status",
}


def _normalise_symbol(values: pd.Series) -> pd.Series:
    return (
        values.astype(str)
        .str.replace(".NS", "", regex=False)
        .str.strip()
        .str.upper()
    )


def import_desktop_snapshot(path: Path) -> pd.DataFrame:
    """Reduce the 44-column working export to immutable classification evidence."""
    raw = pd.read_parquet(path)
    missing = sorted(set(COMPACT_COLUMNS) - set(raw.columns))
    if missing:
        raise ValueError(f"Desktop mapping lacks required columns: {missing}")
    out = raw[list(COMPACT_COLUMNS)].rename(columns=COMPACT_COLUMNS).copy()
    out["source_symbol"] = _normalise_symbol(out["source_symbol"])
    out["current_symbol"] = _normalise_symbol(out["current_symbol"])
    out["isin"] = out["isin"].astype(str).str.strip().str.upper()
    out["company_name"] = out["company_name"].astype(str).str.strip()
    out["industry"] = out["industry"].astype(str).str.strip()
    out["subindustry"] = out["subindustry"].astype(str).str.strip()
    out["observed_at"] = pd.to_datetime(out["observed_at"], errors="raise").dt.normalize()
    out["industry_usable"] = out["industry_usable"].astype(bool)
    if len(out) < 2_500 or out["source_symbol"].duplicated().any():
        raise ValueError("Desktop snapshot is unexpectedly small or has duplicate symbols")
    if out[["source_symbol", "current_symbol", "isin", "industry"]].isna().any().any():
        raise ValueError("Desktop snapshot has missing classification identity fields")
    if out["industry"].str.lower().isin({"", "nan", "none", "unknown"}).any():
        raise ValueError("Desktop snapshot has blank/unknown industry labels")
    return out.sort_values("source_symbol").reset_index(drop=True)


def _fallback_intervals(compact: pd.DataFrame, entities: pd.DataFrame) -> pd.DataFrame:
    usable = compact.loc[compact["industry_usable"]].copy()
    entities = entities.copy()
    required = {"entity_id", "symbol", "first_date", "last_date"}
    missing = sorted(required - set(entities.columns))
    if missing:
        raise ValueError(f"entity ledger lacks required columns: {missing}")
    entities["symbol"] = _normalise_symbol(entities["symbol"])
    entities["entity_id"] = entities["entity_id"].astype(str).str.strip().str.upper()
    entities["first_date"] = pd.to_datetime(entities["first_date"], errors="raise").dt.normalize()
    entities["last_date"] = pd.to_datetime(entities["last_date"], errors="raise").dt.normalize()
    panel_end = entities["last_date"].max()

    rows: list[dict[str, object]] = []
    represented: set[tuple[str, str]] = set()
    for source in usable.itertuples(index=False):
        aliases = entities.loc[entities["entity_id"].eq(source.isin)]
        for alias in aliases.itertuples(index=False):
            key = (str(alias.symbol), str(source.isin))
            if key in represented:
                continue
            represented.add(key)
            rows.append(
                {
                    "symbol": alias.symbol,
                    "entity_id": source.isin,
                    "sector": source.industry,
                    "effective_from": alias.first_date,
                    "effective_to": pd.NaT if alias.last_date == panel_end else alias.last_date,
                    "observation_date": source.observed_at,
                    "publication_date": source.observed_at,
                    "source_kind": "desktop_thewrap_static_snapshot",
                    "quality_status": "static_unsynced_entity_fallback",
                    "precedence": 10,
                    "is_causal": False,
                    "source_ref": "desktop_stock_industry_snapshot.parquet",
                }
            )

        # Some historical rows use a different ISIN after a split or data-source
        # transition.  A direct ticker match is still useful, but is labelled as
        # the weaker symbol-level fallback rather than silently treated as entity proof.
        known_symbols = {str(value) for value in aliases["symbol"]}
        direct_symbols = {str(source.source_symbol), str(source.current_symbol)} - known_symbols
        direct = entities.loc[entities["symbol"].isin(direct_symbols)]
        for alias in direct.itertuples(index=False):
            key = (str(alias.symbol), str(source.isin))
            if key in represented:
                continue
            represented.add(key)
            rows.append(
                {
                    "symbol": alias.symbol,
                    "entity_id": alias.entity_id,
                    "sector": source.industry,
                    "effective_from": alias.first_date,
                    "effective_to": pd.NaT if alias.last_date == panel_end else alias.last_date,
                    "observation_date": source.observed_at,
                    "publication_date": source.observed_at,
                    "source_kind": "desktop_thewrap_static_snapshot",
                    "quality_status": "static_unsynced_symbol_fallback",
                    "precedence": 5,
                    "is_causal": False,
                    "source_ref": "desktop_stock_industry_snapshot.parquet",
                }
            )

        if aliases.empty and direct.empty:
            rows.append(
                {
                    "symbol": source.current_symbol,
                    "entity_id": source.isin,
                    "sector": source.industry,
                    "effective_from": PANEL_START,
                    "effective_to": pd.NaT,
                    "observation_date": source.observed_at,
                    "publication_date": source.observed_at,
                    "source_kind": "desktop_thewrap_static_snapshot",
                    "quality_status": "static_unsynced_unlinked_fallback",
                    "precedence": 1,
                    "is_causal": False,
                    "source_ref": "desktop_stock_industry_snapshot.parquet",
                }
            )
    return pd.DataFrame(rows)


def _official_intervals(path: Path) -> pd.DataFrame:
    raw = pd.read_parquet(path)
    required = {
        "symbol", "entity_id", "sector", "effective_from", "effective_to",
        "observation_date", "publication_date", "source_kind", "source_url",
        "archive_sha256",
    }
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"official sector history lacks required columns: {missing}")
    out = raw[
        [
            "symbol", "entity_id", "sector", "effective_from", "effective_to",
            "observation_date", "publication_date", "source_kind", "source_url",
            "archive_sha256",
        ]
    ].copy()
    out["quality_status"] = "official_pit"
    out["precedence"] = 100
    out["is_causal"] = True
    out["source_ref"] = out.pop("source_url")
    out["provenance_sha256"] = out.pop("archive_sha256")
    return out


def _official_observed_fallback_intervals(entities: pd.DataFrame) -> pd.DataFrame:
    """Extend observed official labels only into otherwise uncovered edge/gap dates.

    These rows improve coverage for historical names absent from the 2026 Desktop
    snapshot.  They are never described as point-in-time truth: a first observed
    label backfilled into earlier dates is future-looking, while a last observed
    label carried through an archive gap may have gone stale.  Exact official
    intervals retain precedence 100 and always replace these rows.
    """
    observed = _official_intervals(OFFICIAL)
    ledger = entities.copy()
    ledger["symbol"] = _normalise_symbol(ledger["symbol"])
    ledger["entity_id"] = ledger["entity_id"].astype(str).str.strip().str.upper()
    ledger["first_date"] = pd.to_datetime(ledger["first_date"], errors="raise").dt.normalize()
    ledger["last_date"] = pd.to_datetime(ledger["last_date"], errors="raise").dt.normalize()
    panel_end = ledger["last_date"].max()

    # The maintained entity ledger is authoritative for ticker lineage.  This
    # also repairs the one official archive identity whose old ISIN no longer
    # matches the canonical lineage but whose ticker is unambiguous.
    symbol_entity = (
        ledger.sort_values(["symbol", "last_date"])
        .drop_duplicates("symbol", keep="last")
        .set_index("symbol")["entity_id"]
    )
    observed["lineage_id"] = observed["symbol"].map(symbol_entity).fillna(
        observed["entity_id"]
    )

    rows: list[dict[str, object]] = []
    one_day = pd.Timedelta(days=1)
    for lineage_id, evidence in observed.groupby("lineage_id", sort=False):
        evidence = evidence.sort_values(
            ["effective_from", "effective_to", "publication_date", "symbol"]
        ).drop_duplicates(
            ["effective_from", "effective_to", "sector"], keep="last"
        )
        aliases = ledger.loc[ledger["entity_id"].eq(str(lineage_id))]
        if aliases.empty:
            aliases = ledger.loc[ledger["symbol"].isin(evidence["symbol"])]
        if aliases.empty:
            continue

        # Multiple symbols for one entity can appear in an archive seam. Equal
        # effective intervals must not disagree, because that would make an
        # edge extension arbitrary.
        conflicts = evidence.groupby(["effective_from", "effective_to"], dropna=False)[
            "sector"
        ].nunique()
        if conflicts.gt(1).any():
            raise ValueError(f"official sector conflict within entity {lineage_id}")
        evidence = evidence.drop_duplicates(["effective_from", "effective_to"], keep="last")

        for alias in aliases.itertuples(index=False):
            alias_start = pd.Timestamp(alias.first_date)
            alias_end = pd.Timestamp(alias.last_date)
            first = evidence.iloc[0]
            pre_end = min(alias_end, pd.Timestamp(first.effective_from) - one_day)
            if alias_start <= pre_end:
                rows.append(
                    {
                        "symbol": alias.symbol,
                        "entity_id": alias.entity_id,
                        "sector": first.sector,
                        "effective_from": alias_start,
                        "effective_to": pre_end,
                        "observation_date": first.observation_date,
                        "publication_date": first.publication_date,
                        "source_kind": "nifty_indices_observed_sector_extension",
                        "quality_status": "official_observed_future_backfill",
                        "precedence": OFFICIAL_FUTURE_PRECEDENCE,
                        "is_causal": False,
                        "source_ref": first.source_ref,
                        "provenance_sha256": first.provenance_sha256,
                    }
                )

            previous = None
            for current in evidence.itertuples(index=False):
                if previous is not None:
                    gap_start = max(alias_start, pd.Timestamp(previous.effective_to) + one_day)
                    gap_end = min(alias_end, pd.Timestamp(current.effective_from) - one_day)
                    if gap_start <= gap_end:
                        rows.append(
                            {
                                "symbol": alias.symbol,
                                "entity_id": alias.entity_id,
                                "sector": previous.sector,
                                "effective_from": gap_start,
                                "effective_to": gap_end,
                                "observation_date": previous.observation_date,
                                "publication_date": previous.publication_date,
                                "source_kind": "nifty_indices_observed_sector_extension",
                                "quality_status": "official_observed_stale_forward",
                                "precedence": OFFICIAL_STALE_PRECEDENCE,
                                "is_causal": False,
                                "source_ref": previous.source_ref,
                                "provenance_sha256": previous.provenance_sha256,
                            }
                        )
                previous = current

            if previous is not None:
                post_start = max(alias_start, pd.Timestamp(previous.effective_to) + one_day)
                if post_start <= alias_end:
                    rows.append(
                        {
                            "symbol": alias.symbol,
                            "entity_id": alias.entity_id,
                            "sector": previous.sector,
                            "effective_from": post_start,
                            "effective_to": pd.NaT if alias_end == panel_end else alias_end,
                            "observation_date": previous.observation_date,
                            "publication_date": previous.publication_date,
                            "source_kind": "nifty_indices_observed_sector_extension",
                            "quality_status": "official_observed_stale_forward",
                            "precedence": OFFICIAL_STALE_PRECEDENCE,
                            "is_causal": False,
                            "source_ref": previous.source_ref,
                            "provenance_sha256": previous.provenance_sha256,
                        }
                    )
    return pd.DataFrame(rows)


def build_intervals(compact: pd.DataFrame, compact_sha256: str) -> pd.DataFrame:
    entities = pd.read_csv(ENTITIES)
    fallback = _fallback_intervals(compact, entities)
    fallback["provenance_sha256"] = compact_sha256
    official_observed_fallback = _official_observed_fallback_intervals(entities)
    official = _official_intervals(OFFICIAL)
    columns = [
        "symbol", "entity_id", "sector", "effective_from", "effective_to",
        "observation_date", "publication_date", "source_kind", "quality_status",
        "precedence", "is_causal", "source_ref", "provenance_sha256",
    ]
    combined = pd.concat(
        [fallback[columns], official_observed_fallback[columns], official[columns]],
        ignore_index=True,
    )
    combined["symbol"] = _normalise_symbol(combined["symbol"])
    combined["sector"] = combined["sector"].astype(str).str.strip()
    for column in ("effective_from", "effective_to", "observation_date", "publication_date"):
        combined[column] = pd.to_datetime(combined[column], errors="coerce").dt.normalize()
    if combined[
        ["symbol", "sector", "effective_from", "observation_date", "publication_date"]
    ].isna().any().any():
        raise ValueError("combined sector asset has missing required values")
    if (combined["effective_to"].notna() & (combined["effective_to"] < combined["effective_from"])).any():
        raise ValueError("combined sector asset has inverted intervals")
    if not combined["provenance_sha256"].astype(str).str.fullmatch(r"[0-9a-f]{64}").all():
        raise ValueError("combined sector asset has malformed provenance hashes")
    combined = combined.drop_duplicates(
        ["symbol", "entity_id", "sector", "effective_from", "effective_to", "quality_status"]
    )
    return combined.sort_values(
        ["symbol", "effective_from", "precedence"], ascending=[True, True, False]
    ).reset_index(drop=True)


def _source_entry(path: Path, *, role: str) -> dict[str, object]:
    entry: dict[str, object] = {
        "role": role,
        "name": path.name,
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
    }
    try:
        entry["repo_path"] = path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        # External paths are evidence locators only; runtime never reads them.
        entry["external_source"] = path.resolve().as_posix()
    return entry


def build_manifest(
    desktop: Path,
    desktop_csv: Path | None,
    compact: pd.DataFrame,
    intervals: pd.DataFrame,
    *,
    compact_path: Path = COMPACT_SOURCE,
    intervals_path: Path = INTERVALS,
) -> dict[str, object]:
    sources = [_source_entry(desktop, role="authoritative_desktop_mapping")]
    if desktop_csv is not None and desktop_csv.is_file():
        sources.append(_source_entry(desktop_csv, role="human_readable_companion"))
    for name in ("README.md", "02_sectors.py", "sectors.parquet", "sectors_final.parquet"):
        path = OG_CLAUDE / name
        if path.is_file():
            sources.append(_source_entry(path, role="inspected_superseded_og_claude"))
    sources.extend(
        [
            _source_entry(OFFICIAL, role="official_pit_precedence_source"),
            _source_entry(ENTITIES, role="historical_symbol_interval_linkage"),
        ]
    )
    return {
        "contract": "sector-classification-import",
        "version": 1,
        "source_snapshot": {
            "rows": len(compact),
            "usable_rows": int(compact["industry_usable"].sum()),
            "industries": int(compact.loc[compact["industry_usable"], "industry"].nunique()),
            "observed_from": compact["observed_at"].min().date().isoformat(),
            "observed_to": compact["observed_at"].max().date().isoformat(),
        },
        "resolution_policy": {
            "highest_precedence_wins": True,
            "official_pit_precedence": 100,
            "official_observed_stale_forward_precedence": OFFICIAL_STALE_PRECEDENCE,
            "official_observed_future_backfill_precedence": OFFICIAL_FUTURE_PRECEDENCE,
            "static_entity_fallback_precedence": 10,
            "static_symbol_fallback_precedence": 5,
            "static_unlinked_fallback_precedence": 1,
            "warning": "Outside exact official intervals, observed official labels and Desktop industries are explicitly noncausal/stale fallbacks; dates and historical industry changes are unsynchronised.",
        },
        "sources": sources,
        "compact_source": _source_entry(compact_path, role="vendored_compact_source"),
        "asset": {
            **_source_entry(intervals_path, role="runtime_hybrid_intervals"),
            "rows": len(intervals),
            "official_rows": int(intervals["quality_status"].eq("official_pit").sum()),
            "official_observed_fallback_rows": int(
                intervals["quality_status"].str.startswith("official_observed_").sum()
            ),
            "desktop_fallback_rows": int(
                intervals["quality_status"].str.startswith("static_unsynced").sum()
            ),
            "fallback_rows": int(intervals["quality_status"].ne("official_pit").sum()),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--desktop-mapping", type=Path, default=DEFAULT_DESKTOP)
    parser.add_argument("--desktop-csv", type=Path, default=DEFAULT_DESKTOP_CSV)
    parser.add_argument(
        "--stage-dir",
        type=Path,
        help="write a reviewable candidate bundle here without changing data/db",
    )
    args = parser.parse_args()
    desktop = args.desktop_mapping.expanduser().resolve()
    if not desktop.is_file():
        raise FileNotFoundError(f"Desktop sector mapping not found: {desktop}")
    stage = args.stage_dir.expanduser().resolve() if args.stage_dir else None
    compact_target = (stage / COMPACT_SOURCE.name) if stage else COMPACT_SOURCE
    intervals_target = (stage / INTERVALS.name) if stage else INTERVALS
    manifest_target = (stage / MANIFEST.name) if stage else MANIFEST
    if stage:
        stage.mkdir(parents=True, exist_ok=True)
    with refresh_lock(LOCK):
        compact = import_desktop_snapshot(desktop)
        atomic_parquet(compact, compact_target, index=False)
        compact_hash = sha256_file(compact_target)
        intervals = build_intervals(compact, compact_hash)
        atomic_parquet(intervals, intervals_target, index=False)
        manifest = build_manifest(
            desktop,
            args.desktop_csv,
            compact,
            intervals,
            compact_path=compact_target,
            intervals_path=intervals_target,
        )
        atomic_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", manifest_target)
        # The reference copies preserve imported source evidence. Runtime reads
        # only the canonical DB copies, which are snapshotted into the same data
        # generation as prices, entities and the official sector intervals.
        if stage is None:
            atomic_parquet(intervals, CANONICAL_INTERVALS, index=False)
            atomic_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n", CANONICAL_MANIFEST
            )
    print(
        f"wrote {len(compact):,} compact rows and {len(intervals):,} intervals; "
        f"{manifest['asset']['official_rows']:,} official, "
        f"{manifest['asset']['official_observed_fallback_rows']:,} observed-edge fallback, "
        f"{manifest['asset']['desktop_fallback_rows']:,} Desktop fallback"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
