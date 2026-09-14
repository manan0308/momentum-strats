"""The unlevered champion mix, built once, from three daily series.

The book is the ``primary`` anchor of ``results/reports/ML_MIX_TIMER_REPORT.md`` §"The
anchor": **55% equity / 40% gold / 5% cash**, rebalanced monthly with drift in
between.

| sleeve | source | note |
|---|---|---|
| ``equity`` | ``backtest/outputs/wf_rotate3/equity_curve.csv`` | Keep-Winners Rotation, blind walk-forward OOS, already net of 10bps + 5bps slippage inside the engine |
| ``gold``   | ``ETF_GOLDBEES`` close from ``data/db/indices.parquet`` | |
| ``cash``   | -- | 6.5%/yr simple, accrued per session (liquid fund) |

Two departures from ``backtest/studies/ml_mix_timer`` worth stating, because the
baseline numbers here will not tie out to that report to the last basis point:

1. **Cash earns 6.5%, not 0%.** The leverage question is a financing question,
   so the opportunity cost of un-deployed rupees has to be real or the whole
   comparison is rigged.
2. **The curve starts 2017-02-01, not 2017-01-02.** ``wf_rotate3`` prints NAV
   1.0 for its first 20 sessions -- it is flat until its first monthly entry.
   Twenty sessions of manufactured zero variance would depress the very first
   ``sigma_hat`` readings, so the study starts at the first session on which the
   equity sleeve is actually live.

Timing follows ``backtest/README.md`` §1 (PORTFOLIO mode): targets are decided
at the close of the last session of a month and executed at the **next** close.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
OUTPUTS = REPO / "backtest" / "outputs"
INDICES = REPO / "data" / "db" / "indices.parquet"

EQUITY_DIR = "wf_rotate3"
GOLD_INDEX = "ETF_GOLDBEES"
BENCH_INDEX = "NIFTY500"

SLEEVES: tuple[str, ...] = ("equity", "gold", "cash")
CHAMPION_WEIGHTS: dict[str, float] = {"equity": 0.55, "gold": 0.40, "cash": 0.05}

TRADING_DAYS = 252
CASH_RATE = 0.065          # liquid fund, simple annual
BLEND_COST_BPS = 10.0      # house convention, per side on traded notional

# Walk-forward geometry. Training starts with the curve; the blind window opens
# on 2020-01-01 and nothing selected on data after a fold's December touches it.
TRAIN_START = pd.Timestamp("2017-01-01")
BLIND_START = pd.Timestamp("2020-01-01")


@dataclass(frozen=True)
class Blend:
    """The unlevered 55/40/5 book plus the pieces it was made of."""

    nav: pd.Series               # (T,) unlevered NAV, capital 1.0 the session before
    returns: pd.Series           # (T,) net daily returns of the book
    sleeve_returns: pd.DataFrame  # (T, 3) raw daily returns of each sleeve
    weights: pd.DataFrame        # (T, 3) drifted weights held into each session
    turnover: pd.Series          # (T,) traded notional as a fraction of NAV
    benchmark: pd.Series         # (T,) NIFTY500 daily returns, same calendar

    @property
    def dates(self) -> pd.DatetimeIndex:
        return pd.DatetimeIndex(self.nav.index)


def _load_equity_curve() -> pd.Series:
    path = OUTPUTS / EQUITY_DIR / "equity_curve.csv"
    if not path.exists():
        raise FileNotFoundError(f"missing equity curve: {path}")
    frame = pd.read_csv(path, parse_dates=["date"])
    nav = frame.set_index("date")["nav"].astype(float).sort_index()
    if not np.isfinite(nav.to_numpy()).all() or (nav <= 0).any():
        raise ValueError(f"bad NAV in {path}")
    return nav


def _load_index_close(name: str) -> pd.Series:
    frame = pd.read_parquet(INDICES, columns=["index_name", "date", "close"])
    sub = frame[frame["index_name"] == name]
    if sub.empty:
        raise KeyError(f"index {name!r} not in {INDICES}")
    close = sub.set_index("date")["close"].astype(float).sort_index()
    close = close[~close.index.duplicated(keep="last")]
    if (close <= 0).any():
        raise ValueError(f"non-positive close in {name!r}")
    return close


def sleeve_returns() -> tuple[pd.DataFrame, pd.Series]:
    """Daily returns of (equity, gold, cash) on the equity curve's calendar."""
    equity_nav = _load_equity_curve()
    equity = equity_nav.pct_change().dropna()

    live = equity[equity != 0.0]
    if live.empty:
        raise ValueError("equity curve never moves")
    equity = equity.loc[live.index[0]:]

    gold_close = _load_index_close(GOLD_INDEX)
    bench_close = _load_index_close(BENCH_INDEX)

    calendar = pd.DatetimeIndex(equity.index)
    missing = calendar.difference(gold_close.index)
    if len(missing):
        raise ValueError(f"{GOLD_INDEX} is missing {len(missing)} equity-curve sessions, "
                         f"first {missing[0].date()}")

    gold = gold_close.reindex(gold_close.index.union(calendar)).ffill().reindex(calendar)
    gold = gold.pct_change()
    bench = bench_close.reindex(bench_close.index.union(calendar)).ffill().reindex(calendar)
    bench = bench.pct_change()

    # The first session of the window has no prior close inside the window; take
    # the return from the last close at or before it in the full series.
    for series, close in ((gold, gold_close), (bench, bench_close)):
        prior = close.loc[:calendar[0]]
        if len(prior) >= 2:
            series.iloc[0] = float(close.loc[calendar[0]] / prior.iloc[-2] - 1.0)
        else:
            series.iloc[0] = 0.0

    cash = pd.Series(CASH_RATE / TRADING_DAYS, index=calendar, name="cash")
    frame = pd.DataFrame({"equity": equity, "gold": gold, "cash": cash})
    if frame.isna().any().any():
        raise ValueError("NaN in sleeve returns after alignment")
    return frame, bench.rename("benchmark")


def rebalance_decision_dates(calendar: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last session of each month, excluding the last session of the window.

    A decision on the final session could never be executed, so it is dropped
    rather than silently ignored.
    """
    marks = pd.Series(calendar, index=calendar).groupby(
        [calendar.year, calendar.month]).max()
    dates = pd.DatetimeIndex(sorted(marks.to_numpy()))
    return dates[dates < calendar[-1]]


def build_blend(
    weights: dict[str, float] | None = None,
    cost_bps: float = BLEND_COST_BPS,
) -> Blend:
    """Simulate the monthly-rebalanced, drift-aware 55/40/5 book.

    Day-by-day on purpose. The whole study is 2,340 sessions of arithmetic; a
    loop anyone can read beats a vectorisation nobody audits.
    """
    target = dict(CHAMPION_WEIGHTS if weights is None else weights)
    if abs(sum(target.values()) - 1.0) > 1e-9:
        raise ValueError(f"weights must sum to 1.0, got {sum(target.values()):.6f}")
    if any(w < 0.0 for w in target.values()):
        raise ValueError("weights must be non-negative")

    rets, bench = sleeve_returns()
    calendar = pd.DatetimeIndex(rets.index)
    names = list(rets.columns)
    target_vec = np.array([target[n] for n in names], dtype=float)

    decisions = set(rebalance_decision_dates(calendar))
    cost_rate = cost_bps / 1e4
    r = rets.to_numpy(dtype=float)

    n = len(calendar)
    nav = np.ones(n + 1)
    held = target_vec.copy()                    # rupee value of each sleeve, NAV=1
    weights_held = np.zeros((n, len(names)))    # weights carried INTO session t
    net = np.zeros(n)
    turnover = np.zeros(n)

    # The opening purchase is a real trade and pays for itself. Capital is 1.0
    # the session before the window opens, so the entry cost lands in the first
    # session's return rather than silently rebasing the curve.
    opening_cost = float(np.abs(target_vec).sum()) * cost_rate
    held = held * (1.0 - opening_cost)
    nav[0] = 1.0

    rebalance_next = False
    for t in range(n):
        weights_held[t] = held / held.sum()
        held = held * (1.0 + r[t])
        value = float(held.sum())

        if rebalance_next:
            wanted = target_vec * value
            traded = float(np.abs(wanted - held).sum())
            cost = traded * cost_rate
            turnover[t] = traded / value
            value -= cost
            held = target_vec * value
        rebalance_next = calendar[t] in decisions

        net[t] = value / nav[t] - 1.0
        nav[t + 1] = value

    return Blend(
        nav=pd.Series(nav[1:], index=calendar, name="nav"),
        returns=pd.Series(net, index=calendar, name="ret"),
        sleeve_returns=rets,
        weights=pd.DataFrame(weights_held, index=calendar, columns=names),
        turnover=pd.Series(turnover, index=calendar, name="turnover"),
        benchmark=bench,
    )
