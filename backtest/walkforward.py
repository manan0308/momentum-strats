#!/usr/bin/env python3
"""Walk-forward parameter selection: tune on a train window, trade the next
window with the LOCKED winner, and roll one continuous out-of-sample portfolio.

    python3 walkforward.py --grid "lookback=63,126,252;top_n=10,15,25" \
        --train-years 2 --test-months 6 --pit --out outputs/wf_momentum

The stitched curve is honest OOS by construction: parameters used in any test
window were chosen using only data that ended before it. If this curve is much
worse than the same strategy's full-period backtest, the parameters were
curve-fit. Output follows the standard run contract so the visualiser and
combiner consume it directly.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from builtin_strategies import momentum_rank_fn  # noqa: E402
from data_api import Universe, UniverseSpec, load_index, load_ohlcv, load_pit_membership  # noqa: E402
from all_market_data import ADJUSTED_PARQUET, load_all_market_store  # noqa: E402
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    benchmark_curve,
    performance_metrics,
    run_portfolio_backtest,
)
from research_protocol import DEFAULT_PROTOCOL, protocol_metadata  # noqa: E402
from wf_ram15 import fold_metadata  # noqa: E402

SELECT_METRICS = ("sharpe", "calmar", "cagr_pct")


def parse_grid(text: str) -> list[dict[str, int]]:
    """'lookback=63,126;top_n=10,15' -> cartesian product of int params."""
    axes: dict[str, list[int]] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        axes[name.strip()] = [int(v) for v in values.split(",") if v.strip()]
    if not axes:
        raise ValueError("empty --grid")
    keys = sorted(axes)
    combos = [dict(zip(keys, values)) for values in itertools.product(*(axes[k] for k in keys))]
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


def fold_edges(sessions: pd.DatetimeIndex, train_years: float, test_months: int
               ) -> list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]]:
    """(train_start, test_start, test_end) triples marching test_months at a time."""
    if train_years <= 0.0:
        raise ValueError("train_years must be > 0")
    if test_months < 1:
        raise ValueError("test_months must be >= 1")
    edges = []
    start = sessions[0]
    train_span = pd.DateOffset(days=int(train_years * 365.25))
    test_span = pd.DateOffset(months=test_months)
    test_start = start + train_span
    while test_start <= sessions[-1]:
        test_end = min(test_start + test_span - pd.Timedelta(days=1), sessions[-1])
        edges.append((start, pd.Timestamp(test_start), pd.Timestamp(test_end)))
        test_start = test_end + pd.Timedelta(days=1)
    if not edges:
        raise ValueError("window too short for the requested train/test spans")
    return edges


def run_combo(store, universe, params: dict[str, int], start, end, args) -> pd.Series:
    cfg = PortfolioConfig(
        strategy=f"wf_l{params['lookback']}_n{params['top_n']}",
        rebalance=args.rebalance,
        top_n=params["top_n"],
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        capital=args.capital,
        slippage_bps=args.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, start, end,
        rank_fn=momentum_rank_fn(params["lookback"]),
        universe=universe, universe_label="walkforward",
    )
    return pd.Series(result.nav)


def run_schedule(
    store,
    universe,
    schedule: list[tuple[dict[str, int], pd.Timestamp, pd.Timestamp]],
    args,
) -> pd.Series:
    """Trade all locked fold winners in one uninterrupted portfolio run."""
    callbacks = {
        params["lookback"]: momentum_rank_fn(params["lookback"])
        for params, _, _ in schedule
    }

    def weight_fn(view: MarketView) -> pd.Series:
        params = next(
            (p for p, start, end in schedule if start <= view.as_of <= end),
            None,
        )
        if params is None:
            raise RuntimeError(f"no locked parameters cover decision date {view.as_of.date()}")
        scores = pd.to_numeric(callbacks[params["lookback"]](view), errors="coerce").dropna()
        picks = scores.sort_values(ascending=False).index[: params["top_n"]]
        return pd.Series(1.0 / params["top_n"], index=picks, dtype=float)

    cfg = PortfolioConfig(
        strategy="momentum_continuous_walkforward",
        rebalance=args.rebalance,
        top_n=max(params["top_n"] for params, _, _ in schedule),
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        capital=args.capital,
        slippage_bps=args.slippage_bps,
    )
    result = run_portfolio_backtest(
        store,
        cfg,
        schedule[0][1],
        schedule[-1][2],
        weight_fn=weight_fn,
        universe=universe,
        universe_label="walkforward",
    )
    return pd.Series(result.nav)


def _fold_nav(nav: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    positions = np.flatnonzero((nav.index >= start) & (nav.index <= end))
    if len(positions) == 0:
        raise ValueError(f"continuous OOS curve has no sessions in {start}..{end}")
    first, last = int(positions[0]), int(positions[-1])
    return nav.iloc[max(first - 1, 0) : last + 1]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default="lookback=63,126,252;top_n=10,15,25")
    p.add_argument("--start", default="2020-06-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--train-years", type=float, default=2.0)
    p.add_argument("--test-months", type=int, default=6)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="sharpe")
    p.add_argument("--rebalance", default="monthly")
    p.add_argument("--pit", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument(
        "--legacy-watchlist-prices", action="store_true",
        help="reproduce the old 1,239-name watchlist source; legacy diagnostic only",
    )
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    DEFAULT_PROTOCOL.validate_window(args.start, args.end)
    combos = parse_grid(args.grid)
    membership = load_pit_membership() if args.pit else None
    if not args.pit and not args.legacy_watchlist_prices:
        raise ValueError(
            "--no-pit is the legacy current-watchlist universe; pair it with "
            "--legacy-watchlist-prices, or use the canonical pipeline top500 universe"
        )
    if args.legacy_watchlist_prices:
        store = load_ohlcv()
        price_source = "legacy_watchlist_ohlcv"
    else:
        requested = membership.symbols if membership is not None else None
        store = load_all_market_store(requested, args.start, args.end)
        price_source = str(ADJUSTED_PARQUET)
    universe = Universe(
        store,
        UniverseSpec(
            pit_nifty500=args.pit,
            min_turnover_cr=args.min_turnover_cr,
            min_history_days=max(params["lookback"] for params in combos) + 1,
        ),
        membership=membership,
    )
    sessions = store.sessions(args.start, args.end)
    folds = fold_edges(sessions, args.train_years, args.test_months)
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(train {args.train_years}y expanding, test {args.test_months}m)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[tuple[dict[str, int], pd.Timestamp, pd.Timestamp]] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, dict[str, int]]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), args)
            metric = performance_metrics(nav).get(args.select_by, float("nan"))
            scored.append((metric if np.isfinite(metric) else -1e9, params))
        best_metric, best = max(scored, key=lambda item: item[0])
        fold_rows.append({
            "fold": i, "train_start": str(train_start.date()),
            "test_start": str(test_start.date()), "test_end": str(test_end.date()),
            **fold_metadata(sessions, test_start, test_end, args.test_months),
            **{f"chosen_{k}": v for k, v in best.items()},
            f"train_{args.select_by}": round(best_metric, 3),
        })
        schedule.append((best, test_start, test_end))
        print(f"  fold {i}/{len(folds)}: chose {best} "
              f"(train {args.select_by} {best_metric:.2f})")

    stitched = run_schedule(store, universe, schedule, args).dropna().sort_index()
    stitched.name = "nav"
    for row, (_, test_start, test_end) in zip(fold_rows, schedule):
        fold_nav = _fold_nav(stitched, test_start, test_end)
        oos_ret = float(fold_nav.iloc[-1] / fold_nav.iloc[0] - 1.0)
        row["oos_return_pct"] = round(oos_ret * 100.0, 2)
        row["oos_max_drawdown_pct"] = round(
            performance_metrics(fold_nav)["max_drawdown_pct"], 2
        )

    args.out.mkdir(parents=True, exist_ok=True)
    metrics = performance_metrics(stitched)
    curve = stitched.rename_axis("date").reset_index()
    curve.columns = ["date", "nav"]
    curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
    curve.to_csv(args.out / "equity_curve.csv", index=False)
    benchmark_frame, benchmark_coverage = benchmark_curve(
        load_index("NIFTY500")["close"], stitched.index
    )
    benchmark_frame.to_csv(args.out / "benchmark_curve.csv", index=False)
    benchmark_nav = pd.Series(
        benchmark_frame["nav"].to_numpy(), index=pd.to_datetime(benchmark_frame["date"])
    ).dropna()
    benchmark_metrics = performance_metrics(benchmark_nav)
    complete_returns = pd.Series(
        [r["oos_return_pct"] for r in fold_rows if bool(r["is_complete"])], dtype=float
    )
    daily_returns = stitched.pct_change().dropna()
    sharpe_se = float(
        np.sqrt((1.0 + 0.5 * metrics["sharpe"] ** 2) / len(daily_returns))
    )
    summary = {
        "strategy": f"walkforward_{args.select_by}",
        "mode": "portfolio-walkforward",
        "research_label": DEFAULT_PROTOCOL.historical_label,
        "research_protocol": protocol_metadata(),
        "start": str(stitched.index[0].date()), "end": str(stitched.index[-1].date()),
        "universe": "pit_nifty500" if args.pit else "watchlist",
        "price_source": price_source,
        "data_posture": (
            "legacy-diagnostic" if args.legacy_watchlist_prices else "canonical"
        ),
        "cost_model": args.cost_model, "cost_bps": args.cost_bps, "capital": args.capital,
        "n_trades": None, "win_rate_pct": None, "profit_factor": None,
        "exposure_avg": None,
        "n_folds": len(folds), "grid": args.grid, "select_by": args.select_by,
        "n_complete_folds": sum(bool(r["is_complete"]) for r in fold_rows),
        "n_partial_folds": sum(not bool(r["is_complete"]) for r in fold_rows),
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
        "oos_complete_fold_hit_rate_pct": (
            round(float((complete_returns > 0.0).mean() * 100.0), 1)
            if len(complete_returns) else None
        ),
        "benchmark": {
            "name": "NIFTY500",
            "kind": "price_index",
            **benchmark_coverage,
            **{k: round(float(benchmark_metrics[k]), 4)
               for k in ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar")},
            "excess_cagr_pct": round(
                float(metrics["cagr_pct"] - benchmark_metrics["cagr_pct"]), 4
            ),
            "sharpe_difference": round(
                float(metrics["sharpe"] - benchmark_metrics["sharpe"]), 4
            ),
        },
        "uncertainty": {
            "n_daily_returns": int(len(daily_returns)),
            "n_complete_folds": int(len(complete_returns)),
            "complete_fold_return_mean_pct": (
                round(float(complete_returns.mean()), 4) if len(complete_returns) else None
            ),
            "complete_fold_return_std_pct": (
                round(float(complete_returns.std(ddof=1)), 4)
                if len(complete_returns) > 1 else None
            ),
            "sharpe_se_iid_normal_approx": round(sharpe_se, 6),
            "multiple_testing_adjustment": None,
            "note": "IID Sharpe SE is descriptive; no family-wise search correction is applied",
        },
        **{k: (None if not np.isfinite(metrics.get(k, float("nan"))) else
               round(float(metrics[k]), 4))
           for k in ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar")},
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows,
                    "oos_execution": "continuous-live",
                    "research_protocol": protocol_metadata()}, indent=2))
    pd.DataFrame(fold_rows).to_csv(args.out / "folds.csv", index=False)
    print(f"\nStitched OOS: CAGR {metrics['cagr_pct']:.2f}%  Sharpe {metrics['sharpe']:.2f}  "
          f"MaxDD {metrics['max_drawdown_pct']:.1f}%")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
