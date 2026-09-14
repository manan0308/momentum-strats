#!/usr/bin/env python3
"""Honest walk-forward test of the RAM-15 family (risk-adjusted momentum, 15 names).

Tune on the early years, trade the next 12 months with the LOCKED winner, and roll
the parameter schedule through one uninterrupted out-of-sample portfolio:

    python3 wf_ram15.py --out outputs/wf_ram15

Every parameter used in a test window was chosen with data that ended before
that window opened. Holdings and pending orders survive fold boundaries, so the
curve is what a live trader could have earned. Comparing it with the hindsight
best fixed parameters over the identical OOS dates (see ``--full-reference``)
is the honesty gap.

WHAT THIS IS A MODEL OF
-----------------------
``strategies/fable15/engine/bt.py::build_scores`` reduced to its momentum core:

    ramom_h = close.pct_change(h) / (63d annualised vol, floored at 0.10)
    score   = w3m * zscore(ramom_63) + w6m * zscore(ramom_126)      [w3m = 1 - w6m]
    gate    = close > EMA200  AND  126-session return > 0
    book    = top ``n_hold`` surviving names, equal weight

Deliberate simplifications versus the production RAM-15 (each one removes a
degree of freedom rather than adding one, so this is a *conservative* read):

1. No ATR-inverse position sizing - equal weight instead.
2. No sector RRG bonus, no 252d horizon, no 52w-high / FIP / volume sleeves,
   no regime exposure throttle, no vol targeting, no holding buffer.
3. When fewer than ``n_hold`` names pass the gate, each survivor still gets
   ``1 / n_hold`` and the remainder sits in cash. bt.py instead skips the
   rebalance entirely; holding cash is the more natural reading of a trend
   gate and it is what makes the gate cost something in a chop.
4. Monthly rebalance (the engine's cadence) rather than weekly.
5. ``ramom`` copies bt.py exactly: return divided by vol, with no ``sqrt(h)``
   term. That term would be a constant per horizon and each horizon is
   z-scored on its own, so it cannot change a single holding either way.

DATA
----
Prices come from the canonical, corporate-action-adjusted tape
``data/db/all_market_adjusted.parquet``.  Point-in-time official Nifty 500
membership remains a separate eligibility gate, so dead companies are retained
without maintaining a second price history.  Of 1,075 membership aliases, all
real companies resolve; the only nine absent labels are ``DUMMY*`` corporate-
action placeholders that were never tradable securities.

The frozen PIT/equities CSV splice remains available only with
``--legacy-pit-prices`` for exact historical reproduction.  It is labelled a
legacy diagnostic and is never the default research input.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Iterable, Sequence

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_api import (  # noqa: E402
    CausalGlitchUniverse,
    DATA_DIR,
    EQUITIES_CSV_DIR,
    OhlcvStore,
    Universe,
    UniverseSpec,
    load_index,
    load_ohlcv_csv,
    load_pit_membership,
)
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
    benchmark_curve,
)
from research_protocol import DEFAULT_PROTOCOL, protocol_metadata  # noqa: E402

PIT_PRICE_DIR: Final[Path] = DATA_DIR / "pit" / "pit_nifty500_package" / "prices" / "dhan"

TRADING_DAYS: Final[float] = 252.0
TAIL_SESSIONS: Final[int] = 600  # enough for EMA200 to forget its warm-up
MIN_SESSIONS: Final[int] = 130  # 126-session momentum plus a spare bar
FFILL_LIMIT: Final[int] = 5
VOL_WINDOW: Final[int] = 63
VOL_MIN_PERIODS: Final[int] = 40
VOL_FLOOR: Final[float] = 0.10
EMA_SPAN: Final[int] = 200
EMA_MIN_PERIODS: Final[int] = 100
Z_CLIP: Final[float] = 3.0
SELECT_METRICS: Final[tuple[str, ...]] = ("sharpe", "calmar", "cagr_pct")


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Ram15Params:
    """The two knobs this study is allowed to tune."""

    w6m: float
    n_hold: int

    def __post_init__(self) -> None:
        if not 0.0 <= self.w6m <= 1.0:
            raise ValueError("w6m must be in [0, 1]")
        if self.n_hold < 1:
            raise ValueError("n_hold must be >= 1")

    @property
    def w3m(self) -> float:
        return 1.0 - self.w6m

    @property
    def label(self) -> str:
        return f"w6m{self.w6m:g}_n{self.n_hold}"

    def as_dict(self) -> dict[str, float]:
        return {"w6m": float(self.w6m), "n_hold": int(self.n_hold)}


def parse_grid(text: str) -> list[Ram15Params]:
    """``'w6m=0.5,0.7;n_hold=10,15'`` -> the cartesian product as parameter objects."""
    axes: dict[str, list[str]] = {}
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        name, _, values = part.partition("=")
        axes[name.strip()] = [v.strip() for v in values.split(",") if v.strip()]
    unknown = set(axes) - {"w6m", "n_hold"}
    if unknown:
        raise ValueError(f"unknown grid axes: {sorted(unknown)}")
    if set(axes) != {"w6m", "n_hold"}:
        raise ValueError("grid needs both w6m and n_hold axes")
    combos = [
        Ram15Params(w6m=float(w), n_hold=int(n))
        for w, n in itertools.product(axes["w6m"], axes["n_hold"])
    ]
    if not combos:
        raise ValueError("empty --grid")
    if len(combos) > 200:
        raise ValueError(f"grid has {len(combos)} combos; keep it under 200")
    return combos


# --------------------------------------------------------------------------- #
# the RAM-15 score
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class CrossSection:
    """One rebalance date's params-independent inputs to the RAM-15 score."""

    z3: pd.Series
    z6: pd.Series
    gate: pd.Series
    eligible: tuple[str, ...]

    @property
    def empty(self) -> bool:
        return self.z3.empty


def _zscore(values: pd.Series) -> pd.Series:
    """Cross-sectional z-score clipped to +/-3, matching ``bt.py::zscore``."""
    clean = values.replace([np.inf, -np.inf], np.nan)
    sd = float(clean.std())
    if not np.isfinite(sd) or sd <= 0.0:
        return pd.Series(np.nan, index=clean.index, dtype=float)
    return ((clean - float(clean.mean())) / sd).clip(-Z_CLIP, Z_CLIP)


def _empty_cross_section(eligible: tuple[str, ...]) -> CrossSection:
    blank = pd.Series(dtype=float)
    return CrossSection(blank, blank, pd.Series(dtype=bool), eligible)


def compute_cross_section(view: MarketView, eligible: tuple[str, ...]) -> CrossSection:
    """Risk-adjusted momentum z-scores and the trend gate, as of ``view.as_of``.

    Every input is a trailing window of the truncated panel, so nothing here can
    see past the rebalance date.
    """
    panel = view.panel("close")
    names = [s for s in eligible if s in panel.columns]
    if len(panel) < MIN_SESSIONS or not names:
        return _empty_cross_section(eligible)

    window = panel.iloc[-TAIL_SESSIONS:].loc[:, names].ffill(limit=FFILL_LIMIT)
    if len(window) < MIN_SESSIONS:
        return _empty_cross_section(eligible)

    returns = window.pct_change(fill_method=None)
    vol63 = returns.rolling(VOL_WINDOW, min_periods=VOL_MIN_PERIODS).std().iloc[-1] * np.sqrt(
        TRADING_DAYS
    )
    denominator = vol63.clip(lower=VOL_FLOOR)
    mom63 = window.pct_change(63, fill_method=None).iloc[-1]
    mom126 = window.pct_change(126, fill_method=None).iloc[-1]
    ema200 = window.ewm(span=EMA_SPAN, min_periods=EMA_MIN_PERIODS).mean().iloc[-1]

    gate = ((window.iloc[-1] > ema200) & (mom126 > 0.0)).fillna(False).astype(bool)
    return CrossSection(
        z3=_zscore(mom63 / denominator),
        z6=_zscore(mom126 / denominator),
        gate=gate,
        eligible=eligible,
    )


class CrossSectionCache:
    """Memoises cross-sections by date across parameter combos and folds.

    The z-scores depend only on prices up to the rebalance date and on that
    date's eligible set - never on the parameters - so the same date recomputed
    inside a later fold would produce identical numbers. Caching turns a
    9-combo x 10-fold sweep into one feature pass, and the eligibility check
    below makes the assumption fail loudly rather than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, CrossSection] = {}
        self.hits = 0
        self.misses = 0

    def cross_section(self, view: MarketView) -> CrossSection:
        eligible = tuple(view.eligible)
        cached = self._by_date.get(view.as_of)
        if cached is not None:
            if cached.eligible != eligible:
                raise RuntimeError(
                    f"eligible set changed for {view.as_of.date()} "
                    f"({len(cached.eligible)} -> {len(eligible)}); the cache would lie"
                )
            self.hits += 1
            return cached
        self.misses += 1
        computed = compute_cross_section(view, eligible)
        self._by_date[view.as_of] = computed
        return computed


def ram15_weight_fn(params: Ram15Params, cache: CrossSectionCache | None = None):
    """Build the engine ``weight_fn`` for one RAM-15 parameter set."""
    shared = cache if cache is not None else CrossSectionCache()

    def weight_fn(view: MarketView) -> pd.Series:
        section = shared.cross_section(view)
        if section.empty:
            return pd.Series(dtype=float)
        # Weighted mean renormalised over the horizons that actually resolved,
        # exactly as bt.py::blend does, so a name with only one live horizon is
        # not penalised for the missing one.
        numerator = params.w3m * section.z3.fillna(0.0) + params.w6m * section.z6.fillna(0.0)
        denominator = params.w3m * section.z3.notna() + params.w6m * section.z6.notna()
        score = (numerator / denominator.replace(0.0, np.nan)).where(section.gate).dropna()
        if score.empty:
            return pd.Series(dtype=float)
        picks = list(score.sort_values(ascending=False).index[: params.n_hold])
        # Short book => the balance stays in cash rather than concentrating.
        return pd.Series(1.0 / params.n_hold, index=picks, dtype=float)

    return weight_fn


# --------------------------------------------------------------------------- #
# data
# --------------------------------------------------------------------------- #
def _splice_tail(primary: pd.DataFrame, tail: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Extend ``primary`` with ``tail`` rows after its last bar, rescaled to level."""
    joint = primary.index[-1]
    extra = tail.loc[tail.index > joint]
    if extra.empty:
        return primary, False
    common = primary.index.intersection(tail.index)
    if len(common) == 0:
        return primary, False
    reference = common[-1]
    base = float(tail.at[reference, "close"])
    if not np.isfinite(base) or base <= 0.0:
        return primary, False
    ratio = float(primary.at[reference, "close"]) / base
    if not np.isfinite(ratio) or ratio <= 0.0:
        return primary, False
    scaled = extra.copy()
    for column in ("open", "high", "low", "close"):
        scaled[column] = scaled[column] * ratio
    return pd.concat([primary, scaled]), True


def load_pit_price_store(
    symbols: Sequence[str],
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    primary_dir: Path = PIT_PRICE_DIR,
    tail_dir: Path = EQUITIES_CSV_DIR,
    *,
    legacy_pit_prices: bool = False,
) -> tuple[OhlcvStore, dict[str, Any]]:
    """Official-membership labels on the canonical adjusted price tape.

    Frozen PIT CSVs remain available only through ``legacy_pit_prices=True``
    (or explicit non-default directories) for historical reproduction. Missing
    official aliases are returned explicitly in coverage, never hidden.
    """
    explicit_legacy_dirs = (
        Path(primary_dir).resolve() != PIT_PRICE_DIR.resolve()
        or Path(tail_dir).resolve() != EQUITIES_CSV_DIR.resolve()
    )
    if not legacy_pit_prices and not explicit_legacy_dirs:
        from all_market_data import ADJUSTED_PARQUET, load_all_market_store
        from data_sources import all_market_entity_maps

        requested = list(dict.fromkeys(str(symbol) for symbol in symbols))
        store = load_all_market_store(requested, start, end)
        known_symbols = set(all_market_entity_maps()[0])
        missing = sorted(set(requested) - known_symbols)
        inactive = sorted((set(requested) & known_symbols) - set(store.symbols))
        return store, {
            "source": "canonical_all_market_adjusted",
            "price_path": str(ADJUSTED_PARQUET),
            "requested_aliases": len(requested),
            "loaded_aliases": len(store),
            "missing": len(missing),
            "missing_aliases": missing,
            "inactive_in_window": len(inactive),
            "legacy_pit_prices": False,
        }

    primary = load_ohlcv_csv(symbols, start=start, end=end, directory=primary_dir)
    try:
        tail = load_ohlcv_csv(symbols, start=start, end=end, directory=tail_dir)
    except ValueError:
        tail = None

    frames: dict[str, pd.DataFrame] = {}
    stats: dict[str, Any] = {
        "source": "legacy_pit_csv_splice", "legacy_pit_prices": True,
        "primary_only": 0, "spliced": 0, "tail_only": 0, "missing": 0,
    }
    for symbol in dict.fromkeys(symbols):
        head = primary.frame(symbol) if symbol in primary else None
        rest = tail.frame(symbol) if (tail is not None and symbol in tail) else None
        if head is None and rest is None:
            stats["missing"] += 1
            continue
        if head is None:
            frames[symbol] = rest  # type: ignore[assignment]
            stats["tail_only"] += 1
            continue
        if rest is None:
            frames[symbol] = head
            stats["primary_only"] += 1
            continue
        merged, extended = _splice_tail(head, rest)
        frames[symbol] = merged
        stats["spliced" if extended else "primary_only"] += 1
    return OhlcvStore(frames, normalize=False), stats


# --------------------------------------------------------------------------- #
# folds
# --------------------------------------------------------------------------- #
def fold_edges(
    sessions: pd.DatetimeIndex, first_test_start: pd.Timestamp | str, test_months: int
) -> list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]]:
    """(train_start, test_start, test_end) triples, train expanding from the first session.

    Bounds are inclusive on both ends; the train window for a fold is
    ``[train_start, test_start - 1 day]``.
    """
    if test_months < 1:
        raise ValueError("test_months must be >= 1")
    if len(sessions) < 2:
        raise ValueError("need at least two sessions")
    train_start = pd.Timestamp(sessions[0])
    last = pd.Timestamp(sessions[-1])
    test_start = pd.Timestamp(first_test_start)
    if test_start <= train_start:
        raise ValueError("first_test_start must fall after the first session")

    edges: list[tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]] = []
    while test_start <= last:
        test_end = min(test_start + pd.DateOffset(months=test_months) - pd.Timedelta(days=1), last)
        in_window = sessions[(sessions >= test_start) & (sessions <= test_end)]
        in_train = sessions[(sessions >= train_start) & (sessions < test_start)]
        if len(in_window) >= 2 and len(in_train) >= 2:
            edges.append((train_start, test_start, test_end))
        test_start = test_end + pd.Timedelta(days=1)
    if not edges:
        raise ValueError("window too short for the requested fold layout")
    return edges


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RunSettings:
    rebalance: str
    cost_model: str
    cost_bps: float
    slippage_bps: float
    capital: float
    max_participation_pct: float = 0.0
    impact_coefficient_bps: float = 0.0
    impact_cap_bps: float = 0.0
    adv_window: int = 20


def run_combo(
    store: OhlcvStore,
    universe: Universe,
    params: Ram15Params,
    start: pd.Timestamp,
    end: pd.Timestamp,
    settings: RunSettings,
    cache: CrossSectionCache,
) -> pd.Series:
    """One RAM-15 backtest over ``[start, end]``; returns the daily NAV."""
    cfg = PortfolioConfig(
        strategy=f"ram15_{params.label}",
        rebalance=settings.rebalance,
        top_n=params.n_hold,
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
        weight_fn=ram15_weight_fn(params, cache),
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    return pd.Series(result.nav)


def _decision_schedule(
    schedule: Sequence[tuple[Ram15Params, pd.Timestamp, pd.Timestamp]],
    calendar: pd.DatetimeIndex,
) -> tuple[list[tuple[Ram15Params, pd.Timestamp, pd.Timestamp]], pd.Timestamp]:
    """Move every fold's parameters to the session that makes its first OOS trade."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    active_starts: list[pd.Timestamp] = []
    for _, test_start, _ in schedule:
        prior = calendar[calendar < pd.Timestamp(test_start)]
        if len(prior) == 0:
            raise ValueError("continuous OOS run needs one pre-OOS decision session per fold")
        active_starts.append(pd.Timestamp(prior[-1]))
    if len(set(active_starts)) != len(active_starts):
        raise ValueError("continuous OOS folds do not have distinct decision sessions")

    execution_schedule: list[tuple[Ram15Params, pd.Timestamp, pd.Timestamp]] = []
    for position, ((params, _, test_end), active_start) in enumerate(
        zip(schedule, active_starts)
    ):
        if position + 1 < len(active_starts):
            prior = calendar[calendar < active_starts[position + 1]]
            if len(prior) == 0:
                raise ValueError("continuous OOS schedule cannot partition decision sessions")
            active_end = pd.Timestamp(prior[-1])
        else:
            active_end = pd.Timestamp(test_end)
        if active_end < active_start:
            raise ValueError("continuous OOS decision window is empty")
        execution_schedule.append((params, active_start, active_end))
    return execution_schedule, active_starts[0]


def _normalize_continuous_oos_curve(
    raw_nav: pd.Series,
    decision_start: pd.Timestamp,
    expected_sessions: pd.DatetimeIndex,
) -> pd.Series:
    """Use the hidden decision row as the baseline and publish exact OOS sessions."""
    nav = pd.Series(raw_nav).dropna().sort_index()
    if not nav.index.is_unique:
        raise ValueError("continuous OOS curve has duplicate sessions")
    decision_start = pd.Timestamp(decision_start)
    expected = pd.DatetimeIndex(expected_sessions)
    if decision_start not in nav.index:
        raise ValueError("continuous OOS curve is missing its decision baseline")
    missing = expected.difference(nav.index)
    extra = nav.index.difference(expected.union(pd.DatetimeIndex([decision_start])))
    if len(missing) or len(extra):
        raise ValueError(
            f"continuous OOS curve does not match its session grid: "
            f"missing={len(missing)} extra={len(extra)}"
        )
    baseline = float(nav.loc[decision_start])
    if not np.isfinite(baseline) or baseline <= 0:
        raise ValueError("continuous OOS decision baseline must be positive")
    published = (nav / baseline).reindex(expected)
    if len(published):
        published.iloc[0] = 1.0
    published.name = "nav"
    return published


def run_schedule(
    store: OhlcvStore,
    universe: Universe,
    schedule: Sequence[tuple[Ram15Params, pd.Timestamp, pd.Timestamp]],
    settings: RunSettings,
    cache: CrossSectionCache,
) -> pd.Series:
    """One uninterrupted OOS run whose locked parameters change by fold."""
    if not schedule:
        raise ValueError("empty OOS parameter schedule")
    oos_start = pd.Timestamp(schedule[0][1])
    calendar = store.calendar()
    execution_schedule, decision_start = _decision_schedule(schedule, calendar)
    callbacks = {
        params: ram15_weight_fn(params, cache)
        for params, _, _ in execution_schedule
    }

    def weight_fn(view: MarketView) -> pd.Series:
        params = next(
            (p for p, start, end in execution_schedule if start <= view.as_of <= end),
            None,
        )
        if params is None:
            raise RuntimeError(f"no locked parameters cover decision date {view.as_of.date()}")
        return callbacks[params](view)

    cfg = PortfolioConfig(
        strategy="ram15_continuous_walkforward",
        rebalance=settings.rebalance,
        top_n=max(params.n_hold for params, _, _ in execution_schedule),
        cost_model=settings.cost_model,
        cost_bps=settings.cost_bps,
        capital=settings.capital,
        slippage_bps=settings.slippage_bps,
    )
    result = run_portfolio_backtest(
        store,
        cfg,
        decision_start,
        execution_schedule[-1][2],
        weight_fn=weight_fn,
        universe=universe,
        universe_label="pit_nifty500_wf",
    )
    expected = calendar[
        (calendar >= oos_start) & (calendar <= pd.Timestamp(schedule[-1][2]))
    ]
    return _normalize_continuous_oos_curve(result.nav, decision_start, expected)


def _metric(nav: pd.Series, name: str) -> float:
    if len(nav) < 2:
        return float("nan")
    value = performance_metrics(nav).get(name, float("nan"))
    return float(value)


def stitch(pieces: Iterable[pd.Series]) -> pd.Series:
    """Chain-link OOS NAV segments into one curve starting at 1.0."""
    segments = [pd.Series(p).dropna().sort_index() for p in pieces if len(p) >= 2]
    if not segments:
        raise ValueError("no OOS segments to stitch")
    if any(not segment.index.is_unique for segment in segments):
        raise ValueError("OOS segments must have unique session indices")
    curve = segments[0] / float(segments[0].iloc[0])
    for piece in segments[1:]:
        rebased = piece / float(piece.iloc[0])
        # House-protocol folds are disjoint: the next fold starts on the calendar
        # day after the prior one ends.  The generic harness historically used a
        # shared boundary session instead.  Drop only an actual overlap; blindly
        # taking ``iloc[1:]`` deletes one genuine trading session from every
        # house-protocol fold after the first.
        tail = rebased.loc[rebased.index > curve.index[-1]]
        if tail.empty:
            raise ValueError("OOS segments are not strictly advancing")
        curve = pd.concat([curve, tail * float(curve.iloc[-1])])
    curve.name = "nav"
    return curve


def fold_metadata(
    sessions: pd.DatetimeIndex,
    test_start: pd.Timestamp,
    test_end: pd.Timestamp,
    test_months: int,
) -> dict[str, object]:
    """Coverage fields for one nominal fixed-length test fold."""
    scheduled_end = (
        pd.Timestamp(test_start)
        + pd.DateOffset(months=test_months)
        - pd.Timedelta(days=1)
    )
    in_window = sessions[(sessions >= test_start) & (sessions <= test_end)]
    return {
        "test_sessions": int(len(in_window)),
        "scheduled_test_end": str(scheduled_end.date()),
        "is_complete": bool(pd.Timestamp(test_end) >= scheduled_end),
    }


def _round_metrics(nav: pd.Series) -> dict[str, float | None]:
    if len(nav) < 2:
        return {k: None for k in ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar")}
    metrics = performance_metrics(nav)
    return {
        key: (
            None
            if not np.isfinite(metrics.get(key, float("nan")))
            else round(float(metrics[key]), 4)
        )
        for key in ("cagr_pct", "sharpe", "sortino", "max_drawdown_pct", "calmar")
    }


def _continuous_fold_nav(
    nav: pd.Series, test_start: pd.Timestamp, test_end: pd.Timestamp
) -> pd.Series:
    """Fold slice with the prior live session prepended as return baseline."""
    series = pd.Series(nav).dropna().sort_index()
    positions = np.flatnonzero(
        (series.index >= pd.Timestamp(test_start))
        & (series.index <= pd.Timestamp(test_end))
    )
    if len(positions) == 0:
        raise ValueError(f"continuous OOS curve has no sessions in {test_start}..{test_end}")
    first, last = int(positions[0]), int(positions[-1])
    return series.iloc[max(first - 1, 0) : last + 1]


def _uncertainty_summary(nav: pd.Series, complete_folds: pd.DataFrame) -> dict[str, Any]:
    returns = pd.Series(nav).pct_change().dropna()
    sharpe = _metric(nav, "sharpe")
    sharpe_se = (
        float(np.sqrt((1.0 + 0.5 * sharpe * sharpe) / len(returns)))
        if len(returns) and np.isfinite(sharpe)
        else None
    )
    fold_returns = pd.to_numeric(
        complete_folds.get("oos_return_pct", pd.Series(dtype=float)), errors="coerce"
    ).dropna()
    return {
        "n_daily_returns": int(len(returns)),
        "n_complete_folds": int(len(fold_returns)),
        "complete_fold_return_mean_pct": (
            round(float(fold_returns.mean()), 4) if len(fold_returns) else None
        ),
        "complete_fold_return_std_pct": (
            round(float(fold_returns.std(ddof=1)), 4) if len(fold_returns) > 1 else None
        ),
        "sharpe_se_iid_normal_approx": (
            round(sharpe_se, 6) if sharpe_se is not None else None
        ),
        "multiple_testing_adjustment": None,
        "note": "IID Sharpe SE is descriptive; no family-wise search correction is applied",
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--grid", default="w6m=0.5,0.7,0.9;n_hold=10,15,20")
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
                   help="rejected for honest WF; repair point-in-time source data instead")
    p.add_argument("--causal-glitch-filter", action=argparse.BooleanOptionalAction,
                   default=False, help="quarantine only on/after the first observed scale jump")
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument("--legacy-pit-prices", action="store_true",
                   help="reproduce old PIT/equities CSV splice; legacy diagnostic only")
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="also report the hindsight best single parameter set over the whole span")
    p.add_argument("--subslice-start", default="2020-07-01",
                   help="extra metrics slice, for comparison with the 2020+ RAM-15 runs")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()

    started = time.time()
    DEFAULT_PROTOCOL.validate_window(args.train_start, args.end)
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
        raise ValueError(
            "--glitch-filter is non-causal in a walk-forward: it scans through --end "
            "and removes future-flagged symbols from earlier folds. Repair the source "
            "data point-in-time, or leave the filter disabled."
        )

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
    cache = CrossSectionCache()
    print(f"{len(combos)} parameter combos x {len(folds)} folds "
          f"(expanding train from {args.train_start}, {args.test_months}m tests)")

    fold_rows: list[dict[str, Any]] = []
    schedule: list[tuple[Ram15Params, pd.Timestamp, pd.Timestamp]] = []
    for i, (train_start, test_start, test_end) in enumerate(folds, 1):
        scored: list[tuple[float, Ram15Params]] = []
        for params in combos:
            nav = run_combo(store, universe, params, train_start,
                            test_start - pd.Timedelta(days=1), settings, cache)
            value = _metric(nav, args.select_by)
            scored.append((value if np.isfinite(value) else -1e9, params))
        best_value, best = max(scored, key=lambda item: (item[0], -item[1].n_hold))
        spread = [v for v, _ in scored if v > -1e8]
        fold_rows.append({
            "fold": i,
            "train_start": str(train_start.date()),
            "train_end": str((test_start - pd.Timedelta(days=1)).date()),
            "test_start": str(test_start.date()),
            "test_end": str(test_end.date()),
            **fold_metadata(sessions, test_start, test_end, args.test_months),
            "chosen_w6m": best.w6m,
            "chosen_n_hold": best.n_hold,
            f"train_{args.select_by}": round(best_value, 3),
            f"train_{args.select_by}_worst": round(min(spread), 3) if spread else None,
        })
        schedule.append((best, test_start, test_end))
        print(f"  fold {i}/{len(folds)} [{test_start.date()}..{test_end.date()}]: "
              f"chose w6m={best.w6m:g} n_hold={best.n_hold} "
              f"(train {args.select_by} {best_value:.2f})")

    stitched = run_schedule(store, universe, schedule, settings, cache)
    for row, (_, test_start, test_end) in zip(fold_rows, schedule):
        oos_nav = _continuous_fold_nav(stitched, test_start, test_end)
        oos_return = float(oos_nav.iloc[-1] / oos_nav.iloc[0] - 1.0)
        row["oos_return_pct"] = round(oos_return * 100.0, 2)
        row["oos_max_drawdown_pct"] = round(_metric(oos_nav, "max_drawdown_pct"), 2)
        print(f"  fold {row['fold']}/{len(folds)} OOS {oos_return * 100:+.1f}%")
    args.out.mkdir(parents=True, exist_ok=True)

    reference: dict[str, Any] | None = None
    if args.full_reference:
        print("hindsight reference: best fixed parameters over the identical OOS dates")
        _, decision_start = _decision_schedule(schedule, store.calendar())
        reference_sessions = store.calendar()
        reference_sessions = reference_sessions[
            (reference_sessions >= pd.Timestamp(schedule[0][1]))
            & (reference_sessions <= pd.Timestamp(schedule[-1][2]))
        ]
        best_full: tuple[float, Ram15Params, pd.Series] | None = None
        for params in combos:
            raw_nav = run_combo(
                store, universe, params, decision_start, pd.Timestamp(schedule[-1][2]),
                settings, cache,
            )
            nav = _normalize_continuous_oos_curve(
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

    benchmark_close = load_index("NIFTY500")["close"]
    benchmark_frame, benchmark_coverage = benchmark_curve(benchmark_close, stitched.index)
    benchmark_frame.to_csv(args.out / "benchmark_curve.csv", index=False)
    benchmark_nav = pd.Series(
        benchmark_frame["nav"].to_numpy(), index=pd.to_datetime(benchmark_frame["date"])
    ).dropna()
    benchmark_metrics = _round_metrics(benchmark_nav)

    subslice = stitched.loc[pd.Timestamp(args.subslice_start):]
    chosen = pd.DataFrame(fold_rows)
    complete = chosen.loc[chosen["is_complete"].astype(bool)]
    complete_hit_rate = (
        round(float((complete["oos_return_pct"] > 0.0).mean() * 100.0), 1)
        if len(complete)
        else None
    )
    summary: dict[str, Any] = {
        "strategy": "ram15_walkforward",
        "mode": "portfolio-walkforward",
        "research_label": DEFAULT_PROTOCOL.historical_label,
        "research_protocol": protocol_metadata(),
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
        "n_trades": None,
        "win_rate_pct": None,
        "profit_factor": None,
        "exposure_avg": None,
        "n_folds": len(folds),
        "n_complete_folds": int(chosen["is_complete"].sum()),
        "n_partial_folds": int((~chosen["is_complete"].astype(bool)).sum()),
        "oos_execution": "continuous-live",
        "execution_claim": "continuous-live",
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
             "w6m": r["chosen_w6m"], "n_hold": r["chosen_n_hold"]}
            for r in fold_rows
        ],
        "param_stability": {
            "distinct_combos_chosen": int(
                complete[["chosen_w6m", "chosen_n_hold"]].drop_duplicates().shape[0]
            ),
            "n_complete_folds": int(len(complete)),
            "n_partial_folds_excluded": int(len(chosen) - len(complete)),
            "w6m_values": sorted({float(v) for v in complete["chosen_w6m"]}),
            "n_hold_values": sorted({int(v) for v in complete["chosen_n_hold"]}),
        },
        "oos_fold_returns_pct": [r["oos_return_pct"] for r in fold_rows],
        "oos_fold_hit_rate_pct": complete_hit_rate,
        "oos_complete_fold_hit_rate_pct": complete_hit_rate,
        "uncertainty": _uncertainty_summary(stitched, complete),
        **_round_metrics(stitched),
        "subslice": {
            "start": str(subslice.index[0].date()) if len(subslice) > 1 else None,
            "end": str(subslice.index[-1].date()) if len(subslice) > 1 else None,
            **_round_metrics(subslice),
        },
        "full_period_reference": reference,
        "benchmark": {
            "name": "NIFTY500",
            "kind": "price_index",
            **benchmark_coverage,
            **benchmark_metrics,
            "excess_cagr_pct": (
                None if benchmark_metrics["cagr_pct"] is None else
                round(float(_metric(stitched, "cagr_pct")) - float(benchmark_metrics["cagr_pct"]), 4)
            ),
            "sharpe_difference": (
                None if benchmark_metrics["sharpe"] is None else
                round(float(_metric(stitched, "sharpe")) - float(benchmark_metrics["sharpe"]), 4)
            ),
        },
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2))
    (args.out / "config.json").write_text(
        json.dumps({"argv": sys.argv[1:], "folds": fold_rows,
                    "coverage": coverage, "glitch_dropped": dropped,
                    "oos_execution": "continuous-live",
                    "research_protocol": protocol_metadata()}, indent=2)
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
