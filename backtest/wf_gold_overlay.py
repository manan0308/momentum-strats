#!/usr/bin/env python3
"""Static gold sleeve over the rotation book — the EQ-STACK question, done blind.

    python3 wf_gold_overlay.py --out outputs/wf_gold_overlay

THE QUESTION
------------
The EQ-STACK write-up credits a gold sleeve with rescuing 2025 (-4% instead of
-12%), and ``wf_regime_stack`` found that a *conditional* gold sleeve — one
switched on by a regime signal — loses money blind. Those two results are
compatible: the regime switch could be the thing that fails, not the gold.

So this run strips the switch out. The gold sleeve is **always on** at a fixed
weight, rebalanced back to that weight every month. Nothing decides when to
hold it; the only decision is how much, and that decision is made blind, on
train Sharpe, before each 12-month window opens.

``gold_w = 0.0`` is a point in the grid. The walk-forward is therefore free to
reject gold entirely, and whether it does is the headline of this run. If blind
selection keeps choosing gold > 0 and the stitched curve still beats the pure
equity book, the sleeve is real. If it chooses gold and loses, the sleeve is a
train-Sharpe artefact — the same failure ``wf_regime_stack`` documented, minus
the switch.

THE BOOK
--------
    equity sleeve   Keep-Winners Rotation, parameters FROZEN at wf_rotate3's
                    walk-forward winner (keep_rank=40, max_keep=5, book=10) —
                    all ten of its folds chose that combo, so freezing it costs
                    nothing and keeps the overlay the only thing being tuned.
    gold sleeve     GOLDBEES at a constant ``gold_w`` of the portfolio.
    weights         gold_w to GOLDBEES, (1 - gold_w) split equally across the
                    equity book. A short equity book leaves its shortfall in
                    cash rather than concentrating, matching every other family
                    here; gold is never scaled up to compensate.

Monthly rebalance, so the gold weight is restored monthly and the drift between
rebalances is charged in full. This is deliberately the *dumbest* possible
version of the idea — no timing, no vol scaling, no correlation trigger — which
is what makes it a clean test of the sleeve itself.

CASH EARNS 0%. Only relevant when the equity book is short of names; the gold
sleeve is always invested, so this run is far less exposed to that assumption
than ``wf_regime_stack`` was.

DATA
----
Equities identical to ``wf_ram15``. GOLDBEES comes from
``data/db/indices.parquet`` (``ETF_GOLDBEES``), loaded through the shared index
asset loader into the same store and traded under the same Groww delivery cost model.
Special-session ETF bars outside the equity calendar are reported and dropped;
the next common close retains their cumulative return. Adding gold therefore
cannot shift a positional lookback in the rotation score.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Sequence

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wf_family  # noqa: E402
from data_api import OhlcvStore, load_index_asset  # noqa: E402
from engine import MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from pipeline.runner import TrainingPrefixCache  # noqa: E402
from wf_rotate3 import ScoreCache  # noqa: E402

GOLD: Final[str] = "GOLDBEES"
# An ETF's first weeks print erratic prices on almost no volume; give it a month
# of trading before the book is allowed to hold it.
MIN_ETF_SESSIONS: Final[int] = 20

# Frozen by wf_rotate3's walk-forward: all ten of its folds chose this book.
KEEP_RANK: Final[int] = 40
MAX_KEEP: Final[int] = 5
BOOK: Final[int] = 10

AXES: Final[tuple[str, ...]] = ("gold_w",)


@dataclass(frozen=True)
class GoldParams:
    """The single knob: what share of the portfolio sits in gold."""

    gold_w: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.gold_w < 1.0:
            raise ValueError("gold_w must be in [0, 1)")

    @property
    def label(self) -> str:
        return f"gold{self.gold_w:g}"

    def as_dict(self) -> dict[str, float]:
        return {"gold_w": float(self.gold_w)}


def parse_grid(text: str) -> list[GoldParams]:
    axes = wf_family.parse_axes(text, AXES)
    return [GoldParams(gold_w=float(w)) for w in axes["gold_w"]]


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
def gold_frames(args: argparse.Namespace):
    """``extra_frames`` hook: GOLDBEES only, on the equity calendar."""

    def load(_store: OhlcvStore) -> dict[str, pd.DataFrame]:
        return {GOLD: load_index_asset(GOLD, args.warmup_start, args.end)}

    return load


def gold_tradable_from(store: OhlcvStore) -> pd.Timestamp:
    index = store.frame(GOLD).index
    if len(index) < MIN_ETF_SESSIONS:
        raise ValueError(f"{GOLD} has only {len(index)} bars; too few to trade")
    return pd.Timestamp(index[MIN_ETF_SESSIONS - 1])


# --------------------------------------------------------------------------- #
# the book
# --------------------------------------------------------------------------- #
def gold_overlay_weight_fn(
    params: GoldParams,
    cache: ScoreCache,
    tradable_from: pd.Timestamp,
    *,
    use_live_weights: bool = False,
):
    """Frozen keep-winners equity book plus a constant gold weight.

    Training runs retain the historical callback-local incumbent state. The
    continuous OOS schedule sets ``use_live_weights`` so incumbents come from
    actual engine weights across fold boundaries and failed/stale executions.
    """
    held: list[str] = []

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held
        if use_live_weights:
            held = [symbol for symbol in view.current_weights.index if symbol != GOLD]
        ranked = cache.ranked(view)
        if ranked.empty:
            held = []
        else:
            rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
            keepers = [h for h in held if rank_pos.get(h, 10**9) <= KEEP_RANK]
            keepers = sorted(keepers, key=lambda h: rank_pos[h])[:MAX_KEEP]
            fillers = [s for s in ranked.index if s not in keepers][: BOOK - len(keepers)]
            held = keepers + fillers

        gold_weight = params.gold_w if view.as_of >= tradable_from else 0.0
        weights: dict[str, float] = {}
        if held:
            share = (1.0 - gold_weight) / len(held)
            for symbol in held:
                weights[symbol] = share
        if gold_weight > 0.0:
            weights[GOLD] = gold_weight
        if not weights:
            return pd.Series(dtype=float)
        return pd.Series(weights, dtype=float)

    return weight_fn


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(p, default_grid="gold_w=0.0,0.2,0.3,0.4")
    p.add_argument("--max-participation-pct", type=float, default=0.0,
                   help="maximum one-side order as percent of prior trailing ADV; 0 disables")
    p.add_argument("--impact-coefficient-bps", type=float, default=0.0,
                   help="square-root impact in bps at 100%% of ADV; 0 disables")
    p.add_argument("--impact-cap-bps", type=float, default=0.0,
                   help="optional impact cap in bps; 0 means uncapped")
    p.add_argument("--adv-window", type=int, default=20)
    p.set_defaults(min_history_days=260)  # equity leg is the rotate3 score
    args = p.parse_args()

    combos = parse_grid(args.grid)
    ctx = wf_family.build_context(args, extra_frames=gold_frames(args))
    tradable_from = gold_tradable_from(ctx.store)
    print(f"  {GOLD} tradable from {tradable_from.date()}")
    cache = ScoreCache()

    def run(params: GoldParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"gold_overlay_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
            max_participation_pct=args.max_participation_pct,
            impact_coefficient_bps=args.impact_coefficient_bps,
            impact_cap_bps=args.impact_cap_bps,
            adv_window=args.adv_window,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=gold_overlay_weight_fn(params, cache, tradable_from),
            universe=ctx.universe,
            universe_label=f"{getattr(ctx.universe, 'label', ctx.universe_name)}+GOLDBEES",
            declared_external_assets=(GOLD,),
        )
        return pd.Series(result.nav)

    capacity_audit: dict[str, object] = {}

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        """Run the fold-locked gold weights as one uninterrupted portfolio."""
        if not schedule:
            raise ValueError("empty OOS parameter schedule")

        def weight_fn(view: MarketView) -> pd.Series:
            item = next(
                (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
                None,
            )
            if item is None:
                raise RuntimeError(
                    f"no locked parameters cover decision date {view.as_of.date()}"
                )
            params = item.params
            if not isinstance(params, GoldParams):
                raise TypeError(f"expected GoldParams, got {type(params).__name__}")
            return gold_overlay_weight_fn(
                params, cache, tradable_from, use_live_weights=True
            )(view)

        cfg = PortfolioConfig(
            strategy="gold_overlay_continuous_walkforward",
            rebalance=ctx.settings.rebalance,
            top_n=BOOK,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
            max_participation_pct=args.max_participation_pct,
            impact_coefficient_bps=args.impact_coefficient_bps,
            impact_cap_bps=args.impact_cap_bps,
            adv_window=args.adv_window,
        )
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=weight_fn,
            universe=ctx.universe,
            universe_label=f"{getattr(ctx.universe, 'label', ctx.universe_name)}+GOLDBEES",
            declared_external_assets=(GOLD,),
        )
        capacity_audit.clear()
        capacity_audit.update(
            {
                key: result.summary().get(key)
                for key in (
                    "capacity_constrained_orders",
                    "capacity_missing_adv_orders",
                    "capacity_unfilled_notional_inr",
                    "max_realized_participation_pct",
                    "market_impact_inr",
                    "base_slippage_inr",
                )
            }
        )
        return pd.Series(result.nav)

    training_cache = TrainingPrefixCache(
        run=run,
        combos=combos,
        folds=ctx.folds,
        enabled=True,
    )

    def extra_summary() -> dict[str, object]:
        return {
            "equity_sleeve": {
                "note": "frozen at wf_rotate3's walk-forward winner; not retuned here",
                "keep_rank": KEEP_RANK, "max_keep": MAX_KEEP, "book": BOOK,
            },
            "gold_symbol": GOLD,
            "gold_tradable_from": str(tradable_from.date()),
            "training_prefix_cache": training_cache.stats(),
            "capacity_model_enabled": bool(
                args.max_participation_pct > 0.0
                or args.impact_coefficient_bps > 0.0
            ),
            "max_participation_pct": args.max_participation_pct,
            "impact_model": (
                "square_root_adv" if args.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": args.impact_coefficient_bps,
            "impact_cap_bps": args.impact_cap_bps,
            "adv_window": args.adv_window,
            **capacity_audit,
        }

    summary = wf_family.walk_forward(
        ctx, args,
        strategy="gold_overlay_walkforward",
        combos=combos,
        run=training_cache,
        run_schedule=run_schedule,
        param_fields={"gold_w": lambda c: c.gold_w},
        # Ties break toward LESS gold: the overlay has to earn its place.
        tie_break=lambda c: -c.gold_w,
        extra_summary=extra_summary,
    )
    chosen = [c["gold_w"] for c in summary["chosen_params_by_fold"]]
    n_gold = sum(1 for w in chosen if w > 0.0)
    print(f"blind selection chose gold > 0 in {n_gold}/{len(chosen)} folds: {chosen}")
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    stats = training_cache.stats()
    print(
        "training prefix cache: "
        f"{stats['uncached_training_runs']} -> {stats['cached_training_runs']} engine runs, "
        f"{stats['build_seconds']:.1f}s build + {stats['slice_seconds']:.1f}s slicing"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
