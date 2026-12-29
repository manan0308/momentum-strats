"""Meta-tests for the repository test runner.

These checks prevent a new test file from silently falling outside ``SUITES`` and
pin the selection/listing behavior that people use as the repository gate.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]
IGNORED_INVENTORY_ROOTS = {".git", ".venv", "work"}
SPEC = importlib.util.spec_from_file_location("repo_run_tests", REPO / "run_tests.py")
assert SPEC and SPEC.loader
RUNNER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = RUNNER
SPEC.loader.exec_module(RUNNER)


def _is_test_file(path: Path) -> bool:
    return path.name.startswith("test") and path.suffix == ".py" or path.name == "tests.py"


def _is_covered(path: Path) -> bool:
    relative = path.relative_to(REPO)
    for suite in RUNNER.SUITES:
        target = Path(suite.target)
        if relative == target or target in relative.parents:
            return True
    return False


def _is_repository_test(path: Path) -> bool:
    """Exclude scratch/runtime trees whose dependencies may ship their own tests."""
    relative = path.relative_to(REPO)
    return _is_test_file(path) and not any(
        part in IGNORED_INVENTORY_ROOTS for part in relative.parts
    )


def test_inventory_covers_every_test_file() -> None:
    discovered = sorted(
        path for path in REPO.rglob("*.py")
        if _is_repository_test(path)
    )
    missing = [str(path.relative_to(REPO)) for path in discovered if not _is_covered(path)]
    assert not missing, f"test files absent from run_tests.py SUITES: {missing}"


def test_inventory_ignores_repository_scratch_dependencies() -> None:
    assert not _is_repository_test(
        REPO / "work" / "qa-venv" / "site-packages" / "vendor" / "tests.py"
    )
    assert _is_repository_test(REPO / "backtest" / "tests" / "test_engine.py")


def test_suite_names_targets_and_paths_are_unique() -> None:
    names = [suite.name for suite in RUNNER.SUITES]
    targets = [suite.target for suite in RUNNER.SUITES]
    assert len(names) == len(set(names)), "duplicate suite names"
    assert len(targets) == len(set(targets)), "duplicate suite targets"
    assert all(suite.path.exists() for suite in RUNNER.SUITES)


def test_filter_and_fast_selection() -> None:
    assert [suite.name for suite in RUNNER.select_suites("webapp")] == ["webapp"]
    slow = {suite.name for suite in RUNNER.SUITES if suite.slow}
    selected = {suite.name for suite in RUNNER.select_suites(fast=True)}
    assert slow
    assert slow.isdisjoint(selected)
    assert selected | slow == {suite.name for suite in RUNNER.SUITES}


def test_list_honors_filter(capsys: pytest.CaptureFixture[str]) -> None:
    assert RUNNER.main(["--list", "-k", "webapp"]) == 0
    output = capsys.readouterr().out
    assert "webapp" in output
    assert "backtest " not in output


def test_commands_use_the_active_interpreter() -> None:
    for suite in RUNNER.SUITES:
        assert suite.command()[0] == RUNNER.sys.executable
        assert suite.entry


@pytest.mark.parametrize(
    ("relative", "module_name"),
    [
        ("backtest/tests/test_era_study.py", "meta_era_checks"),
        ("data/94-26 backtest data/pipeline/test_build_all_market.py", "meta_market_checks"),
    ],
)
def test_accumulator_checks_raise_under_pytest(relative: str, module_name: str) -> None:
    spec = importlib.util.spec_from_file_location(module_name, REPO / relative)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    assert module._STRICT is True
    with pytest.raises(AssertionError, match="sentinel false-green check"):
        module.check("sentinel false-green check", False)


def test_reproducible_environment_is_pinned() -> None:
    assert (REPO / ".python-version").read_text().strip() == "3.12.9"
    lines = [
        line.split("#", 1)[0].strip()
        for line in (REPO / "requirements.txt").read_text().splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert "pytest==9.0.3" in lines
    assert all("==" in line for line in lines), f"unpinned requirements: {lines}"
    assert RUNNER.environment_error() is None
