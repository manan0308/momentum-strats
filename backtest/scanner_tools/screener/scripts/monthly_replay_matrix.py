"""Run the replay baseline validator across a systematic 12-month matrix.

Run from ``backend``:

    python -m scripts.monthly_replay_matrix

Extra arguments are forwarded to ``scripts.replay_baseline_validation``. For
example, use ``--monthly-mode first-monday`` to anchor each month on the first
trading day on or after its first Monday.
"""

from __future__ import annotations

import sys

from scripts import replay_baseline_validation


def _has_date_selector(argv: list[str]) -> bool:
    selectors = ("--dates", "--monthly-months")
    return any(
        arg == selector or arg.startswith(f"{selector}=")
        for arg in argv
        for selector in selectors
    )


def main(argv: list[str] | None = None) -> int:
    forwarded = list(sys.argv[1:] if argv is None else argv)
    if not _has_date_selector(forwarded):
        forwarded = ["--monthly-months", "12", *forwarded]
    return replay_baseline_validation.main(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
