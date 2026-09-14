#!/usr/bin/env python3
"""The classical trend books, the DMA ladder, the final stack, and EQ-STACK — blind.

    python3 studies/wf_classical_overlays.py --study classical --family tsmom --out outputs/wf_classical_tsmom
    python3 studies/wf_classical_overlays.py --study dma        --out outputs/wf_dma_ladder
    python3 studies/wf_classical_overlays.py --study finalstack --out outputs/wf_final_stack
    python3 studies/wf_classical_overlays.py --study eqstack    --out outputs/wf_eqstack

Four studies that complete the repo's blind-test coverage. All four use the
protocol every other family here uses — PIT Nifty-500 panel with the delisted
names kept, ≥ ₹1 cr / 63-day turnover filter, expanding train from 2014, ten
12-month blind folds from 2017-01-02, parameters locked before each window
opens, Groww itemised delivery costs plus 5 bps slippage, ₹10 lakh capital,
monthly rebalance — via ``wf_family``. The one exception is ``eqstack``, which
is a NAV-level blend of already-built sleeves and is documented as such below.

STUDY 1 — ``classical``: TSMOM / Intermediate / MACD
----------------------------------------------------
The three classical trend signals from Zohren's "Momentum Transformer" deck, as
implemented in ``strategies/columbia/code/strategies.py``. The formulas are
copied from there verbatim (see ``_tsmom_signal`` etc. below for the
attribution on each):

    TSMOM         sign(r_252)                             (Moskowitz et al.)
    Intermediate  (1-w) sign(r_252) + w sign(r_21)        (Garg et al.)
    MACD          Baz et al. three-scale MACD, clipped    (Baz et al.)

**These books are breadth-diluted by design and this run does not pretend
otherwise.** A signal-positive filter over the PIT Nifty 500 selects two to four
hundred names, so an equal-weight long-only book over them is a slightly tilted
index fund. That is exactly what ``strategies/columbia`` reported at roughly
5-6% CAGR, and the reason the leaderboard's "Families deliberately NOT
walk-forwarded" section skipped them.

The other half of that skip note said these signals are built for a
**vol-targeting** engine that scales gross exposure by ``sigma_target /
sigma_ex-ante``, which this engine cannot express — it is long-only and fully
invested. That remains true and this run does not rebuild it, because the
question has already been answered: ``results/reports/LEAP_VOLTARGET_REPORT.md`` unpins
exposure on the champion mix and finds vol-targeted leverage turns 22.30% CAGR
at -23.73% drawdown into **19.58% at -26.40%** under the briefed configuration —
worse on both axes. Whatever these books are missing, the missing piece has been
measured and it does not pay.

So: run for the record, reported as diluted, with the mechanism they were
designed for cited rather than re-derived.

The only thing tuned is the blend weight ``w`` and the ``clip`` threshold a name
must clear to be held. Book = equal weight over eligible names whose signal
exceeds ``clip``; a signal-empty day sits in cash at 0%.

STUDY 2 — ``dma``: the moving-average ladder over our best equity book
----------------------------------------------------------------------
``strategies/columbia/code/dma_ladder.py`` builds two independent overlays: an
INDEX filter (hold the whole book only while NIFTY500 TRI > its own MA) and a
STOCK gate (drop held names trading below their own SMA and redistribute).
`docs/` audit called the ladder the most-overfit artefact in the columbia study.
It has never been tested blind. This is that test.

The book underneath is **pinned**: 12-1 cross-sectional momentum, top 20, equal
weight, monthly — `lookback=252, skip_recent=21, top_n=20`, which
``results/reports/LEAP_CAGRFIRST_REPORT.md`` §6 identifies as the best no-search equity
book in the repo (24.12% CAGR / 1.08 Sharpe / -47.1% MaxDD, blind). Nothing
about the book is re-tuned; the walk-forward searches only the overlay, and
``gate=none`` is a point in the grid, so it is free to reject the ladder
outright.

STUDY 3 — ``finalstack``: sector allow-mask + index regime, on our book
-----------------------------------------------------------------------
``strategies/columbia/code/final_stack.py`` stacks three edges: a sector-top-k
allow mask (``sector_overlay.top_k_allow``, 126-day sector-benchmark momentum),
an index MA regime filter, and the controlled-momentum book. Here the third is
replaced by our pinned 12-1 top-20 book, so the two overlays are the only thing
measured, and both `sector_k=0` (off) and `regime_ma=0` (off) are grid points.

The sector crosswalk is ported from ``sector_overlay.py`` unchanged. Its
coverage is checked against ``wf_sectors.MIN_CLASSIFIED_PCT`` before the gate is
trusted, because ``top_k_allow`` **drops** unclassified names rather than
letting them bypass — on a panel whose unclassified tail is mostly delisted
companies that is a survivorship-flavoured filter, and the run says so out loud
either way.

STUDY 4 — ``eqstack``: the EQ-STACK construction, on our sleeves
----------------------------------------------------------------
``strategies/fable15/engine/10_stack.py`` LOCKED spec: 70% momentum sleeve + 30%
VCP swing sleeve as the cash book, plus an always-on +0.25x GOLDBEES and +0.25x
LTGILTBEES diversifier charged financing at 6.5%/yr on notional, plus a tactical
short-Nifty leg sized 0.5x while a fast breadth signal is off.

**The short leg is skipped, and that is an adjudicated decision rather than an
omission.** ``wf_regime_stack`` walk-forwarded a breadth-triggered defensive
switch on this panel: it activated in six years and helped in exactly one,
finishing 17.03% / 0.93 / -39.8% against the unhedged book's 18.48% / 0.97 /
-37.6% — worse on all three axes, including the drawdown a hedge is bought for.
See ``results/record/WALKFORWARD_LEADERBOARD.md`` § "Addendum — Regime-Switching Crash
Hedge". Re-testing the same trigger with a different notional would re-answer a
settled question.

This study is a NAV-level blend of curves built elsewhere, so **it is not one
blind number** — each sleeve carries its own bias posture and the report labels
them individually. Run it last, and it reports whichever VCP curve exists.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Sequence
from typing import Any, Callable, Final

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

import wf_family  # noqa: E402
from data_api import DATA_DIR, load_ohlcv_csv  # noqa: E402
from engine import MarketView, PortfolioConfig, performance_metrics, run_portfolio_backtest  # noqa: E402
from leap_cagrfirst.skipmom import skip_momentum_rank_fn  # noqa: E402
from wf_csmom_variants import (  # noqa: E402
    VOL_SPLITS,
    FeatureCache,
    Features,
    MomLowVolParams,
    mom_lowvol_weights,
)
from wf_sectors import MIN_CLASSIFIED_PCT  # noqa: E402

REPO: Final[Path] = _bootstrap.REPO
PIT_PACKAGE: Final[Path] = DATA_DIR / "pit" / "pit_nifty500_package"
BENCH_DIR: Final[Path] = PIT_PACKAGE / "benchmarks"
SECTOR_MAP_CSV: Final[Path] = PIT_PACKAGE / "universe" / "reference" / "sector_map.csv"
TRI_CSV: Final[Path] = BENCH_DIR / "NIFTY500_TRI.csv"
OVERLAY_DIR: Final[Path] = DATA_DIR / "overlays"
INDEX_DIR: Final[Path] = DATA_DIR / "indices"

# The pinned equity book every overlay study sits on top of: classic 12-1
# cross-sectional momentum, top 20, equal weight. Blind 24.12% / 1.08 / -47.1%
# (results/reports/LEAP_CAGRFIRST_REPORT.md, backtest/outputs/wf_leap_cagrfirst_mom121_fixed).
BOOK_LOOKBACK: Final[int] = 252
BOOK_SKIP: Final[int] = 21
BOOK_TOP_N: Final[int] = 20

# The alternative base book: `wf_csmom_variants`'s mom_lowvol, pinned at its own
# blind winner (8 of 10 folds chose top_n=8, all ten chose vol_split=median).
# Blind 28.89% / 1.44 / -35.6% — the best risk-adjusted equity row in the repo.
LOWVOL_TOP_N: Final[int] = 8
LOWVOL_SPLIT: Final[str] = "median"

_YEAR: Final[int] = 252
_MONTH: Final[int] = 21


# =========================================================================== #
# STUDY 1 — the classical signals
#
# Formulas copied from strategies/columbia/code/strategies.py, which implements
# the three baselines of Zohren et al., "Trading with the Momentum Transformer".
# Every frame is info-through-t: no shift is applied here because the engine
# decides at the close of t and executes at the close of t+1.
# =========================================================================== #
_MACD_SCALES: Final[tuple[tuple[int, int], ...]] = ((8, 24), (16, 48), (32, 96))
_MACD_SHORT_STD: Final[int] = 63
_MACD_LONG_STD: Final[int] = _YEAR


def _trailing_return(close: pd.DataFrame, window: int) -> pd.DataFrame:
    """``strategies.py::_trailing_return`` — simple trailing return, NaN until full."""
    return close / close.shift(window) - 1.0


def _tsmom_signal(close: pd.DataFrame) -> pd.DataFrame:
    """``strategies.py::tsmom`` — sign of the 252-day trailing return."""
    return np.sign(_trailing_return(close, _YEAR))


def _intermediate_signal(close: pd.DataFrame, w: float) -> pd.DataFrame:
    """``strategies.py::intermediate`` — (1-w)·sign(r_252) + w·sign(r_21)."""
    slow = np.sign(_trailing_return(close, _YEAR))
    fast = np.sign(_trailing_return(close, _MONTH))
    return (1.0 - w) * slow + w * fast


def _halflife(span: int) -> float:
    """``strategies.py::_halflife`` — Baz et al. halflife: log(0.5)/log(1 - 1/span)."""
    return math.log(0.5) / math.log(1.0 - 1.0 / span)


def _macd_scale(close: pd.DataFrame, short: int, long: int) -> pd.DataFrame:
    """``strategies.py::_macd_scale`` — single-scale Baz et al. MACD trend signal."""
    m = close.ewm(halflife=_halflife(short)).mean() - close.ewm(halflife=_halflife(long)).mean()
    q = m / close.rolling(_MACD_SHORT_STD).std()
    z = q / q.rolling(_MACD_LONG_STD).std()
    return z * np.exp(-(z**2) / 4.0) / 0.89


def _macd_signal(close: pd.DataFrame) -> pd.DataFrame:
    """``strategies.py::macd`` — the three scales averaged, clipped to [-1, 1]."""
    scales = [_macd_scale(close, short, long) for short, long in _MACD_SCALES]
    return (sum(scales) / len(scales)).clip(-1.0, 1.0)


CLASSICAL_FAMILIES: Final[tuple[str, ...]] = ("tsmom", "intermediate", "macd")


def classical_signal(close: pd.DataFrame, family: str, w: float) -> pd.DataFrame:
    if family == "tsmom":
        return _tsmom_signal(close)
    if family == "intermediate":
        return _intermediate_signal(close, w)
    if family == "macd":
        return _macd_signal(close)
    raise ValueError(f"unknown classical family {family!r}")


@dataclass(frozen=True)
class ClassicalParams:
    """Blend weight (Intermediate only) and the threshold a name must clear."""

    family: str
    w: float
    clip: float

    @property
    def label(self) -> str:
        blend = f"_w{self.w:g}" if self.family == "intermediate" else ""
        return f"{self.family}{blend}_clip{self.clip:g}"

    def as_dict(self) -> dict[str, Any]:
        return {"family": self.family, "w": float(self.w), "clip": float(self.clip)}


def classical_grid(family: str, text: str) -> list[ClassicalParams]:
    axes = wf_family.parse_axes(text, ("w", "clip"))
    combos = [
        ClassicalParams(family=family, w=float(w), clip=float(c))
        for w in axes["w"]
        for c in axes["clip"]
    ]
    # sign(r) is +/-1, so every clip in [0, 1) selects the identical book and the
    # extra grid points would be duplicate combos dressed as a search.
    if family in {"tsmom", "intermediate"}:
        seen: set[tuple[float, float]] = set()
        deduped: list[ClassicalParams] = []
        for c in combos:
            key = (c.w if family == "intermediate" else 0.0, _effective_clip(c))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(c)
        combos = deduped
    if not combos:
        raise ValueError("empty --grid")
    return combos


def _effective_clip(params: ClassicalParams) -> float:
    """The distinct book a clip selects, given the signal's discrete levels."""
    if params.family == "tsmom":
        return 0.0
    if params.family == "intermediate":
        # sign(.) is in {-1, 0, 1}, so the blend takes only the nine values
        # a(1-w) + bw. A clip selects a book by which of those it clears.
        w = params.w
        levels = sorted({a * (1.0 - w) + b * w for a in (-1, 0, 1) for b in (-1, 0, 1)})
        above = [lv for lv in levels if lv > params.clip]
        return float(min(above)) - 1e-9 if above else 2.0
    return params.clip


class SignalCache:
    """One signal frame per (family, w); the fold loop asks for the same ones."""

    def __init__(self, close: pd.DataFrame) -> None:
        self._close = close
        self._frames: dict[tuple[str, float], pd.DataFrame] = {}

    def frame(self, family: str, w: float) -> pd.DataFrame:
        key = (family, w if family == "intermediate" else 0.0)
        if key not in self._frames:
            print(f"    computing {family} signal frame (w={key[1]:g}) ...", flush=True)
            self._frames[key] = classical_signal(self._close, family, w)
        return self._frames[key]


def classical_weight_fn(signal: pd.DataFrame, clip: float, held_log: list[int]):
    """Equal weight over eligible names whose signal exceeds ``clip``."""
    index = signal.index

    def weight_fn(view: MarketView) -> pd.Series:
        pos = int(index.searchsorted(view.as_of, side="right")) - 1
        if pos < 0:
            return pd.Series(dtype=float)
        row = signal.iloc[pos]
        names = [s for s in view.eligible if s in row.index]
        scores = row.reindex(names).dropna()
        chosen = scores.index[scores.to_numpy() > clip]
        held_log.append(len(chosen))
        if len(chosen) == 0:
            return pd.Series(dtype=float)
        return pd.Series(1.0 / len(chosen), index=chosen, dtype=float)

    return weight_fn


# =========================================================================== #
# The base books the overlay studies gate
#
# Both are PINNED at their own blind winners and never retuned here, so the
# overlay is the only thing the walk-forward searches. Each exposes the same two
# operations: pick the book (optionally restricted to a sector allow-set, applied
# BEFORE the top-N cut) and weight it (equal, with a short book leaving the
# balance in cash — except after a stock gate, where dma_ladder redistributes the
# dropped names' weight across the passers).
# =========================================================================== #
BOOKS: Final[tuple[str, ...]] = ("mom121", "mom_lowvol")

# Where each book's own blind number comes from, so a summary.json says which
# control its overlay rows should be read against.
BOOK_REFERENCE: Final[dict[str, str]] = {
    "mom121": "backtest/outputs/wf_leap_cagrfirst_mom121_fixed "
              "(24.12% CAGR / 1.08 Sharpe / -47.1% MaxDD, blind); "
              "results/reports/LEAP_CAGRFIRST_REPORT.md",
    "mom_lowvol": "backtest/outputs/wf_mom_lowvol "
                  "(28.89% CAGR / 1.44 Sharpe / -35.6% MaxDD, blind); "
                  "WALKFORWARD_LEADERBOARD.md, the Columbia sleeve-file section",
}


def mom_lowvol_picks(
    features: Features, params: MomLowVolParams, allow: set[str] | None = None
) -> list[str]:
    """``wf_csmom_variants.mom_lowvol_weights``' selection, with a sector hook.

    Mirrors that function line for line so a sector mask can be injected between
    the volatility split and the momentum cut. ``verify_mom_lowvol`` asserts the
    two agree when no mask is passed, so this cannot drift from the sleeve it
    claims to reproduce.

    The volatility cut is taken over the WHOLE eligible cross-section before the
    mask is applied, which is the faithful ordering: "the calm half of the
    market" is a market-wide statement, and re-deriving it inside three sectors
    would make the gate change what the sleeve means rather than just restrict it.
    """
    frame = pd.concat(
        [features.mom.rename("mom"), features.vol.rename("vol")], axis=1
    ).dropna()
    if frame.empty:
        return []
    cut = float(frame["vol"].quantile(VOL_SPLITS[params.vol_split]))
    calm = frame[frame["vol"] <= cut]
    if allow is not None:
        calm = calm.loc[[s for s in calm.index if s in allow]]
    if calm.empty:
        return []
    return list(calm["mom"].nlargest(params.top_n).index)


def verify_mom_lowvol(features: Features, params: MomLowVolParams) -> None:
    """Assert the local selection reproduces the sleeve's own weights exactly."""
    theirs = mom_lowvol_weights(features, params)
    mine = equal_weights(mom_lowvol_picks(features, params), denominator=params.top_n)
    if not theirs.equals(mine):
        raise AssertionError(
            "mom_lowvol_picks no longer reproduces wf_csmom_variants.mom_lowvol_weights"
        )


def equal_weights(picks: Sequence[str], denominator: int | None = None) -> pd.Series:
    """Equal weight over ``picks``.

    ``denominator`` pins the divisor so a short book leaves cash rather than
    concentrating — that is what both base books do ungated. After a stock gate
    it is left None, so the dropped names' weight redistributes across the
    passers, which is ``dma_ladder.stock_ma_gate``'s documented behaviour.
    """
    if not picks:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / (denominator or len(picks)), index=list(picks), dtype=float)


@dataclass
class BaseBook:
    """One pinned equity book, ready to be gated.

    ``ungated_denominator`` is each book's OWN published weighting convention,
    and the two genuinely differ: the engine's rank path normalises over the
    names it actually picked (``engine._target_from_ranks`` uses
    ``1/len(picked)``), while ``wf_csmom_variants._book`` divides by ``top_n`` so
    a short book leaves the balance in cash. Honouring each book's own rule is
    what lets both ungated controls reproduce their published curves exactly.
    Once a gate has *removed* names the divisor is dropped in both cases, because
    both ``dma_ladder.stock_ma_gate`` and ``final_stack.selection_weights``
    redistribute the removed weight across the survivors.
    """

    name: str
    picks: Callable[[MarketView, set[str] | None], list[str]]
    ungated_denominator: int | None
    label: str


def build_base_book(name: str) -> BaseBook:
    if name == "mom121":
        rank_fn = skip_momentum_rank_fn(BOOK_LOOKBACK, BOOK_SKIP)

        def picks(view: MarketView, allow: set[str] | None) -> list[str]:
            scores = rank_fn(view)
            if allow is not None and len(scores):
                scores = scores[[s in allow for s in scores.index]]
            if not len(scores):
                return []
            return list(scores.sort_values(ascending=False).index[:BOOK_TOP_N])

        return BaseBook(
            name=name, picks=picks, ungated_denominator=None,
            label=(f"12-1 cross-sectional momentum (lookback={BOOK_LOOKBACK}, "
                   f"skip_recent={BOOK_SKIP}), top {BOOK_TOP_N}"),
        )

    if name == "mom_lowvol":
        params = MomLowVolParams(top_n=LOWVOL_TOP_N, vol_split=LOWVOL_SPLIT)
        cache = FeatureCache()
        verified = False

        def picks(view: MarketView, allow: set[str] | None) -> list[str]:
            nonlocal verified
            features = cache.features(view)
            if features.empty:
                return []
            if not verified:
                verify_mom_lowvol(features, params)
                verified = True
            return mom_lowvol_picks(features, params, allow)

        return BaseBook(
            name=name, picks=picks, ungated_denominator=LOWVOL_TOP_N,
            label=(f"mom_lowvol: 12-1 momentum inside the {LOWVOL_SPLIT} "
                   f"low-volatility half, top {LOWVOL_TOP_N}"),
        )

    raise ValueError(f"unknown base book {name!r}")


# =========================================================================== #
# STUDY 2 — the DMA ladder
#
# Ported from strategies/columbia/code/dma_ladder.py. Two independent overlays:
# an index MA filter applied at the weight level (so the switch to and from cash
# is charged), and a stock-level SMA gate applied to the selected book (failing
# names drop out and their weight is redistributed across the passers).
# =========================================================================== #
def load_tri_close() -> pd.Series:
    """``dma_ladder.py::_load_tri_close`` — NIFTY500 TRI close, ascending."""
    frame = pd.read_csv(TRI_CSV)
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.set_index("date")["close"].astype(float).sort_index()


def index_ma_on(calendar: pd.DatetimeIndex, length: int) -> pd.Series:
    """``dma_ladder.py::index_ma_on`` with ma_type='SMA'.

    Risk-on state = TRI close > its own SMA(length), computed on the TRI's own
    calendar (info-through-t), then reindexed onto ``calendar`` and forward
    filled. The TRI file ends 2026-04-24 while the price panel runs to
    2026-07-24, so the last known state is carried across that tail — a slow MA
    rarely flips, and carrying forward is conservative rather than a lookahead.
    """
    tri = load_tri_close()
    ma = tri.rolling(length).mean()
    on = (tri > ma).astype(float)
    on = on.reindex(on.index.union(calendar)).ffill().reindex(calendar).ffill()
    return on.fillna(0.0) > 0.5


DMA_MODES: Final[tuple[str, ...]] = ("none", "index", "stock", "both")


@dataclass(frozen=True)
class DmaParams:
    """Which gate(s) to apply and the moving-average length they use."""

    mode: str
    ma_len: int

    @property
    def label(self) -> str:
        return "nogate" if self.mode == "none" else f"{self.mode}_ma{self.ma_len}"

    def as_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "ma_len": int(self.ma_len)}

    @property
    def gate_index(self) -> bool:
        return self.mode in {"index", "both"}

    @property
    def gate_stock(self) -> bool:
        return self.mode in {"stock", "both"}


def dma_grid(text: str) -> list[DmaParams]:
    axes = wf_family.parse_axes(text, ("mode", "ma_len"))
    modes = [m.strip() for m in axes["mode"]]
    unknown = set(modes) - set(DMA_MODES)
    if unknown:
        raise ValueError(f"unknown dma modes: {sorted(unknown)}")
    lengths = [int(v) for v in axes["ma_len"]]
    combos: list[DmaParams] = []
    for mode in modes:
        if mode == "none":
            # The ungated control is one book, not one per MA length.
            combos.append(DmaParams(mode="none", ma_len=0))
            continue
        combos.extend(DmaParams(mode=mode, ma_len=length) for length in lengths)
    return combos


class MaCache:
    """SMA frames of the close panel, one per length, computed once."""

    def __init__(self, close: pd.DataFrame) -> None:
        self._close = close
        self._sma: dict[int, pd.DataFrame] = {}

    def sma(self, length: int) -> pd.DataFrame:
        if length not in self._sma:
            print(f"    computing stock SMA({length}) frame ...", flush=True)
            self._sma[length] = self._close.rolling(length).mean()
        return self._sma[length]


def dma_weight_fn(
    params: DmaParams,
    book: BaseBook,
    close: pd.DataFrame,
    ma_cache: MaCache,
    on_states: dict[int, pd.Series],
    diag: dict[str, list],
):
    """The pinned base book with the ladder's gates applied."""
    index_pos = close.index

    def weight_fn(view: MarketView) -> pd.Series:
        if params.gate_index:
            on = on_states[params.ma_len]
            if not bool(on.get(view.as_of, False)):
                diag["cash_days"].append(1)
                return pd.Series(dtype=float)
        picks = book.picks(view, None)
        gated = False
        if params.gate_stock and picks:
            pos = int(index_pos.searchsorted(view.as_of, side="right")) - 1
            if pos >= 0:
                gated = True
                sma_row = ma_cache.sma(params.ma_len).iloc[pos]
                close_row = close.iloc[pos]
                picks = [
                    s for s in picks
                    if np.isfinite(close_row.get(s, np.nan))
                    and np.isfinite(sma_row.get(s, np.nan))
                    and close_row[s] > sma_row[s]
                ]
        diag["held"].append(len(picks))
        diag["cash_days"].append(0 if picks else 1)
        # Ungated, a short book leaves cash; after the stock gate the dropped
        # names' weight redistributes across the passers (dma_ladder's rule).
        return equal_weights(picks, None if gated else book.ungated_denominator)

    return weight_fn


# =========================================================================== #
# STUDY 3 — the final stack's sector allow-mask
#
# Ported from strategies/columbia/code/sector_overlay.py: the ten Indian sector
# benchmarks, the deliberately lossy GICS crosswalk, 126-day sector momentum
# ranked descending, ranks forward-filled onto the panel calendar (never back
# filled), top-k sectors allowed. OTHER-bucket names are never allowed, which is
# the property this study has to check rather than assume.
# =========================================================================== #
SECTOR_BENCHMARKS: Final[tuple[str, ...]] = (
    "AUTO", "BANKS", "CAPITAL_GOODS_PROXY", "CONSUMER_DURABLES", "ENERGY",
    "FMCG", "IT", "METALS", "PHARMA", "REALTY",
)

GICS_TO_BENCHMARK: Final[dict[str, str]] = {
    "Technology": "IT",
    "Healthcare": "PHARMA",
    "Energy": "ENERGY",
    "Real Estate": "REALTY",
    "Financials": "BANKS",
    "Financial Services": "BANKS",
    "Materials": "METALS",
    "Basic Materials": "METALS",
    "Consumer Staples": "FMCG",
    "Consumer Defensive": "FMCG",
    "Industrials": "CAPITAL_GOODS_PROXY",
    "Consumer Discretionary": "CONSUMER_DURABLES",
    "Consumer Cyclical": "CONSUMER_DURABLES",
}
OTHER: Final[str] = "OTHER"
SECTOR_LOOKBACK: Final[int] = 126


def load_sector_closes() -> pd.DataFrame:
    """``sector_overlay.py::load_sector_closes``."""
    series: dict[str, pd.Series] = {}
    for sector in SECTOR_BENCHMARKS:
        frame = pd.read_csv(BENCH_DIR / f"SECTOR_{sector}.csv", usecols=["date", "close"])
        frame["date"] = pd.to_datetime(frame["date"])
        s = frame.dropna(subset=["date", "close"]).set_index("date")["close"].astype(float)
        series[sector] = s[~s.index.duplicated(keep="last")].sort_index()
    return pd.DataFrame(series).sort_index()


def load_stock_sectors(columns: pd.Index) -> pd.Series:
    """``sector_overlay.py::load_stock_sectors`` — symbol -> benchmark bucket."""
    raw = pd.read_csv(SECTOR_MAP_CSV, usecols=["symbol", "sector"])
    gics = raw.set_index("symbol")["sector"]
    gics = gics[~gics.index.duplicated(keep="last")]
    bench = gics.map(GICS_TO_BENCHMARK).fillna(OTHER)
    return bench.reindex(columns).fillna(OTHER)


def sector_rank_frame(calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """(date x sector) descending 126d momentum rank, forward-filled onto ``calendar``."""
    closes = load_sector_closes()
    momentum = closes / closes.shift(SECTOR_LOOKBACK) - 1.0
    ranks = momentum.rank(axis=1, ascending=False, method="first")
    return ranks.reindex(calendar, method="ffill")


class SectorAllow:
    """Which symbols a top-k sector filter admits on each date."""

    def __init__(self, calendar: pd.DatetimeIndex, columns: pd.Index) -> None:
        self.ranks = sector_rank_frame(calendar)
        self.stock_sector = load_stock_sectors(columns)
        self.by_sector: dict[str, list[str]] = {
            sector: list(self.stock_sector.index[self.stock_sector == sector])
            for sector in SECTOR_BENCHMARKS
        }
        self._cache: dict[tuple[pd.Timestamp, int], set[str]] = {}

    def allowed(self, as_of: pd.Timestamp, k: int) -> set[str]:
        key = (as_of, k)
        if key not in self._cache:
            pos = int(self.ranks.index.searchsorted(as_of, side="right")) - 1
            if pos < 0:
                self._cache[key] = set()
            else:
                row = self.ranks.iloc[pos]
                top = [s for s in row.index if np.isfinite(row[s]) and row[s] <= k]
                names: set[str] = set()
                for sector in top:
                    names.update(self.by_sector.get(sector, []))
                self._cache[key] = names
        return self._cache[key]

    def classified_pct(self, eligible_panel: pd.DataFrame) -> pd.DataFrame:
        """Per-year share of the eligible universe carrying a benchmark sector."""
        classified = pd.Index(
            [s for s in eligible_panel.columns if self.stock_sector.get(s, OTHER) != OTHER]
        )
        total = eligible_panel.sum(axis=1)
        known = eligible_panel.loc[:, eligible_panel.columns.intersection(classified)].sum(axis=1)
        share = (known / total.replace(0, np.nan) * 100.0).dropna()
        out = share.groupby(share.index.year).median().round(1)
        return out.rename("classified_pct").to_frame()


@dataclass(frozen=True)
class StackParams:
    """Sector-top-k allow mask (0 = off) and index regime MA (0 = off)."""

    sector_k: int
    regime_ma: int

    @property
    def label(self) -> str:
        sec = "nosec" if self.sector_k == 0 else f"sec{self.sector_k}"
        reg = "noreg" if self.regime_ma == 0 else f"ma{self.regime_ma}"
        return f"{sec}_{reg}"

    def as_dict(self) -> dict[str, Any]:
        return {"sector_k": int(self.sector_k), "regime_ma": int(self.regime_ma)}


def stack_grid(text: str) -> list[StackParams]:
    axes = wf_family.parse_axes(text, ("sector_k", "regime_ma"))
    return [
        StackParams(sector_k=int(k), regime_ma=int(m))
        for k in axes["sector_k"]
        for m in axes["regime_ma"]
    ]


def stack_weight_fn(
    params: StackParams,
    book: BaseBook,
    allow: SectorAllow,
    on_states: dict[int, pd.Series],
    diag: dict[str, list],
):
    """Pinned base book, sector-masked before selection, then regime-gated."""

    def weight_fn(view: MarketView) -> pd.Series:
        if params.regime_ma and not bool(on_states[params.regime_ma].get(view.as_of, False)):
            diag["cash_days"].append(1)
            return pd.Series(dtype=float)
        # The mask restricts the candidates BEFORE the top-N cut, matching
        # final_stack's "mask the raw daily signal before resampling" rather
        # than filtering an already-chosen book.
        permitted = allow.allowed(view.as_of, params.sector_k) if params.sector_k else None
        picks = book.picks(view, permitted)
        diag["held"].append(len(picks))
        diag["cash_days"].append(0 if picks else 1)
        return equal_weights(picks, None if permitted else book.ungated_denominator)

    return weight_fn


# =========================================================================== #
# shared: benchmarks and reporting
# =========================================================================== #
def load_index_close(name: str) -> pd.Series:
    frame = pd.read_csv(INDEX_DIR / f"{name}.csv")
    date_col = "date" if "date" in frame.columns else frame.columns[0]
    frame[date_col] = pd.to_datetime(frame[date_col])
    close = frame.set_index(date_col)["close"].astype(float).sort_index()
    return close[~close.index.duplicated(keep="last")]


def benchmark_metrics(name: str, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, float]:
    close = load_index_close(name).loc[start:end]
    if len(close) < 2:
        return {}
    nav = close / float(close.iloc[0])
    m = performance_metrics(nav)
    return {
        "cagr_pct": round(float(m["cagr_pct"]), 2),
        "sharpe": round(float(m["sharpe"]), 3),
        "max_drawdown_pct": round(float(m["max_drawdown_pct"]), 2),
        "calmar": round(float(m["calmar"]), 3),
    }


def yearly_returns(nav: pd.Series) -> dict[str, float]:
    grouped = nav.groupby(nav.index.year)
    return {
        str(year): round(float(g.iloc[-1] / g.iloc[0] - 1.0) * 100.0, 2)
        for year, g in grouped if len(g) > 1
    }


def scheduled_params(
    schedule: Sequence[wf_family.ScheduledParams],
    as_of: pd.Timestamp,
    expected: type,
) -> Any:
    """Return the single parameter set locked for this OOS date."""
    matches = [
        item.params for item in schedule
        if item.active_start <= as_of <= item.active_end
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected one scheduled {expected.__name__} on {as_of.date()}, got {len(matches)}"
        )
    chosen = matches[0]
    if not isinstance(chosen, expected):
        raise TypeError(
            f"scheduled params must be {expected.__name__}, got {type(chosen).__name__}"
        )
    return chosen


# =========================================================================== #
# study runners
# =========================================================================== #
def run_classical(args: argparse.Namespace) -> dict[str, Any]:
    ctx = wf_family.build_context(args)
    close = ctx.store.panel("close").reindex(ctx.store.calendar())
    cache = SignalCache(close)
    combos = classical_grid(args.family, args.grid)
    print(f"  {args.family}: {len(combos)} distinct combos after de-duplicating "
          f"clips that select the same book")
    held: dict[str, list[int]] = {}

    def run(params: ClassicalParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        signal = cache.frame(params.family, params.w)
        log = held.setdefault(params.label, [])
        cfg = PortfolioConfig(
            strategy=f"classical_{params.label}",
            rebalance=ctx.settings.rebalance,
            # weight_fn mode ignores top_n; the book width is whatever the
            # signal-positive filter admits, which is the point of this study.
            top_n=1,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=classical_weight_fn(signal, params.clip, log),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def weight_fn(view: MarketView) -> pd.Series:
            params = scheduled_params(schedule, view.as_of, ClassicalParams)
            signal = cache.frame(params.family, params.w)
            log = held.setdefault(params.label, [])
            return classical_weight_fn(signal, params.clip, log)(view)

        cfg = PortfolioConfig(
            strategy=f"classical_{args.family}_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=1,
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
            weight_fn=weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def extra() -> dict[str, Any]:
        return {
            "study": "classical_long_only_clipped",
            "family": args.family,
            "book": "equal weight over eligible names with signal > clip; cash at 0% otherwise",
            "breadth_note": (
                "BREADTH-DILUTED BY DESIGN: a signal-positive filter over the PIT "
                "Nifty 500 admits hundreds of names, so this is a tilted index fund. "
                "It is reported as such, not as a stock-selection strategy."
            ),
            "voltarget_note": (
                "These signals were specified for a vol-targeting engine "
                "(sigma_target / sigma_ex-ante). This engine is long-only and fully "
                "invested and cannot express it. That gap is not re-derived here: "
                "results/reports/LEAP_VOLTARGET_REPORT.md unpins exposure on the champion "
                "mix and finds vol-targeted leverage takes 22.30%/-23.73% to "
                "19.58%/-26.40% - worse on return AND drawdown."
            ),
            "attribution": "formulas copied from strategies/columbia/code/strategies.py",
            "median_names_held": {
                label: int(np.median(v)) for label, v in held.items() if v
            },
        }

    return wf_family.walk_forward(
        ctx, args,
        strategy=f"classical_{args.family}_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={"w": lambda c: c.w, "clip": lambda c: c.clip},
        # Ties break toward the LOOSER threshold: it is the more diversified book,
        # so a tighter clip has to win outright.
        tie_break=lambda c: -c.clip,
        extra_summary=extra,
    )


def run_dma(args: argparse.Namespace) -> dict[str, Any]:
    ctx = wf_family.build_context(args)
    base = build_base_book(args.book)
    print(f"  base book (pinned): {base.label}")
    calendar = ctx.store.calendar()
    close = ctx.store.panel("close").reindex(calendar)
    ma_cache = MaCache(close)
    combos = dma_grid(args.grid)
    lengths = sorted({c.ma_len for c in combos if c.ma_len})
    on_states = {length: index_ma_on(calendar, length) for length in lengths}
    for length in lengths:
        share = float(on_states[length].loc[ctx.sessions].mean()) * 100.0
        print(f"  index SMA({length}): risk-on {share:.1f}% of sessions")
    diags: dict[str, dict[str, list]] = {}

    def run(params: DmaParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        diag = diags.setdefault(params.label, {"held": [], "cash_days": []})
        cfg = PortfolioConfig(
            strategy=f"dma_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK_TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=dma_weight_fn(params, base, close, ma_cache, on_states, diag),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def weight_fn(view: MarketView) -> pd.Series:
            params = scheduled_params(schedule, view.as_of, DmaParams)
            diag = diags.setdefault(params.label, {"held": [], "cash_days": []})
            return dma_weight_fn(params, base, close, ma_cache, on_states, diag)(view)

        cfg = PortfolioConfig(
            strategy="dma_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK_TOP_N,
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
            weight_fn=weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def extra() -> dict[str, Any]:
        return {
            "study": "dma_ladder_overlay",
            "book": {
                "note": "PINNED, not retuned; the overlay is the only thing searched",
                "name": base.name,
                "score": base.label,
                "reference": BOOK_REFERENCE[base.name],
            },
            "attribution": "gates ported from strategies/columbia/code/dma_ladder.py",
            "tri_source": str(TRI_CSV.relative_to(REPO)),
            "tri_tail_note": (
                "NIFTY500_TRI ends 2026-04-24; the risk-on state is carried forward "
                "across the remaining tail rather than back-filled."
            ),
            "index_risk_on_pct": {
                str(length): round(float(on_states[length].loc[ctx.sessions].mean()) * 100.0, 1)
                for length in lengths
            },
            "median_names_held": {
                label: int(np.median(d["held"])) for label, d in diags.items() if d["held"]
            },
        }

    return wf_family.walk_forward(
        ctx, args,
        strategy="dma_ladder_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={"mode": lambda c: c.mode, "ma_len": lambda c: c.ma_len},
        # Ties break toward doing nothing: the overlay has to earn its place.
        tie_break=lambda c: 1.0 if c.mode == "none" else 0.0,
        extra_summary=extra,
    )


def run_finalstack(args: argparse.Namespace) -> dict[str, Any]:
    ctx = wf_family.build_context(args)
    base = build_base_book(args.book)
    print(f"  base book (pinned): {base.label}")
    calendar = ctx.store.calendar()
    allow = SectorAllow(calendar, ctx.store.panel("close").columns)
    combos = stack_grid(args.grid)
    lengths = sorted({c.regime_ma for c in combos if c.regime_ma})
    on_states = {length: index_ma_on(calendar, length) for length in lengths}

    coverage = allow.classified_pct(ctx.universe.eligible_panel.loc[ctx.sessions])
    worst = float(coverage["classified_pct"].min())
    measurable = worst >= MIN_CLASSIFIED_PCT
    print(f"  sector coverage of the eligible universe: worst year {worst:.1f}% "
          f"(bar {MIN_CLASSIFIED_PCT:.0f}%) -> gate is "
          f"{'measurable' if measurable else 'NOT measurable'}")
    diags: dict[str, dict[str, list]] = {}

    def run(params: StackParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        diag = diags.setdefault(params.label, {"held": [], "cash_days": []})
        cfg = PortfolioConfig(
            strategy=f"stack_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK_TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=stack_weight_fn(params, base, allow, on_states, diag),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def weight_fn(view: MarketView) -> pd.Series:
            params = scheduled_params(schedule, view.as_of, StackParams)
            diag = diags.setdefault(params.label, {"held": [], "cash_days": []})
            return stack_weight_fn(params, base, allow, on_states, diag)(view)

        cfg = PortfolioConfig(
            strategy="final_stack_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK_TOP_N,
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
            weight_fn=weight_fn,
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def extra() -> dict[str, Any]:
        return {
            "study": "final_stack_on_our_book",
            "book": {
                "note": "PINNED, not retuned",
                "name": base.name,
                "score": base.label,
                "reference": BOOK_REFERENCE[base.name],
            },
            "attribution": (
                "sector crosswalk and top-k allow ported from "
                "columbia code/sector_overlay.py; stack composition from "
                "columbia code/final_stack.py (origin folder deleted 2026-08-02; git history)"
            ),
            "short_leg": "n/a for this study",
            "sector_coverage_pct_by_year": {
                str(year): float(row["classified_pct"])
                for year, row in coverage.iterrows()
            },
            "sector_gate_measurable": bool(measurable),
            "sector_coverage_note": (
                "top_k_allow DROPS unclassified (OTHER-bucket) names rather than "
                "letting them bypass the gate. On this panel the unclassified tail "
                "is dominated by delisted companies, so a low-coverage gate would be "
                "deleting the dead names again. Worst-year classified share of the "
                f"eligible universe is {worst:.1f}% against the "
                f"{MIN_CLASSIFIED_PCT:.0f}% bar in wf_sectors.py."
            ),
            "median_names_held": {
                label: int(np.median(d["held"])) for label, d in diags.items() if d["held"]
            },
        }

    return wf_family.walk_forward(
        ctx, args,
        strategy="final_stack_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={"sector_k": lambda c: c.sector_k, "regime_ma": lambda c: c.regime_ma},
        # Ties break toward doing nothing: both overlays must earn their place.
        tie_break=lambda c: -(float(bool(c.sector_k)) + float(bool(c.regime_ma))),
        extra_summary=extra,
    )


# =========================================================================== #
# STUDY 4 — EQ-STACK, NAV level
# =========================================================================== #
RF_ANN: Final[float] = 0.065          # 10_stack.py::RF_ANN
BLEND_MOM: Final[float] = 0.70        # 10_stack.py::LOCKED["blend_mom"]
DIVER_WEIGHT: Final[float] = 0.25     # 10_stack.py::overlay_returns
FABLE_VCP_CSV: Final[Path] = REPO / "results/prior_research/navs/fable15_nav_stack_vcp_full.csv"
SWING_VCP_DIRS: Final[tuple[str, ...]] = (
    "wf_swing_vcp", "wf_fable_swings_vcp", "wf_swing_vcp_blind", "wf_fable_swings",
)


def _curve_from_dir(name: str) -> pd.Series | None:
    path = _bootstrap.OUTPUTS / name / "equity_curve.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path, parse_dates=["date"])
    return frame.set_index("date")["nav"].astype(float).sort_index()


def load_vcp_sleeves() -> list[tuple[str, pd.Series, str, str]]:
    """Every VCP curve available, each with its provenance and bias posture.

    Both are reported when both exist. The blind one is the honest sleeve; the
    fable export is the one the published EQ-STACK number was built on, so
    carrying it lets the two be compared rather than swapped silently.
    """
    found: list[tuple[str, pd.Series, str, str]] = []
    for name in SWING_VCP_DIRS:
        curve = _curve_from_dir(name)
        if curve is not None:
            found.append((
                "blind", curve, f"backtest/outputs/{name}/equity_curve.csv",
                "BLIND - ten 12-month walk-forward folds on our engine. CAVEAT: "
                "sig_vcp is transcribed exactly, but sw.py's chandelier 3.0xATR "
                "trail and EMA50-break exit have no event-mode equivalent and are "
                "replaced by a searched profit target plus a 60-session hold cap "
                "(see that run's summary.json, exit_policy.not_represented_by_engine). "
                "The 2.0xATR initial stop is faithful. Exits are what let a VCP "
                "winner run, so this sleeve's return is understated by an unknown "
                "amount relative to the sleeve fable actually specified.",
            ))
            break
    if FABLE_VCP_CSV.exists():
        frame = pd.read_csv(FABLE_VCP_CSV)
        frame.columns = ["date", "nav"]
        frame["date"] = pd.to_datetime(frame["date"])
        found.append((
            "fable", frame.set_index("date")["nav"].astype(float).sort_index(),
            str(FABLE_VCP_CSV.relative_to(REPO)),
            "NOT BLIND - fable15 in-sample export; exits and slot count were "
            "tuned on the window it covers",
        ))
    if not found:
        raise SystemExit("study eqstack found no VCP curve to blend")
    return found


def load_overlay_close(symbol: str, start: str, end: str) -> pd.Series:
    store = load_ohlcv_csv([symbol], start, end, directory=OVERLAY_DIR)
    return store.frame(symbol)["close"].astype(float).sort_index()


def _daily_excess(close: pd.Series, calendar: pd.DatetimeIndex) -> pd.Series:
    aligned = close.reindex(close.index.union(calendar)).ffill().reindex(calendar)
    return aligned.pct_change().fillna(0.0) - RF_ANN / 252.0


def run_eqstack(args: argparse.Namespace) -> dict[str, Any]:
    """The 70/30 cash book plus the always-on diversifier, per sleeve posture."""
    mom = _curve_from_dir("wf_ram15")
    if mom is None:
        raise SystemExit("study eqstack needs backtest/outputs/wf_ram15/equity_curve.csv")
    vcp_sleeves = load_vcp_sleeves()
    print("  MOM sleeve : backtest/outputs/wf_ram15/equity_curve.csv (blind walk-forward)")
    for tag, _, source, posture in vcp_sleeves:
        print(f"  VCP [{tag}] : {source}\n               posture: {posture}")

    r_mom = mom.pct_change().fillna(0.0)
    # The MOM curve prints a flat 1.0 for its first 21 sessions, until the first
    # monthly rebalance fires. An earlier version of this study truncated to the
    # first non-zero return, copying the rationale from `leap_voltarget/blend.py`
    # -- but that study estimates sigma_hat FROM the curve, where manufactured
    # zero-variance days really do bias the first readings. Nothing here estimates
    # volatility, so the premise did not transfer and the truncation was doing
    # two unwanted things: shortening the annualisation window of every row
    # (flattering CAGR, since only flat days were removed) and discarding 21
    # sessions of genuine VCP return, both of which biased the comparison AGAINST
    # the VCP sleeve. The flat start is also what every other leaderboard family
    # is charged for, so keeping it is what makes these rows comparable with them.
    del mom

    gold = load_overlay_close("GOLDBEES", args.warmup_start, args.end)
    gilt = load_overlay_close("LTGILTBEES", args.warmup_start, args.end)

    variants: dict[str, dict[str, Any]] = {}

    def build(label: str, calendar: pd.DatetimeIndex, book: pd.Series,
              posture: str, note: str) -> None:
        diver = DIVER_WEIGHT * _daily_excess(gold, calendar)
        gilt_excess = _daily_excess(gilt, calendar)
        # LTGILTBEES starts 2019-10-31; before it exists the sleeve is simply absent
        # rather than back-filled with zeros pretending to be a held position.
        gilt_live = calendar >= gilt.index[0]
        diver = diver + DIVER_WEIGHT * gilt_excess.where(gilt_live, 0.0)
        stack = (1.0 + book + diver).cumprod()
        book_nav = (1.0 + book).cumprod()
        variants[label] = {
            "posture": posture,
            "note": note,
            "start": str(calendar[0].date()),
            "end": str(calendar[-1].date()),
            "book": _metrics_row(book_nav),
            "stack": _metrics_row(stack),
            "gilt_live_from": str(pd.Timestamp(gilt.index[0]).date()),
            "yearly_stack_pct": yearly_returns(stack),
            "yearly_book_pct": yearly_returns(book_nav),
        }
        variants[label]["_curve"] = stack

    # (a) the full EQ-STACK shape: 70% MOM + 30% VCP, once per VCP source, each
    #     paired with a same-window MOM-only control. Without that control the
    #     70/30 result cannot be separated from the window the VCP curve covers.
    for tag, vcp, _source, posture in vcp_sleeves:
        overlap = pd.DatetimeIndex(r_mom.index).intersection(pd.DatetimeIndex(vcp.index))
        if len(overlap) <= 20:
            continue
        r_vcp = vcp.reindex(overlap).ffill().pct_change().fillna(0.0)
        book = BLEND_MOM * r_mom.reindex(overlap).fillna(0.0) + (1.0 - BLEND_MOM) * r_vcp
        build(
            f"eqstack_70_30_{tag}",
            overlap,
            book,
            f"MOM sleeve blind; VCP sleeve: {posture}",
            "the LOCKED 10_stack.py spec minus the tactical short leg",
        )
        build(
            f"momonly_window_{tag}",
            overlap,
            r_mom.reindex(overlap).fillna(0.0),
            "BLIND",
            f"100% MOM sleeve over the {tag} VCP sleeve's exact window; the "
            "control that isolates what the 30% VCP allocation contributed",
        )

    # (b) the same construction with the VCP sleeve removed, which is fully blind
    #     on our engine and covers the whole 2017-2026 window.
    calendar = pd.DatetimeIndex(r_mom.index)
    build(
        "momonly_100_0",
        calendar,
        r_mom,
        "BLIND - every component walk-forwarded on this engine",
        "100% MOM sleeve + the same always-on diversifier; no VCP, no short leg",
    )

    args.out.mkdir(parents=True, exist_ok=True)
    for label, block in variants.items():
        curve = block.pop("_curve")
        frame = curve.rename_axis("date").reset_index()
        frame.columns = ["date", "nav"]
        frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
        frame.to_csv(args.out / f"equity_curve_{label}.csv", index=False)
        # The headline curve is the most-blind full stack available.
        if label == ("eqstack_70_30_blind" if "eqstack_70_30_blind" in variants
                     else next(iter(variants))):
            frame.to_csv(args.out / "equity_curve.csv", index=False)

    benches: dict[str, dict[str, Any]] = {}
    for label, block in variants.items():
        start, end = pd.Timestamp(block["start"]), pd.Timestamp(block["end"])
        benches[label] = {
            name: benchmark_metrics(name, start, end)
            for name in ("NIFTY500", "NIFTY_MIDCAP150")
        }

    # The headline variant: the most-blind full stack available. Its metrics are
    # promoted to the top level so this run answers the same contract every other
    # study here does — a reader (or a leaderboard script) asking for `cagr_pct`
    # should not get null just because this study happens to report several
    # variants underneath.
    headline = ("eqstack_70_30_blind" if "eqstack_70_30_blind" in variants
                else next(iter(variants)))
    head = variants[headline]

    summary: dict[str, Any] = {
        "strategy": "eqstack_replication",
        "mode": "nav-blend",
        "headline_variant": headline,
        "headline_note": (
            "top-level metrics are the STACK curve of "
            f"{headline} (book + always-on diversifier). Posture: {head['posture']}. "
            "This is a NAV-level blend of sleeves built elsewhere, NOT a single "
            "blind walk-forward - see `variants` for each component and its "
            "own control."
        ),
        "start": head["start"],
        "end": head["end"],
        "universe": "n/a - blend of pre-built sleeve curves; each sleeve carries its own",
        "price_source": "sleeve NAVs + data/overlays/{GOLDBEES,LTGILTBEES}.csv",
        "cost_model": "inherited from each sleeve's own run; the 70/30 mix is not re-costed",
        "rebalance": "daily-rebalanced mix (per 10_stack.py), sleeves keep their own cadence",
        "n_folds": None,
        "select_by": None,
        "n_trades": None,
        "win_rate_pct": None,
        "profit_factor": None,
        "exposure_avg": None,
        **{k: head["stack"][k] for k in
           ("cagr_pct", "sharpe", "max_drawdown_pct", "calmar", "ann_vol_pct")},
        "book_only": head["book"],
        "study": "eqstack_exact_construction",
        "spec_source": "fable15 engine/10_stack.py (LOCKED; origin folder deleted 2026-08-02, git history)",
        "blend_mom": BLEND_MOM,
        "diversifier": {
            "gold": f"+{DIVER_WEIGHT:g}x GOLDBEES, excess of {RF_ANN:g}/yr financing",
            "gilt": f"+{DIVER_WEIGHT:g}x LTGILTBEES, excess of {RF_ANN:g}/yr financing",
            "always_on": True,
        },
        "short_leg": {
            "included": False,
            "reason": (
                "ADJUDICATED, not omitted. wf_regime_stack walk-forwarded a "
                "breadth-triggered defensive switch on this panel: it activated in "
                "six years and helped in one, finishing 17.03% / 0.93 / -39.8% "
                "against the unhedged book's 18.48% / 0.97 / -37.6%. See "
                "results/record/WALKFORWARD_LEADERBOARD.md, Addendum - Regime-Switching "
                "Crash Hedge."
            ),
        },
        "sleeves": {
            "mom": {
                "source": "backtest/outputs/wf_ram15/equity_curve.csv",
                "posture": "BLIND - ten 12-month walk-forward folds, net of costs",
            },
            "vcp": [
                {"tag": tag, "source": source, "posture": posture}
                for tag, _curve, source, posture in vcp_sleeves
            ],
        },
        "variants": variants,
        "benchmarks": benches,
        "caveats": [
            "The sleeves are blended at the NAV level, so the mix is not re-costed: "
            "the daily rebalance between MOM and VCP implied by a constant 70/30 is "
            "free here. 10_stack.py has the same property.",
            "Cash earns 0% inside the equity sleeves; the diversifier is charged "
            "6.5%/yr financing on its notional, per the fable spec.",
            "LTGILTBEES did not trade before 2019-10-31, so the gilt half of the "
            "diversifier is absent for the first years of the wider window.",
        ],
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    (args.out / "config.json").write_text(json.dumps({"argv": sys.argv[1:]}, indent=2))

    for label, block in variants.items():
        print(f"\n{label}  [{block['start']} -> {block['end']}]  ({block['posture']})")
        for piece in ("book", "stack"):
            m = block[piece]
            print(f"  {piece:6s} CAGR {m['cagr_pct']:6.2f}%  Sharpe {m['sharpe']:5.2f}  "
                  f"MaxDD {m['max_drawdown_pct']:6.1f}%  Calmar {m['calmar']:.2f}")
    print(f"\nwrote {args.out}")
    return summary


def _metrics_row(nav: pd.Series) -> dict[str, float]:
    m = performance_metrics(nav)
    return {
        "cagr_pct": round(float(m["cagr_pct"]), 2),
        "sharpe": round(float(m["sharpe"]), 3),
        "max_drawdown_pct": round(float(m["max_drawdown_pct"]), 2),
        "calmar": round(float(m["calmar"]), 3),
        "ann_vol_pct": round(float(m.get("ann_vol_pct", float("nan"))), 2),
    }


# =========================================================================== #
DEFAULT_GRIDS: Final[dict[str, str]] = {
    "classical": "w=0,0.5,1;clip=0.0,0.9",
    "dma": "mode=none,index,stock,both;ma_len=50,100,200",
    "finalstack": "sector_k=0,3,5;regime_ma=0,20,200",
    "eqstack": "none=0",
}

RUNNERS: Final[dict[str, Callable[[argparse.Namespace], dict[str, Any]]]] = {
    "classical": run_classical,
    "dma": run_dma,
    "finalstack": run_finalstack,
    "eqstack": run_eqstack,
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--study", choices=tuple(RUNNERS), required=True)
    p.add_argument("--family", choices=CLASSICAL_FAMILIES, default="tsmom",
                   help="classical study only")
    p.add_argument("--book", choices=BOOKS, default="mom121",
                   help="dma / finalstack studies: which pinned base book the "
                        "overlay gates")
    known, _ = p.parse_known_args()
    wf_family.add_common_args(p, default_grid=DEFAULT_GRIDS[known.study])
    args = p.parse_args()

    if args.study == "classical" and args.family != "intermediate" and args.grid.startswith("w="):
        # TSMOM and MACD have no blend weight; pin it so the grid parses and the
        # de-duplication in classical_grid collapses the redundant points.
        args.grid = "w=0;clip=" + args.grid.split("clip=")[-1]
    if args.study == "classical" and args.family == "macd" and "0.9" in args.grid:
        args.grid = "w=0;clip=0.0,0.25,0.5"

    RUNNERS[args.study](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
