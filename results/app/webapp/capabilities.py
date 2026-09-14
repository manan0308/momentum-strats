"""Runtime feature detection for the four CLIs the webapp drives.

The engine, combiner and visualiser are edited independently of this app, so
nothing here assumes a flag exists. Each CLI's ``--help`` is parsed once at
startup and the UI is built from what was actually found: a dropdown only offers
the choices argparse advertises, and an optional flag is only passed when it is
present. A CLI that gains ``--cost-model`` or a ``quarterly`` rebalance later
starts working through this app with no code change here.

Parsing is deliberately tolerant. argparse hard-wraps help text at the terminal
width, so ``{weekly,monthly}`` can arrive split across two lines; help output is
whitespace-normalised into a single line before any pattern is applied.
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from repo_root import find_repo_root

#: The visualiser is a sibling package under ``APP``, so ``APP`` is a
#: within-package hop that moves with this file. ``REPO`` is never counted in
#: levels - it is found by searching upward for the repo marker (see
#: ``repo_root.py``), because the engine and combiner live under the repo root
#: and a miscounted ``REPO`` fails silently rather than loudly.
APP: Final[Path] = Path(__file__).resolve().parents[1]
REPO: Final[Path] = find_repo_root()

RUN_BACKTEST: Final[Path] = REPO / "backtest" / "run_backtest.py"
COMBINE: Final[Path] = REPO / "backtest" / "combine" / "combine.py"
PLOT_REPORT: Final[Path] = APP / "visualiser" / "plot_report.py"
COMPARE_RUNS: Final[Path] = APP / "visualiser" / "compare_runs.py"

#: The only executables this server will ever spawn.
ALLOWED_CLIS: Final[tuple[Path, ...]] = (RUN_BACKTEST, COMBINE, PLOT_REPORT, COMPARE_RUNS)

HELP_TIMEOUT_S: Final[int] = 60


def _normalize(text: str) -> str:
    """Collapse argparse's wrapping so patterns can span original line breaks.

    Spaces inside ``{...}`` choice lists are dropped as well: a list wrapped
    mid-way reads ``{weekly, monthly}`` after joining, and every caller wants
    ``weekly,monthly``.
    """
    joined = re.sub(r"\s+", " ", text)
    return re.sub(r"\{([^{}]*)\}", lambda m: "{" + m.group(1).replace(" ", "") + "}", joined)


def read_help(cli: Path, timeout: int = HELP_TIMEOUT_S) -> str:
    """``--help`` text for one CLI, whitespace-normalised. '' if it cannot run."""
    if cli not in ALLOWED_CLIS:
        raise ValueError(f"refusing to execute non-whitelisted CLI: {cli}")
    try:
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell, whitelisted path
            [sys.executable, str(cli), "--help"],
            cwd=str(cli.parent),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return _normalize(done.stdout or done.stderr or "")


def has_flag(help_text: str, flag: str) -> bool:
    """True when ``--flag`` is offered by this CLI.

    Anchored on a non-word, non-hyphen boundary on both sides so ``--cost-bps``
    never satisfies a probe for ``--cost``.
    """
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", help_text) is not None


def choices_for(help_text: str, flag: str) -> tuple[str, ...]:
    """Choice list argparse prints for ``--flag``, or () when it is unconstrained."""
    match = re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])\s*\{{([^}}]*)\}}", help_text)
    if not match:
        return ()
    return tuple(part for part in (p.strip() for p in match.group(1).split(",")) if part)


def builtin_strategies(help_text: str) -> dict[str, tuple[str, ...]]:
    """Builtin signal names per mode, as advertised by ``--signals``' help.

    ``run_backtest.py`` prints ``(event: ['a'], portfolio: ['b'])``; the names
    are read from there rather than by importing ``builtin_strategies``, which
    would pull pandas and the whole data layer into this process.
    """
    found: dict[str, tuple[str, ...]] = {}
    for mode in ("event", "portfolio"):
        match = re.search(rf"{mode}:\s*\[([^\]]*)\]", help_text)
        if not match:
            continue
        names = re.findall(r"['\"]([^'\"]+)['\"]", match.group(1))
        if names:
            found[mode] = tuple(names)
    return found


@dataclass(frozen=True)
class Capabilities:
    """What the four CLIs support right now, as observed at startup."""

    engine_modes: tuple[str, ...] = ("event", "portfolio")
    engine_rebalance: tuple[str, ...] = ("weekly", "monthly")
    engine_sizing: tuple[str, ...] = ("equal", "risk")
    cost_models: tuple[str, ...] = ()
    has_cost_model: bool = False
    has_capital: bool = False
    has_slippage: bool = False
    has_cost_bps: bool = True
    has_pit: bool = True
    has_max_weight: bool = False
    has_benchmark: bool = False
    blend_rebalance: tuple[str, ...] = ("monthly", "weekly", "none")
    blend_has_allow_late_start: bool = False
    blend_has_allow_legacy_components: bool = False
    blend_has_nav_col: bool = False
    report_has_benchmarks: bool = False
    report_has_rolling_window: bool = False
    compare_has_labels: bool = False
    strategies: dict[str, tuple[str, ...]] = field(default_factory=dict)
    missing: tuple[str, ...] = ()

    def signature(self) -> str:
        """Compact string folded into the cache key.

        A config hashed while ``--cost-model`` was absent must not silently
        re-serve once the flag lands and the numbers change.
        """
        return "|".join(
            (
                ",".join(self.engine_rebalance),
                ",".join(self.cost_models),
                ",".join(self.blend_rebalance),
                f"cm{int(self.has_cost_model)}cap{int(self.has_capital)}"
                f"sl{int(self.has_slippage)}legacy{int(self.blend_has_allow_legacy_components)}",
            )
        )


def detect(timeout: int = HELP_TIMEOUT_S) -> Capabilities:
    """Probe every CLI once. Never raises: an unreachable CLI yields defaults."""
    engine = read_help(RUN_BACKTEST, timeout)
    blend = read_help(COMBINE, timeout)
    report = read_help(PLOT_REPORT, timeout)
    compare = read_help(COMPARE_RUNS, timeout)

    missing = [
        name
        for name, text in (
            ("run_backtest.py", engine),
            ("combine.py", blend),
            ("plot_report.py", report),
            ("compare_runs.py", compare),
        )
        if not text
    ]

    return Capabilities(
        engine_modes=choices_for(engine, "--mode") or ("event", "portfolio"),
        engine_rebalance=choices_for(engine, "--rebalance") or ("weekly", "monthly"),
        engine_sizing=choices_for(engine, "--sizing") or ("equal", "risk"),
        cost_models=choices_for(engine, "--cost-model"),
        has_cost_model=has_flag(engine, "--cost-model"),
        has_capital=has_flag(engine, "--capital"),
        has_slippage=has_flag(engine, "--slippage-bps"),
        has_cost_bps=has_flag(engine, "--cost-bps") or not engine,
        has_pit=has_flag(engine, "--pit") or not engine,
        has_max_weight=has_flag(engine, "--max-weight"),
        has_benchmark=has_flag(engine, "--benchmark"),
        blend_rebalance=choices_for(blend, "--rebalance") or ("monthly", "weekly", "none"),
        blend_has_allow_late_start=has_flag(blend, "--allow-late-start"),
        blend_has_allow_legacy_components=has_flag(blend, "--allow-legacy-components"),
        blend_has_nav_col=has_flag(blend, "--nav-col"),
        report_has_benchmarks=has_flag(report, "--benchmarks"),
        report_has_rolling_window=has_flag(report, "--rolling-window"),
        compare_has_labels=has_flag(compare, "--labels"),
        strategies=builtin_strategies(engine),
        missing=tuple(missing),
    )
