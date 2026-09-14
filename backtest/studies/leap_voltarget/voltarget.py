"""Zohren's sizing rule, eq. 1, applied to the champion mix.

    position_t = sigma_target / sigma_hat_t

The deck writes it for a single trend signal; the content is that **exposure is
a ratio of a wanted volatility to a measured one**, so it transplants onto a
whole book unchanged. Our engine has never been able to express it: it is
long-only and fully invested, so total exposure is pinned at 1.0 by
construction. This module unpins it.

WHAT sigma_hat IS
-----------------
An exponentially weighted (``span=60``) standard deviation of the *unlevered
blend's* daily returns, annualised by ``sqrt(252)``, then **lagged one session**.
The lag is the whole ballgame: without it, the position held through session
``t`` is scaled by a volatility estimate that already contains ``r_t``, and a
crash gets de-levered on the day it happens rather than the day after.
:func:`ex_ante_vol` shifts, and ``tests.py`` proves the shift by perturbing a
single return and checking that no leverage at or before that date moves.

WHAT THE LEVERAGE COSTS
-----------------------
Two financing worlds, both charged only on the borrowed slice ``max(L-1, 0)``:

* ``futures`` -- a NIFTY-futures overlay. The near-month rolls at a premium to
  spot; that premium *is* the interest rate, historically ~5-6%/yr on Indian
  index futures. Modelled at 5.5%/yr plus 2bps of the levered notional per
  monthly roll, plus 2bps on any change in the overlay's size.
* ``mtf`` -- broker margin-trading-facility funding, quoted flat and quoted
  high: 12%/yr. The position is real stock, so resizing it pays the real
  15bps (10 cost + 5 slippage) the engine charges everywhere else, not 2bps.

Below 1.0 the un-deployed slice ``max(1-L, 0)`` earns the 6.5% liquid-fund rate.

THE HONEST CAVEAT, STATED HERE AND NOT BURIED
---------------------------------------------
Both models scale the *blend's own return*. A real NIFTY-futures overlay does
not: it adds NIFTY beta, and this book is a concentrated momentum sleeve plus
40% gold, which NIFTY does not track. :func:`lever` therefore also supports
``overlay_returns``, which drives the levered increment off an actual index
series so the tracking error can be priced rather than assumed away.
``run.py`` reports that variant next to the idealised one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TRADING_DAYS = 252

VOL_SPAN = 60
LEVERAGE_FLOOR = 0.5
LEVERAGE_CAP = 2.0

SIGMA_TARGET_GRID: tuple[float, ...] = (0.12, 0.15, 0.18, 0.22)

CASH_RATE = 0.065

FINANCING = {
    "futures": {
        "rate": 0.055,          # 1-month rollover basis, annualised
        "resize_bps": 2.0,      # cost of changing the overlay's size
        "roll_bps": 2.0,        # paid monthly on the levered notional
        "label": "NIFTY futures overlay (5.5% basis + 2bps roll)",
    },
    "mtf": {
        "rate": 0.12,           # broker margin funding, flat
        "resize_bps": 15.0,     # real stock: 10bps cost + 5bps slippage
        "roll_bps": 0.0,        # nothing to roll
        "label": "MTF broker funding (12% flat)",
    },
}


@dataclass(frozen=True)
class LeveredResult:
    nav: pd.Series
    returns: pd.Series
    leverage: pd.Series          # exposure held INTO each session
    financing_paid: pd.Series    # per-session drag, as a fraction of NAV
    cash_earned: pd.Series
    overlay_cost: pd.Series

    @property
    def total_financing(self) -> float:
        return float(self.financing_paid.sum())


def ex_ante_vol(returns: pd.Series, span: int = VOL_SPAN) -> pd.Series:
    """Annualised EWM volatility, lagged one session so it is knowable in advance.

    ``min_periods=span`` means the first ``span`` sessions have no estimate. The
    caller decides what to do with the NaNs; :func:`leverage_path` holds
    exposure at 1.0 through them rather than guessing.
    """
    if span < 2:
        raise ValueError(f"span must be at least 2, got {span}")
    daily = returns.ewm(span=span, min_periods=span).std(bias=False)
    return (daily * np.sqrt(TRADING_DAYS)).shift(1).rename("sigma_hat")


def leverage_path(
    sigma_hat: pd.Series,
    sigma_target: float | pd.Series,
    floor: float = LEVERAGE_FLOOR,
    cap: float = LEVERAGE_CAP,
    decision_dates: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """``clip(sigma_target / sigma_hat, floor, cap)``, held into each session.

    With ``decision_dates`` the ratio is only *read* on those sessions and the
    resulting exposure is carried until the next one, which is how a book that
    rebalances monthly would actually run it. Without them the exposure moves
    every session, which is what the paper does.

    ``sigma_target`` may be a scalar or a per-session series (the walk-forward
    hands over a series that steps at each January).
    """
    if not 0.0 < floor <= cap:
        raise ValueError(f"need 0 < floor <= cap, got floor={floor}, cap={cap}")

    target = (pd.Series(float(sigma_target), index=sigma_hat.index)
              if np.isscalar(sigma_target) else pd.Series(sigma_target).reindex(sigma_hat.index))
    if target.isna().any():
        raise ValueError("sigma_target series does not cover every session")
    if (target <= 0).any():
        raise ValueError("sigma_target must be positive")

    raw = target / sigma_hat
    lev = raw.clip(lower=floor, upper=cap)
    lev = lev.where(sigma_hat.notna(), 1.0)   # warm-up: stay unlevered

    if decision_dates is not None:
        held = pd.Series(np.nan, index=sigma_hat.index)
        marks = pd.DatetimeIndex(decision_dates).intersection(sigma_hat.index)
        # Decided at the close of ``d`` on information through ``d`` -- which is
        # ``sigma_hat[d+1]``, since sigma_hat is already lagged a session --
        # executed at the close of ``d+1``, so first earning on ``d+2``.
        positions = sigma_hat.index.get_indexer(marks) + 2
        positions = positions[positions < len(sigma_hat)]
        held.iloc[positions] = lev.iloc[positions - 1].to_numpy()
        held.iloc[0] = 1.0
        lev = held.ffill()

    return lev.rename("leverage")


def lever(
    blend_returns: pd.Series,
    leverage: pd.Series,
    financing_model: str,
    roll_dates: pd.DatetimeIndex | None = None,
    cash_rate: float = CASH_RATE,
    overlay_returns: pd.Series | None = None,
) -> LeveredResult:
    """Apply exposure ``L_t`` to the book and charge for it.

    Per session, as a fraction of NAV::

        r_p = L_t * r_b - max(L_t-1, 0) * f/252 + max(1-L_t, 0) * c/252 - trading

    with ``r_b`` the blend's net return. When ``overlay_returns`` is supplied the
    borrowed slice earns that series instead of the blend::

        r_p = r_b + (L_t-1) * r_overlay - financing + cash - trading

    which is what a NIFTY-futures overlay literally delivers.
    """
    if financing_model not in FINANCING:
        raise KeyError(f"unknown financing model {financing_model!r}; "
                       f"expected one of {sorted(FINANCING)}")
    spec = FINANCING[financing_model]

    lev = leverage.reindex(blend_returns.index)
    if lev.isna().any():
        raise ValueError("leverage series does not cover every session")
    if (lev < LEVERAGE_FLOOR - 1e-12).any() or (lev > LEVERAGE_CAP + 1e-12).any():
        raise ValueError("leverage outside the clip -- build it with leverage_path")

    index = blend_returns.index
    l = lev.to_numpy(dtype=float)
    rb = blend_returns.to_numpy(dtype=float)

    borrowed = np.maximum(l - 1.0, 0.0)
    idle = np.maximum(1.0 - l, 0.0)

    financing = borrowed * (spec["rate"] / TRADING_DAYS)
    cash = idle * (cash_rate / TRADING_DAYS)

    # Resizing the overlay. The step into the first session counts: going from
    # no position to L_0 is a trade.
    resize = np.abs(np.diff(l, prepend=1.0))
    trading = resize * (spec["resize_bps"] / 1e4)

    if spec["roll_bps"] > 0.0 and roll_dates is not None:
        rolls = pd.DatetimeIndex(roll_dates).intersection(index)
        at = index.get_indexer(rolls)
        trading[at] += np.abs(l[at] - 1.0) * (spec["roll_bps"] / 1e4)

    if overlay_returns is None:
        gross = l * rb
    else:
        ro = overlay_returns.reindex(index)
        if ro.isna().any():
            raise ValueError("overlay_returns does not cover every session")
        gross = rb + (l - 1.0) * ro.to_numpy(dtype=float)

    net = gross - financing + cash - trading
    nav = np.cumprod(1.0 + net)

    return LeveredResult(
        nav=pd.Series(nav, index=index, name="nav"),
        returns=pd.Series(net, index=index, name="ret"),
        leverage=pd.Series(l, index=index, name="leverage"),
        financing_paid=pd.Series(financing, index=index, name="financing"),
        cash_earned=pd.Series(cash, index=index, name="cash_earned"),
        overlay_cost=pd.Series(trading, index=index, name="overlay_cost"),
    )
