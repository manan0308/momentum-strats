"""Performance metrics for backtest equity curves.

Pure computation: every function takes in-memory pandas objects and returns
numbers, series or frames. Nothing here touches the filesystem (see runs.py).

Conventions
-----------
* Risk-free rate is zero.
* Daily returns are annualised with sqrt(252); CAGR uses calendar days / 365.25.
* Drawdowns are reported as positive magnitudes in percent (25.0 == -25%).
* Insufficient data yields NaN metrics; malformed data raises ValueError.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR: Final[int] = 252
CALENDAR_DAYS_PER_YEAR: Final[float] = 365.25
DEFAULT_ROLLING_WINDOW: Final[int] = 63
MONTH_LABELS: Final[tuple[str, ...]] = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)
YEAR_TOTAL_LABEL: Final[str] = "Year"


# --------------------------------------------------------------------------- #
# series hygiene
# --------------------------------------------------------------------------- #

def clean_nav_series(nav: pd.Series, *, name: str = "nav") -> pd.Series:
    """Return a sorted, de-duplicated, NaN-free NAV series with a DatetimeIndex.

    Raises ValueError when the input cannot represent an equity curve at all
    (non-parseable dates, no finite positive values, non-positive NAV).
    """
    if not isinstance(nav, pd.Series):
        raise TypeError(f"{name}: expected a pandas Series, got {type(nav).__name__}")

    series = nav.copy()
    if not isinstance(series.index, pd.DatetimeIndex):
        try:
            series.index = pd.to_datetime(series.index)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"{name}: index is not convertible to dates") from exc

    series = pd.to_numeric(series, errors="coerce")
    series = series[np.isfinite(series.to_numpy(dtype=float))]
    series = series[~series.index.isna()]
    series = series.sort_index()
    series = series[~series.index.duplicated(keep="last")]

    if series.empty:
        raise ValueError(f"{name}: no finite values after cleaning")
    non_positive = int((series <= 0).sum())
    if non_positive:
        raise ValueError(
            f"{name}: {non_positive} non-positive NAV value(s); "
            "an equity curve must stay strictly above zero"
        )

    series.name = name
    return series


def daily_returns(nav: pd.Series) -> pd.Series:
    """Simple period-over-period returns of a NAV series (first point dropped)."""
    return nav.pct_change().dropna()


def span_years(nav: pd.Series) -> float:
    """Calendar-day span of the curve expressed in years."""
    if len(nav) < 2:
        return float("nan")
    days = (nav.index[-1] - nav.index[0]).days
    if days <= 0:
        return float("nan")
    return days / CALENDAR_DAYS_PER_YEAR


# --------------------------------------------------------------------------- #
# return / risk metrics
# --------------------------------------------------------------------------- #

def total_return(nav: pd.Series) -> float:
    """Cumulative return over the whole curve, as a fraction."""
    if len(nav) < 2:
        return float("nan")
    return float(nav.iloc[-1] / nav.iloc[0] - 1.0)


def cagr(nav: pd.Series) -> float:
    """Compound annual growth rate as a fraction (0.25 == 25%/yr)."""
    years = span_years(nav)
    if not math.isfinite(years) or years <= 0:
        return float("nan")
    growth = float(nav.iloc[-1] / nav.iloc[0])
    return growth ** (1.0 / years) - 1.0


def annualized_volatility(returns: pd.Series) -> float:
    """Annualised standard deviation of daily returns, as a fraction."""
    if len(returns) < 2:
        return float("nan")
    return float(returns.std(ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR))


def sharpe_ratio(returns: pd.Series) -> float:
    """Annualised Sharpe ratio with a zero risk-free rate."""
    if len(returns) < 2:
        return float("nan")
    sigma = float(returns.std(ddof=1))
    if sigma <= 0:
        return float("nan")
    return float(returns.mean() / sigma * math.sqrt(TRADING_DAYS_PER_YEAR))


def downside_deviation(returns: pd.Series, *, target: float = 0.0) -> float:
    """Root-mean-square shortfall below `target`, annualised.

    Squared shortfalls are averaged over *all* observations (the Sortino /
    Bawa-Lindenberg convention), not only the losing ones.
    """
    if len(returns) < 2:
        return float("nan")
    shortfall = np.minimum(returns.to_numpy(dtype=float) - target, 0.0)
    rms = math.sqrt(float(np.mean(np.square(shortfall))))
    return rms * math.sqrt(TRADING_DAYS_PER_YEAR)


def sortino_ratio(returns: pd.Series, *, target: float = 0.0) -> float:
    """Annualised Sortino ratio; NaN when the curve never falls below target."""
    if len(returns) < 2:
        return float("nan")
    dd = downside_deviation(returns, target=target)
    if not math.isfinite(dd) or dd <= 0:
        return float("nan")
    excess_annual = float(returns.mean() - target) * TRADING_DAYS_PER_YEAR
    return excess_annual / dd


def drawdown_series(nav: pd.Series) -> pd.Series:
    """Drawdown at every point as a negative fraction of the running peak."""
    running_peak = nav.cummax()
    dd = nav / running_peak - 1.0
    dd.name = "drawdown"
    return dd


@dataclass(frozen=True)
class DrawdownInfo:
    """Worst peak-to-trough episode of an equity curve."""

    max_drawdown: float  # positive fraction, 0.40 == -40%
    peak_date: pd.Timestamp | None
    trough_date: pd.Timestamp | None
    recovery_date: pd.Timestamp | None
    drawdown_days: float  # peak -> trough, calendar days
    recovery_days: float  # trough -> recovery, calendar days (NaN if unrecovered)


def max_drawdown(nav: pd.Series) -> DrawdownInfo:
    """Locate the deepest drawdown and its peak/trough/recovery dates."""
    if nav.empty:
        raise ValueError("max_drawdown: empty NAV series")
    if len(nav) == 1:
        only = nav.index[0]
        return DrawdownInfo(0.0, only, only, only, 0.0, 0.0)

    dd = drawdown_series(nav)
    trough_date = dd.idxmin()
    depth = -float(dd.loc[trough_date])
    if depth <= 0:
        first = nav.index[0]
        return DrawdownInfo(0.0, first, first, first, 0.0, 0.0)

    before_trough = nav.loc[:trough_date]
    # last of several equal peaks, so drawdown_days measures from the final top
    peak_value = before_trough.max()
    peak_date = before_trough[before_trough == peak_value].index[-1]
    peak_value = float(nav.loc[peak_date])

    after_trough = nav.loc[trough_date:]
    recovered = after_trough[after_trough >= peak_value]
    recovery_date = recovered.index[0] if len(recovered) else None

    return DrawdownInfo(
        max_drawdown=depth,
        peak_date=peak_date,
        trough_date=trough_date,
        recovery_date=recovery_date,
        drawdown_days=float((trough_date - peak_date).days),
        recovery_days=(
            float((recovery_date - trough_date).days)
            if recovery_date is not None
            else float("nan")
        ),
    )


def calmar_ratio(nav: pd.Series) -> float:
    """CAGR divided by the magnitude of the worst drawdown."""
    depth = max_drawdown(nav).max_drawdown
    growth = cagr(nav)
    if not math.isfinite(growth) or depth <= 0:
        return float("nan")
    return growth / depth


def rolling_return(nav: pd.Series, window: int = DEFAULT_ROLLING_WINDOW) -> pd.Series:
    """Trailing `window`-observation return as a fraction (NaNs kept at the head)."""
    if window < 1:
        raise ValueError(f"rolling_return: window must be >= 1, got {window}")
    rolled = nav / nav.shift(window) - 1.0
    rolled.name = f"rolling_{window}d_return"
    return rolled


# --------------------------------------------------------------------------- #
# monthly / yearly tables
# --------------------------------------------------------------------------- #

def monthly_returns(nav: pd.Series) -> pd.Series:
    """Month-end chained returns; the first month runs from the curve's start.

    The product of (1 + r) over all months reproduces the total return exactly.
    """
    if len(nav) < 2:
        return pd.Series(dtype=float, name="monthly_return")
    month_end = nav.resample("ME").last().dropna()
    previous = month_end.shift(1)
    previous.iloc[0] = float(nav.iloc[0])
    returns = month_end / previous - 1.0
    returns.name = "monthly_return"
    return returns.dropna()


def monthly_return_table(nav: pd.Series) -> pd.DataFrame:
    """Year x month matrix of returns (fractions) with a chained yearly total."""
    monthly = monthly_returns(nav)
    columns = list(MONTH_LABELS) + [YEAR_TOTAL_LABEL]
    if monthly.empty:
        return pd.DataFrame(columns=columns, dtype=float)

    frame = pd.DataFrame(
        {
            "year": monthly.index.year,
            "month": monthly.index.month,
            "ret": monthly.to_numpy(dtype=float),
        }
    )
    table = frame.pivot(index="year", columns="month", values="ret")
    table = table.reindex(columns=range(1, 13))
    table.columns = list(MONTH_LABELS)
    table[YEAR_TOTAL_LABEL] = table.apply(
        lambda row: float(np.prod(1.0 + row.dropna().to_numpy(dtype=float)) - 1.0)
        if row.dropna().size
        else np.nan,
        axis=1,
    )
    table.index.name = "year"
    return table.sort_index()


def monthly_hit_stats(nav: pd.Series) -> dict[str, float]:
    """Best / worst month and the share of positive months."""
    monthly = monthly_returns(nav)
    if monthly.empty:
        return {
            "n_months": 0.0,
            "best_month": float("nan"),
            "worst_month": float("nan"),
            "positive_months_pct": float("nan"),
        }
    values = monthly.to_numpy(dtype=float)
    return {
        "n_months": float(values.size),
        "best_month": float(values.max()),
        "worst_month": float(values.min()),
        "positive_months_pct": float((values > 0).mean() * 100.0),
    }


# --------------------------------------------------------------------------- #
# trade-level statistics
# --------------------------------------------------------------------------- #

TRADE_RETURN_COLUMN: Final[str] = "net_return_pct"
TRADE_R_COLUMN: Final[str] = "net_r"


@dataclass(frozen=True)
class TradeStats:
    """Aggregate statistics over a closed-trade log."""

    n_trades: int
    n_wins: int
    n_losses: int
    win_rate_pct: float
    profit_factor: float
    avg_return_pct: float
    avg_win_pct: float
    avg_loss_pct: float
    expectancy_pct: float
    best_trade_pct: float
    worst_trade_pct: float
    avg_r: float
    total_r: float
    avg_holding_days: float
    exit_reasons: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_trades": self.n_trades,
            "n_wins": self.n_wins,
            "n_losses": self.n_losses,
            "win_rate_pct": self.win_rate_pct,
            "profit_factor": self.profit_factor,
            "avg_return_pct": self.avg_return_pct,
            "avg_win_pct": self.avg_win_pct,
            "avg_loss_pct": self.avg_loss_pct,
            "expectancy_pct": self.expectancy_pct,
            "best_trade_pct": self.best_trade_pct,
            "worst_trade_pct": self.worst_trade_pct,
            "avg_r": self.avg_r,
            "total_r": self.total_r,
            "avg_holding_days": self.avg_holding_days,
            "exit_reasons": dict(self.exit_reasons),
        }


def _holding_days(trades: pd.DataFrame) -> float:
    if not {"entry_date", "exit_date"}.issubset(trades.columns):
        return float("nan")
    entry = pd.to_datetime(trades["entry_date"], errors="coerce")
    exit_ = pd.to_datetime(trades["exit_date"], errors="coerce")
    held = (exit_ - entry).dt.days.dropna()
    return float(held.mean()) if len(held) else float("nan")


def trade_stats(trades: pd.DataFrame) -> TradeStats:
    """Compute win rate, profit factor, expectancy and R stats from a trade log.

    Requires a `net_return_pct` column (percent units, 5.0 == +5%).
    """
    if not isinstance(trades, pd.DataFrame):
        raise TypeError(f"trade_stats: expected a DataFrame, got {type(trades).__name__}")
    if TRADE_RETURN_COLUMN not in trades.columns:
        raise ValueError(
            f"trade_stats: trades are missing the required '{TRADE_RETURN_COLUMN}' column; "
            f"found {sorted(trades.columns)}"
        )

    returns = pd.to_numeric(trades[TRADE_RETURN_COLUMN], errors="coerce").dropna()
    if returns.empty:
        return TradeStats(
            0, 0, 0, float("nan"), float("nan"), float("nan"), float("nan"),
            float("nan"), float("nan"), float("nan"), float("nan"),
            float("nan"), float("nan"), float("nan"), {},
        )

    wins = returns[returns > 0]
    losses = returns[returns < 0]
    gross_profit = float(wins.sum())
    gross_loss = float(-losses.sum())
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0:
        profit_factor = float("inf")
    else:
        profit_factor = float("nan")

    if TRADE_R_COLUMN in trades.columns:
        r_values = pd.to_numeric(trades[TRADE_R_COLUMN], errors="coerce").dropna()
    else:
        r_values = pd.Series(dtype=float)

    exit_reasons: dict[str, int] = {}
    if "exit_reason" in trades.columns:
        counts = trades["exit_reason"].fillna("unknown").astype(str).value_counts()
        exit_reasons = {str(k): int(v) for k, v in counts.items()}

    win_rate = float(len(wins) / len(returns))
    return TradeStats(
        n_trades=int(len(returns)),
        n_wins=int(len(wins)),
        n_losses=int(len(losses)),
        win_rate_pct=win_rate * 100.0,
        profit_factor=profit_factor,
        avg_return_pct=float(returns.mean()),
        avg_win_pct=float(wins.mean()) if len(wins) else float("nan"),
        avg_loss_pct=float(losses.mean()) if len(losses) else float("nan"),
        expectancy_pct=float(returns.mean()),
        best_trade_pct=float(returns.max()),
        worst_trade_pct=float(returns.min()),
        avg_r=float(r_values.mean()) if len(r_values) else float("nan"),
        total_r=float(r_values.sum()) if len(r_values) else float("nan"),
        avg_holding_days=_holding_days(trades),
        exit_reasons=exit_reasons,
    )


# --------------------------------------------------------------------------- #
# headline bundle
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class CurveMetrics:
    """Headline metrics for one equity curve (strategy or benchmark)."""

    label: str
    start: str
    end: str
    n_observations: int
    years: float
    total_return_pct: float
    cagr_pct: float
    ann_volatility_pct: float
    sharpe: float
    sortino: float
    max_drawdown_pct: float
    max_dd_peak: str | None
    max_dd_trough: str | None
    max_dd_recovery: str | None
    max_dd_recovery_days: float
    calmar: float
    best_month_pct: float
    worst_month_pct: float
    positive_months_pct: float
    n_months: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "start": self.start,
            "end": self.end,
            "n_observations": self.n_observations,
            "years": self.years,
            "total_return_pct": self.total_return_pct,
            "cagr_pct": self.cagr_pct,
            "ann_volatility_pct": self.ann_volatility_pct,
            "sharpe": self.sharpe,
            "sortino": self.sortino,
            "max_drawdown_pct": self.max_drawdown_pct,
            "max_dd_peak": self.max_dd_peak,
            "max_dd_trough": self.max_dd_trough,
            "max_dd_recovery": self.max_dd_recovery,
            "max_dd_recovery_days": self.max_dd_recovery_days,
            "calmar": self.calmar,
            "best_month_pct": self.best_month_pct,
            "worst_month_pct": self.worst_month_pct,
            "positive_months_pct": self.positive_months_pct,
            "n_months": self.n_months,
        }


def _iso(value: pd.Timestamp | None) -> str | None:
    return None if value is None else pd.Timestamp(value).strftime("%Y-%m-%d")


def curve_metrics(nav: pd.Series, label: str) -> CurveMetrics:
    """Compute the headline metric bundle for a single NAV curve."""
    clean = clean_nav_series(nav, name=label)
    returns = daily_returns(clean)
    dd = max_drawdown(clean)
    months = monthly_hit_stats(clean)
    return CurveMetrics(
        label=label,
        start=_iso(clean.index[0]) or "",
        end=_iso(clean.index[-1]) or "",
        n_observations=int(len(clean)),
        years=span_years(clean),
        total_return_pct=total_return(clean) * 100.0,
        cagr_pct=cagr(clean) * 100.0,
        ann_volatility_pct=annualized_volatility(returns) * 100.0,
        sharpe=sharpe_ratio(returns),
        sortino=sortino_ratio(returns),
        max_drawdown_pct=dd.max_drawdown * 100.0,
        max_dd_peak=_iso(dd.peak_date),
        max_dd_trough=_iso(dd.trough_date),
        max_dd_recovery=_iso(dd.recovery_date),
        max_dd_recovery_days=dd.recovery_days,
        calmar=calmar_ratio(clean),
        best_month_pct=months["best_month"] * 100.0,
        worst_month_pct=months["worst_month"] * 100.0,
        positive_months_pct=months["positive_months_pct"],
        n_months=int(months["n_months"]),
    )


def json_safe(value: Any) -> Any:
    """Recursively convert numpy/pandas/NaN values into strict-JSON equivalents."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, pd.Series):
        return json_safe(value.to_dict())
    if isinstance(value, pd.DataFrame):
        return {str(idx): json_safe(row.to_dict()) for idx, row in value.iterrows()}
    return value
