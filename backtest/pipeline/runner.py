"""Turn a validated drop-in into engine calls: full-period runs and folds.

Two entry points, one per phase of the pipeline:

:func:`run_full_period`   one backtest over the whole window at one parameter
                          set, written out through ``BacktestResult.write`` so
                          the run directory carries the full output contract
                          (trades, exposure, costs, open positions).

:func:`run_walkforward`   the fold-causal, research-selected walk-forward
                          protocol via ``wf_family.walk_forward``
                          -- expanding train, 12-month test folds, parameters
                          locked by train Sharpe before each window opens, OOS
                          pieces chain-linked. Writes ``folds.csv`` and a
                          walk-forward ``summary.json``.

Nothing here re-implements a rule. The fold loop, the selector, the stitching
and the summary layout are ``wf_family``'s; the execution model, the costs and
the no-lookahead guarantees are ``engine``'s. This module's whole job is to
adapt a drop-in's ``build`` / ``signal`` callable and its ``dict`` of parameters
to the object shapes those two modules already expect.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Final, Sequence

import pandas as pd

_BACKTEST = Path(__file__).resolve().parent.parent
if str(_BACKTEST) not in sys.path:
    sys.path.insert(0, str(_BACKTEST))

import wf_family  # noqa: E402
from artifact_contract import (  # noqa: E402
    ARTIFACT_CONTRACT_VERSION,
    write_artifact_manifest,
)
from data_api import load_index  # noqa: E402
from engine import (  # noqa: E402
    BacktestResult,
    EventConfig,
    EventConfigPeriod,
    MarketView,
    PortfolioConfig,
    Signal,
    generate_signals,
    performance_metrics,
    run_event_backtest,
    run_portfolio_backtest,
)
from wf_ram15 import RunSettings, fold_edges  # noqa: E402

from pipeline.contract import SIGNAL_KEYS, ContractError, Dropin  # noqa: E402
from pipeline.data import ALL_MARKET_UNIVERSES, UniverseBundle  # noqa: E402
from all_market_data import universe_start_error, universe_valid_from  # noqa: E402
from pipeline.provenance import content_fingerprint  # noqa: E402
from pipeline.publication import atomic_run_directory  # noqa: E402
from research_protocol import (  # noqa: E402
    DEFAULT_PROTOCOL,
    FULL_PERIOD_IN_SAMPLE_LABEL,
    protocol_metadata,
)

DEFAULT_COST_MODEL: Final[str] = "groww"
DEFAULT_COST_BPS: Final[float] = 10.0
DEFAULT_SLIPPAGE_BPS: Final[float] = 5.0
DEFAULT_CAPITAL: Final[float] = 1_000_000.0
DEFAULT_TEST_MONTHS: Final[int] = 12
DEFAULT_SELECT_BY: Final[str] = "sharpe"
DEFAULT_SUBSLICE_START: Final[str] = "2020-07-01"
DEFAULT_EVENT_SLOTS: Final[int] = 10
DEFAULT_MIN_HISTORY: Final[int] = 1

_PROVENANCE_CODE: Final[tuple[Path, ...]] = (
    Path(__file__).resolve(),
    Path(__file__).resolve().parent / "contract.py",
    Path(__file__).resolve().parent / "data.py",
    Path(__file__).resolve().parent / "run.py",
    _BACKTEST / "holdout_registry.py",
    _BACKTEST / "research_protocol.py",
    _BACKTEST / "engine.py",
    _BACKTEST / "data_api.py",
    _BACKTEST / "all_market_data.py",
    _BACKTEST / "wf_family.py",
    _BACKTEST / "wf_ram15.py",
)


def run_provenance(
    dropin: Dropin, bundle: UniverseBundle, argv: list[str] | None = None
) -> dict[str, Any]:
    """Content-address every mutable input needed to identify a pipeline run."""
    return {
        "argv": list(argv or []),
        "strategy": content_fingerprint({"strategy_file": dropin.path}),
        "code": content_fingerprint(
            {f"code_{i:02d}": path for i, path in enumerate(_PROVENANCE_CODE)}
        ),
        "data": content_fingerprint(
            {
                f"data_{i:02d}": path
                for i, path in enumerate((*bundle.input_paths, *dropin.data_inputs))
            }
        ),
    }


@dataclass(frozen=True)
class Costs:
    """The house friction settings. Groww brokerage + 5bps slippage, as every
    leaderboard row uses, so a drop-in's number is comparable with them."""

    cost_model: str = DEFAULT_COST_MODEL
    cost_bps: float = DEFAULT_COST_BPS
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS
    capital: float = DEFAULT_CAPITAL
    max_participation_pct: float = 0.0
    impact_coefficient_bps: float = 0.0
    impact_cap_bps: float = 0.0
    adv_window: int = 20

    def settings(self, rebalance: str) -> RunSettings:
        return RunSettings(
            rebalance=rebalance,
            cost_model=self.cost_model,
            cost_bps=self.cost_bps,
            slippage_bps=self.slippage_bps,
            capital=self.capital,
            max_participation_pct=self.max_participation_pct,
            impact_coefficient_bps=self.impact_coefficient_bps,
            impact_cap_bps=self.impact_cap_bps,
            adv_window=self.adv_window,
        )


@dataclass(frozen=True)
class DropinParams:
    """One parameter set, in the shape ``wf_family`` wants.

    ``wf_family.Params`` is a Protocol needing ``label`` and ``as_dict()``; a
    drop-in's parameters are a plain dict, so this is the adapter. Frozen and
    hashable-by-label so it can key a signal cache.
    """

    values: dict[str, Any]
    text: str

    @property
    def label(self) -> str:
        return self.text

    def as_dict(self) -> dict[str, Any]:
        return dict(self.values)


@dataclass
class TrainingPrefixCache:
    """Causal expanding-train cache for native portfolio walk-forwards.

    Every fold starts from the same session and differs only by its terminal
    date. A deterministic portfolio engine run through the final training end
    therefore contains every earlier training NAV as an exact prefix. EVENT
    mode is deliberately excluded: its terminal ``period_end`` liquidation and
    fees make a longer run's prefix differ from a shorter standalone run.
    """

    run: Callable[[wf_family.Params, pd.Timestamp, pd.Timestamp], pd.Series]
    combos: Sequence[wf_family.Params]
    folds: Sequence[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]]
    enabled: bool
    disabled_reason: str = ""
    curves: dict[tuple[tuple[str, str], ...], pd.Series] = field(default_factory=dict)
    builds: int = 0
    prefix_requests: int = 0
    hits: int = 0
    delegated_calls: int = 0
    build_seconds: float = 0.0
    slice_seconds: float = 0.0

    def __post_init__(self) -> None:
        if not self.combos:
            raise ValueError("training prefix cache requires at least one parameter combo")
        if not self.folds:
            raise ValueError("training prefix cache requires at least one fold")
        starts = {pd.Timestamp(item[0]) for item in self.folds}
        if self.enabled and len(starts) != 1:
            rendered = ", ".join(str(value.date()) for value in sorted(starts))
            raise ValueError(
                "training prefix cache requires one common expanding train start; "
                f"folds use {rendered}"
            )
        self._common_start = min(starts)
        self._train_ends = {
            pd.Timestamp(test_start) - pd.Timedelta(days=1)
            for _, test_start, _ in self.folds
        }
        self._last_train_end = max(self._train_ends)
        self._snapshots: dict[tuple[tuple[str, str], ...], wf_family.Params] = {}
        for params in self.combos:
            snapshot = copy.deepcopy(params)
            self._snapshots.setdefault(self.key(snapshot), snapshot)
        self._known_keys = set(self._snapshots)
        if self.enabled and len(self._known_keys) != len(self.combos):
            raise ValueError("training prefix cache received duplicate parameter combos")

    @staticmethod
    def key(params: wf_family.Params) -> tuple[tuple[str, str], ...]:
        return tuple(
            sorted((str(name), repr(value)) for name, value in params.as_dict().items())
        )

    def __call__(
        self, params: wf_family.Params, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        start = pd.Timestamp(start)
        end = pd.Timestamp(end)
        training_request = start == self._common_start and end in self._train_ends
        if not self.enabled or not training_request:
            if training_request:
                self.prefix_requests += 1
            self.delegated_calls += 1
            return pd.Series(self.run(params, start, end))

        key = self.key(params)
        if key not in self._known_keys:
            raise ValueError("training prefix cache received a parameter combo outside its grid")
        self.prefix_requests += 1
        curve = self.curves.get(key)
        if curve is None:
            started = time.perf_counter()
            # A drop-in receives a private snapshot. Even though the contract
            # passes fresh dicts to build(), this extra boundary prevents a
            # mutable grid value or a future adapter regression from altering
            # the cache identity/state shared by later prefix requests.
            run_params = copy.deepcopy(self._snapshots[key])
            curve = pd.Series(
                self.run(run_params, self._common_start, self._last_train_end)
            ).sort_index()
            self.build_seconds += time.perf_counter() - started
            if curve.empty or curve.index.has_duplicates:
                raise ValueError("cached training run returned an empty or duplicate-date NAV")
            if not isinstance(curve.index, pd.DatetimeIndex):
                raise ValueError("cached training run must return a DatetimeIndex NAV")
            if curve.index.min() < self._common_start or curve.index.max() > self._last_train_end:
                raise ValueError(
                    "cached training run returned observations outside its requested "
                    f"window {self._common_start.date()}..{self._last_train_end.date()}"
                )
            self.curves[key] = curve
            self.builds += 1
        else:
            self.hits += 1

        sliced_at = time.perf_counter()
        prefix = curve.loc[(curve.index >= start) & (curve.index <= end)].copy()
        self.slice_seconds += time.perf_counter() - sliced_at
        if prefix.empty:
            raise ValueError(
                f"cached training NAV has no observations in {start.date()}..{end.date()}"
            )
        return prefix

    def stats(self) -> dict[str, Any]:
        folds = len(self.folds)
        combos = len(self.combos)
        uncached = folds * combos
        span_days = [
            max((train_end - self._common_start).days + 1, 1)
            for train_end in self._train_ends
        ]
        span_work_factor = (
            float(sum(span_days) / max(span_days)) if self.enabled else 1.0
        )
        return {
            "enabled": self.enabled,
            "disabled_reason": self.disabled_reason or None,
            "causal_equivalence": (
                "exact expanding NAV prefix"
                if self.enabled
                else "uncached exact per-fold execution"
            ),
            "common_train_start": str(self._common_start.date()),
            "last_train_end": str(self._last_train_end.date()),
            "n_folds": folds,
            "n_combos": combos,
            "uncached_training_runs": uncached,
            "planned_cached_training_runs": combos if self.enabled else uncached,
            "cached_training_runs": self.builds if self.enabled else self.prefix_requests,
            "training_runs_avoided": (
                max(self.prefix_requests - self.builds, 0) if self.enabled else 0
            ),
            "engine_run_reduction_factor": float(folds) if self.enabled else 1.0,
            "estimated_expanding_span_work_reduction_factor": round(
                span_work_factor, 6
            ),
            "prefix_requests": self.prefix_requests,
            "cache_hits": self.hits,
            "delegated_calls": self.delegated_calls,
            "build_seconds": round(self.build_seconds, 6),
            "slice_seconds": round(self.slice_seconds, 6),
        }


@dataclass
class SignalCache:
    """One signal frame per distinct signal-affecting parameter set.

    ``run_event_backtest`` filters the frame to its own window, and a signal's
    inputs all end on its own ``signal_date``, so building over the full span
    and slicing per fold is not a lookahead -- it is the same thing
    ``wf_donchian.SignalCache`` does, and it is what makes an event-mode
    walk-forward affordable at all.

    The key is ``META['signal_axes']`` when declared, else every grid axis. That
    distinction is the difference between building the list once per grid point
    and once per *signal* -- a grid of ``lookback x trend_ma x target_r`` has
    eight points but only four distinct signal lists, because ``target_r`` is an
    exit rule and changes nothing about which bars fire.
    """

    dropin: Dropin
    bundle: UniverseBundle
    min_history: int
    frames: dict[tuple[Any, ...], pd.DataFrame] = field(default_factory=dict)
    labels: dict[tuple[Any, ...], str] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0

    def key(self, params: DropinParams) -> tuple[Any, ...]:
        axes = self.dropin.signal_axes()
        if axes is None:
            return tuple(sorted((k, repr(v)) for k, v in params.values.items()))
        return tuple((axis, repr(params.values.get(axis))) for axis in axes)

    def signals(self, params: DropinParams) -> pd.DataFrame:
        key = self.key(params)
        cached = self.frames.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        built = build_signals(self.dropin, self.bundle, params.values, self.min_history)
        self.frames[key] = built
        self.labels[key] = params.label
        return built

    def counts(self) -> dict[str, int]:
        return {
            "_".join(f"{axis}{value}" for axis, value in key): int(len(frame))
            for key, frame in self.frames.items()
        }


# --------------------------------------------------------------------------- #
# adapters: drop-in callable -> engine callable
# --------------------------------------------------------------------------- #
def weight_fn_for(dropin: Dropin, params: dict[str, Any]) -> Callable[[MarketView], pd.Series]:
    """Wrap ``build(view, params)`` and check its return before the engine sees it.

    The engine already refuses negative weights and gross exposure above 1, but
    it would report those as its own error. Catching the shape here means the
    message names the strategy file instead.
    """
    build = dropin.build
    assert build is not None  # guaranteed by load_dropin for portfolio mode

    def inner(view: MarketView) -> pd.Series:
        out = build(view, dict(params))
        if out is None:
            return pd.Series(dtype=float)
        if not isinstance(out, pd.Series):
            raise ContractError(
                f"{dropin.path.name}: build() must return a pandas Series "
                f"({dropin.kind}s indexed by symbol), got {type(out).__name__} "
                f"on {view.as_of.date()}"
            )
        return out

    return inner


def signal_fn_for(dropin: Dropin, params: dict[str, Any]) -> Callable[[str, pd.DataFrame], Signal | None]:
    """Wrap ``signal(symbol, hist, params)`` into the engine's ``SignalFn``.

    The drop-in returns a plain dict so a strategy file never imports the
    engine's ``Signal`` class; this turns it into one, which is also where the
    trigger/stop sanity checks fire.
    """
    signal = dropin.signal
    assert signal is not None  # guaranteed by load_dropin for event mode

    def inner(symbol: str, hist: pd.DataFrame) -> Signal | None:
        out = signal(symbol, hist, dict(params))
        if out is None:
            return None
        if isinstance(out, Signal):
            return out
        if not isinstance(out, dict):
            raise ContractError(
                f"{dropin.path.name}: signal() must return a dict or None, "
                f"got {type(out).__name__} for {symbol}"
            )
        unknown = sorted(set(out) - SIGNAL_KEYS)
        if unknown:
            raise ContractError(
                f"{dropin.path.name}: signal() returned unknown key(s) {unknown} "
                f"for {symbol}; allowed keys are {sorted(SIGNAL_KEYS)}"
            )
        missing = sorted({"trigger", "stop"} - set(out))
        if missing:
            raise ContractError(
                f"{dropin.path.name}: signal() is missing {missing} for {symbol}; "
                "an entry needs both a trigger and a stop below it"
            )
        return Signal(
            symbol=symbol,
            signal_date=pd.Timestamp(hist.index[-1]),
            trigger=float(out["trigger"]),
            stop=float(out["stop"]),
            score=float(out.get("score", 0.0)),
            reason=str(out.get("reason", dropin.name)),
        )

    return inner


def build_signals(
    dropin: Dropin,
    bundle: UniverseBundle,
    params: dict[str, Any],
    min_history: int,
) -> pd.DataFrame:
    """Every signal this drop-in fires over the bundle's sessions."""
    return generate_signals(
        bundle.store,
        signal_fn_for(dropin, params),
        bundle.sessions,
        min_history=max(1, min_history),
        universe=bundle.universe,
    )


def event_config(dropin: Dropin, params: dict[str, Any], costs: Costs, label: str) -> EventConfig:
    """``EventConfig`` from META, with the engine's own defaults for the rest."""
    meta = dropin.meta
    optional: dict[str, Any] = {}
    for key in (
        "target_r",
        "max_stop_pct",
        "max_hold_days",
        "entry_valid_days",
        "no_chase_pct",
        "sizing",
        "risk_per_trade_pct",
        "max_weight",
        "max_positions_per_symbol",
        "fractional_shares",
        "max_stale_sessions",
        "stale_recovery_pct",
    ):
        # A grid axis of the same name wins: it is the thing being searched.
        if key in params:
            optional[key] = params[key]
        elif key in meta:
            optional[key] = meta[key]
    return EventConfig(
        strategy=label,
        cost_model=costs.cost_model,
        cost_bps=costs.cost_bps,
        capital=costs.capital,
        slippage_bps=costs.slippage_bps,
        max_participation_pct=costs.max_participation_pct,
        impact_coefficient_bps=costs.impact_coefficient_bps,
        impact_cap_bps=costs.impact_cap_bps,
        adv_window=costs.adv_window,
        slots=int(params.get("slots", meta.get("slots", DEFAULT_EVENT_SLOTS))),
        **optional,
    )


def run_event_schedule(
    dropin: Dropin,
    bundle: UniverseBundle,
    costs: Costs,
    schedule: Sequence[wf_family.ScheduledParams],
    signal_cache: SignalCache,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> BacktestResult:
    """Run one continuous EVENT book from causally selected fold signals.

    A cached signal list may cover the entire research span, but only rows whose
    ``signal_date`` falls inside the fold governed by that parameter set are
    admitted.  The matching :class:`EventConfig` is then locked to those rows by
    the engine; an entry or open position can cross the next boundary without a
    reset or a rule change.
    """
    if dropin.mode != "event":
        raise ValueError("run_event_schedule requires an event-mode drop-in")
    if not schedule:
        raise ValueError("empty event parameter schedule")

    signal_pieces: list[pd.DataFrame] = []
    config_periods: list[EventConfigPeriod] = []
    for item in schedule:
        params = item.params
        if not isinstance(params, DropinParams):
            raise TypeError("event schedule contains non-drop-in parameters")
        frame = signal_cache.signals(params)
        dates = pd.to_datetime(frame["signal_date"], errors="coerce")
        signal_pieces.append(
            frame.loc[(dates >= item.active_start) & (dates <= item.active_end)].copy()
        )
        label = f"{dropin.name}_{params.label}"
        config_periods.append(
            EventConfigPeriod(
                item.active_start,
                item.active_end,
                event_config(dropin, params.values, costs, label),
            )
        )

    signals = pd.concat(signal_pieces, ignore_index=True)
    continuous_cfg = replace(
        config_periods[0].config,
        strategy=f"{dropin.name}_continuous_walkforward",
    )
    return run_event_backtest(
        bundle.store,
        signals,
        continuous_cfg,
        start,
        end,
        bundle.universe,
        bundle.label,
        config_schedule=config_periods,
    )


# --------------------------------------------------------------------------- #
# full-period run
# --------------------------------------------------------------------------- #
def run_once(
    dropin: Dropin,
    bundle: UniverseBundle,
    params: dict[str, Any],
    costs: Costs,
    start: pd.Timestamp | str | None = None,
    end: pd.Timestamp | str | None = None,
    signal_cache: SignalCache | None = None,
) -> BacktestResult:
    """One backtest of one parameter set over ``[start, end]``."""
    label = f"{dropin.name}_{dropin.label(params)}"
    if dropin.mode == "portfolio":
        cfg = PortfolioConfig(
            strategy=label,
            rebalance=dropin.rebalance,
            top_n=dropin.book_width(params),
            cost_model=costs.cost_model,
            cost_bps=costs.cost_bps,
            capital=costs.capital,
            slippage_bps=costs.slippage_bps,
            max_participation_pct=costs.max_participation_pct,
            impact_coefficient_bps=costs.impact_coefficient_bps,
            impact_cap_bps=costs.impact_cap_bps,
            adv_window=costs.adv_window,
        )
        callback = weight_fn_for(dropin, params)
        return run_portfolio_backtest(
            bundle.store, cfg, start, end,
            rank_fn=callback if dropin.kind == "rank" else None,
            weight_fn=callback if dropin.kind == "weight" else None,
            universe=bundle.universe,
            universe_label=bundle.label,
        )

    min_history = int(dropin.meta.get("min_history", DEFAULT_MIN_HISTORY))
    if signal_cache is not None:
        signals = signal_cache.signals(DropinParams(dict(params), dropin.label(params)))
    else:
        signals = build_signals(dropin, bundle, params, min_history)
    return run_event_backtest(
        bundle.store, signals, event_config(dropin, params, costs, label),
        start, end, bundle.universe, bundle.label,
    )


def run_full_period(
    dropin: Dropin,
    bundle: UniverseBundle,
    costs: Costs,
    out_dir: Path,
    params: dict[str, Any] | None = None,
    *,
    argv: list[str] | None = None,
    research_label: str = FULL_PERIOD_IN_SAMPLE_LABEL,
    in_sample: bool = True,
    holdout_registration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Full-window run at one parameter set, written to ``out_dir``.

    Ordinary full-window calls are in-sample by construction.  The sole
    exception is the audited prospective path, which passes ``in_sample=False``
    only after an immutable fixed configuration has matched the holdout registry.
    """
    chosen = dropin.default_params() if params is None else dict(params)
    started = time.time()
    result = run_once(dropin, bundle, chosen, costs, bundle.sessions[0], bundle.sessions[-1])
    provenance = run_provenance(dropin, bundle, argv)
    strategy_metadata = dropin.result_metadata()
    result.config_extra.update(
        {
            "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
            "run_type": "engine",
            "research_label": research_label,
            "research_protocol": protocol_metadata(),
            "glitch_filter": bundle.coverage.get("glitch_filter_mode", "off") != "off",
            "glitch_filter_mode": bundle.coverage.get("glitch_filter_mode", "off"),
            "n_glitch_quarantined": int(
                bundle.coverage.get("causal_glitch_events", 0)
            ),
        }
    )
    if holdout_registration is not None:
        result.config_extra["holdout_preregistration"] = holdout_registration
    result.config_extra.update(strategy_metadata)
    config = {
        "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
        "run_type": "engine",
        "argv": list(argv or []),
        "pipeline": "backtest/pipeline/run.py",
        "strategy_file": str(dropin.path),
        "strategy_name": dropin.name,
        "mode": dropin.mode,
        "kind": dropin.kind,
        "params": chosen,
        "universe": bundle.name,
        "universe_label": bundle.label,
        "price_source": bundle.price_source,
        "coverage": bundle.coverage,
        "description": dropin.description,
        "research_label": research_label,
        "research_protocol": protocol_metadata(),
        "provenance": provenance,
        "in_sample": bool(in_sample),
        "in_sample_note": (
            "full-period run: one parameter set applied over the whole history, "
            "so every point is in-sample. A run directory with the technical "
            "_wf suffix is a fold-causal, research-selected walk-forward estimate; "
            "it is not an untouched holdout."
            if in_sample else
            "one preregistered fixed configuration evaluated once on the reserved "
            "prospective holdout; no holdout parameter selection was performed"
        ),
        "runtime_seconds": round(time.time() - started, 1),
        "capacity_model": {
            "max_participation_pct": costs.max_participation_pct,
            "impact_model": (
                "square_root_adv" if costs.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": costs.impact_coefficient_bps,
            "impact_cap_bps": costs.impact_cap_bps,
            "adv_window": costs.adv_window,
        },
        **strategy_metadata,
    }
    if holdout_registration is not None:
        config["holdout_preregistration"] = holdout_registration
    with atomic_run_directory(out_dir) as stage:
        result.write(stage, config)
        write_artifact_manifest(
            stage, "engine", producer="backtest/pipeline/run.py",
            metadata={"strategy": dropin.name, "universe": bundle.name},
            already_locked=True,
        )
    summary = result.summary()
    return {
        "out_dir": out_dir,
        "summary": summary,
        "cagr_pct": summary.get("cagr_pct"),
        "sharpe": summary.get("sharpe"),
        "max_drawdown_pct": summary.get("max_drawdown_pct"),
        "n_trades": summary.get("n_trades"),
        "params": chosen,
        "seconds": round(time.time() - started, 1),
    }


# --------------------------------------------------------------------------- #
# walk-forward
# --------------------------------------------------------------------------- #
def walkforward_args(
    dropin: Dropin,
    bundle: UniverseBundle,
    costs: Costs,
    out_dir: Path,
    *,
    train_start: str | None = None,
    first_test_start: str | None = None,
    test_months: int = DEFAULT_TEST_MONTHS,
    select_by: str = DEFAULT_SELECT_BY,
    full_reference: bool = True,
    subslice_start: str = DEFAULT_SUBSLICE_START,
    glitch_filter: bool = False,
    causal_glitch_filter: bool = False,
    glitch_threshold_pct: float = 50.0,
) -> argparse.Namespace:
    """The Namespace ``wf_family.walk_forward`` reads its protocol knobs from.

    ``wf_family`` was written against argparse, so this builds the same object a
    command line would have. Every default here is the one
    ``wf_family.add_common_args`` declares, except the two dates, which come
    from the universe because the all-market panel cannot train from 2014.

    Both dates are clamped to the bundle's actual window. A narrowed ``--start``
    must move them: leaving them at the universe defaults would train the folds
    on years the caller excluded and emit test windows outside the range they
    asked for, which is a quieter failure than a crash and a worse one.
    """
    defaults = bundle.defaults
    resolved_train, resolved_first_test = resolve_fold_dates(
        bundle, train_start=train_start, first_test_start=first_test_start
    )
    return argparse.Namespace(
        grid=_grid_text(dropin),
        train_start=resolved_train,
        first_test_start=resolved_first_test,
        end=bundle.end,
        warmup_start=defaults.warmup_start,
        test_months=test_months,
        select_by=select_by,
        rebalance=dropin.rebalance if dropin.mode == "portfolio" else "event",
        cost_model=costs.cost_model,
        cost_bps=costs.cost_bps,
        slippage_bps=costs.slippage_bps,
        capital=costs.capital,
        max_participation_pct=costs.max_participation_pct,
        impact_coefficient_bps=costs.impact_coefficient_bps,
        impact_cap_bps=costs.impact_cap_bps,
        adv_window=costs.adv_window,
        min_turnover_cr=1.0,
        turnover_window=63,
        glitch_filter=glitch_filter,
        causal_glitch_filter=causal_glitch_filter,
        glitch_threshold_pct=glitch_threshold_pct,
        full_reference=full_reference,
        subslice_start=subslice_start,
        out=Path(out_dir),
    )


def resolve_fold_dates(
    bundle: UniverseBundle,
    train_start: str | None = None,
    first_test_start: str | None = None,
) -> tuple[str, str]:
    """Fold-layout dates for this bundle's actual window.

    An explicit ``--train-start`` / ``--first-test-start`` always wins. Otherwise
    the universe's defaults are used, clamped so they fall inside the window the
    caller actually asked for:

    * ``train_start`` becomes the later of the universe default and the first
      session, so a narrowed ``--start`` is not quietly ignored;
    * ``first_test_start`` keeps its default when that still sits after the
      resolved train start; when it does not, it is pushed out by the SAME
      initial-train span the universe was designed with (three years for
      ``nifty500``, two for the all-market bands). Preserving the span rather
      than inventing a number keeps a narrowed run the same protocol shape as
      the full one.

    Returns ISO date strings. ``fold_edges`` still has the final say on whether
    the resulting layout has enough sessions, and says so clearly if not.
    """
    defaults = bundle.defaults
    first_session = pd.Timestamp(bundle.sessions[0])
    last_session = pd.Timestamp(bundle.sessions[-1])

    if train_start is not None:
        resolved_train = pd.Timestamp(train_start)
    else:
        resolved_train = max(pd.Timestamp(defaults.train_start), first_session)

    if first_test_start is not None:
        resolved_test = pd.Timestamp(first_test_start)
        if bundle.name in ALL_MARKET_UNIVERSES:
            valid_from = universe_valid_from(bundle.name)
            for value in (resolved_train, resolved_test):
                if value < valid_from:
                    raise ValueError(universe_start_error(bundle.name, value))
        validate_fold_window(first_session, last_session, resolved_train, resolved_test)
        return str(resolved_train.date()), str(resolved_test.date())

    default_test = pd.Timestamp(defaults.first_test_start)
    if default_test > resolved_train:
        resolved_test = default_test
    else:
        default_train = pd.Timestamp(defaults.train_start)
        initial_months = (default_test.year - default_train.year) * 12 + (
            default_test.month - default_train.month
        )
        resolved_test = resolved_train + pd.DateOffset(months=initial_months)

    if bundle.name in ALL_MARKET_UNIVERSES:
        valid_from = universe_valid_from(bundle.name)
        for value in (resolved_train, resolved_test):
            if value < valid_from:
                raise ValueError(universe_start_error(bundle.name, value))
    validate_fold_window(first_session, last_session, resolved_train, resolved_test)
    return str(resolved_train.date()), str(resolved_test.date())


def validate_fold_window(
    effective_start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    train_start: pd.Timestamp | str,
    first_test_start: pd.Timestamp | str,
) -> None:
    """Fail closed when a fold schedule escapes the requested execution window."""
    start = pd.Timestamp(effective_start)
    stop = pd.Timestamp(end)
    train = pd.Timestamp(train_start)
    test = pd.Timestamp(first_test_start)
    if train < start:
        raise ValueError(
            f"train_start {train.date()} precedes requested start {start.date()}"
        )
    if not train < test:
        raise ValueError(
            f"train_start {train.date()} must precede first_test_start {test.date()}"
        )
    if test > stop:
        raise ValueError(
            f"first_test_start {test.date()} falls after end {stop.date()}"
        )


def _grid_text(dropin: Dropin) -> str:
    """``{'top_n': [8, 15]}`` -> ``'top_n=8,15'`` for the summary's ``grid`` field."""
    grid = dropin.grid
    if not grid:
        return ""
    return ";".join(f"{axis}={','.join(str(v) for v in values)}" for axis, values in grid.items())


def run_walkforward(
    dropin: Dropin,
    bundle: UniverseBundle,
    costs: Costs,
    out_dir: Path,
    **kwargs: Any,
) -> dict[str, Any]:
    """Select parameters causally over the drop-in grid.

    OOS execution is one continuous scheduled engine run.  Portfolio callbacks
    change on their effective dates; EVENT signals and configurations are
    selected by ``signal_date`` and open positions survive every boundary.
    """
    combos = dropin.combos()
    if not combos:
        raise ContractError(f"{dropin.path.name}: walk-forward needs a META['grid']")
    argv = list(kwargs.pop("argv", []) or [])
    research_label = str(kwargs.pop("research_label", DEFAULT_PROTOCOL.historical_label))
    dropped = [str(s) for s in bundle.coverage.get("glitch_dropped", [])]
    causal_glitch_filter = bundle.coverage.get("glitch_filter_mode") == "causal"
    provenance = run_provenance(dropin, bundle, argv)

    args = walkforward_args(
        dropin,
        bundle,
        costs,
        out_dir,
        glitch_filter=bool(dropped),
        causal_glitch_filter=causal_glitch_filter,
        glitch_threshold_pct=float(bundle.coverage.get("glitch_threshold_pct", 50.0)),
        **kwargs,
    )

    sessions = bundle.store.sessions(args.train_start, args.end)
    if len(sessions) < 2:
        raise ValueError(
            f"{bundle.name}: no sessions in [{args.train_start}, {args.end}]"
        )
    ctx = wf_family.Context(
        store=bundle.store,
        universe=bundle.universe,  # duck-typed for the all-market branch
        sessions=sessions,
        folds=fold_edges(sessions, args.first_test_start, args.test_months),
        settings=costs.settings(args.rebalance if dropin.mode == "portfolio" else "monthly"),
        coverage=dict(bundle.coverage),
        glitch_dropped=dropped,
        benchmark_close=load_index("NIFTY500")["close"],
    )

    params_list = [DropinParams(dict(c), dropin.label(c)) for c in combos]
    cache: SignalCache | None = None
    if dropin.mode == "event":
        cache = SignalCache(
            dropin=dropin,
            bundle=bundle,
            min_history=int(dropin.meta.get("min_history", DEFAULT_MIN_HISTORY)),
        )

    def uncached_run(
        params: DropinParams, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        result = run_once(dropin, bundle, params.values, costs, start, end, signal_cache=cache)
        return pd.Series(result.nav)

    training_cache = TrainingPrefixCache(
        run=uncached_run,
        combos=params_list,
        folds=ctx.folds,
        enabled=dropin.mode == "portfolio",
        disabled_reason=(
            "EVENT terminal period_end liquidation and fees are end-dependent"
            if dropin.mode == "event"
            else ""
        ),
    )

    def run(params: DropinParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        return training_cache(params, start, end)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """One live run with causally locked parameters dispatched by date."""
        if dropin.mode == "event":
            if cache is None:
                raise RuntimeError("event schedule requires the signal cache")
            result = run_event_schedule(
                dropin, bundle, costs, schedule, cache, start, end
            )
            return pd.Series(result.nav)

        # Keep callbacks attached to their exact scheduled item. Strategy labels
        # are filename-safe slugs and are not guaranteed collision-free keys.
        callbacks = [
            (item, weight_fn_for(dropin, item.params.values))  # type: ignore[attr-defined]
            for item in schedule
        ]

        def callback(view: MarketView) -> pd.Series:
            selected = next(
                ((item, build) for item, build in callbacks
                 if item.active_start <= view.as_of <= item.active_end),
                None,
            )
            if selected is None:
                raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
            item, build = selected
            params = item.params
            raw = build(view)
            if dropin.kind == "weight":
                return raw
            ranked = pd.to_numeric(raw, errors="coerce").dropna().sort_values(ascending=False)
            width = dropin.book_width(params.values)  # type: ignore[attr-defined]
            picks = ranked.index[:width]
            return pd.Series(1.0 / width, index=picks, dtype=float)

        cfg = PortfolioConfig(
            strategy=f"{dropin.name}_continuous_walkforward",
            rebalance=dropin.rebalance,
            top_n=max(dropin.book_width(item.params.values) for item in schedule),  # type: ignore[attr-defined]
            cost_model=costs.cost_model,
            cost_bps=costs.cost_bps,
            capital=costs.capital,
            slippage_bps=costs.slippage_bps,
            max_participation_pct=costs.max_participation_pct,
            impact_coefficient_bps=costs.impact_coefficient_bps,
            impact_cap_bps=costs.impact_cap_bps,
            adv_window=costs.adv_window,
        )
        result = run_portfolio_backtest(
            bundle.store,
            cfg,
            start,
            end,
            weight_fn=callback,
            universe=bundle.universe,
            universe_label=bundle.label,
        )
        return pd.Series(result.nav)

    axis = dropin.tie_break_axis()
    # Higher wins. Pointing it at top_n sends an equal train score to the wider,
    # less concentrated book -- the choice every family on this leaderboard makes.
    tie_break = (lambda p: float(p.values.get(axis, 0.0))) if axis else (lambda _p: 0.0)

    def extra_summary() -> dict[str, Any]:
        extra: dict[str, Any] = {
            "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
            "run_type": "walkforward",
            "universe": bundle.label,
            "universe_name": bundle.name,
            "price_source": bundle.price_source,
            "strategy_file": str(dropin.path),
            "strategy_mode": dropin.mode,
            "strategy_kind": dropin.kind,
            "pipeline": "backtest/pipeline/run.py",
            "description": dropin.description,
            "research_label": research_label,
            "research_protocol": protocol_metadata(),
            "provenance": provenance,
            "execution_claim": "continuous-live",
            "training_prefix_cache": training_cache.stats(),
            "capacity_model_enabled": bool(
                costs.max_participation_pct > 0.0
                or costs.impact_coefficient_bps > 0.0
            ),
            "max_participation_pct": costs.max_participation_pct,
            "impact_model": (
                "square_root_adv" if costs.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": costs.impact_coefficient_bps,
            "impact_cap_bps": costs.impact_cap_bps,
            "adv_window": costs.adv_window,
        }
        if cache is not None:
            extra["signals_built"] = cache.counts()
            extra["mode_note"] = (
                "event-driven replay, not a rebalanced book: entries at t+1, "
                f"stop/target/time exits, {dropin.meta.get('slots', DEFAULT_EVENT_SLOTS)} "
                "concurrent slots"
            )
        extra.update(dropin.result_metadata())
        return extra

    started = time.time()
    # The output path inside wf_family is a staging directory; commit only after
    # its complete contract has been written and enriched with provenance.
    publication = atomic_run_directory(out_dir)
    stage = publication.__enter__()
    args.out = stage
    try:
        summary = wf_family.walk_forward(
            ctx, args,
            strategy=f"{dropin.name}_walkforward",
            combos=params_list,
            run=run,
            run_schedule=run_schedule,
            param_fields={axis_name: _extract(axis_name) for axis_name in dropin.axes},
            tie_break=tie_break,
            extra_summary=extra_summary,
        )
        config_path = stage / "config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config.update(
            {
                "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
                "run_type": "walkforward",
                "argv": argv,
                "research_label": research_label,
                "research_protocol": protocol_metadata(),
                "provenance": provenance,
                "oos_execution": summary.get("oos_execution"),
                "execution_claim": summary.get("execution_claim"),
                "training_prefix_cache": summary.get("training_prefix_cache"),
                "capacity_model": {
                    "max_participation_pct": costs.max_participation_pct,
                    "impact_model": (
                        "square_root_adv"
                        if costs.impact_coefficient_bps > 0.0 else "off"
                    ),
                    "impact_coefficient_bps": costs.impact_coefficient_bps,
                    "impact_cap_bps": costs.impact_cap_bps,
                    "adv_window": costs.adv_window,
                },
                **dropin.result_metadata(),
            }
        )
        config_path.write_text(json.dumps(config, indent=2, default=str) + "\n", encoding="utf-8")
        write_artifact_manifest(
            stage, "walkforward", producer="backtest/pipeline/run.py",
            metadata={"strategy": dropin.name, "universe": bundle.name},
            already_locked=True,
        )
    except Exception:
        publication.__exit__(*sys.exc_info())
        raise
    else:
        publication.__exit__(None, None, None)
    return {
        "out_dir": Path(out_dir),
        "summary": summary,
        "cagr_pct": summary.get("cagr_pct"),
        "sharpe": summary.get("sharpe"),
        "max_drawdown_pct": summary.get("max_drawdown_pct"),
        "n_folds": summary.get("n_folds"),
        "seconds": round(time.time() - started, 1),
    }


def _extract(axis: str) -> Callable[[DropinParams], Any]:
    """Bind ``axis`` now; a bare lambda in a comprehension would close over the loop."""
    return lambda params: params.values.get(axis)


def metrics_of(nav: pd.Series) -> dict[str, float]:
    return performance_metrics(pd.Series(nav))


__all__ = [
    "Costs",
    "DropinParams",
    "SignalCache",
    "TrainingPrefixCache",
    "build_signals",
    "event_config",
    "resolve_fold_dates",
    "run_full_period",
    "run_event_schedule",
    "run_once",
    "run_provenance",
    "run_walkforward",
    "signal_fn_for",
    "weight_fn_for",
]
