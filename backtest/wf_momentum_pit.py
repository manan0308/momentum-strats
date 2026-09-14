#!/usr/bin/env python3
"""Naive cross-sectional momentum, walked forward on the SAME footing as the
RAM-15 / rotation / bull-score studies.

    python3 wf_momentum_pit.py --out outputs/wf_momentum_pit

WHY THIS EXISTS ALONGSIDE ``outputs/wf_momentum_full``
------------------------------------------------------
``walkforward.py`` already produced a blind-OOS number for this family, but it
reads the engine's parquet store, which starts in 2020. After a two-year train
window that leaves a stitched curve running only 2022-06 -> 2026-07, and it
uses 6-month rather than 12-month folds. Those are data-plumbing choices, not
anything structural about the strategy, and they make the family impossible to
rank against the others: 2022-2026 is a different market from 2017-2026.

This module runs the identical strategy through the ``wf_ram15`` protocol -
same canonical adjusted price panel, same 2014 train start, same 12-month blind folds
from 2017, same costs, same universe filter - so the leaderboard compares
strategies rather than windows. The two runs are both reported; where they
disagree, the window is the reason.

STRATEGY
--------
``builtin_strategies.py::momentum_rank_fn``: rank the eligible names by
``lookback``-session total return, keep only positive-return names, take the
top ``top_n``, equal weight, monthly rebalance. Both knobs are tuned.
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

from builtin_strategies import momentum_rank_fn  # noqa: E402
from data_api import (  # noqa: E402
    CausalGlitchUniverse,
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
from research_protocol import DEFAULT_PROTOCOL, validate_research_cli_args  # noqa: E402
import wf_family  # noqa: E402
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _round_metrics,
    fold_edges,
    load_pit_price_store,
)

SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")
AXES: Final[tuple[str, ...]] = ("lookback", "top_n")


@dataclass(frozen=True)
class MomentumParams:
    lookback: int
    top_n: int

    def __post_init__(self) -> None:
        if self.lookback < 2:
            raise ValueError("lookback must be >= 2")
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")

    @property
    def label(self) -> str:
        return f"lb{self.lookback}_n{self.top_n}"

    def as_dict(self) -> dict[str, int]:
        return {"lookback": int(self.lookback), "top_n": int(self.top_n)}


def parse_grid(text: str) -> list[MomentumParams]:
    """``'lookback=63,126;top_n=10,15'`` -> the cartesian product."""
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
        MomentumParams(lookback=int(lb), top_n=int(n))
        for lb, n in itertools.product(axes["lookback"], axes["top_n"])
    ]
    if not combos:
        raise ValueError("empty --grid")
    return combos


def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: MomentumParams,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
) -> pd.Series:
    cfg = PortfolioConfig(
        strategy=f"momentum_{params.label}",
        rebalance=settings.rebalance,
        top_n=params.top_n,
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
        rank_fn=momentum_rank_fn(params.lookback),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    return pd.Series(result.nav)


def momentum_scheduled_weight_fn(
    schedule: list[wf_family.ScheduledParams],
):
    """Dispatch causally locked momentum parameters without restarting holdings."""
    callbacks = {
        item.params.lookback: momentum_rank_fn(item.params.lookback)
        for item in schedule
    }

    def weight_fn(view: MarketView) -> pd.Series:
        item = next(
            (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
            None,
        )
        if item is None:
            raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
        params = item.params
        if not isinstance(params, MomentumParams):
            raise TypeError(f"expected MomentumParams, got {type(params).__name__}")
        ranked = pd.to_numeric(callbacks[params.lookback](view), errors="coerce") \
            .dropna().sort_values(ascending=False)
        picks = ranked.index[: params.top_n]
        if len(picks) == 0:
            return pd.Series(dtype=float)
        return pd.Series(1.0 / len(picks), index=picks, dtype=float)

    return weight_fn


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: list[wf_family.ScheduledParams],
    settings: RunSettings,
) -> pd.Series:
    """One uninterrupted OOS portfolio across every locked fold."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = schedule[0].test_start
    schedule, decision_start = wf_family.seed_first_oos_decision(
        schedule, store.calendar()
    )
    cfg = PortfolioConfig(
        strategy="momentum_pit_continuous_walkforward",
        rebalance=settings.rebalance,
        top_n=max(item.params.top_n for item in schedule),
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, decision_start, schedule[-1].test_end,
        weight_fn=momentum_scheduled_weight_fn(schedule),
        universe=universe, universe_label="pit_nifty500_wf",
    )
    published = pd.Series(result.nav).loc[oos_start:].copy()
    published.iloc[0] = 1.0
    return published


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default="lookback=63,126,252;top_n=10,15,25")
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="monthly")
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
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    combos = parse_grid(args.grid)
    membership = load_pit_membership()
    source_label = "legacy PIT CSVs" if args.legacy_pit_prices else "canonical adjusted tape"
    print(f"loading {len(membership.symbols)} official-membership aliases from {source_label} "
          f"({args.warmup_start} -> {args.end})")
    store, coverage = load_pit_price_store(
        membership.symbols, args.warmup_start, args.end,
        legacy_pit_prices=args.legacy_pit_prices,
    )
    print(f"  store: {len(store)} symbols  {coverage}")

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
            min_history_days=max(combo.lookback for combo in combos) + 1,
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

    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    settings = RunSettings(
        rebalance=args.rebalance,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
    )
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[wf_family.ScheduledParams] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, MomentumParams]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings)
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        # Ties break toward the wider book: it is the less concentrated bet.
        best_value, best = max(scored, key=lambda item: (item[0], item[1].top_n))
        spread = [v for v, _ in scored if v > -1e8]
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen_lookback": best.lookback,
            "chosen_top_n": best.top_n,
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append(wf_family.ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f})")

    stitched = run_schedule(store, universe, schedule, settings).dropna().sort_index()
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
        best_full: tuple[float, MomentumParams, pd.Series] | None = None
        for params in combos:
            raw_nav = run_combo(
                store, universe, params, decision_start, schedule[-1].test_end, settings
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
        "strategy": "momentum_pit_walkforward",
        "mode": "portfolio-walkforward",
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
        "data_posture": "legacy-diagnostic" if args.legacy_pit_prices else "canonical",
        "start": str(stitched.index[0].date()),
        "end": str(stitched.index[-1].date()),
        "universe": f"pit_nifty500;turnover>={args.min_turnover_cr:g}cr/{args.turnover_window}d",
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
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"],
             "lookback": r["chosen_lookback"], "top_n": r["chosen_top_n"]}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                chosen[["chosen_lookback", "chosen_top_n"]].drop_duplicates().shape[0]
            ),
            "lookback_values": sorted({int(v) for v in chosen["chosen_lookback"]}),
            "top_n_values": sorted({int(v) for v in chosen["chosen_top_n"]}),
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
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
