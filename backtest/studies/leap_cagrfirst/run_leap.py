#!/usr/bin/env python3
"""Blind walk-forward with a choosable objective, a wider grid, and paid cash.

    python3 leap_cagrfirst/run_leap.py --family rotation --objective cagr_guard \
        --out outputs/wf_leap_cagrfirst_rot_cagrguard

Three things vary here that were fixed everywhere else in the repo:

``--objective``  ``sharpe`` (the incumbent), ``calmar``, or ``cagr_guard``
                 (maximise train CAGR subject to train MaxDD >= -45% and train
                 Sharpe > 0.7). See ``objectives.py``.
``--grid`` / ``--extra-combos``
                 The rotation grid is a cartesian product over three axes, but a
                 concentrated book needs its keep rule scaled with it — a book of
                 5 that keeps 7 incumbents is not a legal portfolio. So
                 ``--extra-combos`` appends explicit ``keep_rank:max_keep:book``
                 triples that the product cannot express.
``--cash-yield`` Annual rate paid on the idle fraction of the book. See
                 ``cashyield.py``. The adjusted curve is what the selector sees,
                 so the parameters are chosen as a trader with a liquid fund
                 would have chosen them.

Everything else is imported from the existing studies rather than restated: the
scores from ``wf_rotate3`` / ``builtin_strategies`` / ``wf_hitpicks``, the fold
layout and price panel from ``wf_ram15``, the driver from ``wf_family``. A family
run executes its selected OOS schedule once, carrying cash, holdings and callback
state through every fold boundary. ``--verify`` checks that continuous contract;
the old fold-restart leaderboard numbers are not a valid reproduction target.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Final, Sequence

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import wf_family  # noqa: E402
import wf_hitpicks  # noqa: E402
import wf_rotate3  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from leap_cagrfirst.cashyield import DEFAULT_CASH_YIELD, apply_cash_yield  # noqa: E402
from leap_cagrfirst.skipmom import (  # noqa: E402
    SkipMomentumParams,
    parse_grid as parse_momentum_grid,
    skip_momentum_rank_fn,
)
from leap_cagrfirst.objectives import (  # noqa: E402
    MAX_TRAIN_DRAWDOWN_PCT,
    MIN_TRAIN_SHARPE,
    OBJECTIVES,
    build_selector,
)

FAMILIES: Final[tuple[str, ...]] = ("rotation", "momentum", "bullscore")

DEFAULT_GRIDS: Final[dict[str, str]] = {
    "rotation": "keep_rank=15,25,40;max_keep=5,7;book=10,15",
    "momentum": "lookback=63,126,252;top_n=10,15,25",
    "bullscore": "min_score=6,7,8;n_sectors_allowed=8,10,12",
}
DEFAULT_REBALANCE: Final[dict[str, str]] = {
    "rotation": "monthly",
    "momentum": "monthly",
    "bullscore": "weekly",
}
def parse_extra_combos(text: str) -> list[wf_rotate3.Rotate3Params]:
    """``'20:3:5,32:4:8'`` -> explicit keep_rank/max_keep/book triples."""
    combos: list[wf_rotate3.Rotate3Params] = []
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) != 3:
            raise ValueError(f"expected keep_rank:max_keep:book, got {chunk!r}")
        keep_rank, max_keep, book = (int(p) for p in parts)
        combos.append(
            wf_rotate3.Rotate3Params(keep_rank=keep_rank, max_keep=max_keep, book=book)
        )
    return combos


class ExposureLog:
    """Keeps the invested fraction of every window this run backtested.

    The cash-yield question is "how much was idle and what did the idle part
    cost", so the exposure of the *chosen* books is a headline number rather
    than a diagnostic. The engine already computes it per session; this only
    stops it being thrown away, keyed by the window so the OOS pieces can be
    picked back out after the fold loop has decided what it chose.
    """

    def __init__(self) -> None:
        self._by_window: dict[tuple[str, pd.Timestamp, pd.Timestamp], pd.Series] = {}
        self._continuous_oos: pd.Series | None = None

    def record(self, label: str, start: pd.Timestamp, end: pd.Timestamp, exposure: pd.Series):
        self._by_window[(label, pd.Timestamp(start), pd.Timestamp(end))] = exposure

    def record_continuous(self, exposure: pd.Series) -> None:
        """Record the one engine-owned OOS exposure path across every fold."""
        self._continuous_oos = pd.Series(exposure).copy()

    @property
    def continuous_recorded(self) -> bool:
        return self._continuous_oos is not None

    def oos_average(self, chosen: Sequence[tuple[str, pd.Timestamp, pd.Timestamp]]) -> float:
        """Mean invested fraction across the blind windows, session-weighted."""
        if self._continuous_oos is not None:
            return float(self._continuous_oos.mean())
        pieces = [self._by_window[key] for key in chosen if key in self._by_window]
        if not pieces:
            return float("nan")
        return float(pd.concat(pieces).mean())


def _nav(log: ExposureLog, label: str, start, end, result: Any, cash_yield: float) -> pd.Series:
    exposure = pd.Series(result.exposure)
    log.record(label, start, end, exposure)
    return apply_cash_yield(pd.Series(result.nav), exposure, cash_yield)


# --------------------------------------------------------------------------- #
# families
# --------------------------------------------------------------------------- #
@dataclass
class FamilySpec:
    """Everything the driver needs to walk one family forward."""

    ctx: wf_family.Context
    combos: list[Any]
    run: wf_family.RunCombo
    run_schedule: wf_family.RunSchedule
    param_fields: dict[str, Callable[[Any], Any]]
    tie_break: Callable[[Any], float]
    exposures: ExposureLog
    extra_summary: dict[str, Any] = field(default_factory=dict)


def rotation_family(args: argparse.Namespace) -> FamilySpec:
    combos = list(wf_rotate3.parse_grid(args.grid))
    if args.extra_combos:
        combos.extend(parse_extra_combos(args.extra_combos))
    ctx = wf_family.build_context(args)
    cache = wf_rotate3.ScoreCache()
    log = ExposureLog()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"rotate3_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.book,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=wf_rotate3.rotate3_weight_fn(params, cache),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return _nav(log, params.label, start, end, result, args.cash_yield)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        locked = list(schedule)
        cfg = PortfolioConfig(
            strategy="leap_cagrfirst_rotation_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.book for item in locked),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=wf_rotate3.rotate3_scheduled_weight_fn(locked, cache),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        log.record_continuous(pd.Series(result.exposure))
        return apply_cash_yield(pd.Series(result.nav), pd.Series(result.exposure), args.cash_yield)

    return FamilySpec(
        ctx=ctx,
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "keep_rank": lambda c: c.keep_rank,
            "max_keep": lambda c: c.max_keep,
            "book": lambda c: c.book,
        },
        # Ties break toward the wider book, as in wf_rotate3: it is the less
        # concentrated bet, so concentration has to win outright to be selected.
        tie_break=lambda c: float(c.book),
        exposures=log,
    )


def momentum_family(args: argparse.Namespace) -> FamilySpec:
    # skipmom.parse_grid defaults skip_recent to 0, where its ranker is the
    # published one bar for bar (tests/test_skipmom.py pins that), so the old
    # grid strings still mean exactly what they meant.
    combos = list(parse_momentum_grid(args.grid))
    ctx = wf_family.build_context(args)
    log = ExposureLog()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"momentum_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.top_n,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            rank_fn=skip_momentum_rank_fn(params.lookback, params.skip_recent),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return _nav(log, params.label, start, end, result, args.cash_yield)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        locked = list(schedule)
        cfg = PortfolioConfig(
            strategy="leap_cagrfirst_momentum_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.top_n for item in locked),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=skip_momentum_scheduled_weight_fn(locked),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        log.record_continuous(pd.Series(result.exposure))
        return apply_cash_yield(pd.Series(result.nav), pd.Series(result.exposure), args.cash_yield)

    return FamilySpec(
        ctx=ctx,
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "lookback": lambda c: c.lookback,
            "skip_recent": lambda c: c.skip_recent,
            "top_n": lambda c: c.top_n,
        },
        tie_break=lambda c: float(c.top_n),
        exposures=log,
    )


def bullscore_family(args: argparse.Namespace) -> FamilySpec:
    combos = list(wf_hitpicks.parse_grid(args.grid))
    sectors = wf_hitpicks.load_sector_map()
    nifty = wf_hitpicks._load_nifty_close()
    ctx = wf_family.build_context(args)
    cache = wf_hitpicks.SnapshotCache(sectors)
    log = ExposureLog()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"hitpicks_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=wf_hitpicks.BOOK,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=wf_hitpicks.hitpicks_weight_fn(params, cache, sectors, nifty),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return _nav(log, params.label, start, end, result, args.cash_yield)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        locked = list(schedule)
        cfg = PortfolioConfig(
            strategy="leap_cagrfirst_bullscore_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=wf_hitpicks.BOOK,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=wf_hitpicks.hitpicks_scheduled_weight_fn(
                locked, cache, sectors, nifty
            ),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        log.record_continuous(pd.Series(result.exposure))
        return apply_cash_yield(pd.Series(result.nav), pd.Series(result.exposure), args.cash_yield)

    return FamilySpec(
        ctx=ctx,
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "min_score": lambda c: c.min_score,
            "n_sectors_allowed": lambda c: c.n_sectors_allowed,
        },
        # Ties break toward the LOOSER gate: it is the more diversified book.
        tie_break=lambda c: float(c.n_sectors_allowed),
        exposures=log,
    )


BUILDERS: Final[dict[str, Callable[[argparse.Namespace], FamilySpec]]] = {
    "rotation": rotation_family,
    "momentum": momentum_family,
    "bullscore": bullscore_family,
}


def skip_momentum_scheduled_weight_fn(
    schedule: Sequence[wf_family.ScheduledParams],
):
    """Dispatch each causally locked skip-momentum rule without restarting NAV."""
    locked = list(schedule)
    if not locked:
        raise ValueError("empty OOS parameter schedule")
    callbacks = {
        (item.params.lookback, item.params.skip_recent): skip_momentum_rank_fn(
            item.params.lookback, item.params.skip_recent
        )
        for item in locked
    }

    def weight_fn(view: MarketView) -> pd.Series:
        item = next(
            (item for item in locked if item.active_start <= view.as_of <= item.active_end),
            None,
        )
        if item is None:
            raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
        params = item.params
        if not isinstance(params, SkipMomentumParams):
            raise TypeError(f"expected SkipMomentumParams, got {type(params).__name__}")
        ranked = pd.to_numeric(
            callbacks[(params.lookback, params.skip_recent)](view), errors="coerce"
        ).dropna().sort_values(ascending=False)
        picks = ranked.index[: params.top_n]
        if len(picks) == 0:
            return pd.Series(dtype=float)
        return pd.Series(1.0 / len(picks), index=picks, dtype=float)

    return weight_fn


def _label_of(
    combos: Sequence[Any], param_fields: dict[str, Callable[[Any], Any]], chosen: dict[str, Any]
) -> str:
    """Recover a combo's label from the parameter values the summary recorded."""
    for combo in combos:
        if all(extract(combo) == chosen[name] for name, extract in param_fields.items()):
            return str(combo.label)
    raise KeyError(f"no combo in the grid matches {chosen}")


def main() -> int:
    # Probe only the family so the common parser can expose family-specific
    # defaults. ``add_help=False`` is important: parsing ``--help`` on the real
    # parser before common arguments are attached used to print an incomplete
    # CLI and exit early.
    probe = argparse.ArgumentParser(add_help=False)
    probe.add_argument("--family", choices=FAMILIES)
    known, _ = probe.parse_known_args()
    defaults_family = known.family or "rotation"

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--family", choices=FAMILIES, required=True)
    p.add_argument("--objective", choices=OBJECTIVES, default="cagr_guard")
    p.add_argument("--extra-combos", default="",
                   help="rotation only: explicit keep_rank:max_keep:book triples, "
                        "comma separated (e.g. '20:3:5,32:4:8')")
    p.add_argument("--cash-yield", type=float, default=0.0,
                   help=f"annual rate on idle cash (liquid fund ~{DEFAULT_CASH_YIELD:g})")
    p.add_argument("--guard-max-dd", type=float, default=MAX_TRAIN_DRAWDOWN_PCT,
                   help="cagr_guard: worst train drawdown a combo may have, negative percent")
    p.add_argument("--guard-min-sharpe", type=float, default=MIN_TRAIN_SHARPE,
                   help="cagr_guard: train Sharpe a combo must clear")
    p.add_argument("--verify", action="store_true",
                   help="assert the run used one continuous OOS execution path")
    # --grid and --rebalance are added by add_common_args; their defaults depend
    # on the family, so the family probe above selects the defaults first.
    wf_family.add_common_args(
        p,
        default_grid=DEFAULT_GRIDS[defaults_family],
        default_rebalance=DEFAULT_REBALANCE[defaults_family],
    )
    args = p.parse_args()

    if args.extra_combos and args.family != "rotation":
        raise SystemExit("--extra-combos only applies to the rotation family")

    spec = BUILDERS[args.family](args)
    label = f"{args.family}_{args.objective}"
    if args.cash_yield:
        label += f"_cash{args.cash_yield:g}"

    summary = wf_family.walk_forward(
        spec.ctx, args,
        strategy=f"leap_cagrfirst_{label}",
        combos=spec.combos,
        run=spec.run,
        run_schedule=spec.run_schedule,
        param_fields=spec.param_fields,
        tie_break=spec.tie_break,
        selector=build_selector(
            args.objective, spec.tie_break,
            max_drawdown_pct=args.guard_max_dd, min_sharpe=args.guard_min_sharpe,
        ),
        select_label=args.objective,
        extra_summary={
            "leap": "cagr_first",
            "family": args.family,
            "objective": args.objective,
            "cash_yield_annual": args.cash_yield,
            "guard_max_drawdown_pct": args.guard_max_dd,
            "guard_min_sharpe": args.guard_min_sharpe,
            "extra_combos": args.extra_combos,
            "n_combos": len(spec.combos),
            "cash_yield_accounting": "continuous-engine-exposure",
            **spec.extra_summary,
        },
    )

    # The invested fraction of the books that were actually traded blind. Known
    # only after the fold loop has chosen them, so it is written back rather
    # than passed in; `exposure_avg` is the field the contract already reserves.
    chosen_windows = [
        (_label_of(spec.combos, spec.param_fields, chosen), test_start, test_end)
        for chosen, (_, test_start, test_end) in zip(
            summary["chosen_params_by_fold"], spec.ctx.folds
        )
    ]
    summary["exposure_avg"] = round(spec.exposures.oos_average(chosen_windows), 4)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(f"blind books were {summary['exposure_avg'] * 100:.1f}% invested on average; "
          f"idle cash earned {args.cash_yield * 100:g}%/yr")

    if args.verify:
        if summary.get("oos_execution") != "continuous-live":
            raise SystemExit("VERIFY FAILED: OOS execution was not continuous-live")
        if not spec.exposures.continuous_recorded:
            raise SystemExit("VERIFY FAILED: continuous OOS exposure was not recorded")
        print(f"VERIFY OK: {args.family} used one continuous OOS engine run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
