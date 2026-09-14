#!/usr/bin/env python3
"""The candidate set the network is allowed to size, and the controls it faces.

The brief fixes this and it is not a free parameter of the study: the model does
not choose *what* to hold, it chooses *how much* of each name in a book that is
already known to work. Everything the network can do lives inside the top thirty
names of the low-volatility momentum pool.

    pool(t)  = PIT Nifty 500 member
               AND >= 1 cr median turnover over 63 sessions   [engine eligibility]
               AND close > EMA200
               AND 126-day return > 0
               AND 63-day volatility <= the cross-sectional median
    cand(t)  = the top 30 of pool(t) by 12-1 momentum

The volatility median is taken over the *engine-eligible* cross-section, before
the two trend gates, which is what ``wf_csmom_variants.py::mom_lowvol_weights``
does. Applying the trend gates first would move the median with the market and
make "the calm half" mean something different in 2020 than in 2021.

THE HARNESS CHECK
-----------------
``mom_lowvol_book`` below drops the two trend gates and takes the top eight,
which is ``mom_lowvol`` at the parameters its walk-forward chose for eight of
its ten folds. Running it through this study's own plumbing must reproduce
``backtest/outputs/wf_mom_lowvol/summary.json`` -- 28.89% CAGR, Sharpe 1.44,
-35.6% drawdown -- and ``run.py`` prints the comparison. If it does not, nothing
downstream is comparable to the leaderboard and the study is void.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd

from features import PoolPanels

TOP_K: Final[int] = 30            # candidates the network sizes
CONTROL_TOP_N: Final[int] = 8     # the bar: equal-weight top-8 (mom_lowvol)
VOL_QUANTILE: Final[float] = 0.5


@dataclass(frozen=True)
class Candidates:
    """Per-date candidate sets as integer column indices into the panel.

    ``index[d]`` holds up to ``top_k`` symbol positions, padded with -1;
    ``mask[d]`` marks the real ones. Integer indices rather than symbol names
    because every consumer (the torch batcher, the turnover scatter, the weight
    books) wants to index a dense array.
    """

    sessions: pd.DatetimeIndex
    symbols: list[str]
    index: np.ndarray   # (dates, top_k) int32, -1 padded
    mask: np.ndarray    # (dates, top_k) bool
    pool_size: np.ndarray  # (dates,) int32 -- names passing every gate
    top_k: int

    def valid_dates(self, minimum: int) -> np.ndarray:
        """Positions whose candidate set is wide enough to be a portfolio."""
        return np.flatnonzero(self.mask.sum(axis=1) >= minimum)

    def symbols_on(self, pos: int) -> list[str]:
        return [self.symbols[i] for i in self.index[pos][self.mask[pos]]]


def _rank_take(score: np.ndarray, allowed: np.ndarray, top_k: int
               ) -> tuple[np.ndarray, np.ndarray]:
    """Top ``top_k`` by ``score`` among ``allowed``, per row, descending."""
    n_dates = score.shape[0]
    index = np.full((n_dates, top_k), -1, dtype=np.int32)
    mask = np.zeros((n_dates, top_k), dtype=bool)
    blocked = ~allowed | ~np.isfinite(score)
    scored = np.where(blocked, -np.inf, score)
    # argpartition would be faster; the full sort keeps the book *ordered* by
    # momentum, which the diagnostics use to talk about rank 1 vs rank 30.
    order = np.argsort(-scored, axis=1, kind="stable")
    for d in range(n_dates):
        row = order[d]
        keep = row[np.isfinite(scored[d, row])][:top_k]
        if len(keep):
            index[d, : len(keep)] = keep
            mask[d, : len(keep)] = True
    return index, mask


def _eligible_arrays(pool: PoolPanels, eligible: pd.DataFrame,
                     sessions: pd.DatetimeIndex, symbols: list[str]
                     ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(engine-eligible & scoreable, momentum, volatility)`` as dense arrays."""
    def take(frame: pd.DataFrame, dtype=np.float64) -> np.ndarray:
        return frame.reindex(index=sessions, columns=symbols).to_numpy(dtype=dtype)

    mom = take(pool.mom)
    vol = take(pool.vol)
    live = eligible.reindex(index=sessions, columns=symbols).fillna(False).to_numpy(bool)
    scoreable = live & np.isfinite(mom) & np.isfinite(vol) & (vol > 0.0)
    return scoreable, mom, vol


def _calm_half(scoreable: np.ndarray, vol: np.ndarray) -> np.ndarray:
    """Names at or below the cross-sectional median volatility, per date."""
    masked = np.where(scoreable, vol, np.nan)
    # Dates before the universe exists are all-NaN by construction; numpy warns
    # about each one and the guard on ``isfinite(cut)`` below already handles it.
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        cut = np.nanquantile(masked, VOL_QUANTILE, axis=1, keepdims=True)
    return scoreable & np.isfinite(cut) & (vol <= cut)


def build_candidates(pool: PoolPanels, eligible: pd.DataFrame,
                     sessions: pd.DatetimeIndex, symbols: list[str],
                     top_k: int = TOP_K) -> Candidates:
    """The gated pool and its top-``top_k`` momentum slice, for every session."""
    scoreable, mom, vol = _eligible_arrays(pool, eligible, sessions, symbols)
    calm = _calm_half(scoreable, vol)

    ret126 = pool.ret_126.reindex(index=sessions, columns=symbols).to_numpy(np.float64)
    ema = pool.ema_gate.reindex(index=sessions, columns=symbols).fillna(False).to_numpy(bool)
    gated = calm & ema & np.isfinite(ret126) & (ret126 > 0.0)

    index, mask = _rank_take(mom, gated, top_k)
    return Candidates(
        sessions=sessions, symbols=symbols, index=index, mask=mask,
        pool_size=gated.sum(axis=1).astype(np.int32), top_k=top_k,
    )


def build_mom_lowvol(pool: PoolPanels, eligible: pd.DataFrame,
                     sessions: pd.DatetimeIndex, symbols: list[str],
                     top_n: int = CONTROL_TOP_N) -> Candidates:
    """``mom_lowvol`` exactly as published: calm half, top-N momentum, no gates."""
    scoreable, mom, vol = _eligible_arrays(pool, eligible, sessions, symbols)
    calm = _calm_half(scoreable, vol)
    index, mask = _rank_take(mom, calm, top_n)
    return Candidates(
        sessions=sessions, symbols=symbols, index=index, mask=mask,
        pool_size=calm.sum(axis=1).astype(np.int32), top_k=top_n,
    )


def inverse_vol_weights(cands: Candidates, pool: PoolPanels, pos: int,
                        cap: float = 0.15) -> np.ndarray:
    """1/vol over one date's candidates, normalised to one and capped."""
    names = cands.index[pos][cands.mask[pos]]
    vol = pool.vol.reindex(index=cands.sessions, columns=cands.symbols).to_numpy(np.float64)
    inv = 1.0 / np.clip(vol[pos, names], 1e-6, None)
    return cap_weights(inv / inv.sum(), cap)


def cap_weights(weights: np.ndarray, cap: float) -> np.ndarray:
    """Normalise to one, clip at ``cap``, redistribute pro rata, repeat.

    Same rule as ``wf_csmom_variants.cap_weights`` -- kept identical so the
    inverse-volatility control here and the published ``csmom_volscaled`` row
    differ in universe and nothing else.
    """
    w = np.asarray(weights, dtype=np.float64)
    total = w.sum()
    if not np.isfinite(total) or total <= 0.0:
        return np.zeros_like(w)
    w = w / total
    if cap * len(w) <= 1.0 + 1e-12:
        return np.full_like(w, 1.0 / len(w))
    for _ in range(64):
        over = w > cap
        if not over.any():
            return w
        excess = float((w[over] - cap).sum())
        w = np.where(over, cap, w)
        free = ~over
        pool_free = float(w[free].sum())
        if pool_free <= 0.0:
            return np.full_like(w, 1.0 / len(w))
        w = np.where(free, w + excess * w / pool_free, w)
    return w / w.sum()
