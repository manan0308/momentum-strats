#!/usr/bin/env python3
"""Walk-forward test of fast reversion, slow momentum and their changepoint blend.

Same honesty protocol as ``wf_ram15.py`` / ``wf_rotate3.py``: tune on everything
that ended before the fold opened, trade the next 12 months with the LOCKED
winner, and change parameters inside one uninterrupted out-of-sample portfolio.
Nothing that touches a test window was chosen with data from inside it.

    # the fast sleeve on its own - does buying dips inside uptrends pay?
    python3 wf_fastrev.py --mode rev --out ../../outputs/wf_leap_fastrev/rev

    # the slow book alone at the same weekly cadence, as the control
    python3 wf_fastrev.py --mode rot --out ../../outputs/wf_leap_fastrev/rot

    # constant mix, and the changepoint-switched mix
    python3 wf_fastrev.py --mode blend-static --out ../../outputs/wf_leap_fastrev/blend_static
    python3 wf_fastrev.py --mode blend-cpd    --out ../../outputs/wf_leap_fastrev/blend_cpd

WHAT IS TUNED AND WHAT IS FROZEN
--------------------------------
Frozen, because they are the hypothesis rather than a fitted number:

* the fast score (vol-normalised 5d and 10d weakness, equal weight, ranked
  inside the slow trend gate) - see ``sleeves.compute_rev_cross_section``;
* the slow score (``wf_rotate3.rotate3_score``) AND its book rule at
  ``keep_rank=40, max_keep=5, book=10``, which is the combination the earlier
  rotation walk-forward locked in every one of its ten folds;
* the changepoint statistic and its trailing-quantile threshold mechanism.

Searched, per fold, by the requested selection metric (Calmar by default):

* ``n_rev`` and ``max_hold`` - the size and patience of the fast book;
* ``w_rev`` - the constant mix, in ``blend-static``;
* ``cpd_lookback`` and ``cpd_quantile`` - which regime breaks flip the mix, in
  ``blend-cpd``, where ``w_rev`` itself switches between the frozen
  ``--w-low`` / ``--w-high`` pair.

The rotation control (``--mode rot``) has a single combo, so its walk-forward
is a pure re-run of one parameter set: it exists to price the WEEKLY cadence,
which is the cadence the fast sleeve needs, against the monthly rotation number
the repo already has.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices, point-in-time Nifty 500 membership,
a >= 1cr/63d turnover screen, Groww costs and 5bps slippage. The changepoint
score reads ``data/indices/NIFTY500.csv``.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Sequence

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parents[2]
for _p in (str(_BACKTEST_DIR), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from data_api import (  # noqa: E402
    EQUITIES_CSV_DIR,
    OhlcvStore,
    Universe,
    UniverseSpec,
    load_index,
    load_pit_membership,
)
from engine import (  # noqa: E402
    BacktestResult,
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
from wf_rotate3 import Rotate3Params, ScoreCache, rotate3_weight_fn  # noqa: E402

from sleeves import (  # noqa: E402
    CpdGate,
    RevParams,
    RevSectionCache,
    SleeveCaches,
    blend_weight_fn,
    build_cpd_gate,
    dynamic_reversion_weight_fn,
    reversion_weight_fn,
)

MODES: Final[tuple[str, ...]] = ("rev", "rot", "blend-static", "blend-cpd")
SELECT_METRICS: Final[tuple[str, ...]] = ("calmar", "sharpe", "cagr_pct")
BENCHMARK_INDEX: Final[str] = "NIFTY500"


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LeapParams:
    """One point of the search space, whatever the mode.

    ``w_rev is None`` means the changepoint gate supplies the mix instead of a
    constant. ``w_rev == 0.0`` is the rotation control and ``w_rev == 1.0`` the
    pure reversion sleeve, so all four modes are the same object.
    """

    rev: RevParams
    w_rev: float | None = None
    cpd_lookback: int | None = None
    cpd_quantile: float | None = None

    def __post_init__(self) -> None:
        if (self.w_rev is None) == (self.cpd_lookback is None):
            raise ValueError("exactly one of w_rev or (cpd_lookback, cpd_quantile) is required")
        if self.w_rev is not None and not 0.0 <= self.w_rev <= 1.0:
            raise ValueError("w_rev must be in [0, 1]")
        if self.cpd_lookback is not None and self.cpd_quantile is None:
            raise ValueError("cpd_lookback needs a cpd_quantile")

    @property
    def label(self) -> str:
        if self.w_rev is None:
            return f"{self.rev.label}_cpd{self.cpd_lookback}q{self.cpd_quantile:g}"
        return f"{self.rev.label}_w{self.w_rev:g}"

    def as_dict(self) -> dict[str, Any]:
        return {
            **self.rev.as_dict(),
            "w_rev": None if self.w_rev is None else float(self.w_rev),
            "cpd_lookback": None if self.cpd_lookback is None else int(self.cpd_lookback),
            "cpd_quantile": None if self.cpd_quantile is None else float(self.cpd_quantile),
        }


def build_grid(
    mode: str,
    n_rev: Sequence[int],
    max_hold: Sequence[int],
    w_rev: Sequence[float],
    cpd_lookback: Sequence[int],
    cpd_quantile: Sequence[float],
) -> list[LeapParams]:
    """The cartesian product the mode actually searches over."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if mode == "rot":
        # The fast book is switched off, so its knobs are not degrees of freedom
        # here; one arbitrary-but-fixed RevParams keeps the object shape uniform.
        return [LeapParams(rev=RevParams(n_rev=1, max_hold=5), w_rev=0.0)]

    books = [RevParams(n_rev=int(n), max_hold=int(h)) for n, h in itertools.product(n_rev, max_hold)]
    if mode == "rev":
        combos = [LeapParams(rev=b, w_rev=1.0) for b in books]
    elif mode == "blend-static":
        combos = [
            LeapParams(rev=b, w_rev=float(w)) for b, w in itertools.product(books, w_rev)
        ]
    else:
        combos = [
            LeapParams(rev=b, cpd_lookback=int(lb), cpd_quantile=float(q))
            for b, lb, q in itertools.product(books, cpd_lookback, cpd_quantile)
        ]
    if not combos:
        raise ValueError(f"empty grid for mode {mode!r}")
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# one backtest
# --------------------------------------------------------------------------- #
@dataclass
class GateFactory:
    """Builds (and memoises) the changepoint gates the grid asks for."""

    index_close: pd.Series
    w_low: float
    w_high: float
    _cache: dict[tuple[int, float], CpdGate] | None = None

    def gate(self, lookback: int, quantile: float) -> CpdGate:
        if self._cache is None:
            self._cache = {}
        key = (int(lookback), float(quantile))
        if key not in self._cache:
            self._cache[key] = build_cpd_gate(
                self.index_close, lookback, quantile, self.w_low, self.w_high
            )
        return self._cache[key]


def build_weight_fn(
    params: LeapParams,
    caches: SleeveCaches,
    calendar: pd.DatetimeIndex,
    rot_params: Rotate3Params,
    gates: GateFactory,
):
    """The engine callback for one parameter point."""
    slow = rotate3_weight_fn(rot_params, caches.rot)
    if params.w_rev == 0.0:
        # Nothing the fast book does can survive a zero weight, so skip it and
        # spare the feature pass; the slow book is bit-for-bit what the blend
        # would have produced.
        return slow
    fast = reversion_weight_fn(params.rev, caches.rev, calendar)
    if params.w_rev == 1.0:
        return fast
    if params.w_rev is not None:
        return blend_weight_fn(fast, slow, w_rev=params.w_rev)
    assert params.cpd_lookback is not None and params.cpd_quantile is not None
    return blend_weight_fn(
        fast, slow, gate=gates.gate(params.cpd_lookback, params.cpd_quantile)
    )


def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: LeapParams,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
    caches: SleeveCaches,
    calendar: pd.DatetimeIndex,
    rot_params: Rotate3Params,
    gates: GateFactory,
) -> BacktestResult:
    """One blended backtest over ``[start, end]``."""
    cfg = PortfolioConfig(
        strategy=f"leap_fastrev_{params.label}",
        rebalance=settings.rebalance,
        top_n=params.rev.n_rev + rot_params.book,
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    return run_portfolio_backtest(
        store,
        cfg,
        start,
        end,
        weight_fn=build_weight_fn(params, caches, calendar, rot_params, gates),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )


def scheduled_weight_fn(
    schedule: Sequence[wf_family.ScheduledParams],
    caches: SleeveCaches,
    calendar: pd.DatetimeIndex,
    rot_params: Rotate3Params,
    gates: GateFactory,
):
    """Dispatch locked fold parameters while preserving both sleeves' state."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")

    def active(as_of: pd.Timestamp) -> LeapParams:
        item = next(
            (item for item in schedule if item.active_start <= as_of <= item.active_end),
            None,
        )
        if item is None:
            raise RuntimeError(f"no locked parameters cover decision date {as_of.date()}")
        if not isinstance(item.params, LeapParams):
            raise TypeError(f"expected LeapParams, got {type(item.params).__name__}")
        return item.params

    fast = dynamic_reversion_weight_fn(lambda date: active(date).rev, caches.rev, calendar)
    slow = rotate3_weight_fn(rot_params, caches.rot)
    all_rotation = all(item.params.w_rev == 0.0 for item in schedule)
    all_reversion = all(item.params.w_rev == 1.0 for item in schedule)

    def weight_fn(view: MarketView) -> pd.Series:
        params = active(view.as_of)
        if all_rotation:
            return slow(view)
        if all_reversion:
            return fast(view)

        # Both stateful sleeves must advance even when the current mixture puts
        # zero weight on one of them, otherwise it can later reappear stale.
        fast_book = fast(view)
        slow_book = slow(view)
        if params.w_rev is not None:
            share = float(params.w_rev)
        else:
            assert params.cpd_lookback is not None and params.cpd_quantile is not None
            share = gates.gate(params.cpd_lookback, params.cpd_quantile).state_on(view.as_of)[0]
        index = fast_book.index.union(slow_book.index)
        if len(index) == 0:
            return pd.Series(dtype=float)
        combined = (
            share * fast_book.reindex(index).fillna(0.0)
            + (1.0 - share) * slow_book.reindex(index).fillna(0.0)
        )
        return combined[combined > 0.0]

    return weight_fn


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: Sequence[wf_family.ScheduledParams],
    settings: RunSettings,
    caches: SleeveCaches,
    calendar: pd.DatetimeIndex,
    rot_params: Rotate3Params,
    gates: GateFactory,
) -> BacktestResult:
    """Run all blind folds in one portfolio, without resetting sleeve state."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = schedule[0].test_start
    schedule, decision_start = wf_family.seed_first_oos_decision(
        schedule, store.calendar()
    )
    cfg = PortfolioConfig(
        strategy="leap_fastrev_continuous_walkforward",
        rebalance=settings.rebalance,
        top_n=max(item.params.rev.n_rev + rot_params.book for item in schedule),
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store,
        cfg,
        decision_start,
        schedule[-1].test_end,
        weight_fn=scheduled_weight_fn(schedule, caches, calendar, rot_params, gates),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    result.nav = pd.Series(result.nav).loc[oos_start:]
    result.nav.iloc[0] = 1.0
    if result.nav_gross is not None:
        result.nav_gross = pd.Series(result.nav_gross).loc[oos_start:]
    result.exposure = pd.Series(result.exposure).loc[oos_start:]
    result.start = str(pd.Timestamp(oos_start).date())
    return result


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    return float(performance_metrics(nav).get(name, float("nan")))


# --------------------------------------------------------------------------- #
# diagnostics
# --------------------------------------------------------------------------- #
def trade_diagnosis(trades: pd.DataFrame) -> dict[str, Any]:
    """Per-lot statistics: the answer to 'is this sleeve earning or churning?'.

    A lot is one symbol's uninterrupted stay in the COMBINED book, so in a blend
    a name both sleeves hold shows up once, not twice. In ``--mode rev`` there
    is only the one sleeve, so every lot is a reversion trade.
    """
    if trades is None or trades.empty or "net_return_pct" not in trades.columns:
        return {"n_trades": 0}
    pnl = pd.to_numeric(trades["net_return_pct"], errors="coerce").dropna()
    if pnl.empty:
        return {"n_trades": 0}
    wins, losses = pnl[pnl > 0.0], pnl[pnl < 0.0]
    hold = pd.to_numeric(trades.get("hold_sessions"), errors="coerce").dropna()
    gains, pains = float(wins.sum()), float(-losses.sum())
    return {
        "n_trades": int(len(pnl)),
        "win_rate_pct": round(float((pnl > 0.0).mean() * 100.0), 2),
        "avg_net_return_pct": round(float(pnl.mean()), 3),
        "median_net_return_pct": round(float(pnl.median()), 3),
        "avg_win_pct": round(float(wins.mean()), 3) if len(wins) else None,
        "avg_loss_pct": round(float(losses.mean()), 3) if len(losses) else None,
        "win_loss_ratio": (
            round(float(wins.mean() / abs(losses.mean())), 3) if len(wins) and len(losses) else None
        ),
        "profit_factor": round(gains / pains, 3) if pains > 0.0 else None,
        "avg_hold_sessions": round(float(hold.mean()), 2) if len(hold) else None,
        "median_hold_sessions": round(float(hold.median()), 1) if len(hold) else None,
    }


def cost_drag(net: pd.Series, gross: pd.Series) -> dict[str, Any]:
    """Annualised gap between the friction-free and the paid-for curve."""
    if len(net) < 2 or len(gross) < 2:
        return {}
    net_cagr = _metric(net, "cagr_pct")
    gross_cagr = _metric(gross, "cagr_pct")
    return {
        "cagr_gross_pct": round(gross_cagr, 3),
        "cagr_net_pct": round(net_cagr, 3),
        "cost_drag_pct_per_year": round(gross_cagr - net_cagr, 3),
    }


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
def main() -> int:
    validate_research_cli_args()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--n-rev", default="5,10", help="fast book size axis")
    p.add_argument("--max-hold", default="5,10", help="fast book patience axis, in sessions")
    p.add_argument("--w-rev", default="0.2,0.4", help="static mix axis (blend-static)")
    p.add_argument("--cpd-lookback", default="21,63", help="changepoint window axis (blend-cpd)")
    p.add_argument("--cpd-quantile", default="0.7,0.85",
                   help="trailing severity quantile that counts as a break (blend-cpd)")
    p.add_argument("--w-low", type=float, default=0.2,
                   help="mix in a calm regime; frozen, not searched")
    p.add_argument("--w-high", type=float, default=0.6,
                   help="mix once the changepoint gate fires; frozen, not searched")
    p.add_argument("--keep-rank", type=int, default=40, help="frozen rotation book rule")
    p.add_argument("--max-keep", type=int, default=5, help="frozen rotation book rule")
    p.add_argument("--book", type=int, default=10, help="frozen rotation book rule")
    p.add_argument("--train-start", default="2014-01-01")
    p.add_argument("--first-test-start", default="2017-01-01")
    p.add_argument("--end", default="2026-07-24")
    p.add_argument("--warmup-start", default="2012-01-01",
                   help="prices loaded from here so 2014 signals have full lookbacks")
    p.add_argument("--legacy-pit-prices", action="store_true")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", choices=SELECT_METRICS, default="calmar")
    p.add_argument("--rebalance", default="weekly")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument("--min-turnover-cr", type=float, default=1.0)
    p.add_argument("--turnover-window", type=int, default=63)
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)

    started = time.time()
    ints = lambda text: [int(v) for v in text.split(",") if v.strip()]  # noqa: E731
    floats = lambda text: [float(v) for v in text.split(",") if v.strip()]  # noqa: E731
    combos = build_grid(
        args.mode,
        ints(args.n_rev),
        ints(args.max_hold),
        floats(args.w_rev),
        ints(args.cpd_lookback),
        floats(args.cpd_quantile),
    )
    rot_params = Rotate3Params(
        keep_rank=args.keep_rank, max_keep=args.max_keep, book=args.book
    )

    membership = load_pit_membership()
    symbols = membership.symbols
    source_label = "legacy PIT CSVs" if args.legacy_pit_prices else "canonical adjusted tape"
    print(f"[{args.mode}] loading {len(symbols)} official-membership aliases from {source_label} "
          f"({args.warmup_start} -> {args.end})")
    store, coverage = load_pit_price_store(
        symbols, args.warmup_start, args.end,
        legacy_pit_prices=args.legacy_pit_prices,
    )
    print(f"  store: {len(store)} symbols  {coverage}")

    universe = Universe(
        store,
        UniverseSpec(
            pit_nifty500=True,
            min_turnover_cr=args.min_turnover_cr,
            turnover_window=args.turnover_window,
            min_history_days=260,
        ),
        membership=membership,
    )
    calendar = store.calendar()
    sessions = store.sessions(args.train_start, args.end)
    breadth = universe.eligible_panel.loc[sessions].sum(axis=1)
    print(f"  sessions {sessions[0].date()} -> {sessions[-1].date()} ({len(sessions)}), "
          f"eligible names/day: min {int(breadth.min())} median {int(breadth.median())} "
          f"max {int(breadth.max())}")

    index_close = load_index(BENCHMARK_INDEX)["close"]
    gates = GateFactory(index_close=index_close, w_low=args.w_low, w_high=args.w_high)

    folds = fold_edges(sessions, args.first_test_start, args.test_months)
    settings = RunSettings(
        rebalance=args.rebalance,
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
    )
    caches = SleeveCaches(rev=RevSectionCache(), rot=ScoreCache())
    print(f"  {len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests, "
          f"{args.rebalance} rebalance, select by {args.select_by})")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[wf_family.ScheduledParams] = []
    chosen_gate_keys: set[tuple[int, float]] = set()

    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, LeapParams]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings, caches,
                            calendar, rot_params, gates).nav
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        # Ties break toward the SMALLER fast book: it is the cheaper bet, so a
        # tie should not be resolved in favour of more turnover.
        best_value, best = max(scored, key=lambda item: (item[0], -item[1].rev.n_rev))
        spread = [v for v, _ in scored if v > -1e8]
        if best.cpd_lookback is not None:
            assert best.cpd_quantile is not None
            chosen_gate_keys.add((int(best.cpd_lookback), float(best.cpd_quantile)))
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            **best.as_dict(),
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append(wf_family.ScheduledParams(best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose {best.label} (train {args.select_by} {best_value:.2f})")

    continuous = run_schedule(
        store, universe, schedule, settings, caches, calendar, rot_params, gates
    )
    stitched = pd.Series(continuous.nav).dropna().sort_index()
    stitched_gross = pd.Series(continuous.gross_nav()).reindex(stitched.index)
    exposure_all = pd.Series(continuous.exposure).reindex(stitched.index)
    turnover = float(continuous.config_extra.get("turnover_annual", np.nan))
    expected = sessions[(sessions >= schedule[0].test_start) & (sessions <= schedule[-1].test_end)]
    if not stitched.index.equals(expected):
        raise ValueError(
            "continuous OOS run does not cover the exact session grid "
            f"(missing={len(expected.difference(stitched.index))}, "
            f"extra={len(stitched.index.difference(expected))})"
        )

    for row, item in zip(fold_rows, schedule):
        fold_nav = wf_family._continuous_fold_nav(stitched, item.test_start, item.test_end)
        oos_return = float(fold_nav.iloc[-1] / fold_nav.iloc[0] - 1.0)
        fold_exposure = exposure_all.loc[item.test_start:item.test_end]
        row["oos_return_pct"] = round(oos_return * 100.0, 2)
        row["oos_max_drawdown_pct"] = round(_metric(fold_nav, "max_drawdown_pct"), 2)
        # The engine exposes exact turnover for the uninterrupted run, not a
        # synthetic per-fold restart. Keep the historical column for readers,
        # with its scope stated explicitly in summary.json.
        row["oos_turnover_annual"] = round(turnover, 3)
        row["oos_exposure_avg"] = round(float(fold_exposure.mean()), 4)
        print(f"  fold {row['fold']}/{len(schedule)} OOS {oos_return * 100:+.1f}%")

    args.out.mkdir(parents=True, exist_ok=True)

    reference: dict[str, Any] | None = None
    if args.full_reference:
        print("hindsight reference: best single parameter set over the whole span")
        best_full: tuple[float, LeapParams, pd.Series] | None = None
        for params in combos:
            nav = run_combo(store, universe, params, sessions[0], sessions[-1], settings,
                            caches, calendar, rot_params, gates).nav
            value = _metric(nav, args.select_by)
            value = value if np.isfinite(value) else -1e9
            if best_full is None or value > best_full[0]:
                best_full = (value, params, nav)
        assert best_full is not None
        _, params_full, nav_full = best_full
        reference = {
            "note": "in-sample: parameters picked with full knowledge of the whole period",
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

    for name, series in (("equity_curve.csv", stitched), ("equity_curve_gross.csv", stitched_gross)):
        curve = series.rename_axis("date").reset_index()
        curve.columns = ["date", "nav"]
        curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
        curve.to_csv(args.out / name, index=False)

    trades = (
        continuous.trades_detail.copy()
        if continuous.trades_detail is not None and not continuous.trades_detail.empty
        else pd.DataFrame()
    )
    if not trades.empty:
        entry_dates = pd.to_datetime(trades["entry_date"])
        fold_number = pd.Series(pd.NA, index=trades.index, dtype="Int64")
        for i, item in enumerate(schedule, 1):
            fold_number.loc[(entry_dates >= item.test_start) & (entry_dates <= item.test_end)] = i
        trades.insert(0, "fold", fold_number)
        trades.to_csv(args.out / "trades_oos.csv", index=False)

    gate_traces: list[dict[str, Any]] = []
    if chosen_gate_keys:
        oos_sessions = pd.DatetimeIndex(stitched.index)
        for lookback, quantile in sorted(chosen_gate_keys):
            gate = gates.gate(lookback, quantile)
            trace = gate.trace(oos_sessions)
            trace.insert(0, "cpd_quantile", quantile)
            trace.insert(0, "cpd_lookback", lookback)
            gate_traces.append(trace)
        pd.concat(gate_traces, ignore_index=True).to_csv(args.out / "cpd_trace.csv", index=False)

    subslice = stitched.loc[pd.Timestamp(args.subslice_start):]
    chosen = pd.DataFrame(fold_rows)
    summary: dict[str, Any] = {
        "strategy": f"leap_fastrev_{args.mode}",
        "mode": "portfolio-walkforward",
        "sleeve_mode": args.mode,
        "start": str(stitched.index[0].date()),
        "end": str(stitched.index[-1].date()),
        "universe": f"pit_nifty500;turnover>={args.min_turnover_cr:g}cr/{args.turnover_window}d",
        "price_source": coverage.get("price_path") or (
            f"{PIT_PRICE_DIR} spliced with {EQUITIES_CSV_DIR} after 2026-04-24"
        ),
        "data_posture": "legacy-diagnostic" if args.legacy_pit_prices else "canonical",
        "cost_model": args.cost_model,
        "cost_bps": args.cost_bps,
        "slippage_bps": args.slippage_bps,
        "capital": args.capital,
        "rebalance": args.rebalance,
        "n_folds": len(folds),
        "select_by": args.select_by,
        "train_start": args.train_start,
        "first_test_start": args.first_test_start,
        "test_months": args.test_months,
        "frozen_rotation_params": rot_params.as_dict(),
        "cpd_w_low": args.w_low,
        "cpd_w_high": args.w_high,
        "grid": {
            "n_rev": ints(args.n_rev),
            "max_hold": ints(args.max_hold),
            "w_rev": floats(args.w_rev),
            "cpd_lookback": ints(args.cpd_lookback),
            "cpd_quantile": floats(args.cpd_quantile),
            "n_combos": len(combos),
        },
        "chosen_params_by_fold": [
            {"fold": r["fold"], "test_start": r["test_start"], **{
                k: r[k] for k in ("n_rev", "max_hold", "w_rev", "cpd_lookback", "cpd_quantile")
            }}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                chosen[["n_rev", "max_hold", "w_rev", "cpd_lookback", "cpd_quantile"]]
                .astype(str).drop_duplicates().shape[0]
            ),
        },
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_hit_rate_pct": round(float((chosen["oos_return_pct"] > 0.0).mean() * 100.0), 1),
        "turnover_annual_oos_mean": round(turnover, 3),
        "turnover_annual_oos_by_fold": [round(turnover, 3)] * len(folds),
        "turnover_annual_scope": "one continuous OOS run; repeated in legacy fold column",
        "exposure_avg_oos": round(float(exposure_all.mean()), 4),
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
        **_round_metrics(stitched),
        **cost_drag(stitched, stitched_gross),
        "trade_diagnosis": trade_diagnosis(trades),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            **_round_metrics(subslice),
        },
        "full_period_reference": reference,
        "cache": caches.stats(),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows, "coverage": coverage}, indent=2)
    )
    chosen.to_csv(args.out / "folds.csv", index=False)

    metrics = performance_metrics(stitched)
    print(f"\nContinuous OOS {stitched.index[0].date()} -> {stitched.index[-1].date()}: "
          f"CAGR {metrics['cagr_pct']:.2f}%  Sharpe {metrics['sharpe']:.2f}  "
          f"MaxDD {metrics['max_drawdown_pct']:.1f}%  Calmar {metrics['calmar']:.2f}")
    print(f"turnover {summary['turnover_annual_oos_mean']:.1f}x/yr  "
          f"cost drag {summary.get('cost_drag_pct_per_year')}%/yr  "
          f"exposure {summary['exposure_avg_oos']:.2f}")
    print(f"trades: {summary['trade_diagnosis']}")
    print(f"cache: {caches.stats()}")
    print(f"wrote {args.out}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
