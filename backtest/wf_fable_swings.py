#!/usr/bin/env python3
"""FABLE's six event-driven swing sleeves, walk-forwarded on the honest universe.

    python3 wf_fable_swings.py --sleeve vcp --out outputs/wf_swing_vcp

`strategies/fable15/engine/sw.py` carries five setup generators — ``sig_breakout``,
``sig_vcp``, ``sig_episodic``, ``sig_pullback``, ``sig_stage2`` — and
``09_swingx.py`` carries a sixth, SWING-X, a breadth-gated breakout book. None of
the six has ever been run on this engine. Each was only ever measured by
FABLE's own backtester, on FABLE's own price panel, over one fixed in-sample /
out-of-sample split, with parameters that were never re-chosen. This module is
the blind version of that study: the same signal logic, on the point-in-time
Nifty 500, with parameters selected fold by fold using only data that ended
before the window they trade.

WHAT THE ORIGINAL STUDY FOUND, AND WHY THIS ONE EXISTS
------------------------------------------------------
`strategies/README.md` records that four of the five sleeves went negative out of
sample on FABLE's own split (IS 2020-07..2023-12, OOS 2024-01..2026-07):

    breakout 35.3% -> 16.4%    vcp      26.8% -> -8.4%
    pullback 44.7% -> -9.5%    stage2   14.2% -> -4.2%
    episodic -1.9% -> -11.0%   swingx   32.5% full period, no OOS curve exported

That is one 2.5-year out-of-sample window on one panel with one parameter set.
This study is nine and a half years of blind folds on a survivorship-free panel
with the parameters re-chosen ten times, so it can say something the original
could not: whether the sleeves ever worked, or whether 2020-2023 was the whole
story.

SIGNAL LOGIC IS COPIED, NOT REINVENTED
--------------------------------------
Every expression in :func:`sig_breakout` .. :func:`sig_swingx` below is
transcribed from ``sw.py`` / ``09_swingx.py``, including the literals this study
does not tune (the 0.95 near-high band, the 0.75 volume dry-up, the 0.30
freshness cap, SWING-X's 0.67 RS percentile and Rs 3cr turnover floor). The
derived panels in :class:`SwingPanels` — ATR20, the moving averages, the 63-day
median turnover, the ``liquid`` mask — are ``sw.py``'s ``SwData`` definitions
verbatim, recomputed on this repo's PIT panel instead of FABLE's
``ohlcv_clean.parquet``. The tuned axes are named per sleeve in :data:`SLEEVE_AXES`
and the untuned literals stay exactly where ``sw.py`` put them.

HOW sw.py's EXITS MAP ONTO THE ENGINE — READ THIS BEFORE COMPARING NAVs
-----------------------------------------------------------------------
``sw.py``'s ``EXITS`` policy is richer than the engine's event mode. ``sw.py``
exits on an initial ATR stop, a chandelier trail from the highest close, a
moving-average break, and (for pullback) a time stop.  The event engine now has
an opt-in close-confirmed SMA exit, so Stage 2's defining exit is represented:

    sw.py rule                        engine equivalent
    ---------------------------------------------------------------------
    stop_atr x ATR20 below entry      the ``stop`` column of the signal row
    episodic's gap_low_stop floor     folded into that same ``stop``
    time_stop (pullback, 40d)         ``max_hold_days``
    chandelier trail                  NOT REPRESENTABLE — no trailing stop
    stage2 sma150 break               next open after confirmed close breach
    other ma_exit / chandelier rules  NOT REPRESENTED

The Stage 2 sleeve has neither a fixed target nor a time stop.  It retains the
initial 3-ATR stop and otherwise runs until a close below the rolling 150-day
SMA; that close is only knowable after the session, so the unified engine sells
at the next available open.  This is one bar more conservative, and actually
executable, than ``sw.py``'s same-close research fill.  The remaining five
sleeves keep their documented target/time approximations because their
chandelier/EMA rules are outside this focused repair.

The consequence: the NAV rows below are *the engine's version* of each sleeve,
not FABLE's. What transfers cleanly, and what the report leans on, is the
candidate-level signal quality — win rate, average net return, profit factor over
every plan the sleeve generated, taken or not — because that measures the edge in
the entry itself under a policy that is identical across all six sleeves and
identical to the one the Donchian reference row was measured under.

``max_stop_pct`` is raised from the engine default of 0.08 to 0.25 for the same
reason: at 0.08 a 2.5-ATR stop on a volatile mid-cap gets floored to 8% and the
sleeve silently stops being ATR-stopped at all, which would make ``stop_atr``
inert on exactly the names where it matters.

SIZING
------
``sw.py`` sizes by risk: ``risk_frac`` of equity divided by the distance to the
stop, capped at ``pos_cap``. That is the engine's ``sizing="risk"`` with
``risk_per_trade_pct`` and ``max_weight``, and :data:`EXIT_POLICY` carries each
sleeve's own pair (1%/10% for the five ``sw.py`` sleeves, 1.5%/15% for SWING-X's
concentrated book). Slots are 10 for all six — SWING-X natively runs 8, but the
whole point of the study is a like-for-like comparison against the Donchian
reference and the rest of the leaderboard, all of which run 10.

SWING-X's BREADTH KILL-SWITCH
-----------------------------
``09_swingx.py`` gates new entries on market breadth: no new positions on a day
when the share of eligible names trading above their 200-day EMA is at or below
``gate``. Breadth here is built exactly as ``03_features.py`` builds it —
``(close > ema200)[eligible].mean(axis=1)`` — but over *this* repo's PIT
eligibility panel rather than FABLE's. The gate is applied by dropping signal
rows on gated dates, which is equivalent to ``run_swing``'s ``entry_gate`` because
a gated signal there never becomes a pending entry. SWING-X's second breadth
rule, the PANIC tightening of every trail to 1.5 ATR below 0.30 breadth, has no
engine equivalent for the same reason the chandelier does not, and is recorded as
absent in ``summary.json`` rather than approximated.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Final, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from data_api import OhlcvStore, Universe  # noqa: E402
from engine import EventConfig, EventConfigPeriod, run_event_backtest  # noqa: E402
from wf_family import Context, build_context, walk_forward  # noqa: E402

SLOTS: Final[int] = 10
MAX_STOP_PCT: Final[float] = 0.25
CRORE: Final[float] = 1.0e7

SLEEVES: Final[tuple[str, ...]] = (
    "breakout", "vcp", "episodic", "pullback", "stage2", "swingx",
)

# The two signal thresholds this study tunes per sleeve, plus the engine's own
# exit knob. Everything else in the sleeve's definition stays at sw.py's literal.
SLEEVE_AXES: Final[dict[str, tuple[str, str, str]]] = {
    "breakout": ("hh_lookback", "vol_mult", "target_r"),
    "vcp": ("contraction", "vol_expand", "target_r"),
    "episodic": ("gap_pct", "vol_mult", "target_r"),
    "pullback": ("touch_window", "slope_days", "target_r"),
    "stage2": ("rs_lookback", "vol_x", "target_r"),
    "swingx": ("nday", "gate", "target_r"),
}

# Eight combos each: two values per signal axis, two profit targets. The sw.py
# default sits inside every range, so the grid brackets the published sleeve
# rather than searching away from it.
DEFAULT_GRIDS: Final[dict[str, str]] = {
    "breakout": "hh_lookback=40,60;vol_mult=1.5,2.0;target_r=2,3",
    "vcp": "contraction=0.55,0.65;vol_expand=1.5,2.0;target_r=2,3",
    "episodic": "gap_pct=0.04,0.05;vol_mult=2.5,3.0;target_r=2,3",
    "pullback": "touch_window=3,5;slope_days=10,20;target_r=2,3",
    # Stage 2 has no profit target; target_r=1 is a schema compatibility value
    # and EventConfig receives target_r=None for this sleeve.
    "stage2": "rs_lookback=63,126;vol_x=1.2,1.3;target_r=1",
    "swingx": "nday=60,100;gate=0.35,0.40;target_r=2,3",
}


@dataclass(frozen=True)
class ExitPolicy:
    """One sleeve's ``sw.py`` exit and sizing rules, as far as they translate.

    ``note`` records what ``sw.py`` actually did, so ``summary.json`` carries the
    approximation rather than hiding it.
    """

    stop_atr: float
    max_hold_days: int | None
    risk_pct: float
    pos_cap: float
    gap_low_stop: bool
    sw_exit: str
    not_represented: tuple[str, ...]
    close_below_sma_window: int = 0
    close_below_sma_min_periods: int = 0

    def __post_init__(self) -> None:
        if self.stop_atr <= 0.0:
            raise ValueError("stop_atr must be > 0")
        if self.max_hold_days is not None and self.max_hold_days < 1:
            raise ValueError("max_hold_days must be >= 1")
        floor_weight = (self.risk_pct / 100.0) / MAX_STOP_PCT
        if floor_weight >= self.pos_cap:
            raise ValueError(
                f"risk sizing is inert: smallest weight {floor_weight:.3f} >= cap "
                f"{self.pos_cap:.3f}"
            )


# Transcribed from sw.py's EXITS dict; max_hold_days and the notes are this
# module's mapping, explained in the module docstring.
EXIT_POLICY: Final[dict[str, ExitPolicy]] = {
    "breakout": ExitPolicy(
        stop_atr=2.5, max_hold_days=60, risk_pct=1.0, pos_cap=0.10, gap_low_stop=False,
        sw_exit="stop 2.5xATR, chandelier 3.0xATR, exit on EMA50 break, no time stop",
        not_represented=("chandelier trail 3.0xATR", "EMA50 break exit"),
    ),
    "vcp": ExitPolicy(
        stop_atr=2.0, max_hold_days=60, risk_pct=1.0, pos_cap=0.10, gap_low_stop=False,
        sw_exit="stop 2.0xATR, chandelier 3.0xATR, exit on EMA50 break, no time stop",
        not_represented=("chandelier trail 3.0xATR", "EMA50 break exit"),
    ),
    "episodic": ExitPolicy(
        stop_atr=2.5, max_hold_days=60, risk_pct=1.0, pos_cap=0.10, gap_low_stop=True,
        sw_exit="stop 2.5xATR floored at 0.995x the entry-bar low, chandelier 3.0xATR",
        not_represented=("chandelier trail 3.0xATR",),
    ),
    "pullback": ExitPolicy(
        stop_atr=1.5, max_hold_days=40, risk_pct=1.0, pos_cap=0.10, gap_low_stop=False,
        sw_exit="stop 1.5xATR, chandelier 2.5xATR, EMA50 break, 40-session time stop",
        not_represented=("chandelier trail 2.5xATR", "EMA50 break exit"),
    ),
    "stage2": ExitPolicy(
        stop_atr=3.0, max_hold_days=None, risk_pct=1.0, pos_cap=0.10, gap_low_stop=False,
        sw_exit="stop 3.0xATR, no trail, exit on SMA150 break",
        not_represented=(),
        close_below_sma_window=150,
        close_below_sma_min_periods=100,
    ),
    "swingx": ExitPolicy(
        stop_atr=2.5, max_hold_days=60, risk_pct=1.5, pos_cap=0.15, gap_low_stop=False,
        sw_exit="stop 2.5xATR, chandelier 3.0-3.5xATR, PANIC trail 1.5xATR below 0.30 breadth",
        not_represented=("chandelier trail", "PANIC trail tightening below 0.30 breadth"),
    ),
}


# --------------------------------------------------------------------------- #
# panels — sw.py's SwData, recomputed on this repo's PIT store
# --------------------------------------------------------------------------- #
class SwingPanels:
    """``sw.py``'s ``SwData`` derived panels, on the engine's trading calendar.

    Every definition here is copied from ``SwData.__init__``. The one addition is
    ``breadth``, which ``sw.py`` reads from FABLE's ``regime.parquet`` and which is
    rebuilt here exactly as ``03_features.py`` builds it, over this study's own
    point-in-time eligibility panel.
    """

    def __init__(self, store: OhlcvStore, universe: Universe) -> None:
        calendar = store.calendar()
        self.open = store.panel("open").reindex(calendar)
        self.high = store.panel("high").reindex(calendar)
        self.low = store.panel("low").reindex(calendar)
        self.close = store.panel("close").reindex(calendar)
        self.volume = store.panel("volume").reindex(calendar)
        self.eligible = universe.eligible_panel.reindex(
            index=calendar, columns=self.close.columns
        ).fillna(False).astype(bool)

        c, h, low = self.close, self.high, self.low
        self.ret = c.pct_change(fill_method=None)
        prev = c.shift(1)
        tr = pd.concat(
            [h - low, (h - prev).abs(), (low - prev).abs()], axis=0
        ).groupby(level=0).max()
        self.atr = tr.rolling(20, min_periods=14).mean()
        self.turn = c * self.volume
        self.med_turn = self.turn.rolling(63, min_periods=40).median()
        self.ma200 = c.rolling(200, min_periods=120).mean()
        self.ema50 = c.ewm(span=50, min_periods=30).mean()
        self.ema20 = c.ewm(span=20, min_periods=12).mean()
        self.sma150 = c.rolling(150, min_periods=100).mean()
        self.vol20 = self.volume.rolling(20, min_periods=14).mean()
        self.vol60 = self.volume.rolling(60, min_periods=40).mean()
        self.mom126 = c.pct_change(126, fill_method=None)
        self.hist = c.notna().cumsum()
        self.liquid = (self.med_turn > CRORE) & (c > 20) & (self.hist >= 126)

        # 03_features.py: breadth = (close > ema200)[eligible].mean(axis=1)
        ema200 = c.ewm(span=200, min_periods=100).mean()
        self.breadth = (c > ema200)[self.eligible].mean(axis=1)
        # 08_swing.py: ew_ret = bd.ret.where(bd.eligible).mean(axis=1)
        self.ew_ret = self.ret.where(self.eligible).mean(axis=1)


def _ew_window_return(panels: SwingPanels, window: int) -> pd.Series:
    """Compounded equal-weight universe return over ``window`` sessions."""
    return (1 + panels.ew_ret).rolling(
        window, min_periods=max(2, int(window * 0.63))
    ).apply(np.prod, raw=True) - 1


# --------------------------------------------------------------------------- #
# signal generators — transcribed from sw.py / 09_swingx.py
# --------------------------------------------------------------------------- #
def sig_breakout(p: SwingPanels, hh_lookback: float, vol_mult: float) -> pd.DataFrame:
    """sw.py ``sig_breakout``; the 60-day window and 2.0x volume are the axes."""
    n = int(hh_lookback)
    hh = p.close.rolling(n, min_periods=max(2, int(n * 2 / 3))).max().shift(1)
    return (p.close > hh) & (p.volume > vol_mult * p.vol20) & (p.close > p.ma200) & p.liquid


def sig_vcp(p: SwingPanels, contraction: float, vol_expand: float) -> pd.DataFrame:
    """sw.py ``sig_vcp``; the 0.65 contraction ratio and 1.5x expansion are the axes."""
    atrp = p.atr / p.close
    contracting = atrp < contraction * atrp.shift(40)
    near_high = p.close > 0.95 * p.close.rolling(60, min_periods=40).max()
    dryup = p.volume.rolling(10, min_periods=7).mean() < 0.75 * p.vol60
    pivot = p.close > p.close.rolling(20, min_periods=14).max().shift(1)
    expand = p.volume > vol_expand * p.vol20
    return (
        contracting.shift(1) & near_high.shift(1) & dryup.shift(1)
        & pivot & expand & (p.close > p.ma200) & p.liquid
    )


def sig_episodic(p: SwingPanels, gap_pct: float, vol_mult: float) -> pd.DataFrame:
    """sw.py ``sig_episodic``; the 5% gap and 3.0x volume surge are the axes."""
    gap = p.open / p.close.shift(1) - 1
    fresh = p.mom126.shift(1) < 0.30
    return (
        (gap > gap_pct)
        & (p.close > p.open)
        & (p.volume > vol_mult * p.vol20.shift(1))
        & fresh
        & p.liquid
    )


def sig_pullback(p: SwingPanels, touch_window: float, slope_days: float) -> pd.DataFrame:
    """sw.py ``sig_pullback``; the 3-day touch window and 10-day EMA50 slope are the axes."""
    w, s = int(touch_window), int(slope_days)
    up = (p.close > p.ema50) & (p.ema50 > p.ema50.shift(s)) & (p.mom126 > 0)
    touched = (p.low <= p.ema20).rolling(w, min_periods=1).max() > 0
    resume = p.close > p.high.shift(1)
    return up & touched.shift(1).fillna(False) & resume & p.liquid


def sig_stage2(p: SwingPanels, rs_lookback: float, vol_x: float) -> pd.DataFrame:
    """sw.py ``sig_stage2``; the 63-day RS window and 1.3x volume expansion are the axes."""
    n = int(rs_lookback)
    cross = (p.close > p.sma150) & (p.close.shift(1) <= p.sma150.shift(1))
    slope_up = p.sma150 > p.sma150.shift(20)
    rs = p.close.pct_change(n, fill_method=None).sub(_ew_window_return(p, n), axis=0)
    volume_x = p.volume.rolling(10, min_periods=7).mean() > vol_x * p.vol60
    return cross & slope_up & (rs > 0) & volume_x & p.liquid


def sig_swingx(p: SwingPanels, nday: float, gate: float) -> pd.DataFrame:
    """09_swingx.py ``make_signal`` with its breadth kill-switch folded in.

    ``rs_pct`` stays at the module's own 0.67 and the turnover floor at Rs 3cr;
    the breakout window and the gate level are the axes. Masking signal rows on
    gated days is equivalent to ``run_swing``'s ``entry_gate``: a signal that
    fires on a gated day never becomes a pending entry there either.
    """
    n = int(nday)
    hh = p.close.rolling(n, min_periods=int(n * 0.7)).max().shift(1)
    rs_rank = p.mom126.where(p.liquid).rank(axis=1, pct=True)
    raw = (
        (p.close > hh)
        & (p.volume > 2.0 * p.vol20)
        & (p.close > p.ma200)
        & (rs_rank > 0.67)
        & (p.med_turn > 3.0 * CRORE)
        & p.liquid
    )
    open_for_business = (p.breadth > gate).reindex(raw.index).fillna(False)
    return raw.where(open_for_business, other=False, axis=0)


SignalFn = Callable[[SwingPanels, float, float], pd.DataFrame]
SIGNAL_FN: Final[dict[str, SignalFn]] = {
    "breakout": sig_breakout,
    "vcp": sig_vcp,
    "episodic": sig_episodic,
    "pullback": sig_pullback,
    "stage2": sig_stage2,
    "swingx": sig_swingx,
}


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SwingWfParams:
    """Two signal thresholds plus the profit target, for one sleeve."""

    sleeve: str
    axis_a: float
    axis_b: float
    target_r: float

    def __post_init__(self) -> None:
        if self.sleeve not in SLEEVES:
            raise ValueError(f"unknown sleeve {self.sleeve!r}")
        if self.target_r <= 0.0:
            raise ValueError("target_r must be > 0")

    @property
    def signal_key(self) -> tuple[float, float]:
        """The two axes the signal list depends on — the cache key."""
        return (self.axis_a, self.axis_b)

    @property
    def label(self) -> str:
        a, b, _ = SLEEVE_AXES[self.sleeve]
        return f"{a}{self.axis_a:g}_{b}{self.axis_b:g}_r{self.target_r:g}"

    def as_dict(self) -> dict[str, Any]:
        a, b, _ = SLEEVE_AXES[self.sleeve]
        return {a: float(self.axis_a), b: float(self.axis_b), "target_r": float(self.target_r)}


def parse_grid(sleeve: str, text: str) -> list[SwingWfParams]:
    axes = wf_family.parse_axes(text, SLEEVE_AXES[sleeve])
    a, b, _ = SLEEVE_AXES[sleeve]
    return [
        SwingWfParams(sleeve=sleeve, axis_a=float(va), axis_b=float(vb), target_r=float(vr))
        for va, vb, vr in itertools.product(axes[a], axes[b], axes["target_r"])
    ]


# --------------------------------------------------------------------------- #
# signal frames
# --------------------------------------------------------------------------- #
def build_signals(panels: SwingPanels, params: SwingWfParams) -> pd.DataFrame:
    """Turn one sleeve's boolean setup panel into an engine signal list.

    ``trigger`` is the signal-day close, so ``_plan_entry`` takes its
    already-confirmed-breakout branch and fills at the next session's open. That
    is one bar earlier in the day than ``run_swing``, which fills at the next
    session's *close*; both are next-session fills off a day-t signal, and
    neither can see the bar it trades on.

    ``stop`` is ``sw.py``'s initial ATR stop measured at the signal close, and
    ``score`` is ``mom126`` because that is what ``run_swing`` ranks surplus
    signals by when more setups fire than there are slots.
    """
    policy = EXIT_POLICY[params.sleeve]
    mask = SIGNAL_FN[params.sleeve](panels, params.axis_a, params.axis_b)
    mask = mask.reindex_like(panels.close).fillna(False).to_numpy(dtype=bool)
    if not mask.any():
        return pd.DataFrame(
            columns=["signal_date", "symbol", "trigger", "stop", "score", "reason"]
        )
    rows, cols = np.nonzero(mask)
    close = panels.close.to_numpy()[rows, cols]
    atr = panels.atr.to_numpy()[rows, cols]
    stop = close - policy.stop_atr * atr
    if policy.gap_low_stop:
        low = panels.low.to_numpy()[rows, cols]
        stop = np.where(np.isfinite(low), np.maximum(stop, low * 0.995), stop)
    score = np.nan_to_num(panels.mom126.to_numpy()[rows, cols], nan=0.0)
    frame = pd.DataFrame(
        {
            "signal_date": panels.close.index[rows],
            "symbol": panels.close.columns[cols].astype(str),
            "trigger": close,
            "stop": stop,
            "score": score,
            "reason": f"{params.sleeve}_{SLEEVE_AXES[params.sleeve][0]}{params.axis_a:g}"
                      f"_{SLEEVE_AXES[params.sleeve][1]}{params.axis_b:g}",
        }
    )
    good = (
        np.isfinite(frame["trigger"]) & np.isfinite(frame["stop"])
        & (frame["stop"] > 0.0) & (frame["stop"] < frame["trigger"])
    )
    return frame.loc[good].reset_index(drop=True)


class SignalCache:
    """One signal list per ``(axis_a, axis_b)``, built over the whole panel.

    ``target_r`` is pure execution, so it re-uses the list — the same trick that
    makes ``wf_donchian``'s event-mode walk-forward affordable.
    """

    def __init__(self, panels: SwingPanels, universe: Universe, sleeve: str) -> None:
        self._panels = panels
        self._universe = universe
        self._sleeve = sleeve
        self._by_key: dict[tuple[float, float], pd.DataFrame] = {}
        self.hits = 0
        self.misses = 0

    def signals(self, params: SwingWfParams) -> pd.DataFrame:
        key = params.signal_key
        cached = self._by_key.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        built = build_signals(self._panels, params)
        if not built.empty:
            built = self._universe.filter_signals(built)
        self._by_key[key] = built
        return built

    def signal_counts(self) -> dict[str, int]:
        a, b, _ = SLEEVE_AXES[self._sleeve]
        return {
            f"{a}{va:g}_{b}{vb:g}": int(len(df)) for (va, vb), df in self._by_key.items()
        }


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
class SwingRunner:
    """``run(params, start, end) -> nav``, keeping the blind folds' candidates.

    ``run_event_backtest`` reports per-signal quality over *every* plan a sleeve
    produced, taken or skipped for want of a slot. Those statistics are the part
    of an event strategy that a 10-slot NAV hides, so the candidate frames from
    the blind test windows — and only those; train windows would leak — are kept
    and pooled once the walk-forward is done.
    """

    def __init__(
        self, cache: SignalCache, store: OhlcvStore, universe: Universe,
        settings: Any, sleeve: str, test_windows: set[tuple[pd.Timestamp, pd.Timestamp]],
    ) -> None:
        self._cache = cache
        self._store = store
        self._universe = universe
        self._settings = settings
        self._sleeve = sleeve
        self._test_windows = test_windows
        self._policy = EXIT_POLICY[sleeve]
        self.oos_candidates: dict[tuple[str, pd.Timestamp, pd.Timestamp], pd.DataFrame] = {}
        self.oos_extra: dict[tuple[str, pd.Timestamp, pd.Timestamp], dict[str, Any]] = {}

    def _config(self, params: SwingWfParams) -> EventConfig:
        policy = self._policy
        return EventConfig(
            strategy=f"{self._sleeve}_{params.label}",
            max_hold_days=policy.max_hold_days,
            target_r=None if self._sleeve == "stage2" else params.target_r,
            max_stop_pct=MAX_STOP_PCT,
            cost_model=self._settings.cost_model,
            cost_bps=self._settings.cost_bps,
            capital=self._settings.capital,
            slippage_bps=self._settings.slippage_bps,
            slots=SLOTS,
            sizing="risk",
            risk_per_trade_pct=policy.risk_pct,
            max_weight=policy.pos_cap,
            close_below_sma_window=policy.close_below_sma_window,
            close_below_sma_min_periods=policy.close_below_sma_min_periods,
        )

    def __call__(
        self, params: SwingWfParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        cfg = self._config(params)
        signals = self._cache.signals(params)
        result = run_event_backtest(
            self._store, signals, cfg, start, end,
            self._universe, getattr(self._universe, "label", ""),
        )
        if (pd.Timestamp(start), pd.Timestamp(end)) in self._test_windows:
            key = (params.label, pd.Timestamp(start), pd.Timestamp(end))
            self.oos_candidates[key] = result.candidates
            self.oos_extra[key] = dict(result.config_extra)
        return pd.Series(result.nav)

    def run_schedule(
        self,
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """One uninterrupted EVENT replay with fold rules locked by signal date."""
        if not schedule:
            raise ValueError("empty swing event schedule")
        pieces: list[pd.DataFrame] = []
        periods: list[EventConfigPeriod] = []
        for item in schedule:
            params = item.params
            if not isinstance(params, SwingWfParams):
                raise TypeError("swing schedule contains an unexpected parameter type")
            frame = self._cache.signals(params)
            signal_dates = pd.to_datetime(frame["signal_date"], errors="coerce")
            pieces.append(
                frame.loc[
                    (signal_dates >= item.active_start) & (signal_dates <= item.active_end)
                ].copy()
            )
            periods.append(
                EventConfigPeriod(item.active_start, item.active_end, self._config(params))
            )

        signals = pd.concat(pieces, ignore_index=True)
        cfg = replace(
            periods[0].config,
            strategy=f"{self._sleeve}_continuous_walkforward",
        )
        result = run_event_backtest(
            self._store,
            signals,
            cfg,
            start,
            end,
            self._universe,
            getattr(self._universe, "label", ""),
            config_schedule=periods,
        )

        candidate_dates = pd.to_datetime(result.candidates.get("signal_date"), errors="coerce")
        selected_dates = pd.to_datetime(result.signals.get("signal_date"), errors="coerce")
        for item in schedule:
            params = item.params
            assert isinstance(params, SwingWfParams)
            key = (params.label, item.test_start, item.test_end)
            mask = (candidate_dates >= item.test_start) & (candidate_dates <= item.test_end)
            self.oos_candidates[key] = result.candidates.loc[mask].copy()
            signal_mask = (selected_dates >= item.test_start) & (selected_dates <= item.test_end)
            self.oos_extra[key] = {
                "n_signals": int(signal_mask.sum()),
                "n_candidate_plans": int(mask.sum()),
            }
        return pd.Series(result.nav)


CANDIDATE_COLUMNS: Final[tuple[str, ...]] = (
    "symbol", "signal_date", "entry_date", "exit_date", "entry_price", "exit_price",
    "stop", "target", "exit_reason", "hold_sessions", "gross_return_pct",
    "net_return_pct", "net_r", "mfe_pct", "mae_pct", "score",
)


def signal_quality(candidates: pd.DataFrame) -> dict[str, Any]:
    """Win rate / average net / profit factor over every plan, taken or not."""
    if candidates.empty:
        return {"n_candidates": 0}
    net = pd.to_numeric(candidates["net_return_pct"], errors="coerce").dropna()
    net_r = pd.to_numeric(candidates["net_r"], errors="coerce").dropna()
    gains, losses = float(net[net > 0].sum()), float(-net[net < 0].sum())
    reasons = candidates["exit_reason"].value_counts(normalize=True) * 100.0
    return {
        "n_candidates": int(len(candidates)),
        "win_rate_pct": round(float((net > 0).mean() * 100.0), 2),
        "avg_net_return_pct": round(float(net.mean()), 3),
        "median_net_return_pct": round(float(net.median()), 3),
        "avg_net_r": round(float(net_r.mean()), 3),
        "profit_factor": round(gains / losses, 3) if losses > 0 else None,
        "avg_hold_sessions": round(
            float(pd.to_numeric(candidates["hold_sessions"], errors="coerce").mean()), 1
        ),
        "exit_reason_pct": {str(k): round(float(v), 1) for k, v in reasons.items()},
    }


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sleeve", required=True, choices=list(SLEEVES))
    wf_family.add_common_args(p, default_grid="", default_rebalance="event")
    p.set_defaults(min_history_days=200)  # shared panel's longest trend baseline
    args = p.parse_args()
    if not args.grid:
        args.grid = DEFAULT_GRIDS[args.sleeve]

    started = time.time()
    combos = parse_grid(args.sleeve, args.grid)
    if len(combos) > 8:
        raise ValueError(f"grid has {len(combos)} combos; this study caps sleeves at 8")

    ctx: Context = build_context(args)
    print(f"building {args.sleeve} panels over {len(ctx.store)} symbols")
    panels = SwingPanels(ctx.store, ctx.universe)
    breadth = panels.breadth.reindex(ctx.sessions)
    print(f"  breadth (share above EMA200): min {breadth.min():.2f} "
          f"median {breadth.median():.2f} max {breadth.max():.2f}")

    cache = SignalCache(panels, ctx.universe, args.sleeve)
    test_windows = {(ts, te) for _, ts, te in ctx.folds}
    runner = SwingRunner(
        cache, ctx.store, ctx.universe, ctx.settings, args.sleeve, test_windows
    )
    policy = EXIT_POLICY[args.sleeve]
    a, b, _ = SLEEVE_AXES[args.sleeve]
    fields = {a: lambda q: q.axis_a, b: lambda q: q.axis_b,
              "target_r": lambda q: q.target_r}

    def extra_summary() -> dict[str, Any]:
        return {
            "family": "fable_swing",
            "sleeve": args.sleeve,
            "source": "backtest/strategy_sources/fable15/sw.py"
                      if args.sleeve != "swingx"
                      else "fable15 engine 09_swingx.py (origin folder deleted 2026-08-02; git history)",
            "mode_note": (
                "event-driven replay, not a rebalanced book: entries at t+1 open, "
                f"stop/target/time exits, {SLOTS} concurrent slots, risk-sized"
            ),
            "continuity": (
                "one uninterrupted OOS event book; parameters are selected by "
                "signal_date and live positions retain their entry-fold rules"
            ),
            "slots": SLOTS,
            "sizing": {"mode": "risk", "risk_per_trade_pct": policy.risk_pct,
                       "max_weight": policy.pos_cap},
            "exit_policy": {
                "sw_py_exit": policy.sw_exit,
                "engine_stop_atr": policy.stop_atr,
                "engine_max_hold_days": policy.max_hold_days,
                "engine_max_stop_pct": MAX_STOP_PCT,
                "engine_target_r": None if args.sleeve == "stage2" else "walk-forward-selected",
                "close_below_sma_window": policy.close_below_sma_window,
                "close_below_sma_min_periods": policy.close_below_sma_min_periods,
                "moving_exit_execution": (
                    "next available open after a close below the causal rolling SMA"
                    if policy.close_below_sma_window else None
                ),
                "gap_low_stop": policy.gap_low_stop,
                "not_represented_by_engine": list(policy.not_represented),
            },
            "signals_built": cache.signal_counts(),
            "cache": {"signal_lists_built": cache.misses, "reused": cache.hits},
        }

    summary = walk_forward(
        ctx, args,
        strategy=f"fable_swing_{args.sleeve}_walkforward",
        combos=combos,
        run=runner,
        run_schedule=runner.run_schedule,
        param_fields=fields,
        # Ties break toward the looser signal axis: it is the less selective bet
        # and so the one whose result rests on more trades.
        tie_break=lambda q: float(q.axis_a),
        extra_summary=extra_summary,
    )

    # Pool the blind folds' candidates: the per-signal edge the 10-slot NAV hides.
    by_values = {(q.axis_a, q.axis_b, q.target_r): q.label for q in combos}
    pieces: list[pd.DataFrame] = []
    slot_pressure: dict[str, dict[str, Any]] = {}
    for row, (_, test_start, test_end) in zip(summary["chosen_params_by_fold"], ctx.folds):
        label = by_values[(float(row[a]), float(row[b]), float(row["target_r"]))]
        key = (label, test_start, test_end)
        slot_pressure[str(row["fold"])] = {
            k: v for k, v in runner.oos_extra.get(key, {}).items()
            if k in ("n_signals", "n_candidate_plans", "n_plans_skipped_no_slot")
        }
        frame = runner.oos_candidates.get(key)
        if frame is None or frame.empty:
            continue
        piece = frame.copy()
        piece["fold"] = row["fold"]
        piece["chosen_params"] = label
        pieces.append(piece)

    pooled = (
        pd.concat(pieces, ignore_index=True) if pieces
        else pd.DataFrame(columns=[*CANDIDATE_COLUMNS, "fold", "chosen_params"])
    )
    keep = [c for c in (*CANDIDATE_COLUMNS, "fold", "chosen_params") if c in pooled.columns]
    pooled.loc[:, keep].to_csv(args.out / "candidates.csv", index=False)

    quality = {
        "note": "every plan the sleeve generated inside a blind test window, taken "
                "or skipped for want of a slot, costed at the nominal slot order size",
        "blind_pooled": signal_quality(pooled),
        "by_fold": {
            str(row["fold"]): signal_quality(
                pooled[pooled["fold"] == row["fold"]] if len(pooled) else pooled
            )
            for row in summary["chosen_params_by_fold"]
        },
        "slot_pressure": slot_pressure,
    }
    (args.out / "signal_quality.json").write_text(json.dumps(quality, indent=2))

    q = quality["blind_pooled"]
    if q["n_candidates"]:
        print(f"\nblind signal quality ({q['n_candidates']} candidate plans): "
              f"win {q['win_rate_pct']}%  avg net {q['avg_net_return_pct']}%  "
              f"avg net R {q['avg_net_r']}  PF {q['profit_factor']}")
    else:
        print("\nblind signal quality: the sleeve produced no candidate plans")
    print(f"total {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
