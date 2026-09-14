"""Validated run configuration and the CLI argv it produces.

Everything the browser can influence passes through :func:`parse_config`, which
is the app's only trust boundary. It accepts a JSON-shaped mapping and returns a
:class:`RunConfig` whose every field is a bounded number, an ISO date or a member
of an enum taken from the CLI's own ``--help``. Nothing is interpolated into a
shell — :func:`engine_args` and friends emit ``list[str]`` argv only.

Paths are never accepted from the client as paths. A strategy is named by an id
that must resolve against a catalog built by scanning the repo, so a request can
address the demo run dir but cannot address ``/etc/passwd`` or anything else
outside the repo.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

from capabilities import Capabilities
from repo_root import find_repo_root

WEBAPP: Final[Path] = Path(__file__).resolve().parent
#: Found by searching upward for the repo marker, never by counting levels: a
#: wrong ``REPO`` here is not an exception but a silently empty strategy
#: dropdown (``strategy_catalog``) or an uncaught ``relative_to`` in
#: ``StrategySource.as_json``. See ``repo_root.py``.
REPO: Final[Path] = find_repo_root()
BACKTEST: Final[Path] = REPO / "backtest"
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))
from artifact_contract import ARTIFACT_CONTRACT_VERSION, validate_run_dir  # noqa: E402
from all_market_data import (  # noqa: E402
    APPROVED_UNIVERSE_VALID_FROM,
    universe_start_error,
)
RUNS_DIR: Final[Path] = WEBAPP / "runs"
COMPARE_DIR: Final[Path] = WEBAPP / "compare"

#: Bumped when the pipeline's shape changes, so old cache entries are not reused.
PIPELINE_VERSION: Final[str] = "4"

DEFAULT_CAPITAL: Final[float] = 1_000_000.0
CAPITAL_MIN: Final[float] = 10_000.0
CAPITAL_MAX: Final[float] = 1_000_000_000.0
BPS_MAX: Final[float] = 500.0
POSITIONS_MIN: Final[int] = 1
POSITIONS_MAX: Final[int] = 200
LOOKBACK_MIN: Final[int] = 2
LOOKBACK_MAX: Final[int] = 2000
EARLIEST_DATE: Final[date] = date(1995, 5, 31)
OVERLAY_WEIGHT_MAX: Final[float] = 50.0
SECOND_WEIGHT_MAX: Final[float] = 90.0
WEIGHT_EPSILON: Final[float] = 0.05

_ISO_DATE: Final[re.Pattern[str]] = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_ID: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,80}$")

#: The overlay sleeves the UI exposes, in display order.
OVERLAY_CATALOG: Final[tuple[dict[str, str], ...]] = (
    {"id": "GOLD", "label": "Gold", "symbol": "GOLDBEES", "asset": "ETF_GOLDBEES", "file": "GOLDBEES.csv"},
    {"id": "SILVER", "label": "Silver", "symbol": "SILVERBEES", "asset": "ETF_SILVERBEES", "file": "SILVERBEES.csv"},
    {"id": "GILT_LONG", "label": "Gilt Long", "symbol": "LTGILTBEES", "asset": "ETF_LTGILTBEES", "file": "LTGILTBEES.csv"},
    {"id": "GILT_5Y", "label": "Gilt 5Y", "symbol": "GILT5YBEES", "asset": "ETF_GILT5YBEES", "file": "GILT5YBEES.csv"},
)
OVERLAY_IDS: Final[tuple[str, ...]] = tuple(item["id"] for item in OVERLAY_CATALOG)

#: Benchmarks a run compares against when the request names none. A momentum
#: book's whole story is where it sits against the size segments, so mid and
#: small cap ride along with the broad index rather than being opt-in.
DEFAULT_BENCHMARKS: Final[tuple[str, ...]] = (
    "NIFTY500", "NIFTY_MIDCAP150", "NIFTY_SMALLCAP250",
)

#: Run directories kept out of the catalog. These are throwaway fixtures written
#: by the engine's own smoke tests over a few weeks of data — offering them as
#: strategies buries the real runs in noise. ``demo_mom126_top15_pit`` is a real
#: multi-year run and stays.
HIDDEN_RUN_PREFIXES: Final[tuple[str, ...]] = ("smoke_", "wf_smoke", "demo_donchian")

#: ``summary.json``'s mode for a run whose numbers come from out-of-sample test
#: folds rather than one in-sample fit. Worth saying in the label.
WALKFORWARD_MODE: Final[str] = "portfolio-walkforward"
WALKFORWARD_SUFFIX: Final[str] = " [walk-forward structure; legacy claim unverified]"
FINALIZED_WALKFORWARD_SUFFIX: Final[str] = " [finalized walk-forward OOS]"
LEGACY_RUN_SUFFIX: Final[str] = " [legacy artifact; claim unverified]"
WEBAPP_UNIVERSES: Final[tuple[str, ...]] = (
    "top500", "top750", "top1000", "nifty500",
)
FATAL_CATALOG_CODES: Final[frozenset[str]] = frozenset(
    {"missing_artifact", "missing_columns", "missing_summary_keys", "unreadable_csv"}
)

#: Columbia book NAV exports as ``(file stem, label, rule note)``, in display
#: order. Each file is a ``date,nav`` series the combiner loads directly; the
#: notes paraphrase ``strategies/columbia/results/nav_exports/README.md``.
COLUMBIA_NAVS: Final[tuple[tuple[str, str, str], ...]] = (
    ("csmom_top50", "Columbia: Relative-Strength Top-50",
     "top 50 by 12-1 momentum, equal weight, weekly"),
    ("controlled_fresh_top20_monthly", "Columbia: Controlled Momentum Fresh Top-20",
     "trend-gated top 20 rebuilt monthly, equal weight"),
    ("controlled_rotate3_monthly", "Columbia: Controlled Momentum Rotation (10 names)",
     "low-churn 10-name rotation, monthly"),
    ("final_stack", "Columbia: Final Stack (sector + regime filtered)",
     "fresh top-20 inside the top-5 sectors, held only above the NIFTY500 SMA20"),
    ("classical_tsmom", "Columbia: Time-Series Momentum (classical)",
     "252d return sign, vol-targeted, long-only, monthly"),
    ("classical_macd", "Columbia: MACD Trend (classical)",
     "Baz et al. MACD blend, vol-targeted, long-only, monthly"),
)


class ConfigError(ValueError):
    """A client-supplied field failed validation. The message is shown in the UI."""


# --------------------------------------------------------------------------- #
# scalar validation
# --------------------------------------------------------------------------- #


def _num(raw: Any, name: str, low: float, high: float, default: float | None = None) -> float:
    if raw is None or raw == "":
        if default is None:
            raise ConfigError(f"{name} is required")
        return default
    if isinstance(raw, bool):
        raise ConfigError(f"{name} must be a number")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{name} must be a number, got {raw!r}") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise ConfigError(f"{name} must be finite")
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low:g} and {high:g}, got {value:g}")
    return value


def _int(raw: Any, name: str, low: int, high: int, default: int | None = None) -> int:
    value = _num(raw, name, low, high, None if default is None else float(default))
    if abs(value - round(value)) > 1e-9:
        raise ConfigError(f"{name} must be a whole number, got {value:g}")
    return int(round(value))


def _bool(raw: Any, default: bool) -> bool:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _enum(raw: Any, name: str, allowed: Sequence[str], default: str | None = None) -> str:
    if raw is None or raw == "":
        if default is not None:
            return default
        if not allowed:
            raise ConfigError(f"{name} has no available options")
        return allowed[0]
    value = str(raw).strip()
    if value not in allowed:
        raise ConfigError(f"{name} must be one of {', '.join(allowed) or '(none)'}; got {value!r}")
    return value


def _iso_date(raw: Any, name: str, default: str) -> str:
    text = default if raw is None or raw == "" else str(raw).strip()
    if not _ISO_DATE.match(text):
        raise ConfigError(f"{name} must be YYYY-MM-DD, got {text!r}")
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ConfigError(f"{name} is not a real date: {text!r}") from None
    latest = date.today() + timedelta(days=1)
    if not EARLIEST_DATE <= parsed <= latest:
        raise ConfigError(f"{name} must fall between {EARLIEST_DATE} and {latest}, got {text}")
    return text


def _safe_id(raw: Any, name: str) -> str:
    text = str(raw or "").strip()
    if not _SAFE_ID.match(text):
        raise ConfigError(f"{name} contains characters that are not allowed: {text!r}")
    return text


# --------------------------------------------------------------------------- #
# strategy catalog
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class StrategySource:
    """One selectable strategy.

    ``kind`` decides the pipeline shape:

    ``builtin``  the engine runs it from scratch, so engine params apply;
    ``run_dir``  an existing run directory is consumed read-only;
    ``nav``      a NAV CSV is consumed read-only (blended even without overlays,
                 because there is no engine run to report on otherwise).
    """

    id: str
    label: str
    kind: str
    mode: str = ""
    path: Path | None = None
    detail: str = ""
    publication_status: str = "not_applicable"

    def as_json(self) -> dict[str, Any]:
        payload = {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "mode": self.mode,
            "detail": self.detail,
            "publication_status": self.publication_status,
        }
        if self.path is not None:
            payload["path"] = str(self.path.relative_to(REPO))
        return payload


def _first_date(csv_path: Path) -> str:
    """First data row's leading field, read without pandas. '' when unreadable."""
    try:
        with csv_path.open("r", encoding="utf-8", errors="replace") as handle:
            handle.readline()
            for line in handle:
                head = line.split(",", 1)[0].strip()
                if _ISO_DATE.match(head):
                    return head
    except OSError:
        return ""
    return ""


def _last_date(csv_path: Path) -> str:
    """Last data row's leading field. Reads the tail only."""
    try:
        size = csv_path.stat().st_size
        with csv_path.open("rb") as handle:
            handle.seek(max(0, size - 4096))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    for line in reversed(tail.splitlines()):
        head = line.split(",", 1)[0].strip()
        if _ISO_DATE.match(head):
            return head
    return ""


def _run_mode(run_dir: Path) -> str:
    """``summary.json``'s ``mode`` for a run directory. '' when unreadable."""
    summary = run_dir / "summary.json"
    if not summary.is_file():
        return ""
    try:
        payload = json.loads(summary.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(payload.get("mode") or "") if isinstance(payload, dict) else ""


def _is_walkforward(run_dir: Path) -> bool:
    """Whether every point in ``run_dir``'s curve is out-of-sample.

    ``mode`` alone is too narrow: the ML and meta-allocation drivers write their
    own mode strings (``meta-allocation-walkforward``) or none at all, and
    ``wf_leap_voltarget`` ships an empty ``summary.json``. A per-fold ``folds.csv``
    or a fold count in the summary is the same evidence by a different route, so
    any of the three earns the badge.
    """
    mode = _run_mode(run_dir)
    if "walkforward" in mode:
        return True
    if (run_dir / "folds.csv").is_file():
        return True
    summary = run_dir / "summary.json"
    if not summary.is_file():
        return False
    try:
        payload = json.loads(summary.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    n_folds = payload.get("n_folds") if isinstance(payload, dict) else None
    return isinstance(n_folds, int) and n_folds >= 2


def overlay_catalog() -> list[dict[str, Any]]:
    """Overlay sleeves with their real data coverage read off disk.

    The first date matters to the user: the combiner's window rule starts a blend
    at the *latest* component start, so a sleeve that begins in 2022 silently
    truncates a 2015 backtest unless late starts are allowed.
    """
    items: list[dict[str, Any]] = []
    canonical = REPO / "data" / "db" / "indices.parquet"
    for entry in OVERLAY_CATALOG:
        compatibility_csv = REPO / "data" / "overlays" / entry["file"]
        items.append(
            {
                **entry,
                "available": canonical.is_file(),
                "first_date": _first_date(compatibility_csv) if compatibility_csv.is_file() else "",
                "last_date": _last_date(compatibility_csv) if compatibility_csv.is_file() else "",
            }
        )
    return items


def overlay_path(overlay_id: str) -> Path:
    """Canonical parquet backing every overlay asset."""
    for entry in OVERLAY_CATALOG:
        if entry["id"] == overlay_id:
            return REPO / "data" / "db" / "indices.parquet"
    raise ConfigError(f"unknown overlay {overlay_id!r}")


def overlay_component_path(overlay_id: str) -> Path:
    """Combiner pseudo-path resolved through its strict canonical asset loader."""
    for entry in OVERLAY_CATALOG:
        if entry["id"] == overlay_id:
            return Path(f"index:{entry['asset']}")
    raise ConfigError(f"unknown overlay {overlay_id!r}")


def strategy_catalog(caps: Capabilities) -> list[StrategySource]:
    """Builtin engine strategies, existing run dirs and the FABLE-15 NAV."""
    sources: list[StrategySource] = []

    for mode, names in sorted(caps.strategies.items()):
        for name in names:
            sources.append(
                StrategySource(
                    id=f"builtin:{mode}:{name}",
                    label=name,
                    kind="builtin",
                    mode=mode,
                    detail=f"engine builtin, {mode} mode",
                )
            )

    outputs = REPO / "backtest" / "outputs"
    if outputs.is_dir():
        for run_dir in sorted(p for p in outputs.iterdir() if p.is_dir()):
            if not (run_dir / "equity_curve.csv").is_file():
                continue
            if not _SAFE_ID.match(run_dir.name):
                continue
            if run_dir.name.startswith(HIDDEN_RUN_PREFIXES):
                continue
            if run_dir.name.startswith(".") or ".staging-" in run_dir.name:
                continue
            if _run_uses_unsupported_universe(run_dir):
                continue
            validation = validate_run_dir(run_dir, compatibility="legacy")
            fatal = [
                issue for issue in validation.issues
                if issue.level == "error" or issue.code in FATAL_CATALOG_CODES
            ]
            if fatal:
                continue
            finalized = (
                validation.schema_version >= ARTIFACT_CONTRACT_VERSION
                and (run_dir / "artifact_manifest.json").is_file()
                and validate_run_dir(run_dir, compatibility="strict").ok
            )
            publication_status = "finalized_v2" if finalized else "legacy_unfinalized"
            walkforward = _is_walkforward(run_dir)
            if walkforward:
                suffix = FINALIZED_WALKFORWARD_SUFFIX if finalized else WALKFORWARD_SUFFIX
            else:
                suffix = "" if finalized else LEGACY_RUN_SUFFIX
            sources.append(
                StrategySource(
                    id=f"run:{run_dir.name}",
                    label=run_dir.name + suffix,
                    kind="run_dir",
                    path=run_dir,
                    detail=(
                        "manifest-verified v2 walk-forward run (read-only)"
                        if finalized and walkforward
                        else "manifest-verified v2 run (read-only)"
                        if finalized
                        else "legacy run with walk-forward-shaped artifacts; research claim is unverified"
                        if walkforward
                        else "legacy run artifact; research claim is unverified"
                    ),
                    publication_status=publication_status,
                )
            )

    nav = REPO / "results" / "prior_research" / "navs" / "fable15_nav_full.csv"
    if nav.is_file():
        sources.append(
            StrategySource(
                id="nav:fable15_full",
                label="FABLE-15 NAV (full period)",
                kind="nav",
                path=nav,
                detail=f"static NAV series {_first_date(nav)} to {_last_date(nav)}",
            )
        )

    exports = REPO / "results" / "prior_research" / "navs" / "columbia"
    for stem, label, note in COLUMBIA_NAVS:
        path = exports / f"{stem}.csv"
        if not path.is_file():
            continue
        sources.append(
            StrategySource(
                id=f"nav:columbia_{stem}",
                label=label,
                kind="nav",
                path=path,
                detail=f"{note}; NAV {_first_date(path)} to {_last_date(path)}",
            )
        )
    return sources


def _run_uses_unsupported_universe(run_dir: Path) -> bool:
    """Keep archived top1500 artifacts out of the active webapp catalogue."""
    values: list[str] = [run_dir.name]
    for name in ("summary.json", "config.json"):
        path = run_dir / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(payload, Mapping):
            for key in ("universe", "universe_name", "bands"):
                value = payload.get(key)
                if value is not None:
                    values.append(json.dumps(value, sort_keys=True))
    joined = " ".join(values).lower()
    return "top1500" in joined or "top-1500" in joined or "1001_1500" in joined


def resolve_strategy(strategy_id: str, sources: Sequence[StrategySource]) -> StrategySource:
    """Look an id up in the catalog. The catalog is the whitelist."""
    for source in sources:
        if source.id == strategy_id:
            return source
    raise ConfigError(f"unknown strategy {strategy_id!r}")


# --------------------------------------------------------------------------- #
# config
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RunConfig:
    """A fully validated request. Every field is safe to hand to argv."""

    strategy_id: str
    mode: str
    rebalance: str
    start: str
    end: str
    pit: bool
    capital: float
    cost_model: str
    cost_bps: float
    slippage_bps: float
    max_positions: int
    lookback: int
    sizing: str
    overlays: dict[str, float] = field(default_factory=dict)
    second_strategy_id: str = ""
    second_weight_pct: float = 0.0
    blend_rebalance: str = "monthly"
    blend_cost_bps: float = 10.0
    allow_late_start: bool = False
    benchmarks: str = ""
    force: bool = False
    universe: str = "top500"

    @property
    def overlay_total(self) -> float:
        return round(sum(self.overlays.values()), 6)

    @property
    def has_second_strategy(self) -> bool:
        """A second strategy sleeve only exists once its weight is meaningful."""
        return bool(self.second_strategy_id) and self.second_weight_pct > WEIGHT_EPSILON

    @property
    def second_weight(self) -> float:
        return round(self.second_weight_pct, 6) if self.has_second_strategy else 0.0

    @property
    def strategy_weight_pct(self) -> float:
        return round(100.0 - self.overlay_total - self.second_weight, 6)

    @property
    def has_overlays(self) -> bool:
        return self.overlay_total > WEIGHT_EPSILON

    @property
    def strategy_only_blend(self) -> bool:
        """True when the primary strategy sleeve is rounded away entirely."""
        return self.strategy_weight_pct <= WEIGHT_EPSILON

    def cache_payload(self) -> dict[str, Any]:
        """Canonical dict for hashing. ``force`` is excluded: it is not an input."""
        payload = {k: v for k, v in asdict(self).items() if k != "force"}
        payload["overlays"] = {k: round(v, 6) for k, v in sorted(self.overlays.items())}
        #: A sub-epsilon second weight changes nothing about the run, so it must
        #: not change the key either.
        payload["second_strategy_id"] = self.second_strategy_id if self.has_second_strategy else ""
        payload["second_weight_pct"] = self.second_weight
        return payload

    def cache_key(self, caps: Capabilities, dependency_fingerprint: str) -> str:
        """Address one run; callers must attest to the resolved input bytes."""
        if not dependency_fingerprint:
            raise ValueError("dependency_fingerprint is required for a reusable cache key")
        blob = json.dumps(
            {
                "version": PIPELINE_VERSION,
                "caps": caps.signature(),
                "dependencies": dependency_fingerprint,
                "config": self.cache_payload(),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]

    def summary(self) -> str:
        """One-line description for the history sidebar.

        A plain run reads ``mom126_top15 · monthly · 2021-01-01→2026-07-24``; a
        blended one names every sleeve and its weight instead of just the head
        strategy: ``rotate3 60% + fable15 25% + gold 15% · monthly · …``.
        """
        label = self.strategy_id.split(":")[-1]
        sleeves: list[str] = []
        if self.has_second_strategy or self.overlays:
            if not self.strategy_only_blend:
                sleeves.append(f"{label} {self.strategy_weight_pct:g}%")
            if self.has_second_strategy:
                second = self.second_strategy_id.split(":")[-1]
                sleeves.append(f"{second} {self.second_weight:g}%")
            sleeves += [f"{k.split('_')[0].lower()} {v:g}%"
                        for k, v in sorted(self.overlays.items())]
        head = " + ".join(sleeves) if sleeves else label
        return " · ".join(
            [head, self.universe, self.rebalance, f"{self.start}→{self.end}"]
        )


def parse_config(
    raw: Mapping[str, Any], caps: Capabilities, sources: Sequence[StrategySource]
) -> RunConfig:
    """Validate a request body into a :class:`RunConfig` or raise ConfigError."""
    if not isinstance(raw, Mapping):
        raise ConfigError("request body must be a JSON object")

    strategy_id = str(raw.get("strategy_id", "")).strip()
    source = resolve_strategy(strategy_id, sources)

    mode = _enum(raw.get("mode"), "mode", caps.engine_modes, source.mode or caps.engine_modes[0])
    if source.kind == "builtin" and source.mode and mode != source.mode:
        raise ConfigError(f"{source.label} only runs in {source.mode} mode")

    start = _iso_date(raw.get("start"), "start", "2020-06-01")
    end = _iso_date(raw.get("end"), "end", date.today().isoformat())
    if start >= end:
        raise ConfigError(f"start ({start}) must be before end ({end})")

    # ``pit`` is accepted only as a backward-compatible API alias. New callers
    # name the universe explicitly, matching the engine and pipeline CLIs.
    pit_alias = _bool(raw.get("pit"), False)
    raw_universe = str(raw.get("universe", "") or "").strip()
    if raw_universe and pit_alias and raw_universe != "nifty500":
        raise ConfigError(
            f"pit=true selects nifty500 and conflicts with universe={raw_universe}"
        )
    universe = _enum(
        raw_universe or ("nifty500" if pit_alias else "top500"),
        "universe",
        WEBAPP_UNIVERSES,
        "top500",
    )
    requested_start = date.fromisoformat(start)
    if universe in APPROVED_UNIVERSE_VALID_FROM and requested_start < (
        APPROVED_UNIVERSE_VALID_FROM[universe].date()
    ):
        raise ConfigError(universe_start_error(universe, start))

    overlays: dict[str, float] = {}
    raw_overlays = raw.get("overlays") or {}
    if not isinstance(raw_overlays, Mapping):
        raise ConfigError("overlays must be an object of {id: percent}")
    for key, value in raw_overlays.items():
        overlay_id = str(key).strip()
        if overlay_id not in OVERLAY_IDS:
            raise ConfigError(f"unknown overlay {overlay_id!r}")
        weight = _num(value, f"{overlay_id} weight", 0.0, OVERLAY_WEIGHT_MAX, 0.0)
        if weight > WEIGHT_EPSILON:
            path = overlay_path(overlay_id)
            if not path.is_file():
                raise ConfigError(f"{overlay_id} data file is missing: {path.name}")
            overlays[overlay_id] = round(weight, 4)

    total = round(sum(overlays.values()), 6)
    if total > 100.0 + 1e-9:
        raise ConfigError(f"overlay weights sum to {total:g}%, which exceeds 100%")

    second_id, second_weight = _second_strategy(raw, strategy_id, sources)

    config = RunConfig(
        strategy_id=strategy_id,
        mode=mode,
        rebalance=_enum(raw.get("rebalance"), "rebalance", caps.engine_rebalance, "monthly"),
        start=start,
        end=end,
        pit=universe == "nifty500",
        capital=_num(raw.get("capital"), "capital", CAPITAL_MIN, CAPITAL_MAX, DEFAULT_CAPITAL),
        cost_model=_enum(raw.get("cost_model"), "cost_model", caps.cost_models, "")
        if caps.cost_models
        else "",
        cost_bps=_num(raw.get("cost_bps"), "cost_bps", 0.0, BPS_MAX, 10.0),
        slippage_bps=_num(raw.get("slippage_bps"), "slippage_bps", 0.0, BPS_MAX, 5.0),
        max_positions=_int(raw.get("max_positions"), "max_positions", POSITIONS_MIN, POSITIONS_MAX, 15),
        lookback=_int(raw.get("lookback"), "lookback", LOOKBACK_MIN, LOOKBACK_MAX, 126),
        sizing=_enum(raw.get("sizing"), "sizing", caps.engine_sizing, "equal"),
        overlays=overlays,
        second_strategy_id=second_id,
        second_weight_pct=second_weight,
        blend_rebalance=_enum(
            raw.get("blend_rebalance"), "blend_rebalance", caps.blend_rebalance, "monthly"
        ),
        blend_cost_bps=_num(raw.get("blend_cost_bps"), "blend_cost_bps", 0.0, BPS_MAX, 10.0),
        allow_late_start=_bool(raw.get("allow_late_start"), False),
        benchmarks=_benchmarks(raw.get("benchmarks")),
        force=_bool(raw.get("force"), False),
        universe=universe,
    )

    if config.has_second_strategy and config.strategy_weight_pct <= WEIGHT_EPSILON:
        raise ConfigError(
            f"nothing left for the primary strategy: {config.second_weight:g}% second strategy "
            f"plus {config.overlay_total:g}% sleeves already uses the whole portfolio"
        )
    if config.strategy_only_blend and not config.has_overlays:
        raise ConfigError("nothing to run: no strategy weight and no overlays")
    return config


def _second_strategy(
    raw: Mapping[str, Any], strategy_id: str, sources: Sequence[StrategySource]
) -> tuple[str, float]:
    """Validate the optional second strategy sleeve into ``(id, weight_pct)``.

    The id is checked against the catalog whenever it is present, even at a
    weight that will be dropped, so a bad id is never silently ignored.
    """
    second_id = str(raw.get("second_strategy_id", "") or "").strip()
    weight = _num(raw.get("second_weight_pct"), "second strategy weight",
                  0.0, SECOND_WEIGHT_MAX, 0.0)
    if not second_id:
        if weight > WEIGHT_EPSILON:
            raise ConfigError("a second strategy weight needs a second strategy to apply to")
        return "", 0.0

    second = resolve_strategy(second_id, sources)
    if second.id == strategy_id:
        raise ConfigError(
            f"the second strategy must differ from the primary one ({second.label})"
        )
    if weight <= WEIGHT_EPSILON:
        return "", 0.0
    return second_id, round(weight, 4)


def _benchmarks(raw: Any) -> str:
    """Comma-separated names restricted to the canonical index parquet.

    An omitted field means the broad market plus both size segments, matching
    what the UI ships selected, so an API caller and the browser produce the
    same comparison. An explicit ``"none"`` still disables benchmarks.
    """
    available = set(available_benchmarks())

    text = str(raw or "").strip()
    if not text:
        return ",".join(name for name in DEFAULT_BENCHMARKS if name in available)
    if text.lower() == "none":
        return "none"
    names = [part.strip() for part in text.split(",") if part.strip()]
    for name in names:
        if not _SAFE_ID.match(name):
            raise ConfigError(f"benchmark name not allowed: {name!r}")
        if available and name not in available:
            raise ConfigError(f"unknown benchmark {name!r}")
    return ",".join(names)


@lru_cache(maxsize=8)
def _available_benchmarks_at(path_text: str) -> tuple[str, ...]:
    path = Path(path_text)
    if not path.is_file():
        return ()
    try:
        import pyarrow.parquet as pq

        values = pq.read_table(path, columns=["index_name"]).column("index_name").to_pylist()
    except Exception:  # noqa: BLE001 - config validation reports an empty catalog safely
        return ()
    return tuple(sorted({str(value) for value in values if str(value).startswith(("NIFTY", "SECTOR"))}))


def available_benchmarks() -> tuple[str, ...]:
    """Canonical benchmark keys exposed by ``data/db/indices.parquet``."""
    return _available_benchmarks_at(str(REPO / "data" / "db" / "indices.parquet"))


# --------------------------------------------------------------------------- #
# argv builders
# --------------------------------------------------------------------------- #


def engine_args(
    config: RunConfig,
    out_dir: Path,
    caps: Capabilities,
    source: StrategySource | None = None,
) -> list[str]:
    """argv for ``run_backtest.py``. Optional flags appear only when detected.

    ``source`` names which builtin to run; it defaults to the primary strategy.
    A second blended strategy runs under its own mode — the two sleeves may be
    an event and a portfolio strategy — but shares every other engine dial.
    """
    strategy_id = source.id if source is not None else config.strategy_id
    mode = (source.mode if source is not None and source.mode else config.mode)
    source_name = strategy_id.split(":")[-1]
    args: list[str] = [
        "--mode",
        mode,
        "--signals",
        source_name,
        "--start",
        config.start,
        "--end",
        config.end,
        "--out",
        str(out_dir),
    ]
    # Use the explicit universe switch. ``--no-pit`` is retired by the engine,
    # while ``--pit`` remains only a compatibility alias for nifty500.
    args += ["--universe", "nifty500" if config.pit else config.universe]
    if caps.has_cost_model and config.cost_model:
        args += ["--cost-model", config.cost_model]
    if caps.has_cost_bps:
        args += ["--cost-bps", f"{config.cost_bps:g}"]
    if caps.has_slippage:
        args += ["--slippage-bps", f"{config.slippage_bps:g}"]
    if caps.has_capital:
        args += ["--capital", f"{config.capital:g}"]
    if config.rebalance in caps.engine_rebalance:
        args += ["--rebalance", config.rebalance]
    if mode == "portfolio":
        args += ["--top-n", str(config.max_positions), "--lookback", str(config.lookback)]
    else:
        args += ["--slots", str(config.max_positions), "--sizing", config.sizing]
    if caps.has_benchmark and config.benchmarks and config.benchmarks != "none":
        args += ["--benchmark", config.benchmarks.split(",")[0]]
    return args


def component_spec(name: str, path: Path, weight_pct: float, nav_col: str | None = None) -> str:
    """A ``NAME:path:weight`` component. The combiner parses the weight from the right."""
    spec = f"{name}:{path}:{weight_pct / 100.0:.6f}"
    return f"{spec}:{nav_col}" if nav_col else spec


def blend_args(
    config: RunConfig,
    strategy_path: Path | None,
    out_dir: Path,
    caps: Capabilities,
    second_path: Path | None = None,
    allow_legacy_components: bool = False,
) -> list[str]:
    """argv for ``combine.py``: both strategy sleeves plus every overlay sleeve.

    Weights are emitted as fractions summing to 1.0, which is what the combiner
    requires. The primary sleeve is omitted when its weight rounds to zero, and
    the second sleeve appears only when one was configured.
    """
    args: list[str] = []
    weights: list[float] = []
    if not config.strategy_only_blend:
        if strategy_path is None:
            raise ConfigError("strategy component has no series to blend")
        weights.append(config.strategy_weight_pct)
        args += ["--component", component_spec("STRATEGY", strategy_path, config.strategy_weight_pct)]
    if config.has_second_strategy:
        if second_path is None:
            raise ConfigError("second strategy component has no series to blend")
        weights.append(config.second_weight)
        args += ["--component", component_spec("STRATEGY2", second_path, config.second_weight)]
    for overlay_id, weight in sorted(config.overlays.items()):
        weights.append(weight)
        args += ["--component", component_spec(
            overlay_id, overlay_component_path(overlay_id), weight
        )]

    if not args:
        raise ConfigError("blend needs at least one component")

    #: Rounding four sleeves to 6dp can leave the sum a hair off 1.0; the
    #: combiner rejects that, so the largest sleeve absorbs the residual.
    residual = 100.0 - sum(weights)
    if abs(residual) > 1e-9:
        args = _rebalance_largest(args, residual)

    args += ["--rebalance", config.blend_rebalance, "--cost-bps", f"{config.blend_cost_bps:g}"]
    if caps.blend_has_allow_late_start and config.allow_late_start:
        args.append("--allow-late-start")
    if caps.blend_has_allow_legacy_components and allow_legacy_components:
        # This admits only implicit-v1/bare historical sources. combine.py still
        # refuses every declared-v2 schema or manifest integrity failure.
        args.append("--allow-legacy-components")
    args += ["--calendar", "index:NIFTY500"]
    args += ["--start", config.start, "--end", config.end, "--out", str(out_dir)]
    return args


def _rebalance_largest(args: list[str], residual_pct: float) -> list[str]:
    """Fold a rounding residual into the heaviest component spec."""
    best_index, best_weight = -1, -1.0
    for index, value in enumerate(args):
        if index == 0 or args[index - 1] != "--component":
            continue
        weight = float(value.rsplit(":", 1)[1])
        if weight > best_weight:
            best_index, best_weight = index, weight
    if best_index < 0:
        return args
    head, _ = args[best_index].rsplit(":", 1)
    args[best_index] = f"{head}:{best_weight + residual_pct / 100.0:.6f}"
    return args


def report_args(run_dir: Path, out_dir: Path, config: RunConfig, caps: Capabilities) -> list[str]:
    """argv for ``plot_report.py``."""
    args = [str(run_dir), "--out", str(out_dir)]
    if caps.report_has_benchmarks and config.benchmarks:
        args += ["--benchmarks", config.benchmarks]
    return args


def compare_args(run_dirs: Sequence[Path], labels: Sequence[str], out_dir: Path,
                 caps: Capabilities) -> list[str]:
    """argv for ``compare_runs.py``."""
    if len(run_dirs) < 2:
        raise ConfigError("comparison needs at least two runs")
    args = [str(path) for path in run_dirs] + ["--out", str(out_dir)]
    if caps.compare_has_labels and labels:
        clean = [re.sub(r"[,\n\r]", " ", label)[:40] for label in labels]
        args += ["--labels", ",".join(clean)]
    return args
