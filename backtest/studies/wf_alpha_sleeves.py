#!/usr/bin/env python3
"""Six alpha sleeves from the momentum literature, on the house blind protocol.

    python3 studies/wf_alpha_sleeves.py --family residual_mom --out outputs/wf_alpha_residual_mom

WHAT THIS IS
------------
``wf_csmom_variants.py`` put the Columbia sleeve file on the leaderboard and
produced its best blind row, ``mom_lowvol`` (28.89% / 1.44 / -35.6%). This file
carries six *named papers* onto the same protocol, so each one is measured
against that bar rather than against its own publication:

  ``residual_mom``   Blitz, Huij & Martens (2011), J. Empirical Finance:
                     12-1 momentum of the residual after stripping market beta.
  ``fip``            Da, Gurun & Warachka (2014), RFS: the frog-in-the-pan
                     information-discreteness filter, applied to mom_lowvol's pool.
  ``echo``           Novy-Marx (2012), JFE: the 12-7 "echo", alone and crossed
                     with the recent 6-2 leg.
  ``lowvol_volscaled`` the untested cross of mom_lowvol's selection with
                     csmom_volscaled's inverse-volatility sizing.
  ``tom``            Ariel (1987) / Lakonishok & Smidt (1988): a turn-of-month
                     exposure schedule over the frozen mom_lowvol book.
  ``lowvol``         mom_lowvol itself. On ``--panel pit`` this is the control
                     that must reproduce the published 28.89% exactly; on
                     ``--panel allmarket`` it is the champion rule meeting the
                     wider survivorship-free universe for the first time.

PROTOCOL
--------
Identical to every row on ``results/record/WALKFORWARD_LEADERBOARD.md``: PIT Nifty 500
prices (delisted names kept) spliced with ``data/equities_csv`` after
2026-04-24, >= Rs 1 cr / 63d turnover, expanding train from 2014-01-01, ten
12-month blind folds to 2026-07-24, parameters locked by **train Sharpe** before
each window opens, Groww itemised delivery costs + 5 bps slippage. The
all-market panel option shifts the window to 2018-2026 because that database
starts in 2016 — those rows are comparable with ``results/reports/FULL_GRID_500_750.md``
and not with the Nifty-500 table.

DEVIATIONS, ALL OF THEM
-----------------------
1. ``residual_mom`` needs 36 months of history before it can rank anything, so
   its panel is loaded from 2010-06-01 rather than the usual 2012-01-01. That
   changes no test window; it only stops the 2014-2015 part of the first train
   windows from being empty. Names with fewer than ``MIN_RESID_BLOCKS`` months
   of history are dropped, which is a real breadth cost and is reported.
2. "Months" are 21-session blocks counted back from the rebalance date, not
   calendar months. The repo's 12-1 momentum is already positional
   (``close[-22] / close[-253]``), so this keeps the residual score spanning
   exactly the same sessions as the score it is meant to replace.
3. The market leg is ``data/indices/NIFTY500_extended.csv`` (the plain
   ``NIFTY500.csv`` starts in 2013 and cannot support a 36-month regression in
   2014). The two agree to 1.1e-5 relative on their 3,358 overlapping days.
4. ``tom`` scales the *frozen* mom_lowvol book's daily return rather than
   trading a smaller book, so the exposure switch itself pays no commission.
   That flatters the sleeve deliberately: if a cost-free calendar tilt still
   loses, charging it would not rescue it. The size of the unpaid bill is in
   the report.
5. ``fip``'s blind grid only contains the direction the paper predicts
   (continuous > discrete). ``--fip-side discrete`` runs the mirror image as a
   labelled diagnostic; it is not part of any blind number.
"""
from __future__ import annotations

import argparse
import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Mapping, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

REPO: Final[Path] = _bootstrap.REPO

import wf_family  # noqa: E402
from data_api import DATA_DIR  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from wf_csmom_variants import (  # noqa: E402
    FeatureCache as LowVolFeatureCache,
    MomLowVolParams,
    VOL_SPLITS,
    cap_weights,
    mom_lowvol_weights,
)
from wf_ram15 import RunSettings, fold_edges  # noqa: E402

# ---- windows, in sessions ------------------------------------------------- #
BLOCK: Final[int] = 21             # one "month"
MOM_LOOKBACK: Final[int] = 252     # 12-1 formation start
MOM_SKIP: Final[int] = 21          # 12-1 formation end
ECHO_START: Final[int] = 252       # Novy-Marx echo: t-12 ...
ECHO_END: Final[int] = 147         # ... to t-7
RECENT_START: Final[int] = 126     # the recent leg: t-6 ...
RECENT_END: Final[int] = 42        # ... to t-2
VOL_WINDOW: Final[int] = 63
RESID_BLOCKS: Final[int] = 36      # BHM's 36-month beta regression
RESID_FORM: Final[int] = 11        # months t-12..t-2 of that window
MIN_RESID_BLOCKS: Final[int] = 24  # shortest regression accepted
TAIL_SESSIONS: Final[int] = 820    # 37 monthly sample points need 757
MIN_SESSIONS: Final[int] = 280
FFILL_LIMIT: Final[int] = 5

NIFTY500_CSV: Final[Path] = DATA_DIR / "indices" / "NIFTY500_extended.csv"

# The mom_lowvol book the two overlay sleeves sit on top of: the walk-forward's
# own winner (8 of 10 folds chose top_n=8, all ten chose the median split, and
# the hindsight winner over the whole span is the same cell). Freezing it means
# the overlay knobs are the only thing being searched, exactly as wf_gold_overlay
# freezes wf_rotate3's winner.
FROZEN_LOWVOL: Final[MomLowVolParams] = MomLowVolParams(top_n=8, vol_split="median")


# --------------------------------------------------------------------------- #
# the market leg
# --------------------------------------------------------------------------- #
def load_market_close(path: Path = NIFTY500_CSV) -> pd.Series:
    """NIFTY 500 close, the regressor in the residual-momentum sleeve."""
    frame = pd.read_csv(path)
    series = pd.Series(
        pd.to_numeric(frame["close"], errors="coerce").to_numpy(),
        index=pd.to_datetime(frame["date"]),
    ).dropna()
    return series[~series.index.duplicated(keep="last")].sort_index()


# --------------------------------------------------------------------------- #
# per-date features
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Features:
    """Everything the new sleeves need from one rebalance date's history.

    Nothing here depends on a searched parameter, so a date computed inside fold
    3 is the same date inside fold 7 and :class:`FeatureCache` can reuse it.
    Every field is a trailing window ending at the rebalance date.
    """

    eligible: tuple[str, ...]
    mom: pd.Series        # 12-1 trailing return, the repo's standard score
    vol: pd.Series        # 63d daily return std
    echo: pd.Series       # t-12 -> t-7 return
    recent: pd.Series     # t-6 -> t-2 return
    fip_id: pd.Series     # information discreteness over the 12-1 window
    resid_sum: pd.Series  # 12-1 residual return after market beta
    resid_t: pd.Series    # ... divided by its own formation-window std
    n_resid: int          # names with a usable regression, for the breadth note

    @property
    def empty(self) -> bool:
        return self.mom.empty


def _blank(eligible: tuple[str, ...]) -> Features:
    e = pd.Series(dtype=float)
    return Features(eligible, e, e, e, e, e, e, e, 0)


def _finite(series: pd.Series) -> pd.Series:
    return series.replace([np.inf, -np.inf], np.nan)


def information_discreteness(window: pd.DataFrame, mom: pd.Series) -> pd.Series:
    """Da-Gurun-Warachka ID: ``sign(PRET) x (%neg - %pos)`` over the formation window.

    The daily returns spanning the 12-1 price change are exactly positions
    -252..-22, so the frog-in-the-pan statistic is measured over the same
    sessions as the momentum it is describing. Low ID means the same total
    return arrived on more up-days than down-days -- continuous, gradual
    information, which the paper says the market underreacts to. Zero-return
    days sit in the denominator and in neither numerator.
    """
    rets = window.pct_change(fill_method=None).iloc[-MOM_LOOKBACK:-(MOM_SKIP)]
    valid = rets.notna().sum()
    with np.errstate(all="ignore"):
        share_neg = (rets < 0.0).sum() / valid
        share_pos = (rets > 0.0).sum() / valid
    return _finite(np.sign(mom) * (share_neg - share_pos)).where(valid > 0)


def residual_momentum(
    window: pd.DataFrame, market: pd.Series
) -> tuple[pd.Series, pd.Series, int]:
    """Blitz-Huij-Martens residual momentum: ``(sum of residuals, t-stat, n)``.

    Regress each name's monthly return on the market's over the trailing 36
    blocks, then cumulate the residuals of months t-12..t-2 -- the same span the
    plain 12-1 score covers, minus whatever the market explained. A name with a
    short history is regressed over the blocks it has, down to
    ``MIN_RESID_BLOCKS``; below that it is dropped rather than estimated on
    noise. Names are grouped by usable length so each length is one vectorised
    solve rather than one solve per name.
    """
    points = [-1 - BLOCK * i for i in range(RESID_BLOCKS + 1)]
    if len(window) < -points[-1]:
        return pd.Series(dtype=float), pd.Series(dtype=float), 0

    sampled = window.iloc[points[::-1]]                      # oldest -> newest
    mkt = market.reindex(window.index).iloc[points[::-1]]
    rets = sampled.pct_change(fill_method=None).iloc[1:]     # 36 monthly returns
    mkt_rets = mkt.pct_change(fill_method=None).iloc[1:]
    if not np.isfinite(mkt_rets.to_numpy(dtype=float)).all():
        raise ValueError("market series has a gap inside the regression window")

    y = rets.to_numpy(dtype=float)[::-1]        # row 0 = most recent month
    x = mkt_rets.to_numpy(dtype=float)[::-1]
    ok = np.isfinite(y)
    # Usable length = leading run of valid months. A hole further back truncates
    # the regression rather than being silently interpolated over.
    usable = np.where(ok.all(axis=0), y.shape[0], ok.argmin(axis=0))

    sums = np.full(y.shape[1], np.nan)
    tstats = np.full(y.shape[1], np.nan)
    for length in np.unique(usable):
        if length < MIN_RESID_BLOCKS:
            continue
        cols = np.flatnonzero(usable == length)
        design = np.column_stack([np.ones(length), x[:length]])
        block = y[:length, cols]
        coef, *_ = np.linalg.lstsq(design, block, rcond=None)
        # BLAS raises spurious divide/overflow status flags out of its SIMD path
        # here. Checked against an explicit ``coef[0] + x * coef[1]`` on every
        # rebalance date the flag fires: the products agree to 2.2e-16 and no
        # fitted value is non-finite, so the flag is noise, not a bad number.
        with np.errstate(all="ignore"):
            resid = block - design @ coef
        form = resid[1 : 1 + RESID_FORM]        # months t-12..t-2
        total = form.sum(axis=0)
        with np.errstate(all="ignore"):
            scaled = total / form.std(axis=0, ddof=1)
        sums[cols] = total
        tstats[cols] = scaled

    index = window.columns
    return (
        _finite(pd.Series(sums, index=index)),
        _finite(pd.Series(tstats, index=index)),
        int(np.isfinite(sums).sum()),
    )


def compute_features(view: MarketView, eligible: tuple[str, ...], market: pd.Series) -> Features:
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _blank(eligible)
    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) < MIN_SESSIONS:
        return _blank(eligible)

    returns = window.pct_change(fill_method=None)
    mom = _finite(window.iloc[-1 - MOM_SKIP] / window.iloc[-1 - MOM_LOOKBACK] - 1.0)
    echo = _finite(window.iloc[-1 - ECHO_END] / window.iloc[-1 - ECHO_START] - 1.0)
    recent = _finite(window.iloc[-1 - RECENT_END] / window.iloc[-1 - RECENT_START] - 1.0)
    resid_sum, resid_t, n_resid = residual_momentum(window, market)
    return Features(
        eligible=eligible,
        mom=mom,
        vol=_finite(returns.iloc[-VOL_WINDOW:].std()),
        echo=echo,
        recent=recent,
        fip_id=information_discreteness(window, mom),
        resid_sum=resid_sum,
        resid_t=resid_t,
        n_resid=n_resid,
    )


class FeatureCache:
    """Memoises :class:`Features` by date across parameter combos and folds.

    The eligibility check makes the "parameters cannot reach in here" assumption
    fail loudly rather than silently, exactly as ``wf_csmom_variants`` does.
    """

    def __init__(self, market: pd.Series) -> None:
        self._market = market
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
        computed = compute_features(view, eligible, self._market)
        self._by_date[view.as_of] = computed
        return computed

    def resid_breadth(self) -> dict[str, Any]:
        rows = [(d, f.n_resid, len(f.eligible)) for d, f in sorted(self._by_date.items())]
        rows = [r for r in rows if r[2]]
        if not rows:
            return {}
        share = [n / e for _, n, e in rows]
        return {
            "dates": len(rows),
            "median_names_with_regression": int(np.median([n for _, n, _ in rows])),
            "median_share_of_eligible_pct": round(float(np.median(share)) * 100.0, 1),
            "worst_share_of_eligible_pct": round(float(np.min(share)) * 100.0, 1),
        }


# --------------------------------------------------------------------------- #
# book construction
# --------------------------------------------------------------------------- #
def _book(picks: Sequence[str], top_n: int) -> pd.Series:
    """Equal weight at ``1 / top_n``; a short book leaves the balance in cash."""
    if len(picks) == 0:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / top_n, index=list(picks), dtype=float)


def _calm_half(f: Features, vol_split: str) -> pd.Index | None:
    """Names in the low-volatility part of the cross-section, or all of them."""
    if vol_split == "none":
        return None
    vol = f.vol.dropna()
    if vol.empty:
        return pd.Index([])
    cut = float(vol.quantile(VOL_SPLITS[vol_split]))
    return vol[vol <= cut].index


# --------------------------------------------------------------------------- #
# 1. residual momentum -- Blitz, Huij & Martens (2011)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ResidualParams:
    top_n: int
    scaling: str      # "sum" | "tstat"
    vol_split: str    # "none" | "median"

    @property
    def label(self) -> str:
        return f"n{self.top_n}_{self.scaling}_{self.vol_split}"

    def as_dict(self) -> dict[str, Any]:
        return {"top_n": int(self.top_n), "scaling": self.scaling,
                "vol_split": self.vol_split}


def residual_weights(f: Features, p: ResidualParams) -> pd.Series:
    score = (f.resid_sum if p.scaling == "sum" else f.resid_t).dropna()
    calm = _calm_half(f, p.vol_split)
    if calm is not None:
        score = score[score.index.isin(calm)]
    if score.empty:
        return pd.Series(dtype=float)
    return _book(list(score.nlargest(p.top_n).index), p.top_n)


# --------------------------------------------------------------------------- #
# 2. frog in the pan -- Da, Gurun & Warachka (2014)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class FipParams:
    pool_n: int
    top_n: int
    side: str      # "continuous" (the paper) | "discrete" (the mirror)

    @property
    def label(self) -> str:
        return f"p{self.pool_n}_n{self.top_n}_{self.side}"

    def as_dict(self) -> dict[str, Any]:
        return {"pool_n": int(self.pool_n), "top_n": int(self.top_n), "side": self.side}


def fip_weights(f: Features, p: FipParams) -> pd.Series:
    """mom_lowvol's pool, re-ordered by information discreteness.

    The pool is exactly what ``mom_lowvol`` would hold at width ``pool_n`` --
    the top names by 12-1 momentum inside the low-volatility half -- and the ID
    filter then keeps the ``top_n`` smoothest (or, as the labelled diagnostic,
    the jumpiest). Names whose ID is unavailable are dropped from the pool
    rather than kept unfiltered, so the book is always the filter's own choice.
    """
    frame = pd.concat([f.mom.rename("mom"), f.vol.rename("vol"),
                       f.fip_id.rename("id")], axis=1).dropna()
    if frame.empty:
        return pd.Series(dtype=float)
    cut = float(frame["vol"].quantile(VOL_SPLITS["median"]))
    calm = frame[frame["vol"] <= cut]
    if calm.empty:
        return pd.Series(dtype=float)
    pool = calm.loc[calm["mom"].nlargest(p.pool_n).index]
    picks = (pool["id"].nsmallest(p.top_n) if p.side == "continuous"
             else pool["id"].nlargest(p.top_n))
    return _book(list(picks.index), p.top_n)


# --------------------------------------------------------------------------- #
# 3. the echo -- Novy-Marx (2012)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class EchoParams:
    mode: str        # "echo" | "echo_recent"
    top_n: int
    vol_split: str   # "none" | "median"

    @property
    def label(self) -> str:
        return f"{self.mode}_n{self.top_n}_{self.vol_split}"

    def as_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "top_n": int(self.top_n), "vol_split": self.vol_split}


def echo_weights(f: Features, p: EchoParams) -> pd.Series:
    """Rank on the t-12..t-7 return, alone or averaged with the t-6..t-2 leg.

    Novy-Marx's claim is that the intermediate horizon carries the momentum
    premium and the recent horizon does not, so ``echo`` is the paper's own
    test. ``echo_recent`` is the double sort: cross-sectional percentile ranks
    of the two legs, averaged, which is the standard way to combine two scores
    on different scales.
    """
    if f.echo.dropna().empty:
        return pd.Series(dtype=float)
    if p.mode == "echo":
        score = f.echo.dropna()
    else:
        frame = pd.concat([f.echo.rename("e"), f.recent.rename("r")], axis=1).dropna()
        if frame.empty:
            return pd.Series(dtype=float)
        score = (frame["e"].rank(pct=True) + frame["r"].rank(pct=True)) / 2.0
    calm = _calm_half(f, p.vol_split)
    if calm is not None:
        score = score[score.index.isin(calm)]
    if score.empty:
        return pd.Series(dtype=float)
    return _book(list(score.nlargest(p.top_n).index), p.top_n)


# --------------------------------------------------------------------------- #
# 4. mom_lowvol selection, inverse-volatility sizing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LowVolScaledParams:
    top_n: int
    vol_split: str
    cap: float

    @property
    def label(self) -> str:
        return f"n{self.top_n}_{self.vol_split}_cap{self.cap:g}"

    def as_dict(self) -> dict[str, Any]:
        return {"top_n": int(self.top_n), "vol_split": self.vol_split,
                "cap": float(self.cap)}


def lowvol_volscaled_weights(f: Features, p: LowVolScaledParams) -> pd.Series:
    """``mom_lowvol``'s names, weighted 1/vol instead of equally.

    The grid is ``mom_lowvol``'s own plus a weight cap, so the only difference
    between this family and the champion is the weighting rule -- which is the
    point. Weights are normalised to sum to one, capped, and then scaled back
    down if the book came up short, exactly as ``csmom_volscaled`` does, so a
    thin cross-section leaves cash rather than concentrating.

    The cap has to be searched rather than pinned at ``csmom_volscaled``'s
    ``WEIGHT_CAP``. That study ran books of 15 to 50 names, where a 15% cap never
    binds; at the champion's width of 8 it binds on every rebalance by
    arithmetic (8 x 0.15 = 1.2, so the feasible spread around the 12.5% equal
    weight is +/- 2.5 points) and would turn the sleeve into equal weighting
    wearing a disguise. ``cap=1`` is the uncapped cell that gives the idea a
    fair test.
    """
    frame = pd.concat([f.mom.rename("mom"), f.vol.rename("vol")], axis=1).dropna()
    frame = frame[frame["vol"] > 0.0]
    if frame.empty:
        return pd.Series(dtype=float)
    cut = float(frame["vol"].quantile(VOL_SPLITS[p.vol_split]))
    calm = frame[frame["vol"] <= cut]
    if calm.empty:
        return pd.Series(dtype=float)
    picks = calm["mom"].nlargest(p.top_n).index
    weights = cap_weights(1.0 / calm.loc[picks, "vol"], p.cap)
    return weights * (len(weights) / p.top_n)


# --------------------------------------------------------------------------- #
# 5. turn-of-month exposure -- Ariel (1987), Lakonishok & Smidt (1988)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TomParams:
    pre: int
    post: int
    mid: float

    @property
    def label(self) -> str:
        return f"pre{self.pre}_post{self.post}_mid{self.mid:g}"

    def as_dict(self) -> dict[str, Any]:
        return {"pre": int(self.pre), "post": int(self.post), "mid": float(self.mid)}

    @property
    def is_control(self) -> bool:
        return self.mid >= 1.0


def turn_of_month_exposure(sessions: pd.DatetimeIndex, p: TomParams) -> pd.Series:
    """1.0 inside the turn-of-month window, ``mid`` elsewhere.

    The window is the last ``pre`` sessions of a month plus the first ``post``
    sessions of the next. It is a function of the trading calendar alone -- no
    price, no signal -- so it is knowable in advance and cannot leak. ``mid=1.0``
    is the control: the schedule is flat and the curve must equal the frozen
    book's own.
    """
    if len(sessions) == 0:
        return pd.Series(dtype=float)
    exposure = np.full(len(sessions), float(p.mid))
    keys = pd.Series(sessions.year * 100 + sessions.month, index=range(len(sessions)))
    for _, positions in keys.groupby(keys):
        idx = positions.index.to_numpy()
        exposure[idx[: p.post]] = 1.0        # first `post` sessions of the month
        exposure[idx[len(idx) - p.pre:]] = 1.0   # last `pre` sessions of the month
    return pd.Series(exposure, index=sessions)


def apply_exposure(nav: pd.Series, exposure: pd.Series) -> pd.Series:
    """Rescale a NAV's daily returns by a pre-declared exposure schedule."""
    if len(nav) < 2:
        return nav
    scaled = nav.pct_change().fillna(0.0) * exposure.reindex(nav.index).fillna(1.0)
    return float(nav.iloc[0]) * (1.0 + scaled).cumprod()


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Family:
    axes: tuple[str, ...]
    default_grid: str
    build: Callable[[Mapping[str, list[str]]], list[Any]]
    weights: Callable[[Features, Any], pd.Series] | None
    param_fields: dict[str, Callable[[Any], Any]]
    top_n: Callable[[Any], int]
    tie_break: Callable[[Any], float] = lambda p: 0.0
    warmup_start: str = "2012-01-01"
    paper: str = ""


def _product(axes: Mapping[str, list[str]], names: Sequence[str]):
    return itertools.product(*(axes[n] for n in names))


FAMILIES: Final[dict[str, Family]] = {
    "residual_mom": Family(
        axes=("top_n", "scaling", "vol_split"),
        default_grid="top_n=8,15,25;scaling=sum,tstat;vol_split=none,median",
        build=lambda a: [
            ResidualParams(top_n=int(n), scaling=s, vol_split=v)
            for n, s, v in _product(a, ("top_n", "scaling", "vol_split"))
        ],
        weights=residual_weights,
        param_fields={"top_n": lambda p: p.top_n, "scaling": lambda p: p.scaling,
                      "vol_split": lambda p: p.vol_split},
        top_n=lambda p: p.top_n,
        tie_break=lambda p: float(p.top_n),
        warmup_start="2010-06-01",
        paper="Blitz, Huij & Martens (2011), J. Empirical Finance 18(3)",
    ),
    "fip": Family(
        axes=("pool_n", "top_n", "side"),
        default_grid="pool_n=16,20,30;top_n=8,15;side=continuous",
        build=lambda a: [
            FipParams(pool_n=int(pn), top_n=int(n), side=s)
            for pn, n, s in _product(a, ("pool_n", "top_n", "side"))
            if int(pn) > int(n)
        ],
        weights=fip_weights,
        param_fields={"pool_n": lambda p: p.pool_n, "top_n": lambda p: p.top_n,
                      "side": lambda p: p.side},
        top_n=lambda p: p.top_n,
        tie_break=lambda p: float(p.top_n),
        paper="Da, Gurun & Warachka (2014), Review of Financial Studies 27(7)",
    ),
    "echo": Family(
        axes=("mode", "top_n", "vol_split"),
        default_grid="mode=echo,echo_recent;top_n=8,15,25;vol_split=none,median",
        build=lambda a: [
            EchoParams(mode=m, top_n=int(n), vol_split=v)
            for m, n, v in _product(a, ("mode", "top_n", "vol_split"))
        ],
        weights=echo_weights,
        param_fields={"mode": lambda p: p.mode, "top_n": lambda p: p.top_n,
                      "vol_split": lambda p: p.vol_split},
        top_n=lambda p: p.top_n,
        tie_break=lambda p: float(p.top_n),
        paper="Novy-Marx (2012), Journal of Financial Economics 103(3)",
    ),
    "lowvol_volscaled": Family(
        axes=("top_n", "vol_split", "cap"),
        default_grid="top_n=8,15,25;vol_split=median,tercile;cap=0.15,1",
        build=lambda a: [
            LowVolScaledParams(top_n=int(n), vol_split=v, cap=float(c))
            for n, v, c in _product(a, ("top_n", "vol_split", "cap"))
        ],
        weights=lowvol_volscaled_weights,
        param_fields={"top_n": lambda p: p.top_n, "vol_split": lambda p: p.vol_split,
                      "cap": lambda p: p.cap},
        top_n=lambda p: p.top_n,
        tie_break=lambda p: float(p.top_n),
        paper="cross of wf_mom_lowvol and wf_csmom_volscaled",
    ),
    "tom": Family(
        axes=("pre", "post", "mid"),
        default_grid="pre=1,2;post=3,5;mid=0,0.5,1",
        build=lambda a: [
            TomParams(pre=int(pre), post=int(post), mid=float(mid))
            for pre, post, mid in _product(a, ("pre", "post", "mid"))
        ],
        weights=None,  # frozen book; the parameters act on the exposure schedule
        param_fields={"pre": lambda p: p.pre, "post": lambda p: p.post,
                      "mid": lambda p: p.mid},
        top_n=lambda _p: FROZEN_LOWVOL.top_n,
        tie_break=lambda p: float(p.mid),  # ties break toward staying invested
        paper="Ariel (1987) JFE 18(1); Lakonishok & Smidt (1988) RFS 1(4)",
    ),
    "lowvol": Family(
        axes=("top_n", "vol_split"),
        default_grid="top_n=8,15,25;vol_split=median,tercile",
        build=lambda a: [
            MomLowVolParams(top_n=int(n), vol_split=v)
            for n, v in _product(a, ("top_n", "vol_split"))
        ],
        weights=None,  # uses wf_csmom_variants' own scorer, see build_runner
        param_fields={"top_n": lambda p: p.top_n, "vol_split": lambda p: p.vol_split},
        top_n=lambda p: p.top_n,
        tie_break=lambda p: float(p.top_n),
        paper="wf_csmom_variants.mom_lowvol, re-run here as a control",
    ),
}


def validate(params: Any) -> None:
    if isinstance(params, TomParams):
        if params.pre < 1 or params.post < 1:
            raise ValueError("the turn-of-month window needs at least one session each side")
        if not 0.0 <= params.mid <= 1.0:
            raise ValueError("mid exposure must be in [0, 1]")
        return
    if params.top_n < 1:
        raise ValueError("top_n must be >= 1")
    if isinstance(params, FipParams):
        if params.pool_n <= params.top_n:
            raise ValueError("the ID filter needs a pool wider than the book")
        if params.side not in {"continuous", "discrete"}:
            raise ValueError("side must be continuous or discrete")
    if isinstance(params, ResidualParams):
        if params.scaling not in {"sum", "tstat"}:
            raise ValueError("scaling must be sum or tstat")
    if isinstance(params, EchoParams) and params.mode not in {"echo", "echo_recent"}:
        raise ValueError("mode must be echo or echo_recent")
    if isinstance(params, LowVolScaledParams) and not 1.0 / params.top_n <= params.cap <= 1.0:
        raise ValueError("cap must be between equal weight and 1")
    split = getattr(params, "vol_split", "none")
    if split not in set(VOL_SPLITS) | {"none"}:
        raise ValueError(f"vol_split must be 'none' or one of {sorted(VOL_SPLITS)}")


# --------------------------------------------------------------------------- #
# panels
# --------------------------------------------------------------------------- #
def build_allmarket_context(args: argparse.Namespace) -> wf_family.Context:
    """The survivorship-free all-market panel behind ``wf_family``'s interface."""
    from all_market_data import build_all_market_panel  # noqa: PLC0415  (heavy import)

    store, gate = build_all_market_panel(
        args.universe, args.train_start, args.end,
        min_turnover_cr=args.min_turnover_cr, turnover_window=args.turnover_window,
        min_history_days=MIN_SESSIONS,
    )
    sessions = store.sessions(args.train_start, args.end)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)})")
    return wf_family.Context(
        store=store,
        universe=gate,  # type: ignore[arg-type]  # duck-typed, as in wf_all_market
        sessions=sessions,
        folds=fold_edges(sessions, args.first_test_start, args.test_months),
        settings=RunSettings(
            rebalance=args.rebalance, cost_model=args.cost_model, cost_bps=args.cost_bps,
            slippage_bps=args.slippage_bps, capital=args.capital,
        ),
        coverage={"symbols": len(store), "sessions": len(sessions)},
        glitch_dropped=[],
    )


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--family", required=True, choices=sorted(FAMILIES))
    p.add_argument("--panel", choices=("pit", "allmarket"), default="pit")
    p.add_argument("--universe", default="top500",
                   help="all-market panel only: top500 / top750 / top1000")
    p.add_argument("--fip-side", choices=("continuous", "discrete"), default=None,
                   help="diagnostic: run the ID filter the other way round")
    wf_family.add_common_args(p, default_grid="")
    args = p.parse_args()

    family = FAMILIES[args.family]
    if not args.grid:
        args.grid = family.default_grid
    if args.fip_side is not None:
        if args.family != "fip":
            raise SystemExit("--fip-side only applies to --family fip")
        args.grid = args.grid.replace("side=continuous", f"side={args.fip_side}")
    if args.panel == "allmarket":
        # The all-market database starts 2016; keep the study's published window.
        if args.train_start == "2014-01-01":
            args.train_start = "2016-01-01"
        if args.first_test_start == "2017-01-01":
            args.first_test_start = "2018-01-01"
    elif args.warmup_start == "2012-01-01":
        args.warmup_start = family.warmup_start

    combos = family.build(wf_family.parse_axes(args.grid, family.axes))
    if not combos:
        raise ValueError("empty --grid")
    for params in combos:
        validate(params)

    ctx = (build_allmarket_context(args) if args.panel == "allmarket"
           else wf_family.build_context(args))

    market = load_market_close()
    cache = FeatureCache(market)
    lowvol_cache = LowVolFeatureCache()
    base_navs: dict[tuple[pd.Timestamp, pd.Timestamp], pd.Series] = {}

    def portfolio(strategy: str, top_n: int, weight_fn, start, end) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=strategy,
            rebalance=ctx.settings.rebalance,
            top_n=top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        label = (getattr(ctx.universe, "label", "") if args.panel == "allmarket"
                 else "pit_nifty500_wf")
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=weight_fn, universe=ctx.universe, universe_label=label,
        )
        return pd.Series(result.nav)

    def lowvol_fn(params: MomLowVolParams):
        def inner(view: MarketView) -> pd.Series:
            f = lowvol_cache.features(view)
            return pd.Series(dtype=float) if f.empty else mom_lowvol_weights(f, params)
        return inner

    def sleeve_fn(params: Any):
        def inner(view: MarketView) -> pd.Series:
            f = cache.features(view)
            return pd.Series(dtype=float) if f.empty else family.weights(f, params)
        return inner

    def base_nav(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        """The frozen mom_lowvol book, computed once per window."""
        key = (start, end)
        if key not in base_navs:
            base_navs[key] = portfolio(
                f"mom_lowvol_{FROZEN_LOWVOL.label}", FROZEN_LOWVOL.top_n,
                lowvol_fn(FROZEN_LOWVOL), start, end,
            )
        return base_navs[key]

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        if args.family == "tom":
            nav = base_nav(start, end)
            if params.is_control:
                return nav
            return apply_exposure(
                nav, turn_of_month_exposure(pd.DatetimeIndex(nav.index), params)
            )
        weight_fn = (lowvol_fn(params) if args.family == "lowvol" else sleeve_fn(params))
        return portfolio(
            f"{args.family}_{params.label}", family.top_n(params), weight_fn, start, end
        )

    def scheduled_params(
        schedule: Sequence[wf_family.ScheduledParams], as_of: pd.Timestamp
    ) -> Any:
        matches = [
            item.params for item in schedule
            if item.active_start <= as_of <= item.active_end
        ]
        if len(matches) != 1:
            raise ValueError(
                f"expected one scheduled {args.family} combo on {as_of.date()}, "
                f"got {len(matches)}"
            )
        return matches[0]

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        if args.family == "tom":
            # The frozen equity book must remain one uninterrupted engine run.
            # Only its declared daily exposure multiplier changes at a fold edge.
            nav = base_nav(start, end)
            exposure = pd.Series(index=nav.index, dtype=float)
            for item in schedule:
                dates = nav.index[(nav.index >= item.test_start) & (nav.index <= item.test_end)]
                # Compute month positions on the full OOS calendar; a custom
                # fold edge may fall mid-month and must not masquerade as turn.
                full = turn_of_month_exposure(pd.DatetimeIndex(nav.index), item.params)
                exposure.loc[dates] = full.loc[dates]
            if exposure.isna().any():
                raise ValueError("turn-of-month schedule does not cover the OOS curve")
            return apply_exposure(nav, exposure)

        max_top_n = max(family.top_n(item.params) for item in schedule)

        def weight_fn(view: MarketView) -> pd.Series:
            params = scheduled_params(schedule, view.as_of)
            if args.family == "lowvol":
                f = lowvol_cache.features(view)
                return (
                    pd.Series(dtype=float)
                    if f.empty
                    else mom_lowvol_weights(f, params)
                )
            f = cache.features(view)
            return pd.Series(dtype=float) if f.empty else family.weights(f, params)

        return portfolio(
            f"{args.family}_scheduled_oos", max_top_n, weight_fn, start, end
        )

    def extra_summary() -> dict[str, Any]:
        out: dict[str, Any] = {
            "paper": family.paper,
            "panel": args.panel,
            "feature_dates_computed": cache.misses + lowvol_cache.misses,
        }
        if args.panel == "allmarket":
            from all_market_data import ADJUSTED_PARQUET  # noqa: PLC0415

            out["universe"] = getattr(ctx.universe, "label", args.universe)
            out["price_source"] = str(ADJUSTED_PARQUET)
        if args.family == "residual_mom":
            out["market_leg"] = str(NIFTY500_CSV)
            out["regression"] = {
                "blocks": RESID_BLOCKS, "block_sessions": BLOCK,
                "formation_blocks": RESID_FORM, "min_blocks": MIN_RESID_BLOCKS,
            }
            out["residual_breadth"] = cache.resid_breadth()
        if args.family == "tom":
            out["frozen_book"] = FROZEN_LOWVOL.as_dict()
            out["overlay_cost_note"] = (
                "exposure scales the frozen book's daily return; the commission "
                "and slippage of moving between mid and full exposure are NOT charged"
            )
        return out

    wf_family.walk_forward(
        ctx, args,
        strategy=f"alpha_{args.family}_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields=family.param_fields,
        tie_break=family.tie_break,
        extra_summary=extra_summary,
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
