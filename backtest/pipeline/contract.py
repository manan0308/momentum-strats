"""Load and validate a drop-in strategy file.

A drop-in is one ``.py`` file with a ``META`` dict and one function. This module
imports it by path (no package, no ``__init__.py`` needed), checks the contract,
and hands back a :class:`Dropin` the runner can use without any further
introspection. Everything that can be wrong with a strategy file should be
caught here, before a single bar is loaded, with a message that names the key.

THE CONTRACT
------------
    META = {
        "name": "my_strat",        # required; [A-Za-z0-9_.-], names the outputs
        "mode": "portfolio",       # required; "portfolio" or "event"
        "kind": "weight",          # portfolio only; "weight" (default) or "rank"
        "grid": {"top_n": [8, 15]},# optional; walk-forward search axes
        "default_params": {...},   # optional; params for the full-period run
        "rebalance": "monthly",    # portfolio only; weekly/monthly/quarterly
        "top_n": 15,               # rank kind only; book width
        "slots": 10,               # event only; concurrent positions
        "min_history": 210,        # event only; bars before signal() is called
        "tie_break": "top_n",      # optional; axis a fold tie is broken toward
        "description": "...",      # optional; copied into config.json
    }

    def build(view, params) -> pd.Series      # portfolio mode
    def signal(symbol, hist, params) -> dict  # event mode

``params`` is a plain dict: one value per grid axis, or ``default_params``, or
``{}`` when the strategy has no knobs. It is the same dict in both the
full-period run and every walk-forward fold, so a strategy never needs to know
which one it is in.
"""
from __future__ import annotations

import importlib.util
import itertools
import re
import sys
from datetime import date
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Final

_BACKTEST = Path(__file__).resolve().parent.parent
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

from engine import REBALANCE_CADENCES  # noqa: E402

MODES: Final[tuple[str, ...]] = ("portfolio", "event")
KINDS: Final[tuple[str, ...]] = ("weight", "rank")
NAME_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,60}$")

# Keys META may carry. Anything else is a typo, and a silently ignored typo in
# `grid` or `rebalance` would change the run without saying so.
KNOWN_META_KEYS: Final[frozenset[str]] = frozenset(
    {
        "name", "mode", "kind", "grid", "default_params", "rebalance", "top_n",
        "slots", "min_history", "tie_break", "description", "benchmarks",
        "max_stop_pct", "target_r", "max_hold_days", "entry_valid_days",
        "signal_axes",
        "supported_universes", "data_inputs",
        "data_valid_from", "data_valid_to",
    }
)

# Event-mode dict keys `signal()` may return.
SIGNAL_KEYS: Final[frozenset[str]] = frozenset({"trigger", "stop", "score", "reason"})


class ContractError(ValueError):
    """A drop-in file does not satisfy the contract. The message names the key."""


@dataclass(frozen=True)
class Dropin:
    """A validated drop-in strategy, ready to run."""

    path: Path
    name: str
    mode: str
    kind: str
    meta: dict[str, Any]
    module: ModuleType
    build: Callable[..., Any] | None
    signal: Callable[..., Any] | None

    @property
    def grid(self) -> dict[str, list[Any]]:
        return dict(self.meta.get("grid") or {})

    @property
    def axes(self) -> tuple[str, ...]:
        return tuple(self.grid)

    @property
    def rebalance(self) -> str:
        return str(self.meta.get("rebalance", "monthly"))

    @property
    def description(self) -> str:
        return str(self.meta.get("description") or (self.module.__doc__ or "").strip())

    def combos(self) -> list[dict[str, Any]]:
        """Every point of the grid, in declaration order.

        Insertion order of ``grid`` decides the product order, which decides
        which combo wins a tie the tie-break cannot separate. Keeping it
        deterministic is what makes a re-run reproduce a previous one.
        """
        grid = self.grid
        if not grid:
            return [self.default_params()]
        names = list(grid)
        return [
            dict(zip(names, values))
            for values in itertools.product(*(grid[n] for n in names))
        ]

    def default_params(self) -> dict[str, Any]:
        """Params for the single full-period run.

        ``default_params`` when declared, else the first grid point, else ``{}``.
        Falling back to the first grid point rather than the best one is
        deliberate: the full-period run is in-sample, and picking its parameters
        by hindsight would make it look better than anything the walk-forward
        could deliver.
        """
        declared = self.meta.get("default_params")
        if declared is not None:
            return dict(declared)
        grid = self.grid
        if not grid:
            return {}
        return {name: values[0] for name, values in grid.items()}

    def signal_axes(self) -> tuple[str, ...] | None:
        """Grid axes the EVENT-mode signal list depends on, or None for all of them.

        Declaring this is purely an optimisation, and an unsafe one if it is
        wrong: an axis left out is an axis the pipeline will assume changes
        nothing about which bars fire, so it will reuse another parameter set's
        signals. Omit ``signal_axes`` and every axis is treated as
        signal-affecting, which is always correct and merely slower.
        """
        declared = self.meta.get("signal_axes")
        if declared is None:
            return None
        return tuple(str(axis) for axis in declared)

    @property
    def supported_universes(self) -> tuple[str, ...]:
        return tuple(str(value) for value in (self.meta.get("supported_universes") or ()))

    @property
    def data_inputs(self) -> tuple[Path, ...]:
        repo = _BACKTEST.parent
        return tuple((repo / str(value)).resolve() for value in (self.meta.get("data_inputs") or ()))

    @property
    def data_valid_window(self) -> tuple[str | None, str | None]:
        return self.meta.get("data_valid_from"), self.meta.get("data_valid_to")

    def result_metadata(self) -> dict[str, Any]:
        """Strategy-declared audit labels copied into summaries and configs."""
        provider = getattr(self.module, "result_metadata", None)
        if provider is None:
            return {}
        if not callable(provider):
            raise ContractError(f"{self.path.name}: result_metadata must be callable")
        value = provider()
        if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
            raise ContractError(f"{self.path.name}: result_metadata() must return a string-keyed dict")
        reserved = {"artifact_contract_version", "run_type", "strategy", "mode"}
        collision = sorted(reserved & set(value))
        if collision:
            raise ContractError(
                f"{self.path.name}: result_metadata() cannot override {collision}"
            )
        return dict(value)

    def tie_break_axis(self) -> str | None:
        """Grid axis a fold's tie is broken toward (larger wins), or None.

        Defaults to ``top_n`` when that axis is in the grid, matching every
        family in ``wf_csmom_variants`` / ``wf_all_market``: an equal train score
        goes to the wider, less concentrated book.
        """
        declared = self.meta.get("tie_break")
        if declared is not None:
            return str(declared)
        return "top_n" if "top_n" in self.grid else None

    def label(self, params: dict[str, Any]) -> str:
        """Short, filename-safe label for one parameter set."""
        if not params:
            return "default"
        parts = [f"{key}{_slug(value)}" for key, value in params.items()]
        return "_".join(parts)

    def book_width(self, params: dict[str, Any]) -> int:
        """``top_n`` for this parameter set, for PortfolioConfig / rank cuts."""
        for source in (params, self.meta):
            value = source.get("top_n")
            if value is not None:
                return int(value)
        return 15


def _slug(value: Any) -> str:
    text = str(value)
    return re.sub(r"[^A-Za-z0-9]+", "", text) or "x"


# --------------------------------------------------------------------------- #
# loading
# --------------------------------------------------------------------------- #
def load_dropin(path: Path | str) -> Dropin:
    """Import a drop-in file by path and validate its contract."""
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise ContractError(f"strategy file not found: {file}")
    if file.suffix != ".py":
        raise ContractError(f"strategy must be a .py file, got {file.name}")

    module = _import_by_path(file)
    meta = getattr(module, "META", None)
    if meta is None:
        raise ContractError(f"{file.name}: no META dict (see strategies/_template.py)")
    if not isinstance(meta, dict):
        raise ContractError(f"{file.name}: META must be a dict, got {type(meta).__name__}")

    unknown = sorted(set(meta) - KNOWN_META_KEYS)
    if unknown:
        raise ContractError(
            f"{file.name}: META has unknown key(s) {unknown}; "
            f"known keys are {sorted(KNOWN_META_KEYS)}"
        )

    name = str(meta.get("name") or file.stem)
    if not NAME_RE.match(name):
        raise ContractError(
            f"{file.name}: META['name'] = {name!r} is not filename-safe; "
            "use letters, digits, dot, dash or underscore"
        )
    mode = str(meta.get("mode") or "portfolio")
    if mode not in MODES:
        raise ContractError(f"{file.name}: META['mode'] must be one of {MODES}, got {mode!r}")
    kind = str(meta.get("kind") or "weight")
    if kind not in KINDS:
        raise ContractError(f"{file.name}: META['kind'] must be one of {KINDS}, got {kind!r}")

    build = getattr(module, "build", None)
    signal = getattr(module, "signal", None)
    if mode == "portfolio":
        if not callable(build):
            raise ContractError(f"{file.name}: portfolio mode needs a build(view, params) function")
        if kind == "rank" and "top_n" not in (meta.get("grid") or {}) and "top_n" not in meta:
            raise ContractError(
                f"{file.name}: kind='rank' needs a book width - put top_n in META['grid'] "
                "or set META['top_n']"
            )
        rebalance = str(meta.get("rebalance", "monthly"))
        if rebalance not in REBALANCE_CADENCES:
            raise ContractError(
                f"{file.name}: META['rebalance'] must be one of {REBALANCE_CADENCES}, "
                f"got {rebalance!r}"
            )
    else:
        if not callable(signal):
            raise ContractError(
                f"{file.name}: event mode needs a signal(symbol, hist, params) function"
            )
        if meta.get("kind"):
            raise ContractError(f"{file.name}: META['kind'] applies to portfolio mode only")

    _validate_grid(file.name, meta.get("grid"))
    _validate_params_dict(file.name, "default_params", meta.get("default_params"))
    for key in ("supported_universes", "data_inputs"):
        value = meta.get(key)
        if value is not None and (
            not isinstance(value, (list, tuple))
            or not value
            or not all(isinstance(item, str) and item.strip() for item in value)
        ):
            raise ContractError(f"{file.name}: META[{key!r}] must be a non-empty list of strings")
    for key in ("data_valid_from", "data_valid_to"):
        value = meta.get(key)
        if value is not None:
            try:
                date.fromisoformat(str(value))
            except ValueError as exc:
                raise ContractError(f"{file.name}: META[{key!r}] must be YYYY-MM-DD") from exc
    for key in ("top_n", "slots", "min_history", "max_hold_days", "entry_valid_days"):
        value = meta.get(key)
        if value is not None and (not isinstance(value, int) or value < 1):
            raise ContractError(f"{file.name}: META[{key!r}] must be a positive int, got {value!r}")

    dropin = Dropin(
        path=file, name=name, mode=mode, kind=kind, meta=dict(meta),
        module=module, build=build if mode == "portfolio" else None,
        signal=signal if mode == "event" else None,
    )
    axis = dropin.tie_break_axis()
    if axis is not None and axis not in dropin.grid:
        raise ContractError(
            f"{file.name}: META['tie_break'] = {axis!r} is not a grid axis "
            f"({sorted(dropin.grid) or 'no grid declared'})"
        )
    signal_axes = dropin.signal_axes()
    if signal_axes is not None:
        if mode != "event":
            raise ContractError(f"{file.name}: META['signal_axes'] applies to event mode only")
        stray = sorted(set(signal_axes) - set(dropin.grid))
        if stray:
            raise ContractError(
                f"{file.name}: META['signal_axes'] names {stray}, which are not grid axes "
                f"({sorted(dropin.grid) or 'no grid declared'})"
            )
    declared = meta.get("default_params")
    if declared is not None:
        stray = sorted(set(declared) - set(dropin.grid)) if dropin.grid else []
        if stray:
            raise ContractError(
                f"{file.name}: default_params has key(s) {stray} that are not grid axes; "
                "a fold would never pass them, so the full run and the folds would "
                "be running different strategies"
            )
        missing = sorted(set(dropin.grid) - set(declared))
        if missing:
            raise ContractError(
                f"{file.name}: default_params is missing grid axis/axes {missing}; "
                "the full run and folds must receive the same parameter shape"
            )
        off_grid = {
            axis: value
            for axis, value in declared.items()
            if dropin.grid
            and not any(repr(value) == repr(candidate) for candidate in dropin.grid[axis])
        }
        if off_grid:
            raise ContractError(
                f"{file.name}: default_params value(s) {off_grid} are not present in "
                "their META['grid'] axes"
            )
    dropin.result_metadata()
    return dropin


def _import_by_path(file: Path) -> ModuleType:
    """Import a standalone file, with the repo's flat module dirs importable.

    The drop-in is free to import ``engine``/``data_api`` the way every other
    module in ``backtest/`` does, so those directories go on the path first.
    """
    for extra in (_BACKTEST, _BACKTEST.parent):
        if str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    module_name = f"dropin_{file.stem}"
    spec = importlib.util.spec_from_file_location(module_name, file)
    if spec is None or spec.loader is None:
        raise ContractError(f"cannot import {file}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # the file's own error, surfaced with its name
        raise ContractError(f"{file.name} raised on import: {type(exc).__name__}: {exc}") from exc
    return module


def _validate_grid(filename: str, grid: Any) -> None:
    if grid is None:
        return
    if not isinstance(grid, dict):
        raise ContractError(f"{filename}: META['grid'] must be a dict, got {type(grid).__name__}")
    for axis, values in grid.items():
        if not isinstance(axis, str) or not axis:
            raise ContractError(f"{filename}: grid axis names must be non-empty strings")
        if not isinstance(values, (list, tuple)) or not values:
            raise ContractError(
                f"{filename}: grid axis {axis!r} must be a non-empty list, got {values!r}"
            )
        if len(set(map(repr, values))) != len(values):
            raise ContractError(f"{filename}: grid axis {axis!r} has duplicate values")


def _validate_params_dict(filename: str, key: str, value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        raise ContractError(f"{filename}: META[{key!r}] must be a dict, got {type(value).__name__}")


__all__ = ["ContractError", "Dropin", "KINDS", "MODES", "SIGNAL_KEYS", "load_dropin"]
