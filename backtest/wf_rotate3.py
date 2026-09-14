#!/usr/bin/env python3
"""Honest walk-forward test of the Keep-Winners Rotation family (Conviction 7/3).

Same protocol as ``wf_ram15.py``: tune on everything up to the fold, lock the
next 12 months' parameters, then trade all locked windows as one uninterrupted
out-of-sample portfolio.

    python3 wf_rotate3.py --out outputs/wf_rotate3

WHAT THIS IS A MODEL OF
-----------------------
``ported_strategies.py::rotate3_weight_fn`` / ``_rotate3_score`` — the
controlled-momentum points score (trend gate + non-overextension points +
cross-sectional 126d/63d rank) with the keep-winners book rule: at each
rebalance, retain at most ``max_keep`` current holdings still ranked inside the
top ``keep_rank``, then refill to ``book`` names, equal weight.

The three knobs the walk-forward is allowed to tune are exactly the three
numbers in that book rule (``keep_rank``, ``max_keep``, ``book``). The score
itself is frozen — it is the strategy's hypothesis, not a fitted parameter — so
nothing inside ``_rotate3_score`` is searched over.

DELIBERATE DEVIATIONS from ported_strategies (each documented, none of them
adds a degree of freedom):

1. Features are computed on the trailing ``TAIL_SESSIONS`` window rather than
   the full history. Everything the score needs resolves inside 252 sessions
   except the EMA200, whose warm-up residual after 750 sessions is
   ``(1 - 2/201)**750 ~= 6e-4`` of the seed value — below the price tick. This
   is what makes the per-date score cache affordable.
2. ``close.ffill().pct_change(fill_method=None)`` replaces the bare
   ``close.pct_change()``; on pandas 2 the bare call pads first, so this is the
   same arithmetic written without the deprecation.
3. Training candidates start from their own clean state. The selected OOS
   parameter schedule is then executed once, continuously: actual engine-owned
   holdings feed the keep-winners rule across every fold boundary.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership (including delisted names). See that module's
docstring for the survivorship controls.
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
from wf_ram15 import (  # noqa: E402
    PIT_PRICE_DIR,
    RunSettings,
    _round_metrics,
    fold_edges,
    load_pit_price_store,
)
import wf_family  # noqa: E402

TAIL_SESSIONS: Final[int] = 750  # EMA200 warm-up residual ~6e-4 (see docstring)
MIN_SESSIONS: Final[int] = 260  # 252-session 52w high plus a spare week
_YEAR: Final[int] = 252
SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Rotate3Params:
    """The three knobs of the keep-winners book rule."""

    keep_rank: int
    max_keep: int
    book: int

    def __post_init__(self) -> None:
        if self.keep_rank < 1:
            raise ValueError("keep_rank must be >= 1")
        if self.max_keep < 0:
            raise ValueError("max_keep must be >= 0")
        if self.book < 1:
            raise ValueError("book must be >= 1")
        if self.max_keep > self.book:
            raise ValueError("max_keep must be <= book")

    @property
    def label(self) -> str:
        return f"k{self.keep_rank}_m{self.max_keep}_b{self.book}"

    def as_dict(self) -> dict[str, int]:
        return {
            "keep_rank": int(self.keep_rank),
            "max_keep": int(self.max_keep),
            "book": int(self.book),
        }


AXES: Final[tuple[str, ...]] = ("keep_rank", "max_keep", "book")


def parse_grid(text: str) -> list[Rotate3Params]:
    """``'keep_rank=15,25;max_keep=5,7;book=10'`` -> the cartesian product."""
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
    combos: list[Rotate3Params] = []
    for keep_rank, max_keep, book in itertools.product(
        axes["keep_rank"], axes["max_keep"], axes["book"]
    ):
        try:
            combos.append(
                Rotate3Params(keep_rank=int(keep_rank), max_keep=int(max_keep), book=int(book))
            )
        except ValueError as exc:  # max_keep > book is a legal grid point to skip
            if "max_keep must be <= book" not in str(exc):
                raise
    if not combos:
        raise ValueError("empty --grid (every combo was invalid)")
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# the frozen rotation score
# --------------------------------------------------------------------------- #
def _ema(panel: pd.DataFrame, span: int) -> pd.DataFrame:
    return panel.ewm(span=span, adjust=False).mean()


def _wilder(panel: pd.DataFrame, period: int) -> pd.DataFrame:
    return panel.ewm(alpha=1.0 / period, adjust=False).mean()


def _rsi(close: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0.0), period)
    loss = _wilder((-delta).clip(lower=0.0), period)
    rs = gain / loss.replace(0.0, np.nan)
    return 100.0 - 100.0 / (1.0 + rs)


def _weekly_rsi(close: pd.DataFrame, period: int = 14) -> pd.Series:
    weekly = close.resample("W-FRI").last().dropna(how="all")
    rsi = _rsi(weekly, period)
    return rsi.iloc[-1] if len(rsi) else pd.Series(dtype=float)


def _below_pctile(row: pd.Series, members: pd.Series, pctile: float) -> pd.Series:
    """1.0 where the value sits below the member cross-sectional percentile."""
    values = row.where(members)
    cutoff = values.quantile(pctile)
    if not np.isfinite(cutoff):
        return pd.Series(0.0, index=row.index)
    return (values <= cutoff).astype(float).fillna(0.0)


def rotate3_score(view: MarketView, eligible: tuple[str, ...]) -> pd.Series:
    """Controlled-momentum score for the eligible names, ranked high to low.

    Every input is a trailing window truncated at ``view.as_of``, so nothing
    here can see past the rebalance date.
    """
    close_all = view.panel("close")
    if len(close_all) < MIN_SESSIONS:
        return pd.Series(dtype=float)

    window = slice(-TAIL_SESSIONS, None)
    close = close_all.iloc[window]
    high = view.panel("high").iloc[window]
    low = view.panel("low").iloc[window]
    open_ = view.panel("open").iloc[window]
    volume = view.panel("volume").iloc[window]

    members = pd.Series(False, index=close.columns)
    members.loc[[s for s in eligible if s in members.index]] = True

    ema200 = _ema(close, 200).iloc[-1]
    last = close.iloc[-1]
    ret126 = close.iloc[-1] / close.iloc[-127] - 1.0
    ret63 = close.iloc[-1] / close.iloc[-64] - 1.0
    high252 = close.tail(_YEAR).max()

    gate = (last > ema200) & (ret126 >= 0.0) & (last >= 0.70 * high252)
    gate &= ema200.notna() & ret126.notna() & high252.notna()
    gate &= members

    returns = close.ffill().pct_change(fill_method=None)
    vol21 = returns.tail(21).std()

    prev_close = close.shift(1)
    true_range = np.maximum(
        high - low, np.maximum((high - prev_close).abs(), (prev_close - low).abs())
    )
    atr14 = _wilder(true_range, 14).iloc[-1]
    atr_ratio = atr14 / last

    std20 = close.tail(20).std()
    bb_width = (4.0 * std20) / last

    ema20_frame = _ema(close, 20)
    ema20 = ema20_frame.iloc[-1]
    dema_slope = ema20 - ema20_frame.iloc[-21]

    turnover20 = (close * volume).tail(20).mean()
    upper_wick = ((high - np.maximum(open_, close)) / close).tail(5).mean()

    wrsi = _weekly_rsi(close).reindex(close.columns)
    rsi_band = (wrsi >= 50.0) & (wrsi <= 70.0)

    rank126 = ret126.where(members).rank(pct=True)
    rank63 = ret63.where(members).rank(pct=True)

    score = (
        3.0 * gate.astype(float)
        + _below_pctile(vol21, members, 0.80)
        + _below_pctile(atr_ratio, members, 0.80)
        + _below_pctile(bb_width, members, 0.80)
        + _below_pctile(dema_slope, members, 0.90)
        + _below_pctile(turnover20, members, 0.80)
        + (upper_wick < 0.02).astype(float)
        + (last <= 1.05 * ema20).astype(float)
        + rsi_band.astype(float)
        + rank126.fillna(0.0)
        + 0.5 * rank63.fillna(0.0)
    )
    return score.where(gate).dropna().sort_values(ascending=False)


class ScoreCache:
    """Memoises the ranked score by date across parameter combos and folds.

    The score depends only on prices up to the rebalance date and on that
    date's eligible set - never on ``keep_rank``/``max_keep``/``book``, which
    are applied afterwards by the book rule. The eligibility check makes the
    assumption fail loudly rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, tuple[tuple[str, ...], pd.Series]] = {}
        self.hits = 0
        self.misses = 0

    def ranked(self, view: MarketView) -> pd.Series:
        eligible = tuple(view.eligible)
        cached = self._by_date.get(view.as_of)
        if cached is not None:
            if cached[0] != eligible:
                raise RuntimeError(
                    f"eligible set changed for {view.as_of.date()} "
                    f"({len(cached[0])} -> {len(eligible)}); the cache would lie"
                )
            self.hits += 1
            return cached[1]
        self.misses += 1
        computed = rotate3_score(view, eligible)
        self._by_date[view.as_of] = (eligible, computed)
        return computed


def rotate3_weight_fn(
    params: Rotate3Params, cache: ScoreCache, *, use_live_weights: bool = False
):
    """Keep <=max_keep top-``keep_rank`` incumbents, refill to ``book``.

    The ``held`` book is state, so a fresh weight_fn must be built per backtest
    run; the cache is stateless and is shared.
    """
    held: list[str] = []

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held
        if use_live_weights:
            held = [
                str(symbol) for symbol, weight in view.current_weights.items()
                if float(weight) > 0.0
            ]
        ranked = cache.ranked(view)
        if ranked.empty:
            held = []
            return pd.Series(dtype=float)
        rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
        keepers = [h for h in held if rank_pos.get(h, 10**9) <= params.keep_rank]
        keepers = sorted(keepers, key=lambda h: rank_pos[h])[: params.max_keep]
        need = params.book - len(keepers)
        fillers = [sym for sym in ranked.index if sym not in keepers][:need]
        held = keepers + fillers
        if not held:
            return pd.Series(dtype=float)
        return pd.Series(1.0 / len(held), index=held, dtype=float)

    return weight_fn


def rotate3_scheduled_weight_fn(
    schedule: list[wf_family.ScheduledParams], cache: ScoreCache
):
    """Use the active fold's params and the engine's actual incumbent book."""
    def weight_fn(view: MarketView) -> pd.Series:
        item = next(
            (item for item in schedule if item.active_start <= view.as_of <= item.active_end),
            None,
        )
        if item is None:
            raise RuntimeError(f"no locked parameters cover {view.as_of.date()}")
        params = item.params
        if not isinstance(params, Rotate3Params):
            raise TypeError(f"expected Rotate3Params, got {type(params).__name__}")
        return rotate3_weight_fn(params, cache, use_live_weights=True)(view)

    return weight_fn


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: list[wf_family.ScheduledParams],
    settings: RunSettings,
    cache: ScoreCache,
) -> pd.Series:
    """One uninterrupted keep-winners portfolio across all OOS folds."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = schedule[0].test_start
    schedule, decision_start = wf_family.seed_first_oos_decision(
        schedule, store.calendar()
    )
    cfg = PortfolioConfig(
        strategy="rotate3_continuous_walkforward",
        rebalance=settings.rebalance,
        top_n=max(item.params.book for item in schedule),
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store, cfg, decision_start, schedule[-1].test_end,
        weight_fn=rotate3_scheduled_weight_fn(schedule, cache),
        universe=universe, universe_label="pit_nifty500_wf",
    )
    published = pd.Series(result.nav).loc[oos_start:].copy()
    published.iloc[0] = 1.0
    return published


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: Rotate3Params,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
    cache: ScoreCache,
) -> pd.Series:
    """One rotation backtest over ``[start, end]``; returns the daily NAV."""
    cfg = PortfolioConfig(
        strategy=f"rotate3_{params.label}",
        rebalance=settings.rebalance,
        top_n=params.book,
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
        weight_fn=rotate3_weight_fn(params, cache),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    return pd.Series(result.nav)


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default="keep_rank=15,25,40;max_keep=5,7;book=10,15")
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01",
                   help="prices loaded from here so 2014 signals have full lookbacks")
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
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    combos = parse_grid(args.grid)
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
            min_history_days=MIN_SESSIONS,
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
    cache = ScoreCache()
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[wf_family.ScheduledParams] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, Rotate3Params]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings, cache)
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        # Ties break toward the wider book: it is the less concentrated bet.
        best_value, best = max(scored, key=lambda item: (item[0], item[1].book))
        spread = [v for v, _ in scored if v > -1e8]
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            "chosen_keep_rank": best.keep_rank,
            "chosen_max_keep": best.max_keep,
            "chosen_book": best.book,
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append(wf_family.ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f})")

    stitched = run_schedule(store, universe, schedule, settings, cache).dropna().sort_index()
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
        best_full: tuple[float, Rotate3Params, pd.Series] | None = None
        for params in combos:
            raw_nav = run_combo(
                store, universe, params, decision_start, schedule[-1].test_end, settings, cache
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
        "strategy": "rotate3_walkforward",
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
             "keep_rank": r["chosen_keep_rank"], "max_keep": r["chosen_max_keep"],
             "book": r["chosen_book"]}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                chosen[["chosen_keep_rank", "chosen_max_keep", "chosen_book"]]
                .drop_duplicates().shape[0]
            ),
            "keep_rank_values": sorted({int(v) for v in chosen["chosen_keep_rank"]}),
            "max_keep_values": sorted({int(v) for v in chosen["chosen_max_keep"]}),
            "book_values": sorted({int(v) for v in chosen["chosen_book"]}),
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
    print(f"cache: {cache.misses} dates computed, {cache.hits} reused")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
