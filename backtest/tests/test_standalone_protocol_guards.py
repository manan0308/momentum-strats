from __future__ import annotations

import sys
from pathlib import Path

import pytest


BACKTEST = Path(__file__).resolve().parents[1]
STUDIES = BACKTEST / "studies"
for path in (BACKTEST, STUDIES):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import wf_hitpicks  # noqa: E402
import wf_momentum_pit  # noqa: E402
import wf_rotate3  # noqa: E402
from studies import wf_cpd_throttle, wf_regime_stack  # noqa: E402
from studies.leap_fastrev import wf_fastrev  # noqa: E402


@pytest.mark.parametrize(
    "module",
    [
        wf_momentum_pit,
        wf_rotate3,
        wf_hitpicks,
        wf_regime_stack,
        wf_cpd_throttle,
        wf_fastrev,
    ],
)
def test_standalone_walkforward_refuses_post_cutoff_end(
    module: object, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            module.__file__,
            "--end", "2026-07-27",
        ],
    )
    with pytest.raises(ValueError, match="crosses locked cutoff"):
        module.main()
