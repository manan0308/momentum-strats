#!/usr/bin/env python3
"""The Deep Momentum Network input set, per stock, exactly as the deck specifies.

Slide 18 of ``StefanZohren_Columbia-Bloomberg.pdf`` lists the LSTM's input vector
for each time step of the sequence:

  1. normalised returns   ``r_{t-t',t} / (sigma_t * sqrt(t'))``  for
     ``t' in {1, 21, 63, 126, 252}``
  2. MACD signals         ``MACD(t, S, L)`` for ``(S, L) in {(8,24), (16,48), (32,96)}``
  3. changepoint          location ``gamma_t(l)`` and severity ``nu_t(l)``

That is what this module builds -- twelve channels, one lookback pair per CPD
window, two CPD windows. Every one of them is a trailing statistic on the price
panel, which ``tests.py`` pins by rebuilding the whole tensor on a panel
truncated eighteen months early and demanding bit-identical values in the
overlap.

WHAT IS *NOT* PAPER-FAITHFUL, AND WHY
-------------------------------------
**The changepoint module.** The paper runs online Bayesian changepoint detection
with a Gaussian-process changepoint kernel (Matern 3/2 either side of a learned
switch point), refitting kernel hyperparameters at every date for every asset.
For a 1,023-name panel over 3,100 sessions that is several GPU-days. This house
already made the same substitution once -- ``strategies/columbia/code/tft.py``
and ``wf_csmom_variants.py::_cpd_lite`` -- and this module uses the same
stand-in, extended so it emits a *location* as well as a severity, because the
paper's LSTM is fed both:

    for each candidate split point c inside the trailing window of length l,
    a Welch t-statistic between the returns before c and the returns after c;
    severity  nu = tanh(max_c |t(c)| / 3)          in [0, 1)
    location  gamma = argmax_c / l                  in (0, 1)

It shares the paper's semantics -- "how far back did the regime break, and how
badly" -- and its normalisation to the unit interval, which slide 16 says is
there to stabilise the LSTM. It does not share the paper's Bayesian machinery,
and a genuine GP-CPD module could plausibly do better. That is a stated limit of
this study, not a hidden one.

**No cross-sectional normalisation.** ``ml_ranker/features.py`` z-scores and
ranks every feature *within date*, because a gradient booster ranking 460 names
needs them comparable. The paper does no such thing: its normalisation is by the
asset's own ex-ante volatility, which is what makes a 2% move in a calm name and
a 6% move in a wild one the same number. That per-asset convention is kept here,
because the whole point of the exercise is to run the paper's mechanism.

POOL FEATURES
-------------
Separate from the model inputs, and used only to define which names the model is
allowed to size: 12-1 momentum, 63-day volatility, the 126-day return and the
close/EMA200 ratio. These are the ``mom_lowvol`` sleeve's own quantities, copied
from ``wf_csmom_variants.py`` so the equal-weight control reproduces its
published row.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd

TRADING_DAYS: Final[float] = 252.0
FFILL_LIMIT: Final[int] = 5

#: Paper slide 18, item 1.
RETURN_LOOKBACKS: Final[tuple[int, ...]] = (1, 21, 63, 126, 252)
#: Paper slide 18, item 2. The deck prints "(16, 28)"; the underlying papers and
#: every implementation of them use (16, 48), which is what the geometric
#: progression 8/24, 16/48, 32/96 obviously intends.
MACD_PAIRS: Final[tuple[tuple[int, int], ...]] = ((8, 24), (16, 48), (32, 96))
#: Paper slide 18, item 3. The deck sweeps l in {10, 21, 63, 126, 252} as a
#: hyperparameter and notes one LSTM cannot handle several at once; two windows
#: (one fast, one slow) is the compromise, and the ablation in run.py drops them.
CPD_LOOKBACKS: Final[tuple[int, ...]] = (21, 63)

VOL_SPAN: Final[int] = 63          # ex-ante daily vol, exponentially weighted
VOL_MIN_PERIODS: Final[int] = 40
VOL_FLOOR_DAILY: Final[float] = 0.004   # ~6.3% annualised; stops a frozen price
CLIP: Final[float] = 5.0                # channel clip, in units of their own scale

#: Pool gates -- the mom_lowvol sleeve's own parameters (wf_csmom_variants.py).
MOM_LOOKBACK: Final[int] = 252
MOM_SKIP: Final[int] = 21
POOL_VOL_WINDOW: Final[int] = 63
EMA_SPAN: Final[int] = 200
EMA_MIN_PERIODS: Final[int] = 100
TREND_LOOKBACK: Final[int] = 126


def channel_names() -> tuple[str, ...]:
    names = [f"nret_{lb}" for lb in RETURN_LOOKBACKS]
    names += [f"macd_{s}_{l}" for s, l in MACD_PAIRS]
    for lb in CPD_LOOKBACKS:
        names += [f"cpd{lb}_severity", f"cpd{lb}_location"]
    return tuple(names)


CHANNELS: Final[tuple[str, ...]] = channel_names()
N_CHANNELS: Final[int] = len(CHANNELS)


def _macd(px: pd.DataFrame, short: int, long: int) -> pd.DataFrame:
    """Volatility-normalised MACD of Baz et al., as the deck's slide 5 cites.

    Identical formula to ``ml_ranker/features.py::_macd`` and
    ``ml_allocator/features.py`` -- ``q = (EMA_S - EMA_L) / std_63(price)``,
    divided by its own trailing 252-day standard deviation.
    """
    price_std = px.rolling(63, min_periods=63).std()
    fast = px.ewm(halflife=short, min_periods=short).mean()
    slow = px.ewm(halflife=long, min_periods=long).mean()
    q = (fast - slow) / price_std.replace(0.0, np.nan)
    scale = q.rolling(252, min_periods=126).std().replace(0.0, np.nan)
    return q / scale


def _cpd_lite(rets: pd.DataFrame, lookback: int,
              fractions: tuple[float, ...] = (0.2, 0.35, 0.5, 0.65, 0.8),
              ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``(severity, location)`` for one lookback window, both trailing-only.

    Every quantity is a rolling window ending at ``t``: the "before" sample is a
    rolling window shifted back by the length of the "after" sample, so no term
    reaches past ``t``. Ties in the argmax go to the earliest candidate, which
    only matters on a dead-flat series where the statistic is zero anyway.
    """
    stats: list[np.ndarray] = []
    locations: list[float] = []
    for frac in fractions:
        c = int(round(frac * lookback))
        n_before, n_after = c, lookback - c
        if n_before < 5 or n_after < 5:
            continue
        after_mean = rets.rolling(n_after, min_periods=n_after).mean()
        after_var = rets.rolling(n_after, min_periods=n_after).var()
        before_mean = rets.rolling(n_before, min_periods=n_before).mean().shift(n_after)
        before_var = rets.rolling(n_before, min_periods=n_before).var().shift(n_after)
        se = np.sqrt(before_var / n_before + after_var / n_after)
        stat = (after_mean - before_mean).abs() / se.replace(0.0, np.nan)
        stats.append(stat.to_numpy(dtype=np.float32))
        locations.append(c / lookback)

    if not stats:
        raise ValueError(f"cpd lookback {lookback} is too short for any split")

    cube = np.stack(stats, axis=0)                      # (candidates, dates, symbols)
    valid = np.isfinite(cube)
    filled = np.where(valid, cube, -np.inf)
    best = filled.argmax(axis=0)
    peak = np.take_along_axis(filled, best[None], axis=0)[0]
    any_valid = valid.any(axis=0)

    severity = np.where(any_valid, np.tanh(np.where(any_valid, peak, 0.0) / 3.0), np.nan)
    location = np.where(any_valid, np.asarray(locations, dtype=np.float32)[best], np.nan)
    index, columns = rets.index, rets.columns
    return (
        pd.DataFrame(severity.astype(np.float32), index=index, columns=columns),
        pd.DataFrame(location.astype(np.float32), index=index, columns=columns),
    )


def build_channels(close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The twelve DMN input channels, date x symbol, all trailing-only."""
    px = close.ffill(limit=FFILL_LIMIT)
    rets = px.pct_change(fill_method=None)

    # Ex-ante daily volatility, exponentially weighted -- the deck's sigma_t.
    sigma = rets.ewm(span=VOL_SPAN, min_periods=VOL_MIN_PERIODS).std()
    sigma = sigma.clip(lower=VOL_FLOOR_DAILY)

    out: dict[str, pd.DataFrame] = {}
    for lb in RETURN_LOOKBACKS:
        raw = px.pct_change(lb, fill_method=None)
        out[f"nret_{lb}"] = raw / (sigma * np.sqrt(float(lb)))
    for short, long in MACD_PAIRS:
        out[f"macd_{short}_{long}"] = _macd(px, short, long)
    for lb in CPD_LOOKBACKS:
        severity, location = _cpd_lite(rets, lb)
        out[f"cpd{lb}_severity"] = severity
        out[f"cpd{lb}_location"] = location

    missing = set(CHANNELS) - set(out)
    if missing:
        raise RuntimeError(f"channel builder missed {sorted(missing)}")
    return {name: out[name] for name in CHANNELS}


@dataclass(frozen=True)
class PoolPanels:
    """The quantities that decide *which* names the model is allowed to size."""

    mom: pd.DataFrame        # 12-1 trailing return
    vol: pd.DataFrame        # 63d daily return std (raw, not annualised)
    ret_126: pd.DataFrame
    ema_gate: pd.DataFrame   # close > EMA200


def build_pool_panels(close: pd.DataFrame) -> PoolPanels:
    """``mom_lowvol``'s own features plus the two trend gates the brief adds."""
    px = close.ffill(limit=FFILL_LIMIT)
    rets = px.pct_change(fill_method=None)
    ema200 = px.ewm(span=EMA_SPAN, min_periods=EMA_MIN_PERIODS).mean()
    return PoolPanels(
        # sleeves._mom_12_1: close[t - skip] / close[t - lookback] - 1
        mom=px.shift(MOM_SKIP) / px.shift(MOM_LOOKBACK) - 1.0,
        vol=rets.rolling(POOL_VOL_WINDOW, min_periods=POOL_VOL_WINDOW // 2).std(),
        ret_126=px.pct_change(TREND_LOOKBACK, fill_method=None),
        ema_gate=px > ema200,
    )


def channel_subset(kind: str) -> tuple[str, ...]:
    """Which channels the network is allowed to see -- for the input ablations.

    ``no_cpd`` deletes the changepoint module, which is the deck's second paper
    (slides 11-18) and the expensive half of the input set. If the full model
    does not beat this, the changepoint work bought nothing here.
    """
    if kind == "full":
        return CHANNELS
    if kind == "no_cpd":
        return tuple(c for c in CHANNELS if not c.startswith("cpd"))
    if kind == "returns_only":
        return tuple(f"nret_{lb}" for lb in RETURN_LOOKBACKS)
    raise ValueError(f"unknown channel subset {kind!r}")


def feature_tensor(channels: dict[str, pd.DataFrame], sessions: pd.DatetimeIndex,
                   symbols: list[str], names: tuple[str, ...] | None = None) -> np.ndarray:
    """``(dates, symbols, channels)`` float32, clipped and NaN-filled with zero.

    Zero is the right fill: every channel is centred on zero by construction (a
    vol-normalised return, a z-scored MACD, a severity that is zero when nothing
    happened), so a missing value enters the LSTM as "no information" rather than
    as a number the model has to learn to distrust.
    """
    names = names or CHANNELS
    stacked = np.empty((len(sessions), len(symbols), len(names)), dtype=np.float32)
    for k, name in enumerate(names):
        frame = channels[name].reindex(index=sessions, columns=symbols)
        values = frame.to_numpy(dtype=np.float32)
        values = np.clip(values, -CLIP, CLIP)
        stacked[:, :, k] = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
    return stacked


def forward_execution_returns(close: pd.DataFrame, sessions: pd.DatetimeIndex,
                              horizon: int = 21) -> np.ndarray:
    """Return from the close *after* the decision to ``horizon`` sessions later.

    The engine decides at the close of ``t`` and executes at the close of
    ``t + 1``, so the return a decision at ``t`` actually earns runs from ``t+1``
    to ``t+1+horizon``. Training on ``t -> t+horizon`` instead would hand the
    model one free day of hindsight at every sample.
    """
    px = close.reindex(sessions).ffill().to_numpy(dtype=np.float64)
    n = len(sessions)
    out = np.full_like(px, np.nan)
    start = np.arange(n) + 1
    end = start + horizon
    ok = end < n
    out[ok] = px[end[ok]] / px[start[ok]] - 1.0
    return out.astype(np.float32)
