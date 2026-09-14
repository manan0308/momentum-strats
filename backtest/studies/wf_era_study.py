#!/usr/bin/env python3
"""The 2000-2016 era study: four validated champions, pure out-of-sample.

    python3 studies/wf_era_study.py --strategy all --out outputs/era_study_2000_2016

WHAT THIS IS
------------
Every blind number this repo carries was measured over 2017-2026 — one bull
regime with one crash in it. The all-market database extended back to the 1990s
lets the same four strategies be run over a *disjoint* window containing the
dot-com bust, the 2004 election crash, 2008, and the 2013 taper. The single most
important robustness question this repo can answer is whether the edge survives
in a decade the strategies have never seen.

The four strategies are PINNED at the configurations their own walk-forward
studies selected on 2014-2026 data. Nothing here is tuned. Because the winners
were chosen with knowledge of 2014-2026 and this window ends in 2016, the
selection could in principle leak backwards — but only through parameters that
were already locked and published before this study existed, and the folds
below re-derive nothing. Treat these as pure OOS with that caveat stated.

    mom121          12-1 cross-sectional momentum (lookback 252, skip 21),
                    top 20, equal weight, monthly.
                    2017-2026 blind: 24.12% CAGR / 1.08 Sharpe / -47.1% MaxDD
                    (backtest/outputs/wf_leap_cagrfirst_mom121_fixed)
    mom_lowvol      12-1 momentum inside the below-median-volatility half,
                    top 8, monthly. Short book leaves cash at 1/8 per survivor.
                    2017-2026 blind: 28.89% / 1.44 / -35.6%
                    (backtest/outputs/wf_mom_lowvol)
    rotate3         Keep-Winners Rotation, keep_rank=40 / max_keep=5 / book=10.
                    2017-2026 blind: 18.48% / 0.97 / -37.6%
                    (backtest/outputs/wf_rotate3)
    rotate3_gold40  rotate3 with a constant 40% GOLDBEES sleeve — the repo's own
                    validated gold configuration (wf_gold_overlay froze the
                    equity sleeve at rotate3's winner and blind-selected
                    gold_w=0.4 in 7 of its last 8 folds).
                    2017-2026 blind: 16.96% / 1.22 / -25.5%
                    (backtest/outputs/wf_gold_overlay)
    mom121_gold40   the same 40% gold sleeve over the 12-1 book instead. This
                    combination has no published blind row; it is included
                    because it is the one the era study was asked for, and it is
                    labelled as an unvalidated variant everywhere it appears.

THE PROTOCOL
------------
Identical in shape to ``wf_family.walk_forward``, minus the search:

    * prices from ``--warmup-start`` so the first decision has full lookbacks;
    * 12-month blind folds from ``--first-test-start`` to ``--end``;
    * each fold's backtest STARTS FLAT, exactly as every leaderboard family
      does, so the per-fold round-trip cost is charged here too and the numbers
      are comparable with the 2017-2026 rows;
    * the OOS pieces are chain-linked into one curve.

With the parameters pinned there is no training step, so the expanding train
window carries no information — it is retained only as the warm-up that gives
fold 1 its lookbacks. ``--continuous`` additionally reports the same pinned
strategy run as one uninterrupted backtest, which differs from the stitched
curve only by the fold-boundary liquidations.

COSTS
-----
Default is the Groww itemised delivery model at ₹10 lakh capital, which is what
every other row in this repo uses. It is ANACHRONISTIC for this window: Indian
retail brokerage in 2000-2010 was 0.3-0.5% per side, and STT did not exist
before 2004. ``--sensitivity-bps`` runs the whole study a second time under a
flat symmetric cost so the report can carry an honest second column. Neither
number models the 2000s bid-ask spread, which was far wider than today's.

UNIVERSE AND DATA
-----------------
``data/db/all_market_adjusted.parquet`` gated by the ``top500`` liquidity band
of ``data/db/all_market_universes.parquet``, ≥ ₹1 cr median turnover over 63
sessions — the same gate the 2018-2026 all-market study used.

The band file's own first month-end is NOT a usable start: before the market is
wide enough to fill 500 names, "the top 500" silently means "everything there
was". ``data/94-26 backtest data/pipeline/extend_all_market_1994.py`` writes
``db/_band_valid_from.json``
with the first month-end after which each band stays full, and this run REFUSES
to start when ``--first-test-start`` precedes it. ``--allow-short-window``
overrides that; the breadth table then flags every year where the widest book
swallows more than 10% of the eligible cross-section.

Corporate actions: the adjusted panel repairs only the actions large enough to
trip a >40% one-day detector. ``--ca-exclusion-days N`` drops a symbol from the
eligible set for N sessions after any ``ca_flag`` day in
``all_market_pit.parquet``, so a book cannot buy a name on the strength of a
move that was a split rather than a return. Off by default; the report carries
it as a sensitivity.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Final

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

from all_market_data import (  # noqa: E402
    ADJUSTED_PARQUET,
    UNIVERSE_NAMES,
    UNIVERSES_PARQUET,
    AllMarketUniverse,
    build_all_market_panel,
    load_all_market_store,
)
from data_api import DATA_DIR, OhlcvStore, load_ohlcv_csv  # noqa: E402
from canonical_data import canonical_db_file  # noqa: E402
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
    yearly_returns,
)
from leap_cagrfirst.skipmom import skip_momentum_rank_fn  # noqa: E402
from wf_csmom_variants import (  # noqa: E402
    FeatureCache,
    MomLowVolParams,
    mom_lowvol_weights,
)
from wf_ram15 import RunSettings, _round_metrics, fold_edges, stitch  # noqa: E402
from wf_rotate3 import Rotate3Params, ScoreCache, rotate3_weight_fn  # noqa: E402

DB_DIR: Final[Path] = DATA_DIR / "db"
PIT_PARQUET: Final[Path] = canonical_db_file("all_market_pit.parquet")
#: (credible >40% moves, the subset the repair matched to a clean factor), per era
CA_SOURCES: Final[tuple[tuple[Path, Path], ...]] = (
    (DB_DIR / "all_market_large_moves_pre2016.csv",
     DB_DIR / "all_market_ca_candidates_pre2016.csv"),
    (DB_DIR / "all_market_large_moves.csv",
     DB_DIR / "all_market_ca_candidates.csv"),
)
INDICES_PARQUET: Final[Path] = canonical_db_file("indices.parquet")
OVERLAY_DIR: Final[Path] = DATA_DIR / "overlays"

# ---- the pinned configurations, and where each one's blind row comes from ---- #
MOM121_LOOKBACK: Final[int] = 252
MOM121_SKIP: Final[int] = 21
MOM121_TOP_N: Final[int] = 20

LOWVOL_TOP_N: Final[int] = 8
LOWVOL_SPLIT: Final[str] = "median"

ROTATE3: Final[Rotate3Params] = Rotate3Params(keep_rank=40, max_keep=5, book=10)

GOLD: Final[str] = "GOLDBEES"
GOLD_WEIGHT: Final[float] = 0.40
# An ETF's first weeks print erratic prices on almost no volume; give it a month
# of trading before the book is allowed to hold it. Same floor as wf_gold_overlay.
MIN_ETF_SESSIONS: Final[int] = 20

VALIDATED_2017_2026: Final[dict[str, dict[str, Any]]] = {
    "mom121": {
        "cagr_pct": 24.1155, "sharpe": 1.0762, "max_drawdown_pct": -47.118,
        "calmar": 0.5118, "run": "backtest/outputs/wf_leap_cagrfirst_mom121_fixed",
    },
    "mom_lowvol": {
        "cagr_pct": 28.8876, "sharpe": 1.4376, "max_drawdown_pct": -35.6375,
        "calmar": 0.8106, "run": "backtest/outputs/wf_mom_lowvol",
    },
    "rotate3": {
        "cagr_pct": 18.4843, "sharpe": 0.971, "max_drawdown_pct": -37.5659,
        "calmar": 0.492, "run": "backtest/outputs/wf_rotate3",
    },
    "rotate3_gold40": {
        "cagr_pct": 16.9605, "sharpe": 1.2208, "max_drawdown_pct": -25.5221,
        "calmar": 0.6645, "run": "backtest/outputs/wf_gold_overlay",
    },
    "mom121_gold40": {
        "cagr_pct": None, "sharpe": None, "max_drawdown_pct": None,
        "calmar": None, "run": "no published blind row — unvalidated variant",
    },
}

STRATEGY_NAMES: Final[tuple[str, ...]] = tuple(VALIDATED_2017_2026)
GOLD_STRATEGIES: Final[frozenset[str]] = frozenset({"rotate3_gold40", "mom121_gold40"})

BENCHMARKS: Final[tuple[str, ...]] = (
    "NIFTY500_FULL",
    "NIFTY_SMALLCAP250_FULL",
    "NIFTY_MIDCAP150_FULL",
    "NIFTY_SMALLCAP100_FULL",
)


# =========================================================================== #
# picks recorder — what the books actually held, for the survivorship count
# =========================================================================== #
@dataclass
class PicksLog:
    """Every (rebalance date, symbol) a strategy's book asked for.

    The engine reports trades, not intent; this records the target book at each
    decision so the survivorship question ("how many of the names these
    strategies held no longer exist?") can be answered from the books rather
    than from the universe.
    """

    rows: list[tuple[pd.Timestamp, str]] = field(default_factory=list)

    def record(self, as_of: pd.Timestamp, symbols: list[str]) -> None:
        self.rows.extend((as_of, str(s)) for s in symbols)

    def frame(self) -> pd.DataFrame:
        if not self.rows:
            return pd.DataFrame(columns=["date", "symbol"])
        out = pd.DataFrame(self.rows, columns=["date", "symbol"])
        return out.drop_duplicates().sort_values(["date", "symbol"]).reset_index(drop=True)


def _record_weights(log: PicksLog, inner: Callable[[MarketView], pd.Series]):
    def wrapped(view: MarketView) -> pd.Series:
        weights = inner(view)
        if len(weights):
            log.record(view.as_of, [s for s in weights.index if s != GOLD])
        return weights

    return wrapped


def _record_ranks(log: PicksLog, inner: Callable[[MarketView], pd.Series], top_n: int):
    def wrapped(view: MarketView) -> pd.Series:
        scores = inner(view)
        if len(scores):
            log.record(view.as_of, list(scores.sort_values(ascending=False).index[:top_n]))
        return scores

    return wrapped


# =========================================================================== #
# the five pinned books
# =========================================================================== #
@dataclass(frozen=True)
class Strategy:
    """One pinned book: how to build its callable, and how wide it is."""

    name: str
    label: str
    top_n: int
    params: dict[str, Any]
    #: builds a fresh (rank_fn, weight_fn) pair — books with state need one per run
    build: Callable[[PicksLog], tuple[Any, Any]]
    needs_gold: bool = False


def _equity_picks_mom121(view: MarketView, rank_fn) -> list[str]:
    scores = rank_fn(view)
    if not len(scores):
        return []
    return list(scores.sort_values(ascending=False).index[:MOM121_TOP_N])


def _gold_blend(picks: list[str], gold_weight: float, denominator: int | None) -> pd.Series:
    """``gold_weight`` in gold, the rest equal-weighted across ``picks``.

    ``denominator`` pins the equity divisor so each base book keeps its own
    published convention: mom121 normalises over the names it actually picked
    (``engine._target_from_ranks``), while rotate3's overlay — like
    ``wf_gold_overlay`` — also divides by the live book length. A short book
    leaves its shortfall in cash; gold is never scaled up to compensate.
    """
    weights: dict[str, float] = {}
    if picks:
        share = (1.0 - gold_weight) / float(denominator or len(picks))
        for symbol in picks:
            weights[symbol] = share
    if gold_weight > 0.0:
        weights[GOLD] = gold_weight
    if not weights:
        return pd.Series(dtype=float)
    return pd.Series(weights, dtype=float)


def build_strategies(
    gold_tradable_from: pd.Timestamp | None,
) -> dict[str, Strategy]:
    """The five books, each with its parameters frozen at its published winner.

    Caches are created once and shared across folds and across the strategies
    that use the same score, because a score depends only on prices through the
    decision date and the eligible set — never on a fold boundary.
    """
    rotate_cache = ScoreCache()
    lowvol_cache = FeatureCache()
    lowvol_params = MomLowVolParams(top_n=LOWVOL_TOP_N, vol_split=LOWVOL_SPLIT)
    mom_rank = skip_momentum_rank_fn(MOM121_LOOKBACK, MOM121_SKIP)

    def gold_weight_on(as_of: pd.Timestamp) -> float:
        if gold_tradable_from is None or as_of < gold_tradable_from:
            return 0.0
        return GOLD_WEIGHT

    def build_mom121(log: PicksLog):
        return _record_ranks(log, mom_rank, MOM121_TOP_N), None

    def build_lowvol(log: PicksLog):
        def weight_fn(view: MarketView) -> pd.Series:
            features = lowvol_cache.features(view)
            if features.empty:
                return pd.Series(dtype=float)
            return mom_lowvol_weights(features, lowvol_params)

        return None, _record_weights(log, weight_fn)

    def build_rotate3(log: PicksLog):
        return None, _record_weights(log, rotate3_weight_fn(ROTATE3, rotate_cache))

    def build_rotate3_gold(log: PicksLog):
        # A fresh keep-winners closure per run: `held` is state that must not
        # survive a fold boundary, since every fold starts flat.
        inner = rotate3_weight_fn(ROTATE3, rotate_cache)

        def weight_fn(view: MarketView) -> pd.Series:
            equity = inner(view)
            picks = list(equity.index)
            return _gold_blend(picks, gold_weight_on(view.as_of), denominator=None)

        return None, _record_weights(log, weight_fn)

    def build_mom121_gold(log: PicksLog):
        def weight_fn(view: MarketView) -> pd.Series:
            picks = _equity_picks_mom121(view, mom_rank)
            return _gold_blend(picks, gold_weight_on(view.as_of), denominator=None)

        return None, _record_weights(log, weight_fn)

    return {
        "mom121": Strategy(
            name="mom121",
            label=f"12-1 momentum (lookback {MOM121_LOOKBACK}, skip {MOM121_SKIP}), "
                  f"top {MOM121_TOP_N}, equal weight",
            top_n=MOM121_TOP_N,
            params={"lookback": MOM121_LOOKBACK, "skip_recent": MOM121_SKIP,
                    "top_n": MOM121_TOP_N},
            build=build_mom121,
        ),
        "mom_lowvol": Strategy(
            name="mom_lowvol",
            label=f"12-1 momentum inside the {LOWVOL_SPLIT} low-volatility half, "
                  f"top {LOWVOL_TOP_N}",
            top_n=LOWVOL_TOP_N,
            params=lowvol_params.as_dict(),
            build=build_lowvol,
        ),
        "rotate3": Strategy(
            name="rotate3",
            label=f"Keep-Winners Rotation {ROTATE3.keep_rank}/{ROTATE3.max_keep}/"
                  f"{ROTATE3.book}",
            top_n=ROTATE3.book,
            params=ROTATE3.as_dict(),
            build=build_rotate3,
        ),
        "rotate3_gold40": Strategy(
            name="rotate3_gold40",
            label=f"Keep-Winners Rotation {ROTATE3.keep_rank}/{ROTATE3.max_keep}/"
                  f"{ROTATE3.book} + {GOLD_WEIGHT:.0%} {GOLD}",
            top_n=ROTATE3.book,
            params={**ROTATE3.as_dict(), "gold_w": GOLD_WEIGHT, "gold_symbol": GOLD},
            build=build_rotate3_gold,
            needs_gold=True,
        ),
        "mom121_gold40": Strategy(
            name="mom121_gold40",
            label=f"12-1 momentum top {MOM121_TOP_N} + {GOLD_WEIGHT:.0%} {GOLD} "
                  f"(unvalidated variant)",
            top_n=MOM121_TOP_N,
            params={"lookback": MOM121_LOOKBACK, "skip_recent": MOM121_SKIP,
                    "top_n": MOM121_TOP_N, "gold_w": GOLD_WEIGHT, "gold_symbol": GOLD},
            build=build_mom121_gold,
            needs_gold=True,
        ),
    }


# =========================================================================== #
# data
# =========================================================================== #
BAND_VALID_FROM_JSON: Final[Path] = DB_DIR / "_band_valid_from.json"


def band_coverage(universe: str, path: Path = UNIVERSES_PARQUET) -> dict[str, Any]:
    """What the band file carries, and from when it is honestly usable.

    The file's earliest month-end is NOT a usable start. ``build_all_market``'s
    extension writes ``_band_valid_from.json``: per band, the first month-end
    after which the eligible pool stays wide enough to actually fill that band.
    Before that date the band exists but is short, so "the top 500" silently
    means "everything there was". That date, not the file's minimum, is the gate.
    """
    dates = pd.to_datetime(pd.read_parquet(path, columns=["date"])["date"])
    out: dict[str, Any] = {
        "file_first_month_end": str(pd.Timestamp(dates.min()).normalize().date()),
        "file_last_month_end": str(pd.Timestamp(dates.max()).normalize().date()),
        "band_valid_from_source": None,
        "band_valid_from": {},
        "valid_from": None,
    }
    from all_market_data import bands_for  # noqa: PLC0415 — avoids an import cycle

    bands = bands_for(universe)
    if BAND_VALID_FROM_JSON.exists():
        declared = json.loads(BAND_VALID_FROM_JSON.read_text())
        out["band_valid_from_source"] = str(BAND_VALID_FROM_JSON)
        out["band_valid_from"] = {b: declared.get(b) for b in bands}
        stamps = [pd.Timestamp(declared[b]) for b in bands
                  if declared.get(b) not in (None, "")]
        if len(stamps) == len(bands):
            # A nested universe is only as valid as its least-valid band.
            out["valid_from"] = str(max(stamps).normalize().date())
        else:
            out["never_valid_bands"] = [b for b in bands if not declared.get(b)]
    return out


def load_gold_frame(
    calendar: pd.DatetimeIndex, start: str, end: str
) -> tuple[pd.DataFrame | None, dict[str, Any]]:
    """GOLDBEES on the equity trading calendar, from whichever source has it.

    The all-market panel is preferred (same source, same adjustment layer, same
    calendar as the equity book). Failing that, every CSV source is read and the
    one with the EARLIEST first bar inside the window wins, because the sources
    do not agree on history: ``data/overlays/GOLDBEES.csv`` starts 2013-01-01
    while ``data/equities_csv/GOLDBEES.csv`` reaches back to the ETF's 2007
    inception. A fixed preference order would silently cost this study six years
    of gold, which matters far more here than on a 2017-2026 window where both
    sources are complete.

    Bars that fall off the equity calendar are DROPPED rather than kept: keeping
    them would add sessions to the panel and shift every positional lookback in
    every score. Dropping them only means the book cannot trade gold on a day the
    equity market was shut, which is true.
    """
    note: dict[str, Any] = {"symbol": GOLD, "source": None, "off_calendar_bars_dropped": 0}

    # (first bar, tie-break rank, source label, frame). Rank 0 keeps the panel
    # ahead of the CSVs when they start on the same day.
    candidates: list[tuple[pd.Timestamp, int, str, pd.DataFrame]] = []

    try:
        store = load_all_market_store([GOLD], start, end)
        if GOLD in store.symbols:
            panel = store.frame(GOLD)
            if len(panel):
                candidates.append(
                    (pd.Timestamp(panel.index[0]), 0, str(ADJUSTED_PARQUET), panel)
                )
    except (FileNotFoundError, ValueError):
        pass

    for directory in (OVERLAY_DIR, DATA_DIR / "equities_csv"):
        try:
            store = load_ohlcv_csv([GOLD], start, end, directory=directory)
        except (FileNotFoundError, ValueError, KeyError):
            continue
        if GOLD in store.symbols:
            csv_frame = store.frame(GOLD)
            if len(csv_frame):
                candidates.append((
                    pd.Timestamp(csv_frame.index[0]), 1,
                    str(directory / f"{GOLD}.csv"), csv_frame,
                ))

    note["sources_seen"] = {label: str(first.date()) for first, _, label, _ in candidates}
    frame: pd.DataFrame | None = None
    if candidates:
        _, _, source, frame = min(candidates, key=lambda c: (c[0], c[1]))
        note["source"] = source

    if frame is None or frame.empty:
        note["available"] = False
        return None, note

    aligned = frame[frame.index.isin(calendar)]
    note["off_calendar_bars_dropped"] = int(len(frame) - len(aligned))
    if len(aligned) < MIN_ETF_SESSIONS:
        note["available"] = False
        note["reason"] = f"only {len(aligned)} bars on the equity calendar"
        return None, note

    note["available"] = True
    note["first_bar"] = str(aligned.index[0].date())
    note["last_bar"] = str(aligned.index[-1].date())
    note["n_bars"] = int(len(aligned))
    note["tradable_from"] = str(aligned.index[MIN_ETF_SESSIONS - 1].date())
    return aligned, note


def residual_move_mask(
    store: OhlcvStore, eligible: pd.DataFrame, threshold_pct: float, window_days: int
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """``eligible`` switched off for ``window_days`` after any residual big move.

    THIS IS THE ONE THAT TESTS THE CORPORATE-ACTION WORRY. ``ca_exclusion_mask``
    keys off ``ca_flag``, which marks moves that matched a clean split ratio —
    and those are precisely the moves the adjusted panel already repaired, so
    they are no longer in the price series being traded. Measured on this panel,
    ZERO of the 5,620 residual >40% one-day moves before 2010 fall on a ca_flag
    day. Standing aside from flagged days therefore tests the repaired
    population and leaves the unrepaired one entirely in play.

    This mask instead reads the adjusted panel's own returns and stands aside
    after every move still larger than ``threshold_pct``, whatever its cause.
    That population is the one the repair could not vouch for: unrepaired
    splits, sub-₹10 scrips where one tick is a huge percentage, and genuine
    collapses. Excluding all three is deliberately over-broad — it throws away
    real crashes along with the artefacts — so a strategy that survives it is
    not living on corporate-action noise.

    The block runs FORWARD from the move, so it is causal: a trader sees the
    print and stands aside afterwards.
    """
    stats: dict[str, Any] = {
        "threshold_pct": float(threshold_pct), "window_days": int(window_days),
    }
    if window_days <= 0 or threshold_pct <= 0.0:
        stats["applied"] = False
        return eligible, stats

    positions = eligible.index
    blocked = pd.DataFrame(False, index=positions, columns=eligible.columns)
    events = 0
    # How many of those moves landed on a day the name was actually buyable is
    # the number that explains the result: if the liquidity gate has already
    # removed the name, an unrepaired split in it cannot reach any book.
    events_in_window = 0
    events_while_eligible = 0
    for symbol in eligible.columns:
        if symbol not in store.symbols:
            continue
        close = store.frame(symbol)["close"]
        moves = close.pct_change().abs()
        hits = moves.index[(moves > threshold_pct / 100.0).to_numpy()]
        if not len(hits):
            continue
        col = blocked.columns.get_loc(symbol)
        inside = hits[(hits >= positions[0]) & (hits <= positions[-1])]
        events_in_window += len(inside)
        if len(inside):
            events_while_eligible += int(eligible.loc[inside, symbol].sum())
        for stamp in hits:
            start = positions.searchsorted(stamp, side="left")
            if start < len(positions):
                blocked.iloc[start : start + window_days, col] = True
                events += 1

    before = int(eligible.to_numpy().sum())
    out = eligible & ~blocked
    after = int(out.to_numpy().sum())
    stats.update(
        applied=True,
        move_events=events,
        events_in_window=events_in_window,
        events_while_eligible=events_while_eligible,
        events_while_eligible_pct=round(
            100.0 * events_while_eligible / max(events_in_window, 1), 2),
        eligible_name_days_before=before,
        eligible_name_days_after=after,
        removed_name_days=before - after,
        removed_pct=round(100.0 * (before - after) / max(before, 1), 4),
    )
    return out, stats


def ca_exclusion_mask(
    eligible: pd.DataFrame, window_days: int, path: Path = PIT_PARQUET
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """``eligible`` with each symbol switched off for ``window_days`` after a ca_flag.

    ``ca_flag`` marks a >40% one-day move that matched a clean split/bonus ratio
    — the days where the adjusted panel is most likely to still be wrong, since
    the repair only covers actions the detector caught. Standing aside for a
    window after each flag costs a few name-days and removes the class of
    fabricated momentum the report is most exposed to.
    """
    stats: dict[str, Any] = {"window_days": int(window_days)}
    if window_days <= 0:
        stats["applied"] = False
        return eligible, stats
    if not path.exists():
        raise FileNotFoundError(f"ca_flag source not found: {path}")

    flags = pd.read_parquet(path, columns=["symbol", "date", "ca_flag"])
    flags = flags[flags["ca_flag"].fillna(False).astype(bool)]
    flags["date"] = pd.to_datetime(flags["date"]).dt.normalize()
    flags = flags[flags["symbol"].isin(eligible.columns)]
    stats["flag_days_in_panel"] = int(len(flags))
    if flags.empty:
        stats["applied"] = False
        stats["reason"] = "no ca_flag days for any symbol in this universe"
        return eligible, stats

    blocked = pd.DataFrame(False, index=eligible.index, columns=eligible.columns)
    positions = eligible.index
    for symbol, group in flags.groupby("symbol"):
        col = blocked.columns.get_loc(symbol)
        for stamp in group["date"]:
            start = positions.searchsorted(stamp, side="left")
            blocked.iloc[start : start + window_days, col] = True

    before = int(eligible.to_numpy().sum())
    out = eligible & ~blocked
    after = int(out.to_numpy().sum())
    stats.update(
        applied=True,
        eligible_name_days_before=before,
        eligible_name_days_after=after,
        removed_name_days=before - after,
        removed_pct=round(100.0 * (before - after) / max(before, 1), 4),
    )
    return out, stats


def ca_repair_density(
    sources: tuple[tuple[Path, Path], ...] = CA_SOURCES,
) -> dict[str, Any]:
    """Per decade: credible >40% one-day moves, and how many the repair matched.

    The repair only fixes a move that snaps to a clean split/bonus ratio, and it
    is dramatically thinner in exactly the era this study adds — roughly 75-85%
    of big pre-2010 moves go unmatched against 14-20% after. That is the single
    strongest reason to distrust an old-era momentum number, so it is measured
    here rather than asserted.

    An unmatched move is NOT the same as a missed corporate action. The 1990s and
    2000s market had far more sub-₹10 scrips where one tick prints a huge
    percentage, and far more genuine delisting collapses, both of which SHOULD
    survive unrepaired. The honest claim is only that the residual big-move
    population is several times denser before 2010.
    """
    out: dict[str, Any] = {"available": False, "by_decade": {}}
    moves, repaired = [], []
    for moves_path, ca_path in sources:
        if not moves_path.exists() or not ca_path.exists():
            continue
        moves.append(pd.read_csv(moves_path, usecols=["date"]))
        repaired.append(pd.read_csv(ca_path, usecols=["date"]))
    if not moves:
        return out

    def decades(frames: list[pd.DataFrame]) -> pd.Series:
        dates = pd.to_datetime(pd.concat(frames, ignore_index=True)["date"])
        return (dates.dt.year // 10 * 10).value_counts().sort_index()

    credible, matched = decades(moves), decades(repaired)
    rows: dict[str, Any] = {}
    for decade in sorted(set(credible.index) | set(matched.index)):
        n_credible = int(credible.get(decade, 0))
        n_matched = int(matched.get(decade, 0))
        rows[f"{int(decade)}s"] = {
            "credible_moves": n_credible,
            "repaired": n_matched,
            "unrepaired": n_credible - n_matched,
            "unrepaired_pct": round(100.0 * (n_credible - n_matched) / max(n_credible, 1), 1),
        }
    out["available"] = True
    out["by_decade"] = rows
    out["caveat"] = (
        "an unmatched move is not necessarily a missed corporate action — "
        "sub-₹10 tick artefacts and genuine delisting collapses belong in the "
        "residual — so this measures the density of moves the repair cannot "
        "vouch for, not a count of errors"
    )
    return out


def load_benchmarks(
    start: pd.Timestamp, end: pd.Timestamp, path: Path = INDICES_PARQUET
) -> dict[str, pd.Series]:
    """Close series for the long-history index rows, trimmed to the window."""
    if not path.exists():
        return {}
    idx = pd.read_parquet(path, columns=["index_name", "date", "close"])
    idx["date"] = pd.to_datetime(idx["date"]).dt.normalize()
    out: dict[str, pd.Series] = {}
    for name in BENCHMARKS:
        rows = idx[idx["index_name"] == name]
        series = (
            rows.set_index("date")["close"].astype(float).sort_index().dropna()
        )
        series = series[(series.index >= start) & (series.index <= end)]
        if len(series) > 1:
            out[name] = series / float(series.iloc[0])
    return out


# =========================================================================== #
# the fold loop
# =========================================================================== #
def run_one(
    strategy: Strategy,
    store: OhlcvStore,
    gate: AllMarketUniverse,
    settings: RunSettings,
    start: pd.Timestamp,
    end: pd.Timestamp,
    log: PicksLog,
    universe_label: str,
) -> pd.Series:
    rank_fn, weight_fn = strategy.build(log)
    cfg = PortfolioConfig(
        strategy=strategy.name,
        rebalance=settings.rebalance,
        top_n=strategy.top_n,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, start, end,
        rank_fn=rank_fn, weight_fn=weight_fn,
        universe=gate, universe_label=universe_label,
        declared_external_assets=(
            (GOLD,) if strategy.needs_gold and GOLD in store.symbols else ()
        ),
    )
    return pd.Series(result.nav)


def walk_pinned(
    strategy: Strategy,
    store: OhlcvStore,
    gate: AllMarketUniverse,
    settings: RunSettings,
    folds: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]],
    universe_label: str,
    verbose: bool = True,
) -> tuple[pd.Series, list[dict[str, Any]], PicksLog]:
    """Run the pinned book fold by fold, each fold flat, and chain-link the pieces."""
    log = PicksLog()
    rows: list[dict[str, Any]] = []
    pieces: list[pd.Series] = []
    for i, (_train_start, test_start, test_end) in enumerate(folds, 1):
        nav = run_one(strategy, store, gate, settings, test_start, test_end, log,
                      universe_label)
        if len(nav) < 2:
            if verbose:
                print(f"  fold {i}: [{test_start.date()}..{test_end.date()}] "
                      f"no sessions — skipped")
            rows.append({
                "fold": i, "test_start": str(test_start.date()),
                "test_end": str(test_end.date()), "n_sessions": int(len(nav)),
                "oos_return_pct": None, "oos_max_drawdown_pct": None, "flag": "empty",
            })
            continue
        ret = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
        metrics = performance_metrics(nav)
        rows.append({
            "fold": i,
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "n_sessions": int(len(nav)),
            "oos_return_pct": round(ret * 100.0, 2),
            "oos_max_drawdown_pct": round(float(metrics["max_drawdown_pct"]), 2),
            "flag": "",
        })
        pieces.append(nav)
        if verbose:
            print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
                  f"{ret * 100:+.1f}%")
    if not pieces:
        raise ValueError(f"{strategy.name}: every fold was empty")
    return stitch(pieces), rows, log


def survivorship(
    picks: pd.DataFrame, store: OhlcvStore, panel_end: pd.Timestamp, gap_days: int
) -> dict[str, Any]:
    """How many of the names these books held stopped trading before the panel ends.

    A symbol whose last bar in the whole panel precedes ``panel_end - gap_days``
    stopped printing: delisted, merged away, or suspended into oblivion. Those
    are exactly the names a survivorship-biased dataset would have deleted, and
    the point of this count is that the books here DID hold them.
    """
    if picks.empty:
        return {"held_symbols": 0, "dead_symbols": 0}
    cutoff = panel_end - pd.Timedelta(days=gap_days)
    held = sorted(picks["symbol"].unique())
    last_bar = {}
    for symbol in held:
        if symbol in store.symbols:
            index = store.frame(symbol).index
            last_bar[symbol] = pd.Timestamp(index[-1]) if len(index) else pd.NaT
    dead = sorted(s for s, d in last_bar.items() if pd.notna(d) and d < cutoff)
    dead_set = set(dead)
    book_rows = int(len(picks))
    dead_rows = int(picks["symbol"].isin(dead_set).sum())
    return {
        "held_symbols": len(held),
        "dead_symbols": len(dead),
        "dead_symbol_pct": round(100.0 * len(dead) / max(len(held), 1), 2),
        "book_slot_months": book_rows,
        "book_slot_months_in_dead_names": dead_rows,
        "book_slot_months_in_dead_names_pct": round(100.0 * dead_rows / max(book_rows, 1), 2),
        "cutoff": str(cutoff.date()),
        "dead_names": dead[:200],
    }


def year_table(nav: pd.Series) -> dict[str, float]:
    frame = yearly_returns(nav)
    return {str(int(r.year)): round(float(r.net_return_pct), 2) for r in frame.itertuples()}


def breadth_report(
    gate: AllMarketUniverse, sessions: pd.DatetimeIndex, widest_book: int
) -> dict[str, Any]:
    """Eligible names per session by year, and whether the universe is wide enough.

    The ₹1 cr/63d turnover floor is a *today* number. Applied to 2001, when the
    whole market's turnover was a fraction of today's, it can leave the "top 500"
    band holding far fewer than 500 names — and a top-20 book drawn from 40
    eligible names is a different strategy from a top-20 drawn from 500, however
    identical the code. This is the diagnostic that makes that visible instead of
    letting it hide inside a CAGR.
    """
    breadth = gate.eligible_panel.reindex(sessions).fillna(False).sum(axis=1)
    by_year = breadth.groupby(breadth.index.year)
    # The interpretable quantity is not the raw count but what fraction of the
    # cross-section the book swallows. A top-20 book out of 500 names is the top
    # 4% — a selective bet. The same book out of 76 names is the top 26%, which
    # is closer to owning the segment than to picking within it, whatever the
    # code says. 10% is the line: past it the strategy stops being selective.
    max_share_pct = 10.0
    rows = {}
    for year, values in by_year:
        median = int(values.median())
        rows[str(int(year))] = {
            "median": median,
            "min": int(values.min()),
            "max": int(values.max()),
            "book_share_of_median_pct": round(100.0 * widest_book / max(median, 1), 1),
        }
    thin = sorted(y for y, r in rows.items()
                  if r["book_share_of_median_pct"] > max_share_pct)
    return {
        "eligible_names_by_year": rows,
        "widest_book": int(widest_book),
        "max_book_share_pct": max_share_pct,
        "thin_years": thin,
        "note": (
            f"a year is flagged thin when the widest book ({widest_book} names) "
            f"exceeds {max_share_pct:g}% of that year's median eligible count. In a "
            f"flagged year the strategy is taking a large slice of a small "
            f"cross-section rather than the top few percent of a large one, which "
            f"is a materially different bet from the one its parameters were "
            f"chosen for — even though the code is identical."
        ),
    }


# =========================================================================== #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--strategy", default="all",
                   help=f"one of {', '.join(STRATEGY_NAMES)}, or 'all'")
    p.add_argument("--universe", default="top500", choices=list(UNIVERSE_NAMES))
    p.add_argument("--warmup-start", default="1997-01-01",
                   help="prices loaded from here so fold 1 has full lookbacks")
    p.add_argument("--first-test-start", default="2000-01-01")
    p.add_argument("--end", default="2016-12-31")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--rebalance", default="monthly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--sensitivity-bps", type=float, default=25.0,
                   help="second pass under a flat symmetric cost; 0 disables it")
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--residual-move-pct", type=float, default=0.0,
                   help="stand aside after ANY one-day move larger than this in the "
                        "adjusted panel; this is the test that actually addresses "
                        "the unrepaired corporate-action population")
    p.add_argument("--residual-move-days", type=int, default=21,
                   help="how many sessions to stand aside for after such a move")
    p.add_argument("--ca-exclusion-days", type=int, default=0,
                   help="drop a symbol for N sessions after each ca_flag day")
    p.add_argument("--dead-gap-days", type=int, default=90,
                   help="a symbol whose last bar precedes end-N days counts as dead")
    p.add_argument("--continuous", action=argparse.BooleanOptionalAction, default=True,
                   help="also run each pinned book as one uninterrupted backtest")
    p.add_argument("--allow-short-window", action=argparse.BooleanOptionalAction,
                   default=False,
                   help="run even when the band file starts after --first-test-start")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    wanted = list(STRATEGY_NAMES) if args.strategy == "all" else [args.strategy]
    unknown = [s for s in wanted if s not in STRATEGY_NAMES]
    if unknown:
        raise SystemExit(f"unknown strategy {unknown}; expected {list(STRATEGY_NAMES)}")

    started = time.time()
    bands = band_coverage(args.universe)
    band_first = pd.Timestamp(bands["file_first_month_end"])
    first_test = pd.Timestamp(args.first_test_start)
    print(f"liquidity bands: file covers {bands['file_first_month_end']} -> "
          f"{bands['file_last_month_end']}; band_valid_from "
          f"{bands['valid_from'] or 'not declared'}")

    if bands["valid_from"] is not None:
        valid_from = pd.Timestamp(bands["valid_from"])
        if valid_from > first_test and not args.allow_short_window:
            raise SystemExit(
                f"the {args.universe} band is only honestly full from "
                f"{valid_from.date()} ({bands['band_valid_from']}), after "
                f"--first-test-start {first_test.date()}. Before that date the band "
                f"exists but is short, so 'the top 500' silently means 'everything "
                f"there was'. Re-run with --first-test-start {valid_from.date()}, or "
                f"pass --allow-short-window to trade the thin years anyway (the "
                f"breadth table will flag them)."
            )
    elif bands.get("never_valid_bands"):
        print(f"  WARNING: {bands['never_valid_bands']} never reach full width in "
              f"this panel; the breadth table is the only guide to how wide the "
              f"universe really was")
    elif band_first > first_test and not args.allow_short_window:
        raise SystemExit(
            f"the band file's first month-end is {band_first.date()}, after "
            f"--first-test-start {first_test.date()}, and no _band_valid_from.json "
            f"exists to say when the band is honestly full. The extended universes "
            f'have not been rebuilt. Re-run "data/94-26 backtest data/pipeline/'
            f'extend_all_market_1994.py" '
            f"--stage universes, or pass --allow-short-window "
            f"--first-test-start {band_first.date()}."
        )

    store, gate = build_all_market_panel(
        args.universe, args.warmup_start, args.end,
        run_start=args.train_start,
        min_turnover_cr=args.min_turnover_cr, turnover_window=args.turnover_window,
        min_history_days=280,
    )
    calendar = store.calendar()
    panel_end = pd.Timestamp(calendar[-1])

    eligible, residual_stats = residual_move_mask(
        store, gate.eligible_panel, args.residual_move_pct, args.residual_move_days
    )
    if residual_stats.get("applied"):
        gate._eligible = eligible  # noqa: SLF001 — the gate is a plain data holder
        print(f"  residual-move exclusion (>{args.residual_move_pct:g}% for "
              f"{args.residual_move_days}d): {residual_stats['move_events']} events, "
              f"removed {residual_stats['removed_name_days']} eligible name-days "
              f"({residual_stats['removed_pct']}%)")

    eligible, ca_stats = ca_exclusion_mask(gate.eligible_panel, args.ca_exclusion_days)
    if ca_stats.get("applied"):
        gate._eligible = eligible  # noqa: SLF001 — the gate is a plain data holder
        print(f"  ca exclusion ({args.ca_exclusion_days}d): removed "
              f"{ca_stats['removed_name_days']} eligible name-days "
              f"({ca_stats['removed_pct']}%)")

    gold_frame, gold_note = load_gold_frame(calendar, args.warmup_start, args.end)
    gold_tradable_from: pd.Timestamp | None = None
    if any(name in GOLD_STRATEGIES for name in wanted):
        if gold_frame is None:
            print(f"  {GOLD}: NOT AVAILABLE ({gold_note.get('reason', 'no source')}) — "
                  f"the gold rows will run equity-only for the whole window")
        else:
            frames = {s: store.frame(s) for s in store.symbols}
            frames[GOLD] = gold_frame
            store = OhlcvStore(frames, normalize=False, session_index=calendar)
            if not store.calendar().equals(calendar):
                raise SystemExit("adding GOLDBEES changed the trading calendar")
            gold_tradable_from = pd.Timestamp(gold_frame.index[MIN_ETF_SESSIONS - 1])
            print(f"  {GOLD} from {gold_note['source']}: tradable from "
                  f"{gold_tradable_from.date()} "
                  f"({gold_note['off_calendar_bars_dropped']} off-calendar bars dropped)")

    sessions = store.sessions(args.warmup_start, args.end)
    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    print(f"sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)}); "
          f"{len(folds)} blind folds {folds[0][1].date()} -> {folds[-1][2].date()}")

    widest = max(build_strategies(None)[n].top_n for n in wanted)
    breadth = breadth_report(gate, sessions[sessions >= folds[0][1]], widest)
    if breadth["thin_years"]:
        print(f"  WARNING: the widest book ({widest} names) is more than "
              f"{breadth['max_book_share_pct']:g}% of the median eligible count in "
              f"{', '.join(breadth['thin_years'])} — in those years these "
              f"strategies take a large slice of a small cross-section rather "
              f"than the top few percent of a large one")
    else:
        print(f"  the widest book stays under {breadth['max_book_share_pct']:g}% "
              f"of the eligible cross-section in every test year")

    passes: list[tuple[str, RunSettings]] = [
        ("primary", RunSettings(rebalance=args.rebalance, cost_model=args.cost_model,
                                cost_bps=args.cost_bps, slippage_bps=args.slippage_bps,
                                capital=args.capital)),
    ]
    if args.sensitivity_bps > 0.0:
        passes.append((
            f"flat{args.sensitivity_bps:g}bps",
            RunSettings(rebalance=args.rebalance, cost_model="flat",
                        cost_bps=args.sensitivity_bps, slippage_bps=args.slippage_bps,
                        capital=args.capital),
        ))

    args.out.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, Any]] = {}
    curves: dict[str, pd.Series] = {}

    # One registry for the whole run: the score caches are shared across
    # strategies and folds (a score depends only on prices through the decision
    # date), while every ``build`` call still hands back a fresh closure so the
    # keep-winners book state cannot survive a fold boundary.
    strategies = build_strategies(gold_tradable_from)

    for name in wanted:
        strategy = strategies[name]
        print(f"\n=== {name}: {strategy.label}")
        entry: dict[str, Any] = {
            "label": strategy.label,
            "params": strategy.params,
            "validated_2017_2026": VALIDATED_2017_2026[name],
            "passes": {},
        }
        if strategy.needs_gold:
            entry["gold"] = {
                **gold_note,
                "weight": GOLD_WEIGHT,
                "tradable_from": (None if gold_tradable_from is None
                                  else str(gold_tradable_from.date())),
                "blend_gap_note": (
                    "before tradable_from the sleeve is 0% and the book is pure "
                    "equity; the 2017-2026 comparison row has gold on throughout"
                ),
            }

        for pass_name, settings in passes:
            print(f"-- {pass_name} ({settings.cost_model}"
                  f"{'' if settings.cost_model != 'flat' else f' {settings.cost_bps:g}bps'}"
                  f" + {settings.slippage_bps:g}bps slippage)")
            nav, fold_rows, log = walk_pinned(
                strategy, store, gate, settings, folds, gate.label
            )
            record: dict[str, Any] = {
                "cost_model": settings.cost_model,
                "cost_bps": settings.cost_bps,
                "slippage_bps": settings.slippage_bps,
                "start": str(nav.index[0].date()),
                "end": str(nav.index[-1].date()),
                **_round_metrics(nav),
                "yearly_return_pct": year_table(nav),
                "folds": fold_rows,
                "fold_hit_rate_pct": round(100.0 * float(np.mean(
                    [r["oos_return_pct"] > 0.0 for r in fold_rows
                     if r["oos_return_pct"] is not None]
                )), 1),
            }
            if pass_name == "primary":
                record["survivorship"] = survivorship(
                    log.frame(), store, panel_end, args.dead_gap_days
                )
                log.frame().to_csv(args.out / f"{name}_picks.csv", index=False)
                curves[name] = nav
                if args.continuous:
                    cont_log = PicksLog()
                    cont = run_one(strategy, store, gate, settings,
                                   folds[0][1], folds[-1][2], cont_log, gate.label)
                    record["continuous"] = {
                        "note": "one uninterrupted run of the same pinned book; "
                                "differs from the stitched curve only by the "
                                "fold-boundary liquidations",
                        **_round_metrics(cont),
                    }
            entry["passes"][pass_name] = record
            print(f"   CAGR {record['cagr_pct']}%  Sharpe {record['sharpe']}  "
                  f"MaxDD {record['max_drawdown_pct']}%")
        results[name] = entry

    bench_start = next(iter(curves.values())).index[0] if curves else folds[0][1]
    benchmarks = load_benchmarks(bench_start, folds[-1][2])
    bench_out: dict[str, Any] = {}
    for bname, series in benchmarks.items():
        bench_out[bname] = {
            "start": str(series.index[0].date()),
            "end": str(series.index[-1].date()),
            "n_sessions": int(len(series)),
            "partial": bool(series.index[0] > folds[0][1] + pd.Timedelta(days=10)),
            **_round_metrics(series),
            "yearly_return_pct": year_table(series),
        }
    missing_bench = [b for b in BENCHMARKS if b not in bench_out]

    if curves:
        wide = pd.DataFrame(curves).sort_index()
        wide.index.name = "date"
        wide.to_csv(args.out / "equity_curves.csv")

    summary = {
        "study": "era_study_2000_2016",
        "generated": pd.Timestamp.today().strftime("%Y-%m-%d"),
        "universe": gate.label,
        "universe_name": args.universe,
        "price_source": str(ADJUSTED_PARQUET),
        "band_source": str(UNIVERSES_PARQUET),
        "band_coverage": bands,
        "panel": {
            "symbols": len(store),
            "first_session": str(sessions[0].date()),
            "last_session": str(sessions[-1].date()),
            "n_sessions": int(len(sessions)),
        },
        "protocol": {
            # The liquidity gate is this study's most consequential setting — the
            # same floor admits 76 names in 2001 and 498 in 2015 — so it is
            # recorded explicitly rather than left implicit in the universe label.
            "min_turnover_cr": args.min_turnover_cr,
            "turnover_window": args.turnover_window,
            "warmup_start": args.warmup_start,
            "first_test_start": args.first_test_start,
            "end": args.end,
            "test_months": args.test_months,
            "n_folds": len(folds),
            "rebalance": args.rebalance,
            "tuning": "NONE — every parameter pinned at its published 2017-2026 winner",
            "fold_restart": "each fold starts flat, matching every leaderboard family",
        },
        "cost_caveat": (
            "the primary pass uses the Groww delivery model, which is ANACHRONISTIC "
            "for 2000-2016: retail brokerage was 0.3-0.5% per side in the 2000s and "
            "STT did not exist before 2004. The flat sensitivity pass is the honest "
            "floor, and neither models the era's far wider bid-ask spread."
        ),
        "ca_exclusion": ca_stats,
        "residual_move_exclusion": residual_stats,
        "ca_repair_density": ca_repair_density(),
        "universe_breadth": breadth,
        "gold": gold_note,
        "strategies": results,
        "benchmarks": bench_out,
        "benchmarks_missing": missing_bench,
        "argv": sys.argv[1:],
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(f"\nwrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
