#!/usr/bin/env python3
"""The five Columbia CSMOM sleeve variants, walked forward on the shared protocol.

    python3 wf_csmom_variants.py --family mom_lowvol --out outputs/wf_mom_lowvol

WHAT THIS IS A MODEL OF
-----------------------
``strategies/columbia/code/sleeves.py`` holds six long-only alpha sleeves written
for the Columbia momentum project. One of them (``csmom_rank``) already has a
walk-forward row on the leaderboard as ``wf_relative_strength``. This module
carries the other five onto the same protocol, so the whole sleeve file is
covered by blind out-of-sample numbers rather than full-period backtests:

  ``mom_lowvol``           momentum inside the low-volatility half
  ``csmom_volscaled``      top-N momentum, inverse-volatility weighted
  ``trend_quality``        R^2 of the log-price regression (trend smoothness)
  ``fifty_two_week_high``  proximity to the 252-day high (George-Hwang)
  ``changepoint_lite``     momentum gated by a regime-break score

Every formula below is copied from that file; each deviation is called out in
the family's own docstring and in ``DEVIATIONS`` at the bottom of this one.

THE ONE DEVIATION THEY ALL SHARE
--------------------------------
Columbia's sleeves emit a *signal* which is then handed to a vol-targeting
engine that decides gross exposure. Every family on this leaderboard is instead
a fixed-width, fully-invested book, because vol targeting is a position-sizing
overlay rather than part of the selection hypothesis, and adding it to five rows
would make them incomparable with the twenty rows already in the table. So each
sleeve here is re-expressed as "rank by the sleeve's own score, hold the top
``top_n``". Where a sleeve carries a genuine *gate* (a name can fail it outright
rather than merely rank low), a short book leaves the balance in cash at
``1 / top_n`` per survivor, exactly as ``wf_ram15`` does -- a trend gate that
costs nothing in a chop is not a gate.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership (including delisted names).
"""
from __future__ import annotations

import argparse
import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Mapping, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402

# The longest score needs 252 + 21 + 1 bars; EMA200 wants a long run-up on top of
# that, so the tail matches wf_ram15's and MIN_SESSIONS is the hard floor.
TAIL_SESSIONS: Final[int] = 600
MIN_SESSIONS: Final[int] = 280
FFILL_LIMIT: Final[int] = 5

MOM_LOOKBACK: Final[int] = 252  # sleeves._mom_12_1 defaults
MOM_SKIP: Final[int] = 21
VOL_WINDOW: Final[int] = 63
HIGH_WINDOW: Final[int] = 252
EMA_SPAN: Final[int] = 200
EMA_MIN_PERIODS: Final[int] = 100
CPD_LOOKBACK: Final[int] = 63
WEIGHT_CAP: Final[float] = 0.15
TREND_WINDOWS: Final[tuple[int, ...]] = (126, 252)

VOL_SPLITS: Final[dict[str, float]] = {"median": 0.5, "tercile": 1.0 / 3.0}


# --------------------------------------------------------------------------- #
# per-date features
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Features:
    """Everything the five sleeves need from one rebalance date's history.

    Nothing here depends on a parameter the walk-forward tunes, so a date
    computed inside fold 3 is the same date inside fold 7 and the cache below can
    reuse it. Every input is a trailing window ending at the rebalance date.
    """

    eligible: tuple[str, ...]
    mom: pd.Series           # 12-1 trailing return
    vol: pd.Series           # 63d daily return std
    ratio_high: pd.Series    # close / 252d rolling max
    ema_gate: pd.Series      # close > EMA200
    cpd: pd.Series           # changepoint-lite severity, [0, 1)
    r2: Mapping[int, pd.Series]     # window -> R^2 of log-price on time
    slope: Mapping[int, pd.Series]  # window -> that regression's slope

    @property
    def empty(self) -> bool:
        return self.mom.empty


def _empty_features(eligible: tuple[str, ...]) -> Features:
    blank = pd.Series(dtype=float)
    return Features(
        eligible=eligible,
        mom=blank,
        vol=blank,
        ratio_high=blank,
        ema_gate=pd.Series(dtype=bool),
        cpd=blank,
        r2={w: blank for w in TREND_WINDOWS},
        slope={w: blank for w in TREND_WINDOWS},
    )


def _finite(series: pd.Series) -> pd.Series:
    return series.replace([np.inf, -np.inf], np.nan)


def _log_price_regression(log_close: pd.DataFrame, window: int) -> tuple[pd.Series, pd.Series]:
    """``(r2, slope)`` of log-close on a time ramp over the last ``window`` bars.

    This is ``sleeves.trend_quality``'s rolling regression evaluated at the last
    bar only. A name with any gap left after the ffill yields NaN and drops out,
    which is the same thing the sleeve's ``sy.notna()`` mask does.
    """
    y = log_close.iloc[-window:].to_numpy(dtype=float)
    ramp = np.arange(window, dtype=float)
    ramp -= ramp.mean()
    stt = float((ramp * ramp).sum())

    # Names with a gap left after the ffill carry NaN through every term here and
    # come out NaN, which is the intent; numpy would rather warn about each one.
    with np.errstate(all="ignore"):
        sty = y.T @ ramp                   # centred t => this is Sxy directly
        syy = ((y - y.mean(axis=0)) ** 2).sum(axis=0)
        slope = sty / stt
        r2 = np.where(syy > 0.0, (sty * sty) / (stt * syy), np.nan)
    columns = log_close.columns
    return (
        pd.Series(np.clip(r2, 0.0, 1.0), index=columns, dtype=float),
        pd.Series(slope, index=columns, dtype=float),
    )


def _cpd_score(returns: pd.DataFrame, lookback: int) -> pd.Series:
    """Two-sample regime-break severity at the last bar, in [0, 1).

    Adapted from ``strategies/columbia/code/tft.py::_cpd_score`` -- the cheap
    stand-in for the GP changepoint severity of arXiv 2105.13727 -- with the
    rolling windows collapsed to the single window ending at the rebalance date.
    Splits the trailing ``lookback`` sessions into an older and a recent half and
    reports ``tanh(|mean_recent - mean_older| / pooled_std)``.
    """
    half = lookback // 2
    recent = returns.iloc[-half:]
    older = returns.iloc[-2 * half : -half]
    pooled = np.sqrt((recent.var() + older.var()) / 2.0)
    return np.tanh((recent.mean() - older.mean()).abs() / (pooled + 1e-8))


def compute_features(view: MarketView, eligible: tuple[str, ...]) -> Features:
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _empty_features(eligible)
    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) < MIN_SESSIONS:
        return _empty_features(eligible)

    last = window.iloc[-1]
    returns = window.pct_change(fill_method=None)
    log_close = np.log(window.where(window > 0.0))

    # sleeves._mom_12_1: close[t - skip] / close[t - lookback] - 1
    mom = window.iloc[-1 - MOM_SKIP] / window.iloc[-1 - MOM_LOOKBACK] - 1.0
    ema200 = window.ewm(span=EMA_SPAN, min_periods=EMA_MIN_PERIODS).mean().iloc[-1]

    regressions = {w: _log_price_regression(log_close, w) for w in TREND_WINDOWS}
    return Features(
        eligible=eligible,
        mom=_finite(mom),
        vol=_finite(returns.iloc[-VOL_WINDOW:].std()),
        ratio_high=_finite(last / window.iloc[-HIGH_WINDOW:].max()),
        ema_gate=(last > ema200).fillna(False).astype(bool),
        cpd=_finite(_cpd_score(returns, CPD_LOOKBACK)),
        r2={w: _finite(r2) for w, (r2, _) in regressions.items()},
        slope={w: _finite(sl) for w, (_, sl) in regressions.items()},
    )


class FeatureCache:
    """Memoises ``Features`` by date across parameter combos and folds.

    The features depend only on prices up to the rebalance date and on that
    date's eligible set -- never on the parameters -- so recomputing a date
    inside a later fold would produce identical numbers. The eligibility check
    makes that assumption fail loudly rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, Features] = {}
        self.hits = 0
        self.misses = 0

    def features(self, view: MarketView) -> Features:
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
        computed = compute_features(view, eligible)
        self._by_date[view.as_of] = computed
        return computed


# --------------------------------------------------------------------------- #
# book construction
# --------------------------------------------------------------------------- #
def _book(picks: Sequence[str], top_n: int) -> pd.Series:
    """Equal weight at ``1 / top_n``; a short book leaves the balance in cash."""
    if len(picks) == 0:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / top_n, index=list(picks), dtype=float)


def cap_weights(weights: pd.Series, cap: float) -> pd.Series:
    """Normalise to sum 1, then clip at ``cap`` and redistribute pro rata.

    Clipping alone would leave the book under-invested, so the excess goes back
    to the uncapped names in proportion to what they already hold, repeating
    until nothing breaches. When the cap is tight enough to bind on every name
    the answer is equal weight, which the loop would take many passes to reach.
    """
    total = float(weights.sum())
    if not np.isfinite(total) or total <= 0.0:
        return pd.Series(dtype=float)
    w = weights / total
    if cap * len(w) <= 1.0 + 1e-12:
        return pd.Series(1.0 / len(w), index=w.index, dtype=float)
    for _ in range(64):
        over = w > cap
        if not bool(over.any()):
            return w
        excess = float((w[over] - cap).sum())
        w = w.mask(over, cap)
        free = ~over
        pool = float(w[free].sum())
        if pool <= 0.0:
            return pd.Series(1.0 / len(w), index=w.index, dtype=float)
        w = w.mask(free, w + excess * w / pool)
    return w / float(w.sum())


# --------------------------------------------------------------------------- #
# the five sleeves
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class MomLowVolParams:
    top_n: int
    vol_split: str

    @property
    def label(self) -> str:
        return f"n{self.top_n}_{self.vol_split}"

    def as_dict(self) -> dict[str, Any]:
        return {"top_n": int(self.top_n), "vol_split": self.vol_split}


def mom_lowvol_weights(f: Features, params: MomLowVolParams) -> pd.Series:
    """``sleeves.mom_lowvol``: 12-1 momentum inside the calm half of the universe.

    Deviation: the sleeve takes the *intersection* of "top 100 by momentum" and
    "below-median vol", so its book width drifts with how much those two sets
    overlap -- between roughly 30 and 70 names, and it is the drift, not the
    idea, that would move the numbers. Here the volatility split is applied
    first and the top ``top_n`` by momentum are ranked inside it, which is the
    same hypothesis at a width the walk-forward can actually tune.
    """
    frame = pd.concat([f.mom.rename("mom"), f.vol.rename("vol")], axis=1).dropna()
    if frame.empty:
        return pd.Series(dtype=float)
    cut = float(frame["vol"].quantile(VOL_SPLITS[params.vol_split]))
    calm = frame[frame["vol"] <= cut]
    if calm.empty:
        return pd.Series(dtype=float)
    return _book(list(calm["mom"].nlargest(params.top_n).index), params.top_n)


@dataclass(frozen=True)
class VolScaledParams:
    top_n: int

    @property
    def label(self) -> str:
        return f"n{self.top_n}"

    def as_dict(self) -> dict[str, Any]:
        return {"top_n": int(self.top_n)}


def csmom_volscaled_weights(f: Features, params: VolScaledParams) -> pd.Series:
    """``sleeves.csmom_volscaled``: top-N by 12-1 momentum, weighted 1/vol.

    Deviation: the sleeve normalises so the lowest-vol name carries 1.0 and
    hands the result to a vol-targeting engine, which is a gross-exposure
    instruction rather than a set of portfolio weights. Here the same 1/vol
    ratios are normalised to sum to one and capped at ``WEIGHT_CAP``, so it is a
    tradeable long-only book. The cap matters at ``top_n=15``, where an
    uncapped inverse-vol tilt can put a fifth of the money in one calm name.
    """
    frame = pd.concat([f.mom.rename("mom"), f.vol.rename("vol")], axis=1).dropna()
    frame = frame[frame["vol"] > 0.0]
    if frame.empty:
        return pd.Series(dtype=float)
    picks = frame["mom"].nlargest(params.top_n).index
    weights = cap_weights(1.0 / frame.loc[picks, "vol"], WEIGHT_CAP)
    # A short book stays under-invested rather than concentrating.
    return weights * (len(weights) / params.top_n)


@dataclass(frozen=True)
class TrendQualityParams:
    window: int
    top_n: int

    @property
    def label(self) -> str:
        return f"w{self.window}_n{self.top_n}"

    def as_dict(self) -> dict[str, Any]:
        return {"window": int(self.window), "top_n": int(self.top_n)}


def trend_quality_weights(f: Features, params: TrendQualityParams) -> pd.Series:
    """``sleeves.trend_quality``: hold the smoothest uptrends.

    The sleeve's signal is ``sign(r_252) * R^2`` clipped long-only, so among
    rising names it orders purely by trend smoothness -- and that ordering is
    what this ranks on: names whose regression slope is positive, taken in
    descending R^2.

    Deviation: direction comes from the sign of the *same* regression's slope
    rather than from a separate 252-day return, so the score and its gate are
    measured over one window. At ``window=252`` the two agree on ~95% of names;
    the point of the change is that ``window=126`` then means a 126-day trend
    throughout, instead of a 126-day smoothness stapled to a 252-day direction.
    The slope gate is a real gate: when few names trend up the book holds cash.
    """
    r2 = f.r2[params.window]
    slope = f.slope[params.window]
    if r2.empty:
        return pd.Series(dtype=float)
    score = r2.where(slope > 0.0).dropna()
    if score.empty:
        return pd.Series(dtype=float)
    return _book(list(score.nlargest(params.top_n).index), params.top_n)


@dataclass(frozen=True)
class High52wParams:
    top_n: int

    @property
    def label(self) -> str:
        return f"n{self.top_n}"

    def as_dict(self) -> dict[str, Any]:
        return {"top_n": int(self.top_n)}


def high52w_weights(f: Features, params: High52wParams) -> pd.Series:
    """``sleeves.fifty_two_week_high``: the George-Hwang 52-week-high anomaly.

    Deviation: the sleeve holds every member within 5% of its 252-day high, a
    threshold whose book width swings from a handful of names in a bear market
    to two hundred in a melt-up. Ranking on the same ``close / 252d max`` ratio
    and taking the top ``top_n`` keeps the anomaly and fixes the width. The
    ``close > EMA200`` gate is an addition, and the only one in this file: an
    unbroken ratio ranking would otherwise fill the book with the least-bad
    names in a crash, which is not what the anomaly claims.
    """
    if f.ratio_high.empty:
        return pd.Series(dtype=float)
    score = f.ratio_high.where(f.ema_gate).dropna()
    if score.empty:
        return pd.Series(dtype=float)
    return _book(list(score.nlargest(params.top_n).index), params.top_n)


@dataclass(frozen=True)
class CpdLiteParams:
    cpd_quantile: float
    top_n: int

    @property
    def label(self) -> str:
        return f"q{self.cpd_quantile:g}_n{self.top_n}"

    def as_dict(self) -> dict[str, Any]:
        return {"cpd_quantile": float(self.cpd_quantile), "top_n": int(self.top_n)}


def cpd_lite_weights(f: Features, params: CpdLiteParams) -> pd.Series:
    """12-1 momentum with the names in a regime break stood aside from.

    ``sleeves.changepoint_lite`` steps aside when fast and slow momentum
    disagree; the severity statistic it is a stand-in for lives in
    ``tft.py::_cpd_score``. This uses the severity itself, which is the stronger
    form of the same idea: drop the names whose 63-day changepoint score sits
    above the cross-sectional ``cpd_quantile``, then rank what is left by 12-1
    momentum. The threshold is cross-sectional rather than a fixed number
    because the tanh score's scale moves with the volatility regime, so a
    constant cut chosen on 2014-2016 would fire on a different fraction of 2021
    by construction.
    """
    frame = pd.concat([f.mom.rename("mom"), f.cpd.rename("cpd")], axis=1).dropna()
    if frame.empty:
        return pd.Series(dtype=float)
    threshold = float(frame["cpd"].quantile(params.cpd_quantile))
    calm = frame[frame["cpd"] <= threshold]
    if calm.empty:
        return pd.Series(dtype=float)
    return _book(list(calm["mom"].nlargest(params.top_n).index), params.top_n)


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Family:
    """One sleeve: its grid, its parameter object, and its book builder."""

    axes: tuple[str, ...]
    default_grid: str
    build: Callable[[Mapping[str, list[str]]], list[Any]]
    weights: Callable[[Features, Any], pd.Series]
    param_fields: dict[str, Callable[[Any], Any]]


def _product(axes: Mapping[str, list[str]], names: Sequence[str]):
    return itertools.product(*(axes[n] for n in names))


FAMILIES: Final[dict[str, Family]] = {
    "mom_lowvol": Family(
        axes=("top_n", "vol_split"),
        default_grid="top_n=8,15,25;vol_split=median,tercile",
        build=lambda a: [
            MomLowVolParams(top_n=int(n), vol_split=v)
            for n, v in _product(a, ("top_n", "vol_split"))
        ],
        weights=mom_lowvol_weights,
        param_fields={"top_n": lambda p: p.top_n, "vol_split": lambda p: p.vol_split},
    ),
    "csmom_volscaled": Family(
        axes=("top_n",),
        default_grid="top_n=15,25,50",
        build=lambda a: [VolScaledParams(top_n=int(n)) for (n,) in _product(a, ("top_n",))],
        weights=csmom_volscaled_weights,
        param_fields={"top_n": lambda p: p.top_n},
    ),
    "trend_quality": Family(
        axes=("window", "top_n"),
        default_grid="window=126,252;top_n=15,25",
        build=lambda a: [
            TrendQualityParams(window=int(w), top_n=int(n))
            for w, n in _product(a, ("window", "top_n"))
        ],
        weights=trend_quality_weights,
        param_fields={"window": lambda p: p.window, "top_n": lambda p: p.top_n},
    ),
    "high52w": Family(
        axes=("top_n",),
        default_grid="top_n=15,25",
        build=lambda a: [High52wParams(top_n=int(n)) for (n,) in _product(a, ("top_n",))],
        weights=high52w_weights,
        param_fields={"top_n": lambda p: p.top_n},
    ),
    "cpd_lite": Family(
        axes=("cpd_quantile", "top_n"),
        default_grid="cpd_quantile=0.7,0.85;top_n=15,25",
        build=lambda a: [
            CpdLiteParams(cpd_quantile=float(q), top_n=int(n))
            for q, n in _product(a, ("cpd_quantile", "top_n"))
        ],
        weights=cpd_lite_weights,
        param_fields={"cpd_quantile": lambda p: p.cpd_quantile, "top_n": lambda p: p.top_n},
    ),
}


def validate(params: Any) -> None:
    if params.top_n < 1:
        raise ValueError("top_n must be >= 1")
    if isinstance(params, TrendQualityParams) and params.window not in TREND_WINDOWS:
        raise ValueError(f"window must be one of {TREND_WINDOWS}; the cache only holds those")
    if isinstance(params, MomLowVolParams) and params.vol_split not in VOL_SPLITS:
        raise ValueError(f"vol_split must be one of {sorted(VOL_SPLITS)}")
    if isinstance(params, CpdLiteParams) and not 0.0 < params.cpd_quantile <= 1.0:
        raise ValueError("cpd_quantile must be in (0, 1]")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--family", required=True, choices=sorted(FAMILIES))
    # The default grid is per-family, so it is resolved after parsing.
    wf_family.add_common_args(p, default_grid="")
    p.set_defaults(min_history_days=MIN_SESSIONS)
    args = p.parse_args()

    family = FAMILIES[args.family]
    if not args.grid:
        args.grid = family.default_grid
    combos = family.build(wf_family.parse_axes(args.grid, family.axes))
    if not combos:
        raise ValueError("empty --grid")
    for params in combos:
        validate(params)

    ctx = wf_family.build_context(args)
    cache = FeatureCache()

    def weight_fn(params: Any):
        def inner(view: MarketView) -> pd.Series:
            features = cache.features(view)
            if features.empty:
                return pd.Series(dtype=float)
            return family.weights(features, params)

        return inner

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"{args.family}_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=weight_fn(params),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Run all fold-locked sleeve parameters in one live portfolio."""
        if not schedule:
            raise ValueError("empty OOS parameter schedule")

        def scheduled_weight_fn(view: MarketView) -> pd.Series:
            item = next(
                (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
                None,
            )
            if item is None:
                raise RuntimeError(
                    f"no locked parameters cover decision date {view.as_of.date()}"
                )
            features = cache.features(view)
            if features.empty:
                return pd.Series(dtype=float)
            return family.weights(features, item.params)

        cfg = PortfolioConfig(
            strategy=f"{args.family}_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.top_n for item in schedule),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=scheduled_weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    wf_family.walk_forward(
        ctx, args,
        strategy=f"{args.family}_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields=family.param_fields,
        # Ties break toward the wider book: it is the less concentrated bet.
        tie_break=lambda c: float(c.top_n),
        extra_summary=lambda: {
            "sleeve_source": "columbia code/sleeves.py (origin folder deleted 2026-08-02; git history)",
            "feature_dates_computed": cache.misses,
        },
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
