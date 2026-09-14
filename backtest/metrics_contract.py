"""Shared performance metrics and ``summary.json`` contract.

The backtest engine and the strategy combiner used to carry independent copies
of the same formulas and, more seriously, assigned different meanings to
``total_cost_pct``.  This module is deliberately dependency-light so both paths
can use one implementation without importing each other.

``total_cost_pct`` has one meaning here: terminal friction drag relative to the
friction-free counterfactual, ``(1 - net_final / gross_final) * 100``.  Raw fees
paid are a separate number and belong in ``total_cost_inr`` / ``cost_breakdown``.
"""

from __future__ import annotations

import math
from typing import Any, Final, Mapping

import numpy as np
import pandas as pd

TRADING_DAYS: Final[int] = 252
CALENDAR_DAYS_PER_YEAR: Final[float] = 365.25

COST_COMPONENT_KEYS: Final[tuple[str, ...]] = (
    "brokerage",
    "stt",
    "stamp",
    "exchange_txn",
    "sebi",
    "ipft",
    "dp",
    "gst",
    "flat_bps",
    "slippage",
)

# Required in every engine/combine summary.  Extra fields are encouraged; this
# is the stable minimum consumed by the collector and visualiser.
SUMMARY_KEYS: Final[tuple[str, ...]] = (
    "strategy",
    "mode",
    "start",
    "end",
    "universe",
    "cost_bps",
    "n_trades",
    "cagr_pct",
    "sharpe",
    "sortino",
    "max_drawdown_pct",
    "calmar",
    "win_rate_pct",
    "profit_factor",
    "exposure_avg",
    "cagr_gross_pct",
    "total_cost_pct",
    "cost_breakdown",
    "cost_model",
    "slippage_bps",
    "capital",
    "rebalance_mode",
)


def downside_deviation(returns: pd.Series, target: float = 0.0) -> float:
    """Annualised Bawa-Lindenberg RMS shortfall below ``target``."""
    if len(returns) < 2:
        return float("nan")
    shortfall = np.minimum(returns.to_numpy(dtype=float) - target, 0.0)
    return math.sqrt(float(np.mean(np.square(shortfall)))) * math.sqrt(TRADING_DAYS)


def sortino_ratio(returns: pd.Series, target: float = 0.0) -> float:
    """Annualised Sortino ratio; NaN when downside deviation is zero."""
    if len(returns) < 2:
        return float("nan")
    downside = downside_deviation(returns, target)
    if not math.isfinite(downside) or downside <= 0.0:
        return float("nan")
    return float(returns.mean() - target) * TRADING_DAYS / downside


def _trade_pnl(trades: pd.DataFrame) -> pd.Series:
    """Best available realised P&L series for trade-quality statistics.

    Profit factor is a ratio of money gained to money lost, not a ratio of
    unweighted percentage returns.  Prefer an explicit P&L column, otherwise
    reconstruct money P&L from the entry notional.  The percentage fallback is
    retained only for legacy callers whose trades truly are equal-notional.
    """
    for column in ("net_pnl_inr", "realized_pnl_inr", "pnl_inr"):
        if column in trades.columns:
            return pd.to_numeric(trades[column], errors="coerce").dropna()
    returns = pd.to_numeric(trades.get("net_return_pct"), errors="coerce")
    for column in ("order_value_inr", "buy_value_inr"):
        if column in trades.columns:
            notionals = pd.to_numeric(trades[column], errors="coerce")
            return (notionals * returns / 100.0).dropna()
    return returns.dropna()


def performance_metrics(
    nav: pd.Series,
    trades: pd.DataFrame | None = None,
    exposure: pd.Series | None = None,
) -> dict[str, float]:
    """Risk/return metrics from a daily NAV plus optional trade statistics."""
    series = pd.Series(nav).dropna().sort_index()
    if len(series) < 2:
        raise ValueError("performance_metrics needs at least two NAV points")
    values = series.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0.0).any():
        raise ValueError("performance_metrics requires finite, non-negative NAV")
    if values[0] <= 0.0:
        raise ValueError("performance_metrics requires a strictly positive starting NAV")
    zero_positions = np.flatnonzero(values == 0.0)
    if zero_positions.size and np.any(values[zero_positions[0] :] != 0.0):
        raise ValueError("performance_metrics cannot model recovery after NAV reaches zero")
    if series.index.has_duplicates:
        raise ValueError("performance_metrics requires unique dates")

    # ``fill_method=None`` preserves the single -100% ruin observation and
    # leaves later 0/0 returns undefined instead of silently forward-filling.
    rets = series.pct_change(fill_method=None).dropna()
    years = max(
        (series.index[-1] - series.index[0]).days / CALENDAR_DAYS_PER_YEAR,
        1e-9,
    )
    total = float(series.iloc[-1] / series.iloc[0])
    cagr = total ** (1.0 / years) - 1.0
    std = float(rets.std(ddof=1)) if len(rets) > 1 else 0.0
    sharpe = (
        float(rets.mean() / std * math.sqrt(TRADING_DAYS))
        if std > 0.0
        else float("nan")
    )
    drawdown = float((series / series.cummax() - 1.0).min())
    calmar = float(cagr / abs(drawdown)) if drawdown < 0.0 else float("nan")

    n_trades = 0
    win_rate = float("nan")
    profit_factor = float("nan")
    if trades is not None and not trades.empty and "net_return_pct" in trades.columns:
        returns_for_wins = pd.to_numeric(trades["net_return_pct"], errors="coerce").dropna()
        pnl = _trade_pnl(trades)
        n_trades = int(len(returns_for_wins))
        if n_trades:
            win_rate = float((returns_for_wins > 0.0).mean() * 100.0)
        gains = float(pnl[pnl > 0.0].sum())
        losses = float(-pnl[pnl < 0.0].sum())
        if losses > 0.0:
            profit_factor = gains / losses
        elif gains > 0.0:
            profit_factor = float("inf")

    exposure_avg = float("nan")
    if exposure is not None and len(exposure):
        clean_exposure = pd.to_numeric(pd.Series(exposure), errors="coerce").dropna()
        if len(clean_exposure):
            exposure_avg = float(clean_exposure.mean())

    return {
        "n_trades": n_trades,
        "total_return_pct": (total - 1.0) * 100.0,
        "cagr_pct": cagr * 100.0,
        "sharpe": sharpe,
        "sortino": sortino_ratio(rets),
        "max_drawdown_pct": drawdown * 100.0,
        "calmar": calmar,
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "exposure_avg": exposure_avg,
        "ann_vol_pct": std * math.sqrt(TRADING_DAYS) * 100.0,
        "n_sessions": int(len(series)),
    }


def terminal_cost_drag_pct(nav: pd.Series, nav_gross: pd.Series) -> float:
    """Terminal net-vs-gross friction drag, in percent of gross terminal NAV."""
    net = pd.Series(nav).dropna()
    gross = pd.Series(nav_gross).dropna()
    if net.empty or gross.empty:
        return float("nan")
    gross_final = float(gross.iloc[-1])
    if not math.isfinite(gross_final) or gross_final <= 0.0:
        return float("nan")
    return (1.0 - float(net.iloc[-1]) / gross_final) * 100.0


def build_summary_contract(
    *,
    strategy: str,
    mode: str,
    nav: pd.Series,
    nav_gross: pd.Series | None,
    trades: pd.DataFrame | None,
    exposure: pd.Series | None,
    universe: str,
    cost_model: str,
    cost_bps: float,
    slippage_bps: float,
    capital: float,
    rebalance_mode: str,
    cost_breakdown: Mapping[str, float] | None = None,
) -> dict[str, object]:
    """Build the required summary block with identical engine/combine semantics."""
    net = pd.Series(nav).dropna().sort_index()
    if len(net) < 2:
        raise ValueError("summary contract needs at least two net NAV points")
    gross = net if nav_gross is None else pd.Series(nav_gross).dropna().sort_index()
    metrics = performance_metrics(net, trades, exposure)
    gross_metrics = performance_metrics(gross)
    breakdown = {key: 0.0 for key in COST_COMPONENT_KEYS}
    if cost_breakdown is not None:
        unknown = set(cost_breakdown) - set(COST_COMPONENT_KEYS)
        if unknown:
            raise ValueError(f"unknown cost breakdown keys: {sorted(unknown)}")
        breakdown.update({key: float(value) for key, value in cost_breakdown.items()})

    return {
        "strategy": str(strategy),
        "mode": str(mode),
        "start": pd.Timestamp(net.index[0]).strftime("%Y-%m-%d"),
        "end": pd.Timestamp(net.index[-1]).strftime("%Y-%m-%d"),
        "universe": str(universe),
        "cost_bps": float(cost_bps),
        "n_trades": int(metrics["n_trades"]),
        "cagr_pct": metrics["cagr_pct"],
        "sharpe": metrics["sharpe"],
        "sortino": metrics["sortino"],
        "max_drawdown_pct": metrics["max_drawdown_pct"],
        "calmar": metrics["calmar"],
        "win_rate_pct": metrics["win_rate_pct"],
        "profit_factor": metrics["profit_factor"],
        "exposure_avg": metrics["exposure_avg"],
        "cagr_gross_pct": gross_metrics["cagr_pct"],
        "total_cost_pct": terminal_cost_drag_pct(net, gross),
        "cost_breakdown": breakdown,
        "cost_model": str(cost_model),
        "slippage_bps": float(slippage_bps),
        "capital": float(capital),
        "rebalance_mode": str(rebalance_mode),
        "total_return_pct": metrics["total_return_pct"],
        "total_return_gross_pct": gross_metrics["total_return_pct"],
        "ann_vol_pct": metrics["ann_vol_pct"],
        "n_sessions": int(metrics["n_sessions"]),
    }


def missing_summary_keys(summary: Mapping[str, object]) -> list[str]:
    """Required contract keys absent from ``summary`` (empty means complete)."""
    return [key for key in SUMMARY_KEYS if key not in summary]


def yearly_returns(nav: pd.Series) -> pd.DataFrame:
    """Calendar-year net returns (columns: year, net_return_pct)."""
    series = pd.Series(nav).dropna().sort_index()
    if series.empty:
        return pd.DataFrame(columns=["year", "net_return_pct"])
    rets = series.pct_change(fill_method=None).dropna()
    grouped = rets.groupby(rets.index.year).apply(lambda r: float((1.0 + r).prod() - 1.0))
    return pd.DataFrame(
        {"year": [int(y) for y in grouped.index], "net_return_pct": grouped.to_numpy() * 100.0}
    )


def json_safe(value: Any) -> Any:
    """JSON-serialisable copy; non-finite floats become ``None``."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return None if not math.isfinite(number) else round(number, 6)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    return value
