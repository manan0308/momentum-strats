#!/usr/bin/env python3
"""Control for ``wf_mom_lowvol``: is the volatility screen doing the work?

    python3 studies/ablate_mom_lowvol.py --out outputs/wf_mom_lowvol/ablation_volsplit.csv

``wf_mom_lowvol`` is the strongest row this repo has produced, so it needs a
control rather than a press release. Three fixed books, no tuning at all, same
width, same costs, same span as the blind window:

  low   - rank 12-1 momentum inside the LOW-vol half   (the strategy)
  high  - rank 12-1 momentum inside the HIGH-vol half  (the inversion)
  all   - rank 12-1 momentum with no vol screen at all (the null)

Nothing here is walk-forwarded; every book is held fixed for the whole span, so
the three differ only by the screen. If "low" is not clearly better than "all",
the headline number is concentration and period rather than the low-volatility
interaction, and it should be sold as such.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

BACKTEST = _bootstrap.BACKTEST

import wf_csmom_variants as v  # noqa: E402
import wf_family  # noqa: E402
from engine import MarketView, PortfolioConfig, performance_metrics, run_portfolio_backtest  # noqa: E402


def book(side: str, top_n: int, cache: v.FeatureCache):
    def weight_fn(view: MarketView) -> pd.Series:
        f = cache.features(view)
        if f.empty:
            return pd.Series(dtype=float)
        frame = pd.concat([f.mom.rename("mom"), f.vol.rename("vol")], axis=1).dropna()
        if frame.empty:
            return pd.Series(dtype=float)
        median = float(frame["vol"].median())
        if side == "low":
            frame = frame[frame["vol"] <= median]
        elif side == "high":
            frame = frame[frame["vol"] > median]
        if frame.empty:
            return pd.Series(dtype=float)
        return v._book(list(frame["mom"].nlargest(top_n).index), top_n)

    return weight_fn


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--out", type=Path, required=True, help="CSV to write")
    cli_args = cli.parse_args()

    # The protocol (panel, universe, costs) is taken from the shared driver so
    # this control is numerically comparable with the walk-forward it audits.
    p = argparse.ArgumentParser()
    wf_family.add_common_args(p, default_grid="top_n=8;vol_split=median")
    args = p.parse_args(["--out", str(cli_args.out.parent)])
    ctx = wf_family.build_context(args)
    cache = v.FeatureCache()

    start, end = pd.Timestamp("2017-01-01"), pd.Timestamp(args.end)
    rows = []
    for top_n in (8, 25):
        for side in ("low", "high", "all"):
            cfg = PortfolioConfig(
                strategy=f"ablate_{side}_{top_n}",
                rebalance=ctx.settings.rebalance,
                top_n=top_n,
                cost_model=ctx.settings.cost_model,
                cost_bps=ctx.settings.cost_bps,
                capital=ctx.settings.capital,
                slippage_bps=ctx.settings.slippage_bps,
            )
            nav = pd.Series(
                run_portfolio_backtest(
                    ctx.store, cfg, start, end,
                    weight_fn=book(side, top_n, cache),
                    universe=ctx.universe,
                    universe_label="pit_nifty500_wf",
                ).nav
            )
            m = performance_metrics(nav)
            rows.append({
                "top_n": top_n, "side": side,
                "cagr_pct": round(m["cagr_pct"], 2),
                "sharpe": round(m["sharpe"], 3),
                "maxdd_pct": round(m["max_drawdown_pct"], 1),
                "calmar": round(m["calmar"], 2),
            })
            print(rows[-1], flush=True)

    frame = pd.DataFrame(rows)
    cli_args.out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(cli_args.out, index=False)
    print("\n" + frame.to_string(index=False))
    print(f"wrote {cli_args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
