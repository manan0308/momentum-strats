#!/usr/bin/env python3
"""Two upgrades to the champion equity book, both walked forward blind.

    python3 studies/wf_champion_upgrades.py --study buffer --out outputs/wf_champ_buffer
    python3 studies/wf_champion_upgrades.py --study blend  --out outputs/wf_champ_blend

WHY THESE TWO
-------------
The leaderboard's best honest equity row is ``wf_mom_lowvol`` -- 12-1 momentum
ranked inside the low-volatility half of each date's eligible cross-section,
held eight names, monthly -- at **28.89% / 1.44 / -35.6%** blind. Two components
already validated elsewhere in this repo have never been pointed at it:

  STUDY 1, the holding buffer. ``ML_RANKER_V2_REPORT`` §2.2 measured a buffer on
  the plain 12-1 book: enter on the top N, sell only when a name falls out of a
  wider top ``exit_rank``. It took that book from 24.75% / 1.053 at 3.9x name
  turnover to 27.12% / 1.116 at 1.6x. The buffer's whole thesis -- that a slow,
  persistent characteristic re-ranks mostly by noise month to month, so refusing
  to act on small changes saves friction and loses nothing -- applies at least as
  strongly to a low-volatility screen, which is if anything the slower signal.
  Alongside it, inverse-volatility weighting *within* the book, which
  ``csmom_volscaled`` runs on the unscreened top-N.

  STUDY 2, the four-asset blend. ``wf_gold_overlay_ext`` walk-forwards a single
  static gold weight over the rotation book and finds blind selection keeps
  choosing gold. The repo's headline blend, ``blend_momlowvol_gold40``
  (25.24% / 1.77 / -24.6%), is that idea on the champion equity curve -- but its
  gold weight was fixed at 40% by hand over the whole window, not chosen per
  fold. This study asks the stricter question: with GOLDBEES, SILVERBEES and
  LTGILTBEES all on the menu and the mix chosen blind before each 12-month window
  opens, what does a trader who knew nothing about the future actually earn?

Both studies run the house protocol -- expanding train from 2014-01-01, ten
12-month blind test folds from 2017-01-01, parameters locked on train Sharpe
before each window opens, one uninterrupted scheduled out-of-sample run -- via ``wf_family``,
so their rows are numerically comparable with every other family on the
leaderboard.

THE EQUITY SLEEVE IS FROZEN AT TOP-8 / MEDIAN
---------------------------------------------
``wf_mom_lowvol`` tunes ``top_n`` and ``vol_split`` per fold; eight of its ten
folds chose ``top_n=8, vol_split=median`` (folds 1-2 chose 25). This study
freezes that book and tunes only the new knobs, exactly as ``wf_gold_overlay``
freezes the rotation book at ``wf_rotate3``'s winner. Freezing keeps the studies
honest -- the buffer cannot win by quietly re-tuning book width -- but it means
the no-buffer control here is *not* numerically identical to the published
28.89%, because it holds 8 names in 2017-2018 where the published run held 25.
The control is reported alongside so the buffer's effect is read against a
same-run baseline, and the published 28.89% is reported as the external bar.

DATA
----
Equities identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership, including delisted names. The
three ETFs come from ``data/overlays/`` and are asserted to sit on the equity
trading calendar, so adding them cannot shift a positional lookback. They are
loaded before the universe is built and are never PIT members, so they can only
enter a book that names them explicitly.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Mapping, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

import wf_family  # noqa: E402
from data_api import DATA_DIR, OhlcvStore, load_ohlcv_csv  # noqa: E402
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    performance_metrics,
    run_portfolio_backtest,
)
from wf_csmom_variants import (  # noqa: E402
    VOL_SPLITS,
    FeatureCache,
    Features,
    cap_weights,
)

OVERLAY_DIR: Final[Path] = DATA_DIR / "overlays"

# The champion equity book, frozen. See the module docstring.
TOP_N: Final[int] = 8
VOL_SPLIT: Final[str] = "median"

#: ``exit_rank == TOP_N`` is the no-buffer control: the cutoff is the book width,
#: so nothing survives that would not have been re-picked anyway. Same code path,
#: one parameter, exactly as ``ml_ranker_v2/book.py`` produces its control.
NO_BUFFER: Final[int] = TOP_N

#: Inverse-vol weights are capped at this multiple of the equal weight.
#: ``csmom_volscaled`` caps at a flat 0.15, chosen for books of 15-50 names; at
#: a width of 8 the equal weight is already 0.125, so a flat 0.15 would collapse
#: the tilt to nothing and make the comparison vacuous. Re-expressing the cap as
#: a multiple of equal weight keeps its intent -- no single calm name runs away
#: with the book -- at a width the champion actually trades.
INVVOL_CAP_MULT: Final[float] = 2.0

GOLD: Final[str] = "GOLDBEES"
SILVER: Final[str] = "SILVERBEES"
GILT: Final[str] = "LTGILTBEES"
DEFENSIVES: Final[tuple[str, ...]] = (GOLD, SILVER, GILT)

#: An ETF's first weeks print erratic prices on almost no volume; give each one a
#: month of trading before a book is allowed to hold it. Matches wf_gold_overlay.
MIN_ETF_SESSIONS: Final[int] = 20


# --------------------------------------------------------------------------- #
# the buffered low-volatility book (shared by both studies)
# --------------------------------------------------------------------------- #
def screened_ranking(features: Features) -> pd.DataFrame:
    """``mom``/``vol`` for the calm half of the cross-section, best momentum first.

    This is ``wf_csmom_variants.mom_lowvol_weights``'s screen and ordering, split
    out so the buffer can see the whole ranking rather than only its top slice.
    A name outside this frame is one the buffer must not keep: either its
    volatility rose above the median, or it left the eligible universe.
    """
    frame = pd.concat(
        [features.mom.rename("mom"), features.vol.rename("vol")], axis=1
    ).dropna()
    if frame.empty:
        return frame
    cut = float(frame["vol"].quantile(VOL_SPLITS[VOL_SPLIT]))
    calm = frame[frame["vol"] <= cut]
    if calm.empty:
        return calm
    return calm.sort_values("mom", ascending=False)


def _weights_for(picks: list[str], vols: pd.Series, weighting: str) -> pd.Series:
    """Equal or inverse-vol weights over ``picks``; a short book holds cash.

    Both schemes divide by the *frozen* ``TOP_N`` rather than by the number of
    names actually found, so a cross-section too thin to fill the book leaves the
    balance in cash instead of concentrating -- the convention every family on
    this leaderboard follows.
    """
    if not picks:
        return pd.Series(dtype=float)
    if weighting == "equal":
        return pd.Series(1.0 / TOP_N, index=picks, dtype=float)

    live = vols.reindex(picks).replace([np.inf, -np.inf], np.nan)
    usable = live[live > 0.0].dropna()
    if usable.empty:
        # No usable volatility anywhere: equal weight rather than no book.
        return pd.Series(1.0 / TOP_N, index=picks, dtype=float)
    # A pick with no usable volatility is given the book's median, so it keeps a
    # position rather than silently vanishing and shrinking gross exposure.
    live = live.where(live > 0.0).fillna(float(usable.median()))
    capped = cap_weights(1.0 / live, INVVOL_CAP_MULT / TOP_N)
    return capped * (len(capped) / TOP_N)


@dataclass(frozen=True)
class EquityBook:
    """How the equity sleeve is built: buffer width and weighting scheme."""

    exit_rank: int
    weighting: str

    def __post_init__(self) -> None:
        if self.exit_rank < TOP_N:
            raise ValueError(f"exit_rank must be >= {TOP_N} (the book width)")
        if self.weighting not in {"equal", "invvol"}:
            raise ValueError("weighting must be 'equal' or 'invvol'")

    @property
    def buffer_label(self) -> str:
        return "nobuf" if self.exit_rank == NO_BUFFER else f"k{self.exit_rank}"

    @property
    def label(self) -> str:
        return f"{self.buffer_label}_{self.weighting}"


class TurnoverTracker:
    """Counts names replaced per rebalance, so the buffer's saving is measurable.

    The engine reports cost in rupees; what the buffer claims to change is the
    *name* turnover that generates it, which is a property of the weight function
    rather than of the fill. Counting it here keeps the two readings independent.
    """

    def __init__(self) -> None:
        self.rebalances = 0
        self.entries = 0

    def observe(self, previous: list[str], picks: list[str]) -> None:
        self.rebalances += 1
        self.entries += len([p for p in picks if p not in set(previous)])

    def per_year(self, sessions_per_year: float = 12.0) -> float:
        """One-way book replacements per year, at ``TOP_N`` names per book."""
        if self.rebalances == 0:
            return float("nan")
        return self.entries / self.rebalances * sessions_per_year / TOP_N


def equity_weight_fn(
    book: EquityBook | Callable[[MarketView], EquityBook],
    cache: FeatureCache,
    tracker: TurnoverTracker | Callable[[MarketView], TurnoverTracker] | None = None,
) -> Callable[[MarketView], tuple[pd.Series, list[str]]]:
    """Buffered top-8 low-vol book. Returns ``(weights, picks)``.

    The prior book comes from ``MarketView.current_weights``, so it is the book
    the engine actually executed rather than parallel closure state. The keep/fill rule
    is ``ml_ranker_v2/book.py``'s, with one difference worth stating: the ranking
    the buffer tests against is the *screened* one, so a held name whose 63-day
    volatility rises above the cross-sectional median is sold on that alone, at
    whatever momentum rank it holds. The screen is a gate; the buffer widens the
    sell rule inside it and never overrides it.
    """
    def inner(view: MarketView) -> tuple[pd.Series, list[str]]:
        active_book = book(view) if callable(book) else book
        features = cache.features(view)
        if features.empty:
            return pd.Series(dtype=float), []
        ranked = screened_ranking(features)
        if ranked.empty:
            return pd.Series(dtype=float), []

        live = pd.Series(view.current_weights, dtype=float)
        held = [s for s in live.index[live > 1e-12] if s in ranked.index]
        position = {name: i for i, name in enumerate(ranked.index)}
        # A name absent from ``position`` has left the screen or the universe and
        # must fail outright; a sentinel rank would let it survive precisely when
        # the cross-section is shorter than the cutoff.
        survivors = [
            s for s in held
            if (rank := position.get(s)) is not None and rank < active_book.exit_rank
        ][:TOP_N]
        chosen = set(survivors)
        fill = [s for s in ranked.index if s not in chosen][: TOP_N - len(survivors)]
        picks = survivors + list(fill)

        active_tracker = tracker(view) if callable(tracker) else tracker
        if active_tracker is not None:
            active_tracker.observe(held, picks)
        return _weights_for(picks, ranked["vol"], active_book.weighting), picks

    return inner


# --------------------------------------------------------------------------- #
# STUDY 1 -- the buffer
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class BufferParams:
    """One combo of Study 1: buffer width and weighting scheme."""

    exit_rank: int
    weighting: str

    @property
    def book(self) -> EquityBook:
        return EquityBook(exit_rank=self.exit_rank, weighting=self.weighting)

    @property
    def label(self) -> str:
        return self.book.label

    def as_dict(self) -> dict[str, Any]:
        return {"exit_rank": int(self.exit_rank), "weighting": self.weighting}


BUFFER_AXES: Final[tuple[str, ...]] = ("exit_rank", "weighting")


def buffer_combos(text: str) -> list[BufferParams]:
    axes = wf_family.parse_axes(text, BUFFER_AXES)
    combos = [
        BufferParams(exit_rank=int(k), weighting=w)
        for k in axes["exit_rank"]
        for w in axes["weighting"]
    ]
    for combo in combos:
        EquityBook(exit_rank=combo.exit_rank, weighting=combo.weighting)
    return combos


def _oos_turnover(
    ctx: wf_family.Context, trackers: Mapping[tuple[str, str], TurnoverTracker]
) -> float | None:
    """Name turnover across the blind windows only, pooled over the ten folds.

    A fold's test window is run exactly once -- by the combo that won it -- and no
    train window or the full-period reference window shares its edges, so keying
    on the window alone identifies the blind runs without needing to know which
    combo was chosen.
    """
    rebalances = entries = 0
    for _train_start, test_start, test_end in ctx.folds:
        tracker = trackers.get((str(test_start.date()), str(test_end.date())))
        if tracker is None:
            continue
        rebalances += tracker.rebalances
        entries += tracker.entries
    if rebalances == 0:
        return None
    return round(entries / rebalances * 12.0 / TOP_N, 2)


def run_buffer_study(args: argparse.Namespace) -> int:
    combos = buffer_combos(args.grid)
    ctx = wf_family.build_context(args)
    cache = FeatureCache()
    trackers: dict[tuple[str, str], TurnoverTracker] = {}

    def run(params: BufferParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        tracker = TurnoverTracker()
        weights = equity_weight_fn(params.book, cache, tracker)
        cfg = PortfolioConfig(
            strategy=f"mom_lowvol_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=lambda view: weights(view)[0],
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        trackers[(str(start.date()), str(end.date()))] = tracker
        return pd.Series(result.nav)

    def scheduled_item(view: MarketView, schedule: Sequence[wf_family.ScheduledParams]):
        matches = [
            item for item in schedule if item.active_start <= view.as_of <= item.active_end
        ]
        if len(matches) != 1:
            raise ValueError(
                f"expected one buffer combo on {view.as_of.date()}, got {len(matches)}"
            )
        return matches[0]

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def book_at(view: MarketView) -> EquityBook:
            params = scheduled_item(view, schedule).params
            if not isinstance(params, BufferParams):
                raise TypeError(
                    f"scheduled params must be BufferParams, got {type(params).__name__}"
                )
            return params.book

        def tracker_at(view: MarketView) -> TurnoverTracker:
            item = scheduled_item(view, schedule)
            key = (str(item.test_start.date()), str(item.test_end.date()))
            return trackers.setdefault(key, TurnoverTracker())

        cfg = PortfolioConfig(
            strategy="mom_lowvol_buffer_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        weights = equity_weight_fn(book_at, cache, tracker_at)
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=lambda view: weights(view)[0],
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    summary = wf_family.walk_forward(
        ctx, args,
        strategy="mom_lowvol_buffer_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "exit_rank": lambda c: c.exit_rank,
            "weighting": lambda c: c.weighting,
        },
        # Ties break toward the NARROWER buffer and toward equal weight: both
        # upgrades have to earn their place against the incumbent book.
        tie_break=lambda c: -float(c.exit_rank) - (0.5 if c.weighting == "invvol" else 0.0),
        extra_summary=lambda: {
            "equity_sleeve": {
                "note": "frozen at wf_mom_lowvol's modal winner; not retuned here",
                "top_n": TOP_N, "vol_split": VOL_SPLIT,
            },
            "invvol_cap_mult": INVVOL_CAP_MULT,
            "oos_name_turnover_per_yr": _oos_turnover(ctx, trackers),
            "feature_dates_computed": cache.misses,
        },
    )
    chosen = summary["chosen_params_by_fold"]
    n_buf = sum(1 for c in chosen if c["exit_rank"] > NO_BUFFER)
    n_iv = sum(1 for c in chosen if c["weighting"] == "invvol")
    print(f"blind selection chose a buffer in {n_buf}/{len(chosen)} folds, "
          f"inverse-vol in {n_iv}/{len(chosen)}")
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


# --------------------------------------------------------------------------- #
# STUDY 1b -- the same rules held fixed across the blind window (diagnostic)
# --------------------------------------------------------------------------- #
def run_fixed_study(args: argparse.Namespace) -> int:
    """Every combo run once, continuously, over the blind window.

    This is NOT a blind row and is not quotable as one: choosing a line out of
    this table is choosing with knowledge of the window it trades. It exists for
    one purpose the walk-forward cannot serve. When blind selection rejects an
    upgrade, the useful diagnostic question is whether a hindsight-selected
    fixed combo would have worked, and only the full grid's realised curves
    answer that. The blind walk-forward itself is already one continuous run.
    """
    combos = buffer_combos(args.grid)
    ctx = wf_family.build_context(args)
    cache = FeatureCache()
    start = pd.Timestamp(args.first_test_start)
    start = ctx.sessions[ctx.sessions >= start][0]
    end = ctx.sessions[-1]
    print(f"{len(combos)} fixed rules over {start.date()} -> {end.date()} "
          "(in-sample by construction; diagnostic only)")

    args.out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for params in combos:
        tracker = TurnoverTracker()
        weights = equity_weight_fn(params.book, cache, tracker)
        cfg = PortfolioConfig(
            strategy=f"mom_lowvol_{params.label}_fixed",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=lambda view: weights(view)[0],
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        nav = pd.Series(result.nav)
        row = {
            "rule": params.label,
            "exit_rank": params.exit_rank,
            "weighting": params.weighting,
            **{k: round(v, 4) for k, v in performance_metrics(nav).items()
               if k in {"cagr_pct", "sharpe", "max_drawdown_pct", "calmar", "ann_vol_pct"}},
            "name_turnover_per_yr": round(tracker.per_year(), 2),
        }
        rows.append(row)
        print(f"  {params.label:>14}: CAGR {row['cagr_pct']:6.2f}%  "
              f"Sharpe {row['sharpe']:.3f}  MaxDD {row['max_drawdown_pct']:6.1f}%  "
              f"turnover {row['name_turnover_per_yr']:.2f}x")
        _write_nav(nav, args.out / f"curve_{params.label}.csv")

    table = pd.DataFrame(rows)
    table.to_csv(args.out / "fixed_rules.csv", index=False)
    (args.out / "summary.json").write_text(json.dumps({
        "strategy": "mom_lowvol_buffer_fixed_rules",
        "mode": "fixed-rule diagnostic, NOT blind",
        "start": str(start.date()), "end": str(end.date()),
        "equity_sleeve": {"top_n": TOP_N, "vol_split": VOL_SPLIT},
        "invvol_cap_mult": INVVOL_CAP_MULT,
        "rows": rows,
    }, indent=2))
    print(f"wrote {args.out}")
    return 0


def _write_nav(nav: pd.Series, path: Path) -> None:
    curve = nav.rename_axis("date").reset_index()
    curve.columns = ["date", "nav"]
    curve["date"] = curve["date"].dt.strftime("%Y-%m-%d")
    curve.to_csv(path, index=False)


# --------------------------------------------------------------------------- #
# STUDY 2 -- the four-asset blind blend
# --------------------------------------------------------------------------- #
#: How the defensive remainder splits across (gold, silver, gilt). Six patterns
#: at three equity weights is 18 combos; a nineteenth, pure equity, lets the
#: walk-forward reject the whole overlay, which is the point of running it.
PATTERNS: Final[dict[str, tuple[float, float, float]]] = {
    "gold": (1.0, 0.0, 0.0),
    "silver": (0.0, 1.0, 0.0),
    "gilt": (0.0, 0.0, 1.0),
    "gold_silver": (0.5, 0.5, 0.0),
    "gold_gilt": (0.5, 0.0, 0.5),
    "thirds": (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
}

EQUITY_ONLY: Final[str] = "none"


@dataclass(frozen=True)
class BlendParams:
    """Equity share, and how the remainder splits across the three ETFs."""

    equity_w: float
    pattern: str

    def __post_init__(self) -> None:
        if not 0.0 < self.equity_w <= 1.0:
            raise ValueError("equity_w must be in (0, 1]")
        if self.pattern != EQUITY_ONLY and self.pattern not in PATTERNS:
            raise ValueError(f"pattern must be {EQUITY_ONLY} or one of {sorted(PATTERNS)}")

    @property
    def shares(self) -> dict[str, float]:
        """Target weight per ETF, before the late-start reassignment."""
        if self.pattern == EQUITY_ONLY:
            return {s: 0.0 for s in DEFENSIVES}
        defensive = 1.0 - self.equity_w
        return dict(zip(DEFENSIVES, (f * defensive for f in PATTERNS[self.pattern])))

    @property
    def gold_share(self) -> float:
        return self.shares[GOLD]

    @property
    def label(self) -> str:
        return f"eq{self.equity_w:g}_{self.pattern}"

    def as_dict(self) -> dict[str, Any]:
        return {"equity_w": float(self.equity_w), "pattern": self.pattern}


BLEND_AXES: Final[tuple[str, ...]] = ("equity_w", "pattern")


def blend_combos(text: str, equity_control: bool = True) -> list[BlendParams]:
    axes = wf_family.parse_axes(text, BLEND_AXES)
    combos = [
        BlendParams(equity_w=float(e), pattern=p)
        for e in axes["equity_w"]
        for p in axes["pattern"]
    ]
    if any(c.equity_w >= 1.0 for c in combos):
        raise ValueError("equity_w=1 is added automatically as the control; drop it from --grid")
    if not equity_control:
        return combos
    return combos + [BlendParams(equity_w=1.0, pattern=EQUITY_ONLY)]


def overlay_frames(args: argparse.Namespace):
    """``extra_frames`` hook: the three defensive ETFs, on the equity calendar."""

    def load(_store: OhlcvStore) -> dict[str, pd.DataFrame]:
        overlays = load_ohlcv_csv(
            list(DEFENSIVES), args.warmup_start, args.end, directory=OVERLAY_DIR
        )
        return {symbol: overlays.frame(symbol) for symbol in DEFENSIVES}

    return load


def tradable_from(store: OhlcvStore) -> dict[str, pd.Timestamp]:
    out: dict[str, pd.Timestamp] = {}
    for symbol in DEFENSIVES:
        index = store.frame(symbol).index
        if len(index) < MIN_ETF_SESSIONS:
            raise ValueError(f"{symbol} has only {len(index)} bars; too few to trade")
        out[symbol] = pd.Timestamp(index[MIN_ETF_SESSIONS - 1])
    return out


def defensive_weights(
    params: BlendParams, as_of: pd.Timestamp, live_from: Mapping[str, pd.Timestamp]
) -> dict[str, float]:
    """The ETF sleeve on one date, with not-yet-existing assets folded into gold.

    SILVERBEES did not trade before 2022-02-07 and LTGILTBEES before 2019-10-31,
    so for roughly half the blind window a pattern naming them is a pattern with
    a hole in it. Three ways to fill it were available: hold the share in cash,
    scale the surviving defensives up pro rata, or send it to gold. This sends it
    to **gold**, because gold is the incumbent the study is trying to beat --
    which makes every pattern identical to gold-only until its asset exists, so a
    silver or gilt row can only diverge from gold by trading the real thing. Cash
    would have handed the patterns a free defensive discount in exactly the years
    2018 and 2020 punished equity, and pro-rata scaling would have quietly turned
    ``thirds`` into ``gold_silver`` and then into ``gold``, which is three
    different strategies wearing one label.
    """
    shares = params.shares
    weights = {symbol: 0.0 for symbol in DEFENSIVES}
    for symbol, share in shares.items():
        if share <= 0.0:
            continue
        target = symbol if as_of >= live_from[symbol] else GOLD
        weights[target] += share
    return weights


def blend_weight_fn(
    params: BlendParams | Callable[[MarketView], BlendParams],
    book: EquityBook,
    cache: FeatureCache,
    live_from: Mapping[str, pd.Timestamp],
    tracker: TurnoverTracker | None = None,
) -> Callable[[MarketView], pd.Series]:
    """Frozen equity sleeve scaled to ``equity_w``, plus the defensive sleeve.

    The equity sleeve keeps its own cash convention: a cross-section too thin to
    fill eight names leaves the shortfall in cash, and the ETFs are never scaled
    up to compensate. So a short equity book means an under-invested portfolio,
    not a more defensive one.
    """
    equity = equity_weight_fn(book, cache, tracker)

    def weight_fn(view: MarketView) -> pd.Series:
        active = params(view) if callable(params) else params
        raw, _picks = equity(view)
        defensive = defensive_weights(active, view.as_of, live_from)
        weights = (raw * active.equity_w).to_dict() if len(raw) else {}
        for symbol, share in defensive.items():
            if share > 0.0:
                weights[symbol] = weights.get(symbol, 0.0) + share
        if not weights:
            return pd.Series(dtype=float)
        return pd.Series(weights, dtype=float)

    return weight_fn


def run_blend_fixed_study(args: argparse.Namespace) -> int:
    """Every blend held at a constant mix across the blind window (diagnostic).

    Same status as ``--study fixed``: not blind, not quotable. Its job is to
    separate the two things that differ between this study's blind row and the
    published ``blend_momlowvol_gold40``. That row fixed 60/40 by hand and blended
    two NAV series; this one can hold the same 60/40 fixed and charge it through
    the engine, so the gap between the blind row and this row is the cost of
    choosing the mix per fold, and the gap between this row and the published one
    is the cost of trading the blend rather than blending the curves.
    """
    combos = blend_combos(args.grid, args.equity_control)
    book = EquityBook(exit_rank=args.exit_rank, weighting=args.weighting)
    ctx = wf_family.build_context(args, extra_frames=overlay_frames(args))
    live_from = tradable_from(ctx.store)
    cache = FeatureCache()
    start = ctx.sessions[ctx.sessions >= pd.Timestamp(args.first_test_start)][0]
    end = ctx.sessions[-1]
    print(f"{len(combos)} fixed blends over {start.date()} -> {end.date()} "
          "(in-sample by construction; diagnostic only)")

    args.out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for params in combos:
        cfg = PortfolioConfig(
            strategy=f"champ_blend_{params.label}_fixed",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=blend_weight_fn(params, book, cache, live_from),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf+GOLDBEES+SILVERBEES+LTGILTBEES",
            declared_external_assets=DEFENSIVES,
        )
        nav = pd.Series(result.nav)
        rows.append({
            "blend": params.label,
            "equity_w": params.equity_w,
            "pattern": params.pattern,
            **{k: round(v, 4) for k, v in performance_metrics(nav).items()
               if k in {"cagr_pct", "sharpe", "max_drawdown_pct", "calmar", "ann_vol_pct"}},
        })
        print(f"  {params.label:>18}: CAGR {rows[-1]['cagr_pct']:6.2f}%  "
              f"Sharpe {rows[-1]['sharpe']:.3f}  MaxDD {rows[-1]['max_drawdown_pct']:6.1f}%")
        _write_nav(nav, args.out / f"curve_{params.label}.csv")

    pd.DataFrame(rows).to_csv(args.out / "fixed_blends.csv", index=False)
    (args.out / "summary.json").write_text(json.dumps({
        "strategy": "champ_blend_fixed_mixes",
        "mode": "fixed-mix diagnostic, NOT blind",
        "start": str(start.date()), "end": str(end.date()),
        "equity_sleeve": {"top_n": TOP_N, "vol_split": VOL_SPLIT,
                          "exit_rank": book.exit_rank, "weighting": book.weighting},
        "etf_tradable_from": {s: str(d.date()) for s, d in live_from.items()},
        "rows": rows,
    }, indent=2))
    print(f"wrote {args.out}")
    return 0


def run_blend_study(args: argparse.Namespace) -> int:
    combos = blend_combos(args.grid, args.equity_control)
    book = EquityBook(exit_rank=args.exit_rank, weighting=args.weighting)
    ctx = wf_family.build_context(args, extra_frames=overlay_frames(args))
    live_from = tradable_from(ctx.store)
    for symbol, date in live_from.items():
        print(f"  {symbol} tradable from {date.date()}")
    if live_from[GOLD] > pd.Timestamp(args.train_start):
        raise ValueError("GOLDBEES must be tradable before the first train window opens; "
                         "the late-start reassignment sends every hole to gold")
    cache = FeatureCache()
    print(f"  equity sleeve frozen at mom_lowvol top-{TOP_N} {VOL_SPLIT}, {book.label}")

    def run(params: BlendParams, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"champ_blend_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=blend_weight_fn(params, book, cache, live_from),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf+GOLDBEES+SILVERBEES+LTGILTBEES",
            declared_external_assets=DEFENSIVES,
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def params_at(view: MarketView) -> BlendParams:
            matches = [
                item.params
                for item in schedule
                if item.active_start <= view.as_of <= item.active_end
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"expected one blend combo on {view.as_of.date()}, got {len(matches)}"
                )
            chosen = matches[0]
            if not isinstance(chosen, BlendParams):
                raise TypeError(
                    f"scheduled params must be BlendParams, got {type(chosen).__name__}"
                )
            return chosen

        cfg = PortfolioConfig(
            strategy="champ_blend_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=TOP_N,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store,
            cfg,
            start,
            end,
            weight_fn=blend_weight_fn(params_at, book, cache, live_from),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf+GOLDBEES+SILVERBEES+LTGILTBEES",
            declared_external_assets=DEFENSIVES,
        )
        return pd.Series(result.nav)

    summary = wf_family.walk_forward(
        ctx, args,
        strategy="champ_blend_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={
            "equity_w": lambda c: c.equity_w,
            "pattern": lambda c: c.pattern,
        },
        # Ties break toward MORE equity, then toward gold. Before an ETF exists
        # its pattern is numerically identical to gold-only, so without the
        # second term the fold table would report a silver or gilt choice that
        # traded no silver and no gilt.
        tie_break=lambda c: c.equity_w * 100.0 + c.gold_share,
        extra_summary=lambda: {
            "equity_sleeve": {
                "note": "frozen at mom_lowvol top-8 median with Study 1's buffer; not retuned here",
                "top_n": TOP_N, "vol_split": VOL_SPLIT,
                "exit_rank": book.exit_rank, "weighting": book.weighting,
            },
            "defensive_patterns": {k: list(v) for k, v in PATTERNS.items()},
            "etf_tradable_from": {s: str(d.date()) for s, d in live_from.items()},
            "late_start_rule": (
                "a defensive share whose ETF does not yet trade is held in GOLDBEES; "
                "every pattern is therefore identical to gold-only before its asset exists"
            ),
            "feature_dates_computed": cache.misses,
        },
    )
    chosen = summary["chosen_params_by_fold"]
    kept = sum(1 for c in chosen if c["equity_w"] < 1.0)
    non_gold = [c for c in chosen if c["pattern"] not in {"gold", EQUITY_ONLY}]
    print(f"blind selection kept a defensive sleeve in {kept}/{len(chosen)} folds; "
          f"chose a non-gold pattern in {len(non_gold)}: "
          f"{[(c['test_start'][:4], c['pattern']) for c in non_gold]}")
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--study", required=True,
                   choices=("buffer", "fixed", "blend", "blendfixed"))
    p.add_argument("--exit-rank", type=int, default=NO_BUFFER,
                   help="blend study only: the frozen equity sleeve's buffer width")
    p.add_argument("--weighting", default="equal", choices=("equal", "invvol"),
                   help="blend study only: the frozen equity sleeve's weighting")
    p.add_argument("--equity-control", action=argparse.BooleanOptionalAction, default=True,
                   help="blend study only: offer pure equity as a combo, so the "
                        "walk-forward can reject the defensive sleeve outright")
    wf_family.add_common_args(p, default_grid="")
    args = p.parse_args()

    if args.study in {"buffer", "fixed"}:
        if not args.grid:
            args.grid = f"exit_rank={NO_BUFFER},12,16,24;weighting=equal,invvol"
        return run_buffer_study(args) if args.study == "buffer" else run_fixed_study(args)

    if not args.grid:
        args.grid = "equity_w=0.5,0.6,0.7;pattern=" + ",".join(PATTERNS)
    return run_blend_study(args) if args.study == "blend" else run_blend_fixed_study(args)


if __name__ == "__main__":
    raise SystemExit(main())
