"""Locate the repository root by searching upward for its marker file.

WHY THIS EXISTS
---------------
Repo roots used to be reached by counting directory levels
(``Path(__file__).resolve().parents[3]``, ``.parent.parent.parent``). That
constant is a silent bomb: move the package one level and it does not raise, it
just resolves to a *different existing* directory, and the damage surfaces far
from the cause - an empty strategy dropdown, a file written into the wrong tree.
This family has broken on a restructure twice.

``run_tests.py`` sits at the repository root and nothing else in the tree is
named that, so it is the marker. Walking up until it is found survives any move,
and hitting the filesystem root raises at import time instead of handing back a
plausible-looking wrong path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

#: The one file that exists at the repository root and nowhere else.
REPO_MARKER: Final[str] = "run_tests.py"


def find_repo_root(start: Path | str | None = None) -> Path:
    """The nearest ancestor directory containing :data:`REPO_MARKER`.

    ``start`` defaults to this module, which is always inside the repo. Pass a
    caller's ``__file__`` only when it may live outside this tree.

    Raises:
        RuntimeError: if the filesystem root is reached without finding the
            marker. Failing loudly here is the entire point.
    """
    origin = Path(start if start is not None else __file__).resolve()
    for candidate in (origin, *origin.parents):
        if (candidate / REPO_MARKER).is_file():
            return candidate
    raise RuntimeError(
        f"repository root not found: no {REPO_MARKER!r} in {origin} "
        f"or any of its parent directories"
    )
