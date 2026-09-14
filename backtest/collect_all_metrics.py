#!/usr/bin/env python3
"""Machine-read every metric on disk into one file, for the master table.

    python3 collect_all_metrics.py --out ../results/all_metrics.json

`results/record/MASTER_TABLE_ALL_STRATEGIES.md` claims that every number in it was read
from an artefact rather than copied from a report. This is the script that makes
that claim checkable: it walks every run directory under ``outputs/``, every
nested sub-run, the two ML study output folders and the benchmark price series,
and writes one flat record per curve with the path it came from.

Three shapes of summary exist in this repo and all three are handled:

    flat        ``{"cagr_pct": ..., "sharpe": ...}``            most runs
    nested      ``{"<variant>": {"blind": {"cagr_pct": ...}}}``  wf_leap_voltarget
    sub-run     ``outputs/<run>/<variant>/summary.json``         wf_leap_fastrev

Aggregate study summaries which do not describe one curve are inventoried separately;
they are not emitted as fake run records with missing metrics.

Benchmarks are not summaries at all — they are price CSVs — so they are scored
here with the same ``engine.performance_metrics`` every run used, over the
leaderboard's own blind window, rather than quoted from a report. A benchmark
whose series starts after the window opens is recorded with its true first date
so the master table can flag it as a short, flattered row.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Iterable, Mapping

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import performance_metrics  # noqa: E402
from artifact_contract import (  # noqa: E402
    ARTIFACT_CONTRACT_VERSION,
    CONTRACT_NAME,
    infer_run_type,
    validate_run_dir,
)

REPO: Final[Path] = Path(__file__).resolve().parent.parent
OUTPUTS: Final[Path] = Path(__file__).resolve().parent / "outputs"

# These four study-local artifacts are independent evidence records, not mirrors
# of the canonical ``wf_*`` publications.  They moved under ``studies/`` in the
# 2026-08-03 repository reorganisation; keeping the paths explicit prevents a
# future tree move from silently leaving nonexistent provenance in the dump.
STUDY_OUTPUTS: Final[tuple[Path, ...]] = (
    Path(__file__).resolve().parent / "studies" / "ml_ranker_v2" / "outputs",
    Path(__file__).resolve().parent / "studies" / "dmn_stock" / "outputs",
    Path(__file__).resolve().parent / "studies" / "ml_ranker" / "outputs",
    Path(__file__).resolve().parent / "studies" / "ml_allocator" / "outputs",
)

BLIND_START: Final[pd.Timestamp] = pd.Timestamp("2017-01-02")
BLIND_END: Final[pd.Timestamp] = pd.Timestamp("2026-07-24")

# How far a summary's own CAGR may sit from a 365.25-day recompute of its curve
# before this module overrides it. 0.05 pp is well inside float noise and well
# below the 0.31-0.45 pp gap a 252-day convention produces.
CAGR_TOLERANCE_PP: Final[float] = 0.05
MAX_DRAWDOWN_TOLERANCE_PP: Final[float] = 0.05
SHARPE_TOLERANCE: Final[float] = 0.005

BENCHMARKS: Final[dict[str, str]] = {
    "NIFTY50": "data/indices/NIFTY50.csv",
    "NIFTY500": "data/indices/NIFTY500.csv",
    "NIFTY_MIDCAP150": "data/indices/NIFTY_MIDCAP150.csv",
    "NIFTY_SMALLCAP250": "data/indices/NIFTY_SMALLCAP250.csv",
    "NIFTY500_TRI": "data/pit/pit_nifty500_package/benchmarks/NIFTY500_TRI.csv",
    "NIFTY500_MOM50_TRI": "data/pit/pit_nifty500_package/benchmarks/NIFTY500_MOM50_TRI.csv",
    "GOLDBEES": "data/overlays/GOLDBEES.csv",
    "SILVERBEES": "data/overlays/SILVERBEES.csv",
    "LTGILTBEES": "data/overlays/LTGILTBEES.csv",
    "GILT5YBEES": "data/overlays/GILT5YBEES.csv",
}

METRIC_KEYS: Final[tuple[str, ...]] = (
    "cagr_pct", "sharpe", "max_drawdown_pct", "calmar", "sortino",
    "ann_vol_pct", "n_trades", "win_rate_pct", "profit_factor", "exposure_avg",
)

# Warnings produced for implicit-v1 artifacts are normally compatibility notes.
# These three are different: they mean the evidence needed to score the run is
# absent or malformed.  The collector must not turn such a directory into a
# leaderboard row merely because the artifact predates contract v2.
FATAL_CONTRACT_CODES: Final[frozenset[str]] = frozenset(
    {"missing_artifact", "missing_columns", "missing_summary_keys", "unreadable_csv"}
)
PRIVATE_PART_MARKERS: Final[tuple[str, ...]] = (
    ".staging-", ".tmp-", ".partial-", ".incomplete-",
)
NON_PUBLISHABLE_PART_PREFIXES: Final[tuple[str, ...]] = (
    "invalidated", "quarantine", "quarantined", "superseded",
)
POSTURE_KEYS: Final[tuple[str, ...]] = (
    "research_label",
    "research_posture",
    "selection_posture",
    "data_posture",
    "diagnostic_only",
    "holdout_status",
)
GENERATION_KEYS: Final[tuple[str, ...]] = (
    "canonical_run_id", "generation_id", "is_canonical_generation", "generated_at",
)
FINALIZED_STATUS: Final[str] = "finalized_v2"
LEGACY_STATUS: Final[str] = "legacy_unfinalized"
CANONICAL_PRICE_SOURCE: Final[Path] = REPO / "data" / "db" / "all_market_adjusted.parquet"
CANONICAL_INDEX_SOURCE: Final[Path] = REPO / "data" / "db" / "indices.parquet"
CURRENT_DATA_GENERATION: Final[Path] = REPO / "data" / "db" / "current_generation.json"
DATA_GENERATIONS: Final[Path] = REPO / "data" / "db" / "generations"


def _pick(source: dict[str, Any]) -> dict[str, Any]:
    return {k: source.get(k) for k in METRIC_KEYS if source.get(k) is not None}


def _canonical_max_drawdown(source: dict[str, Any]) -> tuple[float | None, dict[str, Any]]:
    """Return canonical non-positive MaxDD plus provenance for a legacy sign flip."""
    value = source.get("max_drawdown_pct")
    if value is None:
        return None, {}
    numeric = float(value)
    if numeric <= 0.0:
        return numeric, {"max_drawdown_convention": "non-positive (as published)"}
    return -numeric, {
        "max_drawdown_pct_as_published": numeric,
        "max_drawdown_convention": "normalised to non-positive",
    }


def _publication_status(path: Path, source: Mapping[str, Any]) -> str:
    """Return finalized-v2 only when a verified manifest is actually present."""
    try:
        version = int(source.get("artifact_contract_version", 1))
    except (TypeError, ValueError):
        version = 1
    if version < ARTIFACT_CONTRACT_VERSION or not (path.parent / "artifact_manifest.json").is_file():
        return LEGACY_STATUS
    report = validate_run_dir(path.parent, compatibility="strict")
    return FINALIZED_STATUS if report.ok else "invalid_v2"


@lru_cache(maxsize=8)
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _current_data_attestation(
    run_dir: Path, summary: Mapping[str, Any] | None = None,
) -> tuple[bool, str]:
    """Require one internally consistent attestation to the current data generation."""
    try:
        config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"cannot read data provenance from config.json: {exc}"
    if not isinstance(config, dict):
        return False, "config.json is not an object"
    if summary is None:
        try:
            summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return False, f"cannot read data generation from summary.json: {exc}"
    if not isinstance(summary, Mapping):
        return False, "summary.json is not an object"
    try:
        current = json.loads(CURRENT_DATA_GENERATION.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"cannot read current data generation pointer: {exc}"
    if not isinstance(current, dict):
        return False, "current data generation pointer is not an object"
    generation_id = str(current.get("generation_id") or "")
    manifest_sha = str(current.get("manifest_sha256") or "")
    if not generation_id or len(manifest_sha) != 64:
        return False, "current data generation pointer is incomplete"
    generation_manifest = DATA_GENERATIONS / generation_id / "manifest.json"
    if not generation_manifest.is_file() or _sha256(generation_manifest) != manifest_sha:
        return False, "current data generation manifest does not match its pointer"

    declarations: list[tuple[str, Mapping[str, Any]]] = []
    candidates: list[tuple[str, Mapping[str, Any]]] = [
        ("summary", summary), ("config", config),
    ]
    for owner, source in (("summary.coverage", summary.get("coverage")),
                          ("config.coverage", config.get("coverage"))):
        if isinstance(source, Mapping):
            candidates.append((owner, source))
    generation_fields = (
        "data_generation_id", "data_manifest_sha256", "data_generation_legacy",
    )
    for owner, source in candidates:
        present = [key for key in generation_fields if key in source]
        if not present:
            continue
        if len(present) != len(generation_fields):
            return False, f"{owner} has a partial data generation declaration"
        declarations.append((owner, source))
    if not declarations:
        return False, "finalized direct-data run has no data generation declaration"
    for owner, source in declarations:
        declared_generation = str(source.get("data_generation_id") or "")
        declared_manifest = str(source.get("data_manifest_sha256") or "")
        if declared_generation != generation_id or declared_manifest != manifest_sha:
            return False, (
                f"{owner} data generation is stale or mixed: "
                f"{declared_generation or '<missing>'}/{declared_manifest or '<missing>'} "
                f"!= {generation_id}/{manifest_sha}"
            )
        if source.get("data_generation_legacy") is True:
            return False, f"{owner} declares a legacy data generation"

    provenance = config.get("provenance")
    data = provenance.get("data") if isinstance(provenance, dict) else None
    inputs = data.get("inputs") if isinstance(data, dict) else None
    if not isinstance(inputs, dict):
        return False, "finalized run has no content-addressed data provenance"
    attestations = []
    for record in inputs.values():
        if not isinstance(record, dict):
            continue
        source_path = Path(str(record.get("path") or ""))
        if source_path.name == CANONICAL_PRICE_SOURCE.name:
            attestations.append(str(record.get("sha256") or ""))
    if len(attestations) != 1:
        return False, "finalized run must attest exactly one canonical adjusted price source"
    current_price_sha = _sha256(CANONICAL_PRICE_SOURCE)
    if attestations[0] != current_price_sha:
        return False, f"stale canonical data hash: run={attestations[0]} current={current_price_sha}"
    return True, ""


def _combine_component_attestation(run_dir: Path) -> tuple[bool, str]:
    """Require every combine edge to carry immutable source and manifest hashes."""
    config = _read_json_file(run_dir / "config.json")
    components = config.get("components") if isinstance(config, dict) else None
    if not isinstance(components, list) or not components:
        return False, "combine run has no component DAG"
    for index, component in enumerate(components):
        if not isinstance(component, Mapping):
            return False, f"combine component {index} is malformed"
        source_sha = str(component.get("source_artifact_sha256") or "")
        source_id = str(component.get("source_artifact_id") or "")
        if not source_id:
            return False, f"combine component {index} lacks source_artifact_id"
        if len(source_sha) != 64:
            return False, f"combine component {index} lacks source_artifact_sha256"
        posture = component.get("source_posture")
        if posture == "strict-v2":
            manifest_sha = str(component.get("source_manifest_sha256") or "")
            if len(manifest_sha) != 64:
                return False, f"combine component {index} lacks source_manifest_sha256"
        elif posture == "canonical-data-contract":
            if not source_id.startswith("index:") or not source_id.endswith(
                f"@{CANONICAL_INDEX_SOURCE.name}"
            ):
                return False, f"combine component {index} has invalid canonical index identifier"
            current_sha = _sha256(CANONICAL_INDEX_SOURCE)
            if source_sha != current_sha:
                return False, f"combine component {index} has stale canonical index hash"
        else:
            return False, f"combine component {index} has non-publishable source posture {posture!r}"
    return True, ""


def _posture(source: Mapping[str, Any], status: str) -> dict[str, Any]:
    """Preserve research posture verbatim and add a non-ambiguous quote gate."""
    preserved = {key: source[key] for key in POSTURE_KEYS if key in source}
    explicit = any(source.get(key) not in (None, "", {}) for key in POSTURE_KEYS)
    claim_text = " ".join(str(source.get(key, "")) for key in POSTURE_KEYS).lower()
    diagnostic = bool(source.get("diagnostic_only")) or any(
        marker in claim_text
        for marker in (
            "diagnostic",
            "noncausal",
            "non-causal",
            "fixed_hindsight",
            "fixed-research-selected-comparator",
            "fixed research-selected comparator",
            "hindsight comparator",
        )
    )
    quote_eligible = status == FINALIZED_STATUS and explicit and not diagnostic
    stale_claim = status != FINALIZED_STATUS and any(
        word in claim_text for word in ("blind", "untouched", "holdout")
    )
    return {
        **preserved,
        "publication_status": status,
        "research_posture_explicit": explicit,
        "quote_eligible": quote_eligible,
        "stale_research_claim_suppressed": stale_claim,
    }


def _equity_evidence_id(path: Path, source: Mapping[str, Any]) -> str | None:
    """Stable identity for byte-identical reruns published under different tags."""
    manifest = _read_json_file(path.parent / "artifact_manifest.json")
    entries = manifest.get("artifacts") if isinstance(manifest, dict) else None
    if not isinstance(entries, list):
        return None
    curve_sha = next(
        (
            str(row.get("sha256"))
            for row in entries
            if isinstance(row, Mapping) and row.get("path") == "equity_curve.csv"
        ),
        "",
    )
    if len(curve_sha) != 64:
        return None
    identity = {
        "strategy": source.get("strategy"), "mode": source.get("mode"),
        "universe": source.get("universe"), "start": source.get("start"),
        "end": source.get("end"), "curve_sha256": curve_sha,
    }
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _record(name: str, path: Path, source: dict[str, Any], **extra: Any) -> dict[str, Any]:
    maxdd, maxdd_meta = _canonical_max_drawdown(source)
    metrics = _pick(source)
    if maxdd is not None:
        metrics["max_drawdown_pct"] = maxdd
    run_type = infer_run_type(path.parent, source)
    status = _publication_status(path, source)
    evidence_id = _equity_evidence_id(path, source) if status == FINALIZED_STATUS else None
    return {
        "name": name,
        "path": str(path.relative_to(REPO)),
        "artifact_contract_version": int(source.get("artifact_contract_version", 1)),
        "run_type": run_type,
        "start": source.get("start"),
        "end": source.get("end"),
        "universe": source.get("universe"),
        "strategy": source.get("strategy"),
        "select_by": source.get("select_by"),
        "n_folds": source.get("n_folds"),
        "cost_model": source.get("cost_model"),
        "slippage_bps": source.get("slippage_bps"),
        **{key: source[key] for key in GENERATION_KEYS if key in source},
        **({"canonical_evidence_id": evidence_id} if evidence_id else {}),
        **_posture(source, status),
        **metrics,
        **maxdd_meta,
        **extra,
    }


def _calendar_cagr(run_dir: Path) -> dict[str, float] | None:
    """Re-score a run's own equity curve on the 365.25-day convention.

    Not every study annualises the same way. The three `ml_allocator`-family runs
    divide by 252 trading days where `engine.performance_metrics` divides by
    365.25 calendar days, which inflates their CAGR by 0.3-0.45 points. That is
    small, but it is enough to reorder rows against strategies measured the other
    way, and a master table that sorts by CAGR cannot carry two definitions of
    the y-axis. So the curve — not the summary field — is the authority here.

    Returns ``None`` when there is no curve to re-score, in which case the
    summary's own figure stands and is flagged as unnormalised.
    """
    curve = run_dir / "equity_curve.csv"
    if not curve.exists():
        return None
    try:
        frame = pd.read_csv(curve)
        date_col = next(c for c in frame.columns if "date" in c.lower())
        value_col = next(c for c in frame.columns if c != date_col)
        series = pd.Series(
            pd.to_numeric(frame[value_col], errors="coerce").to_numpy(),
            index=pd.to_datetime(frame[date_col]),
        ).dropna()
        if len(series) < 3:
            return None
        metrics = performance_metrics(series)
    except (ValueError, KeyError, StopIteration, pd.errors.ParserError):
        return None
    return {k: float(metrics[k]) for k in ("cagr_pct", "sharpe", "max_drawdown_pct")}


def read_summary(path: Path) -> list[dict[str, Any]]:
    """One summary.json -> one record per curve it describes."""
    try:
        payload = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        return [{"name": path.parent.name, "path": str(path.relative_to(REPO)),
                 "error": f"unreadable json: {exc}"}]
    run = path.parent.name
    if "cagr_pct" in payload:
        record = _record(run, path, payload)
        recomputed = _calendar_cagr(path.parent)
        if recomputed is not None:
            gap = abs(float(payload["cagr_pct"]) - recomputed["cagr_pct"])
            if gap > CAGR_TOLERANCE_PP:
                record["cagr_pct_as_published"] = float(payload["cagr_pct"])
                record["cagr_pct"] = round(recomputed["cagr_pct"], 4)
                record["cagr_convention"] = "normalised to 365.25-day years"
                record["cagr_normalisation_pp"] = round(gap, 4)
            else:
                record["cagr_convention"] = "365.25-day years (as published)"
        return [record]

    # nested: one dict per variant, metrics either flat or under "blind"
    records: list[dict[str, Any]] = []
    for key, value in payload.items():
        if not isinstance(value, dict):
            continue
        inner = value.get("blind") if isinstance(value.get("blind"), dict) else value
        if not isinstance(inner, dict) or "cagr_pct" not in inner:
            continue
        merged = {**{k: v for k, v in value.items() if not isinstance(v, dict)}, **inner}
        merged.setdefault("start", payload.get("start"))
        merged.setdefault("end", payload.get("end"))
        records.append(
            _record(f"{run}::{key}", path, merged,
                    variant=key)
        )
    if not records:
        records.append({"name": run, "path": str(path.relative_to(REPO)),
                        "error": "no cagr_pct found at any level"})
    return records


def _aggregate_inventory_record(path: Path, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Describe a multi-result study without pretending it is one NAV run."""
    metric_variants = sorted(
        key
        for key, value in payload.items()
        if isinstance(value, Mapping)
        and (
            "cagr_pct" in value
            or (isinstance(value.get("blind"), Mapping) and "cagr_pct" in value["blind"])
        )
    )
    return {
        "name": path.parent.name,
        "path": str(path.relative_to(REPO)),
        "artifact_contract_version": int(payload.get("artifact_contract_version", 1)),
        "run_type": "study_aggregate",
        "top_level_keys": sorted(payload),
        "metric_variants": metric_variants,
    }


def is_private_artifact_path(path: Path, *, root: Path | None = None) -> bool:
    """True for staging, hidden and interrupted-publication paths."""
    try:
        parts = path.resolve().relative_to((root or REPO).resolve()).parts
    except ValueError:
        parts = path.parts
    for part in parts:
        if part.startswith("."):
            return True
        lowered = part.lower()
        if lowered in {"staging", "tmp", "partial", "incomplete"}:
            return True
        if lowered.startswith(NON_PUBLISHABLE_PART_PREFIXES):
            return True
        if any(marker in lowered for marker in PRIVATE_PART_MARKERS):
            return True
    return False


def summary_sources(
    outputs: Path = OUTPUTS,
    study_outputs: Iterable[Path] = STUDY_OUTPUTS,
) -> list[Path]:
    """Every non-private summary source, de-duplicated by resolved path."""
    candidates = list(outputs.rglob("summary.json")) if outputs.exists() else []
    for study_root in study_outputs:
        if study_root.exists():
            candidates.extend(study_root.rglob("summary.json"))
    return sorted(
        {
            path.resolve()
            for path in candidates
            if not is_private_artifact_path(path, root=REPO)
        }
    )


def _metric_payload_is_complete(payload: Mapping[str, Any]) -> tuple[bool, str]:
    """Require finite headline metrics; JSON null/NaN is never a result."""
    missing: list[str] = []
    for key in ("cagr_pct", "sharpe", "max_drawdown_pct"):
        try:
            if not math.isfinite(float(payload.get(key))):
                missing.append(key)
        except (TypeError, ValueError):
            missing.append(key)
    if missing:
        return False, f"missing or non-finite headline metrics: {', '.join(missing)}"
    return True, ""


def validate_metric_source(path: Path) -> tuple[bool, str, str]:
    """Fail closed on private, invalid or incomplete metric artifacts.

    Returns ``(accepted, reason, publication_status)``.  Complete legacy runs
    remain inventory-readable, but are never promoted to the finalized ``runs``
    collection used by reports and leaderboards.
    """
    if is_private_artifact_path(path, root=REPO):
        return False, "private/staging artifact", "private"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, f"unreadable summary: {exc}", "invalid"
    if not isinstance(payload, dict):
        return False, "summary is not a JSON object", "invalid"
    report = validate_run_dir(path.parent, compatibility="legacy")
    fatal = [
        issue for issue in report.issues
        if issue.level == "error" or issue.code in FATAL_CONTRACT_CODES
    ]
    if fatal:
        detail = "; ".join(f"{issue.code}: {issue.message}" for issue in fatal)
        return False, detail, "invalid"
    complete, reason = _metric_payload_is_complete(payload)
    if not complete:
        return False, reason, "invalid"
    status = _publication_status(path, payload)
    if status == "invalid_v2":
        strict = validate_run_dir(path.parent, compatibility="strict")
        detail = "; ".join(f"{issue.code}: {issue.message}" for issue in strict.errors)
        return False, detail or "v2 manifest validation failed", status
    if status == FINALIZED_STATUS:
        run_type = infer_run_type(path.parent, payload)
        # Engine and walk-forward runs consume the canonical market generation
        # directly. Combine runs consume already-finalized component artifacts
        # and canonical index assets instead, so a direct adjusted-price seal is
        # neither present nor the right provenance test for that run type.
        if run_type in {"engine", "walkforward"}:
            current, reason = _current_data_attestation(path.parent, payload)
            if not current:
                return False, reason, "stale_or_unattested_v2"
        elif run_type == "combine":
            attested, reason = _combine_component_attestation(path.parent)
            if not attested:
                return False, reason, "unattested_component_dag_v2"
        recomputed = _calendar_cagr(path.parent)
        if recomputed is None:
            return False, "finalized run equity curve cannot be scored", "invalid_v2"
        tolerances = {
            "cagr_pct": CAGR_TOLERANCE_PP,
            "sharpe": SHARPE_TOLERANCE,
            "max_drawdown_pct": MAX_DRAWDOWN_TOLERANCE_PP,
        }
        for key, tolerance in tolerances.items():
            published = float(payload[key])
            actual = recomputed[key]
            if not math.isfinite(actual) or abs(published - actual) > tolerance:
                return False, (
                    f"summary/curve metric mismatch for {key}: "
                    f"published={published:.8g}, curve={actual:.8g}, tolerance={tolerance:g}"
                ), "invalid_v2"
    return True, "", status


def validate_quotable_metric_source(path: Path) -> tuple[bool, str, str]:
    """Require a valid finalized result whose declared posture permits quotation."""
    accepted, reason, status = validate_metric_source(path)
    if not accepted or status != FINALIZED_STATUS:
        return accepted, reason, status
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:  # pragma: no cover - validated above
        return False, f"unreadable summary: {exc}", "invalid"
    posture = _posture(payload, status)
    if not posture["quote_eligible"]:
        return False, "research posture is inventory-only, not quote-eligible", status
    return True, "", status


def score_benchmark(name: str, csv: Path) -> dict[str, Any]:
    frame = pd.read_csv(csv)
    date_col = "date" if "date" in frame.columns else frame.columns[0]
    frame[date_col] = pd.to_datetime(frame[date_col])
    frame = frame.set_index(date_col).sort_index()
    duplicate_sessions = int(frame.index.duplicated(keep="last").sum())
    # Benchmark source files occasionally contain a corrected row later in the
    # same file. A daily NAV must have one observation per session; retain the
    # last published row deterministically and disclose the normalisation.
    if duplicate_sessions:
        frame = frame.loc[~frame.index.duplicated(keep="last")]
    close_col = "close" if "close" in frame.columns else frame.columns[-1]
    series = pd.to_numeric(frame[close_col], errors="coerce").dropna()
    first_available = series.index[0]
    window = series.loc[BLIND_START:BLIND_END]
    if len(window) < 2:
        return {"name": name, "path": str(csv.relative_to(REPO)),
                "error": "fewer than two sessions inside the blind window"}
    metrics = performance_metrics(window)
    starts_late = first_available > BLIND_START
    return {
        "name": name,
        "path": str(csv.relative_to(REPO)),
        "kind": "benchmark",
        "start": str(window.index[0].date()),
        "end": str(window.index[-1].date()),
        "first_available": str(first_available.date()),
        "starts_after_window_opens": bool(starts_late),
        "duplicate_sessions_dropped": duplicate_sessions,
        "n_sessions": int(len(window)),
        "cagr_pct": round(float(metrics["cagr_pct"]), 4),
        "sharpe": round(float(metrics["sharpe"]), 4),
        "max_drawdown_pct": round(float(metrics["max_drawdown_pct"]), 4),
        "calmar": round(float(metrics["calmar"]), 4),
    }


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    """Publish a complete collector generation or leave the prior file intact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}")
    try:
        temporary.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def select_canonical_generations(
    records: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep exactly one finalized generation per declared canonical run id.

    A producer may retain old generations for audit. If more than one shares a
    ``canonical_run_id``, exactly one must carry ``is_canonical_generation=true``;
    otherwise every ambiguous generation fails closed.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        identity = str(
            record.get("canonical_run_id")
            or record.get("canonical_evidence_id")
            or record["name"]
        )
        groups.setdefault(identity, []).append(record)
    selected: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for identity, candidates in groups.items():
        if len(candidates) == 1:
            selected.extend(candidates)
            continue
        # Exact evidence reruns may differ only in output tag/path. Their curve
        # bytes and semantic window are identical, so keep one deterministic
        # representative instead of requiring a producer-side canonical marker.
        if all(item.get("canonical_evidence_id") == identity for item in candidates):
            ordered = sorted(candidates, key=lambda item: str(item["path"]))
            selected.append(ordered[0])
            excluded.extend(
                {
                    "name": item["name"], "path": item["path"],
                    "reason": f"exact duplicate evidence for {identity}",
                    "publication_status": FINALIZED_STATUS,
                }
                for item in ordered[1:]
            )
            continue
        canonical = [item for item in candidates if item.get("is_canonical_generation") is True]
        if len(canonical) == 1:
            selected.extend(canonical)
            excluded.extend(
                {
                    "name": item["name"],
                    "path": item["path"],
                    "reason": f"superseded finalized generation for {identity}",
                    "publication_status": FINALIZED_STATUS,
                }
                for item in candidates
                if item is not canonical[0]
            )
            continue
        excluded.extend(
            {
                "name": item["name"],
                "path": item["path"],
                "reason": f"ambiguous finalized generations for {identity}; exactly one canonical marker required",
                "publication_status": "ambiguous_v2",
            }
            for item in candidates
        )
    return selected, excluded


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO / "results" / "all_metrics.json")
    parser.add_argument(
        "--include-legacy",
        action="store_true",
        help="inventory complete legacy-v1 metrics under legacy_runs (never mix them into runs)",
    )
    args = parser.parse_args()

    runs: list[dict[str, Any]] = []
    legacy_runs: list[dict[str, Any]] = []
    aggregates: list[dict[str, Any]] = []
    excluded_sources: list[dict[str, Any]] = []
    validation_reports = []
    sources = summary_sources()
    for summary in sources:
        payload = _read_json_file(summary)
        if payload is not None and infer_run_type(summary.parent, payload) == "study_aggregate":
            aggregates.append(_aggregate_inventory_record(summary, payload))
            continue
        records = read_summary(summary)
        if len(records) == 1 and records[0].get("error") == "no cagr_pct found at any level":
            if payload is None:
                excluded_sources.append(
                    {"path": str(summary.relative_to(REPO)), "reason": "unreadable aggregate"}
                )
                continue
            aggregates.append(_aggregate_inventory_record(summary, payload))
            continue
        accepted, reason, status = validate_metric_source(summary)
        report = validate_run_dir(summary.parent, compatibility="legacy")
        validation_reports.append(report)
        if not accepted:
            excluded_sources.append(
                {
                    "name": summary.parent.name,
                    "path": str(summary.relative_to(REPO)),
                    "reason": reason,
                    "publication_status": status,
                }
            )
            continue
        for record in records:
            if "error" in record:
                excluded_sources.append(record)
            elif status == FINALIZED_STATUS:
                runs.append(record)
            elif args.include_legacy:
                legacy_runs.append(record)
            else:
                excluded_sources.append(
                    {
                        "name": record["name"],
                        "path": record["path"],
                        "reason": "complete legacy artifact omitted; pass --include-legacy to inventory it",
                        "publication_status": status,
                    }
                )

    benchmarks = [
        score_benchmark(name, REPO / rel)
        for name, rel in BENCHMARKS.items()
        if (REPO / rel).exists()
    ]
    runs, generation_exclusions = select_canonical_generations(runs)
    excluded_sources.extend(generation_exclusions)

    payload = {
        "artifact_contract": {
            "name": CONTRACT_NAME,
            "current_version": ARTIFACT_CONTRACT_VERSION,
            "legacy_policy": "implicit v1 artifacts are readable with compatibility warnings; v2 is strict",
        },
        "generated_from": "backtest/collect_all_metrics.py",
        "blind_window": {"start": str(BLIND_START.date()), "end": str(BLIND_END.date())},
        "note": "run metrics are read from summary.json on disk; aggregate study summaries "
                "are inventoried separately; only manifest-verified v2 runs enter runs; "
                "legacy metrics, when requested, stay isolated under legacy_runs; "
                "benchmarks are scored here with engine.performance_metrics over the historical comparison window",
        "n_source_summary_files": len(sources),
        "n_run_records": len(runs),
        "n_legacy_run_records": len(legacy_runs),
        "n_aggregate_sources": len(aggregates),
        "n_benchmark_records": len(benchmarks),
        "n_excluded_sources": len(excluded_sources),
        "artifact_validation": {
            "v2_strict_sources": sum(report.schema_version >= ARTIFACT_CONTRACT_VERSION for report in validation_reports),
            "legacy_v1_sources": sum(report.schema_version < ARTIFACT_CONTRACT_VERSION for report in validation_reports),
            "errors": sum(len(report.errors) for report in validation_reports),
            "warnings": sum(len(report.warnings) for report in validation_reports),
            "warning_note": "legacy warnings describe known historical contract gaps; they do not mutate artifacts",
        },
        "runs": sorted(runs, key=lambda r: r["name"]),
        "legacy_runs": sorted(legacy_runs, key=lambda r: r["name"]),
        "aggregate_sources": aggregates,
        "benchmarks": benchmarks,
        "excluded_sources": excluded_sources,
    }
    _write_json_atomic(args.out, payload)

    normalised = [r for r in runs if r.get("cagr_pct_as_published") is not None]
    sign_normalised = [r for r in runs if r.get("max_drawdown_pct_as_published") is not None]
    print(
        f"{len(runs)} finalized run records, {len(legacy_runs)} legacy records, "
        f"{len(aggregates)} aggregate sources, "
        f"{len(benchmarks)} benchmark records -> {args.out}"
    )
    if normalised:
        print(f"{len(normalised)} run(s) renormalised to 365.25-day years:")
        for r in sorted(normalised, key=lambda x: -x["cagr_normalisation_pp"]):
            print(f"  {r['name']}: published {r['cagr_pct_as_published']:.2f}% "
                  f"-> {r['cagr_pct']:.2f}% ({r['cagr_normalisation_pp']:+.2f} pp)")
    else:
        print("no CAGR convention mismatches found")
    if sign_normalised:
        print(f"{len(sign_normalised)} legacy MaxDD sign(s) normalised to non-positive")
    if excluded_sources:
        print(f"{len(excluded_sources)} sources excluded from publishable results")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
