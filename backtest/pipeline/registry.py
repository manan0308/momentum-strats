"""Discover and classify the repository's runnable strategies.

The strategy files remain the authority.  A folder is a native strategy when
its ``strategy.py`` declares ``META``; otherwise it is a dedicated runner.
Nothing in this module copies grids, parameters, drivers, or strategy rules.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Iterable

from pipeline.contract import ContractError, Dropin, load_dropin

REPO: Final[Path] = Path(__file__).resolve().parents[2]
STRATEGIES_DIR: Final[Path] = REPO / "strategies"
STYLES: Final[tuple[str, str]] = ("native", "custom")


class RegistryError(ValueError):
    """A strategy cannot be discovered, resolved, or validated."""


@dataclass(frozen=True)
class StrategyRecord:
    """One runnable strategy discovered from ``strategies/*/strategy.py``."""

    name: str
    runtime_name: str
    path: Path
    style: str
    description: str
    meta: dict[str, Any]

    @property
    def engine(self) -> str:
        return "unified" if self.style == "native" else "dedicated"

    @property
    def mode(self) -> str:
        if self.style == "custom":
            return "custom"
        return str(self.meta.get("mode") or "unknown")

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "runtime_name": self.runtime_name,
            "style": self.style,
            "engine": self.engine,
            "mode": self.mode,
            "description": self.description,
            "path": str(self.path.relative_to(REPO)),
        }


def _assignment_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def _literal_meta(tree: ast.Module) -> dict[str, Any]:
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == "META" for target in node.targets):
                try:
                    value = ast.literal_eval(node.value)
                except (ValueError, TypeError, SyntaxError):
                    return {}
                return dict(value) if isinstance(value, dict) else {}
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "META":
                try:
                    value = ast.literal_eval(node.value) if node.value is not None else None
                except (ValueError, TypeError, SyntaxError):
                    return {}
                return dict(value) if isinstance(value, dict) else {}
    return {}


def inspect_strategy(path: Path | str) -> StrategyRecord:
    """Read metadata without importing or executing the strategy."""
    file = Path(path).expanduser().resolve()
    try:
        source = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise RegistryError(f"cannot read strategy file {file}: {exc}") from exc
    try:
        tree = ast.parse(source, filename=str(file))
    except SyntaxError as exc:
        raise RegistryError(f"{file.name}: syntax error at line {exc.lineno}: {exc.msg}") from exc

    native = "META" in _assignment_names(tree)
    meta = _literal_meta(tree) if native else {}
    folder_name = file.parent.name
    runtime_name = str(meta.get("name") or folder_name)
    description = (ast.get_docstring(tree) or "").strip().splitlines()
    return StrategyRecord(
        name=folder_name,
        runtime_name=runtime_name,
        path=file,
        style="native" if native else "custom",
        description=description[0] if description else "",
        meta=meta,
    )


def discover_strategies(root: Path | str = STRATEGIES_DIR) -> tuple[StrategyRecord, ...]:
    """Discover every strategy folder; no hand-maintained name list is used."""
    base = Path(root).expanduser().resolve()
    records = [inspect_strategy(path) for path in sorted(base.glob("*/strategy.py"))]
    duplicate_names = sorted(
        name for name in {record.runtime_name for record in records}
        if sum(record.runtime_name == name for record in records) > 1
    )
    if duplicate_names:
        raise RegistryError(f"duplicate runtime strategy name(s): {duplicate_names}")
    return tuple(records)


def resolve_strategy(
    value: str | Path, records: Iterable[StrategyRecord] | None = None
) -> StrategyRecord:
    """Resolve a registry name, folder name, or strategy-file path."""
    catalog = tuple(records if records is not None else discover_strategies())
    text = str(value)
    matches = [
        record for record in catalog
        if text in {
            record.name, record.runtime_name, record.path.parent.name,
            str(record.path), str(record.path.relative_to(REPO)),
        }
    ]
    if len(matches) == 1:
        return matches[0]

    candidate = Path(text).expanduser()
    if candidate.is_file():
        resolved = candidate.resolve()
        matches = [record for record in catalog if record.path == resolved]
        if matches:
            return matches[0]
        return inspect_strategy(resolved)

    available = ", ".join(record.name for record in catalog)
    raise RegistryError(f"unknown strategy {text!r}; available: {available}")


def validate_strategy(record: StrategyRecord) -> Dropin | None:
    """Validate the native contract or the generic dedicated-runner shape."""
    if record.style == "native":
        try:
            return load_dropin(record.path)
        except ContractError as exc:
            raise RegistryError(str(exc)) from exc

    source = record.path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(record.path))
    functions = {
        node.name for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    missing = sorted({"command", "main"} - functions)
    if missing:
        raise RegistryError(
            f"{record.path.name}: custom runner is missing function(s) {missing}; "
            "dedicated runners need command() and main()"
        )
    if not record.description:
        raise RegistryError(f"{record.path.name}: custom runner needs a module docstring")
    return None
