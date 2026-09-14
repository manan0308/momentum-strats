"""Performance metrics on one fixed window, so every row of the table is comparable.

Copied from ``backtest/studies/ml_allocator/metrics.py`` (which this study does not own)
so the two trees stay independent and neither can silently change the other's
published numbers.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def nav_from_returns(returns: pd.Series) -> pd.Series:
    return (1.0 + returns).cumprod()


def cagr(returns: pd.Series) -> float:
    nav = nav_from_returns(returns)
    years = len(returns) / TRADING_DAYS
    if years <= 0 or nav.iloc[-1] <= 0:
        return float("nan")
    return float(nav.iloc[-1] ** (1.0 / years) - 1.0)


def sharpe(returns: pd.Series) -> float:
    sd = float(returns.std())
    return float(returns.mean() / sd * np.sqrt(TRADING_DAYS)) if sd else float("nan")


def sortino(returns: pd.Series) -> float:
    """Downside deviation is the RMS of ``min(r, 0)`` over *all* sessions."""
    shortfall = np.minimum(returns.to_numpy(), 0.0)
    dd = float(np.sqrt((shortfall**2).mean()))
    return float(returns.mean() / dd * np.sqrt(TRADING_DAYS)) if dd else float("nan")


def max_drawdown(returns: pd.Series) -> float:
    nav = nav_from_returns(returns)
    return float((nav / nav.cummax() - 1.0).min())


def calmar(returns: pd.Series) -> float:
    mdd = max_drawdown(returns)
    return float(cagr(returns) / abs(mdd)) if mdd else float("nan")


def alpha_beta(returns: pd.Series, bench: pd.Series) -> tuple[float, float, float]:
    """OLS of daily strategy return on daily benchmark return -> (ann. alpha, beta, R^2)."""
    aligned = pd.concat([returns, bench], axis=1).dropna()
    if len(aligned) < 30:
        return float("nan"), float("nan"), float("nan")
    y = aligned.iloc[:, 0].to_numpy()
    x = aligned.iloc[:, 1].to_numpy()
    design = np.column_stack([np.ones_like(x), x])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    with np.errstate(all="ignore"):
        resid = y - design @ coef
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float((resid**2).sum()) / ss_tot if ss_tot > 0 else float("nan")
    return float(coef[0] * TRADING_DAYS), float(coef[1]), r2


def summarise(
    returns: pd.Series, benchmarks: pd.DataFrame | None = None, label: str = ""
) -> dict:
    out = {
        "label": label,
        "start": str(returns.index.min().date()),
        "end": str(returns.index.max().date()),
        "n_sessions": int(len(returns)),
        "cagr_pct": round(100 * cagr(returns), 2),
        "ann_vol_pct": round(100 * float(returns.std() * np.sqrt(TRADING_DAYS)), 2),
        "sharpe": round(sharpe(returns), 3),
        "sortino": round(sortino(returns), 3),
        "max_drawdown_pct": round(100 * max_drawdown(returns), 2),
        "calmar": round(calmar(returns), 3),
        "total_return_pct": round(100 * (float(nav_from_returns(returns).iloc[-1]) - 1), 2),
    }
    if benchmarks is not None:
        for name in benchmarks.columns:
            a, b, r2 = alpha_beta(returns, benchmarks[name])
            out[f"alpha_{name}_pct"] = round(100 * a, 2)
            out[f"beta_{name}"] = round(b, 3)
            out[f"r2_{name}"] = round(r2, 3)
    return out


def yearly_returns(returns: pd.Series) -> pd.Series:
    return returns.groupby(returns.index.year).apply(lambda r: (1 + r).prod() - 1.0)
