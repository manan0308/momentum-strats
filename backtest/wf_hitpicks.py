#!/usr/bin/env python3
"""Honest walk-forward test of the Bull-Score family (Hitpicks V6).

Same protocol as ``wf_ram15.py`` and ``wf_rotate3.py``: tune on everything up
to the fold, lock the next 12 months' parameters, then trade all locked windows
as one uninterrupted out-of-sample portfolio.

    python3 wf_hitpicks.py --out outputs/wf_hitpicks

Weekly rebalance, because the strategy's stop-loss check (close < SMA20 AND
RSI < 45) only fires on a rebalance call; picks still refresh on the first call
of each new month.

WHAT THIS IS A MODEL OF
-----------------------
``ported_strategies.py::hitpicks_v6_weight_fn``: a 9-point bull score (three
SMA checks, three momentum checks, distance-from-52w-high, distance-from-52w-low
and an RSI band), a sector gate that only admits names from the strongest
sectors by 60-day median return, tiered pick counts down to a 10-name book, and
a NIFTY-vs-SMA200 cash overlay.

The two knobs the walk-forward tunes are the score threshold
(``min_score``) and how many sectors the gate admits (``n_sectors_allowed``).
The nine score conditions and the cash overlay are frozen.

WHY THE UNIVERSE IS PIT, NOT THE CURATED 264
--------------------------------------------
``strategies/hitpicks/data/universe.csv`` is a 264-name list of companies that
are alive and interesting *today*. Backtesting a stock picker on it would let
the picker choose only from names already known to have survived to 2026 -
the exact survivorship bias the PIT package exists to remove, and it would make
this family incomparable with the other walk-forwards. So the curated filter is
dropped and the strategy runs on the same PIT Nifty 500 panel as RAM-15 and
rotate3. Only 229 of those 264 names are even in the PIT universe, so this is a
different and much harder test than ``outputs/hitpicks_v6_full``; the numbers
are not comparable with that run.

SECTORS
-------
The sector gate needs a sector for every PIT name, including the delisted ones.
``data/pit/.../universe/reference/sector_map.csv`` covers all 1075 PIT symbols
but leaves 348 as "Unknown"; those are filled where possible from
``strategies/fable15/engine/sectors_final.parquet``, and the two files'
vocabularies are normalised onto one (yfinance's "Financial Services" ->
"Financials", and so on). 255 names - almost all of them delisted - still have
no sector.

Those unclassified names BYPASS the sector gate rather than being dropped by
it. Dropping them would quietly delete the dead companies again, which is the
bias this whole study is built to avoid; letting them through only ever makes
the gate weaker, so the choice cannot flatter the strategy. It does mean the
gate binds more in later years: unclassified names are 23% of the eligible
universe in 2016 and 0% by 2026. ``sector_coverage`` in summary.json records
the series so a reader can judge how binding the gate really was.

Note also that with 11 classified sectors, ``n_sectors_allowed=12`` turns the
gate off entirely. That is deliberate - it is the control that tells us whether
the sector gate earns its place at all.

DELIBERATE DEVIATIONS from ported_strategies (none adds a degree of freedom):

1. Features are computed on the trailing ``TAIL_SESSIONS`` window, which turns
   the history requirement from ">= 250 non-NaN bars ever" into ">= 250 of the
   last 400 sessions". Slightly stricter about recent gaps, same in spirit, and
   it is what makes the per-date cache affordable.
2. Sector 60-day returns use the median of the eligible constituents for every
   sector (the original prefers a sector ETF where one exists).
3. Training candidates start independently. The selected OOS schedule runs as
   one portfolio: live holdings and the monthly-pick lifecycle carry through
   fold boundaries while the locked parameters change on their effective date.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership (including delisted names).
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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_api import (  # noqa: E402
    CausalGlitchUniverse,
    DATA_DIR,
    EQUITIES_CSV_DIR,
    OhlcvStore,
    Universe,
    UniverseSpec,
    find_scale_glitches,
    load_pit_membership,
)
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
)
from ported_strategies import _cash_fraction, _load_nifty_close  # noqa: E402
from research_protocol import DEFAULT_PROTOCOL, validate_research_cli_args  # noqa: E402
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _round_metrics,
    fold_edges,
    load_pit_price_store,
)
import wf_family  # noqa: E402

REPO: Final[Path] = Path(__file__).resolve().parent.parent
PIT_SECTOR_CSV: Final[Path] = (
    DATA_DIR / "pit" / "pit_nifty500_package" / "universe" / "reference" / "sector_map.csv"
)
FALLBACK_SECTOR_PARQUET: Final[Path] = (
    REPO / "backtest" / "strategy_sources" / "sectors_final.parquet"
)

TAIL_SESSIONS: Final[int] = 400
MIN_SESSIONS: Final[int] = 260
MIN_HISTORY_BARS: Final[int] = 250
BOOK: Final[int] = 10  # the strategy's own book size, not a tuned knob
UNKNOWN: Final[str] = "Unknown"
MIN_SECTOR_MEMBERS: Final[int] = 2
_YEAR: Final[int] = 252
SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")

# The two source files disagree on vocabulary; collapse yfinance's onto NSE's.
SECTOR_ALIASES: Final[dict[str, str]] = {
    "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Basic Materials": "Materials",
}


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class HitpicksParams:
    """Score threshold and sector-gate width."""

    min_score: int
    n_sectors_allowed: int

    def __post_init__(self) -> None:
        if not 1 <= self.min_score <= 9:
            raise ValueError("min_score must be in [1, 9]")
        if self.n_sectors_allowed < 1:
            raise ValueError("n_sectors_allowed must be >= 1")

    @property
    def label(self) -> str:
        return f"s{self.min_score}_sec{self.n_sectors_allowed}"

    def as_dict(self) -> dict[str, int]:
        return {
            "min_score": int(self.min_score),
            "n_sectors_allowed": int(self.n_sectors_allowed),
        }


AXES: Final[tuple[str, ...]] = ("min_score", "n_sectors_allowed")


def parse_grid(text: str) -> list[HitpicksParams]:
    """``'min_score=6,7;n_sectors_allowed=8,10'`` -> the cartesian product."""
    axes: dict[str, list[str]] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        axes[name.strip()] = [v.strip() for v in values.split(",") if v.strip()]
    unknown = set(axes) - set(AXES)
    if unknown:
        raise ValueError(f"unknown grid axes: {sorted(unknown)}")
    if set(axes) != set(AXES):
        raise ValueError(f"grid needs all of {list(AXES)}")
    combos = [
        HitpicksParams(min_score=int(s), n_sectors_allowed=int(n))
        for s, n in itertools.product(axes["min_score"], axes["n_sectors_allowed"])
    ]
    if not combos:
        raise ValueError("empty --grid")
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# sectors
# --------------------------------------------------------------------------- #
def load_sector_map() -> dict[str, str]:
    """symbol -> sector for every PIT name; ``UNKNOWN`` where neither source knows."""
    pit = pd.read_csv(PIT_SECTOR_CSV)
    base = {
        str(row.symbol).strip().upper(): SECTOR_ALIASES.get(str(row.sector), str(row.sector))
        for row in pit.itertuples()
    }
    fallback: dict[str, str] = {}
    if FALLBACK_SECTOR_PARQUET.exists():
        frame = pd.read_parquet(FALLBACK_SECTOR_PARQUET)
        for row in frame.itertuples():
            symbol = str(row.ticker).replace(".NS", "").strip().upper()
            sector = str(row.sector_final)
            fallback[symbol] = SECTOR_ALIASES.get(sector, sector)
    return {
        symbol: (fallback.get(symbol, UNKNOWN) if sector == UNKNOWN else sector)
        for symbol, sector in base.items()
    }


# --------------------------------------------------------------------------- #
# the frozen bull score
# --------------------------------------------------------------------------- #
def _wilder(panel: pd.DataFrame, period: int) -> pd.DataFrame:
    return panel.ewm(alpha=1.0 / period, adjust=False).mean()


def _rsi(close: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0.0), period)
    loss = _wilder((-delta).clip(lower=0.0), period)
    rs = gain / loss.replace(0.0, np.nan)
    return 100.0 - 100.0 / (1.0 + rs)


@dataclass(frozen=True)
class BullSnapshot:
    """One rebalance date's params-independent inputs to the Hitpicks pick."""

    score: pd.Series  # 0-9, NaN where a name has too little history
    sma20: pd.Series
    rsi: pd.Series
    last: pd.Series
    sector_rank: tuple[str, ...]  # classified sectors, strongest 60d median first
    eligible: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.score.empty


def _empty_snapshot(eligible: tuple[str, ...]) -> BullSnapshot:
    blank = pd.Series(dtype=float)
    return BullSnapshot(blank, blank, blank, blank, (), eligible)


def compute_snapshot(
    view: MarketView, eligible: tuple[str, ...], sectors: dict[str, str]
) -> BullSnapshot:
    """The 9-point score, the stop-check inputs and the sector ranking, as of ``view.as_of``."""
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _empty_snapshot(eligible)
    close = panel.iloc[-TAIL_SESSIONS:].loc[:, names]

    last = close.iloc[-1]
    sma20 = close.tail(20).mean()
    sma50 = close.tail(50).mean()
    sma200 = close.tail(200).mean()
    r20 = (last / close.iloc[-22] - 1.0) * 100.0
    r60 = (last / close.iloc[-62] - 1.0) * 100.0
    high252 = close.tail(_YEAR).max()
    low252 = close.tail(_YEAR).min()
    dist_high = (last / high252 - 1.0) * 100.0
    dist_low = (last / low252 - 1.0) * 100.0
    rsi = _rsi(close).iloc[-1]

    score = (
        (last > sma20).astype(int)
        + (last > sma50).astype(int)
        + (last > sma200).astype(int)
        + (r20 > 0.0).astype(int)
        + (r60 > 5.0).astype(int)
        + (r60 > 15.0).astype(int)
        + ((dist_high >= -25.0) & (dist_high <= 0.0)).astype(int)
        + (dist_low > 20.0).astype(int)
        + ((rsi >= 45.0) & (rsi <= 75.0)).astype(int)
    )
    score = score.where(close.notna().sum() >= MIN_HISTORY_BARS)

    by_sector: dict[str, list[float]] = {}
    for symbol in close.columns:
        sector = sectors.get(symbol, UNKNOWN)
        value = float(r60.get(symbol, np.nan))
        if sector != UNKNOWN and np.isfinite(value):
            by_sector.setdefault(sector, []).append(value)
    ranked = sorted(
        (
            (float(np.median(values)), name)
            for name, values in by_sector.items()
            if len(values) >= MIN_SECTOR_MEMBERS
        ),
        reverse=True,
    )
    return BullSnapshot(
        score=score,
        sma20=sma20,
        rsi=rsi,
        last=last,
        sector_rank=tuple(name for _, name in ranked),
        eligible=eligible,
    )


class SnapshotCache:
    """Memoises the bull snapshot by date across parameter combos and folds.

    Nothing in the snapshot depends on ``min_score`` or ``n_sectors_allowed`` -
    those are applied afterwards - so the same date is identical in every fold.
    The eligibility check makes that assumption fail loudly rather than silently.
    """

    def __init__(self, sectors: dict[str, str]) -> None:
        self._sectors = sectors
        self._by_date: dict[pd.Timestamp, BullSnapshot] = {}
        self.hits = 0
        self.misses = 0

    def snapshot(self, view: MarketView) -> BullSnapshot:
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
        computed = compute_snapshot(view, eligible, self._sectors)
        self._by_date[view.as_of] = computed
        return computed


def _tier(pool: pd.Series, level: int) -> list[str]:
    """Names scoring exactly ``level``, alphabetical - the original's tie-break."""
    return sorted(str(s) for s in pool[pool == level].index)


def hitpicks_weight_fn(
    params: HitpicksParams,
    cache: SnapshotCache,
    sectors: dict[str, str],
    nifty: pd.Series,
):
    """Monthly re-pick with weekly stop checks. Run with ``--rebalance weekly``.

    ``held`` is state, so a fresh weight_fn must be built per backtest run; the
    cache is stateless and is shared.
    """
    held: list[str] = []
    held_month = ""

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held, held_month
        snap = cache.snapshot(view)
        if snap.empty:
            held, held_month = [], ""
            return pd.Series(dtype=float)

        cash = _cash_fraction(nifty, view.as_of)
        month = view.as_of.strftime("%Y-%m")

        if month != held_month:
            allowed = set(snap.sector_rank[: params.n_sectors_allowed])
            # Unclassified names bypass the gate rather than being dropped by it.
            passes_sector = snap.score.index.map(
                lambda s: sectors.get(s, UNKNOWN) == UNKNOWN or sectors.get(s) in allowed
            )
            pool = snap.score[(snap.score >= params.min_score) & passes_sector]
            above: list[str] = []
            for level in range(9, params.min_score, -1):
                above.extend(_tier(pool, level))
            if len(above) >= BOOK:
                picks = above[:BOOK]
            elif len(above) >= 4:
                picks = above
            else:
                need = max(0, 3 - len(above))
                picks = above + _tier(pool, params.min_score)[:need]
            held, held_month = picks, month
        else:  # weekly stop check: close < sma20 AND rsi < 45
            held = [
                s for s in held
                if s in snap.score.index
                and not (snap.last[s] < snap.sma20[s] and snap.rsi[s] < 45.0)
            ]

        if not held:
            return pd.Series(dtype=float)
        return pd.Series((1.0 - cash) / len(held), index=held, dtype=float)

    return weight_fn


def hitpicks_scheduled_weight_fn(
    schedule: list[wf_family.ScheduledParams],
    cache: SnapshotCache,
    sectors: dict[str, str],
    nifty: pd.Series,
):
    """Continuous OOS callback with live holdings and fold-effective params."""
    held_month = ""
    active_params: HitpicksParams | None = None

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held_month, active_params
        item = next(
            (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
            None,
        )
        if item is None:
            raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
        params = item.params
        if not isinstance(params, HitpicksParams):
            raise TypeError(f"expected HitpicksParams, got {type(params).__name__}")

        if active_params is not None and params != active_params:
            # A new locked rule must take effect at its first rebalance even if a
            # non-standard fold boundary falls inside the same calendar month.
            held_month = ""
        active_params = params

        held = [
            str(symbol) for symbol, weight in view.current_weights.items()
            if float(weight) > 0.0
        ]
        snap = cache.snapshot(view)
        if snap.empty:
            held_month = ""
            return pd.Series(dtype=float)

        cash = _cash_fraction(nifty, view.as_of)
        month = view.as_of.strftime("%Y-%m")
        if month != held_month:
            allowed = set(snap.sector_rank[: params.n_sectors_allowed])
            passes_sector = snap.score.index.map(
                lambda symbol: sectors.get(symbol, UNKNOWN) == UNKNOWN
                or sectors.get(symbol) in allowed
            )
            pool = snap.score[(snap.score >= params.min_score) & passes_sector]
            above: list[str] = []
            for level in range(9, params.min_score, -1):
                above.extend(_tier(pool, level))
            if len(above) >= BOOK:
                held = above[:BOOK]
            elif len(above) >= 4:
                held = above
            else:
                need = max(0, 3 - len(above))
                held = above + _tier(pool, params.min_score)[:need]
            held_month = month
        else:
            held = [
                symbol for symbol in held
                if symbol in snap.score.index
                and not (
                    snap.last[symbol] < snap.sma20[symbol]
                    and snap.rsi[symbol] < 45.0
                )
            ]

        if not held:
            return pd.Series(dtype=float)
        return pd.Series((1.0 - cash) / len(held), index=held, dtype=float)

    return weight_fn


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: list[wf_family.ScheduledParams],
    settings: RunSettings,
    cache: SnapshotCache,
    sectors: dict[str, str],
    nifty: pd.Series,
) -> pd.Series:
    """One uninterrupted Hitpicks OOS portfolio across all selected folds."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = schedule[0].test_start
    schedule, decision_start = wf_family.seed_first_oos_decision(
        schedule, store.calendar()
    )
    cfg = PortfolioConfig(
        strategy="hitpicks_continuous_walkforward",
        rebalance=settings.rebalance,
        top_n=BOOK,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, decision_start, schedule[-1].test_end,
        weight_fn=hitpicks_scheduled_weight_fn(schedule, cache, sectors, nifty),
        universe=universe, universe_label="pit_nifty500_wf",
    )
    published = pd.Series(result.nav).loc[oos_start:].copy()
    published.iloc[0] = 1.0
    return published


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: HitpicksParams,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
    cache: SnapshotCache,
    sectors: dict[str, str],
    nifty: pd.Series,
) -> pd.Series:
    """One Hitpicks backtest over ``[start, end]``; returns the daily NAV."""
    cfg = PortfolioConfig(
        strategy=f"hitpicks_{params.label}",
        rebalance=settings.rebalance,
        top_n=BOOK,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store,
        cfg,
        start,
        end,
        weight_fn=hitpicks_weight_fn(params, cache, sectors, nifty),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    return pd.Series(result.nav)


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


def sector_coverage(
    universe: Universe, sessions: pd.DatetimeIndex, sectors: dict[str, str]
) -> list[dict[str, Any]]:
    """Per-year share of the eligible universe with no sector classification."""
    panel = universe.eligible_panel.loc[sessions]
    rows: list[dict[str, Any]] = []
    for year, block in panel.groupby(panel.index.year):
        row = block.iloc[len(block) // 2]
        names = [str(s) for s in row.index[row.to_numpy()]]
        unknown = [s for s in names if sectors.get(s, UNKNOWN) == UNKNOWN]
        rows.append({
            "year": int(year),
            "eligible": len(names),
            "unclassified": len(unknown),
            "unclassified_pct": round(100.0 * len(unknown) / len(names), 1) if names else None,
        })
    return rows


def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default="min_score=6,7,8;n_sectors_allowed=8,10,12")
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01",
                   help="prices loaded from here so 2014 signals have full lookbacks")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="weekly",
                   help="weekly so the stop-loss checks can fire; picks still refresh monthly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--glitch-filter", action=argparse.BooleanOptionalAction, default=False,
                   help="rejected: whole-window removal is forward-looking")
    p.add_argument("--causal-glitch-filter", action=argparse.BooleanOptionalAction,
                   default=False, help="quarantine only on/after the first observed scale jump")
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument("--legacy-pit-prices", action="store_true",
                   help="reproduce old PIT/equities CSV splice; legacy diagnostic only")
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    combos = parse_grid(args.grid)
    sectors = load_sector_map()
    classified = sorted({s for s in sectors.values() if s != UNKNOWN})
    nifty = _load_nifty_close()

    membership = load_pit_membership()
    symbols = membership.symbols
    source_label = "legacy PIT CSVs" if args.legacy_pit_prices else "canonical adjusted tape"
    print(f"loading {len(symbols)} official-membership aliases from {source_label} "
          f"({args.warmup_start} -> {args.end})")
    store, coverage = load_pit_price_store(
        symbols, args.warmup_start, args.end,
        legacy_pit_prices=args.legacy_pit_prices,
    )
    print(f"  store: {len(store)} symbols  {coverage}")
    print(f"  sectors: {len(classified)} classified ({', '.join(classified)}); "
          f"{sum(1 for v in sectors.values() if v == UNKNOWN)} unclassified symbols bypass the gate")

    dropped: list[str] = []
    if args.glitch_filter and args.causal_glitch_filter:
        raise ValueError("choose either whole-window or causal glitch filtering, not both")
    if args.glitch_filter:
        glitches = find_scale_glitches(store, args.train_start, args.end)
        dropped = [str(s) for s in glitches["symbol"]]
        store = store.subset([s for s in store.symbols if s not in set(dropped)])
        print(f"  glitch filter dropped {len(dropped)} symbols -> {len(store)} remain")

    universe = Universe(
        store,
        UniverseSpec(
            pit_nifty500=True,
            min_turnover_cr=args.min_turnover_cr,
            turnover_window=args.turnover_window,
            min_history_days=MIN_SESSIONS,
        ),
        membership=membership,
    )
    if args.causal_glitch_filter:
        universe = CausalGlitchUniverse(
            universe, store, args.glitch_threshold_pct / 100.0
        )
        events = universe.glitch_events
        coverage = {
            **coverage,
            "glitch_filter_mode": "causal",
            "glitch_threshold_pct": args.glitch_threshold_pct,
            "causal_glitch_events": int(len(events)),
            "glitch_quarantined": sorted(events["symbol"].astype(str).tolist()),
        }
    else:
        coverage = {**coverage, "glitch_filter_mode": "off"}
    sessions = store.sessions(args.train_start, args.end)
    breadth = universe.eligible_panel.loc[sessions].sum(axis=1)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)}), "
          f"eligible names/day: min {int(breadth.min())} median {int(breadth.median())} "
          f"max {int(breadth.max())}")
    coverage_rows = sector_coverage(universe, sessions, sectors)

    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    settings = RunSettings(
        rebalance=args.rebalance,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
    )
    cache = SnapshotCache(sectors)
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[wf_family.ScheduledParams] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, HitpicksParams]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings, cache, sectors, nifty)
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        # Ties break toward the wider sector gate: it is the weaker restriction.
        best_value, best = max(scored, key=lambda item: (item[0], item[1].n_sectors_allowed))
        spread = [v for v, _ in scored if v > -1e8]
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen_min_score": best.min_score,
            "chosen_n_sectors_allowed": best.n_sectors_allowed,
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append(wf_family.ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f})")

    stitched = run_schedule(
        store, universe, schedule, settings, cache, sectors, nifty
    ).dropna().sort_index()
    for row, item in zip(fold_rows, schedule):
        fold_nav = wf_family._continuous_fold_nav(stitched, item.test_start, item.test_end)
        oos_return = float(fold_nav.iloc[-1] / fold_nav.iloc[0] - 1.0)
        row["oos_return_pct"] = round(oos_return * 100.0, 2)
        row["oos_max_drawdown_pct"] = round(_metric(fold_nav, "max_drawdown_pct"), 2)
        print(f"  fold {row['fold']}/{len(schedule)} OOS {oos_return * 100:+.1f}%")
    args.out.mkdir(parents=True, exist_ok=True)

    reference: dict[str, Any] | None = None
    if args.full_reference:
        print("hindsight reference: best fixed parameters over the identical OOS dates")
        _, decision_start = wf_family.seed_first_oos_decision(schedule, store.calendar())
        reference_sessions = store.calendar()
        reference_sessions = reference_sessions[
            (reference_sessions >= schedule[0].test_start)
            & (reference_sessions <= schedule[-1].test_end)
        ]
        best_full: tuple[float, HitpicksParams, pd.Series] | None = None
        for params in combos:
            raw_nav = run_combo(
                store, universe, params, decision_start, schedule[-1].test_end,
                settings, cache, sectors, nifty,
            )
            nav, _ = wf_family.normalize_continuous_oos_curve(
                raw_nav, decision_start, reference_sessions
            )
            value = _metric(nav, args.select_by)
            value = value if np.isfinite(value) else -1e9
            if best_full is None or value > best_full[0]:
                best_full = (value, params, nav)
        assert best_full is not None
        _, params_full, nav_full = best_full
        reference = {
            "note": "in-sample: fixed parameters picked with full knowledge of the identical OOS dates",
            "params": params_full.as_dict(),
            "start": str(nav_full.index[0].date()),
            "end": str(nav_full.index[-1].date()),
            **_round_metrics(nav_full),
        }
        print(f"  {params_full.label}: CAGR {reference['cagr_pct']}%  "
              f"Sharpe {reference['sharpe']}  MaxDD {reference['max_drawdown_pct']}%")
        full_curve = nav_full.rename_axis("date").reset_index()
        full_curve.columns = ["date", "nav"]
        full_curve["date"] = full_curve["date"].dt.strftime("%Y-%m-%d")
        full_curve.to_csv(args.out / "full_period_reference_curve.csv", index=False)

    curve = stitched.rename_axis("date").reset_index()
    curve.columns = ["date", "nav"]
    curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
    curve.to_csv(args.out / "equity_curve.csv", index=False)

    subslice = stitched.loc[pd.Timestamp(args.subslice_start):]
    chosen = pd.DataFrame(fold_rows)
    summary: dict[str, Any] = {
        "strategy": "hitpicks_walkforward",
        "mode": "portfolio-walkforward",
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
        "data_posture": "legacy-diagnostic" if args.legacy_pit_prices else "canonical",
        "start": str(stitched.index[0].date()),
        "end": str(stitched.index[-1].date()),
        "universe": f"pit_nifty500;turnover>={args.min_turnover_cr:g}cr/{args.turnover_window}d",
        "universe_note": "curated 264-name hitpicks list deliberately NOT applied; see module docstring",
        "price_source": coverage.get("price_path") or (
            f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24"
        ),
        "cost_model": args.cost_model,
        "cost_bps": args.cost_bps,
        "slippage_bps": args.slippage_bps,
        "capital": args.capital,
        "rebalance": args.rebalance,
        "n_trades": None,
        "win_rate_pct": None,
        "profit_factor": None,
        "exposure_avg": None,
        "n_folds": len(folds),
        "grid": args.grid,
        "select_by": args.select_by,
        "train_start": args.train_start,
        "first_test_start": args.first_test_start,
        "test_months": args.test_months,
        "glitch_filter": bool(args.glitch_filter or args.causal_glitch_filter),
        "glitch_filter_mode": "causal" if args.causal_glitch_filter else "off",
        "n_glitch_dropped": len(dropped),
        "n_glitch_quarantined": int(coverage.get("causal_glitch_events", 0)),
        "n_sectors_classified": len(classified),
        "sector_coverage": coverage_rows,
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"],
             "min_score": r["chosen_min_score"],
             "n_sectors_allowed": r["chosen_n_sectors_allowed"]}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                chosen[["chosen_min_score", "chosen_n_sectors_allowed"]]
                .drop_duplicates().shape[0]
            ),
            "min_score_values": sorted({int(v) for v in chosen["chosen_min_score"]}),
            "n_sectors_allowed_values": sorted(
                {int(v) for v in chosen["chosen_n_sectors_allowed"]}
            ),
        },
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_hit_rate_pct": round(
            float((chosen["oos_return_pct"] > 0.0).mean() * 100.0), 1
        ),
        **_round_metrics(stitched),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            **_round_metrics(subslice),
        },
        "full_period_reference": reference,
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows,
                    "coverage": coverage, "glitch_dropped": dropped,
                    "oos_execution": "continuous-live"}, indent=2)
    )
    chosen.to_csv(args.out / "folds.csv", index=False)

    metrics = performance_metrics(stitched)
    print(f"\nStitched OOS {stitched.index[0].date()} -> {stitched.index[-1].date()}: "
          f"CAGR {metrics['cagr_pct']:.2f}%  Sharpe {metrics['sharpe']:.2f}  "
          f"MaxDD {metrics['max_drawdown_pct']:.1f}%")
    if len(subslice) > 1:
        sub = performance_metrics(subslice)
        print(f"Sub-slice {subslice.index[0].date()} -> {subslice.index[-1].date()}: "
              f"CAGR {sub['cagr_pct']:.2f}%  Sharpe {sub['sharpe']:.2f}  "
              f"MaxDD {sub['max_drawdown_pct']:.1f}%")
    print(f"cache: {cache.misses} dates computed, {cache.hits} reused")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
