"""Regression tests for shared engine/combine metric semantics."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from metrics_contract import (  # noqa: E402
    SUMMARY_KEYS,
    build_summary_contract,
    performance_metrics,
    terminal_cost_drag_pct,
)


def _nav(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)))


def test_profit_factor_is_money_weighted_when_trade_notional_is_available() -> None:
    trades = pd.DataFrame(
        {
            "net_return_pct": [10.0, -5.0],
            "buy_value_inr": [1.0, 100.0],
        }
    )
    metrics = performance_metrics(_nav([1.0, 1.01]), trades)

    assert metrics["n_trades"] == 2
    assert metrics["win_rate_pct"] == pytest.approx(50.0)
    assert metrics["profit_factor"] == pytest.approx(0.02)


def test_explicit_rupee_pnl_takes_precedence_over_reconstructed_pnl() -> None:
    trades = pd.DataFrame(
        {
            "net_return_pct": [100.0, -100.0],
            "buy_value_inr": [1.0, 1.0],
            "net_pnl_inr": [25.0, -10.0],
        }
    )

    assert performance_metrics(_nav([1.0, 1.01]), trades)["profit_factor"] == pytest.approx(2.5)


def test_summary_contract_is_complete_and_cost_drag_is_terminal_net_vs_gross() -> None:
    gross = _nav([1.0, 1.10, 1.20])
    net = _nav([1.0, 1.08, 1.14])
    summary = build_summary_contract(
        strategy="fixture",
        mode="portfolio",
        nav=net,
        nav_gross=gross,
        trades=None,
        exposure=pd.Series([0.0, 0.5, 1.0], index=net.index),
        universe="fixture",
        cost_model="flat",
        cost_bps=10.0,
        slippage_bps=0.0,
        capital=1_000_000.0,
        rebalance_mode="monthly",
        cost_breakdown={"flat_bps": 1_000.0},
    )

    assert set(SUMMARY_KEYS).issubset(summary)
    assert summary["total_cost_pct"] == pytest.approx(5.0)
    assert summary["cagr_gross_pct"] > summary["cagr_pct"]
    assert summary["exposure_avg"] == pytest.approx(0.5)
    assert summary["cost_breakdown"]["flat_bps"] == pytest.approx(1_000.0)


def test_terminal_cost_drag_rejects_invalid_gross_denominator() -> None:
    net = _nav([1.0, 0.9])
    gross = _nav([1.0, 0.0])

    assert np.isnan(terminal_cost_drag_pct(net, gross))


def test_performance_metrics_accepts_terminal_total_loss() -> None:
    metrics = performance_metrics(_nav([1.0, 0.0, 0.0]))

    assert metrics["total_return_pct"] == pytest.approx(-100.0)
    assert metrics["cagr_pct"] == pytest.approx(-100.0)
    assert metrics["max_drawdown_pct"] == pytest.approx(-100.0)
    assert metrics["calmar"] == pytest.approx(-1.0)


@pytest.mark.parametrize("values", [[1.0, -0.1], [1.0, np.inf]])
def test_performance_metrics_rejects_negative_or_nonfinite_nav(values: list[float]) -> None:
    with pytest.raises(ValueError, match="finite, non-negative"):
        performance_metrics(_nav(values))


def test_performance_metrics_rejects_zero_start_or_recovery_after_ruin() -> None:
    with pytest.raises(ValueError, match="strictly positive starting NAV"):
        performance_metrics(_nav([0.0, 0.0]))
    with pytest.raises(ValueError, match="recovery after NAV reaches zero"):
        performance_metrics(_nav([1.0, 0.0, 0.1]))
