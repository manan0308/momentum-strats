"""Component parsing and NAV loading for the strategy combiner.

A component is declared on the command line as ``NAME:path:weight`` with an
optional fourth field naming the value column (``NAME:path:weight:ColName``).

Four source forms are accepted:

* a canonical **index asset** — ``index:ETF_GOLDBEES`` resolves through the
  shared ``data/db/indices.parquet`` loader;

* a **run directory** — ``equity_curve.csv`` inside it is read (the standard
  engine run contract, ``date,nav``);
* a **date,value CSV** — the first column is the date, the value column is
  chosen as described in :func:`load_nav`. This covers the strategy NAV files
  that pandas wrote with an unnamed index (header ``,0`` or ``date,0``);
* an **OHLCV CSV** — a ``close`` column is present, and it is used as the price
  series. Prices and NAVs are handled identically because only returns matter.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from data_api import INDEX_ASSET_PARQUET, load_index_asset  # noqa: E402
from artifact_contract import ARTIFACT_CONTRACT_VERSION, validate_run_dir  # noqa: E402

EQUITY_CURVE_NAME = "equity_curve.csv"
WEIGHT_SUM_TOLERANCE = 1e-6
_OHLCV_MARKERS = ("open", "high", "low", "close")
INDEX_ASSET_PREFIX = "index:"


@dataclass(frozen=True)
class ComponentSpec:
    """One blend component: a name, a series on disk and a target weight."""

    name: str
    path: Path
    weight: float
    nav_col: str | None = None


@dataclass(frozen=True)
class LoadedSeries:
    """A daily series plus a description of where its numbers came from."""

    nav: pd.Series
    source: Path
    value_col: str
    kind: str
    source_posture: str = "strict-v2"
    artifact_contract_version: int | None = None
    run_type: str | None = None
    producer: str | None = None
    source_artifact_id: str | None = None
    source_artifact_sha256: str | None = None
    source_manifest_sha256: str | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_component_spec(spec: str, default_nav_col: str | None = None) -> ComponentSpec:
    """Parse ``NAME:path:weight[:value_col]``.

    Splitting is done from the right so that a path containing ``:`` still
    works: the weight is whichever trailing field parses as a float.
    """
    parts = spec.split(":")
    if len(parts) < 3:
        raise ValueError(
            f"component {spec!r} must look like NAME:path:weight[:value_col] "
            "(at least three colon-separated fields)"
        )
    name, rest = parts[0].strip(), parts[1:]
    if not name:
        raise ValueError(f"component {spec!r} has an empty NAME")

    nav_col = default_nav_col
    weight_text = rest[-1].strip()
    path_parts = rest[:-1]
    if not _is_float(weight_text):
        if len(rest) < 3:
            raise ValueError(
                f"component {spec!r}: last field {rest[-1]!r} is not a weight and there is "
                "no weight before it"
            )
        nav_col = rest[-1].strip()
        weight_text = rest[-2].strip()
        path_parts = rest[:-2]
        if not _is_float(weight_text):
            raise ValueError(f"component {spec!r}: {weight_text!r} is not a number")

    path_text = ":".join(path_parts).strip()
    if not path_text:
        raise ValueError(f"component {spec!r} has an empty path")
    weight = float(weight_text)
    if not weight > 0.0:
        raise ValueError(f"component {name!r} has weight {weight}; weights must be positive")
    return ComponentSpec(name=name, path=Path(path_text).expanduser(), weight=weight,
                         nav_col=nav_col or None)


def validate_weights(specs: list[ComponentSpec]) -> None:
    """Reject empty component lists, duplicate names and weights that miss 1.0."""
    if not specs:
        raise ValueError("at least one --component is required")
    names = [s.name for s in specs]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"duplicate component names: {', '.join(duplicates)}")
    total = sum(s.weight for s in specs)
    if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
        hint = " (they look like percentages — divide by 100)" if abs(total - 100.0) <= 1e-6 else ""
        raise ValueError(
            f"component weights must sum to 1.0, got {total:.6f}{hint}: "
            + ", ".join(f"{s.name}={s.weight}" for s in specs)
        )


def load_nav(
    path: Path,
    nav_col: str | None = None,
    *,
    allow_legacy: bool = False,
) -> LoadedSeries:
    """Load a canonical asset or validated v2 run; legacy files require opt-in."""
    index_asset = _index_asset_name(path)
    if index_asset is not None:
        if nav_col is not None and nav_col.strip().lower() != "close":
            raise ValueError(
                f"canonical index asset {index_asset!r} exposes close as its blend series; "
                f"got value column {nav_col!r}"
            )
        frame = load_index_asset(index_asset)
        return LoadedSeries(
            nav=frame["close"].rename("close"),
            source=INDEX_ASSET_PARQUET,
            value_col="close",
            kind="canonical_index_asset",
            source_posture="canonical-data-contract",
            source_artifact_id=f"index:{index_asset}@{INDEX_ASSET_PARQUET.name}",
            source_artifact_sha256=_sha256(INDEX_ASSET_PARQUET),
        )
    source_posture = "strict-v2"
    contract_version: int | None = None
    run_type: str | None = None
    producer: str | None = None
    source_manifest_sha256: str | None = None
    if path.is_dir():
        report = validate_run_dir(path, compatibility="strict")
        if not report.ok:
            detail = "; ".join(
                f"{issue.code}: {issue.message}" for issue in report.errors[:4]
            )
            # A legacy override may admit an implicit-v1 directory. It must
            # never turn a declared-v2 hash/schema failure into accepted input.
            declared_v2 = (
                report.schema_version >= ARTIFACT_CONTRACT_VERSION
                or (path / "artifact_manifest.json").exists()
            )
            if declared_v2:
                raise ValueError(
                    f"{path}: declared-v2 component failed artifact validation ({detail}); "
                    "the legacy override cannot bypass v2 integrity failures"
                )
            if not allow_legacy:
                raise ValueError(
                    f"{path}: component run is not a valid strict-v2 artifact ({detail}). "
                    "Use --allow-legacy-components only for an explicitly labelled legacy comparison."
                )
            source_posture = "explicit-legacy-override"
        else:
            manifest = json.loads((path / "artifact_manifest.json").read_text(encoding="utf-8"))
            contract_version = int(manifest["artifact_contract_version"])
            run_type = str(manifest["run_type"])
            producer = str(manifest.get("producer") or "") or None
            if contract_version != ARTIFACT_CONTRACT_VERSION or producer is None:
                raise ValueError(f"{path}: strict component manifest lacks version/producer provenance")
            source_manifest_sha256 = _sha256(path / "artifact_manifest.json")
    elif not allow_legacy:
        raise ValueError(
            f"{path}: bare CSV components have no run artifact provenance. "
            "Use a strict-v2 run directory or --allow-legacy-components for a labelled legacy input."
        )
    else:
        source_posture = "explicit-legacy-override"
    source = _resolve_source(path)
    frame = pd.read_csv(source)
    if frame.shape[1] < 2:
        raise ValueError(f"{source}: need at least a date column and a value column, "
                         f"found columns {list(frame.columns)}")

    date_col = frame.columns[0]
    value_col, kind = _pick_value_col(frame, nav_col, source)

    dates = pd.to_datetime(frame[date_col], errors="coerce")
    if isinstance(dates.dtype, pd.DatetimeTZDtype):
        dates = dates.dt.tz_localize(None)
    elif dates.dtype == object:  # mixed tz-aware/naive: keep the literal date part
        dates = pd.to_datetime(frame[date_col].astype(str).str.slice(0, 10), errors="coerce")
    values = pd.to_numeric(frame[value_col], errors="coerce")
    bad_dates = int(dates.isna().sum())
    if bad_dates:
        raise ValueError(f"{source}: {bad_dates} unparseable dates in column {date_col!r}")

    series = pd.Series(values.to_numpy(), index=pd.DatetimeIndex(dates), name=value_col)
    series = series.dropna().sort_index()
    if series.empty:
        raise ValueError(f"{source}: column {value_col!r} has no numeric values")
    duplicated = int(series.index.duplicated().sum())
    if duplicated:
        raise ValueError(f"{source}: {duplicated} duplicate dates; the series is ambiguous")
    if len(series) < 2:
        raise ValueError(f"{source}: only {len(series)} usable row(s); need at least 2")
    non_positive = int((series <= 0.0).sum())
    if non_positive:
        raise ValueError(f"{source}: {non_positive} non-positive value(s) in {value_col!r}; "
                         "a NAV or price series must be strictly positive")
    return LoadedSeries(
        nav=series,
        source=source,
        value_col=str(value_col),
        kind=kind,
        source_posture=source_posture,
        artifact_contract_version=contract_version,
        run_type=run_type,
        producer=producer,
        source_artifact_id=(
            f"run:{path.name}/{EQUITY_CURVE_NAME}"
            if path.is_dir()
            else f"file:{source.name}"
        ),
        source_artifact_sha256=_sha256(source),
        source_manifest_sha256=source_manifest_sha256,
    )


def load_calendar(path: Path, *, allow_legacy: bool = False) -> pd.DatetimeIndex:
    """Trading sessions from a canonical index asset or explicit legacy CSV."""
    index_asset = _index_asset_name(path)
    if index_asset is not None:
        index = pd.DatetimeIndex(load_index_asset(index_asset).index)
        if index.empty:
            raise ValueError(f"canonical calendar {index_asset!r} has no sessions")
        return index.drop_duplicates().sort_values()
    if not allow_legacy:
        raise ValueError(
            f"{path}: explicit CSV calendars are legacy inputs; use the canonical index:NAME "
            "calendar or --allow-legacy-components"
        )
    if not path.exists():
        raise FileNotFoundError(f"reference calendar not found: {path}")
    frame = pd.read_csv(path)
    dates = pd.to_datetime(frame[frame.columns[0]], errors="coerce")
    if isinstance(dates.dtype, pd.DatetimeTZDtype):
        dates = dates.dt.tz_localize(None)
    if dates.isna().any():
        raise ValueError(f"{path}: unparseable dates in the calendar column "
                         f"{frame.columns[0]!r}")
    index = pd.DatetimeIndex(dates).drop_duplicates().sort_values()
    if index.empty:
        raise ValueError(f"{path}: calendar has no sessions")
    return index


def _index_asset_name(path: Path) -> str | None:
    """Return the name from the non-filesystem ``index:NAME`` source form."""
    text = str(path)
    if not text.lower().startswith(INDEX_ASSET_PREFIX):
        return None
    name = text[len(INDEX_ASSET_PREFIX):].lstrip("/").strip()
    if not name:
        raise ValueError("canonical index source must look like index:NAME")
    return name


def _resolve_source(path: Path) -> Path:
    if path.is_dir():
        candidate = path / EQUITY_CURVE_NAME
        if not candidate.exists():
            raise FileNotFoundError(
                f"{path} is a directory but has no {EQUITY_CURVE_NAME}; "
                "point at a run directory produced by the engine, or at a CSV directly"
            )
        return candidate
    if not path.exists():
        raise FileNotFoundError(f"component series not found: {path}")
    return path


def _pick_value_col(frame: pd.DataFrame, nav_col: str | None, source: Path) -> tuple[str, str]:
    lowered = {str(c).strip().lower(): c for c in frame.columns}
    if nav_col is not None:
        if nav_col in frame.columns:
            return nav_col, "explicit"
        if nav_col.strip().lower() in lowered:
            return lowered[nav_col.strip().lower()], "explicit"
        raise ValueError(f"{source}: column {nav_col!r} not found; available columns: "
                         f"{list(frame.columns)}")
    if all(marker in lowered for marker in _OHLCV_MARKERS):
        return lowered["close"], "ohlcv_close"
    if "nav" in lowered:
        return lowered["nav"], "nav"
    if frame.shape[1] == 2:
        return frame.columns[1], "two_column"
    raise ValueError(
        f"{source}: {frame.shape[1]} columns and no obvious value column "
        f"({list(frame.columns)}); pass the column name via --nav-col or as a "
        "fourth component field NAME:path:weight:ColName"
    )


def _is_float(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True
