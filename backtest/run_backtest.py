#!/usr/bin/env python3
"""CLI for the unified backtest engine.

Examples
--------
Event replay of the shipped breakout demo on the canonical all-market top 500::

    python3 run_backtest.py --mode event --signals donchian20_above200 \
        --start 2020-06-01 --end 2026-07-24 --universe top500 --cost-bps 10 \
        --out outputs/donchian_top500_v2

Monthly top-15 momentum portfolio::

    python3 run_backtest.py --mode portfolio --signals mom126_top15 \
        --start 2020-06-01 --end 2026-07-24 --universe top500 --cost-bps 10 \
        --out outputs/mom126_top500_v2

Any CSV with ``signal_date,symbol,trigger,stop`` (``score``/``reason`` optional)
can be replayed by passing its path to ``--signals``.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Final

import pandas as pd

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from builtin_strategies import (  # noqa: E402
    DONCHIAN,
    build_donchian_signals,
    donchian_signal_fn,
    momentum_rank_fn,
)
from data_api import (  # noqa: E402
    CausalGlitchUniverse,
    GLITCH_COLUMNS,
    find_scale_glitches,
    load_index,
)
from costs import COST_MODELS  # noqa: E402
from engine import (  # noqa: E402
    DEFAULT_CAPITAL,
    REBALANCE_CADENCES,
    BacktestResult,
    EventConfig,
    PortfolioConfig,
    benchmark_curve,
    generate_signals,
    monthly_table,
    run_event_backtest,
    run_portfolio_backtest,
    yearly_returns,
)
from pipeline.data import UNIVERSES, get_universe_loader  # noqa: E402
from research_protocol import DEFAULT_PROTOCOL, protocol_metadata  # noqa: E402
from artifact_contract import ARTIFACT_CONTRACT_VERSION, write_artifact_manifest  # noqa: E402
from pipeline.publication import atomic_run_directory  # noqa: E402

EVENT_BUILTINS: Final[dict[str, str]] = {
    "donchian20_above200": "fresh 20-session Donchian breakout with close above the 200DMA",
}
PORTFOLIO_BUILTINS: Final[dict[str, str]] = {
    "mom126_top15": "top 15 by 126-session return, equal weight, periodic rebalance",
    "rotate3_conviction": "Conviction Rotation 7/3: controlled-momentum score, keep <=7 "
                          "top-25 incumbents, refill to 10 (ported from momentum-live)",
    "hitpicks_v6": "Hitpicks V6: 9-point bull score, sector gate, NIFTY-vs-SMA200 cash "
                   "overlay, weekly stops (run with --rebalance weekly)",
}
DEFAULT_START: Final[str] = "2020-06-01"
DEFAULT_END: Final[str] = "2026-07-24"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Unified no-lookahead backtest engine",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--mode", choices=("event", "portfolio"), default="event")
    p.add_argument(
        "--signals",
        default="",
        help="builtin strategy name or path to a signals CSV "
        f"(event: {sorted(EVENT_BUILTINS)}, portfolio: {sorted(PORTFOLIO_BUILTINS)})",
    )
    p.add_argument("--start", default=DEFAULT_START)
    p.add_argument("--end", default=DEFAULT_END)
    p.add_argument("--out", type=Path, required=True, help="output directory")
    p.add_argument(
        "--universe",
        choices=UNIVERSES,
        default="top500",
        help=(
            "synthetic liquidity universes: top500 from 1995-05-31, top750 from "
            "2004-07-30, top1000 from 2007-01-31; nifty500 selects official PIT membership"
        ),
    )
    p.add_argument(
        "--pit",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="deprecated compatibility alias: --pit selects --universe nifty500",
    )
    p.add_argument(
        "--cost-model",
        choices=COST_MODELS,
        default="groww",
        help="groww = itemised per-order delivery charges; flat = symmetric --cost-bps",
    )
    p.add_argument(
        "--cost-bps", type=float, default=10.0, help="per side, used only by --cost-model flat"
    )
    p.add_argument(
        "--capital",
        type=float,
        default=DEFAULT_CAPITAL,
        help="rupee base for order sizes; sets what the fixed charges cost in bps",
    )
    p.add_argument("--slippage-bps", type=float, default=5.0, help="adverse slippage per side")
    p.add_argument(
        "--max-participation-pct", type=float, default=0.0,
        help="portfolio orders capped to this percent of prior trailing ADV; 0 disables",
    )
    p.add_argument(
        "--impact-coefficient-bps", type=float, default=0.0,
        help="portfolio square-root impact in bps at 100%% of ADV; 0 disables",
    )
    p.add_argument("--impact-cap-bps", type=float, default=0.0,
                   help="optional per-side impact cap; 0 means uncapped")
    p.add_argument("--adv-window", type=int, default=20,
                   help="prior-session window for average daily traded value")
    p.add_argument(
        "--fractional-shares",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "analytical fractional execution (default and required for canonical "
            "fully back-adjusted prices); --no-fractional-shares is refused until "
            "a raw point-in-time execution ledger is supplied"
        ),
    )
    p.add_argument(
        "--max-stale-sessions",
        type=int,
        default=5,
        help="sessions a held symbol may remain unpriced before its stale-price policy applies",
    )
    p.add_argument(
        "--stale-recovery-pct",
        type=float,
        default=0.0,
        help="recovery fraction of the last price when a holding exceeds the stale-session limit",
    )
    p.add_argument("--min-turnover-cr", type=float, default=0.0)
    p.add_argument(
        "--min-history-days", type=int, default=0,
        help="observed-close eligibility floor; 0 derives it from the builtin strategy",
    )
    p.add_argument(
        "--glitch-filter",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="NONCAUSAL diagnostic: exclude a symbol using future moves in the run window",
    )
    p.add_argument(
        "--causal-glitch-filter",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="quarantine each symbol only on/after its first observed scale jump",
    )
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument("--symbols", default="", help="comma-separated symbol whitelist")
    p.add_argument("--max-symbols", type=int, default=0, help="cap symbol count (smoke tests)")
    p.add_argument("--strategy-name", default="", help="override the label in outputs")
    # event mode
    p.add_argument("--signal-mode", choices=("vectorized", "callable"), default="vectorized")
    p.add_argument("--slots", type=int, default=10)
    p.add_argument("--sizing", choices=("equal", "risk"), default="equal")
    p.add_argument("--risk-per-trade-pct", type=float, default=1.0)
    p.add_argument(
        "--max-positions-per-symbol",
        type=int,
        default=1,
        help="concurrent slots one symbol may occupy",
    )
    p.add_argument("--entry-valid-days", type=int, default=2)
    p.add_argument("--max-hold-days", type=int, default=20)
    p.add_argument("--target-r", type=float, default=2.0)
    p.add_argument("--max-stop-pct", type=float, default=0.08)
    p.add_argument("--no-chase-pct", type=float, default=0.04)
    # portfolio mode
    p.add_argument("--rebalance", choices=REBALANCE_CADENCES, default="monthly")
    p.add_argument("--top-n", type=int, default=15)
    p.add_argument("--lookback", type=int, default=126)
    p.add_argument(
        "--max-weight",
        type=float,
        default=0.0,
        help="per-position weight cap, shared by both modes; 0 uses 1/top_n or 1/slots",
    )
    # extras
    p.add_argument("--benchmark", default="NIFTY500", help="index for benchmark.csv ('' disables)")
    return p


def _resolve_symbols(args: argparse.Namespace) -> list[str] | None:
    if args.symbols:
        return [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    return None


def _load_signals(args: argparse.Namespace, store, sessions, universe: Any) -> pd.DataFrame:
    name = args.signals or "donchian20_above200"
    candidate = Path(name)
    if candidate.suffix.lower() == ".csv":
        if not candidate.exists():
            raise FileNotFoundError(f"signals CSV not found: {candidate}")
        return pd.read_csv(candidate)
    if name not in EVENT_BUILTINS:
        raise ValueError(f"unknown event strategy {name!r}; known: {sorted(EVENT_BUILTINS)}")
    if args.signal_mode == "callable":
        return generate_signals(
            store,
            donchian_signal_fn(DONCHIAN),
            sessions,
            min_history=DONCHIAN.min_history,
            universe=universe,
        )
    return build_donchian_signals(store, sessions, universe)


def _run_event(
    args: argparse.Namespace, store, universe: Any, universe_label: str
) -> tuple[BacktestResult, dict]:
    sessions = store.sessions(args.start, args.end)
    signals = _load_signals(args, store, sessions, universe)
    label = args.strategy_name or (
        Path(args.signals).stem if Path(args.signals).suffix.lower() == ".csv" else (args.signals or "donchian20_above200")
    )
    cfg = EventConfig(
        strategy=label,
        cost_model=args.cost_model,
        capital=args.capital,
        entry_valid_days=args.entry_valid_days,
        max_hold_days=args.max_hold_days,
        target_r=args.target_r,
        max_stop_pct=args.max_stop_pct,
        no_chase_pct=args.no_chase_pct,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        max_participation_pct=args.max_participation_pct,
        impact_coefficient_bps=args.impact_coefficient_bps,
        impact_cap_bps=args.impact_cap_bps,
        adv_window=args.adv_window,
        slots=args.slots,
        sizing=args.sizing,
        risk_per_trade_pct=args.risk_per_trade_pct,
        max_weight=args.max_weight,
        max_positions_per_symbol=args.max_positions_per_symbol,
        fractional_shares=args.fractional_shares,
        max_stale_sessions=args.max_stale_sessions,
        stale_recovery_pct=args.stale_recovery_pct,
    )
    result = run_event_backtest(
        store, signals, cfg, args.start, args.end, universe, universe_label
    )
    return result, {"event_config": asdict(cfg), "signal_mode": args.signal_mode}


def _run_portfolio(
    args: argparse.Namespace, store, universe: Any, universe_label: str
) -> tuple[BacktestResult, dict]:
    name = args.signals or "mom126_top15"
    if name not in PORTFOLIO_BUILTINS:
        raise ValueError(f"unknown portfolio strategy {name!r}; known: {sorted(PORTFOLIO_BUILTINS)}")
    rank_fn = None
    weight_fn = None
    if name == "mom126_top15":
        rank_fn = momentum_rank_fn(args.lookback)
    elif name == "rotate3_conviction":
        from ported_strategies import rotate3_weight_fn
        weight_fn = rotate3_weight_fn()
    elif name == "hitpicks_v6":
        from ported_strategies import hitpicks_v6_weight_fn
        weight_fn = hitpicks_v6_weight_fn()
    cfg = PortfolioConfig(
        strategy=args.strategy_name or name,
        rebalance=args.rebalance,
        top_n=args.top_n,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        capital=args.capital,
        slippage_bps=args.slippage_bps,
        max_participation_pct=args.max_participation_pct,
        impact_coefficient_bps=args.impact_coefficient_bps,
        impact_cap_bps=args.impact_cap_bps,
        adv_window=args.adv_window,
        max_weight=args.max_weight,
        fractional_shares=args.fractional_shares,
        max_stale_sessions=args.max_stale_sessions,
        stale_recovery_pct=args.stale_recovery_pct,
    )
    result = run_portfolio_backtest(
        store,
        cfg,
        args.start,
        args.end,
        rank_fn=rank_fn,
        weight_fn=weight_fn,
        universe=universe,
        universe_label=universe_label,
    )
    return result, {"portfolio_config": asdict(cfg), "lookback": args.lookback}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.pit is True:
        if args.universe != "top500":
            raise ValueError("use either --pit or --universe, not both")
        args.universe = "nifty500"
    elif args.pit is False:
        raise ValueError("--no-pit is retired; choose an explicit --universe")
    DEFAULT_PROTOCOL.validate_window(args.start, args.end, purpose="research")

    if args.min_history_days < 0:
        raise ValueError("--min-history-days must be >= 0")
    if args.min_history_days:
        min_history_days = args.min_history_days
    elif args.mode == "event":
        # External signals may have been built by any rule, but no less history
        # than the engine's builtin Donchian floor is permitted implicitly.
        min_history_days = DONCHIAN.min_history
    else:
        portfolio_name = args.signals or "mom126_top15"
        min_history_days = {
            "mom126_top15": args.lookback + 1,
            "rotate3_conviction": 260,
            "hitpicks_v6": 260,
        }.get(portfolio_name, args.lookback + 1)

    symbols = _resolve_symbols(args)
    try:
        bundle = get_universe_loader(
            args.universe,
            args.start,
            args.end,
            min_turnover_cr=args.min_turnover_cr,
            min_history_days=min_history_days,
            glitch_filter=False,
        )
    except (ValueError, FileNotFoundError) as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2
    store = bundle.store
    if args.glitch_filter and args.causal_glitch_filter:
        raise ValueError("choose either --glitch-filter or --causal-glitch-filter, not both")
    if symbols is not None:
        available = [symbol for symbol in symbols if symbol in store]
        if not available:
            raise ValueError("none of --symbols is present in the selected canonical panel")
        store = store.subset(available)
    if args.max_symbols:
        store = store.subset(store.symbols[: args.max_symbols])

    glitches = pd.DataFrame(columns=list(GLITCH_COLUMNS))
    if args.glitch_filter:
        glitches = find_scale_glitches(
            store,
            args.start,
            args.end,
            args.glitch_threshold_pct / 100.0,
            allow_noncausal=True,
        )
        if not glitches.empty:
            keep = [s for s in store.symbols if s not in set(glitches["symbol"])]
            if not keep:
                raise ValueError(
                    "the glitch filter excluded every symbol; raise --glitch-threshold-pct "
                    "or pass --no-glitch-filter"
                )
            store = store.subset(keep)

    universe = bundle.universe
    causal_events = pd.DataFrame(columns=list(GLITCH_COLUMNS))
    if args.causal_glitch_filter:
        universe = CausalGlitchUniverse(
            universe, store, args.glitch_threshold_pct / 100.0
        )
        causal_events = universe.glitch_events
    filter_suffix = (
        ";glitch_filtered_noncausal"
        if args.glitch_filter
        else ";glitch_filtered_causal"
        if args.causal_glitch_filter
        else ""
    )
    universe_label = universe.label + filter_suffix

    if args.mode == "event":
        result, extra = _run_event(args, store, universe, universe_label)
    else:
        result, extra = _run_portfolio(args, store, universe, universe_label)
    result.config_extra["glitch_filter"] = bool(
        args.glitch_filter or args.causal_glitch_filter
    )
    result.config_extra["glitch_filter_mode"] = (
        "noncausal_diagnostic"
        if args.glitch_filter
        else "causal"
        if args.causal_glitch_filter
        else "off"
    )
    result.config_extra["n_glitch_excluded"] = int(len(glitches))
    result.config_extra["n_glitch_quarantined"] = int(len(causal_events))

    # Resolved before write() so partial-benchmark coverage lands in summary.json
    # rather than being discovered later from a curve with blank leading rows.
    benchmark: pd.DataFrame | None = None
    if args.benchmark:
        index = load_index(args.benchmark)
        benchmark, meta = benchmark_curve(index["close"], result.nav.index)
        result.config_extra["benchmark"] = args.benchmark
        result.config_extra.update(meta)

    config: dict[str, object] = {
        "argv": sys.argv[1:] if argv is None else argv,
        "mode": args.mode,
        "strategy": result.strategy,
        "start": result.start,
        "end": result.end,
        "universe": result.universe,
        "universe_name": bundle.name,
        "universe_spec": asdict(universe.spec),
        "price_source": bundle.price_source,
        "data_coverage": bundle.coverage,
        "research_protocol": protocol_metadata(),
        "research_label": DEFAULT_PROTOCOL.historical_label,
        "cost_bps": args.cost_bps,
        "slippage_bps": args.slippage_bps,
        "capacity_model": {
            "max_participation_pct": args.max_participation_pct,
            "impact_model": (
                "square_root_adv" if args.impact_coefficient_bps > 0.0 else "off"
            ),
            "impact_coefficient_bps": args.impact_coefficient_bps,
            "impact_cap_bps": args.impact_cap_bps,
            "adv_window": args.adv_window,
        },
        "n_symbols_loaded": len(store),
        "glitch_filter_mode": result.config_extra["glitch_filter_mode"],
        "glitch_threshold_pct": args.glitch_threshold_pct,
        "n_glitch_quarantined": int(len(causal_events)),
        **extra,
    }
    result.config_extra.update(
        {
            "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
            "run_type": "engine",
        }
    )
    config.update(
        {
            "artifact_contract_version": ARTIFACT_CONTRACT_VERSION,
            "run_type": "engine",
        }
    )
    with atomic_run_directory(args.out) as stage:
        result.write(stage, config)
        if benchmark is not None:
            benchmark.to_csv(stage / "benchmark.csv", index=False)
        if args.glitch_filter:
            glitches.to_csv(stage / "excluded_glitches.csv", index=False)
        if args.causal_glitch_filter:
            causal_events.to_csv(stage / "causal_glitches.csv", index=False)
        write_artifact_manifest(
            stage,
            "engine",
            producer="backtest/run_backtest.py",
            metadata={"strategy": result.strategy, "universe": bundle.name},
            already_locked=True,
        )
    out = Path(args.out)

    summary = result.summary()
    print(json.dumps(summary, indent=2))
    print("\nyear-wise net return %")
    print(yearly_returns(result.nav).round(2).to_string(index=False))
    table = monthly_table(result.nav)
    if not table.empty:
        print("\nmonth-wise net return %")
        print(table.to_string())
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
