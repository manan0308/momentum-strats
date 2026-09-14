"""Capacity-stress CLI and adapter regressions for the native pipeline."""

from __future__ import annotations

import sys
from pathlib import Path

_BACKTEST = Path(__file__).resolve().parents[2]
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

from pipeline.run import build_arg_parser  # noqa: E402
from pipeline.runner import Costs  # noqa: E402


def test_capacity_cli_defaults_preserve_unlimited_execution() -> None:
    args = build_arg_parser().parse_args(["strategy.py", "--validate-only"])
    assert args.max_participation_pct == 0.0
    assert args.impact_coefficient_bps == 0.0
    assert args.impact_cap_bps == 0.0
    assert args.adv_window == 20


def test_capacity_cli_values_reach_walkforward_settings() -> None:
    args = build_arg_parser().parse_args(
        [
            "strategy.py",
            "--validate-only",
            "--max-participation-pct", "1.5",
            "--impact-coefficient-bps", "25",
            "--impact-cap-bps", "60",
            "--adv-window", "30",
        ]
    )
    costs = Costs(
        max_participation_pct=args.max_participation_pct,
        impact_coefficient_bps=args.impact_coefficient_bps,
        impact_cap_bps=args.impact_cap_bps,
        adv_window=args.adv_window,
    )
    settings = costs.settings("monthly")
    assert settings.max_participation_pct == 1.5
    assert settings.impact_coefficient_bps == 25.0
    assert settings.impact_cap_bps == 60.0
    assert settings.adv_window == 30
