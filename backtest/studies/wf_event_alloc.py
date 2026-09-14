#!/usr/bin/env python3
"""Does the allocation rule, not the signal, sink FABLE's event sleeves?

    python3 studies/wf_event_alloc.py --sleeve breakout --out outputs/wf_event_alloc_breakout

`FABLE_SWING_SLEEVES_REPORT.md` ends on a structural claim it could not test:

    five of six sleeves carry a positive-expectancy signal population and four
    of six lose money as books ... the allocation rule - rank by 126-day
    momentum, take the top ten - needs its own test, because on this evidence it
    is subtracting more than the signals add.

This module runs that test. It freezes the *signal* and walk-forwards the
*allocation rule* instead, on the two sleeves with the cleanest verdicts in that
report: `breakout` (signal profit factor 1.23, second best of the six, and a
-1.57% book) and `stage2` (PF 1.56, +6.47% book, the only survivor).

WHAT IS FROZEN AND WHAT IS SEARCHED
-----------------------------------
Frozen: the sleeve's signal thresholds and its profit target, pinned at the set
that ``wf_fable_swings``' own walk-forward chose in the majority of its ten blind
folds (:data:`FROZEN_SIGNAL`). breakout's set was chosen in 8 folds of 10 and
stage2's in 10 of 10, so the frozen sleeve is very nearly the published one - see
the reconciliation note below for the part of the gap that is not.

Searched: the three axes that decide *which* of the day's setups actually get
money, holding the setups themselves fixed.

    slots     10 / 20 / 40      how many positions the book can hold at once
    ranking   momentum126       the status quo: sort the day's candidates by
                                126-day momentum, best first
              signal_score      sort by the sleeve's own setup-quality variable
              fifo              no ranking at all: take them in arrival order
    sizing    equal             1/slots of NAV per position
              risk              sw.py's own ATR sizing, risk_pct of equity over
                                the distance to the stop, capped at pos_cap

3 x 3 x 2 = 18 cells. The signal list is built once and every cell replays it, so
the whole surface costs about what one sleeve of the original study cost.

``fifo`` is the instrument that matters. It is a no-skill allocation rule: within
a signal date the engine takes candidates in the order the scanner emits them,
which is the price panel's column order, and across dates an earlier signal
ranks ahead of a later one. Symbol spelling is arbitrary with respect to return,
so if momentum-ranking is genuinely adverse then ``fifo`` beats
``momentum126`` at the same slots and sizing. Because alphabetical order is one
particular arbitrary draw rather than the average of all of them, the surface
also carries ``random`` control cells - the same no-skill rule with a seeded
shuffle, run over several seeds - so the fifo column can be read against the
spread of draws instead of taken on faith.

``signal_score`` is NOT from sw.py. sw.py has no scoring function: its setups are
boolean and ``run_swing`` ranks surplus signals by ``mom126``, which is exactly
the status quo this study is trying to unseat. So the setup-quality score is
constructed here, from the sleeve's own defining variable - the one whose
threshold the setup already tests:

    breakout   volume / vol20    how far the breakout's volume surge exceeds the
                                 confirmation the setup demands
    stage2     rs                the sleeve's own relative strength, its return
                                 over rs_lookback minus the equal-weight
                                 universe's, whose sign is one of its conditions

Ranking by "more of what the filter already asks for" is the natural
setup-quality axis, but it is this module's construction and is labelled as such
everywhere it appears.

HOW THE SURFACE IS MEASURED
---------------------------
Each of the 18 fixed cells is run once across the complete blind window. Cash
and positions cross annual boundaries exactly as they would live. Historical
published rows that restarted each fold remain explicitly labelled legacy
diagnostics; they are not treated as reproduction targets.

On top of the surface the module runs the house protocol: an expanding train
window from 2014 and the allocation cell locked by train Sharpe before each
12-month blind window opens.  The selected rules are then dispatched by signal
date inside one uninterrupted EVENT replay.  Cash and open positions survive
fold boundaries, and a position retains the entry, exit and sizing rules it was
opened under.  That continuous row - and only that row - is the honest answer to
"would choosing an allocation rule have helped", because the surface's best
cell is chosen with knowledge of the window it trades.

SELECTION, NOT LUCK: THE DIAGNOSTIC THAT ISOLATES THE RANKING
-------------------------------------------------------------
Every cell replays the same candidate population, so the difference between a
cell's *taken* trades and that population is pure selection. The surface reports
both, costed at the same nominal order size so the comparison is not confounded
by order value:

    taken_pf   profit factor of the plans this cell actually funded
    pop_pf     profit factor of every plan the sleeve generated

``taken_pf < pop_pf`` means the allocation rule chose a losing subset of a
winning population. That is the report's accusation stated as a number, and
comparing it across the three ranking rules at fixed slots and sizing is what
tells you whether momentum-ranking specifically is the culprit.

WHY THE ENGINE'S PRIVATE PLAN BUILDERS ARE IMPORTED
---------------------------------------------------
An allocation rule changes nothing about *whether* a signal becomes a tradeable
plan or *where* that plan exits - only about which plans get funded.
``run_event_backtest`` rebuilds every plan on every call, so running 18 cells
through it would resolve the same 32,000 breakout plans 18 times over. This
module therefore builds the plans once per window with the engine's own
``_plan_entry`` / ``_resolve_exit`` and feeds them to the engine's own
``_simulate_slot_portfolio``, which is where slots, ranking and sizing live.
Nothing is reimplemented; the private names are imported rather than copied.

That is a load-bearing assumption, so it is checked rather than asserted:
:func:`verify_against_engine` runs the baseline cell through this module and
through ``run_event_backtest`` on the first blind window and refuses to continue
unless the two NAVs agree to 1e-12. The check runs on every invocation.

RECONCILING WITH THE PUBLISHED ROWS
-----------------------------------
The baseline cell here - 10 slots, momentum126, risk sizing - is the published
configuration, but its number will not land exactly on the published one for
breakout, because the published curve let each fold re-choose the signal
thresholds and two of the ten folds chose a different set. stage2 chose the same
set in all ten folds, so its baseline cell should reproduce +6.47% to the
rounding. ``summary.json`` records both numbers under ``reconciliation`` and the
run prints the gap.
"""
from __future__ import annotations

import argparse
import itertools
import json
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

import wf_family  # noqa: E402
from data_api import OhlcvStore, Universe  # noqa: E402
from engine import (  # noqa: E402
    BacktestResult,
    EventConfig,
    EventConfigPeriod,
    _cost_adjusted_returns,
    _event_trade_frame,
    _plan_entry,
    _resolve_exit,
    _simulate_slot_portfolio,
    build_cost_model,
    normalize_signals,
    performance_metrics,
    run_event_backtest,
)
from wf_family import Context, build_context, walk_forward  # noqa: E402
from wf_fable_swings import (  # noqa: E402
    EXIT_POLICY,
    MAX_STOP_PCT,
    SLEEVE_AXES,
    SwingPanels,
    SwingWfParams,
    _ew_window_return,
    build_signals,
    signal_quality,
)
from wf_ram15 import _continuous_fold_nav  # noqa: E402

SLEEVES: Final[tuple[str, ...]] = ("breakout", "stage2")
AXES: Final[tuple[str, str, str]] = ("slots", "ranking", "sizing")
RANKINGS: Final[tuple[str, ...]] = ("momentum126", "signal_score", "fifo")
SIZINGS: Final[tuple[str, ...]] = ("equal", "risk")
DEFAULT_GRID: Final[str] = (
    "slots=10,20,40;ranking=momentum126,signal_score,fifo;sizing=equal,risk"
)
BASELINE: Final[tuple[int, str, str]] = (10, "momentum126", "risk")

# The signal thresholds and profit target wf_fable_swings' walk-forward chose in
# the majority of its ten blind folds. This study holds them fixed and searches
# the allocation rule instead.
FROZEN_SIGNAL: Final[dict[str, dict[str, Any]]] = {
    "breakout": {
        "axis_a": 40.0, "axis_b": 1.5, "target_r": 3.0,
        "folds_chosen": "8 of 10",
        "published": {"cagr_pct": -1.5741, "sharpe": 0.0361, "max_drawdown_pct": -54.1154},
    },
    "stage2": {
        "axis_a": 63.0, "axis_b": 1.3, "target_r": 2.0,
        "folds_chosen": "10 of 10",
        "published": {"cagr_pct": 6.4707, "sharpe": 0.6978, "max_drawdown_pct": -22.6958},
    },
}

# Constructed by this module, not lifted from sw.py - see the module docstring.
QualityFn = Callable[[SwingPanels, SwingWfParams], pd.DataFrame]
SETUP_QUALITY: Final[dict[str, QualityFn]] = {
    "breakout": lambda p, q: p.volume / p.vol20,
    "stage2": lambda p, q: p.close.pct_change(int(q.axis_a), fill_method=None).sub(
        _ew_window_return(p, int(q.axis_a)), axis=0
    ),
}
SETUP_QUALITY_NOTE: Final[dict[str, str]] = {
    "breakout": "volume / vol20 on the breakout bar: the sleeve's own volume "
                "confirmation, ranked by how far it exceeds the threshold",
    "stage2": "rs = own return over rs_lookback minus the equal-weight universe's, "
              "the sleeve's own relative-strength condition, ranked by margin",
}


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class AllocParams:
    """One allocation rule: how many slots, ranked how, sized how."""

    slots: int
    ranking: str
    sizing: str

    def __post_init__(self) -> None:
        if self.slots < 1:
            raise ValueError("slots must be >= 1")
        if self.sizing not in SIZINGS:
            raise ValueError(f"sizing must be one of {SIZINGS}")
        if not (self.ranking in RANKINGS or self.ranking.startswith("random")):
            raise ValueError(f"unknown ranking {self.ranking!r}")

    @property
    def label(self) -> str:
        return f"s{self.slots}_{self.ranking}_{self.sizing}"

    @property
    def score_column(self) -> str:
        return f"rank_{self.ranking}"

    def as_dict(self) -> dict[str, Any]:
        return {"slots": int(self.slots), "ranking": self.ranking, "sizing": self.sizing}


def parse_grid(text: str) -> list[AllocParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [
        AllocParams(slots=int(s), ranking=r, sizing=z)
        for s, r, z in itertools.product(axes["slots"], axes["ranking"], axes["sizing"])
    ]


# --------------------------------------------------------------------------- #
# signals: built once, carrying every ranking variable as its own column
# --------------------------------------------------------------------------- #
def build_ranked_signals(
    panels: SwingPanels, universe: Universe, sleeve: str, seeds: list[int]
) -> pd.DataFrame:
    """``build_signals`` verbatim, plus one column per ranking rule.

    ``score`` itself is left as ``wf_fable_swings`` set it - 126-day momentum -
    and each cell overwrites it from the ``rank_*`` column its rule names, so the
    baseline cell is bit-for-bit the published configuration.
    """
    frozen = FROZEN_SIGNAL[sleeve]
    params = SwingWfParams(
        sleeve=sleeve, axis_a=frozen["axis_a"], axis_b=frozen["axis_b"],
        target_r=frozen["target_r"],
    )
    frame = build_signals(panels, params)
    if frame.empty:
        raise ValueError(f"{sleeve}: the frozen parameter set produced no signals")
    frame = universe.filter_signals(frame)

    # Arrival order is the scanner's emission order: by date, then by symbol as
    # the panel stores it. Sorting explicitly makes that a property of this
    # frame rather than of numpy's nonzero traversal.
    frame = frame.sort_values(["signal_date", "symbol"], kind="mergesort").reset_index(drop=True)

    quality = SETUP_QUALITY[sleeve](panels, params)
    row_pos = panels.close.index.get_indexer(pd.DatetimeIndex(frame["signal_date"]))
    col_pos = panels.close.columns.get_indexer(frame["symbol"].astype(str))
    if (row_pos < 0).any() or (col_pos < 0).any():
        raise ValueError("a signal row does not map back onto the price panel")
    raw_quality = quality.to_numpy()[row_pos, col_pos]
    if not np.isfinite(raw_quality).all():
        raise ValueError(
            f"{sleeve}: setup-quality score is not finite on "
            f"{int((~np.isfinite(raw_quality)).sum())} signal rows"
        )

    frame["rank_momentum126"] = frame["score"].to_numpy(dtype=float)
    frame["rank_signal_score"] = raw_quality
    # Earlier arrival ranks ahead; the engine sorts each entry bucket by -score.
    frame["rank_fifo"] = -np.arange(len(frame), dtype=float)
    for seed in seeds:
        frame[f"rank_random{seed}"] = np.random.default_rng(seed).random(len(frame))
    return frame


def score_maps(frame: pd.DataFrame, columns: list[str]) -> dict[str, dict[tuple[str, Any], float]]:
    """``(symbol, signal_date) -> score`` per ranking rule.

    Plans are cached across cells, so the ranking cannot travel with them; it is
    re-attached at simulation time through these maps.
    """
    keys = list(
        zip(frame["symbol"].astype(str), pd.to_datetime(frame["signal_date"]).dt.normalize())
    )
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate (symbol, signal_date) in the signal frame")
    return {c: dict(zip(keys, frame[c].to_numpy(dtype=float))) for c in columns}


# --------------------------------------------------------------------------- #
# engine plumbing: plans once per window, one slot simulation per cell
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class WindowPlans:
    """Everything ``_simulate_slot_portfolio`` needs, for one window."""

    sessions: pd.DatetimeIndex
    plans: list[dict[str, object]]
    close: pd.DataFrame


PLAN_FIELDS: Final[tuple[str, ...]] = (
    "entry_valid_days", "max_hold_days", "target_r", "max_stop_pct", "no_chase_pct",
    "slippage_bps", "close_below_sma_window", "close_below_sma_min_periods",
)


def build_window_plans(
    store: OhlcvStore, signals: pd.DataFrame, cfg: EventConfig,
    start: pd.Timestamp, end: pd.Timestamp, universe: Universe,
) -> WindowPlans:
    """``run_event_backtest``'s plan-building half, lifted out so cells can share it.

    Every line here mirrors that function; the only change is that the result is
    returned instead of being consumed immediately. The allocation axes
    (``slots``, ``sizing``, and the ``score`` column the ranking sets) appear
    nowhere in it, which is why one build serves every cell.
    """
    sessions = store.sessions(start, end)
    if len(sessions) < 2:
        raise ValueError("event backtest needs at least two sessions in the window")
    window_start, window_end = sessions[0], sessions[-1]
    sig = normalize_signals(signals)
    sig = sig[(sig["signal_date"] >= window_start) & (sig["signal_date"] <= window_end)]
    sig = universe.filter_signals(sig).reset_index(drop=True)

    truncated = store.truncate(window_end)
    plans: list[dict[str, object]] = []
    for _, row in sig.iterrows():
        symbol = str(row["symbol"])
        if symbol not in truncated:
            continue
        frame = truncated.frame(symbol)
        # Entry validity is measured on the shared market-session grid, not on
        # however many rows this symbol happened to print.  Passing ``sessions``
        # keeps the cached-plan study bit-for-bit aligned with run_event_backtest
        # for suspended/missing-bar names as well as the contiguous happy path.
        plan = _plan_entry(frame, row, cfg, sessions)
        if plan is None:
            continue
        # The same grid prevents a symbol's own final quote from being mistaken
        # for the global period end and carries the engine's explicit stale-price
        # policy into every allocation cell.
        plans.append(_resolve_exit(frame, plan, cfg, sessions))
    close = truncated.panel("close").reindex(sessions).ffill()
    return WindowPlans(sessions=sessions, plans=plans, close=close)


@dataclass
class CellResult:
    """One allocation cell over one window."""

    nav: pd.Series
    nav_gross: pd.Series
    n_plans: int
    n_taken: int
    avg_open_positions: float
    taken_keys: set[tuple[str, pd.Timestamp]]


def simulate_cell(
    window: WindowPlans, cfg: EventConfig, scores: dict[tuple[str, Any], float]
) -> CellResult:
    """Fund the window's plans under one allocation rule."""
    model = build_cost_model(cfg.cost_model, cfg.cost_bps)
    scored = [
        {**p, "score": scores[(str(p["symbol"]), pd.Timestamp(p["signal_date"]))]}
        for p in window.plans
    ]
    books = _simulate_slot_portfolio(scored, window.sessions, window.close, cfg, model)
    open_days = sum(int(t["hold_sessions"]) for t in books.taken)
    return CellResult(
        nav=books.nav,
        nav_gross=books.nav_gross,
        n_plans=len(scored),
        n_taken=len(books.taken),
        avg_open_positions=open_days / max(len(window.sessions), 1),
        taken_keys={
            (str(t["symbol"]), pd.Timestamp(t["signal_date"])) for t in books.taken
        },
    )


def make_cfg(
    params: AllocParams, sleeve: str, settings: Any, target_r: float
) -> EventConfig:
    policy = EXIT_POLICY[sleeve]
    equal = params.sizing == "equal"
    return EventConfig(
        strategy=f"{sleeve}_{params.label}",
        max_hold_days=policy.max_hold_days,
        target_r=None if sleeve == "stage2" else target_r,
        max_stop_pct=MAX_STOP_PCT,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
        slots=params.slots,
        sizing="equal" if equal else "risk",
        risk_per_trade_pct=policy.risk_pct,
        # Equal sizing wants the cap to be 1/slots, which the engine supplies
        # when max_weight is left at zero. Risk sizing keeps sw.py's own cap.
        max_weight=0.0 if equal else policy.pos_cap,
        close_below_sma_window=policy.close_below_sma_window,
        close_below_sma_min_periods=policy.close_below_sma_min_periods,
    )


class AllocRunner:
    """``run(params, start, end) -> nav``, sharing one plan build across cells.

    ``walk_forward`` asks for every combo on the same train window before moving
    on, so a one-window plan cache collapses every allocation cell into one plan
    build. The fixed surface likewise shares one complete continuous OOS build.
    """

    def __init__(
        self, store: OhlcvStore, universe: Universe, settings: Any, sleeve: str,
        signals: pd.DataFrame, maps: dict[str, dict[tuple[str, Any], float]],
        target_r: float,
    ) -> None:
        self._store = store
        self._universe = universe
        self._settings = settings
        self._sleeve = sleeve
        self._signals = signals
        self._maps = maps
        self._target_r = target_r
        self._plan_cfg = make_cfg(AllocParams(*BASELINE), sleeve, settings, target_r)
        self._window_key: tuple[pd.Timestamp, pd.Timestamp] | None = None
        self._window: WindowPlans | None = None
        self.nav_cache: dict[tuple[str, pd.Timestamp, pd.Timestamp], pd.Series] = {}
        self.continuous_result: BacktestResult | None = None
        self.builds = 0

    def window(self, start: pd.Timestamp, end: pd.Timestamp) -> WindowPlans:
        key = (pd.Timestamp(start), pd.Timestamp(end))
        if self._window_key != key or self._window is None:
            self.builds += 1
            self._window = build_window_plans(
                self._store, self._signals, self._plan_cfg, key[0], key[1], self._universe
            )
            self._window_key = key
        return self._window

    def cell(
        self, params: AllocParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> CellResult:
        cfg = make_cfg(params, self._sleeve, self._settings, self._target_r)
        for field in PLAN_FIELDS:
            if getattr(cfg, field) != getattr(self._plan_cfg, field):
                raise ValueError(
                    f"{params.label} changes {field}, which decides the plan set; "
                    "the shared plan cache would be invalid"
                )
        return simulate_cell(self.window(start, end), cfg, self._maps[params.score_column])

    def __call__(
        self, params: AllocParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        key = (params.label, pd.Timestamp(start), pd.Timestamp(end))
        cached = self.nav_cache.get(key)
        if cached is not None:
            return cached
        nav = self.cell(params, start, end).nav
        self.nav_cache[key] = nav
        return nav

    def run_schedule(
        self,
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Replay all selected allocation periods as one live EVENT book.

        Allocation parameters are effective on ``signal_date``. A signal from
        the final session of one fold can therefore enter in the next fold and
        retains the earlier fold's slots, ranking and sizing rules. The engine
        owns the single cash/position ledger for the complete OOS span.
        """
        if not schedule:
            raise ValueError("empty event-allocation schedule")

        pieces: list[pd.DataFrame] = []
        periods: list[EventConfigPeriod] = []
        for item in schedule:
            params = item.params
            if not isinstance(params, AllocParams):
                raise TypeError(
                    "event-allocation schedule contains an unexpected parameter type"
                )
            signal_dates = pd.to_datetime(
                self._signals["signal_date"], errors="coerce"
            ).dt.normalize()
            piece = self._signals.loc[
                (signal_dates >= item.active_start) & (signal_dates <= item.active_end)
            ].copy()
            score_map = self._maps[params.score_column]
            piece["score"] = [
                score_map[(str(symbol), pd.Timestamp(date).normalize())]
                for symbol, date in zip(piece["symbol"], piece["signal_date"])
            ]
            pieces.append(piece)
            periods.append(
                EventConfigPeriod(
                    item.active_start,
                    item.active_end,
                    make_cfg(params, self._sleeve, self._settings, self._target_r),
                )
            )

        signals = pd.concat(pieces, ignore_index=True)
        cfg = replace(
            periods[0].config,
            strategy=f"event_alloc_{self._sleeve}_continuous_walkforward",
        )
        self.continuous_result = run_event_backtest(
            self._store,
            signals,
            cfg,
            start,
            end,
            self._universe,
            getattr(self._universe, "label", ""),
            config_schedule=periods,
        )
        return pd.Series(self.continuous_result.nav)


# --------------------------------------------------------------------------- #
# verification
# --------------------------------------------------------------------------- #
def verify_against_engine(
    runner: AllocRunner, store: OhlcvStore, universe: Universe, signals: pd.DataFrame,
    sleeve: str, settings: Any, target_r: float,
    start: pd.Timestamp, end: pd.Timestamp,
) -> float:
    """Refuse to run unless the shared-plan path equals ``run_event_backtest``."""
    params = AllocParams(*BASELINE)
    cfg = make_cfg(params, sleeve, settings, target_r)
    mine = runner(params, start, end)
    theirs = run_event_backtest(
        store, signals, cfg, start, end, universe, getattr(universe, "label", "")
    )
    diff = float((mine - pd.Series(theirs.nav)).abs().max())
    if not np.isfinite(diff) or diff > 1e-12:
        raise ValueError(
            f"shared-plan path disagrees with run_event_backtest by {diff:.3e} "
            f"on {pd.Timestamp(start).date()}..{pd.Timestamp(end).date()}"
        )
    return diff


# --------------------------------------------------------------------------- #
# the surface
# --------------------------------------------------------------------------- #
def population_frame(
    window: WindowPlans, cfg: EventConfig, nominal_inr: float, strategy: str
) -> pd.DataFrame:
    """Every plan the window generated, costed at one fixed order size.

    The nominal size is the baseline cell's, held constant across cells, so a
    difference between the taken subset and the population is selection rather
    than order value.
    """
    model = build_cost_model(cfg.cost_model, cfg.cost_bps)
    if not window.plans:
        return pd.DataFrame()
    return _event_trade_frame(
        [_cost_adjusted_returns(p, nominal_inr, model) for p in window.plans], strategy
    )


def _finite(value: float, digits: int) -> float | None:
    """Round, or None when the metric is undefined - JSON has no NaN."""
    number = float(value)
    return round(number, digits) if np.isfinite(number) else None


def surface_row(
    params: AllocParams,
    result: CellResult,
    population: pd.DataFrame,
    years: float,
    folds: Sequence[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]],
) -> dict[str, Any]:
    """One fixed cell's continuous blind metrics and selection effect."""
    nav = result.nav
    nav_gross = result.nav_gross
    metrics = performance_metrics(nav)
    gross = performance_metrics(nav_gross)
    n_plans = result.n_plans
    n_taken = result.n_taken
    taken_keys = result.taken_keys
    fold_returns = []
    for _, test_start, test_end in folds:
        piece = _continuous_fold_nav(nav, test_start, test_end)
        if len(piece) >= 2:
            fold_returns.append(float(piece.iloc[-1] / piece.iloc[0] - 1.0) * 100.0)

    quality_taken: dict[str, Any] = {"n_candidates": 0}
    if not population.empty:
        keys = list(
            zip(population["symbol"].astype(str),
                pd.to_datetime(population["signal_date"]).dt.normalize())
        )
        mask = np.array([k in taken_keys for k in keys], dtype=bool)
        quality_taken = signal_quality(population.loc[mask])
    quality_pop = signal_quality(population) if not population.empty else {"n_candidates": 0}

    return {
        "label": params.label,
        "execution_posture": "continuous-fixed-params",
        "slots": params.slots,
        "ranking": params.ranking,
        "sizing": params.sizing,
        "cagr_pct": _finite(metrics["cagr_pct"], 2),
        "sharpe": _finite(metrics["sharpe"], 3),
        "max_drawdown_pct": _finite(metrics["max_drawdown_pct"], 1),
        "calmar": _finite(metrics["calmar"], 3),
        "fold_hits": int(sum(1 for r in fold_returns if r > 0)),
        "n_folds": len(fold_returns),
        "fold_returns_pct": [round(r, 2) for r in fold_returns],
        "candidate_plans": n_plans,
        "trades_taken": n_taken,
        "taken_pct": round(100.0 * n_taken / n_plans, 1) if n_plans else None,
        "trades_per_year": round(n_taken / years, 0),
        "avg_open_positions": round(float(result.avg_open_positions), 2),
        "friction_drag_pp": _finite(gross["cagr_pct"] - metrics["cagr_pct"], 2),
        "taken_profit_factor": quality_taken.get("profit_factor"),
        "taken_win_rate_pct": quality_taken.get("win_rate_pct"),
        "taken_avg_net_pct": quality_taken.get("avg_net_return_pct"),
        "population_profit_factor": quality_pop.get("profit_factor"),
        "population_win_rate_pct": quality_pop.get("win_rate_pct"),
        "population_avg_net_pct": quality_pop.get("avg_net_return_pct"),
    }


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sleeve", required=True, choices=list(SLEEVES))
    p.add_argument("--random-seeds", default="0,1,2",
                   help="no-skill control draws for the fifo column; '' disables")
    wf_family.add_common_args(p, default_grid=DEFAULT_GRID, default_rebalance="event")
    args = p.parse_args()

    started = time.time()
    combos = parse_grid(args.grid)
    seeds = [int(s) for s in args.random_seeds.split(",") if s.strip()]
    controls = [
        AllocParams(slots=s, ranking=f"random{seed}", sizing=z)
        for s, z, seed in itertools.product(
            sorted({c.slots for c in combos}), sorted({c.sizing for c in combos}), seeds
        )
    ]
    frozen = FROZEN_SIGNAL[args.sleeve]
    target_r = float(frozen["target_r"])

    ctx: Context = build_context(args)
    print(f"building {args.sleeve} panels over {len(ctx.store)} symbols")
    panels = SwingPanels(ctx.store, ctx.universe)
    signals = build_ranked_signals(panels, ctx.universe, args.sleeve, seeds)
    axis_a, axis_b, _ = SLEEVE_AXES[args.sleeve]
    print(f"  frozen signal: {axis_a}={frozen['axis_a']:g} {axis_b}={frozen['axis_b']:g} "
          f"target_r={target_r:g} ({frozen['folds_chosen']} folds in the published run)")
    print(f"  {len(signals)} signal rows; ranking columns "
          f"{[c for c in signals.columns if c.startswith('rank_')]}")

    rank_cols = [c for c in signals.columns if c.startswith("rank_")]
    maps = score_maps(signals, rank_cols)
    corr = signals[rank_cols].rank().corr(method="spearman")
    print("  rank correlation between the allocation orderings:")
    print(corr.round(3).to_string())

    runner = AllocRunner(
        ctx.store, ctx.universe, ctx.settings, args.sleeve, signals, maps, target_r
    )

    _, first_test_start, first_test_end = ctx.folds[0]
    diff = verify_against_engine(
        runner, ctx.store, ctx.universe, signals, args.sleeve, ctx.settings, target_r,
        first_test_start, first_test_end,
    )
    print(f"  baseline cell agrees with run_event_backtest to {diff:.1e} on fold 1")

    # ---- surface: every fixed cell over one uninterrupted blind window -------
    all_cells = [*combos, *controls]
    nominal_inr = (
        make_cfg(AllocParams(*BASELINE), args.sleeve, ctx.settings, target_r).weight_cap
        * ctx.settings.capital
    )
    blind_start, blind_end = ctx.folds[0][1], ctx.folds[-1][2]
    print(f"\nsurface: {len(all_cells)} continuous fixed cells over "
          f"{blind_start.date()}..{blind_end.date()} "
          f"({len(combos)} grid + {len(controls)} no-skill controls)")
    window = runner.window(blind_start, blind_end)
    cell_results = {
        params.label: runner.cell(params, blind_start, blind_end)
        for params in all_cells
    }
    population = population_frame(
        window,
        make_cfg(AllocParams(*BASELINE), args.sleeve, ctx.settings, target_r),
        nominal_inr, args.sleeve,
    )
    if not population.empty:
        population = population.copy()
        signal_dates = pd.to_datetime(population["signal_date"]).dt.normalize()
        population["fold"] = 0
        for i, (_, test_start, test_end) in enumerate(ctx.folds, 1):
            population.loc[
                (signal_dates >= test_start) & (signal_dates <= test_end), "fold"
            ] = i
        keys = list(zip(population["symbol"].astype(str), signal_dates))
        for params in combos:
            funded = cell_results[params.label].taken_keys
            population[f"taken_{params.label}"] = [key in funded for key in keys]
    print(f"  {len(window.plans)} plans on one continuous cash/position ledger")

    span = ctx.folds[-1][2] - ctx.folds[0][1]
    years = span.days / 365.25
    rows = [
        surface_row(c, cell_results[c.label], population, years, ctx.folds)
        for c in all_cells
    ]
    surface = pd.DataFrame(rows)

    args.out.mkdir(parents=True, exist_ok=True)
    surface.to_csv(args.out / "alloc_surface.csv", index=False)
    population.to_csv(args.out / "candidates.csv", index=False)

    grid_rows = surface[surface["ranking"].isin(RANKINGS)].sort_values(
        "sharpe", ascending=False
    )
    print("\nallocation surface (continuous fixed parameters), ranked by Sharpe:")
    print(grid_rows[[
        "label", "cagr_pct", "sharpe", "max_drawdown_pct", "taken_pct",
        "trades_per_year", "taken_profit_factor", "population_profit_factor",
    ]].to_string(index=False))

    baseline_label = AllocParams(*BASELINE).label
    baseline = surface.loc[surface["label"] == baseline_label].iloc[0].to_dict()
    published = frozen["published"]
    print(f"\nbaseline cell {baseline_label}: CAGR {baseline['cagr_pct']}%  "
          f"Sharpe {baseline['sharpe']}  vs published {published['cagr_pct']}% / "
          f"{published['sharpe']}")

    # ---- the honest row: choose the allocation rule fold by fold -------------
    print()
    summary = walk_forward(
        ctx, args,
        strategy=f"event_alloc_{args.sleeve}_walkforward",
        combos=combos,
        run=runner,
        param_fields={
            "slots": lambda q: q.slots,
            "ranking": lambda q: q.ranking,
            "sizing": lambda q: q.sizing,
        },
        run_schedule=runner.run_schedule,
        # Ties break toward the wider book: it is the less concentrated bet and
        # the one whose result rests on more trades.
        tie_break=lambda q: float(q.slots),
        extra_summary=lambda: {
            "family": "event_allocation",
            "surface_execution": "continuous-fixed-params",
            "surface_note": "each fixed cell and the selected OOS row use a single "
                            "continuous EVENT ledger",
            "sleeve": args.sleeve,
            "question": "does any allocation rule turn this sleeve's positive "
                        "per-signal edge into a positive book?",
            "frozen_signal": {
                axis_a: frozen["axis_a"], axis_b: frozen["axis_b"],
                "target_r": target_r,
                "chosen_in_published_walkforward": frozen["folds_chosen"],
                "source_study": "backtest/wf_fable_swings.py",
            },
            "setup_quality_score": {
                "definition": SETUP_QUALITY_NOTE[args.sleeve],
                "note": "constructed by this module; sw.py has no scoring "
                        "function, its setups are boolean and run_swing ranks "
                        "surplus signals by mom126",
            },
            "fifo_note": "no ranking: within a signal date the engine takes "
                         "candidates in the panel's column order (alphabetical), "
                         "earlier signal dates ahead of later ones",
            "ranking_rank_correlation": json.loads(corr.round(4).to_json()),
            "exit_policy": {
                "engine_stop_atr": EXIT_POLICY[args.sleeve].stop_atr,
                "engine_max_hold_days": EXIT_POLICY[args.sleeve].max_hold_days,
                "engine_max_stop_pct": MAX_STOP_PCT,
                "engine_target_r": None if args.sleeve == "stage2" else target_r,
                "close_below_sma_window": EXIT_POLICY[args.sleeve].close_below_sma_window,
                "close_below_sma_min_periods": (
                    EXIT_POLICY[args.sleeve].close_below_sma_min_periods
                ),
                "not_represented_by_engine": list(
                    EXIT_POLICY[args.sleeve].not_represented
                ),
            },
            "sizing_note": {
                "equal": "1/slots of NAV per position",
                "risk": f"{EXIT_POLICY[args.sleeve].risk_pct}% of equity over the "
                        f"distance to the stop, capped at "
                        f"{EXIT_POLICY[args.sleeve].pos_cap:.0%} - unchanged as "
                        f"slots widen, so a wide risk-sized book runs out of cash "
                        f"before it runs out of slots",
            },
            "nominal_order_inr": nominal_inr,
            "population_signal_quality": signal_quality(population)
            if not population.empty else {"n_candidates": 0},
            "baseline_cell": baseline,
            "reconciliation": {
                "note": "the baseline cell is the published configuration, on "
                        "this study's frozen signal parameters rather than the "
                        "published run's per-fold choices",
                "published": published,
                "baseline_cell": {
                    "cagr_pct": baseline["cagr_pct"],
                    "sharpe": baseline["sharpe"],
                    "max_drawdown_pct": baseline["max_drawdown_pct"],
                },
            },
            "hindsight_best_cell": max(
                (r for r in rows if r["ranking"] in RANKINGS),
                key=lambda r: r["sharpe"],
            ),
            "plan_builds": runner.builds,
            "engine_agreement_max_abs_nav_diff": diff,
        },
    )

    (args.out / "alloc_surface.json").write_text(json.dumps(rows, indent=2, default=float))
    best = summary["cagr_pct"], summary["sharpe"]
    print(f"\nblind allocation walk-forward: CAGR {best[0]}%  Sharpe {best[1]}  "
          f"vs published {published['cagr_pct']}% / {published['sharpe']}")
    print(f"plan builds: {runner.builds} (one per requested span, shared by every cell)")
    print(f"total {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
