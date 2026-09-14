"""Make a study that lives one level below ``backtest/`` importable and anchored.

Every module in ``backtest/`` imports its neighbours flatly -- ``from engine import
...``, ``import wf_family`` -- which only resolves when ``backtest/`` itself is on
``sys.path``. A study in this folder sits one level deeper, so it says::

    import _bootstrap  # noqa: F401

as its first non-stdlib import and gets ``backtest/`` and this folder added.

It also publishes the four path anchors the studies used to derive from
``Path(__file__).resolve().parent`` back when they lived in ``backtest/``. That
expression now points at ``backtest/studies/``, so every one of them was rewritten
to read from here instead -- otherwise a moved study would quietly write its run
into ``backtest/studies/outputs/`` and read its input curves from a directory that
does not exist.

    REPO      the repo root, found by walking up for the run_tests.py marker
    BACKTEST  <repo>/backtest      -- the flat module directory
    STUDIES   <repo>/backtest/studies
    OUTPUTS   <repo>/backtest/outputs -- the single run store, which does not move

The root is located by marker rather than by counting ``.parents[n]`` so that
moving this file again cannot silently re-anchor every study that imports it.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Final

_MARKER: Final[str] = "run_tests.py"


def find_repo_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` to the directory holding ``run_tests.py``."""
    here = (start or Path(__file__)).resolve()
    for candidate in (here, *here.parents):
        if (candidate / _MARKER).is_file():
            return candidate
    raise RuntimeError(
        f"repo root not found above {here}: no {_MARKER} in any parent directory"
    )


REPO: Final[Path] = find_repo_root()
BACKTEST: Final[Path] = REPO / "backtest"
STUDIES: Final[Path] = BACKTEST / "studies"
OUTPUTS: Final[Path] = BACKTEST / "outputs"

for _path in (BACKTEST, STUDIES):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
