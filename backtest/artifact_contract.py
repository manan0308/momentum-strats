#!/usr/bin/env python3
"""Versioned run-artifact contracts and publication-time validation.

Historical outputs in this repository predate a single output schema.  They are
therefore treated as *implicit v1* artifacts: readable, but validated in a
compatibility mode that reports gaps instead of pretending every directory has
the same four files and summary keys.

Newly published artifacts use contract v2.  Their ``summary.json`` and
``config.json`` carry ``artifact_contract_version`` and ``run_type`` and the run
directory carries ``artifact_manifest.json``.  V2 validation is strict and the
allowed/required files differ by run type.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Iterable, Mapping

try:  # package import
    from .metrics_contract import SUMMARY_KEYS, missing_summary_keys
except ImportError:  # direct ``python3 backtest/artifact_contract.py`` import
    from metrics_contract import SUMMARY_KEYS, missing_summary_keys


CONTRACT_NAME: Final[str] = "consolidated-momentum.run-artifacts"
ARTIFACT_CONTRACT_VERSION: Final[int] = 2
MANIFEST_NAME: Final[str] = "artifact_manifest.json"
# A portfolio NAV can suffer an extreme crash and rebound without this guard
# objecting (for example 1.0 -> 0.05 -> 0.90). A 1,000x consecutive positive
# ratio is far beyond an ordinary portfolio return, while remaining deliberately
# loose enough not to act as a strategy plausibility filter. Its purpose is only
# to catch unit/column corruption such as 1.0 -> 1,000,000 before publication.
MAX_CONSECUTIVE_NAV_RATIO: Final[float] = 1_000.0
RUN_TYPES: Final[tuple[str, ...]] = (
    "engine",
    "walkforward",
    "combine",
    "study_aggregate",
)

HEADLINE_SUMMARY_KEYS: Final[tuple[str, ...]] = (
    "strategy",
    "mode",
    "start",
    "end",
    "universe",
    "cagr_pct",
    "sharpe",
    "max_drawdown_pct",
)


@dataclass(frozen=True)
class RunArtifactContract:
    required: frozenset[str]
    optional: frozenset[str]
    required_summary_keys: tuple[str, ...]

    @property
    def allowed(self) -> frozenset[str]:
        return self.required | self.optional | {MANIFEST_NAME}


_REPORT_EXTRAS = frozenset({"report"})
_ENGINE_EXTRAS = frozenset(
    {
        "benchmark.csv",
        "candidates.csv",
        "causal_glitches.csv",
        "excluded_glitches.csv",
        "exposure.csv",
        "monthly_returns.csv",
        "open_positions.csv",
        "signals.csv",
        "trades_detail.csv",
        "yearly_returns.csv",
    }
)
_WF_EXTRAS = frozenset(
    {
        "all_curves.csv",
        "attribution.csv",
        "benchmark.csv",
        "benchmark_curve.csv",
        "candidates.csv",
        "comparison.csv",
        "components.csv",
        "cpd_trace.csv",
        "drawdowns.csv",
        "episodes.csv",
        "equity_curve_gross.csv",
        "excluded_glitches.csv",
        "exposure.csv",
        "exposure_trace.csv",
        "full_period_reference_curve.csv",
        "leverage_path.csv",
        "monthly_returns.csv",
        "occupancy.csv",
        "open_positions.csv",
        "regime_series.csv",
        "run.log",
        "signal_quality.json",
        "signals.csv",
        "trade_stats.json",
        "trades.csv",
        "trades_detail.csv",
        "trades_oos.csv",
        "yearly.csv",
        "yearly_returns.csv",
    }
)
_COMBINE_EXTRAS = frozenset(
    {
        "attribution.csv",
        "components.csv",
        "equity_curve_gross.csv",
        "monthly_returns.csv",
        "rebalance_log.csv",
        "yearly_returns.csv",
    }
)
_AGGREGATE_EXTRAS = frozenset(
    {
        "all_curves.csv",
        "benchmark_curve.csv",
        "comparison.csv",
        "config.json",
        "equity_curve.csv",
        "folds.csv",
        "full_period_reference_curve.csv",
        "run.log",
        "yearly_returns.csv",
        "weights.csv",
        "weights_by_year.csv",
        "clip_stats.csv",
        "cost_sensitivity.csv",
        "seed_spread.csv",
        "timing_controls.csv",
        "logistic_coefficients.csv",
        "asset_windows.csv",
        "comparison_oos_only_training.csv",
    }
)

CONTRACTS: Final[dict[str, RunArtifactContract]] = {
    "engine": RunArtifactContract(
        required=frozenset({"equity_curve.csv", "summary.json", "config.json", "trades.csv"}),
        optional=_ENGINE_EXTRAS | _REPORT_EXTRAS,
        required_summary_keys=tuple(SUMMARY_KEYS),
    ),
    "walkforward": RunArtifactContract(
        required=frozenset({"equity_curve.csv", "summary.json", "config.json", "folds.csv"}),
        optional=_WF_EXTRAS | _REPORT_EXTRAS,
        required_summary_keys=HEADLINE_SUMMARY_KEYS + ("n_folds",),
    ),
    "combine": RunArtifactContract(
        required=frozenset({"equity_curve.csv", "summary.json", "config.json"}),
        optional=_COMBINE_EXTRAS | _REPORT_EXTRAS,
        required_summary_keys=tuple(SUMMARY_KEYS),
    ),
    "study_aggregate": RunArtifactContract(
        required=frozenset({"summary.json"}),
        optional=_AGGREGATE_EXTRAS | _REPORT_EXTRAS,
        required_summary_keys=(),
    ),
}


@dataclass(frozen=True)
class ValidationIssue:
    level: str
    code: str
    message: str
    path: str | None = None


@dataclass
class ValidationReport:
    path: Path
    run_type: str
    schema_version: int
    compatibility: str
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.level == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, level: str, code: str, message: str, path: str | None = None) -> None:
        self.issues.append(ValidationIssue(level, code, message, path))


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _declared_version(
    manifest: Mapping[str, Any] | None,
    summary: Mapping[str, Any] | None,
    config: Mapping[str, Any] | None,
) -> int:
    versions: list[int] = []
    for source in (manifest, summary, config):
        if source is None:
            continue
        value = source.get("artifact_contract_version")
        try:
            if value is not None:
                versions.append(int(value))
        except (TypeError, ValueError):
            continue
    # A damaged or deliberately downgraded manifest must not make a directory
    # whose summary/config declare v2 fall back to permissive legacy handling.
    return max(versions, default=1)


def infer_run_type(
    path: str | Path,
    summary: Mapping[str, Any] | None = None,
    config: Mapping[str, Any] | None = None,
) -> str:
    """Infer the closest contract for an unmanifested legacy directory."""
    run_dir = Path(path)
    manifest = _read_json(run_dir / MANIFEST_NAME)
    for source in (manifest, summary, config):
        if source and source.get("run_type") in RUN_TYPES:
            return str(source["run_type"])
    summary = summary or _read_json(run_dir / "summary.json") or {}
    config = config or _read_json(run_dir / "config.json") or {}
    if "cagr_pct" not in summary:
        return "study_aggregate"
    if (run_dir / "folds.csv").exists() or summary.get("n_folds") or config.get("folds"):
        return "walkforward"
    if config.get("components") or summary.get("strategy") == "blend" or "blend" in run_dir.name:
        return "combine"
    return "engine"


def _issue_level(strict: bool) -> str:
    return "error" if strict else "warning"


def _check_csv_columns(
    report: ValidationReport,
    path: Path,
    required: set[str],
    *,
    strict: bool,
) -> None:
    try:
        with path.open(newline="") as handle:
            columns = set(next(csv.reader(handle)))
    except (OSError, StopIteration):
        report.add("error", "unreadable_csv", "CSV is empty or unreadable", path.name)
        return
    missing = sorted(required - columns)
    if missing:
        report.add(
            _issue_level(strict),
            "missing_columns",
            f"missing required columns: {', '.join(missing)}",
            path.name,
        )


def _check_equity_curve_nav_units(
    report: ValidationReport,
    path: Path,
    summary: Mapping[str, Any] | None = None,
) -> None:
    """Validate strict-v2 NAV chronology, values and obvious unit discontinuities."""
    try:
        with path.open(newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not {"date", "nav"}.issubset(reader.fieldnames):
                return  # the ordinary column validator reports this separately
            previous: float | None = None
            previous_row: int | None = None
            previous_date: dt.date | None = None
            first_date: dt.date | None = None
            ruined = False
            count = 0
            for row_number, row in enumerate(reader, start=2):
                count += 1
                try:
                    date = dt.date.fromisoformat(str(row["date"]))
                except (KeyError, TypeError, ValueError):
                    report.add(
                        "error", "invalid_curve_date",
                        f"date must be ISO YYYY-MM-DD on CSV row {row_number}", path.name,
                    )
                    return
                if previous_date is not None and date <= previous_date:
                    report.add(
                        "error", "non_increasing_curve_dates",
                        f"date {date.isoformat()} on CSV row {row_number} is not strictly "
                        "after the preceding date",
                        path.name,
                    )
                    return
                if first_date is None:
                    first_date = date
                try:
                    value = float(row["nav"])
                except (KeyError, TypeError, ValueError):
                    report.add(
                        "error", "invalid_nav", f"nav is not numeric on CSV row {row_number}",
                        path.name,
                    )
                    return
                if ruined and value > 0.0:
                    report.add(
                        "error", "nav_recovery_after_zero",
                        f"positive NAV resumes after zero on CSV row {row_number}", path.name,
                    )
                    return
                if not math.isfinite(value) or value < 0.0:
                    report.add(
                        "error", "invalid_nav",
                        f"nav must be finite and non-negative on CSV row {row_number}",
                        path.name,
                    )
                    return
                # Zero is a legitimate terminal ruin state. Only compare positive
                # consecutive observations; recovery-after-zero is handled by the
                # metrics contract when a curve is scored.
                if previous is not None and previous > 0.0 and value > 0.0:
                    ratio = value / previous
                    if ratio > MAX_CONSECUTIVE_NAV_RATIO or ratio < 1.0 / MAX_CONSECUTIVE_NAV_RATIO:
                        report.add(
                            "error",
                            "nav_unit_discontinuity",
                            f"consecutive positive NAV ratio {ratio:.6g} between CSV rows "
                            f"{previous_row} and {row_number} exceeds the strict v2 "
                            f"unit bound [1/{MAX_CONSECUTIVE_NAV_RATIO:g}, "
                            f"{MAX_CONSECUTIVE_NAV_RATIO:g}]",
                            path.name,
                        )
                        return
                previous = value
                previous_row = row_number
                previous_date = date
                ruined = ruined or value == 0.0
            if count < 2:
                report.add(
                    "error", "insufficient_curve_rows",
                    "strict v2 equity_curve.csv requires at least two observations", path.name,
                )
                return
            if summary is not None and first_date is not None and previous_date is not None:
                for key, curve_date in (("start", first_date), ("end", previous_date)):
                    declared = summary.get(key)
                    try:
                        summary_date = dt.date.fromisoformat(str(declared))
                    except (TypeError, ValueError):
                        report.add(
                            "error", "invalid_summary_date",
                            f"summary {key} must be ISO YYYY-MM-DD", "summary.json",
                        )
                        continue
                    if summary_date != curve_date:
                        report.add(
                            "error", "curve_window_mismatch",
                            f"summary {key}={summary_date.isoformat()} does not match "
                            f"equity curve {key}={curve_date.isoformat()}",
                            "summary.json",
                        )
    except OSError:
        # The ordinary CSV validator emits the canonical unreadable_csv issue.
        return


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_manifest(
    report: ValidationReport,
    run_dir: Path,
    manifest: Mapping[str, Any],
) -> None:
    """Verify that a v2 manifest is a complete content inventory, not decoration."""
    if manifest.get("artifact_contract_version") != ARTIFACT_CONTRACT_VERSION:
        report.add(
            "error", "manifest_version",
            f"manifest artifact_contract_version must be {ARTIFACT_CONTRACT_VERSION}",
            MANIFEST_NAME,
        )
    entries = manifest.get("artifacts")
    if not isinstance(entries, list):
        report.add("error", "manifest_inventory", "manifest artifacts must be a list", MANIFEST_NAME)
        return
    declared: dict[str, Mapping[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("path"), str):
            report.add("error", "manifest_entry", "every artifact entry needs a relative path", MANIFEST_NAME)
            continue
        relative = Path(str(entry["path"]))
        if relative.is_absolute() or ".." in relative.parts or relative == Path(MANIFEST_NAME):
            report.add("error", "manifest_path", f"unsafe artifact path: {relative}", MANIFEST_NAME)
            continue
        key = relative.as_posix()
        if key in declared:
            report.add("error", "manifest_duplicate", f"duplicate artifact path: {key}", MANIFEST_NAME)
            continue
        declared[key] = entry

    actual = {
        artifact.relative_to(run_dir).as_posix(): artifact
        for artifact in run_dir.rglob("*")
        if artifact.is_file() and artifact != run_dir / MANIFEST_NAME
    }
    for key in sorted(actual.keys() - declared.keys()):
        report.add("error", "manifest_missing_file", f"file is not inventoried: {key}", MANIFEST_NAME)
    for key in sorted(declared.keys() - actual.keys()):
        report.add("error", "manifest_stale_file", f"inventoried file is missing: {key}", MANIFEST_NAME)
    for key in sorted(actual.keys() & declared.keys()):
        artifact = actual[key]
        entry = declared[key]
        if entry.get("size_bytes") != artifact.stat().st_size:
            report.add("error", "manifest_size", f"size mismatch for {key}", MANIFEST_NAME)
            continue
        if entry.get("sha256") != _sha256(artifact):
            report.add("error", "manifest_hash", f"SHA-256 mismatch for {key}", MANIFEST_NAME)


def validate_run_dir(
    path: str | Path,
    run_type: str | None = None,
    *,
    compatibility: str = "legacy",
    verify_manifest: bool = True,
) -> ValidationReport:
    """Validate one run directory against implicit v1 or strict v2.

    ``compatibility='legacy'`` keeps old artifacts readable and reports historical
    contract gaps as warnings.  A directory that declares v2 is always strict;
    callers may also request ``compatibility='strict'`` before publication.
    """
    if compatibility not in {"legacy", "strict"}:
        raise ValueError("compatibility must be 'legacy' or 'strict'")
    run_dir = Path(path)
    manifest = _read_json(run_dir / MANIFEST_NAME)
    summary = _read_json(run_dir / "summary.json")
    config = _read_json(run_dir / "config.json")
    version = _declared_version(manifest, summary, config)
    selected = run_type or infer_run_type(run_dir, summary, config)
    if selected not in CONTRACTS:
        raise ValueError(f"unknown run type {selected!r}; expected one of {RUN_TYPES}")
    strict = compatibility == "strict" or version >= ARTIFACT_CONTRACT_VERSION
    report = ValidationReport(
        path=run_dir,
        run_type=selected,
        schema_version=version,
        compatibility="strict" if strict else "legacy",
    )
    if not run_dir.is_dir():
        report.add("error", "missing_run_dir", "run directory does not exist", str(run_dir))
        return report

    contract = CONTRACTS[selected]
    present = {entry.name for entry in run_dir.iterdir()}
    if strict:
        for artifact in run_dir.rglob("*"):
            if artifact.is_symlink():
                report.add(
                    "error", "artifact_symlink",
                    f"symlink is not allowed: {artifact.relative_to(run_dir).as_posix()}",
                    artifact.relative_to(run_dir).as_posix(),
                )
    for name in sorted(contract.required - present):
        report.add(
            _issue_level(strict),
            "missing_artifact",
            f"{selected} v{ARTIFACT_CONTRACT_VERSION} requires {name}",
            name,
        )
    for name in sorted(present - contract.allowed):
        report.add(
            _issue_level(strict),
            "unknown_artifact",
            f"{name} is not allowed by the {selected} v{ARTIFACT_CONTRACT_VERSION} contract",
            name,
        )

    if summary is None:
        if (run_dir / "summary.json").exists():
            report.add("error", "invalid_summary", "summary.json must contain a JSON object", "summary.json")
    else:
        if selected in {"engine", "combine"}:
            missing = missing_summary_keys(summary)
        else:
            missing = [key for key in contract.required_summary_keys if key not in summary]
        if missing:
            report.add(
                _issue_level(strict),
                "missing_summary_keys",
                f"missing summary keys: {', '.join(missing)}",
                "summary.json",
            )
        maxdd = summary.get("max_drawdown_pct")
        if isinstance(maxdd, (int, float)) and maxdd > 0:
            report.add(
                "error" if strict else "warning",
                "positive_max_drawdown",
                "max_drawdown_pct must use the canonical non-positive sign convention",
                "summary.json",
            )

    if config is None and (run_dir / "config.json").exists():
        report.add(
            "error", "invalid_config",
            "config.json must contain a JSON object", "config.json",
        )
    if manifest is None and (run_dir / MANIFEST_NAME).exists():
        report.add(
            "error", "invalid_manifest",
            "artifact_manifest.json must contain a JSON object", MANIFEST_NAME,
        )

    if (run_dir / "equity_curve.csv").exists():
        _check_csv_columns(
            report,
            run_dir / "equity_curve.csv",
            {"date", "nav"},
            strict=strict,
        )
        if strict:
            _check_equity_curve_nav_units(report, run_dir / "equity_curve.csv", summary)
    if selected == "walkforward" and (run_dir / "folds.csv").exists():
        _check_csv_columns(
            report,
            run_dir / "folds.csv",
            {"fold", "test_start", "test_end"},
            strict=strict,
        )

    if strict:
        for source_name, source in (("summary.json", summary), ("config.json", config)):
            if source is None:
                continue
            declared_type = source.get("run_type")
            declared_version = source.get("artifact_contract_version")
            if declared_type != selected:
                report.add(
                    "error",
                    "run_type_mismatch",
                    f"expected run_type={selected!r}, found {declared_type!r}",
                    source_name,
                )
            if declared_version != ARTIFACT_CONTRACT_VERSION:
                report.add(
                    "error",
                    "version_mismatch",
                    f"expected artifact_contract_version={ARTIFACT_CONTRACT_VERSION}, "
                    f"found {declared_version!r}",
                    source_name,
                )
        if manifest is not None and verify_manifest:
            if manifest.get("contract") != CONTRACT_NAME:
                report.add("error", "manifest_contract", "manifest contract name is invalid", MANIFEST_NAME)
            if manifest.get("run_type") != selected:
                report.add("error", "manifest_run_type", "manifest run_type does not match", MANIFEST_NAME)
            _validate_manifest(report, run_dir, manifest)
    return report


def _write_artifact_manifest_locked(
    path: str | Path,
    run_type: str,
    *,
    producer: str,
    metadata: Mapping[str, Any] | None = None,
    overwrite: bool = False,
) -> Path:
    """Validate a completed v2 run and atomically publish its manifest."""
    run_dir = Path(path)
    destination = run_dir / MANIFEST_NAME
    if destination.exists() and not overwrite:
        raise FileExistsError(f"manifest already exists: {destination}")
    # ``overwrite`` means rebuild the inventory after a legitimate finalisation
    # step (for example, rendering report/report.html). Validate the run schema
    # but do not let the necessarily stale old inventory prevent its own refresh.
    report = validate_run_dir(
        run_dir,
        run_type,
        compatibility="strict",
        verify_manifest=not overwrite,
    )
    if not report.ok:
        detail = "; ".join(f"{issue.code}: {issue.message}" for issue in report.errors)
        raise ValueError(f"artifact contract validation failed: {detail}")
    files = []
    for artifact in sorted(run_dir.rglob("*"), key=lambda item: item.relative_to(run_dir).as_posix()):
        if not artifact.is_file() or artifact == destination:
            continue
        files.append(
            {
                "path": artifact.relative_to(run_dir).as_posix(),
                "size_bytes": artifact.stat().st_size,
                "sha256": _sha256(artifact),
            }
        )
    payload = {
        "contract": CONTRACT_NAME,
        "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
        "run_type": run_type,
        "producer": producer,
        "artifacts": files,
        "metadata": dict(metadata or {}),
    }
    temporary = destination.with_name(
        f".{destination.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}"
    )
    try:
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        directory_fd = os.open(run_dir, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def write_artifact_manifest(
    path: str | Path,
    run_type: str,
    *,
    producer: str,
    metadata: Mapping[str, Any] | None = None,
    overwrite: bool = False,
    already_locked: bool = False,
) -> Path:
    """Serialize manifest publication against every writer for this run path."""
    run_dir = Path(path).expanduser().resolve()
    if already_locked:
        return _write_artifact_manifest_locked(
            run_dir,
            run_type,
            producer=producer,
            metadata=metadata,
            overwrite=overwrite,
        )
    lock_path = run_dir.parent / f".{run_dir.name}.publish.lock"
    lock_handle = lock_path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"another publisher owns {run_dir}") from None
        return _write_artifact_manifest_locked(
            run_dir,
            run_type,
            producer=producer,
            metadata=metadata,
            overwrite=overwrite,
        )
    finally:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        finally:
            lock_handle.close()


def finalize_staged_run_v2(
    path: str | Path,
    run_type: str,
    *,
    producer: str,
    metadata: Mapping[str, Any] | None = None,
) -> Path:
    """Finalize a legacy-shaped run only while it is still in a private stage.

    This is intentionally not an in-place promotion API. The directory name
    must be one created by ``atomic_run_directory``; callers commit it only
    after strict validation and manifest creation succeed.
    """
    run_dir = Path(path).expanduser().resolve()
    if ".staging-" not in run_dir.name:
        raise ValueError("v2 finalisation is allowed only inside a private .staging- directory")
    if run_type not in RUN_TYPES:
        raise ValueError(f"unknown run type {run_type!r}; expected one of {RUN_TYPES}")
    for name in ("summary.json", "config.json"):
        source = run_dir / name
        if not source.is_file():
            if run_type == "study_aggregate" and name == "config.json":
                continue
            raise FileNotFoundError(f"staged {run_type} output is missing {name}")
        payload = _read_json(source)
        if payload is None:
            raise ValueError(f"{source} must contain a JSON object")
        payload["artifact_contract_version"] = ARTIFACT_CONTRACT_VERSION
        payload["run_type"] = run_type
        temporary = source.with_name(
            f".{source.name}.tmp-{os.getpid()}-{uuid.uuid4().hex}"
        )
        try:
            temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
            os.replace(temporary, source)
        finally:
            temporary.unlink(missing_ok=True)
    return write_artifact_manifest(
        run_dir,
        run_type,
        producer=producer,
        metadata=metadata,
        already_locked=True,
    )


def validate_tree(root: str | Path, *, compatibility: str = "legacy") -> list[ValidationReport]:
    """Validate every directory below ``root`` that contains ``summary.json``."""
    base = Path(root)
    return [
        validate_run_dir(summary.parent, compatibility=compatibility)
        for summary in sorted(base.rglob("summary.json"))
    ]


def _format_report(report: ValidationReport) -> str:
    head = (
        f"{report.path}: run_type={report.run_type} schema=v{report.schema_version} "
        f"mode={report.compatibility}"
    )
    lines = [head]
    for issue in report.issues:
        location = f" [{issue.path}]" if issue.path else ""
        lines.append(f"  {issue.level.upper()} {issue.code}{location}: {issue.message}")
    if not report.issues:
        lines.append("  OK")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="validate one run directory or a tree")
    validate.add_argument("path", type=Path)
    validate.add_argument("--run-type", choices=RUN_TYPES)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--tree", action="store_true")
    manifest = sub.add_parser("manifest", help="validate and write a v2 manifest")
    manifest.add_argument("path", type=Path)
    manifest.add_argument("--run-type", choices=RUN_TYPES, required=True)
    manifest.add_argument("--producer", required=True)
    manifest.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "manifest":
        written = write_artifact_manifest(
            args.path,
            args.run_type,
            producer=args.producer,
            overwrite=args.overwrite,
        )
        print(written)
        return 0
    compatibility = "strict" if args.strict else "legacy"
    reports = (
        validate_tree(args.path, compatibility=compatibility)
        if args.tree
        else [validate_run_dir(args.path, args.run_type, compatibility=compatibility)]
    )
    for report in reports:
        print(_format_report(report))
    return 1 if any(not report.ok for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
