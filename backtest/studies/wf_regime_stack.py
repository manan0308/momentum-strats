#!/usr/bin/env python3
"""Honest walk-forward test of a REGIME-SWITCHING crash-hedge stack.

Equities momentum in normal markets, hard metals / long gilt / cash in crashes,
and an optional mean-reversion re-entry that buys back into equities at the
panic low. Same protocol as ``wf_ram15.py`` and ``wf_rotate3.py``: tune on
everything up to the fold, trade the next 12 months with the LOCKED winner, roll
forward, then execute the locked annual schedule as one uninterrupted
out-of-sample portfolio.

    python3 studies/wf_regime_stack.py --out outputs/wf_regime_stack

WHAT THIS IS
------------
One book with two sleeves and a switch between them.

EQUITY SLEEVE
    The Keep-Winners Rotation book from ``wf_rotate3`` at its walk-forward
    winner, ``keep_rank=40 / max_keep=5 / book=10``. Those three numbers are
    FROZEN here — they were already selected out-of-sample by that study (all
    ten folds picked them), and re-tuning them inside this script would be
    double-dipping on the same data. The score itself is imported unchanged, so
    the equity sleeve of this strategy and the ``wf_rotate3`` benchmark are the
    same portfolio, name for name.

REGIME SIGNAL (computed from data through ``t`` only)
    risk-OFF when NIFTY500 closes below its 200-session simple average AND
    breadth — the fraction of that day's eligible PIT members trading above
    their own 200-session average — is under ``breadth_off``.
    risk-ON again when NIFTY500 closes back above its 200DMA OR breadth
    recovers past ``breadth_on = breadth_off + 0.15``.
    The gap is hysteresis: without it the switch chatters across the 200DMA and
    pays a full-book round trip every time.

DEFENSIVE BOOK (held while risk-OFF)
    ``gold_w`` to GOLDBEES, the remaining ``1 - gold_w`` split equally across
    whichever of LTGILTBEES and SILVERBEES exist on that date, then the whole
    thing scaled down if needed so at least ``CASH_FLOOR`` sits in cash. A
    sleeve that does not exist yet contributes nothing and its weight falls to
    cash rather than being redistributed onto the survivors.

MEAN-REVERSION RE-ENTRY
    While risk-OFF, if NIFTY500's drawdown from its trailing 252-session peak is
    worse than ``-mr_dd`` AND its 14-session Wilder RSI is below 30, ``mr_frac``
    of the book goes straight back into the equity sleeve — buying the panic
    rather than waiting for the trend gate to confirm weeks later. Once armed it
    stays armed until the regime turns risk-ON in the normal way.

    ``mr_frac = 0.0`` is a legal grid point, and it switches the whole
    mean-reversion leg off. So the walk-forward is not asked to assume that
    buying panic works — it is asked whether buying panic gets selected.

CADENCE
    Weekly rebalance, because a regime can flip inside a month and a monthly
    grid would find out about Covid in April. The equity sleeve's NAMES still
    refresh monthly (first weekly rebalance of each new calendar month), exactly
    as in ``wf_rotate3``; the weekly checks move CAPITAL between sleeves, not
    stock picks.

HONESTY NOTES (read these before believing the number)
------------------------------------------------------
1. **Cash earns zero.** Every rupee parked in cash — and in the gold-only era
   that is 40-60% of the defensive book — compounds at 0%. A real money-market
   or liquid fund would have paid roughly 6%/yr over this period. This
   understates the strategy, and it understates it most in exactly the years the
   defensive book is used. Treat the reported CAGR as a floor.
2. **The defensive sleeves join late.** GOLDBEES has history from 2013,
   LTGILTBEES only from 2019-10-31, SILVERBEES only from 2022-02-07. Every
   risk-OFF episode before October 2019 — which includes all of 2015-16 and all
   of 2018 — is gold-and-cash only. The three-sleeve book the grid describes has
   in practice only ever traded from 2022 onward, so its diversification has
   about four years of evidence behind it, not twelve.
3. **Weekly rebalancing costs more than monthly.** Even when the target book is
   unchanged, the engine trades back to equal weight every week, so this curve
   pays drift turnover that the monthly ``wf_rotate3`` benchmark does not. That
   is a real cost of checking the regime weekly and it is charged here in full.
4. **The switch is one signal on one index.** Ten annual folds contain three
   genuine crashes. Anything this study concludes about crash behaviour rests on
   a sample of three.

DATA
----
Equities: identical to ``wf_ram15`` / ``wf_rotate3`` — canonical adjusted
prices with point-in-time official Nifty 500 membership, including delisted names.

Defensive ETFs: ``data/overlays/*.csv``, loaded into the same store and traded
as ordinary NSE symbols under the same Groww delivery cost model and the same
5 bps slippage. Their dates were verified to be a strict subset of the equity
trading calendar with no interior holes, so adding them leaves the session grid
of every other run in this repo bit-identical.

Regime inputs: ``data/indices/NIFTY500.csv`` (published index closes, available
in real time) and the eligible-member close panel.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path
import wf_family  # noqa: E402

from data_api import (  # noqa: E402
    DATA_DIR,
    EQUITIES_CSV_DIR,
    OhlcvStore,
    Universe,
    UniverseSpec,
    load_index,
    load_ohlcv_csv,
    load_pit_membership,
)
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
    yearly_returns,
)
from research_protocol import DEFAULT_PROTOCOL, validate_research_cli_args  # noqa: E402
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _continuous_fold_nav,
    _round_metrics,
    fold_edges,
    load_pit_price_store,
)
from wf_rotate3 import ScoreCache, _rsi  # noqa: E402

OVERLAY_DIR: Final[Path] = DATA_DIR / "overlays"
GOLD: Final[str] = "GOLDBEES"
DEFENSIVE_OTHERS: Final[tuple[str, ...]] = ("LTGILTBEES", "SILVERBEES")
DEFENSIVE_SYMBOLS: Final[tuple[str, ...]] = (GOLD, *DEFENSIVE_OTHERS)

# An ETF's first weeks print erratic prices on almost no volume; give each one a
# month of trading before the book is allowed to hold it.
MIN_ETF_SESSIONS: Final[int] = 20
CASH_FLOOR: Final[float] = 0.20
BREADTH_ON_GAP: Final[float] = 0.15
SMA_WINDOW: Final[int] = 200
SMA_MIN_PERIODS: Final[int] = 150
PEAK_WINDOW: Final[int] = 252
PEAK_MIN_PERIODS: Final[int] = 120
RSI_PERIOD: Final[int] = 14
RSI_PANIC: Final[float] = 30.0

# Frozen by wf_rotate3's walk-forward: all ten of its folds chose this book.
KEEP_RANK: Final[int] = 40
MAX_KEEP: Final[int] = 5
BOOK: Final[int] = 10

SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")
_EPS: Final[float] = 1e-12


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RegimeParams:
    """The four knobs of the overlay. The equity sleeve has none."""

    breadth_off: float
    gold_w: float
    mr_dd: float
    mr_frac: float

    def __post_init__(self) -> None:
        if not 0.0 < self.breadth_off < 1.0:
            raise ValueError("breadth_off must be in (0, 1)")
        if not 0.0 <= self.gold_w <= 1.0:
            raise ValueError("gold_w must be in [0, 1]")
        if self.mr_dd <= 0.0:
            raise ValueError("mr_dd must be > 0 (percent)")
        if not 0.0 <= self.mr_frac <= 1.0:
            raise ValueError("mr_frac must be in [0, 1]")

    @property
    def breadth_on(self) -> float:
        return self.breadth_off + BREADTH_ON_GAP

    @property
    def switch_key(self) -> tuple[float, float]:
        """The two knobs the regime state machine actually depends on."""
        return (self.breadth_off, self.mr_dd)

    @property
    def label(self) -> str:
        return (
            f"boff{self.breadth_off:g}_gold{self.gold_w:g}"
            f"_mrdd{self.mr_dd:g}_mrf{self.mr_frac:g}"
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "breadth_off": float(self.breadth_off),
            "breadth_on": float(self.breadth_on),
            "gold_w": float(self.gold_w),
            "mr_dd_pct": float(self.mr_dd),
            "mr_frac": float(self.mr_frac),
        }


AXES: Final[tuple[str, ...]] = ("breadth_off", "gold_w", "mr_dd", "mr_frac")


def parse_grid(text: str) -> list[RegimeParams]:
    """``'breadth_off=0.25,0.35;gold_w=0.4;...'`` -> the cartesian product."""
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
        RegimeParams(
            breadth_off=float(b), gold_w=float(g), mr_dd=float(d), mr_frac=float(f)
        )
        for b, g, d, f in itertools.product(
            axes["breadth_off"], axes["gold_w"], axes["mr_dd"], axes["mr_frac"]
        )
    ]
    if not combos:
        raise ValueError("empty --grid")
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# the regime switch
# --------------------------------------------------------------------------- #
class RegimeModel:
    """Daily risk-ON / risk-OFF / risk-OFF-with-panic-buy state, causally.

    Everything is precomputed once over the whole calendar rather than inside
    the weight function. Two reasons, and neither of them weakens the blind
    test:

    * The state on date ``d`` is a function of index closes and member closes up
      to and including ``d`` only, so precomputing it cannot import the future.
      The hysteresis latch depends on earlier states, which depend on earlier
      prices — still causal.
    * A scheduled parameter change can select the causally precomputed state for
      the new locked setting without resetting its hysteresis latch at the fold
      boundary. A live trader switching settings would have the same prior
      index and breadth history available.
    """

    def __init__(
        self,
        calendar: pd.DatetimeIndex,
        breadth: pd.Series,
        index_close: pd.Series,
    ) -> None:
        self._calendar = pd.DatetimeIndex(calendar)
        self._breadth = breadth.reindex(self._calendar)
        close = index_close.reindex(self._calendar).ffill()
        self._close = close
        sma = close.rolling(SMA_WINDOW, min_periods=SMA_MIN_PERIODS).mean()
        # A missing average (the warm-up) must not read as "below trend", so the
        # comparison is written to be False wherever either side is unknown.
        self._below = (close < sma).where(sma.notna(), False).fillna(False).astype(bool)
        peak = close.rolling(PEAK_WINDOW, min_periods=PEAK_MIN_PERIODS).max()
        self._drawdown = close / peak - 1.0
        self._rsi = _rsi(close.to_frame("idx"), RSI_PERIOD)["idx"]
        self._cache: dict[tuple[float, float], pd.DataFrame] = {}

    @property
    def breadth(self) -> pd.Series:
        return self._breadth

    def states(self, params: RegimeParams) -> pd.DataFrame:
        """``risk_off`` and ``panic`` flags per session for one switch setting."""
        key = params.switch_key
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        below = self._below.to_numpy(dtype=bool)
        breadth = self._breadth.to_numpy(dtype=float)
        drawdown = self._drawdown.to_numpy(dtype=float)
        rsi = self._rsi.to_numpy(dtype=float)
        off_level = params.breadth_off
        on_level = params.breadth_on
        dd_trigger = -params.mr_dd / 100.0

        risk_off = np.zeros(len(self._calendar), dtype=bool)
        panic = np.zeros(len(self._calendar), dtype=bool)
        state_off = False
        armed = False
        for i in range(len(self._calendar)):
            b = breadth[i]
            if state_off:
                # Unknown breadth cannot be used to declare a recovery, so the
                # index leg alone has to carry it.
                recovered = (not below[i]) or (np.isfinite(b) and b > on_level)
                if recovered:
                    state_off = False
                    armed = False
            else:
                if below[i] and np.isfinite(b) and b < off_level:
                    state_off = True
                    armed = False
            if state_off and not armed:
                if (
                    np.isfinite(drawdown[i])
                    and drawdown[i] < dd_trigger
                    and np.isfinite(rsi[i])
                    and rsi[i] < RSI_PANIC
                ):
                    armed = True
            risk_off[i] = state_off
            panic[i] = state_off and armed

        frame = pd.DataFrame(
            {"risk_off": risk_off, "panic": panic}, index=self._calendar
        )
        self._cache[key] = frame
        return frame

    def equity_fraction(self, params: RegimeParams) -> pd.Series:
        """Share of the book the equity sleeve gets, per session."""
        frame = self.states(params)
        fraction = pd.Series(1.0, index=frame.index)
        fraction[frame["risk_off"].to_numpy()] = 0.0
        fraction[frame["panic"].to_numpy()] = params.mr_frac
        return fraction


def member_breadth(close: pd.DataFrame, eligible: pd.DataFrame) -> pd.Series:
    """Fraction of that day's eligible members trading above their own 200DMA."""
    sma = close.rolling(SMA_WINDOW, min_periods=SMA_MIN_PERIODS).mean()
    above = (close > sma) & sma.notna()
    live = eligible.reindex(index=close.index, columns=close.columns).fillna(False)
    count = live.sum(axis=1)
    hits = (above & live).sum(axis=1)
    # No eligible names at all leaves breadth undefined; the state machine treats
    # NaN as "no information" rather than as zero breadth.
    return (hits / count.replace(0, np.nan)).astype(float)


def defensive_weights(
    date: pd.Timestamp, gold_w: float, available_from: dict[str, pd.Timestamp]
) -> dict[str, float]:
    """The defensive book's weights as a share of the WHOLE portfolio.

    Weights returned here sum to at most ``1 - CASH_FLOOR``; the caller scales
    them by whatever share of the book is defensive. A sleeve that has not
    started trading yet simply is not in the dict, and its intended weight
    becomes cash.
    """
    def live(symbol: str) -> bool:
        start = available_from.get(symbol)
        return start is not None and date >= start

    raw: dict[str, float] = {}
    if live(GOLD) and gold_w > 0.0:
        raw[GOLD] = gold_w
    others = [s for s in DEFENSIVE_OTHERS if live(s)]
    remainder = 1.0 - gold_w
    if others and remainder > 0.0:
        share = remainder / len(others)
        for symbol in others:
            raw[symbol] = share
    total = sum(raw.values())
    ceiling = 1.0 - CASH_FLOOR
    if total > ceiling:
        scale = ceiling / total
        raw = {s: w * scale for s, w in raw.items()}
    return raw


def etf_available_from(store: OhlcvStore) -> dict[str, pd.Timestamp]:
    """First date each defensive ETF has ``MIN_ETF_SESSIONS`` bars behind it."""
    out: dict[str, pd.Timestamp] = {}
    for symbol in DEFENSIVE_SYMBOLS:
        if symbol not in store:
            continue
        index = store.frame(symbol).index
        if len(index) < MIN_ETF_SESSIONS:
            continue
        out[symbol] = pd.Timestamp(index[MIN_ETF_SESSIONS - 1])
    return out


# --------------------------------------------------------------------------- #
# the book
# --------------------------------------------------------------------------- #
def _regime_stack_weight_fn(
    params_at: Callable[[pd.Timestamp], RegimeParams],
    cache: ScoreCache,
    regime: RegimeModel,
    available_from: dict[str, pd.Timestamp],
):
    """Weekly sleeve allocation over one stateful monthly rotation book.

    The rotation sleeve is modelled as a fund: its keep-winners book keeps
    rotating on its own monthly schedule whether or not capital is currently
    allocated to it. That is deliberate. It means a return to equities after a
    crash buys the names that rank well *then*, not the pre-crash leaders, and
    because the sleeve holds no capital while risk-OFF, its internal rotation is
    correctly charged nothing during that stretch.
    """
    held: list[str] = []
    last_refresh: pd.Period | None = None

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held, last_refresh
        date = view.as_of
        params = params_at(date)
        period = pd.Period(date, freq="M")
        if last_refresh is None or period != last_refresh:
            ranked = cache.ranked(view)
            if ranked.empty:
                held = []
            else:
                rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
                keepers = [h for h in held if rank_pos.get(h, 10**9) <= KEEP_RANK]
                keepers = sorted(keepers, key=lambda h: rank_pos[h])[:MAX_KEEP]
                fillers = [s for s in ranked.index if s not in keepers][: BOOK - len(keepers)]
                held = keepers + fillers
            last_refresh = period

        state = regime.states(params).loc[date]
        share = (
            float(params.mr_frac)
            if bool(state["panic"])
            else (0.0 if bool(state["risk_off"]) else 1.0)
        )
        weights: dict[str, float] = {}
        if share > 0.0 and held:
            for symbol in held:
                weights[symbol] = share / len(held)
        defensive_share = 1.0 - share
        if defensive_share > 0.0:
            for symbol, weight in defensive_weights(
                date, params.gold_w, available_from
            ).items():
                weights[symbol] = weights.get(symbol, 0.0) + weight * defensive_share
        if not weights:
            return pd.Series(dtype=float)
        series = pd.Series(weights, dtype=float)
        total = float(series.sum())
        if total > 1.0:  # float dust only; the arithmetic above cannot exceed 1
            series = series / total
        return series

    return weight_fn


def regime_stack_weight_fn(
    params: RegimeParams,
    cache: ScoreCache,
    regime: RegimeModel,
    available_from: dict[str, pd.Timestamp],
):
    """Fixed-parameter callback used by training and hindsight diagnostics."""
    return _regime_stack_weight_fn(
        lambda _date: params, cache, regime, available_from
    )


def scheduled_params(
    schedule: Sequence[wf_family.ScheduledParams], as_of: pd.Timestamp
) -> RegimeParams:
    """Return the single fold-locked overlay setting governing ``as_of``."""
    date = pd.Timestamp(as_of)
    matches = [
        item.params
        for item in schedule
        if item.active_start <= date <= item.active_end
    ]
    if len(matches) != 1:
        raise ValueError(
            f"expected one scheduled regime setting on {date.date()}, got {len(matches)}"
        )
    params = matches[0]
    if not isinstance(params, RegimeParams):
        raise TypeError(
            f"scheduled params must be RegimeParams, got {type(params).__name__}"
        )
    return params


def regime_stack_scheduled_weight_fn(
    schedule: Sequence[wf_family.ScheduledParams],
    cache: ScoreCache,
    regime: RegimeModel,
    available_from: dict[str, pd.Timestamp],
):
    """One callback whose parameters change without resetting sleeve state."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    return _regime_stack_weight_fn(
        lambda date: scheduled_params(schedule, date),
        cache,
        regime,
        available_from,
    )


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: RegimeParams,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
    cache: ScoreCache,
    regime: RegimeModel,
    available_from: dict[str, pd.Timestamp],
) -> pd.Series:
    """One regime-stack backtest over ``[start, end]``; returns the daily NAV."""
    cfg = PortfolioConfig(
        strategy=f"regime_stack_{params.label}",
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
        weight_fn=regime_stack_weight_fn(params, cache, regime, available_from),
        universe=universe,
        universe_label="pit_nifty500_wf+overlays",
        declared_external_assets=DEFENSIVE_SYMBOLS,
    )
    return pd.Series(result.nav)


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: Sequence[wf_family.ScheduledParams],
    settings: RunSettings,
    cache: ScoreCache,
    regime: RegimeModel,
    available_from: dict[str, pd.Timestamp],
) -> pd.Series:
    """Execute all locked OOS folds in one uninterrupted engine simulation."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = schedule[0].test_start
    schedule, decision_start = wf_family.seed_first_oos_decision(
        schedule, store.calendar()
    )
    cfg = PortfolioConfig(
        strategy="regime_stack_continuous_walkforward",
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
        decision_start,
        schedule[-1].test_end,
        weight_fn=regime_stack_scheduled_weight_fn(
            schedule, cache, regime, available_from
        ),
        universe=universe,
        universe_label="pit_nifty500_wf+overlays",
        declared_external_assets=DEFENSIVE_SYMBOLS,
    )
    published = pd.Series(result.nav).loc[oos_start:].copy()
    published.iloc[0] = 1.0
    return published


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


def _risk_off_months(flags: pd.Series) -> dict[str, int]:
    """Sessions spent risk-OFF, per calendar month, dropping the quiet months."""
    if flags.empty:
        return {}
    grouped = flags.groupby(flags.index.to_period("M")).sum()
    return {str(month): int(count) for month, count in grouped.items() if count > 0}


def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--grid",
        default="breadth_off=0.25,0.35;gold_w=0.4,0.6;mr_dd=20,30;mr_frac=0.0,0.5",
    )
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01",
                   help="prices loaded from here so 2014 signals have full lookbacks")
    p.add_argument("--legacy-pit-prices", action="store_true")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="weekly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--index", default="NIFTY500", help="regime index")
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    combos = parse_grid(args.grid)
    membership = load_pit_membership()
    symbols = membership.symbols
    source_label = "legacy PIT CSVs" if args.legacy_pit_prices else "canonical adjusted tape"
    print(f"loading {len(symbols)} official-membership aliases from {source_label} "
          f"({args.warmup_start} -> {args.end})")
    equity_store, coverage = load_pit_price_store(
        symbols, args.warmup_start, args.end,
        legacy_pit_prices=args.legacy_pit_prices,
    )
    print(f"  equity store: {len(equity_store)} symbols  {coverage}")

    equity_calendar = equity_store.calendar()
    overlays = load_ohlcv_csv(
        list(DEFENSIVE_SYMBOLS), args.warmup_start, args.end, directory=OVERLAY_DIR
    )
    frames = {s: equity_store.frame(s) for s in equity_store.symbols}
    for symbol in overlays.symbols:
        frame = overlays.frame(symbol)
        stray = frame.index.difference(equity_calendar)
        if len(stray):
            # Silently keeping these would move the session grid and quietly
            # shift every positional lookback in the rotation score.
            raise ValueError(
                f"{symbol} has {len(stray)} bars off the equity trading calendar "
                f"(first {stray[0].date()}); refusing to distort the session grid"
            )
        frames[symbol] = frame
    store = OhlcvStore(frames, normalize=False, session_index=equity_calendar)
    if not store.calendar().equals(equity_calendar):
        raise ValueError("adding the defensive ETFs changed the trading calendar")
    available_from = etf_available_from(store)
    print("  defensive sleeves tradable from: "
          + ", ".join(f"{s} {d.date()}" for s, d in sorted(available_from.items())))

    universe = Universe(
        store,
        UniverseSpec(
            pit_nifty500=True,
            min_turnover_cr=args.min_turnover_cr,
            turnover_window=args.turnover_window,
            min_history_days=260,
        ),
        membership=membership,
    )
    sessions = store.sessions(args.train_start, args.end)
    eligible = universe.eligible_panel
    names_per_day = eligible.loc[sessions].sum(axis=1)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)}), "
          f"eligible names/day: min {int(names_per_day.min())} "
          f"median {int(names_per_day.median())} max {int(names_per_day.max())}")

    close_panel = store.panel("close").reindex(equity_calendar)
    breadth = member_breadth(close_panel.drop(columns=list(overlays.symbols)),
                             eligible.drop(columns=list(overlays.symbols)))
    index_close = load_index(args.index)["close"]
    regime = RegimeModel(equity_calendar, breadth, index_close)
    in_window = breadth.reindex(sessions)
    print(f"  breadth over the test span: min {in_window.min():.2f} "
          f"median {in_window.median():.2f} max {in_window.max():.2f}")

    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    settings = RunSettings(
        rebalance=args.rebalance,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
    )
    cache = ScoreCache()
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests, "
          f"{args.rebalance} rebalance, equity names monthly)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[wf_family.ScheduledParams] = []
    oos_risk_off: list[pd.Series] = []
    oos_panic: list[pd.Series] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, RegimeParams]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings, cache,
                            regime, available_from)
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        # Ties break toward the LESS interventionist setting: a higher risk-OFF
        # threshold trades more often, and mean reversion adds a leg. If two
        # settings are indistinguishable in training, prefer the simpler one.
        best_value, best = max(
            scored, key=lambda item: (item[0], -item[1].breadth_off, -item[1].mr_frac)
        )
        spread = [v for v, _ in scored if v > -1e8]
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen_breadth_off": best.breadth_off,
            "chosen_breadth_on": round(best.breadth_on, 4),
            "chosen_gold_w": best.gold_w,
            "chosen_mr_dd_pct": best.mr_dd,
            "chosen_mr_frac": best.mr_frac,
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append(wf_family.ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f})")

    stitched = run_schedule(
        store, universe, schedule, settings, cache, regime, available_from
    ).dropna().sort_index()
    expected_sessions = sessions[
        (sessions >= schedule[0].test_start)
        & (sessions <= schedule[-1].test_end)
    ]
    if not stitched.index.equals(expected_sessions):
        missing = expected_sessions.difference(stitched.index)
        extra = stitched.index.difference(expected_sessions)
        raise ValueError(
            "continuous OOS run does not cover the exact session grid "
            f"(missing={len(missing)}, extra={len(extra)})"
        )
    for row, item in zip(fold_rows, schedule):
        fold_nav = _continuous_fold_nav(stitched, item.test_start, item.test_end)
        oos_return = float(fold_nav.iloc[-1] / fold_nav.iloc[0] - 1.0)
        fold_sessions = stitched.index[
            (stitched.index >= item.test_start) & (stitched.index <= item.test_end)
        ]
        states = regime.states(item.params).loc[fold_sessions]
        oos_risk_off.append(states["risk_off"])
        oos_panic.append(states["panic"])
        row.update({
            "oos_return_pct": round(oos_return * 100.0, 2),
            "oos_max_drawdown_pct": round(_metric(fold_nav, "max_drawdown_pct"), 2),
            "oos_sessions": int(len(fold_sessions)),
            "oos_risk_off_sessions": int(states["risk_off"].sum()),
            "oos_panic_sessions": int(states["panic"].sum()),
        })
        print(
            f"  fold {row['fold']}/{len(folds)} OOS {oos_return * 100:+.1f}%  "
            f"risk-OFF {int(states['risk_off'].sum())}/{len(states)} sessions"
        )
    args.out.mkdir(parents=True, exist_ok=True)

    risk_off_flags = pd.concat(oos_risk_off)
    risk_off_flags = risk_off_flags[~risk_off_flags.index.duplicated(keep="first")].sort_index()
    panic_flags = pd.concat(oos_panic)
    panic_flags = panic_flags[~panic_flags.index.duplicated(keep="first")].sort_index()
    pd.DataFrame(
        {
            "date": [str(pd.Timestamp(ts).date()) for ts in risk_off_flags.index],
            "risk_off": risk_off_flags.astype(int).to_numpy(),
            "panic_reentry": panic_flags.reindex(risk_off_flags.index).astype(int).to_numpy(),
            "breadth": regime.breadth.reindex(risk_off_flags.index).round(4).to_numpy(),
        }
    ).to_csv(args.out / "regime_series.csv", index=False)

    reference: dict[str, Any] | None = None
    if args.full_reference:
        print("hindsight reference: best single parameter set over the whole span")
        best_full: tuple[float, RegimeParams, pd.Series] | None = None
        for params in combos:
            nav = run_combo(store, universe, params, sessions[0], sessions[-1],
                            settings, cache, regime, available_from)
            value = _metric(nav, args.select_by)
            value = value if np.isfinite(value) else -1e9
            if best_full is None or value > best_full[0]:
                best_full = (value, params, nav)
        assert best_full is not None
        _, params_full, nav_full = best_full
        reference = {
            "note": "in-sample: parameters picked with full knowledge of the whole period",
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

    yearly = yearly_returns(stitched).round(2)
    yearly.to_csv(args.out / "yearly_returns.csv", index=False)

    subslice = stitched.loc[pd.Timestamp(args.subslice_start):]
    chosen = pd.DataFrame(fold_rows)
    summary: dict[str, Any] = {
        "strategy": "regime_stack_walkforward",
        "mode": "portfolio-walkforward",
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
        "start": str(stitched.index[0].date()),
        "end": str(stitched.index[-1].date()),
        "universe": f"pit_nifty500;turnover>={args.min_turnover_cr:g}cr/{args.turnover_window}d"
                    f"+overlays({','.join(DEFENSIVE_SYMBOLS)})",
        "price_source": (coverage.get("price_path") or
                         f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24")
                        + f"; defensive sleeves from {OVERLAY_DIR}",
        "data_posture": "legacy-diagnostic" if args.legacy_pit_prices else "canonical",
        "regime_index": args.index,
        "cost_model": args.cost_model,
        "cost_bps": args.cost_bps,
        "slippage_bps": args.slippage_bps,
        "capital": args.capital,
        "rebalance": args.rebalance,
        "equity_sleeve": {
            "note": "frozen at wf_rotate3's walk-forward winner; not retuned here",
            "keep_rank": KEEP_RANK, "max_keep": MAX_KEEP, "book": BOOK,
            "name_refresh": "monthly",
        },
        "cash_yield_pct": 0.0,
        "cash_floor": CASH_FLOOR,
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
        "defensive_available_from": {s: str(d.date()) for s, d in sorted(available_from.items())},
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"],
             "breadth_off": r["chosen_breadth_off"], "gold_w": r["chosen_gold_w"],
             "mr_dd_pct": r["chosen_mr_dd_pct"], "mr_frac": r["chosen_mr_frac"]}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                chosen[["chosen_breadth_off", "chosen_gold_w",
                        "chosen_mr_dd_pct", "chosen_mr_frac"]].drop_duplicates().shape[0]
            ),
            "breadth_off_values": sorted({float(v) for v in chosen["chosen_breadth_off"]}),
            "gold_w_values": sorted({float(v) for v in chosen["chosen_gold_w"]}),
            "mr_dd_values": sorted({float(v) for v in chosen["chosen_mr_dd_pct"]}),
            "mr_frac_values": sorted({float(v) for v in chosen["chosen_mr_frac"]}),
            "folds_choosing_mean_reversion": int((chosen["chosen_mr_frac"] > 0.0).sum()),
        },
        "regime": {
            "oos_sessions": int(len(risk_off_flags)),
            "risk_off_sessions": int(risk_off_flags.sum()),
            "risk_off_pct": round(float(risk_off_flags.mean() * 100.0), 2),
            "panic_reentry_sessions": int(panic_flags.sum()),
            "risk_off_sessions_by_month": _risk_off_months(risk_off_flags),
            "panic_sessions_by_month": _risk_off_months(panic_flags),
        },
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_hit_rate_pct": round(
            float((chosen["oos_return_pct"] > 0.0).mean() * 100.0), 1
        ),
        "yearly_returns_pct": {
            int(row.year): float(row.net_return_pct) for row in yearly.itertuples()
        },
        **_round_metrics(stitched),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            **_round_metrics(subslice),
        },
        "full_period_reference": reference,
        "honesty_notes": [
            "Cash earns 0%. A liquid/money-market fund would have paid roughly "
            "6%/yr, and the defensive book holds 20-60% cash by construction, so "
            "the reported return is a floor rather than an estimate.",
            "LTGILTBEES has no history before 2019-10-31 and SILVERBEES none "
            "before 2022-02-07, so every pre-2020 risk-OFF episode is gold and "
            "cash only.",
            "Weekly rebalancing pays drift turnover the monthly wf_rotate3 "
            "benchmark does not; that cost is charged here in full.",
            "Ten annual folds contain three real crashes. Conclusions about "
            "crash behaviour rest on a sample of three.",
        ],
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({
            "argv": sys.argv[1:],
            "folds": fold_rows,
            "coverage": coverage,
            "oos_execution": "continuous-live",
        }, indent=2)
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
    print(f"risk-OFF on {int(risk_off_flags.sum())}/{len(risk_off_flags)} OOS sessions "
          f"({risk_off_flags.mean() * 100:.1f}%), panic re-entry armed on "
          f"{int(panic_flags.sum())}")
    print("yearly: " + "  ".join(
        f"{int(r.year)} {r.net_return_pct:+.1f}%" for r in yearly.itertuples()
    ))
    print(f"cache: {cache.misses} dates computed, {cache.hits} reused")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
