#!/usr/bin/env python3
"""The momentum-live weighting overlays, tested blind over the plain 7/3 book.

    python3 studies/wf_weighting_overlays.py --grid 'scheme=inv_vol;floor=0.05;cap=0.15;rotate_n=3;book=15' \
        --out outputs/wf_weighting_inv_vol

THE QUESTION
------------
``strategies/keep_winners_rotation/production/strategies/weighting_overlays.md`` is the last entry
in ``results/record/provenance/TAXONOMY.md`` section 2e still marked "spec only, never backtested".
It proposes four alternatives to the production equal sleeve — a rank tilt, a
score tilt, an inverse-volatility tilt, and the product of the last two — each
bounded into a 5-15% band, and it hedges its own verdict ("research-only, with
inverse-volatility as a paper-track candidate"). The claim has never met a fold
boundary.

This module puts it in front of one. The book is held completely fixed: it is
the plain keep-winners book (Conviction 7/3 at book 15) that
``backtest/outputs/wf_mlive_plain_control_b15/`` already published at 20.36%
CAGR / 1.08 Sharpe / -40.0% MaxDD blind. The ONLY thing that changes between
grid points is how the rupees are split across the names that book already
chose. Nothing here can change which names are held, when they are bought, or
when they are sold.

WHAT IS FROZEN
--------------
The book is not re-implemented. ``wf_mlive_variants.breadth_adaptive_weight_fn``
is imported — the same function object, not a copy — and driven at its control
point (``breadth=0``, ``ret63_guard=False``), which is exactly the invocation
that produced the published plain-control run. Its returned index IS the book;
this module reads that index and re-weights it. ``--verify-book`` (on by
default) asserts on every rebalance of a sampled window that the overlay's name
set is identical to the book function's, so a weighting bug cannot quietly
become a selection bug.

``equal_weight`` is the control, and it is not a re-derivation of 1/n: it calls
``wf_mlive_variants._equal_weight`` on the same list, so the control arm is the
published run's arithmetic character for character. If ``wf_weighting_equal_weight``
does not reproduce ``wf_mlive_plain_control_b15``, the comparison is void.

``cap_and_normalize``, ``rank_tilt``, ``score_tilt``, ``inverse_vol`` and
``score_inverse_vol`` are ported term by term from
``strategies/keep_winners_rotation/production/scripts/backtests/run_weighting_experiments.py``,
including the bisection that finds the scaling at which the clipped weights
first reach 1.0 and the final renormalisation.

DELIBERATE DEVIATIONS from the momentum_live reference, none of which adds a
degree of freedom:

1. The reference reads ``controlled_score`` and ``realized_vol_21d_pct`` out of
   that project's ``candidate_snapshot_scores.parquet``. This study's universe
   (PIT Nifty 500, >= 1 cr / 63d turnover) and price panel are the
   leaderboard's, so both inputs are recomputed here on this panel. The score is
   ``wf_rotate3.rotate3_score``'s own output — the section's ``controlled``
   column — and the vol is the 21-day close-to-close standard deviation that
   ``rotate3_score`` itself already computes for its calm leg. Both are read at
   the signal date, inside the same information set as the selection.
2. The reference's inverse-vol uses ``realized_vol_21d_pct`` (annualised, in
   percent); this uses the raw daily standard deviation. ``cap_and_normalize``
   normalises its input before doing anything else, so any positive constant
   multiple of the vol series produces identical weights. The two are the same
   overlay.
3. Rank for ``rank_tilt`` is the holding's position in the book ordered
   best-first by ``controlled``, not the order the book rule happened to append
   names in (keepers first, then fillers). "Rank within the selected book" is
   the spec's phrase and the score is what defines rank everywhere else in this
   family; using append order would make the tilt depend on how long a name had
   been held, which is a different hypothesis.
4. The reference leaves a name's target weight in cash when it has no execution
   price and does NOT renormalise. This engine drops untradable names at
   execution and the remaining weights simply under-invest by that name's share
   — the same accounting, reached from the other side (see
   ``engine.run_portfolio_backtest``'s ``tradable`` mask).
5. Training combinations start flat, but the selected out-of-sample parameter
   schedule runs through one uninterrupted portfolio. The underlying book and
   its weighting changes therefore carry real holdings and costs across folds.

THE GRID
--------
``scheme`` is the searched axis and ``equal_weight`` is in it, so the
walk-forward is free to reject every overlay — a fold that picks
``equal_weight`` is a fold that voted against the whole idea. The band
(``floor``/``cap``) is pinned at the spec's own 0.05/0.15 rather than searched:
tuning the band would be tuning the overlay, and the question on the table is
whether the overlay helps at the size its author proposed.

CADENCE
-------
Monthly, matching the plain control it is measured against.

DATA
----
Identical to ``wf_ram15``: canonical adjusted prices with point-in-time
official Nifty 500 membership (including delisted names).
"""
from __future__ import annotations

import argparse
import itertools
from dataclasses import dataclass
from typing import Any, Callable, Final, Sequence

import numpy as np
import pandas as pd

import _bootstrap  # noqa: E402, F401  -- puts backtest/ and studies/ on sys.path

import wf_family  # noqa: E402
from engine import (  # noqa: E402
    MarketView,
    PortfolioConfig,
    rebalance_dates,
    run_portfolio_backtest,
)
from wf_mlive_variants import (  # noqa: E402
    BreadthParams,
    Section,
    SectionCache,
    _equal_weight,
    breadth_adaptive_weight_fn,
)
from wf_rotate3 import MIN_SESSIONS, TAIL_SESSIONS  # noqa: E402

CONTROL: Final[str] = "equal_weight"
SCHEMES: Final[tuple[str, ...]] = (
    CONTROL,
    "rank_tilt",
    "score_tilt",
    "inv_vol",
    "score_inv_vol",
)
# The spec's own band; also the sentinel the control is labelled with, so that
# `scheme=equal_weight` collapses to one combo however many bands are listed.
REF_FLOOR: Final[float] = 0.05
REF_CAP: Final[float] = 0.15
# rank_tilt's raw sleeve multipliers, straight from the reference.
TILT_TOP: Final[float] = 1.45
TILT_BOTTOM: Final[float] = 0.55
VOL_WINDOW: Final[int] = 21
BISECTION_STEPS: Final[int] = 80
VERIFY_FOLD_YEARS: Final[int] = 3


# --------------------------------------------------------------------------- #
# the reference weighters, ported term by term
# --------------------------------------------------------------------------- #
def cap_and_normalize(raw: pd.Series, floor: float, cap: float) -> pd.Series:
    """Scale ``raw`` until the weights clipped into ``[floor, cap]`` sum to 1.

    A straight port of ``run_weighting_experiments.cap_and_normalize``. The
    bisection is on the multiplier applied BEFORE clipping: at a small
    multiplier every name sits on the floor and the total is below 1, at a large
    one every name sits on the cap and the total is above 1, and the clipped sum
    is monotone in between. Where the band cannot contain 1.0 at all (too tight
    a floor for the book size, or too low a cap) the reference falls back to
    equal weight rather than emitting something that does not add up.
    """
    w = raw.astype(float).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    if w.empty:
        return pd.Series(dtype=float)
    if w.sum() <= 0:
        w[:] = 1.0
    w = w / w.sum()

    n = len(w)
    if floor * n > 1.0 or cap * n < 1.0:
        return pd.Series(1.0 / n, index=w.index, dtype=float)

    low, high = 0.0, 1.0
    while (w * high).clip(lower=floor, upper=cap).sum() < 1.0:
        high *= 2.0

    weights = w.copy()
    for _ in range(BISECTION_STEPS):
        mid = (low + high) / 2.0
        candidate = (w * mid).clip(lower=floor, upper=cap)
        if candidate.sum() < 1.0:
            low = mid
        else:
            high = mid
        weights = candidate

    total = float(weights.sum())
    return weights / total if total > 0 else weights


def rank_tilt(book: Sequence[str], floor: float, cap: float, **_: Any) -> pd.Series:
    """Linear sleeve multipliers from ``TILT_TOP`` down to ``TILT_BOTTOM``.

    ``book`` arrives already ordered best-first, so the top name gets 1.45x the
    equal sleeve and the bottom 0.55x before the band is applied.
    """
    raw = pd.Series(np.linspace(TILT_TOP, TILT_BOTTOM, len(book)), index=list(book))
    return cap_and_normalize(raw, floor, cap)


def score_tilt(
    book: Sequence[str], floor: float, cap: float, score: pd.Series, **_: Any
) -> pd.Series:
    raw = score.reindex(list(book)).fillna(0.0).clip(lower=0.0)
    return cap_and_normalize(raw, floor, cap)


def inverse_vol(
    book: Sequence[str], floor: float, cap: float, vol: pd.Series, **_: Any
) -> pd.Series:
    v = vol.reindex(list(book)).replace(0.0, np.nan)
    return cap_and_normalize(1.0 / v, floor, cap)


def score_inverse_vol(
    book: Sequence[str], floor: float, cap: float, score: pd.Series, vol: pd.Series
) -> pd.Series:
    s = score.reindex(list(book)).fillna(0.0).clip(lower=0.0)
    v = vol.reindex(list(book)).replace(0.0, np.nan)
    return cap_and_normalize(s / v, floor, cap)


def equal_weight(book: Sequence[str], *_args: Any, **_kwargs: Any) -> pd.Series:
    """The control. Delegates to the plain run's own helper, not a copy of it."""
    return _equal_weight(list(book))


WEIGHTERS: Final[dict[str, Any]] = {
    CONTROL: equal_weight,
    "rank_tilt": rank_tilt,
    "score_tilt": score_tilt,
    "inv_vol": inverse_vol,
    "score_inv_vol": score_inverse_vol,
}


# --------------------------------------------------------------------------- #
# the one input the section does not already carry
# --------------------------------------------------------------------------- #
class VolCache:
    """21-day close-to-close standard deviation, memoised by signal date.

    Same trailing window and same ``ffill().pct_change(fill_method=None)`` as
    ``rotate3_score``'s calm leg, so the inverse-vol tilt and the selection
    score are reading the same number. Depends only on prices up to the
    rebalance date.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, pd.Series] = {}
        self.hits = 0
        self.misses = 0

    def vol(self, view: MarketView) -> pd.Series:
        cached = self._by_date.get(view.as_of)
        if cached is not None:
            self.hits += 1
            return cached
        self.misses += 1
        close_all = view.panel("close")
        if len(close_all) < MIN_SESSIONS:
            computed = pd.Series(dtype=float)
        else:
            close = close_all.iloc[-TAIL_SESSIONS:]
            returns = close.ffill().pct_change(fill_method=None)
            computed = returns.tail(VOL_WINDOW).std()
        self._by_date[view.as_of] = computed
        return computed


# --------------------------------------------------------------------------- #
# parameters
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class OverlayParams:
    """One weighting scheme over one fixed book rule."""

    scheme: str
    floor: float
    cap: float
    rotate_n: int
    book: int

    def __post_init__(self) -> None:
        if self.scheme not in WEIGHTERS:
            raise ValueError(f"unknown scheme {self.scheme!r}; expected one of {SCHEMES}")
        if self.book < 1:
            raise ValueError("book must be >= 1")
        if not 0 <= self.rotate_n <= self.book:
            raise ValueError("rotate_n must be in [0, book]")
        if not 0.0 <= self.floor <= self.cap <= 1.0:
            raise ValueError("need 0 <= floor <= cap <= 1")

    @property
    def label(self) -> str:
        if self.scheme == CONTROL:  # the band is inert, so it must not label
            return f"{self.scheme}_r{self.rotate_n}_b{self.book}"
        return (f"{self.scheme}_f{self.floor:g}_c{self.cap:g}"
                f"_r{self.rotate_n}_b{self.book}")

    @property
    def book_params(self) -> BreadthParams:
        """The plain keep-winners control point of the breadth rule."""
        return BreadthParams(
            breadth=0.0, ret63_guard=False, rotate_n=self.rotate_n, book=self.book
        )

    def as_dict(self) -> dict[str, Any]:
        return {"scheme": self.scheme, "floor": float(self.floor), "cap": float(self.cap),
                "rotate_n": int(self.rotate_n), "book": int(self.book)}


AXES: Final[tuple[str, ...]] = ("scheme", "floor", "cap", "rotate_n", "book")
DEFAULT_GRID: Final[str] = (
    f"scheme={','.join(SCHEMES)};floor={REF_FLOOR:g};cap={REF_CAP:g};"
    "rotate_n=3;book=15"
)


def build_combos(axes: dict[str, list[str]]) -> list[OverlayParams]:
    """Cartesian product; the control collapses across bands, which are inert."""
    out: list[OverlayParams] = []
    seen: set[str] = set()
    for scheme, floor, cap, rotate_n, book in itertools.product(
        axes["scheme"], axes["floor"], axes["cap"], axes["rotate_n"], axes["book"]
    ):
        params = OverlayParams(
            scheme=str(scheme).strip(),
            # The control never looks at the band, so pin it to the reference
            # values; otherwise a two-band grid would carry two identical arms.
            floor=REF_FLOOR if str(scheme).strip() == CONTROL else float(floor),
            cap=REF_CAP if str(scheme).strip() == CONTROL else float(cap),
            rotate_n=int(rotate_n),
            book=int(book),
        )
        if params.label in seen:
            continue
        seen.add(params.label)
        out.append(params)
    if not out:
        raise ValueError("empty --grid (every combo was invalid)")
    if len(out) > 200:
        raise ValueError(f"grid has {len(out)} combos; keep it under 200")
    return out


# --------------------------------------------------------------------------- #
# the overlay
# --------------------------------------------------------------------------- #
def overlay_weight_fn(
    params: OverlayParams | Callable[[MarketView], OverlayParams],
    cache: SectionCache,
    vols: VolCache,
    *,
    book_only: bool = False,
):
    """Build the plain book, then split the rupees across it.

    The book comes from the imported ``breadth_adaptive_weight_fn`` at its
    control point; only its INDEX is used. ``book_only`` returns that function's
    own weights untouched, which is what ``--verify-book`` compares against.

    The book function carries ``held`` state, so a fresh one is built per
    backtest run; both caches are stateless and shared.
    """
    def active(view: MarketView) -> OverlayParams:
        return params(view) if callable(params) else params

    # breadth_adaptive_weight_fn reads the engine's actual current book, so the
    # control sleeve stays continuous even when an overlay parameter changes.
    book_fn = breadth_adaptive_weight_fn(lambda view: active(view).book_params, cache)

    def weight_fn(view: MarketView) -> pd.Series:
        chosen = active(view)
        weigher = WEIGHTERS[chosen.scheme]
        base = book_fn(view)
        if base.empty:
            return base
        if book_only:
            return base

        section: Section = cache.section(view)
        score = section.controlled
        missing = [s for s in base.index if s not in score.index]
        if missing:
            # The book rule only ever draws from the controlled ranking, so this
            # cannot happen; if it ever does, the tilts would silently score the
            # name 0 and the run would look fine while being wrong.
            raise RuntimeError(
                f"{view.as_of.date()}: book holds {missing} outside the controlled "
                "ranking; the score tilt has nothing to read"
            )
        # Best-first by selection score — see deviation 3 in the docstring.
        ordered = score.reindex(base.index).sort_values(ascending=False, kind="stable")
        weights = weigher(
            list(ordered.index),
            chosen.floor,
            chosen.cap,
            score=score,
            vol=vols.vol(view),
        )
        total = float(weights.sum())
        if not np.isfinite(total) or abs(total - 1.0) > 1e-9:
            raise RuntimeError(
                f"{view.as_of.date()}: {chosen.scheme} weights sum to {total!r}, not 1"
            )
        # The engine rejects gross > 1 + 1e-6; renormalisation lands on 1.0 to
        # within float noise, so clip the noise rather than risk the raise.
        return weights / max(total, 1.0)

    return weight_fn


# --------------------------------------------------------------------------- #
# fidelity check: the overlay must not have moved the book
# --------------------------------------------------------------------------- #
def verify_book_unchanged(
    ctx: wf_family.Context, combos: Sequence[OverlayParams], years: int = VERIFY_FOLD_YEARS
) -> None:
    """Assert every scheme holds exactly the plain book's names, date by date.

    Replays the last ``years`` of rebalances with an independent engine-book
    state per scheme and compares name sets. The
    book rule is path-dependent, so this walks the dates in order rather than
    sampling them.
    """
    sessions = ctx.sessions[ctx.sessions >= ctx.sessions[-1] - pd.DateOffset(years=years)]
    dates = rebalance_dates(sessions, ctx.settings.rebalance)
    calendar = ctx.store.calendar()
    panel_cache: dict[str, pd.DataFrame] = {}
    cache, vols = SectionCache(), VolCache()

    by_book: dict[tuple[int, int], Any] = {}
    arms: list[tuple[OverlayParams, Any]] = []
    for params in combos:
        key = (params.rotate_n, params.book)
        if key not in by_book:
            by_book[key] = overlay_weight_fn(
                OverlayParams(CONTROL, REF_FLOOR, REF_CAP, *key), cache, vols, book_only=True
            )
        arms.append((params, overlay_weight_fn(params, cache, vols)))

    reference_weights = {key: pd.Series(dtype=float) for key in by_book}
    arm_weights = {params.label: pd.Series(dtype=float) for params, _fn in arms}
    checked = 0
    for date in dates:
        eligible = ctx.universe.eligible_on(date)
        reference: dict[tuple[int, int], pd.Series] = {}
        for key, fn in by_book.items():
            view = MarketView(
                ctx.store,
                date,
                eligible,
                calendar=calendar,
                panel_cache=panel_cache,
                current_weights=reference_weights[key],
            )
            reference[key] = fn(view)
            reference_weights[key] = reference[key]
        for params, fn in arms:
            view = MarketView(
                ctx.store,
                date,
                eligible,
                calendar=calendar,
                panel_cache=panel_cache,
                current_weights=arm_weights[params.label],
            )
            got = fn(view)
            arm_weights[params.label] = got
            want = reference[(params.rotate_n, params.book)]
            if set(got.index) != set(want.index):
                raise AssertionError(
                    f"{date.date()}: {params.label} holds a different book than the "
                    f"plain rule ({len(got)} vs {len(want)} names)"
                )
            if params.scheme == CONTROL and not np.allclose(
                got.reindex(want.index).to_numpy(), want.to_numpy(), rtol=0.0, atol=0.0
            ):
                raise AssertionError(f"{date.date()}: the control is not equal weight")
        checked += 1
    print(f"  verified the book is unchanged by every scheme on {checked} rebalances")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    wf_family.add_common_args(p, default_grid=DEFAULT_GRID)
    p.add_argument("--verify-book", action=argparse.BooleanOptionalAction, default=True,
                   help="check every scheme holds the plain book's exact names")
    args = p.parse_args()

    combos = build_combos(wf_family.parse_axes(args.grid, AXES))
    print(f"weighting overlays: {len(combos)} combos -> {[c.label for c in combos]}")
    ctx = wf_family.build_context(args)
    if args.verify_book:
        verify_book_unchanged(ctx, combos)
    cache, vols = SectionCache(), VolCache()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"mlive_weighting_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=params.book,
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        # ``max_weight`` is left at its default deliberately: ``weight_cap`` is
        # only consulted on the ``rank_fn`` path, so it cannot clip a tilt, and
        # leaving it alone keeps this config field-for-field identical to the
        # plain control's.
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=overlay_weight_fn(params, cache, vols),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def params_at(view: MarketView) -> OverlayParams:
            matches = [
                item.params
                for item in schedule
                if item.active_start <= view.as_of <= item.active_end
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"expected one weighting combo on {view.as_of.date()}, got {len(matches)}"
                )
            chosen = matches[0]
            if not isinstance(chosen, OverlayParams):
                raise TypeError(f"scheduled params must be OverlayParams, got {type(chosen).__name__}")
            return chosen

        cfg = PortfolioConfig(
            strategy="mlive_weighting_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=max(item.params.book for item in schedule),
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
            weight_fn=overlay_weight_fn(params_at, cache, vols),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    wf_family.walk_forward(
        ctx, args,
        strategy="mlive_weighting_overlays_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields={"scheme": lambda p: p.scheme, "floor": lambda p: p.floor,
                      "cap": lambda p: p.cap, "rotate_n": lambda p: p.rotate_n,
                      "book": lambda p: p.book},
        # Ties break toward the control: the plain sleeve should win a tie.
        tie_break=lambda p: 1.0 if p.scheme == CONTROL else 0.0,
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused; "
          f"{vols.misses} vol rows computed, {vols.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
