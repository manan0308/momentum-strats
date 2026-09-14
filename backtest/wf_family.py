#!/usr/bin/env python3
"""Shared walk-forward driver for the Tier-2 / Tier-3 strategy families.

``wf_ram15``, ``wf_rotate3``, ``wf_momentum_pit`` and ``wf_hitpicks`` each carry
their own copy of the same 200-line fold loop. The four families added on top of
them (``wf_relative_strength``, ``wf_calm_fresh``, ``wf_gold_overlay``,
``wf_mtf_trend``) share this module instead, so the protocol is written once:

    expanding train from --train-start, 12-month blind test folds from
    --first-test-start, parameters locked by train Sharpe before each window
    opens, one continuous out-of-sample portfolio run across every fold.

Nothing here is strategy-specific. A family supplies a list of parameter objects,
a ``run(params, start, end) -> nav`` training callable and, for a live result, a
``run_schedule(schedule, start, end) -> nav`` OOS callable. This module decides which
parameters each fold gets, runs one uninterrupted blind window, and writes the
standard contract outputs (``summary.json``, ``equity_curve.csv``, ``folds.csv``,
``config.json``, ``full_period_reference_curve.csv``).

The protocol constants (price panel, universe filter, cost model, fold layout)
are re-used from ``wf_ram15`` rather than re-declared, so a family driven by this
module is numerically comparable with the four that predate it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Final, Protocol, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_api import (  # noqa: E402
    CausalGlitchUniverse,
    EQUITIES_CSV_DIR,
    INDEX_ASSET_PARQUET,
    OhlcvStore,
    PIT_MEMBERSHIP_PARQUET,
    Universe,
    UniverseSpec,
    load_index,
    load_pit_membership,
)
from engine import benchmark_curve, performance_metrics  # noqa: E402
from all_market_data import ADJUSTED_PARQUET  # noqa: E402
from canonical_data import DATA_GENERATION  # noqa: E402
from pipeline.data import (  # noqa: E402
    ALL_MARKET_UNIVERSES,
    PIT_UNIVERSE,
    get_universe_loader,
)
from pipeline.provenance import content_fingerprint  # noqa: E402
from research_protocol import DEFAULT_PROTOCOL, protocol_metadata  # noqa: E402
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _round_metrics,
    fold_edges,
    fold_metadata,
    load_pit_price_store,
    stitch,
)

SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")
DEDICATED_UNIVERSES: Final[tuple[str, ...]] = (
    PIT_UNIVERSE,
    *ALL_MARKET_UNIVERSES,
)


class Params(Protocol):
    """What the driver needs from a family's parameter object."""

    @property
    def label(self) -> str: ...

    def as_dict(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Choice:
    """A selector's verdict for one fold."""

    params: Params
    value: float
    notes: dict[str, Any] = field(default_factory=dict)


# ``candidates`` is (params, train_nav) for every combo, in grid order.
Selector = Callable[[Sequence[tuple[Params, pd.Series]]], Choice]


@dataclass(frozen=True)
class ScheduledParams:
    """One selected parameter set with separate scoring and decision windows."""

    params: Params
    test_start: pd.Timestamp
    test_end: pd.Timestamp
    decision_start: pd.Timestamp | None = None
    decision_end: pd.Timestamp | None = None

    @property
    def active_start(self) -> pd.Timestamp:
        """First close whose decision uses this parameter set."""
        return pd.Timestamp(self.decision_start or self.test_start)

    @property
    def active_end(self) -> pd.Timestamp:
        """Last close whose decision uses this parameter set."""
        return pd.Timestamp(self.decision_end or self.test_end)


RunSchedule = Callable[[Sequence[ScheduledParams], pd.Timestamp, pd.Timestamp], pd.Series]


def _unique_paths(paths: Sequence[Path | str]) -> tuple[Path, ...]:
    """Resolve and de-duplicate provenance inputs without losing their order."""
    unique: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if path in seen:
            continue
        seen.add(path)
        unique.append(path)
    return tuple(unique)


def _loaded_repo_python_files() -> tuple[Path, ...]:
    """Return imported repository code, including each family's strategy modules."""
    repo = Path(__file__).resolve().parent.parent
    loaded: list[Path] = []
    for module in tuple(sys.modules.values()):
        raw = getattr(module, "__file__", None)
        if not raw:
            continue
        path = Path(str(raw)).expanduser().resolve()
        if path.suffix != ".py" or not path.is_file():
            continue
        try:
            path.relative_to(repo)
        except ValueError:
            continue
        loaded.append(path)
    return tuple(sorted(set(loaded), key=lambda path: path.as_posix()))


def dedicated_run_provenance(
    ctx: "Context", argv: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build the canonical content-addressed contract for a dedicated WF run.

    The shape deliberately matches :func:`pipeline.runner.run_provenance` so
    the collector has one attestation schema for pipeline and dedicated runs.
    Paths are allowed to differ across local/Modal machines; consumers identify
    the canonical price record by filename and verify its bytes by SHA-256.
    """
    paths = list(ctx.input_paths)
    canonical_posture = not bool(ctx.coverage.get("legacy_pit_prices"))
    if canonical_posture and not any(
        path.name == ADJUSTED_PARQUET.name for path in paths
    ):
        paths.insert(0, ADJUSTED_PARQUET)
    paths = list(_unique_paths(paths))
    canonical_count = sum(path.name == ADJUSTED_PARQUET.name for path in paths)
    if canonical_posture and canonical_count != 1:
        raise ValueError(
            "canonical dedicated run must fingerprint exactly one "
            f"{ADJUSTED_PARQUET.name} input; found {canonical_count}"
        )

    driver = Path(sys.argv[0]).expanduser().resolve()
    if driver.suffix != ".py" or not driver.is_file():
        driver = Path(__file__).resolve()
    shared_code = [path for path in _loaded_repo_python_files() if path != driver]
    generation_id = ctx.coverage.get("data_generation_id")
    manifest_sha256 = ctx.coverage.get("data_manifest_sha256")
    generation_legacy = ctx.coverage.get("data_generation_legacy")
    if canonical_posture:
        generation_id = generation_id or DATA_GENERATION.generation_id
        manifest_sha256 = manifest_sha256 or DATA_GENERATION.manifest_sha256
        if generation_legacy is None:
            generation_legacy = DATA_GENERATION.legacy
    return {
        "argv": list(argv if argv is not None else sys.argv[1:]),
        "strategy": content_fingerprint({"strategy_file": driver}),
        "code": content_fingerprint(
            {f"code_{i:02d}": path for i, path in enumerate(shared_code)}
        ),
        "data": content_fingerprint(
            {f"data_{i:02d}": path for i, path in enumerate(paths)}
        ),
        "data_generation": {
            "generation_id": generation_id,
            "manifest_sha256": manifest_sha256,
            "legacy": generation_legacy,
        },
    }


def seed_first_oos_decision(
    schedule: Sequence[ScheduledParams], sessions: pd.DatetimeIndex,
) -> tuple[list[ScheduledParams], pd.Timestamp]:
    """Make every fold's locked config active one session before its OOS window.

    Monthly engines decide at a month-end close and execute on the following
    session.  Starting the simulation on the first OOS date otherwise leaves
    the entire first OOS month in cash.  The prior session uses parameters
    already selected from training data, and callers discard its NAV row.
    """
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    calendar = pd.DatetimeIndex(sessions).normalize().unique().sort_values()
    active_starts: list[pd.Timestamp] = []
    for item in schedule:
        prior = calendar[calendar < pd.Timestamp(item.test_start)]
        if len(prior) == 0:
            raise ValueError("continuous OOS run needs one pre-OOS decision session per fold")
        active_starts.append(pd.Timestamp(prior[-1]))
    if len(set(active_starts)) != len(active_starts):
        raise ValueError("OOS folds do not have distinct prior decision sessions")

    seeded: list[ScheduledParams] = []
    for position, (item, active_start) in enumerate(zip(schedule, active_starts)):
        if position + 1 < len(active_starts):
            before_next = calendar[calendar < active_starts[position + 1]]
            if len(before_next) == 0:
                raise ValueError("continuous OOS schedule cannot partition decision sessions")
            active_end = pd.Timestamp(before_next[-1])
        else:
            active_end = pd.Timestamp(item.test_end)
        if active_start > active_end:
            raise ValueError("continuous OOS decision window is empty")
        seeded.append(
            ScheduledParams(
                item.params,
                pd.Timestamp(item.test_start),
                pd.Timestamp(item.test_end),
                active_start,
                active_end,
            )
        )
    return seeded, active_starts[0]


class InvalidContinuousNavError(ValueError):
    """A structurally aligned candidate curve is financially unusable."""


def normalize_continuous_oos_curve(
    raw_nav: pd.Series,
    decision_start: pd.Timestamp,
    expected_sessions: pd.DatetimeIndex,
) -> tuple[pd.Series, dict[str, Any]]:
    """Validate a seeded live curve and publish it in one dimensionless NAV unit.

    ``decision_start`` is the hidden pre-OOS session used to form the first
    target. Its NAV is the only valid unit baseline: dedicated simulators may
    return rupees while the portfolio engine returns a 1.0-based curve.

    The seed row is never published. The first visible row is anchored at 1.0
    and all later rows retain their seed-normalized levels. This deliberately
    moves any first-fill friction from the hidden row into the first published
    return, so total and first-fold performance include initial purchase costs
    without exposing a pre-OOS observation.
    """
    series = pd.Series(raw_nav).sort_index()
    if not series.index.is_unique:
        raise ValueError("continuous OOS run returned duplicate session rows")
    expected = pd.DatetimeIndex(expected_sessions).sort_values().unique()
    required = pd.DatetimeIndex([pd.Timestamp(decision_start)]).append(expected)
    if not series.index.equals(required):
        missing = required.difference(series.index)
        extra = series.index.difference(required)
        raise ValueError(
            "continuous OOS run does not cover the exact seeded session grid "
            f"(missing={len(missing)}, extra={len(extra)})"
        )
    values = pd.to_numeric(series, errors="coerce")
    if not np.isfinite(values.to_numpy(dtype=float)).all() or bool((values < 0.0).any()):
        raise InvalidContinuousNavError(
            "continuous OOS run returned negative or non-finite NAV"
        )
    baseline = float(values.loc[pd.Timestamp(decision_start)])
    if not np.isfinite(baseline) or baseline <= 0.0:
        raise InvalidContinuousNavError(
            "continuous OOS hidden seed NAV must be finite and positive"
        )

    normalized = values / baseline
    visible = normalized.loc[expected].copy()
    first_level = float(visible.iloc[0])
    visible.iloc[0] = 1.0
    visible.name = "nav"
    return visible, {
        "method": "divide entire seeded curve by hidden prior-session NAV",
        "hidden_seed_date": str(pd.Timestamp(decision_start).date()),
        "hidden_seed_nav_raw": baseline,
        "first_visible_seed_normalized_nav_before_anchor": first_level,
        "published_first_nav": 1.0,
        "seed_row_published": False,
        "initial_purchase_cost_treatment": (
            "first visible row is anchored at 1.0; subsequent seed-normalized levels "
            "therefore charge first-fill friction in the first published return and "
            "retain it in first-fold and total performance"
        ),
    }


# --------------------------------------------------------------------------- #
# grid parsing
# --------------------------------------------------------------------------- #
def parse_axes(text: str, axes: Sequence[str]) -> dict[str, list[str]]:
    """``'a=1,2;b=3'`` -> ``{'a': ['1','2'], 'b': ['3']}``, all axes required.

    Values stay strings; the family casts them, because only the family knows
    whether an axis is an int, a float or a flag.
    """
    parsed: dict[str, list[str]] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        parsed[name.strip()] = [v.strip() for v in values.split(",") if v.strip()]
    unknown = set(parsed) - set(axes)
    if unknown:
        raise ValueError(f"unknown grid axes: {sorted(unknown)}")
    missing = set(axes) - set(parsed)
    if missing:
        raise ValueError(f"grid is missing axes: {sorted(missing)}")
    empty = [a for a in axes if not parsed[a]]
    if empty:
        raise ValueError(f"grid axes with no values: {empty}")
    return parsed


def parse_bool(text: str) -> bool:
    lowered = text.strip().lower()
    if lowered in {"true", "1", "yes", "y", "t"}:
        return True
    if lowered in {"false", "0", "no", "n", "f"}:
        return False
    raise ValueError(f"cannot read {text!r} as a boolean")


# --------------------------------------------------------------------------- #
# arguments and data
# --------------------------------------------------------------------------- #
def add_common_args(
    p: argparse.ArgumentParser, *, default_grid: str, default_rebalance: str = "monthly"
) -> argparse.ArgumentParser:
    """Every knob of the shared protocol, with the leaderboard's defaults."""
    p.add_argument("--grid", default=default_grid)
    p.add_argument(
        "--universe",
        choices=DEDICATED_UNIVERSES,
        default=PIT_UNIVERSE,
        help=(
            "official point-in-time Nifty 500 by default; top500/top750/top1000 "
            "use causal liquidity ranks from the canonical all-market generation"
        ),
    )
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01",
                   help="prices loaded from here so 2014 signals have full lookbacks")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default=default_rebalance)
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument(
        "--min-history-days", type=int, default=1,
        help=("minimum observed closes required before a security can enter; "
              "strategy runners pin this to their longest feature warm-up"),
    )
    p.add_argument("--glitch-filter", action=argparse.BooleanOptionalAction, default=False,
                   help="rejected for honest WF; repair point-in-time source data instead")
    p.add_argument(
        "--causal-glitch-filter",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="quarantine a symbol only on/after its first observed scale jump",
    )
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument(
        "--legacy-pit-prices", action="store_true",
        help="reproduce old PIT/equities CSV prices (legacy diagnostic only)",
    )
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    return p


@dataclass(frozen=True)
class Context:
    """The panel, universe and fold layout every family in this study shares."""

    store: OhlcvStore
    universe: Any
    sessions: pd.DatetimeIndex
    folds: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]]
    settings: RunSettings
    coverage: dict[str, Any]
    glitch_dropped: list[str]
    benchmark_close: pd.Series | None = None
    universe_name: str = PIT_UNIVERSE
    input_paths: tuple[Path, ...] = ()


def with_data_inputs(ctx: Context, *paths: Path | str) -> Context:
    """Return ``ctx`` with material strategy-specific data inputs registered."""
    return replace(ctx, input_paths=_unique_paths((*ctx.input_paths, *paths)))


ExtraFrames = Callable[[OhlcvStore], dict[str, pd.DataFrame]]


def align_extra_frames_to_equity_calendar(
    frames: dict[str, pd.DataFrame], equity_calendar: pd.DatetimeIndex
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    """Drop non-equity sessions from external sleeves without filling prices.

    NSE ETFs can print on a special session absent from the canonical equity
    universe (GOLDBEES has seven such observations in the current history).
    Keeping those rows would shift positional equity lookbacks. Dropping them
    is return-safe for price-level backtests: the next common-session close
    already contains the cumulative move since the prior common close.
    """
    calendar = pd.DatetimeIndex(equity_calendar).sort_values().unique()
    aligned: dict[str, pd.DataFrame] = {}
    report: dict[str, dict[str, Any]] = {}
    for symbol, source in frames.items():
        frame = source.copy().sort_index()
        source_index = pd.DatetimeIndex(frame.index)
        off_grid = source_index.difference(calendar)
        common = source_index.intersection(calendar)
        if common.empty:
            raise ValueError(f"{symbol} has no observations on the equity trading calendar")
        aligned[symbol] = frame.loc[common]
        report[symbol] = {
            "source_bars": int(len(frame)),
            "aligned_bars": int(len(common)),
            "off_grid_bars_dropped": int(len(off_grid)),
            "off_grid_dates": [str(date.date()) for date in off_grid],
            "off_grid_first_date": str(off_grid[0].date()) if len(off_grid) else None,
            "off_grid_last_date": str(off_grid[-1].date()) if len(off_grid) else None,
            "alignment_rule": (
                "external price observations not on the equity session grid are dropped; "
                "the next common-session close preserves cumulative price return"
            ),
        }
    return aligned, report


def build_context(args: argparse.Namespace, extra_frames: ExtraFrames | None = None) -> Context:
    """Load canonical adjusted prices, apply the requested causal universe, lay out folds.

    ``extra_frames`` lets a family add non-member instruments (the gold ETF) to
    the price store. They are added before the universe is built, so they never
    enter the eligible set - a strategy can hold them only by naming them
    explicitly in its weights.
    """
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)
    universe_name = str(getattr(args, "universe", PIT_UNIVERSE))
    membership = None
    input_paths: tuple[Path, ...]
    if universe_name == PIT_UNIVERSE:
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
        universe = None
        price_source = (
            f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24"
            if args.legacy_pit_prices
            else str(coverage.get("price_path") or "data/db/all_market_adjusted.parquet")
        )
        input_paths = (
            (PIT_MEMBERSHIP_PARQUET, PIT_PRICE_DIR, EQUITIES_CSV_DIR, INDEX_ASSET_PARQUET)
            if args.legacy_pit_prices
            else (PIT_MEMBERSHIP_PARQUET, ADJUSTED_PARQUET, INDEX_ASSET_PARQUET)
        )
    else:
        if args.legacy_pit_prices:
            raise ValueError("--legacy-pit-prices applies only to --universe nifty500")
        bundle = get_universe_loader(
            universe_name,
            args.train_start,
            args.end,
            min_turnover_cr=args.min_turnover_cr,
            turnover_window=args.turnover_window,
            min_history_days=args.min_history_days,
            verbose=True,
        )
        store = bundle.store
        universe = bundle.universe
        price_source = bundle.price_source
        coverage = dict(bundle.coverage)
        input_paths = (*bundle.input_paths, INDEX_ASSET_PARQUET)

    coverage = {
        **coverage,
        "universe_name": universe_name,
        "price_path": price_source,
        "min_history_days": int(args.min_history_days),
        "data_generation_id": (
            None if args.legacy_pit_prices else DATA_GENERATION.generation_id
        ),
        "data_manifest_sha256": (
            None if args.legacy_pit_prices else DATA_GENERATION.manifest_sha256
        ),
        "data_generation_legacy": (
            None if args.legacy_pit_prices else DATA_GENERATION.legacy
        ),
    }

    dropped: list[str] = []
    causal_glitch_filter = bool(getattr(args, "causal_glitch_filter", False))
    glitch_threshold_pct = float(getattr(args, "glitch_threshold_pct", 50.0))
    if args.glitch_filter and causal_glitch_filter:
        raise ValueError("choose either whole-window or causal glitch filtering, not both")
    if args.glitch_filter:
        raise ValueError(
            "--glitch-filter is non-causal in a walk-forward: it scans through --end "
            "and removes future-flagged symbols from earlier folds. Repair the source "
            "data point-in-time, or leave the filter disabled."
        )

    if extra_frames is not None:
        equity_calendar = store.calendar()
        frames = {s: store.frame(s) for s in store.symbols}
        identities = store.identity_by_symbol
        aligned_extras, alignment = align_extra_frames_to_equity_calendar(
            extra_frames(store), equity_calendar
        )
        for symbol, frame in aligned_extras.items():
            frames[symbol] = frame
            identities[symbol] = symbol
            note = alignment[symbol]
            if note["off_grid_bars_dropped"]:
                print(
                    f"  {symbol}: dropped {note['off_grid_bars_dropped']} off-grid "
                    f"special-session bars ({note['off_grid_first_date']} -> "
                    f"{note['off_grid_last_date']}); equity calendar unchanged"
                )
        store = OhlcvStore(
            frames,
            normalize=False,
            identity_by_symbol=identities,
            session_index=equity_calendar,
        )
        if not store.calendar().equals(equity_calendar):
            raise ValueError("adding the extra instruments changed the trading calendar")
        coverage = {**coverage, "extra_frame_alignment": alignment}

    if membership is not None:
        universe = Universe(
            store,
            UniverseSpec(
                pit_nifty500=True,
                min_turnover_cr=args.min_turnover_cr,
                turnover_window=args.turnover_window,
                min_history_days=args.min_history_days,
            ),
            membership=membership,
        )
    if universe is None:  # pragma: no cover - both loader branches assign it
        raise RuntimeError(f"{universe_name}: universe loader returned no eligibility gate")
    if causal_glitch_filter:
        universe = CausalGlitchUniverse(
            universe, store, glitch_threshold_pct / 100.0
        )
        events = universe.glitch_events
        coverage = {
            **coverage,
            "glitch_filter_mode": "causal",
            "glitch_threshold_pct": glitch_threshold_pct,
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

    return Context(
        store=store,
        universe=universe,
        sessions=sessions,
        folds=fold_edges(sessions, args.first_test_start, args.test_months),
        settings=RunSettings(
            rebalance=args.rebalance,
            cost_model=args.cost_model,
            cost_bps=args.cost_bps,
            slippage_bps=args.slippage_bps,
            capital=args.capital,
        ),
        coverage=coverage,
        glitch_dropped=dropped,
        benchmark_close=load_index("NIFTY500")["close"],
        universe_name=universe_name,
        input_paths=_unique_paths(input_paths),
    )


def metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    try:
        return float(performance_metrics(nav).get(name, float("nan")))
    except (ValueError, FloatingPointError, OverflowError):
        # Candidate training/reference curves are search inputs, not published
        # OOS output. One ruined or non-finite candidate must not abort the
        # entire grid after the live OOS schedule has completed; the selector
        # skips it and still fails closed when no valid candidate remains.
        return float("nan")


# --------------------------------------------------------------------------- #
# the fold loop
# --------------------------------------------------------------------------- #
RunCombo = Callable[[Params, pd.Timestamp, pd.Timestamp], pd.Series]


def metric_selector(
    select_by: str, tie_break: Callable[[Params], float] = lambda _params: 0.0
) -> Selector:
    """The historical objective: maximise one train metric, break ties by ``tie_break``."""

    def select(candidates: Sequence[tuple[Params, pd.Series]]) -> Choice:
        scored = [
            (value, params)
            for params, nav in candidates
            if np.isfinite(value := metric(nav, select_by))
        ]
        if not scored:
            raise ValueError(
                f"no parameter candidate has a finite training {select_by}; "
                "the fold cannot select a strategy"
            )
        value, best = max(scored, key=lambda item: (item[0], tie_break(item[1])))
        spread = [v for v, _ in scored]
        return Choice(best, value, {"train_worst": round(min(spread), 3)})

    return select


def walk_forward(
    ctx: Context,
    args: argparse.Namespace,
    *,
    strategy: str,
    combos: Sequence[Params],
    run: RunCombo,
    param_fields: dict[str, Callable[[Params], Any]],
    run_schedule: RunSchedule | None = None,
    tie_break: Callable[[Params], float] = lambda _params: 0.0,
    selector: Selector | None = None,
    select_label: str | None = None,
    extra_summary: dict[str, Any] | Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the blind walk-forward and write the standard contract outputs.

    ``run(params, start, end)`` returns a daily NAV. ``param_fields`` names the
    parameter axes for the fold table and the stability block. ``tie_break``
    breaks equal train scores; higher wins, and every family here points it at
    the less concentrated book. ``extra_summary`` may be a callable when the
    fields it reports are only known once the run has populated a cache.

    ``selector`` replaces the objective a fold is chosen by. It sees every
    combo's train NAV and returns the winner, so an objective can be a
    constrained one (maximise CAGR subject to a drawdown cap) rather than a
    single metric. It defaults to ``metric_selector(args.select_by)``, which is
    exactly what this loop did before the hook existed, so every family that
    does not pass one is numerically unchanged. ``select_label`` names the
    objective in the fold table and the summary; it defaults to
    ``args.select_by``.
    """
    if not combos:
        raise ValueError("no parameter combos to search")
    causal_glitch_filter = bool(getattr(args, "causal_glitch_filter", False))
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)
    if ctx.glitch_dropped:
        raise ValueError(
            "walk-forward context contains symbols removed by a full-window glitch scan; "
            "repair source data point-in-time instead of leaking future flags backward"
        )
    started = time.time()
    select_by = select_label or args.select_by
    choose = selector if selector is not None else metric_selector(args.select_by, tie_break)
    print(f"{len(combos)} parameter combos x {len(ctx.folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests, "
          f"objective {select_by})")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[ScheduledParams] = []
    for i, (train_start, test_start, test_end) in enumerate(ctx.folds, 1):
        train_end = test_start - pd.Timedelta(days=1)
        candidates = [(params, run(params, train_start, train_end)) for params in combos]
        choice = choose(candidates)
        best, best_value = choice.params, choice.value
        row: dict[str, Any] = {
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str(train_end.date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            **fold_metadata(ctx.sessions, test_start, test_end, args.test_months),
        }
        for name, extract in param_fields.items():
            row[f"chosen_{name}"] = extract(best)
        row[f"train_{select_by}"] = round(best_value, 3)
        row[f"train_{select_by}_worst"] = choice.notes.pop("train_worst", None)
        row.update(choice.notes)
        fold_rows.append(row)
        schedule.append(ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(ctx.folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {select_by} {best_value:.2f})")

    oos_normalization: dict[str, Any] | None = None
    reference_decision_start: pd.Timestamp | None = None
    reference_sessions: pd.DatetimeIndex | None = None
    if run_schedule is None:
        # Kept only so older, explicitly diagnostic studies continue to run while
        # strategy drivers migrate to the continuous contract.  This mode must not
        # be presented as a live/OOS execution curve: it restarts portfolio and
        # callback state at every fold boundary.
        oos_pieces = [run(item.params, item.test_start, item.test_end) for item in schedule]
        stitched = stitch(oos_pieces)
        execution_mode = "fold-restart-diagnostic"
        print(
            "WARNING: no run_schedule supplied; OOS output restarts at every fold "
            "and is a diagnostic, not a live walk-forward curve"
        )
    else:
        execution_schedule, decision_start = seed_first_oos_decision(schedule, ctx.sessions)
        raw_stitched = pd.Series(
            run_schedule(execution_schedule, decision_start, schedule[-1].test_end)
        ).sort_index()
        expected = ctx.sessions[
            (ctx.sessions >= schedule[0].test_start) & (ctx.sessions <= schedule[-1].test_end)
        ]
        stitched, oos_normalization = normalize_continuous_oos_curve(
            raw_stitched, decision_start, expected
        )
        reference_decision_start = decision_start
        reference_sessions = expected
        execution_mode = "continuous-live"

    for row, item in zip(fold_rows, schedule):
        oos_nav = _continuous_fold_nav(stitched, item.test_start, item.test_end)
        oos_return = float(oos_nav.iloc[-1] / oos_nav.iloc[0] - 1.0)
        row["oos_return_pct"] = round(oos_return * 100.0, 2)
        row["oos_max_drawdown_pct"] = round(metric(oos_nav, "max_drawdown_pct"), 2)
        print(f"  fold {row['fold']}/{len(ctx.folds)} OOS "
              f"{oos_return * 100:+.1f}%")
    args.out.mkdir(parents=True, exist_ok=True)

    reference: dict[str, Any] | None = None
    if args.full_reference:
        print("hindsight reference: best fixed parameters over the identical OOS dates")
        # Same objective as the folds, so the honesty gap compares like with like.
        full_candidates: list[tuple[Params, pd.Series]] = []
        rejected_reference_candidates: list[dict[str, str]] = []
        for params in combos:
            candidate_start = reference_decision_start or pd.Timestamp(stitched.index[0])
            candidate = pd.Series(
                run(params, candidate_start, pd.Timestamp(stitched.index[-1]))
            ).sort_index()
            if reference_decision_start is not None:
                if reference_sessions is None:  # pragma: no cover - assigned together
                    raise RuntimeError("live reference is missing its OOS session grid")
                try:
                    candidate, _ = normalize_continuous_oos_curve(
                        candidate, reference_decision_start, reference_sessions
                    )
                except InvalidContinuousNavError as exc:
                    rejected_reference_candidates.append({
                        "params": params.label,
                        "reason": str(exc),
                    })
                    print(f"  skipped ruined fixed candidate {params.label}: {exc}")
                    continue
            full_candidates.append((params, candidate))
        if not full_candidates:
            raise ValueError(
                "every full-period fixed reference candidate returned an invalid NAV; "
                f"rejected={rejected_reference_candidates}"
            )
        full_choice = choose(full_candidates)
        params_full = full_choice.params
        nav_full = next(nav for params, nav in full_candidates if params is params_full)
        reference = {
            "note": "in-sample: fixed parameters picked with full knowledge of the identical OOS dates",
            "params": params_full.as_dict(),
            "start": str(nav_full.index[0].date()),
            "end": str(nav_full.index[-1].date()),
            "n_invalid_candidates_excluded": len(rejected_reference_candidates),
            "invalid_candidates_excluded": rejected_reference_candidates,
            **_round_metrics(nav_full),
        }
        print(f"  {params_full.label}: CAGR {reference['cagr_pct']}%  "
              f"Sharpe {reference['sharpe']}  MaxDD {reference['max_drawdown_pct']}%")
        _write_curve(nav_full, args.out / "full_period_reference_curve.csv")

    _write_curve(stitched, args.out / "equity_curve.csv")
    benchmark = _write_benchmark(ctx.benchmark_close, stitched, args.out)

    subslice = stitched.loc[pd.Timestamp(args.subslice_start):]
    chosen = pd.DataFrame(fold_rows)
    complete = chosen.loc[chosen["is_complete"].astype(bool)]
    stability: dict[str, Any] = {
        "distinct_combos_chosen": int(
            complete[[f"chosen_{n}" for n in param_fields]].drop_duplicates().shape[0]
        ),
        "n_complete_folds": int(len(complete)),
        "n_partial_folds_excluded": int(len(chosen) - len(complete)),
    }
    for name in param_fields:
        stability[f"{name}_values"] = sorted(
            {_jsonable(v) for v in complete[f"chosen_{name}"]}, key=str
        )
    complete_hit_rate = (
        round(float((complete["oos_return_pct"] > 0.0).mean() * 100.0), 1)
        if len(complete)
        else None
    )
    provenance = dedicated_run_provenance(ctx)

    summary: dict[str, Any] = {
        "strategy": strategy,
        "mode": "portfolio-walkforward",
        "research_label": DEFAULT_PROTOCOL.historical_label,
        "research_protocol": protocol_metadata(),
        "start": str(stitched.index[0].date()),
        "end": str(stitched.index[-1].date()),
        "universe": getattr(ctx.universe, "label", ctx.universe_name),
        "universe_name": ctx.universe_name,
        "price_source": ctx.coverage.get("price_path"),
        "data_generation_id": ctx.coverage.get("data_generation_id"),
        "data_manifest_sha256": ctx.coverage.get("data_manifest_sha256"),
        "data_generation_legacy": ctx.coverage.get("data_generation_legacy"),
        "provenance": provenance,
        "data_posture": (
            "legacy-diagnostic" if ctx.coverage.get("legacy_pit_prices") else "canonical"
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
        "n_folds": len(ctx.folds),
        "n_complete_folds": int(chosen["is_complete"].sum()),
        "n_partial_folds": int((~chosen["is_complete"].astype(bool)).sum()),
        "oos_execution": execution_mode,
        "oos_normalization": oos_normalization,
        "execution_claim": (
            "continuous-live" if execution_mode == "continuous-live"
            else "fold-restart diagnostic; not a live execution curve"
        ),
        "grid": args.grid,
        "select_by": select_by,
        "train_start": args.train_start,
        "first_test_start": args.first_test_start,
        "test_months": args.test_months,
        "glitch_filter": bool(args.glitch_filter or causal_glitch_filter),
        "glitch_filter_mode": (
            "causal"
            if causal_glitch_filter
            else "whole_window"
            if args.glitch_filter
            else "off"
        ),
        "n_glitch_dropped": len(ctx.glitch_dropped),
        "n_glitch_quarantined": int(ctx.coverage.get("causal_glitch_events", 0)),
        "extra_frame_alignment": ctx.coverage.get("extra_frame_alignment", {}),
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"],
             **{n: _jsonable(r[f"chosen_{n}"]) for n in param_fields}}
            for r in fold_rows
        ],
        "param_stability": stability,
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_hit_rate_pct": complete_hit_rate,
        "oos_complete_fold_hit_rate_pct": complete_hit_rate,
        "uncertainty": _uncertainty_summary(stitched, complete),
        **_round_metrics(stitched),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            **_round_metrics(subslice),
        },
        "full_period_reference": reference,
        "benchmark": benchmark,
        **(extra_summary() if callable(extra_summary) else (extra_summary or {})),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, default=_jsonable))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows,
                    "coverage": ctx.coverage, "glitch_dropped": ctx.glitch_dropped,
                    "universe_name": ctx.universe_name,
                    "universe": getattr(ctx.universe, "label", ctx.universe_name),
                    "price_source": ctx.coverage.get("price_path"),
                    "data_generation_id": ctx.coverage.get("data_generation_id"),
                    "data_manifest_sha256": ctx.coverage.get("data_manifest_sha256"),
                    "data_generation_legacy": ctx.coverage.get("data_generation_legacy"),
                    "provenance": provenance,
                    "oos_execution": execution_mode,
                    "oos_normalization": oos_normalization,
                    "research_protocol": protocol_metadata()},
                   indent=2, default=_jsonable)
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
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return summary


def _continuous_fold_nav(
    nav: pd.Series, test_start: pd.Timestamp, test_end: pd.Timestamp
) -> pd.Series:
    """Fold slice with the prior session prepended as its return baseline."""
    series = pd.Series(nav).dropna().sort_index()
    positions = np.flatnonzero(
        (series.index >= pd.Timestamp(test_start))
        & (series.index <= pd.Timestamp(test_end))
    )
    if len(positions) == 0:
        raise ValueError(f"continuous OOS curve has no sessions in {test_start}..{test_end}")
    first, last = int(positions[0]), int(positions[-1])
    return series.iloc[max(first - 1, 0) : last + 1]


def _uncertainty_summary(nav: pd.Series, complete_folds: pd.DataFrame) -> dict[str, Any]:
    """Small-sample diagnostics, explicitly not a multiple-testing correction."""
    returns = pd.Series(nav).pct_change().dropna()
    sharpe = metric(nav, "sharpe")
    # IID-normal approximation.  It is intentionally labelled: serially
    # correlated strategy returns require a block bootstrap for formal inference.
    sharpe_se = (
        float(np.sqrt((1.0 + 0.5 * sharpe * sharpe) / len(returns)))
        if len(returns) and np.isfinite(sharpe)
        else None
    )
    fold_returns = pd.to_numeric(
        complete_folds.get("oos_return_pct", pd.Series(dtype=float)), errors="coerce"
    ).dropna()
    return {
        "n_daily_returns": int(len(returns)),
        "n_complete_folds": int(len(fold_returns)),
        "complete_fold_return_mean_pct": (
            round(float(fold_returns.mean()), 4) if len(fold_returns) else None
        ),
        "complete_fold_return_std_pct": (
            round(float(fold_returns.std(ddof=1)), 4) if len(fold_returns) > 1 else None
        ),
        "sharpe_se_iid_normal_approx": (
            round(sharpe_se, 6) if sharpe_se is not None else None
        ),
        "multiple_testing_adjustment": None,
        "note": "IID Sharpe SE is descriptive; no family-wise search correction is applied",
    }


def _write_benchmark(
    close: pd.Series | None, nav: pd.Series, out: Path
) -> dict[str, Any] | None:
    if close is None:
        return None
    frame, coverage = benchmark_curve(close, nav.index)
    frame.to_csv(out / "benchmark_curve.csv", index=False)
    bench = pd.Series(frame["nav"].to_numpy(), index=pd.to_datetime(frame["date"])).dropna()
    metrics = _round_metrics(bench)
    strategy_metrics = performance_metrics(nav)
    return {
        "name": "NIFTY500",
        "kind": "price_index",
        **coverage,
        **metrics,
        "excess_cagr_pct": (
            None if metrics["cagr_pct"] is None
            else round(float(strategy_metrics["cagr_pct"]) - float(metrics["cagr_pct"]), 4)
        ),
        "sharpe_difference": (
            None if metrics["sharpe"] is None
            else round(float(strategy_metrics["sharpe"]) - float(metrics["sharpe"]), 4)
        ),
    }


def _write_curve(nav: pd.Series, path: Path) -> None:
    curve = nav.rename_axis("date").reset_index()
    curve.columns = ["date", "nav"]
    curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
    curve.to_csv(path, index=False)


def _jsonable(value: Any) -> Any:
    """numpy scalars out of a DataFrame column are not JSON-serialisable."""
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    return value
