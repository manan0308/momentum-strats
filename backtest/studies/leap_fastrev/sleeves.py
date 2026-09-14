#!/usr/bin/env python3
"""Fast-reversion and slow-momentum sleeves, plus the changepoint-aware blend.

The Zohren deck (p9, p22) argues that a Deep Momentum Network beats plain TSMOM
not because it forecasts trend better, but because it learns to hold a SLOW
momentum position and overlay a FAST reversion position on top of it, and (p11
- p18) to re-weight the two when a changepoint detector says the regime just
broke. This module builds that literally, at the stock level, on the PIT
Nifty 500 panel:

    SLOW  : the frozen rotation score (``wf_rotate3.rotate3_score``) with the
            keep-winners book rule.
    FAST  : among names that pass the SLOW trend gate (close > EMA200 AND
            126-session return > 0), buy the ones whose last 5 and 10 sessions
            were the WEAKEST after dividing by their own volatility, and hold
            until the 10-session return turns positive, the trend gate breaks,
            or ``max_hold`` sessions pass. "Buy dips, but only inside uptrends."
    BLEND : one combined weight vector, ``w_rev`` on FAST and ``1 - w_rev`` on
            SLOW. ``w_rev`` is either a constant or switched by a changepoint
            score on the NIFTY 500.

WHY ONE WEIGHT VECTOR RATHER THAN TWO NAVS
------------------------------------------
Blending two separately-simulated equity curves would charge a round trip on
every name that BOTH sleeves happen to hold, which is exactly the population a
"buy dips in uptrends" sleeve overlaps with a momentum book. Netting the two
target books into a single weight vector before the engine costs it is what a
trader with one account would actually do, and it is the only version in which
the reversion sleeve's turnover claim is honest.

NO-LOOKAHEAD
------------
Every function here reads a ``MarketView`` already truncated at the decision
date, and the changepoint series is built from rolling windows that end at
``t``. The sleeve books are executed at ``t + 1`` by the engine, so
``max_hold`` counted from the decision date is one session ahead of the
position's real age; that is a uniform convention, not a leak.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Final

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parents[2]
if str(_BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKTEST_DIR))

from engine import MarketView  # noqa: E402
from wf_ram15 import _zscore  # noqa: E402  (cross-sectional z-score, clipped at +/-3)

TRADING_DAYS: Final[float] = 252.0
TAIL_SESSIONS: Final[int] = 600  # enough for EMA200 to forget its warm-up
MIN_SESSIONS: Final[int] = 130  # 126-session momentum plus a spare bar
FFILL_LIMIT: Final[int] = 5
VOL_WINDOW: Final[int] = 63
VOL_MIN_PERIODS: Final[int] = 40
VOL_FLOOR: Final[float] = 0.10
EMA_SPAN: Final[int] = 200
EMA_MIN_PERIODS: Final[int] = 100
FAST_HORIZONS: Final[tuple[int, ...]] = (5, 10)  # frozen: the paper's "fast" scale
CPD_LOOKBACKS: Final[tuple[int, ...]] = (21, 63)  # as in strategies/columbia/code/tft.py
CPD_THRESHOLD_WINDOW: Final[int] = 756  # ~3y trailing quantile, causal
CPD_THRESHOLD_MIN_PERIODS: Final[int] = 252


# --------------------------------------------------------------------------- #
# fast reversion sleeve
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RevCrossSection:
    """One rebalance date's params-independent inputs to the reversion book.

    ``weakness`` is already gated, dropped of NaN and sorted best-first, so the
    book rule only has to slice it. ``gate`` and ``ret10`` stay full-width
    because the exit test has to be answerable for a name that has since fallen
    out of the buy list.
    """

    weakness: pd.Series
    ret10: pd.Series
    gate: pd.Series
    eligible: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.weakness.empty


def _empty_rev_section(eligible: tuple[str, ...]) -> RevCrossSection:
    return RevCrossSection(
        weakness=pd.Series(dtype=float),
        ret10=pd.Series(dtype=float),
        gate=pd.Series(dtype=bool),
        eligible=eligible,
    )


def compute_rev_cross_section(view: MarketView, eligible: tuple[str, ...]) -> RevCrossSection:
    """Vol-normalised short-term weakness inside the slow trend, as of ``view.as_of``.

    The z-scores are taken over the GATED names only: the question the sleeve
    asks is "how oversold is this name relative to the other stocks currently in
    an uptrend", not relative to the whole panel, most of which is falling for
    reasons the sleeve has already refused to buy.
    """
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _empty_rev_section(eligible)

    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) < MIN_SESSIONS:
        return _empty_rev_section(eligible)

    returns = window.pct_change(fill_method=None)
    vol63 = returns.rolling(VOL_WINDOW, min_periods=VOL_MIN_PERIODS).std().iloc[-1] * np.sqrt(
        TRADING_DAYS
    )
    denominator = vol63.clip(lower=VOL_FLOOR)
    last = window.iloc[-1]
    ret126 = window.pct_change(126, fill_method=None).iloc[-1]
    ema200 = window.ewm(span=EMA_SPAN, min_periods=EMA_MIN_PERIODS).mean().iloc[-1]
    gate = ((last > ema200) & (ret126 > 0.0)).fillna(False).astype(bool)

    fast = {h: window.pct_change(h, fill_method=None).iloc[-1] for h in FAST_HORIZONS}
    zs = [_zscore((fast[h] / denominator).where(gate)) for h in FAST_HORIZONS]
    # Renormalised over the horizons that actually resolved, so a name with only
    # one live horizon is not penalised for the missing one (as bt.py::blend).
    numerator = sum(z.fillna(0.0) for z in zs)
    denom = sum(z.notna().astype(float) for z in zs)
    weakness = -(numerator / denom.replace(0.0, np.nan))

    return RevCrossSection(
        weakness=weakness.where(gate).dropna().sort_values(ascending=False),
        ret10=fast[10],
        gate=gate,
        eligible=eligible,
    )


class RevSectionCache:
    """Memoises the reversion cross-section by date across combos and folds.

    The section depends only on prices up to the rebalance date and on that
    date's eligible set - never on ``n_rev``/``max_hold``, which the book rule
    applies afterwards. The eligibility check makes that assumption fail loudly
    rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, RevCrossSection] = {}
        self.hits = 0
        self.misses = 0

    def section(self, view: MarketView) -> RevCrossSection:
        eligible = tuple(view.eligible)
        cached = self._by_date.get(view.as_of)
        if cached is not None:
            if cached.eligible != eligible:
                raise RuntimeError(
                    f"eligible set changed for {view.as_of.date()} "
                    f"({len(cached.eligible)} -> {len(eligible)}); the cache would lie"
                )
            self.hits += 1
            return cached
        self.misses += 1
        computed = compute_rev_cross_section(view, eligible)
        self._by_date[view.as_of] = computed
        return computed


@dataclass(frozen=True)
class RevParams:
    """The two knobs of the fast-reversion book rule."""

    n_rev: int
    max_hold: int

    def __post_init__(self) -> None:
        if self.n_rev < 1:
            raise ValueError("n_rev must be >= 1")
        if self.max_hold < 1:
            raise ValueError("max_hold must be >= 1")

    @property
    def label(self) -> str:
        return f"nrev{self.n_rev}_hold{self.max_hold}"

    def as_dict(self) -> dict[str, int]:
        return {"n_rev": int(self.n_rev), "max_hold": int(self.max_hold)}


def _sessions_since(calendar: pd.DatetimeIndex, entry: pd.Timestamp, as_of: pd.Timestamp) -> int:
    """Sessions strictly after ``entry`` and up to ``as_of``, on the trading calendar."""
    lo = int(calendar.searchsorted(entry, side="right"))
    hi = int(calendar.searchsorted(as_of, side="right"))
    return max(hi - lo, 0)


def reversion_weight_fn(
    params: RevParams, cache: RevSectionCache, calendar: pd.DatetimeIndex
) -> Callable[[MarketView], pd.Series]:
    """Hold the ``n_rev`` most oversold uptrending names; exit on snapback, break or age.

    The exit test is asked in the order a trader would: age first (a mean
    reversion that has not happened in ``max_hold`` sessions is not going to be
    the trade that was entered), then the trend gate (the slow thesis that
    justified buying the dip is gone), then the snapback itself (a positive
    10-session return means the reversion completed and the reason to hold it
    has been paid out).

    A name retired for ANY of the three reasons is barred from the refill list
    FOR THAT REBALANCE ONLY. Without the bar the exits do not bind: a name still
    ranked most-oversold would be re-bought in the same call it left, which
    resets its entry date and lets it outlive ``max_hold`` indefinitely one
    renewal at a time. Barring it for one rebalance is the least the rule can do
    and still mean something; from the next rebalance the name competes again on
    exactly the same terms as everything else.

    The ``held`` book is state, so a fresh weight_fn is needed per backtest run;
    the cache and the calendar are read-only and are shared.
    """
    return dynamic_reversion_weight_fn(lambda _date: params, cache, calendar)


def dynamic_reversion_weight_fn(
    params_on: Callable[[pd.Timestamp], RevParams],
    cache: RevSectionCache,
    calendar: pd.DatetimeIndex,
) -> Callable[[MarketView], pd.Series]:
    """One live fast-sleeve book under date-effective parameters.

    Unlike constructing one callback per walk-forward fold, this callback keeps
    entry dates and incumbent holdings when the locked parameters change.  The
    newly active ``max_hold`` applies to existing lots, and a smaller ``n_rev``
    trims the oldest incumbents deterministically before refilling the book.
    """
    held: dict[str, pd.Timestamp] = {}

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held
        params = params_on(view.as_of)
        if not isinstance(params, RevParams):
            raise TypeError(f"expected RevParams, got {type(params).__name__}")
        section = cache.section(view)
        if section.empty:
            held = {}
            return pd.Series(dtype=float)

        survivors: dict[str, pd.Timestamp] = {}
        retired: set[str] = set()
        for symbol, entry in held.items():
            aged = _sessions_since(calendar, entry, view.as_of) >= params.max_hold
            broken = not bool(section.gate.get(symbol, False))
            snapback = float(section.ret10.get(symbol, np.nan))
            completed = bool(np.isfinite(snapback) and snapback > 0.0)
            if aged or broken or completed:
                retired.add(symbol)
                continue
            survivors[symbol] = entry

        # A fold can reduce n_rev.  Preserve the oldest live positions first,
        # but never let a parameter switch create gross exposure above one.
        survivors = dict(list(survivors.items())[: params.n_rev])

        need = max(params.n_rev - len(survivors), 0)
        fillers = [
            s for s in section.weakness.index if s not in survivors and s not in retired
        ][:need]
        held = {**survivors, **{s: view.as_of for s in fillers}}
        if not held:
            return pd.Series(dtype=float)
        # A short book leaves the balance in cash rather than concentrating,
        # which is what makes the trend gate cost something in a chop.
        return pd.Series(1.0 / params.n_rev, index=list(held), dtype=float)

    return weight_fn


# --------------------------------------------------------------------------- #
# changepoint-lite gate
# --------------------------------------------------------------------------- #
def cpd_score(returns: pd.Series, lookback: int) -> pd.Series:
    """Two-sample regime-break score over a trailing window, in [0, 1).

    Adapted verbatim from ``strategies/columbia/code/tft.py::_cpd_score`` (the
    cheap stand-in for the GP changepoint severity ``nu_t`` of arXiv 2105.13727)
    with the panel replaced by a single index series. Splits the trailing
    ``lookback`` sessions ending at ``t`` into an older and a recent half and
    reports ``tanh(|mean_recent - mean_older| / pooled_std)``. Every rolling
    window ends at ``t``, so the statistic is causal.
    """
    if lookback < 4:
        raise ValueError("cpd lookback must be >= 4")
    half = lookback // 2
    recent_mean = returns.rolling(half).mean()
    recent_var = returns.rolling(half).var()
    older_mean = returns.shift(half).rolling(half).mean()
    older_var = returns.shift(half).rolling(half).var()
    pooled_std = np.sqrt((recent_var + older_var) / 2.0)
    return np.tanh((recent_mean - older_mean).abs() / (pooled_std + 1e-8))


@dataclass(frozen=True)
class CpdGate:
    """Switches ``w_rev`` between two levels on changepoint severity.

    The threshold is a TRAILING quantile of the severity's own history rather
    than a fixed number: the tanh score's scale depends on the index's
    volatility regime, and a fixed cut-off chosen on 2014-2016 would fire on a
    different fraction of 2021 by construction. The rolling window ends at
    ``t``, so the threshold is as causal as the score.
    """

    severity: pd.Series
    threshold: pd.Series
    w_low: float
    w_high: float
    lookback: int
    quantile: float

    def state_on(self, as_of: pd.Timestamp) -> tuple[float, bool]:
        """``(w_rev, fired)`` using only severity observed on or before ``as_of``."""
        sev = self.severity.loc[:as_of]
        thr = self.threshold.loc[:as_of]
        if sev.empty or thr.empty:
            return self.w_low, False
        assert sev.index[-1] <= as_of, "cpd severity leaked a future bar"
        assert thr.index[-1] <= as_of, "cpd threshold leaked a future bar"
        s, t = float(sev.iloc[-1]), float(thr.iloc[-1])
        if not (np.isfinite(s) and np.isfinite(t)):
            return self.w_low, False
        fired = s >= t
        return (self.w_high if fired else self.w_low), fired

    def trace(self, dates: pd.DatetimeIndex) -> pd.DataFrame:
        """Per-date severity, threshold and firing state - for auditing the gate."""
        rows = []
        for date in dates:
            w_rev, fired = self.state_on(pd.Timestamp(date))
            sev = self.severity.loc[:date]
            thr = self.threshold.loc[:date]
            rows.append({
                "date": str(pd.Timestamp(date).date()),
                "severity": float(sev.iloc[-1]) if len(sev) else np.nan,
                "threshold": float(thr.iloc[-1]) if len(thr) else np.nan,
                "fired": bool(fired),
                "w_rev": float(w_rev),
            })
        return pd.DataFrame(rows)


def build_cpd_gate(
    index_close: pd.Series,
    lookback: int,
    quantile: float,
    w_low: float,
    w_high: float,
    window: int = CPD_THRESHOLD_WINDOW,
    min_periods: int = CPD_THRESHOLD_MIN_PERIODS,
) -> CpdGate:
    """Changepoint severity on an index close series plus its trailing threshold."""
    if not 0.0 < quantile < 1.0:
        raise ValueError("cpd quantile must be in (0, 1)")
    for name, value in (("w_low", w_low), ("w_high", w_high)):
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be in [0, 1]")
    close = pd.Series(index_close).dropna().sort_index()
    returns = close.pct_change()
    severity = cpd_score(returns, lookback)
    threshold = severity.rolling(window, min_periods=min_periods).quantile(quantile)
    return CpdGate(
        severity=severity,
        threshold=threshold,
        w_low=float(w_low),
        w_high=float(w_high),
        lookback=int(lookback),
        quantile=float(quantile),
    )


# --------------------------------------------------------------------------- #
# blend
# --------------------------------------------------------------------------- #
WeightFn = Callable[[MarketView], pd.Series]


def blend_weight_fn(
    fast: WeightFn,
    slow: WeightFn,
    w_rev: float | None = None,
    gate: CpdGate | None = None,
) -> WeightFn:
    """One combined book: ``w_rev`` on the fast sleeve, ``1 - w_rev`` on the slow one.

    Exactly one of ``w_rev`` (static) or ``gate`` (changepoint-switched) is
    required. BOTH sleeves are evaluated on every rebalance even when their
    weight is zero: each carries a stateful book, and skipping a call would let
    that book go stale and then reappear with a phantom holding period.
    """
    if (w_rev is None) == (gate is None):
        raise ValueError("pass exactly one of w_rev or gate")

    def weight_fn(view: MarketView) -> pd.Series:
        share = float(w_rev) if gate is None else gate.state_on(view.as_of)[0]
        fast_book = fast(view)
        slow_book = slow(view)
        index = fast_book.index.union(slow_book.index)
        if len(index) == 0:
            return pd.Series(dtype=float)
        combined = share * fast_book.reindex(index).fillna(0.0) + (1.0 - share) * slow_book.reindex(
            index
        ).fillna(0.0)
        return combined[combined > 0.0]

    return weight_fn


@dataclass
class SleeveCaches:
    """The two per-date feature caches, shared across every combo and fold."""

    rev: RevSectionCache = field(default_factory=RevSectionCache)
    rot: object = None  # wf_rotate3.ScoreCache; typed loosely to avoid the import cycle

    def stats(self) -> dict[str, int]:
        rot = self.rot
        return {
            "rev_dates_computed": self.rev.misses,
            "rev_dates_reused": self.rev.hits,
            "rot_dates_computed": int(getattr(rot, "misses", 0)),
            "rot_dates_reused": int(getattr(rot, "hits", 0)),
        }
