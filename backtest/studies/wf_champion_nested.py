#!/usr/bin/env python3
"""Jointly select the mom-lowvol equity book and gold weight in each OOS fold.

The older champion blend studies froze the equity sleeve at top-8 / median and
searched only the overlay.  This driver offers the full Cartesian product of
``top_n``, ``vol_split`` and ``gold_w`` to every expanding training window, locks
one joint choice before the corresponding blind window, and executes the chosen
schedule continuously.  No fold gets to borrow the modal equity winner from a
later fold.

Defaults use the canonical survivorship-free 1994-2026 database through its
causal ``top500`` liquidity-band universe.  The default 2016 training / 2018
test boundary is retained only to compare with the existing all-market study;
the loader still retains all available pre-start history for warm-up.

Example::

    python3 studies/wf_champion_nested.py \
        --out outputs/wf_champion_nested_top500
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Sequence

import pandas as pd

import _bootstrap  # noqa: E402, F401 -- puts backtest/ and studies/ on sys.path

import wf_family  # noqa: E402
from artifact_contract import finalize_staged_run_v2  # noqa: E402
from all_market_data import (  # noqa: E402
    ADJUSTED_PARQUET,
    AllMarketUniverse,
    band_turnover_floor,
)
from data_api import DATA_DIR, OhlcvStore, load_ohlcv_csv  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from pipeline.data import get_universe_loader  # noqa: E402
from pipeline.publication import atomic_run_directory  # noqa: E402
from wf_csmom_variants import (  # noqa: E402
    VOL_SPLITS,
    FeatureCache,
    MomLowVolParams,
    mom_lowvol_weights,
)
from wf_family import Context, ScheduledParams  # noqa: E402
from wf_ram15 import RunSettings, fold_edges  # noqa: E402


UNIVERSE: Final[str] = "top500"
GOLD: Final[str] = "GOLDBEES"
OVERLAY_DIR: Final[Path] = DATA_DIR / "overlays"
MIN_ETF_SESSIONS: Final[int] = 20
AXES: Final[tuple[str, ...]] = ("top_n", "vol_split", "gold_w")
DEFAULT_GRID: Final[str] = (
    "top_n=8,15,25;vol_split=median,tercile;gold_w=0.0,0.2,0.3,0.4,0.5,0.6"
)
DEFAULT_CANDIDATE_WORKERS: Final[int] = max(1, min(6, os.cpu_count() or 1))


# The parallel path deliberately uses ``fork``: the 3+ GiB canonical store and
# the precomputed feature cache stay read-only and are therefore shared by
# copy-on-write.  Passing either object through a spawn queue would duplicate
# both the startup time and memory.  These globals are populated immediately
# before the pool is created and cleared as soon as the ordered results return.
_FORK_CANDIDATE_STATE: tuple[
    Context, FeatureCache, pd.Timestamp, pd.Timestamp, pd.Timestamp
] | None = None


@dataclass(frozen=True)
class JointParams:
    """One jointly selected equity-book and overlay allocation."""

    top_n: int
    vol_split: str
    gold_w: float

    def __post_init__(self) -> None:
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")
        if self.vol_split not in VOL_SPLITS:
            raise ValueError(f"vol_split must be one of {sorted(VOL_SPLITS)}")
        if not 0.0 <= self.gold_w < 1.0:
            raise ValueError("gold_w must be in [0, 1)")

    @property
    def equity(self) -> MomLowVolParams:
        return MomLowVolParams(top_n=self.top_n, vol_split=self.vol_split)

    @property
    def label(self) -> str:
        return f"n{self.top_n}_{self.vol_split}_gold{self.gold_w:g}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "top_n": int(self.top_n),
            "vol_split": self.vol_split,
            "gold_w": float(self.gold_w),
        }


def parse_grid(text: str) -> list[JointParams]:
    """Parse the complete joint grid; no equity axis is frozen or filled later."""
    axes = wf_family.parse_axes(text, AXES)
    return [
        JointParams(top_n=int(n), vol_split=split, gold_w=float(gold))
        for n in axes["top_n"]
        for split in axes["vol_split"]
        for gold in axes["gold_w"]
    ]


def combine_sleeves(
    equity: pd.Series,
    gold_w: float,
    *,
    gold_is_tradable: bool,
) -> pd.Series:
    """Scale an already cash-aware equity book and add the constant gold sleeve.

    ``mom_lowvol_weights`` uses ``1 / top_n`` per available name, so a short book
    deliberately leaves cash.  Scaling that series preserves the shortfall; gold
    is never increased to compensate.  Before the ETF is seasoned the intended
    gold allocation is reassigned to equity, matching ``wf_gold_overlay``.
    """
    effective_gold = float(gold_w) if gold_is_tradable else 0.0
    weights = (pd.Series(equity, dtype=float) * (1.0 - effective_gold)).copy()
    if effective_gold > 0.0:
        weights.loc[GOLD] = weights.get(GOLD, 0.0) + effective_gold
    return weights[weights > 0.0]


def joint_weight_fn(
    params: JointParams,
    cache: FeatureCache,
    gold_tradable_from: pd.Timestamp,
):
    """Stateless mom-lowvol book plus a fixed gold allocation."""

    def weight_fn(view: MarketView) -> pd.Series:
        features = cache.features(view)
        equity = (
            pd.Series(dtype=float)
            if features.empty
            else mom_lowvol_weights(features, params.equity)
        )
        return combine_sleeves(
            equity,
            params.gold_w,
            gold_is_tradable=view.as_of >= gold_tradable_from,
        )

    return weight_fn


def scheduled_params(
    schedule: Sequence[ScheduledParams], as_of: pd.Timestamp
) -> JointParams:
    """Return the one fold-locked joint choice governing ``as_of``."""
    date = pd.Timestamp(as_of)
    matches = [
        item.params for item in schedule
        if item.active_start <= date <= item.active_end
    ]
    if len(matches) != 1:
        raise ValueError(f"expected one scheduled champion combo on {date.date()}, got {len(matches)}")
    chosen = matches[0]
    if not isinstance(chosen, JointParams):
        raise TypeError(f"scheduled params must be JointParams, got {type(chosen).__name__}")
    return chosen


def scheduled_weight_fn(
    schedule: Sequence[ScheduledParams],
    cache: FeatureCache,
    gold_tradable_from: pd.Timestamp,
):
    """One continuous callback whose parameters switch only at fold boundaries."""

    def weight_fn(view: MarketView) -> pd.Series:
        params = scheduled_params(schedule, view.as_of)
        return joint_weight_fn(params, cache, gold_tradable_from)(view)

    return weight_fn


def _gold_frame(
    equity_calendar: pd.DatetimeIndex, end: pd.Timestamp | str
) -> tuple[pd.DataFrame, pd.Timestamp, dict[str, Any]]:
    """Gold bars restricted to the equity calendar plus its true seasoning date."""
    overlay = load_ohlcv_csv([GOLD], end=end, directory=OVERLAY_DIR).frame(GOLD)
    aligned_frames, report = wf_family.align_extra_frames_to_equity_calendar(
        {GOLD: overlay}, equity_calendar
    )
    aligned = aligned_frames[GOLD]
    if len(aligned) < MIN_ETF_SESSIONS:
        raise ValueError(f"{GOLD} has only {len(aligned)} aligned bars; too few to trade")
    tradable_from = pd.Timestamp(aligned.index[MIN_ETF_SESSIONS - 1])
    return aligned, tradable_from, report[GOLD]


def build_context(args: argparse.Namespace) -> tuple[Context, pd.Timestamp, AllMarketUniverse]:
    """Canonical all-market top-500 context, augmented with non-member gold."""
    bundle = get_universe_loader(
        UNIVERSE,
        start=args.train_start,
        end=args.end,
        min_turnover_cr=args.min_turnover_cr,
        turnover_window=args.turnover_window,
        min_history_days=280,
        glitch_filter=False,
    )
    equity_store = bundle.store
    gate = bundle.universe
    equity_calendar = equity_store.calendar()
    gold, tradable_from, gold_alignment = _gold_frame(equity_calendar, args.end)
    frames = {symbol: equity_store.frame(symbol) for symbol in equity_store.symbols}
    frames[GOLD] = gold
    identities = equity_store.identity_by_symbol
    identities[GOLD] = GOLD
    store = OhlcvStore(
        frames,
        normalize=False,
        required_price_columns=("close",),
        identity_by_symbol=identities,
        session_index=equity_calendar,
    )
    if not store.calendar().equals(equity_calendar):
        raise ValueError("adding GOLDBEES changed the all-market trading calendar")

    sessions = bundle.sessions
    settings = RunSettings(
        rebalance=args.rebalance,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
    )
    ctx = Context(
        store=store,
        universe=gate,  # type: ignore[arg-type] -- AllMarketUniverse is the documented adapter
        sessions=sessions,
        folds=fold_edges(sessions, args.first_test_start, args.test_months),
        settings=settings,
        coverage={
            **bundle.coverage,
            "symbols": len(equity_store),
            "sessions": len(sessions),
            "extra_frame_alignment": {GOLD: gold_alignment},
        },
        glitch_dropped=[],
    )
    return ctx, tradable_from, gate


def _run(
    ctx: Context,
    params: JointParams,
    cache: FeatureCache,
    tradable_from: pd.Timestamp,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Series:
    cfg = PortfolioConfig(
        strategy=f"champion_nested_{params.label}",
        rebalance=ctx.settings.rebalance,
        top_n=params.top_n,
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
        weight_fn=joint_weight_fn(params, cache, tradable_from),
        universe=ctx.universe,
        universe_label=f"{UNIVERSE}_all_market_wf+{GOLD}",
        declared_external_assets=(GOLD,),
    )
    return pd.Series(result.nav)


def _run_schedule(
    ctx: Context,
    schedule: Sequence[ScheduledParams],
    cache: FeatureCache,
    tradable_from: pd.Timestamp,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.Series:
    max_top_n = max(int(item.params.top_n) for item in schedule)  # type: ignore[attr-defined]
    cfg = PortfolioConfig(
        strategy="champion_nested_continuous_oos",
        rebalance=ctx.settings.rebalance,
        top_n=max_top_n,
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
        weight_fn=scheduled_weight_fn(schedule, cache, tradable_from),
        universe=ctx.universe,
        universe_label=f"{UNIVERSE}_all_market_wf+{GOLD}",
        declared_external_assets=(GOLD,),
    )
    return pd.Series(result.nav)


def _fork_candidate_worker(
    indexed_params: tuple[int, JointParams],
) -> tuple[int, JointParams, pd.Series]:
    """Run one fixed candidate from an inherited read-only fork snapshot."""
    if _FORK_CANDIDATE_STATE is None:
        raise RuntimeError("fork candidate state was not initialized")
    index, params = indexed_params
    ctx, cache, tradable_from, start, end = _FORK_CANDIDATE_STATE
    misses_before = cache.misses
    curve = _run(ctx, params, cache, tradable_from, start, end)
    if cache.misses != misses_before:
        raise RuntimeError(
            f"parallel candidate {params.label} computed a new feature date; "
            "the parent must precompute the complete feature cache before forking"
        )
    return index, params, curve


def build_candidate_prefix_curves(
    ctx: Context,
    combos: Sequence[JointParams],
    cache: FeatureCache,
    tradable_from: pd.Timestamp,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    workers: int,
) -> dict[JointParams, pd.Series]:
    """Compute fixed candidates once, optionally in deterministic fork workers.

    The first candidate is run in the parent.  Besides producing a useful
    result, that pass fills every rebalance-date feature in ``cache``.  Forked
    workers then share the complete cache and canonical store copy-on-write.
    ``Pool.map`` and the explicit integer index preserve the original grid
    order regardless of worker completion order.
    """
    ordered = list(combos)
    if not ordered:
        raise ValueError("at least one joint candidate is required")
    if workers < 1:
        raise ValueError("candidate workers must be >= 1")

    start = pd.Timestamp(start)
    end = pd.Timestamp(end)
    first = ordered[0]
    curves: list[tuple[int, JointParams, pd.Series]] = [
        (0, first, _run(ctx, first, cache, tradable_from, start, end))
    ]
    remaining = list(enumerate(ordered[1:], start=1))
    effective_workers = min(int(workers), len(remaining))
    if effective_workers <= 1:
        curves.extend(
            (index, params, _run(ctx, params, cache, tradable_from, start, end))
            for index, params in remaining
        )
    else:
        if "fork" not in mp.get_all_start_methods():
            raise RuntimeError(
                "parallel candidate evaluation requires the POSIX fork start method; "
                "rerun with --candidate-workers 1 on this platform"
            )
        global _FORK_CANDIDATE_STATE
        _FORK_CANDIDATE_STATE = (ctx, cache, tradable_from, start, end)
        try:
            with mp.get_context("fork").Pool(processes=effective_workers) as pool:
                curves.extend(pool.map(_fork_candidate_worker, remaining))
        finally:
            _FORK_CANDIDATE_STATE = None

    curves.sort(key=lambda item: item[0])
    if [params for _, params, _ in curves] != ordered:
        raise RuntimeError("parallel candidate results did not preserve grid order")
    return {params: pd.Series(curve).copy() for _, params, curve in curves}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default=DEFAULT_GRID)
    p.add_argument("--train-start", default="2016-01-01")
    p.add_argument("--first-test-start", default="2018-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=wf_family.SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="monthly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument(
        "--candidate-workers",
        type=int,
        default=DEFAULT_CANDIDATE_WORKERS,
        help=(
            "fixed-candidate processes; 1 is serial, values >1 require POSIX fork "
            f"(default: {DEFAULT_CANDIDATE_WORKERS})"
        ),
    )
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(glitch_filter=False)
    return p


def _run_unpublished(args: argparse.Namespace) -> int:
    """Write the study into ``args.out``, which must be a private stage."""
    combos = parse_grid(args.grid)
    started = time.time()
    ctx, tradable_from, gate = build_context(args)
    cache = FeatureCache()
    # Every training fold begins at the same expanding-window origin.  A fixed
    # causal strategy's NAV prefix is identical whether the simulator stops at
    # that fold's train end or continues later, so compute each of the 36 fixed
    # candidates once and slice its prefixes.  This changes 540 redundant
    # simulations (36 x 15) into 36, without using future observations in the
    # selection metric.  Non-prefix calls (the optional hindsight reference)
    # still run from their own requested start and are never served from here.
    prefix_start = pd.Timestamp(ctx.sessions[0])
    prefix_end = pd.Timestamp(ctx.sessions[-1])
    print(f"  {GOLD} tradable from {tradable_from.date()}")
    print(
        f"  candidate execution: 1 parent precompute + "
        f"{min(args.candidate_workers, max(0, len(combos) - 1))} fork workers "
        f"(requested {args.candidate_workers})"
    )
    prefix_curves = build_candidate_prefix_curves(
        ctx,
        combos,
        cache,
        tradable_from,
        prefix_start,
        prefix_end,
        workers=args.candidate_workers,
    )

    def run(params: JointParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        start = pd.Timestamp(start)
        end = pd.Timestamp(end)
        if start != prefix_start:
            return _run(ctx, params, cache, tradable_from, start, end)
        if params not in prefix_curves:
            raise RuntimeError(f"candidate {params.label} was not precomputed")
        result = prefix_curves[params].loc[prefix_start:end]
        if result.empty:
            raise RuntimeError(
                f"cached candidate {params.label} has no NAV through {end.date()}"
            )
        return result.copy()

    def run_schedule(
        schedule: Sequence[ScheduledParams], start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.Series:
        return _run_schedule(ctx, schedule, cache, tradable_from, start, end)

    breadth = gate.eligible_panel.reindex(ctx.sessions).sum(axis=1).resample("YE").median()
    liquidity = band_turnover_floor(UNIVERSE, ctx.sessions)
    summary = wf_family.walk_forward(
        ctx,
        args,
        strategy="champion_mom_lowvol_gold_joint_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "top_n": lambda p: p.top_n,
            "vol_split": lambda p: p.vol_split,
            "gold_w": lambda p: p.gold_w,
        },
        # Exact ties favour the wider equity book, then less gold, then the wider
        # median volatility pool.  Every non-control choice must earn its place.
        tie_break=lambda p: (
            float(p.top_n) * 10.0
            - float(p.gold_w)
            + (0.001 if p.vol_split == "median" else 0.0)
        ),
        extra_summary=lambda: {
            "universe": gate.label,
            "universe_name": UNIVERSE,
            "universe_bands": list(gate.bands),
            "price_source": str(ADJUSTED_PARQUET),
            "gold_symbol": GOLD,
            "gold_tradable_from": str(tradable_from.date()),
            "selection_design": (
                "joint Cartesian selection of top_n, vol_split and gold_w inside "
                "each expanding train fold; no frozen/modal equity sleeve"
            ),
            "n_joint_combos": len(combos),
            "training_simulation_cache": {
                "mode": "causal-full-curve-prefix-slicing",
                "fixed_candidate_simulations": len(prefix_curves),
                "candidate_workers_requested": int(args.candidate_workers),
                "candidate_workers_effective": min(
                    int(args.candidate_workers), max(0, len(combos) - 1)
                ),
                "parent_precompute_candidates": 1,
                "feature_precompute": "first candidate in parent before POSIX fork",
                "selection_rule": (
                    "each expanding training metric sees only its requested NAV prefix"
                ),
            },
            "eligible_names_median_by_year": {
                str(date.year): int(value) for date, value in breadth.items()
            },
            "band_median_turnover_cr_by_year": {
                str(year): {
                    band: (None if pd.isna(value) else float(value))
                    for band, value in row.items()
                }
                for year, row in liquidity.iterrows()
            },
            "feature_dates_computed": cache.misses,
        },
    )
    chosen = summary["chosen_params_by_fold"]
    print(
        "joint choices: "
        + ", ".join(
            f"{row['test_start'][:4]}=n{row['top_n']}/{row['vol_split']}/g{row['gold_w']:g}"
            for row in chosen
        )
    )
    print(f"cache: {cache.misses} feature dates, {cache.hits} reuses")
    print(f"total {time.time() - started:.0f}s")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    final_out = args.out.expanduser().resolve()
    with atomic_run_directory(final_out) as stage:
        args.out = stage
        result = _run_unpublished(args)
        if result:
            raise RuntimeError(f"nested champion study returned non-zero status {result}")
        finalize_staged_run_v2(
            stage,
            "study_aggregate",
            producer="backtest/studies/wf_champion_nested.py",
            metadata={"publication": "joint-walkforward-study"},
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
