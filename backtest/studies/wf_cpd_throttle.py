#!/usr/bin/env python3
"""The changepoint detector as an exposure throttle, with hysteresis and dwell.

    python3 studies/wf_cpd_throttle.py --book rotation  --out outputs/wf_cpd_throttle/rotation
    python3 studies/wf_cpd_throttle.py --book mom_lowvol --out outputs/wf_cpd_throttle/mom_lowvol
    python3 studies/wf_cpd_throttle.py --book rotation --signed --out outputs/wf_cpd_throttle/rotation_signed

``--signed`` is the §8 follow-up: arm only when the underlying mean shift is
NEGATIVE, leaving the severity, its thresholds and the grid untouched so the
signed run's throttled sessions are a strict subset of the unsigned run's. It
repairs the mom_lowvol spread inversion, Covid and the selection-metric
fragility, and does not repair 2022 - the sign is computed from the same two
windows as the severity, so it is equally lagged and at turning points reports
the move that has already happened. See ``results/reports/CPD_THROTTLE_REPORT.md`` §8.

WHY THIS EXISTS
---------------
``results/reports/LEAP_FASTREV_REPORT.md`` §5 measured two things about the cheap
changepoint score on the NIFTY 500 and they point in opposite directions:

* the detector carries real information - after the gate fires, the slow
  rotation book earns **-5.1% annualised** over the next session, against
  **+17.7%** when it has not fired, and the episodes it found unsupervised are
  Covid to the week, the 2018 midcap unwind and the 2022 bear;
* the obvious way to trade that - flip the book to cash whenever the gate is
  high - produced **6.49% CAGR at -53.8%** against the baseline's 18.48% /
  -37.6%, because 255 exposure switches in 9.5 years is whipsaw. The gate stays
  high into the rebound, so the naive overlay sells the bottom and buys higher.

That report's closing recommendation was to keep the score and change the
prescription: size it as an **exposure throttle** with **hysteresis** (the level
that turns risk off is stricter than the one that turns it back on) and a
**minimum dwell** (a state has to survive N consecutive sessions before it is
believed). This module is that study.

THE THROTTLE
------------
One state machine over the trading calendar, run once from ``--train-start``
forward so a fold that opens mid-crash knows it opened mid-crash:

    FULL       -> exposure 1.0
    THROTTLED  -> exposure E_LOW

    FULL      -> THROTTLED  after ``d_on``  consecutive sessions with
                            severity > the trailing ``q_on``  quantile
    THROTTLED -> FULL       after ``d_off`` consecutive sessions with
                            severity < the trailing ``q_off`` quantile

``q_off < q_on`` is the hysteresis: the band between the two thresholds changes
nothing, so a severity oscillating around one level cannot flip the book. The
dwell is a consequence of the counter rather than a separate rule - the
``d_off`` counter is reset on entry, so THROTTLED always lasts at least
``d_off`` sessions and FULL always lasts at least ``d_on``.

Both thresholds are TRAILING quantiles of the severity's own history
(``CPD_THRESHOLD_WINDOW`` sessions, ``CPD_THRESHOLD_MIN_PERIODS`` minimum), not
fixed numbers: the tanh score's scale moves with the volatility regime, so a
constant cut chosen on 2014-2016 would fire on a different fraction of 2021 by
construction. Until the trailing window has warmed up there is no threshold and
the machine stays FULL - the gate cannot fire on evidence it does not have.

WHAT IS FROZEN AND WHAT IS SEARCHED
-----------------------------------
Frozen, because they are the hypothesis rather than fitted numbers:

* the changepoint statistic itself (``leap_fastrev.sleeves.cpd_score``, adapted
  from ``strategies/columbia/code/tft.py::_cpd_score``) at a **63-session**
  lookback - the report showed the 21-session version produces only two
  episodes of >= 8 sessions in the whole blind window, so it is too twitchy to
  throttle on, and re-searching the lookback here would be re-using the blind
  window's own verdict;
* both equity books. The rotation book is ``wf_rotate3``'s walk-forward winner
  ``keep_rank=40, max_keep=5, book=10``, monthly; the ``mom_lowvol`` book is
  ``wf_csmom_variants``' pinned ``top_n=8, vol_split=median``, monthly. Neither
  is re-tuned, so every difference in this study is the throttle's;
* ``d_off = 10`` sessions and ``q_off = q_on - 0.15``, which fix the shape of
  the hysteresis so the grid searches its severity rather than its geometry;
* the cash rate on the freed exposure, 6.5%/yr.

Searched per fold, on the training window only:

* ``q_on`` in {0.85, 0.92} - how extreme a break has to be;
* ``e_low`` in {0.5, 0.0} - throttle to half, or all the way to cash;
* ``d_on`` in {3, 5} sessions - how long it has to persist.

**Plus the no-throttle cell** (exposure pinned at 1.0), which is in the grid on
purpose: a fold that prefers the unthrottled book is allowed to say so, and how
often it does is one of the results.

HOW THE OVERLAY IS PRICED
-------------------------
The book is simulated ONCE over the whole span by the portfolio engine, with
real Groww costs and slippage on its own rotation, and the throttle is applied
to its daily net returns:

    r(t) = E(t) * r_book(t) + (1 - E(t)) * r_cash - |E(t) - E(t-1)| * switch_bps

This is exact rather than approximate for the book's own friction. The engine's
net return is ``r_gross - c`` where ``c`` is proportional to the book's size, so
``E * r_net = E * r_gross - E * c`` charges exactly the costs a half-size book
would have paid. Two second-order effects are left out and both flatter the
throttle, so the numbers below are if anything generous to it: Groww's flat
per-order components (₹20 brokerage cap, ₹20 DP) are a larger share of a
smaller order, worth roughly 20 bps/yr of extra drag at ``e_low = 0.5``; and the
switch cost is charged at a flat ``--switch-cost-bps`` per unit of exposure
moved rather than through the itemised model.

Modelling the book as a fund that keeps rotating while it holds none of our
capital is the same convention ``wf_regime_stack`` uses, and it is the
conservative one: coming back after a crash buys the names that rank well
*then*, not the pre-crash leaders.

NO-LOOKAHEAD
------------
The severity at ``t`` is built from index returns through ``t`` and the state
machine reads it at ``t``; the exposure that state implies is applied to the
return of ``t + 1``. That one-session lag is the same alignment
``gate_audit.py`` calls "tradable", and it is enforced in one place
(``exposure_path``) rather than trusted at each call site.

DELIBERATE DEVIATION FROM THE HOUSE PROTOCOL, FLAGGED
-----------------------------------------------------
The other walk-forwards restart each fold flat, because each fold trades a
different parameter set and a carried book would smear them together. Here the
book carries no fold-dependent parameters at all - only the throttle does - so
the book is one continuous simulation and only the overlay is walked forward.
The consequence is that the unthrottled baseline quoted here is the FROZEN book
run continuously, which is not bit-identical to the leaderboard's ``wf_rotate3``
row (18.48%): that one re-selects among twelve combos each year and pays a
restart round trip per fold. Both numbers are reported. The comparison this
study actually makes - throttled against unthrottled - uses the same book on the
same sessions, so it is unaffected.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices, point-in-time Nifty 500 membership,
a >= 1cr/63d turnover screen, Groww costs and 5bps slippage. The changepoint
score reads ``data/indices/NIFTY500.csv``.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

_BACKTEST_DIR = _bootstrap.BACKTEST
for _p in (str(_bootstrap.STUDIES / "leap_fastrev"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from data_api import (  # noqa: E402
    EQUITIES_CSV_DIR,
    OhlcvStore,
    Universe,
    UniverseSpec,
    load_index,
    load_pit_membership,
)
from engine import (  # noqa: E402
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
)
from research_protocol import DEFAULT_PROTOCOL, validate_research_cli_args  # noqa: E402
from wf_csmom_variants import (  # noqa: E402
    FeatureCache,
    MomLowVolParams,
    mom_lowvol_weights,
)
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _round_metrics,
    fold_edges,
    load_pit_price_store,
)
from wf_rotate3 import Rotate3Params, ScoreCache, rotate3_weight_fn  # noqa: E402

from leap_fastrev.sleeves import (  # noqa: E402
    CPD_THRESHOLD_MIN_PERIODS,
    CPD_THRESHOLD_WINDOW,
    cpd_score,
)

BENCHMARK_INDEX: Final[str] = "NIFTY500"
CPD_LOOKBACK: Final[int] = 63  # frozen; 21 is too twitchy to throttle on
TRADING_DAYS: Final[float] = 252.0
SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")
BOOKS: Final[tuple[str, ...]] = ("rotation", "mom_lowvol")

# The frozen books. Neither is re-tuned anywhere in this module.
ROTATION_PARAMS: Final[Rotate3Params] = Rotate3Params(keep_rank=40, max_keep=5, book=10)
MOM_LOWVOL_PARAMS: Final[MomLowVolParams] = MomLowVolParams(top_n=8, vol_split="median")


# --------------------------------------------------------------------------- #
# throttle parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ThrottleParams:
    """One point of the throttle grid. ``enabled=False`` is the no-throttle cell."""

    enabled: bool
    q_on: float = 0.85
    e_low: float = 0.5
    d_on: int = 3
    d_off: int = 10
    q_gap: float = 0.15

    def __post_init__(self) -> None:
        if not self.enabled:
            return
        if not 0.0 < self.q_on < 1.0:
            raise ValueError("q_on must be in (0, 1)")
        if not 0.0 <= self.e_low <= 1.0:
            raise ValueError("e_low must be in [0, 1]")
        if self.d_on < 1 or self.d_off < 1:
            raise ValueError("d_on and d_off must be >= 1")
        if not 0.0 < self.q_off < self.q_on:
            raise ValueError("q_off must be positive and below q_on (that is the hysteresis)")

    @property
    def q_off(self) -> float:
        return round(self.q_on - self.q_gap, 10)

    @property
    def label(self) -> str:
        if not self.enabled:
            return "no_throttle"
        return f"q{self.q_on:g}_e{self.e_low:g}_don{self.d_on}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "throttle": bool(self.enabled),
            "q_on": float(self.q_on) if self.enabled else None,
            "q_off": float(self.q_off) if self.enabled else None,
            "e_low": float(self.e_low) if self.enabled else None,
            "d_on": int(self.d_on) if self.enabled else None,
            "d_off": int(self.d_off) if self.enabled else None,
        }


def build_grid(
    q_on: list[float], e_low: list[float], d_on: list[int], d_off: int, q_gap: float
) -> list[ThrottleParams]:
    """The throttle grid, with the no-throttle cell FIRST so ties fall to it.

    A tie between "do nothing" and "trade" should be resolved toward doing
    nothing, and ``max`` keeps the first of equal values.
    """
    combos = [ThrottleParams(enabled=False)]
    combos += [
        ThrottleParams(enabled=True, q_on=float(q), e_low=float(e), d_on=int(d),
                       d_off=int(d_off), q_gap=float(q_gap))
        for q, e, d in itertools.product(q_on, e_low, d_on)
    ]
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# the changepoint severity and its trailing thresholds
# --------------------------------------------------------------------------- #
def cpd_shift(returns: pd.Series, lookback: int) -> pd.Series:
    """The SIGNED numerator of ``cpd_score``: ``mean_recent - mean_older``.

    ``cpd_score`` takes the absolute value of exactly this quantity before
    squashing it, which is why it cannot tell a crash from a melt-up. Recomputed
    here with identical windows so the sign attaches to the same statistic the
    severity is measuring rather than to a differently-lagged proxy.
    """
    if lookback < 4:
        raise ValueError("cpd lookback must be >= 4")
    half = lookback // 2
    return returns.rolling(half).mean() - returns.shift(half).rolling(half).mean()


class SeverityModel:
    """Changepoint severity on the index plus a trailing quantile per level.

    Precomputed once over the whole calendar. Every rolling window ends at
    ``t``, so nothing here can see forward; the state machine that reads it adds
    the execution lag.

    ``signed=True`` is the direction filter: the severity, its thresholds and
    therefore the whole grid are left exactly as they are, and the only change
    is that the arming condition additionally requires the underlying mean shift
    to be NEGATIVE. Keeping the thresholds on the absolute severity's own
    history is deliberate - it makes the signed run's episodes a strict subset
    of the unsigned run's, so "how many episodes survive the sign filter" is a
    well-posed question rather than a comparison of two different gates.

    The disarming condition is left alone. A state that has to survive ``d_off``
    calm sessions to end is already the conservative choice, and making an
    upward shift disarm the throttle immediately would be a second change
    bundled into the same run.
    """

    def __init__(self, index_close: pd.Series, calendar: pd.DatetimeIndex,
                 lookback: int = CPD_LOOKBACK, signed: bool = False) -> None:
        self.calendar = pd.DatetimeIndex(calendar)
        close = pd.Series(index_close).dropna().sort_index()
        # Reindexing onto the equity calendar BEFORE differencing keeps the
        # severity on the same session grid as the book it throttles; an index
        # holiday the equity panel traded would otherwise shift every window.
        close = close.reindex(self.calendar.union(close.index)).ffill().reindex(self.calendar)
        self.index_close = close
        returns = close.pct_change()
        self.severity = cpd_score(returns, lookback)
        self.shift = cpd_shift(returns, lookback)
        self.signed = bool(signed)
        self.lookback = int(lookback)
        self._thresholds: dict[float, pd.Series] = {}

    @property
    def down(self) -> pd.Series:
        """Sessions whose trailing mean shift is negative. All-True when unsigned.

        An unknown shift is False rather than True: with ``signed=True`` a
        session whose direction cannot be established must not arm the throttle,
        for the same reason the warm-up does not.
        """
        if not self.signed:
            return pd.Series(True, index=self.calendar)
        return (self.shift.reindex(self.calendar) < 0.0).fillna(False)

    def threshold(self, quantile: float) -> pd.Series:
        key = round(float(quantile), 10)
        if key not in self._thresholds:
            self._thresholds[key] = self.severity.rolling(
                CPD_THRESHOLD_WINDOW, min_periods=CPD_THRESHOLD_MIN_PERIODS
            ).quantile(key)
        return self._thresholds[key]


def throttle_state(model: SeverityModel, params: ThrottleParams) -> pd.Series:
    """Per-session THROTTLED flag, decided with information available AT ``t``.

    The two counters are reset on every transition, which is what makes the
    dwell a property of the machine rather than an extra rule: THROTTLED cannot
    end before ``d_off`` sessions have passed and FULL cannot end before
    ``d_on`` have.

    A session whose severity or threshold is unknown (the warm-up) resets both
    counters. Missing evidence must not accumulate toward either decision.
    """
    if not params.enabled:
        return pd.Series(False, index=model.calendar)

    severity = model.severity.reindex(model.calendar).to_numpy(dtype=float)
    on_level = model.threshold(params.q_on).reindex(model.calendar).to_numpy(dtype=float)
    off_level = model.threshold(params.q_off).reindex(model.calendar).to_numpy(dtype=float)
    down = model.down.reindex(model.calendar).fillna(False).to_numpy(dtype=bool)

    flags = np.zeros(len(model.calendar), dtype=bool)
    throttled = False
    count_on = 0
    count_off = 0
    for i in range(len(model.calendar)):
        s = severity[i]
        known = np.isfinite(s)
        if known and np.isfinite(on_level[i]) and s > on_level[i] and down[i]:
            count_on += 1
        else:
            count_on = 0
        if known and np.isfinite(off_level[i]) and s < off_level[i]:
            count_off += 1
        else:
            count_off = 0
        if throttled:
            if count_off >= params.d_off:
                throttled = False
                count_on = 0
        elif count_on >= params.d_on:
            throttled = True
            count_off = 0
        flags[i] = throttled
    return pd.Series(flags, index=model.calendar)


def exposure_path(model: SeverityModel, params: ThrottleParams) -> pd.Series:
    """Exposure to apply to each session's return: the state as of ``t - 1``.

    This is the only place the execution lag is applied. The first session of
    the calendar has no prior state and gets 1.0, which is the flat start every
    walk-forward in the repo assumes.
    """
    level = pd.Series(1.0, index=model.calendar)
    level[throttle_state(model, params).to_numpy()] = params.e_low if params.enabled else 1.0
    return level.shift(1).fillna(1.0)


# --------------------------------------------------------------------------- #
# the overlay arithmetic
# --------------------------------------------------------------------------- #
def overlay_returns(
    book_returns: pd.Series,
    exposure: pd.Series,
    cash_annual: float,
    switch_cost_bps: float,
    prior_exposure: float = 1.0,
) -> pd.Series:
    """Throttled daily returns: book at ``E``, the rest in cash, switches charged."""
    e = exposure.reindex(book_returns.index).astype(float)
    if e.isna().any():
        raise ValueError("exposure is undefined on some session the book traded")
    previous = e.shift(1)
    previous.iloc[0] = prior_exposure
    cash_daily = (1.0 + cash_annual) ** (1.0 / TRADING_DAYS) - 1.0
    turnover = (e - previous).abs()
    return (
        e * book_returns
        + (1.0 - e) * cash_daily
        - turnover * switch_cost_bps / 1e4
    )


def to_nav(returns: pd.Series) -> pd.Series:
    """A NAV starting at 1.0 one session before the first return."""
    if returns.empty:
        raise ValueError("no returns to compound")
    nav = (1.0 + returns).cumprod()
    first = returns.index[0] - pd.Timedelta(days=1)
    return pd.concat([pd.Series([1.0], index=[first]), nav]).sort_index()


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


# --------------------------------------------------------------------------- #
# the frozen books
# --------------------------------------------------------------------------- #
def run_book(
    book: str,
    store: OhlcvStore,
    universe: Universe,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
) -> pd.Series:
    """One continuous simulation of the frozen book over ``[start, end]``."""
    if book == "rotation":
        params: Any = ROTATION_PARAMS
        top_n = ROTATION_PARAMS.book
        weight_fn = rotate3_weight_fn(ROTATION_PARAMS, ScoreCache())
        label = f"rotate3_{ROTATION_PARAMS.label}"
    elif book == "mom_lowvol":
        params = MOM_LOWVOL_PARAMS
        top_n = MOM_LOWVOL_PARAMS.top_n
        cache = FeatureCache()

        def weight_fn(view):  # type: ignore[misc]
            features = cache.features(view)
            if features.empty:
                return pd.Series(dtype=float)
            return mom_lowvol_weights(features, MOM_LOWVOL_PARAMS)

        label = f"mom_lowvol_{MOM_LOWVOL_PARAMS.label}"
    else:
        raise ValueError(f"unknown book {book!r}; expected one of {BOOKS}")

    cfg = PortfolioConfig(
        strategy=label,
        rebalance=settings.rebalance,
        top_n=top_n,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, start, end,
        weight_fn=weight_fn,
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    print(f"  book {book} ({params.label}): "
          f"{result.nav.index[0].date()} -> {result.nav.index[-1].date()}, "
          f"CAGR {_metric(result.nav, 'cagr_pct'):.2f}%")
    return pd.Series(result.nav)


# --------------------------------------------------------------------------- #
# diagnostics
# --------------------------------------------------------------------------- #
def episodes(flags: pd.Series, min_sessions: int = 1) -> pd.DataFrame:
    """Contiguous runs of ``True`` as ``(start, end, sessions)`` rows."""
    frame = pd.DataFrame({"flag": flags.astype(bool)})
    frame["block"] = (frame["flag"] != frame["flag"].shift()).cumsum()
    runs = (
        frame[frame["flag"]]
        .reset_index(names="date")
        .groupby("block")
        .agg(start=("date", "min"), end=("date", "max"), sessions=("date", "size"))
    )
    return runs[runs["sessions"] >= min_sessions].sort_values("start").reset_index(drop=True)


def episode_table(
    exposure: pd.Series, book_returns: pd.Series, throttled_returns: pd.Series
) -> pd.DataFrame:
    """What each throttled stretch cost or saved, in the book's own returns."""
    rows: list[dict[str, Any]] = []
    for row in episodes(exposure < 1.0).itertuples():
        window = slice(row.start, row.end)
        book = float((1.0 + book_returns.loc[window]).prod() - 1.0)
        throttled = float((1.0 + throttled_returns.loc[window]).prod() - 1.0)
        rows.append({
            "start": str(pd.Timestamp(row.start).date()),
            "end": str(pd.Timestamp(row.end).date()),
            "sessions": int(row.sessions),
            "exposure": round(float(exposure.loc[window].mean()), 3),
            "book_return_pct": round(book * 100.0, 2),
            "throttled_return_pct": round(throttled * 100.0, 2),
            "saved_pp": round((throttled - book) * 100.0, 2),
        })
    return pd.DataFrame(rows)


def yearly_table(book: pd.Series, throttled: pd.Series, exposure: pd.Series) -> pd.DataFrame:
    """Calendar-year returns for both curves, plus how throttled the year was."""
    frame = pd.DataFrame({"book": book, "throttled": throttled, "exposure": exposure}).dropna()
    out = frame.groupby(frame.index.year).agg(
        book_pct=("book", lambda s: (1.0 + s).prod() - 1.0),
        throttled_pct=("throttled", lambda s: (1.0 + s).prod() - 1.0),
        sessions=("book", "size"),
        throttled_sessions=("exposure", lambda s: int((s < 1.0).sum())),
        exposure_avg=("exposure", "mean"),
    )
    out["book_pct"] = (out["book_pct"] * 100.0).round(2)
    out["throttled_pct"] = (out["throttled_pct"] * 100.0).round(2)
    out["diff_pp"] = (out["throttled_pct"] - out["book_pct"]).round(2)
    out["throttled_share_pct"] = (
        out["throttled_sessions"] / out["sessions"] * 100.0
    ).round(1)
    out["exposure_avg"] = out["exposure_avg"].round(3)
    return out.reset_index(names="year")


def switch_count(exposure: pd.Series) -> int:
    """Sessions on which the exposure level changed."""
    return int((exposure.diff().abs() > 1e-12).sum())


def constant_control(
    book_returns: pd.Series, average_exposure: float, cash_annual: float
) -> dict[str, Any]:
    """The same average exposure held CONSTANTLY, which is the control that matters.

    A throttle that spends a third of its life at half weight is also, on
    average, a smaller book - and a smaller book has a smaller drawdown whether
    or not its timing is any good. Holding ``average_exposure`` every session
    with the balance in cash strips the timing out and leaves only the sizing,
    so the honest claim for the throttle is whatever it earns ABOVE this line,
    not above the fully-invested book. No switch cost is charged here because a
    constant exposure never switches.
    """
    flat = pd.Series(average_exposure, index=book_returns.index)
    nav = to_nav(overlay_returns(book_returns, flat, cash_annual, 0.0,
                                 prior_exposure=average_exposure))
    return {"exposure": round(float(average_exposure), 4), **_round_metrics(nav)}


def paired_fold_test(diffs: list[float]) -> dict[str, Any]:
    """Mean and t-statistic of the per-fold throttled-minus-book difference.

    Ten folds is a small sample and the house convention is to read |t| < 2 as
    noise rather than as a small effect.
    """
    values = np.array([d for d in diffs if np.isfinite(d)], dtype=float)
    if len(values) < 2:
        return {"n_folds": int(len(values)), "mean_pp": None, "t_stat": None}
    std = float(values.std(ddof=1))
    t = float(values.mean() / (std / np.sqrt(len(values)))) if std > 0.0 else float("nan")
    return {
        "n_folds": int(len(values)),
        "mean_pp": round(float(values.mean()), 3),
        "std_pp": round(std, 3),
        "t_stat": None if not np.isfinite(t) else round(t, 3),
    }


def forward_spread(book_returns: pd.Series, state: pd.Series) -> dict[str, Any]:
    """Annualised book return the session AFTER the gate is high, versus low.

    This is the ``gate_audit.py`` "tradable" alignment, recomputed here on the
    throttle's own state (which is the dwell-filtered version of the raw gate)
    so the study can say whether the filtering kept the information or ate it.
    """
    lagged = state.reindex(book_returns.index).shift(1).astype(object).fillna(False).astype(bool)

    def annualised(mask: pd.Series) -> float | None:
        picked = book_returns[mask.to_numpy()]
        if len(picked) < 2:
            return None
        return round(float((1.0 + picked).prod() ** (TRADING_DAYS / len(picked)) - 1.0) * 100.0, 2)

    return {
        "sessions_high": int(lagged.sum()),
        "sessions_low": int((~lagged).sum()),
        "book_annualised_after_high_pct": annualised(lagged),
        "book_annualised_after_low_pct": annualised(~lagged),
    }


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--book", choices=BOOKS, required=True)
    p.add_argument("--q-on", default="0.85,0.92", help="trailing severity quantile that arms the throttle")
    p.add_argument("--e-low", default="0.5,0.0", help="exposure once throttled")
    p.add_argument("--d-on", default="3,5", help="consecutive sessions above q_on before throttling")
    p.add_argument("--d-off", type=int, default=10,
                   help="consecutive sessions below q_off before restoring; frozen, not searched")
    p.add_argument("--q-gap", type=float, default=0.15,
                   help="q_off = q_on - q_gap; frozen, and the hysteresis itself")
    p.add_argument("--signed", action="store_true",
                   help="arm only on DOWNWARD mean shifts; thresholds and grid unchanged, so the "
                        "signed run's episodes are a strict subset of the unsigned run's")
    p.add_argument("--cash-annual", type=float, default=0.065, help="what the freed exposure earns")
    p.add_argument("--switch-cost-bps", type=float, default=20.0,
                   help="charged on |dE|; ~14.7bps Groww + 5bps slippage on one side")
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01")
    p.add_argument("--legacy-pit-prices", action="store_true")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="monthly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    floats = lambda text: [float(v) for v in text.split(",") if v.strip()]  # noqa: E731
    ints = lambda text: [int(v) for v in text.split(",") if v.strip()]  # noqa: E731
    combos = build_grid(
        floats(args.q_on), floats(args.e_low), ints(args.d_on), args.d_off, args.q_gap
    )

    membership = load_pit_membership()
    source_label = "legacy PIT CSVs" if args.legacy_pit_prices else "canonical adjusted tape"
    print(f"[{args.book}] loading {len(membership.symbols)} official-membership aliases "
          f"from {source_label} ({args.warmup_start} -> {args.end})")
    store, coverage = load_pit_price_store(
        membership.symbols, args.warmup_start, args.end,
        legacy_pit_prices=args.legacy_pit_prices,
    )
    print(f"  store: {len(store)} symbols  {coverage}")
    universe = Universe(
        store,
        UniverseSpec(pit_nifty500=True, min_turnover_cr=args.min_turnover_cr,
                     turnover_window=args.turnover_window,
                     min_history_days=280 if args.book == "mom_lowvol" else 260),
        membership=membership,
    )
    sessions = store.sessions(args.train_start, args.end)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)})")

    settings = RunSettings(
        rebalance=args.rebalance, cost_model=args.cost_model, cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps, capital=args.capital,
    )
    book_nav = run_book(args.book, store, universe, sessions[0], sessions[-1], settings)
    book_returns = book_nav.pct_change().dropna()

    model = SeverityModel(load_index(BENCHMARK_INDEX)["close"], pd.DatetimeIndex(book_nav.index),
                          signed=args.signed)
    if args.signed:
        share = float(model.down.reindex(model.severity.dropna().index).mean())
        print(f"  SIGNED severity: {share * 100:.1f}% of scored sessions have a downward shift")
    exposures = {c.label: exposure_path(model, c) for c in combos}
    states = {c.label: throttle_state(model, c) for c in combos}

    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    print(f"  {len(combos)} throttle combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, select by {args.select_by})")

    fold_rows: list[dict[str, Any]] = []
    blind_exposure_pieces: list[pd.Series] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        train_slice = book_returns.loc[train_start:test_start - pd.Timedelta(days=1)]
        scored: list[tuple[float, ThrottleParams]] = []
        for combo in combos:
            nav = to_nav(overlay_returns(
                train_slice, exposures[combo.label], args.cash_annual, args.switch_cost_bps
            ))
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, combo))
        # ``max`` keeps the first of equal values and the no-throttle cell is
        # first, so a tie is resolved toward not trading.
        best_value, best = max(scored, key=lambda item: item[0])

        test_slice = book_returns.loc[test_start:test_end]
        piece = exposures[best.label].reindex(test_slice.index)
        blind_exposure_pieces.append(piece)
        fold_returns = overlay_returns(
            test_slice, piece, args.cash_annual, args.switch_cost_bps
        )
        oos_return = float((1.0 + fold_returns).prod() - 1.0)
        book_return = float((1.0 + test_slice).prod() - 1.0)
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen": best.label,
            **best.as_dict(),
            f"train_{args.select_by}": round(best_value, 3),
            "oos_return_pct": round(oos_return * 100.0, 2),
            "oos_book_return_pct": round(book_return * 100.0, 2),
            "oos_diff_pp": round((oos_return - book_return) * 100.0, 2),
            "oos_throttled_sessions": int((piece < 1.0).sum()),
            "oos_sessions": int(len(piece)),
        })
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f}) -> "
              f"OOS {oos_return * 100:+.1f}% vs book {book_return * 100:+.1f}%")

    blind_exposure = pd.concat(blind_exposure_pieces).sort_index()
    blind_exposure = blind_exposure[~blind_exposure.index.duplicated(keep="first")]
    blind_book_returns = book_returns.reindex(blind_exposure.index)
    blind_returns = overlay_returns(
        blind_book_returns, blind_exposure, args.cash_annual, args.switch_cost_bps
    )

    throttled_nav = to_nav(blind_returns)
    baseline_nav = to_nav(blind_book_returns)

    # The constant-exposure control is deliberately given hindsight: it is sized
    # at the throttle's OWN realised average exposure, which no one could have
    # known in 2017. That makes it a harder bar than the throttle has to clear,
    # which is the point of a control.
    average_exposure = float(blind_exposure.mean())
    flat = pd.Series(average_exposure, index=blind_book_returns.index)
    constant_returns = overlay_returns(
        blind_book_returns, flat, args.cash_annual, 0.0, prior_exposure=average_exposure
    )
    for row in fold_rows:
        window = slice(row["test_start"], row["test_end"])
        control = float((1.0 + constant_returns.loc[window]).prod() - 1.0)
        row["oos_constant_return_pct"] = round(control * 100.0, 2)
        row["oos_diff_vs_constant_pp"] = round(row["oos_return_pct"] - control * 100.0, 2)

    args.out.mkdir(parents=True, exist_ok=True)

    for name, series in (("equity_curve.csv", throttled_nav),
                         ("equity_curve_baseline.csv", baseline_nav)):
        curve = series.rename_axis("date").reset_index()
        curve.columns = ["date", "nav"]
        curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
        curve.to_csv(args.out / name, index=False)

    table = episode_table(blind_exposure, blind_book_returns, blind_returns)
    table.to_csv(args.out / "episodes.csv", index=False)
    years = yearly_table(blind_book_returns, blind_returns, blind_exposure)
    years.to_csv(args.out / "yearly.csv", index=False)
    pd.DataFrame({
        "date": [str(pd.Timestamp(d).date()) for d in blind_exposure.index],
        "exposure": blind_exposure.to_numpy(),
        "severity": model.severity.reindex(blind_exposure.index).round(4).to_numpy(),
    }).to_csv(args.out / "exposure_trace.csv", index=False)

    # The raw (dwell-free) gate at each searched level, for the whipsaw contrast.
    raw_switches = {}
    for q in floats(args.q_on):
        raw = (model.severity >= model.threshold(q)).reindex(blind_exposure.index).fillna(False)
        raw_switches[f"q{q:g}"] = {
            "switches": switch_count(raw.astype(float)),
            "fired_sessions": int(raw.sum()),
            "episodes_ge_8": int(len(episodes(raw, min_sessions=8))),
            # The undwelt gate's own forward spread, so the cost of the dwell is
            # visible as a number rather than inferred from the equity curve.
            "forward_spread": forward_spread(blind_book_returns, raw),
        }

    chosen = pd.DataFrame(fold_rows)
    subslice = throttled_nav.loc[pd.Timestamp(args.subslice_start):]
    baseline_sub = baseline_nav.loc[pd.Timestamp(args.subslice_start):]
    chosen_state = pd.concat([
        states[r["chosen"]].reindex(
            blind_exposure.loc[r["test_start"]:r["test_end"]].index
        ) for r in fold_rows
    ]).sort_index()
    chosen_state = chosen_state[~chosen_state.index.duplicated(keep="first")]

    summary: dict[str, Any] = {
        "strategy": f"cpd_throttle_{args.book}" + ("_signed" if args.signed else ""),
        "mode": "portfolio-walkforward-overlay",
        "book": args.book,
        "signed_severity": bool(args.signed),
        "book_params": (ROTATION_PARAMS if args.book == "rotation" else MOM_LOWVOL_PARAMS).as_dict(),
        "start": str(throttled_nav.index[0].date()),
        "end": str(throttled_nav.index[-1].date()),
        "universe": f"pit_nifty500;turnover>={args.min_turnover_cr:g}cr/{args.turnover_window}d",
        "price_source": coverage.get("price_path") or (
            f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24"
        ),
        "data_posture": "legacy-diagnostic" if args.legacy_pit_prices else "canonical",
        "cost_model": args.cost_model,
        "cost_bps": args.cost_bps,
        "slippage_bps": args.slippage_bps,
        "switch_cost_bps": args.switch_cost_bps,
        "cash_annual": args.cash_annual,
        "capital": args.capital,
        "rebalance": args.rebalance,
        "cpd_lookback": CPD_LOOKBACK,
        "cpd_threshold_window": CPD_THRESHOLD_WINDOW,
        "n_folds": len(folds),
        "select_by": args.select_by,
        "train_start": args.train_start,
        "first_test_start": args.first_test_start,
        "test_months": args.test_months,
        "grid": {
            "q_on": floats(args.q_on), "e_low": floats(args.e_low), "d_on": ints(args.d_on),
            "d_off": args.d_off, "q_gap": args.q_gap, "n_combos": len(combos),
            "cells": [c.label for c in combos],
        },
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"], "chosen": r["chosen"],
             **{k: r[k] for k in ("q_on", "q_off", "e_low", "d_on", "d_off")}}
            for r in fold_rows
        ],
        "folds_choosing_no_throttle": int((chosen["chosen"] == "no_throttle").sum()),
        "distinct_cells_chosen": int(chosen["chosen"].nunique()),
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_diff_pp": [r["oos_diff_pp"] for r in fold_rows],
        "oos_fold_hit_rate_pct": round(float((chosen["oos_return_pct"] > 0.0).mean() * 100.0), 1),
        "oos_folds_beating_book": int((chosen["oos_diff_pp"] > 0.0).sum()),
        "exposure_switches_blind": switch_count(blind_exposure),
        "throttled_sessions_blind": int((blind_exposure < 1.0).sum()),
        "blind_sessions": int(len(blind_exposure)),
        "exposure_avg_blind": round(float(blind_exposure.mean()), 4),
        "raw_gate_for_contrast": raw_switches,
        "forward_spread_on_chosen_state": forward_spread(blind_book_returns, chosen_state),
        "paired_fold_test_vs_book_pp": paired_fold_test([r["oos_diff_pp"] for r in fold_rows]),
        "paired_fold_test_vs_constant_pp": paired_fold_test(
            [r["oos_diff_vs_constant_pp"] for r in fold_rows]
        ),
        "throttled": _round_metrics(throttled_nav),
        "baseline_unthrottled": _round_metrics(baseline_nav),
        "constant_exposure_control": constant_control(
            blind_book_returns, average_exposure, args.cash_annual
        ),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            "throttled": _round_metrics(subslice),
            "baseline_unthrottled": _round_metrics(baseline_sub),
        },
        "episodes": table.to_dict(orient="records"),
        "yearly": years.to_dict(orient="records"),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows, "coverage": coverage}, indent=2)
    )
    chosen.to_csv(args.out / "folds.csv", index=False)

    t, b = summary["throttled"], summary["baseline_unthrottled"]
    k = summary["constant_exposure_control"]
    print(f"\nBlind {throttled_nav.index[0].date()} -> {throttled_nav.index[-1].date()}")
    print(f"  throttled  : CAGR {t['cagr_pct']:.2f}%  Sharpe {t['sharpe']:.2f}  "
          f"MaxDD {t['max_drawdown_pct']:.1f}%  Calmar {t['calmar']:.2f}")
    print(f"  unthrottled: CAGR {b['cagr_pct']:.2f}%  Sharpe {b['sharpe']:.2f}  "
          f"MaxDD {b['max_drawdown_pct']:.1f}%  Calmar {b['calmar']:.2f}")
    print(f"  constant E={k['exposure']:.3f}: CAGR {k['cagr_pct']:.2f}%  "
          f"Sharpe {k['sharpe']:.2f}  MaxDD {k['max_drawdown_pct']:.1f}%  "
          f"Calmar {k['calmar']:.2f}   <- the control that matters")
    print(f"  paired fold diff vs book    : {summary['paired_fold_test_vs_book_pp']}")
    print(f"  paired fold diff vs constant: {summary['paired_fold_test_vs_constant_pp']}")
    print(f"  switches {summary['exposure_switches_blind']} "
          f"(raw gate: {raw_switches}), throttled "
          f"{summary['throttled_sessions_blind']}/{summary['blind_sessions']} sessions, "
          f"no-throttle chosen in {summary['folds_choosing_no_throttle']}/{len(folds)} folds")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
