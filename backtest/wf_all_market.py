#!/usr/bin/env python3
"""Walk-forward the momentum families on the all-market top-500/750/1000 universes.

    python3 wf_all_market.py --family ram15 --universe top750 --out outputs/wf_ram15_top750

Same three strategies as ``wf_momentum_pit`` / ``wf_ram15`` / ``wf_rotate3``, same
fold protocol, same costs — only the panel and the universe change:

    panel     data/db/all_market_adjusted.parquet (survivorship-free, back-adjusted)
    universe  month-end liquidity bands, top500 / top750 / top1000, >= Rs 1cr/63d

The strategy code is imported from those modules rather than copied, so a run
here and a run there differ in exactly the two things this study is about.

WINDOW — READ THIS BEFORE COMPARING
-----------------------------------
The all-market price panel begins 1994-11-03, but a named top-N universe is
supported only once it is continuously full: top500 from 1995-05-31, top750
from 2004-07-30, and top1000 from 2007-01-31. The CLI refuses earlier starts;
it never silently substitutes "every listed company" or a narrower universe.
Compare universe widths over the same requested window.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any, Callable, Final, Sequence

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from all_market_data import (  # noqa: E402
    ADJUSTED_PARQUET,
    UNIVERSE_NAMES,
    AllMarketUniverse,
    band_turnover_floor,
    build_all_market_panel,
)
from builtin_strategies import momentum_rank_fn  # noqa: E402
from data_api import CausalGlitchUniverse, OhlcvStore, load_index  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from ported_strategies import _load_nifty_close  # noqa: E402
from wf_calm_fresh import (  # noqa: E402
    CalmParams,
    SectionCache,
    calm_fresh_weight_fn,
    parse_grid as parse_calm_grid,
    verify_against_rotate3,
)
from wf_donchian import (  # noqa: E402
    SLOTS as DONCHIAN_SLOTS,
    SignalCache,
    donchian_runner,
    parse_grid as parse_donchian_grid,
)
from wf_family import Context, ScheduledParams, walk_forward  # noqa: E402
from wf_hitpicks import (  # noqa: E402
    BOOK as HITPICKS_BOOK,
    UNKNOWN,
    HitpicksParams,
    SnapshotCache,
    hitpicks_weight_fn,
    parse_grid as parse_hitpicks_grid,
    sector_coverage,
)
from wf_momentum_pit import MomentumParams, parse_grid as parse_momentum_grid  # noqa: E402
from wf_mtf_trend import (  # noqa: E402
    MtfParams,
    TrendCache,
    filter_breadth,
    mtf_weight_fn,
    parse_grid as parse_mtf_grid,
)
from wf_ram15 import (  # noqa: E402
    CrossSectionCache,
    Ram15Params,
    RunSettings,
    fold_edges,
    parse_grid as parse_ram15_grid,
    ram15_weight_fn,
)
from wf_relative_strength import (  # noqa: E402
    CsmomParams,
    MomentumCache,
    csmom_weight_fn,
    parse_grid as parse_csmom_grid,
)
from wf_rotate3 import (  # noqa: E402
    Rotate3Params,
    ScoreCache,
    parse_grid as parse_rotate3_grid,
    rotate3_weight_fn,
)
from wf_sectors import (  # noqa: E402
    MIN_CLASSIFIED_PCT,
    all_market_sector_map,
    gate_decision,
)

SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")

DEFAULT_GRIDS: Final[dict[str, str]] = {
    "momentum": "lookback=63,126,252;top_n=10,15,25",
    "ram15": "w6m=0.5,0.7,0.9;n_hold=10,15,20",
    "rotate3": "keep_rank=15,25,40;max_keep=5,7;book=10,15",
    "csmom": "lookback=126,252;skip_recent=0,21;top_n=25,50",
    "calm_fresh": "n=10,20,30;gate_strict=true,false",
    "mtf_trend": "top_n=20,40;require_monthly_up=true,false",
    "hitpicks": "min_score=6,7,8;n_sectors_allowed=8,10,12",
    "donchian": "lookback=20,55;trend_ma=100,200;target_r=2,3",
}
STRATEGY_NAMES: Final[dict[str, str]] = {
    "momentum": "momentum_allmarket_walkforward",
    "ram15": "ram15_allmarket_walkforward",
    "rotate3": "rotate3_allmarket_walkforward",
    "csmom": "relative_strength_allmarket_walkforward",
    "calm_fresh": "calm_fresh_allmarket_walkforward",
    "mtf_trend": "mtf_trend_allmarket_walkforward",
    "hitpicks": "hitpicks_allmarket_walkforward",
    "donchian": "donchian_allmarket_walkforward",
}
# Hitpicks checks its stop-loss on the rebalance call, so it needs a weekly one;
# picks still refresh on the first call of each month. Every other family here
# is a monthly-rebalanced book, as on the Nifty-500 leaderboard.
# Hitpicks rebalances weekly; Donchian has no rebalance at all — it is event
# driven, and recording "monthly" for it would be a quiet lie in summary.json.
DEFAULT_REBALANCE: Final[dict[str, str]] = {"hitpicks": "weekly", "donchian": "event"}

# Observed-close warm-up needed before a security may enter each family. These
# pin the longest implemented feature, not a generic all-strategy guess.
MIN_HISTORY_DAYS: Final[dict[str, int]] = {
    "momentum": 253,
    "ram15": 130,
    "rotate3": 260,
    "csmom": 253,
    "calm_fresh": 260,
    "mtf_trend": 230,
    "hitpicks": 260,
    "donchian": 201,
}


# --------------------------------------------------------------------------- #
# families
# --------------------------------------------------------------------------- #
def _run_portfolio(
    store: OhlcvStore,
    gate: AllMarketUniverse,
    settings: RunSettings,
    *,
    strategy: str,
    top_n: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
    rank_fn: Any = None,
    weight_fn: Any = None,
) -> pd.Series:
    cfg = PortfolioConfig(
        strategy=strategy,
        rebalance=settings.rebalance,
        top_n=top_n,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
        max_participation_pct=settings.max_participation_pct,
        impact_coefficient_bps=settings.impact_coefficient_bps,
        impact_cap_bps=settings.impact_cap_bps,
        adv_window=settings.adv_window,
    )
    result = run_portfolio_backtest(
        store, cfg, start, end,
        rank_fn=rank_fn, weight_fn=weight_fn,
        universe=gate, universe_label=gate.label,
    )
    return pd.Series(result.nav)


def _schedule_runner(
    store: OhlcvStore,
    gate: AllMarketUniverse,
    settings: RunSettings,
    schedule: Sequence[ScheduledParams],
    start: pd.Timestamp,
    end: pd.Timestamp,
    callback_for: Callable[[Any], Callable[[MarketView], pd.Series]],
    width_for: Callable[[Any], int],
    strategy: str,
) -> pd.Series:
    """Run a locked parameter schedule without restarting the live portfolio."""
    callbacks = [callback_for(item.params) for item in schedule]

    def weight_fn(view: MarketView) -> pd.Series:
        position = next(
            (i for i, item in enumerate(schedule)
             if item.active_start <= view.as_of <= item.active_end),
            None,
        )
        if position is None:
            raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
        return callbacks[position](view)

    cfg = PortfolioConfig(
        strategy=strategy,
        rebalance=settings.rebalance,
        top_n=max(width_for(item.params) for item in schedule),
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
        max_participation_pct=settings.max_participation_pct,
        impact_coefficient_bps=settings.impact_coefficient_bps,
        impact_cap_bps=settings.impact_cap_bps,
        adv_window=settings.adv_window,
    )
    result = run_portfolio_backtest(
        store, cfg, start, end, weight_fn=weight_fn,
        universe=gate, universe_label=gate.label,
    )
    return pd.Series(result.nav)


def build_family(
    family: str, grid_text: str, store: OhlcvStore, gate: AllMarketUniverse,
    settings: RunSettings, sessions: pd.DatetimeIndex,
) -> tuple[Sequence[Any], Callable[..., pd.Series], dict[str, Callable[[Any], Any]],
           Callable[[Any], float], Callable[[], dict[str, Any]], Callable[..., pd.Series] | None]:
    """Training runner plus an optional uninterrupted OOS schedule runner."""
    if family == "momentum":
        combos: Sequence[Any] = parse_momentum_grid(grid_text)

        def run(params: MomentumParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"momentum_{params.label}",
                top_n=params.top_n, start=start, end=end,
                rank_fn=momentum_rank_fn(params.lookback),
            )

        def callback_for(params: MomentumParams):
            rank = momentum_rank_fn(params.lookback)

            def weights(view: MarketView) -> pd.Series:
                scores = pd.to_numeric(rank(view), errors="coerce").dropna()
                picks = scores.sort_values(ascending=False).index[:params.top_n]
                return pd.Series(1.0 / params.top_n, index=picks, dtype=float)

            return weights

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end, callback_for,
                lambda p: p.top_n, "all_market_momentum_continuous_wf",
            )

        fields = {"lookback": lambda p: p.lookback, "top_n": lambda p: p.top_n}
        return combos, run, fields, (lambda p: float(p.top_n)), (lambda: {}), run_scheduled

    if family == "ram15":
        combos = parse_ram15_grid(grid_text)
        cache = CrossSectionCache()

        def run(params: Ram15Params, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"ram15_{params.label}",
                top_n=params.n_hold, start=start, end=end,
                weight_fn=ram15_weight_fn(params, cache),
            )

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end,
                lambda p: ram15_weight_fn(p, cache), lambda p: p.n_hold,
                "all_market_ram15_continuous_wf",
            )

        fields = {"w6m": lambda p: p.w6m, "n_hold": lambda p: p.n_hold}
        return (combos, run, fields, (lambda p: -float(p.n_hold)),
                lambda: {"cache": {"dates_computed": cache.misses, "reused": cache.hits}},
                run_scheduled)

    if family == "rotate3":
        combos = parse_rotate3_grid(grid_text)
        score_cache = ScoreCache()

        def run(params: Rotate3Params, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"rotate3_{params.label}",
                top_n=params.book, start=start, end=end,
                weight_fn=rotate3_weight_fn(params, score_cache),
            )

        def callback_for(params: Rotate3Params):
            def weights(view: MarketView) -> pd.Series:
                ranked = score_cache.ranked(view)
                if ranked.empty:
                    return pd.Series(dtype=float)
                rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
                live = [str(s) for s, w in view.current_weights.items() if float(w) > 0.0]
                keepers = [s for s in live if rank_pos.get(s, 10**9) <= params.keep_rank]
                keepers = sorted(keepers, key=lambda s: rank_pos[s])[:params.max_keep]
                fillers = [s for s in ranked.index if s not in keepers][
                    : params.book - len(keepers)
                ]
                held = keepers + fillers
                return pd.Series(1.0 / len(held), index=held, dtype=float)

            return weights

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end, callback_for,
                lambda p: p.book, "all_market_rotate3_continuous_wf",
            )

        fields = {"keep_rank": lambda p: p.keep_rank, "max_keep": lambda p: p.max_keep,
                  "book": lambda p: p.book}
        return (combos, run, fields, (lambda p: float(p.book)),
                lambda: {"cache": {"dates_computed": score_cache.misses,
                                   "reused": score_cache.hits}}, run_scheduled)

    if family == "csmom":
        combos = parse_csmom_grid(grid_text)
        mom_cache = MomentumCache()

        def run(params: CsmomParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"csmom_{params.label}",
                top_n=params.top_n, start=start, end=end,
                weight_fn=csmom_weight_fn(params, mom_cache),
            )

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end,
                lambda p: csmom_weight_fn(p, mom_cache), lambda p: p.top_n,
                "all_market_csmom_continuous_wf",
            )

        fields = {"lookback": lambda p: p.lookback, "skip_recent": lambda p: p.skip_recent,
                  "top_n": lambda p: p.top_n}
        return (combos, run, fields, (lambda p: float(p.top_n)),
                lambda: {"cache": {"dates_computed": mom_cache.misses,
                                   "reused": mom_cache.hits}}, run_scheduled)

    if family == "calm_fresh":
        combos = parse_calm_grid(grid_text)
        section_cache = SectionCache()

        def run(params: CalmParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"calm_fresh_{params.label}",
                top_n=params.n, start=start, end=end,
                weight_fn=calm_fresh_weight_fn(params, section_cache),
            )

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end,
                lambda p: calm_fresh_weight_fn(p, section_cache), lambda p: p.n,
                "all_market_calm_continuous_wf",
            )

        fields = {"n": lambda p: p.n, "gate_strict": lambda p: p.gate_strict}
        return (combos, run, fields, (lambda p: float(p.n)),
                lambda: {"cache": {"dates_computed": section_cache.misses,
                                   "reused": section_cache.hits}}, run_scheduled)

    if family == "mtf_trend":
        combos = parse_mtf_grid(grid_text)
        trend_cache = TrendCache()

        def run(params: MtfParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"mtf_trend_{params.label}",
                top_n=params.top_n, start=start, end=end,
                weight_fn=mtf_weight_fn(params, trend_cache),
            )

        def run_scheduled(schedule, start, end):
            return _schedule_runner(
                store, gate, settings, schedule, start, end,
                lambda p: mtf_weight_fn(p, trend_cache), lambda p: p.top_n,
                "all_market_mtf_continuous_wf",
            )

        fields = {"top_n": lambda p: p.top_n,
                  "require_monthly_up": lambda p: p.require_monthly_up}
        return (combos, run, fields, (lambda p: float(p.top_n)),
                lambda: {"filter_breadth": filter_breadth(trend_cache),
                         "cache": {"dates_computed": trend_cache.misses,
                                   "reused": trend_cache.hits}}, run_scheduled)

    if family == "hitpicks":
        sectors = all_market_sector_map()
        classified = sorted({s for s in sectors.values() if s != UNKNOWN})
        coverage_rows = sector_coverage(gate, sessions, sectors)
        decision = gate_decision(coverage_rows, len(classified))
        combos = parse_hitpicks_grid(grid_text)
        if not decision["sector_gate_active"]:
            # Collapse the axis rather than pretend it was searched: every combo
            # keeps its min_score and gets a gate that admits all sectors.
            wide = decision["gate_off_n_sectors_allowed"]
            combos = [
                HitpicksParams(min_score=s, n_sectors_allowed=wide)
                for s in sorted({c.min_score for c in combos})
            ]
        print(f"  sectors: {len(classified)} classified; worst-year classified share "
              f"{decision['worst_year_classified_pct']}% "
              f"(bar {MIN_CLASSIFIED_PCT:.0f}%) -> gate "
              f"{'ON' if decision['sector_gate_active'] else 'OFF'}")
        nifty = _load_nifty_close()
        snap_cache = SnapshotCache(sectors)

        def run(params: HitpicksParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
            return _run_portfolio(
                store, gate, settings, strategy=f"hitpicks_{params.label}",
                top_n=HITPICKS_BOOK, start=start, end=end,
                weight_fn=hitpicks_weight_fn(params, snap_cache, sectors, nifty),
            )

        fields = {"min_score": lambda p: p.min_score,
                  "n_sectors_allowed": lambda p: p.n_sectors_allowed}
        return (combos, run, fields, (lambda p: float(p.n_sectors_allowed)),
                lambda: {"n_sectors_classified": len(classified),
                         "sector_coverage": coverage_rows,
                         "sector_gate_decision": decision,
                         "cache": {"dates_computed": snap_cache.misses,
                              "reused": snap_cache.hits}}, None)

    if family == "donchian":
        combos = parse_donchian_grid(grid_text)
        signal_cache = SignalCache(store, sessions, gate)
        run = donchian_runner(signal_cache, store, gate, settings)
        fields = {"lookback": lambda p: p.lookback, "trend_ma": lambda p: p.trend_ma,
                  "target_r": lambda p: p.target_r}
        return (combos, run, fields,
                # Ties break toward the slower filter: it is the more selective bet
                # and the one whose signals are scarcest per slot.
                (lambda p: float(p.trend_ma)),
                lambda: {"mode_note": (
                    "event-driven replay, not a rebalanced book: entries at t+1, "
                    f"stop/target/time exits, {DONCHIAN_SLOTS} concurrent slots"),
                    "slots": DONCHIAN_SLOTS,
                    "signals_built": signal_cache.signal_counts(),
                    "cache": {"signal_lists_built": signal_cache.misses,
                              "reused": signal_cache.hits}}, None)

    raise ValueError(f"unknown family {family!r}; expected one of {sorted(DEFAULT_GRIDS)}")


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--family", required=True, choices=sorted(DEFAULT_GRIDS))
    p.add_argument("--universe", required=True, choices=list(UNIVERSE_NAMES))
    p.add_argument("--grid", default=None, help="defaults to the family's leaderboard grid")
    p.add_argument("--train-start", default="2016-01-01")
    p.add_argument("--first-test-start", default="2018-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default=None,
                   help="defaults to the family's own cadence (weekly for hitpicks)")
    p.add_argument("--verify-rotate3", action=argparse.BooleanOptionalAction, default=True,
                   help="calm_fresh only: check the strict score against wf_rotate3")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--max-participation-pct", type=float, default=0.0,
                   help="maximum order percent of causal trailing ADV; 0 disables")
    p.add_argument("--impact-coefficient-bps", type=float, default=0.0,
                   help="square-root impact in bps at 100%% of ADV; 0 disables")
    p.add_argument("--impact-cap-bps", type=float, default=0.0,
                   help="optional impact cap in bps; 0 means uncapped")
    p.add_argument("--adv-window", type=int, default=20)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--glitch-filter", action=argparse.BooleanOptionalAction, default=False,
                   help="rejected: whole-window removal is forward-looking")
    p.add_argument("--causal-glitch-filter", action=argparse.BooleanOptionalAction,
                   default=False, help="quarantine only on/after the first observed scale jump")
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.grid is None:
        args.grid = DEFAULT_GRIDS[args.family]
    if args.rebalance is None:
        args.rebalance = DEFAULT_REBALANCE.get(args.family, "monthly")
    if args.glitch_filter and args.causal_glitch_filter:
        raise ValueError("choose either whole-window or causal glitch filtering, not both")
    if args.glitch_filter:
        raise ValueError(
            "--glitch-filter is non-causal in a walk-forward; use "
            "--causal-glitch-filter or repair the source"
        )

    started = time.time()
    store, gate = build_all_market_panel(
        args.universe, args.train_start, args.end,
        min_turnover_cr=args.min_turnover_cr, turnover_window=args.turnover_window,
        min_history_days=MIN_HISTORY_DAYS[args.family],
    )
    glitch_coverage: dict[str, object] = {"glitch_filter_mode": "off"}
    if args.causal_glitch_filter:
        gate = CausalGlitchUniverse(gate, store, args.glitch_threshold_pct / 100.0)
        events = gate.glitch_events
        glitch_coverage = {
            "glitch_filter_mode": "causal",
            "glitch_threshold_pct": args.glitch_threshold_pct,
            "causal_glitch_events": int(len(events)),
            "glitch_quarantined": sorted(events["symbol"].astype(str).tolist()),
        }
    sessions = store.sessions(args.train_start, args.end)
    breadth = gate.eligible_panel.reindex(sessions).sum(axis=1)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)})")

    settings = RunSettings(
        rebalance=args.rebalance, cost_model=args.cost_model, cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps, capital=args.capital,
        max_participation_pct=args.max_participation_pct,
        impact_coefficient_bps=args.impact_coefficient_bps,
        impact_cap_bps=args.impact_cap_bps,
        adv_window=args.adv_window,
    )
    ctx = Context(
        store=store,
        universe=gate,  # type: ignore[arg-type]  # duck-typed, see all_market_data
        sessions=sessions,
        folds=fold_edges(sessions, args.first_test_start, args.test_months),
        settings=settings,
        coverage={"symbols": len(store), "sessions": len(sessions), **glitch_coverage},
        glitch_dropped=[],
        benchmark_close=load_index("NIFTY500")["close"],
    )

    if args.family == "calm_fresh" and args.verify_rotate3:
        verify_against_rotate3(ctx)

    combos, run, fields, tie_break, family_extra, run_schedule = build_family(
        args.family, args.grid, store, gate, settings, sessions
    )

    yearly_breadth = breadth.resample("YE").median().round(0)
    liquidity = band_turnover_floor(args.universe, sessions)

    def extra_summary() -> dict[str, Any]:
        return {
            # These four override wf_family's Nifty-500 defaults: the whole point
            # of this run is that the panel and the universe are different.
            "universe": gate.label,
            "price_source": str(ADJUSTED_PARQUET),
            "family": args.family,
            "universe_name": args.universe,
            "universe_bands": list(gate.bands),
            "capacity_model_enabled": bool(
                settings.max_participation_pct > 0.0
                or settings.impact_coefficient_bps > 0.0
            ),
            "max_participation_pct": settings.max_participation_pct,
            "impact_model": (
                "square_root_adv" if settings.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": settings.impact_coefficient_bps,
            "impact_cap_bps": settings.impact_cap_bps,
            "adv_window": settings.adv_window,
            "eligible_names_median_by_year": {
                str(d.year): int(v) for d, v in yearly_breadth.items()
            },
            "band_median_turnover_cr_by_year": {
                str(year): {band: (None if pd.isna(v) else float(v))
                            for band, v in row.items()}
                for year, row in liquidity.iterrows()
            },
            **family_extra(),
        }

    walk_forward(
        ctx, args,
        strategy=STRATEGY_NAMES[args.family],
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields=fields,
        tie_break=tie_break,
        extra_summary=extra_summary,
    )
    print(f"total {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
