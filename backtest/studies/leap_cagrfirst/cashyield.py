"""Pay the idle cash a liquid-fund rate instead of 0%.

THE PROBLEM THIS FIXES
----------------------
``engine.run_portfolio_backtest`` holds every un-deployed rupee at 0%. That is a
real understatement, and it is not evenly spread: it costs a fully-invested book
nothing and a book that sits 37% in cash — which is where the Bull-Score family
lived, at 63% average exposure — roughly 2.4 points of CAGR a year. Comparing
those two families on CAGR while one of them is silently taxed is not a fair
comparison, and `wf_regime_stack`'s honesty note already flagged it.

THE FIX
-------
Post-hoc on the exposure series rather than inside the NAV loop. The engine
records ``exposure_t`` = the invested fraction at the close of session ``t``, and
applies session ``t+1``'s market move to exactly that book, so the idle fraction
earning interest across the gap into ``t+1`` is ``1 - exposure_t``:

    r_adj[t] = r[t] + (1 - exposure[t-1]) * ((1 + y) ** (days[t] / 365.25) - 1)

Accrual is on **calendar** days, not sessions, because a liquid fund's NAV moves
over a weekend and a stock's does not.

WHY POST-HOC IS THE RIGHT CALL HERE, NOT JUST THE EASY ONE
----------------------------------------------------------
The alternative is a ``cash_yield`` field on ``PortfolioConfig``. It would give
the same arithmetic — the engine's cash is a passive residual that never changes
a holding — but it changes a struct every walk-forward in the repo constructs,
so every other family's numbers would have to be re-verified as unchanged before
any of this could be trusted. The adjustment here reads ``result.exposure``,
touches nothing shared, and is exact up to one deliberate approximation: at a
rebalance the cash freed or spent moves at the close, and this credits the day at
the *pre*-rebalance exposure. That is the conservative side of the rounding on a
book that is increasing exposure, and it is worth well under a basis point a year.

Because the adjusted curve is what the fold selector sees, a run with cash yield
on also *chooses* its parameters as a trader with a liquid fund would have — the
selection is not done on a 0% book and then repriced afterwards.
"""

from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

CALENDAR_DAYS_PER_YEAR: Final[float] = 365.25
# A rupee liquid fund over 2017-2026 returned roughly 6-7% before tax; 6.5% is
# the round number in the middle and is used unchanged across every run here.
DEFAULT_CASH_YIELD: Final[float] = 0.065


def apply_cash_yield(nav: pd.Series, exposure: pd.Series, annual_rate: float) -> pd.Series:
    """Credit ``1 - exposure`` of the book with ``annual_rate``, compounded daily.

    Returns ``nav`` unchanged when the rate is zero, so a run can switch the fix
    on and off without a second code path.
    """
    if annual_rate == 0.0:
        return nav
    if annual_rate < 0.0:
        raise ValueError("cash yield must be >= 0")
    if len(nav) < 2:
        return nav
    aligned = pd.Series(exposure).reindex(nav.index)
    if aligned.isna().any():
        raise ValueError("exposure series does not cover every NAV session")

    returns = nav.pct_change().fillna(0.0)
    idle = (1.0 - aligned.shift(1).fillna(0.0)).clip(lower=0.0, upper=1.0)
    days = nav.index.to_series().diff().dt.days.fillna(0.0).to_numpy(dtype=float)
    accrual = np.power(1.0 + annual_rate, days / CALENDAR_DAYS_PER_YEAR) - 1.0

    adjusted = (1.0 + returns.to_numpy() + idle.to_numpy() * accrual).cumprod()
    return pd.Series(adjusted * float(nav.iloc[0]), index=nav.index, name=nav.name)
