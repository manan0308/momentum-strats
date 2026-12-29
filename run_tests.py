#!/usr/bin/env python3
"""Run every test suite in this repo, each in the harness it actually needs.

    python3 run_tests.py                 # everything
    python3 run_tests.py --list          # what would run, and how
    python3 run_tests.py -k webapp       # only suites whose name matches
    python3 run_tests.py --fast          # skip suites explicitly marked slow

Exits non-zero if any suite fails, so it is usable as a gate.

WHY THIS FILE EXISTS
--------------------
A repo-wide ``pytest`` from the root is NOT a valid check here, and running one
is worse than running nothing. ``results/record/provenance/FINAL_SCAN_REPORT.md`` §1 documents why;
the short version is three separate traps:

1. SCRIPT-STYLE SUITES ARE INVISIBLE TO PYTEST. ``ml_ranker``, ``ml_ranker_v2``,
   ``ml_allocator``, ``ml_allocator_nogold``, ``ml_mix_timer``, ``dmn_stock``
   (all now under ``backtest/studies/``) and the web app take their shared fixture as a plain function argument
   (``def test_x(panel)``) supplied by their own ``main()``. Pytest reads those
   as missing fixtures and errors out.

2. WORSE, THEY GO GREEN UNDER PYTEST EVEN WHEN THEY FAIL. They record results
   with a ``check(...)`` helper that appends to a module-level list instead of
   asserting; only ``main()`` inspects that list and sets the exit code. Any of
   their tests pytest *can* collect therefore pass unconditionally. That is a
   green tick with no evidence behind it.

3. ONE SUITE IS CWD-DEPENDENT. ``screener_backend`` imports
   ``scripts.import_pit_membership`` by a relative path, so it must run from its
   own directory.

So each suite below carries its own harness, and this runner honours it. ``SUITES``
is the live inventory; historical scan reports may describe an older checkout.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final, Sequence

REPO: Final[Path] = Path(__file__).resolve().parent
SUPPORTED_PYTHON: Final[tuple[int, int]] = (3, 12)

PYTEST: Final[str] = "pytest"       # importable from any cwd
SCRIPT: Final[str] = "script"       # python3 tests.py, from its own directory
PYTEST_CWD: Final[str] = "pytest-cwd"  # pytest, but only from its own directory


@dataclass(frozen=True)
class Suite:
    """One test suite and the only harness it is valid under."""

    name: str
    harness: str
    target: str            # path relative to REPO: a directory, or a .py file
    cwd: str = "."         # relative to REPO
    slow: bool = False
    note: str = ""

    @property
    def path(self) -> Path:
        return REPO / self.target

    @property
    def workdir(self) -> Path:
        return REPO / self.cwd

    @property
    def entry(self) -> str:
        """``target`` as seen from ``workdir`` - what the command actually names.

        A ``pytest`` suite is addressed from the repo root and needs the full
        relative path; a cwd-dependent one is addressed from its own directory
        and needs the remainder. Deriving it here rather than hardcoding a name
        per suite is what keeps ``--list`` and the runner from disagreeing:
        ``webapp/tests/test_webapp.py`` run from ``webapp/`` is
        ``tests/test_webapp.py``, not ``test_webapp.py``.
        """
        if self.cwd == ".":
            return self.target
        return str(Path(self.target).relative_to(self.cwd))

    def command(self) -> list[str]:
        if self.harness == SCRIPT:
            # From its own directory: these files import their neighbours flatly.
            return [sys.executable, self.entry]
        return [sys.executable, "-m", "pytest", self.entry, "-q"]

    def describe(self) -> str:
        where = "any cwd" if self.cwd == "." else f"cd {self.cwd}"
        return f"{self.harness:<11} {where:<38} {' '.join(self.command())}"


# Order: cheap and central first, so a break in the engine shows up before ten
# minutes of ML suites have run.
SUITES: Final[tuple[Suite, ...]] = (
    Suite("harness", PYTEST, "tests/test_run_tests.py",
          note="runner inventory, selection, and harness contracts"),
    Suite("explorer", PYTEST, "explorer/test_explorer.py"),
    Suite("backtest", PYTEST, "backtest/tests"),
    Suite("pipeline", PYTEST, "backtest/pipeline/tests",
          note="the drop-in pipeline: contract, adapters, equivalence with the studies"),
    Suite("combine", PYTEST, "backtest/combine/tests"),
    Suite("visualiser", PYTEST, "results/app/visualiser/tests"),
    Suite("leap_fastrev", PYTEST, "backtest/studies/leap_fastrev/tests"),
    Suite("leap_voltarget", PYTEST, "backtest/studies/leap_voltarget/tests.py"),
    Suite("build_all_market", PYTEST,
          "data/94-26 backtest data/pipeline/test_build_all_market.py"),
    Suite("refresh_safety", PYTEST, "data/tools/test_refresh_safety.py",
          note="atomic publication, truncation guards and Dhan overlap safety"),
    Suite("data_generations", PYTEST, "data/tools/test_data_generations.py",
          note="generation-level hashes, pointer swaps and cross-asset contracts"),
    Suite("sector_classifications", PYTEST,
          "data/tools/test_build_sector_classifications.py",
          note="Desktop/official import, provenance tiers and noncausal edge labels"),
    Suite("round3_pipeline", PYTEST,
          "data/94-26 backtest data/pipeline/test_round3_pipeline.py",
          note="round-3 repair passes: sessions, rename lineage, bands, demerger circulars"),
    Suite("rerun_manifest", PYTEST, "backtest/rerun/test_manifest.py",
          note="pins the compiled 171-job rerun manifest"),
    # cwd-dependent: relative-path imports inside the suites themselves.
    Suite("screener_backend", PYTEST_CWD, "backtest/scanner_tools/screener/tests",
          cwd="backtest/scanner_tools/screener", slow=True,
          note="imports scripts.import_pit_membership"),
    # Script-style: a check()/PASS-FAIL list that only main() turns into an exit code.
    Suite("ml_ranker", SCRIPT, "backtest/studies/ml_ranker/tests.py", cwd="backtest/studies/ml_ranker"),
    Suite("ml_ranker_v2", SCRIPT, "backtest/studies/ml_ranker_v2/tests.py", cwd="backtest/studies/ml_ranker_v2"),
    Suite("ml_allocator", SCRIPT, "backtest/studies/ml_allocator/tests.py", cwd="backtest/studies/ml_allocator"),
    Suite("ml_allocator_nogold", SCRIPT, "backtest/studies/ml_allocator_nogold/tests.py",
          cwd="backtest/studies/ml_allocator_nogold"),
    Suite("ml_mix_timer", SCRIPT, "backtest/studies/ml_mix_timer/tests.py", cwd="backtest/studies/ml_mix_timer"),
    Suite("ml_anchored_residual", SCRIPT,
          "backtest/studies/ml_anchored_residual/tests.py",
          cwd="backtest/studies/ml_anchored_residual",
          note="generation-bound constrained anchored-residual challenger"),
    Suite("dmn_stock", SCRIPT, "backtest/studies/dmn_stock/tests.py", cwd="backtest/studies/dmn_stock"),
    Suite("webapp", SCRIPT, "results/app/webapp/tests/test_webapp.py", cwd="results/app/webapp",
          note="run as tests/test_webapp.py from results/app/webapp/"),
)

_COUNT_RE: Final[re.Pattern[str]] = re.compile(
    r"(\d+)\s+passed|(\d+)\s+failed|passed:\s*(\d+)|PASS[:\s]+(\d+)", re.IGNORECASE
)


@dataclass
class Result:
    suite: Suite
    returncode: int
    seconds: float
    tail: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def headline(self) -> str:
        """The last line that looks like a count, else the last non-empty line."""
        lines = [line.strip() for line in self.tail.splitlines() if line.strip()]
        for line in reversed(lines):
            if _COUNT_RE.search(line):
                return line[:70]
        return lines[-1][:70] if lines else ""


def run_suite(suite: Suite, verbose: bool) -> Result:
    started = time.time()
    if not suite.path.exists():
        return Result(suite, 127, 0.0, f"missing: {suite.target}")
    cmd = suite.command()
    print(f"  running {suite.name} ... ", end="", flush=True)
    done = subprocess.run(
        cmd, cwd=str(suite.workdir), capture_output=not verbose, text=True
    )
    elapsed = time.time() - started
    output = "" if verbose else ((done.stdout or "") + (done.stderr or ""))
    result = Result(suite, done.returncode, elapsed, output)
    status = "PASS" if result.ok else f"FAIL (exit {done.returncode})"
    print(f"{status}  {elapsed:5.1f}s   {result.headline}")
    return result


def select_suites(filter_text: str | None = None, fast: bool = False) -> list[Suite]:
    """Return the exact inventory selected by the CLI switches."""
    suites = list(SUITES)
    if filter_text:
        suites = [s for s in suites if filter_text.lower() in s.name.lower()]
    if fast:
        suites = [s for s in suites if not s.slow]
    return suites


def environment_error() -> str | None:
    """Explain a non-reproducible interpreter before launching many subprocesses."""
    if sys.version_info[:2] != SUPPORTED_PYTHON:
        wanted = ".".join(map(str, SUPPORTED_PYTHON))
        got = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        return (
            f"Python {wanted}.x is required; {sys.executable} is Python {got}. "
            "Create that environment and install requirements.txt."
        )
    mismatches: list[str] = []
    for raw in (REPO / "requirements.txt").read_text().splitlines():
        requirement = raw.split("#", 1)[0].strip()
        if not requirement:
            continue
        name, expected = requirement.split("==", 1)
        try:
            actual = version(name)
        except PackageNotFoundError:
            actual = "missing"
        if actual != expected:
            mismatches.append(f"{name}=={expected} (found {actual})")
    if mismatches:
        preview = "; ".join(mismatches[:4])
        more = f"; and {len(mismatches) - 4} more" if len(mismatches) > 4 else ""
        return (
            f"{sys.executable} does not match requirements.txt: {preview}{more}. "
            "Install with: python3 -m pip install -r requirements.txt"
        )
    return None


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="run_tests.py", description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-k", "--filter", default=None,
                   help="only suites whose name contains this substring")
    p.add_argument("--fast", action="store_true",
                   help="skip suites explicitly marked slow")
    p.add_argument("--list", action="store_true", help="print the inventory and exit")
    p.add_argument("--verbose", action="store_true",
                   help="stream each suite's output instead of capturing it")
    args = p.parse_args(argv)

    suites = select_suites(args.filter, args.fast)

    if args.list:
        print(f"{'suite':<22}{'harness':<12}{'where':<40}command")
        for suite in suites:
            print(f"{suite.name:<22}{suite.describe()}")
        return 0

    if not suites:
        print("no suites matched", file=sys.stderr)
        return 1

    problem = environment_error()
    if problem:
        print(f"environment error: {problem}", file=sys.stderr)
        return 2

    print(f"running {len(suites)} suite(s) from {REPO}\n")
    results = [run_suite(suite, args.verbose) for suite in suites]

    failed = [r for r in results if not r.ok]
    total = sum(r.seconds for r in results)
    print(f"\n{'=' * 72}")
    print(f"{'suite':<24}{'harness':<13}{'status':<10}{'time':>8}   detail")
    print("-" * 72)
    for r in results:
        status = "PASS" if r.ok else "FAIL"
        print(f"{r.suite.name:<24}{r.suite.harness:<13}{status:<10}"
              f"{r.seconds:7.1f}s   {r.headline}")
    print("-" * 72)
    print(f"{len(results) - len(failed)}/{len(results)} suites passed in {total:.0f}s")

    if failed:
        print("\nFAILED SUITES - output tail:")
        for r in failed:
            print(f"\n--- {r.suite.name} ({' '.join(r.suite.command())} "
                  f"in {r.suite.cwd}) ---")
            tail = r.tail.strip().splitlines()
            for line in tail[-25:]:
                print(f"  {line}")
        return 1

    print("\nALL SUITES PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
