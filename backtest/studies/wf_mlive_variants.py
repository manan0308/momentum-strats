#!/usr/bin/env python3
"""The four momentum-live book rules nobody has walked forward, tested blind.

    python3 studies/wf_mlive_variants.py --rule anti_chase_fresh --out outputs/wf_mlive_anti_chase

THE QUESTION
------------
``strategies/keep_winners_rotation/production`` ships one production rule (Conviction Rotation 7/3,
already walked forward by ``wf_rotate3``: 18.48% CAGR / 0.97 Sharpe / -37.6% MaxDD
blind) and a shelf of research-only variants that were each built by looking at
where the production rule went wrong. Their own rulebook says so in as many
words — "designed after inspecting observed failure modes", "the regime switch
was found after studying the strategy behavior", "directly targets sell-too-early
examples". None of them has ever been tested on data chosen before the rule was.

This module does that. Four rules, one protocol, no peeking:

``anti_chase_fresh``    fresh top-N by ``anti_chase_score`` behind a
                        not-too-extended / not-too-heavily-traded mask
``winner_trail``        Conviction 7/3, but a big prior winner may hold a keep
                        slot even after it falls out of the keep rank
``core_satellite``      6 core slots by ``controlled_score`` (keep 4, rotate 2)
                        plus 4 satellite slots by ``anti_chase_score``
``breadth_adaptive``    Conviction 7/3 in good breadth, fresh
                        ``actual_like_score`` book when breadth is thin

Every grid contains a **control point that switches the embellishment off** and
collapses the rule to the plain keep-winners book (``cap=0``, ``core_slots=10``,
``breadth=0``). So the walk-forward is not only asked "which parameters?" but
"does the extra machinery get chosen at all when the chooser cannot see the
future?" A fold that picks the control is a fold that voted against the idea.

WHAT IS FROZEN
--------------
``controlled_score`` is imported from ``wf_rotate3`` — the same function object,
not a copy — so the core ranking cannot drift away from the run these variants
are being compared with. ``--verify-rotate3`` (on by default) additionally
asserts on sampled dates that the section builder's ``controlled`` column is
name-for-name and value-for-value identical to ``rotate3_score``.

``anti_chase_score`` and ``actual_like_score`` are ported from
``strategies/keep_winners_rotation/production/scripts/backtests/run_pit2014_strict_strategies.py``
(``add_rule_flags``) term by term. Their extra inputs — the 252-day own-history
volume percentile, the % distance above the 20-day EMA, the cross-sectional
126d/63d/turnover ranks and the weekly RSI — are recomputed here on the panel
rather than read from that project's feature parquet, because this study's
universe (PIT Nifty 500, >= 1 cr / 63d turnover) and its price panel are the
leaderboard's, not that project's.

DELIBERATE DEVIATIONS from the momentum_live reference, none of which adds a
degree of freedom:

1. The gate is ``rotate3_score``'s (close > EMA200, 126d return >= 0, close >=
   0.70 x 252-session high) rather than momentum_live's
   ``close_vs_prior_252d_high_pct >= -30`` against the *shifted* prior high. The
   two differ by one session of the high. Using rotate3's keeps every row in
   this file comparable with the row it is being judged against.
2. ``controlled_score``'s calm legs are cross-sectional percentile cuts, as in
   ``wf_rotate3``, not momentum_live's hard-coded absolute thresholds (58.5877%
   vol, 1.60743 BB ratio, ...). Those constants were fitted on one panel; the
   percentile form is what the walk-forward family froze.
3. ``winner_trail`` measures a holding's gain from the *signal-date* close of the
   rebalance that bought it, not from its execution close the next session. One
   session of drift on a 10-40% threshold, and it keeps the gain computation
   inside the same information set as the ranking.
4. Training combinations start flat, but the selected out-of-sample parameter
   schedule runs through one uninterrupted portfolio. Holdings and costs cross
   fold boundaries exactly as they would in a live book.

CADENCE
-------
Monthly, matching both the momentum_live reference (month-end PIT membership
signal, next-close execution) and the leaderboard protocol. None of the four
specs asks for a weekly book, so the ~5 pp/yr Indian friction tax that
``results/reports/LEAP_FASTREV_REPORT.md`` measured on weekly rebalancing is not in play
here and no weekly arm is run.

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
    run_portfolio_backtest,
)
from wf_rotate3 import (  # noqa: E402
    MIN_SESSIONS,
    TAIL_SESSIONS,
    _ema,
    _weekly_rsi,
    rotate3_score,
)

_YEAR: Final[int] = 252
VOL_PCTILE_MIN_OBS: Final[int] = 60  # momentum_live's rolling_rank_pct min_periods
NO_CAP: Final[int] = 100  # vol_pctile cap this high means "no volume mask"
NO_EXT: Final[float] = 999.0  # extension cap this high means "no anti-chase mask"
NO_RANK_CAP: Final[int] = 999  # keep_rank this high means momentum_live's uncapped keep
VERIFY_DATES: Final[int] = 6


# --------------------------------------------------------------------------- #
# the cross-section: one rebalance date's three scores and two breadth readings
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Section:
    """Everything the four rules need from one signal date.

    ``controlled``/``anti_chase``/``actual_like`` are indexed by the gated names
    only and sorted best-first; the reference's ``ranked()`` filters on
    ``trend_gate`` before every sort, so a name that fails the gate is invisible
    to all three rankings. ``vol_pctile`` and ``ext20`` are aligned to the same
    index and are the two masks ``anti_chase_fresh`` screens on.
    """

    controlled: pd.Series
    anti_chase: pd.Series
    actual_like: pd.Series
    vol_pctile: pd.Series
    ext20: pd.Series
    close: pd.Series
    breadth_pct: float
    median_ret63_pct: float

    @property
    def empty(self) -> bool:
        return self.controlled.empty


_EMPTY_SECTION: Final[Section] = Section(
    controlled=pd.Series(dtype=float),
    anti_chase=pd.Series(dtype=float),
    actual_like=pd.Series(dtype=float),
    vol_pctile=pd.Series(dtype=float),
    ext20=pd.Series(dtype=float),
    close=pd.Series(dtype=float),
    breadth_pct=float("nan"),
    median_ret63_pct=float("nan"),
)


def _order(score: pd.Series, controlled: pd.Series) -> pd.Series:
    """Sort best-first, breaking ties on controlled score then symbol.

    The reference sorts ``[score_col, score_percentile, symbol]``; the second key
    is a monotone transform of ``controlled_score``, so this is the same order.
    Deterministic ties matter — with 10 slots and a points score, exact ties are
    common and a stable order is what makes a rerun reproduce.
    """
    tie = controlled.reindex(score.index)

    def key(symbol: str) -> tuple[float, float, str]:
        value = float(score[symbol])
        second = float(tie[symbol])
        return (
            -value if np.isfinite(value) else np.inf,
            -second if np.isfinite(second) else np.inf,
            symbol,
        )

    return score.reindex(sorted(score.index, key=key))


def build_section(view: MarketView, eligible: tuple[str, ...]) -> Section:
    """Compute the three momentum-live scores for one signal date.

    Every input is a trailing window truncated at ``view.as_of``, so nothing here
    can see past the rebalance date.
    """
    controlled = rotate3_score(view, eligible)
    close_all = view.panel("close")
    if controlled.empty or len(close_all) < MIN_SESSIONS:
        return _EMPTY_SECTION

    window = slice(-TAIL_SESSIONS, None)
    close = close_all.iloc[window]
    volume = view.panel("volume").iloc[window]

    members = pd.Series(False, index=close.columns)
    members.loc[[s for s in eligible if s in members.index]] = True
    n_members = int(members.sum())

    last = close.iloc[-1]
    ret126 = close.iloc[-1] / close.iloc[-127] - 1.0
    ret63 = close.iloc[-1] / close.iloc[-64] - 1.0

    ema20 = _ema(close, 20).iloc[-1]
    ext20 = (last / ema20 - 1.0) * 100.0

    vol_tail = volume.tail(_YEAR)
    vol_pctile = vol_tail.rank(pct=True).iloc[-1] * 100.0
    vol_pctile = vol_pctile.where(vol_tail.notna().sum() >= VOL_PCTILE_MIN_OBS)

    xrank126 = ret126.where(members).rank(pct=True) * 100.0
    xrank63 = ret63.where(members).rank(pct=True) * 100.0
    turnover20 = (close * volume).tail(20).mean()
    liq_rank = turnover20.where(members).rank(pct=True)

    wrsi = _weekly_rsi(close).reindex(close.columns)

    idx = controlled.index
    vol_p = vol_pctile.reindex(idx)
    x126 = xrank126.reindex(idx)
    x63 = xrank63.reindex(idx)

    anti_chase = (
        controlled
        + (vol_p <= 70.0).astype(float)
        + x126.between(40.0, 90.0).astype(float)
        + 0.6 * ext20.reindex(idx).between(0.0, 12.0).astype(float)
        - (x126 > 95.0).astype(float)
    )

    mid126 = (1.0 - (x126.fillna(0.0) - 80.0).abs() / 80.0).clip(0.0, 1.0)
    actual_like = (
        2.5  # trend_gate is true for every name that survived into ``controlled``
        + 0.45 * controlled
        + 1.5 * liq_rank.reindex(idx).fillna(0.0)
        + 1.5 * mid126
        + 0.5 * x63.fillna(0.0) / 100.0
        + 0.6 * (vol_p <= 75.0).astype(float)
        + 0.4 * wrsi.reindex(idx).between(45.0, 75.0).astype(float)
    )

    return Section(
        controlled=controlled,
        anti_chase=_order(anti_chase, controlled),
        actual_like=_order(actual_like, controlled),
        vol_pctile=vol_p,
        ext20=ext20.reindex(idx),
        close=last.reindex(idx),
        breadth_pct=100.0 * len(idx) / n_members if n_members else float("nan"),
        median_ret63_pct=float(ret63.where(members).median() * 100.0),
    )


class SectionCache:
    """Memoises the cross-section by date across parameter combos and folds.

    The section depends only on prices up to the rebalance date and on that
    date's eligible set — never on any book-rule knob, which are all applied
    afterwards. The eligibility check makes that assumption fail loudly rather
    than silently.
    """

    def __init__(self) -> None:
        self._by_date: dict[pd.Timestamp, tuple[tuple[str, ...], Section]] = {}
        self.hits = 0
        self.misses = 0

    def section(self, view: MarketView) -> Section:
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
        computed = build_section(view, eligible)
        self._by_date[view.as_of] = (eligible, computed)
        return computed


# --------------------------------------------------------------------------- #
# parameters — one dataclass per rule
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class AntiChaseParams:
    """Fresh top-``book`` by anti-chase score behind two screens."""

    vol_cap: int  # keep names whose 252d own-volume percentile is <= this
    max_ext: float  # drop names more than this % above their 20-day EMA
    book: int

    @property
    def label(self) -> str:
        return f"v{self.vol_cap}_x{self.max_ext:g}_b{self.book}"

    def as_dict(self) -> dict[str, Any]:
        return {"vol_cap": int(self.vol_cap), "max_ext": float(self.max_ext),
                "book": int(self.book)}


@dataclass(frozen=True)
class WinnerTrailParams:
    """Conviction 7/3 with up to ``cap`` big winners exempt from the keep rank."""

    gain_pct: float  # a holding must have gained at least this much to qualify
    cap: int  # how many such exemptions a rebalance may grant (0 = off)
    keep_rank: int  # NO_RANK_CAP reproduces momentum_live's uncapped keep
    max_keep: int
    book: int

    def __post_init__(self) -> None:
        if self.cap > self.max_keep:
            raise ValueError("cap must be <= max_keep")

    @property
    def label(self) -> str:
        return f"g{self.gain_pct:g}_c{self.cap}_k{self.keep_rank}_m{self.max_keep}_b{self.book}"

    def as_dict(self) -> dict[str, Any]:
        return {"gain_pct": float(self.gain_pct), "cap": int(self.cap),
                "keep_rank": int(self.keep_rank), "max_keep": int(self.max_keep),
                "book": int(self.book)}


@dataclass(frozen=True)
class CoreSatelliteParams:
    """``core_slots`` controlled-score core, the rest anti-chase satellites."""

    core_slots: int
    rotate_core: int
    book: int

    def __post_init__(self) -> None:
        if self.core_slots > self.book:
            raise ValueError("core_slots must be <= book")
        if self.rotate_core > self.core_slots:
            raise ValueError("rotate_core must be <= core_slots")

    @property
    def label(self) -> str:
        return f"c{self.core_slots}_r{self.rotate_core}_b{self.book}"

    def as_dict(self) -> dict[str, Any]:
        return {"core_slots": int(self.core_slots), "rotate_core": int(self.rotate_core),
                "book": int(self.book)}


@dataclass(frozen=True)
class BreadthParams:
    """Switch to a fresh actual-like book when the tape thins out."""

    breadth: float  # % of eligible names passing the gate, below which we switch
    ret63_guard: bool  # also switch when the median 63d member return is negative
    rotate_n: int
    book: int

    @property
    def label(self) -> str:
        return f"b{self.breadth:g}_g{int(self.ret63_guard)}_r{self.rotate_n}_b{self.book}"

    def as_dict(self) -> dict[str, Any]:
        return {"breadth": float(self.breadth), "ret63_guard": bool(self.ret63_guard),
                "rotate_n": int(self.rotate_n), "book": int(self.book)}


# --------------------------------------------------------------------------- #
# the four book rules
# --------------------------------------------------------------------------- #
def _fill_to_book(section: Section, chosen: list[str], book: int) -> list[str]:
    """Top up from the controlled ranking — momentum_live's ``fill_to_ten``."""
    out = list(dict.fromkeys(chosen))
    if len(out) >= book:
        return out[:book]
    for symbol in section.controlled.index:
        if len(out) >= book:
            break
        if symbol not in out:
            out.append(symbol)
    return out


def _equal_weight(held: Sequence[str]) -> pd.Series:
    if not held:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / len(held), index=list(held), dtype=float)


def _params_at(params: Any, view: MarketView) -> Any:
    """Resolve either fixed training params or the causal OOS schedule."""
    return params(view) if callable(params) else params


def _live_holdings(view: MarketView) -> list[str]:
    """Names the engine actually carries into this signal date."""
    weights = pd.Series(view.current_weights, dtype=float)
    return list(weights.index[weights > 1e-12])


def anti_chase_weight_fn(params: AntiChaseParams | Callable[[MarketView], AntiChaseParams], cache: SectionCache):
    """Fully refresh into the top ``book`` anti-chase names each rebalance.

    Memoryless by construction — the spec calls it a fresh book — so there is no
    ``held`` state to carry.
    """

    def weight_fn(view: MarketView) -> pd.Series:
        active = _params_at(params, view)
        section = cache.section(view)
        if section.empty:
            return pd.Series(dtype=float)
        ranked = section.anti_chase
        mask = pd.Series(True, index=ranked.index)
        if active.vol_cap < NO_CAP:
            mask &= section.vol_pctile.reindex(ranked.index) <= active.vol_cap
        if active.max_ext < NO_EXT:
            mask &= section.ext20.reindex(ranked.index) <= active.max_ext
        picks = ranked[mask.fillna(False)].index.tolist()[: active.book]
        return _equal_weight(_fill_to_book(section, picks, active.book))

    return weight_fn


def winner_trail_weight_fn(
    params: WinnerTrailParams | Callable[[MarketView], WinnerTrailParams],
    cache: SectionCache,
):
    """Keep-winners, plus ``cap`` exemptions for holdings sitting on a big gain.

    A qualifying winner must still be gated (so still above its EMA200 and its
    126d return still non-negative) and still above its 20-day EMA, but it may
    have fallen outside ``keep_rank``. That is the whole hypothesis: the plain
    rule sells a name because its rank slipped, and this asks whether the rank
    slip is worth listening to when the name is up 10-40%.

    Holdings come from ``MarketView.current_weights`` rather than a parallel
    closure book.  Only entry prices remain callback state; this keeps them
    aligned with the positions the engine actually executed across fold edges.
    """
    entry: dict[str, float] = {}

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal entry
        active = _params_at(params, view)
        section = cache.section(view)
        if section.empty:
            entry = {}
            return pd.Series(dtype=float)

        held = _live_holdings(view)
        entry = {
            sym: entry.get(sym, float(section.close.get(sym, np.nan)))
            for sym in held
            if np.isfinite(section.close.get(sym, np.nan))
        }
        ranked = section.controlled
        rank_pos = {sym: i + 1 for i, sym in enumerate(ranked.index)}
        gains = {
            sym: (float(section.close[sym]) / entry[sym] - 1.0) * 100.0
            for sym in held
            if sym in rank_pos and sym in entry and entry[sym] > 0
        }

        winners: list[str] = []
        if active.cap > 0:
            qualified = [
                sym for sym, gain in gains.items()
                if gain >= active.gain_pct
                and float(section.ext20.get(sym, float("nan"))) >= 0.0
            ]
            winners = sorted(qualified, key=lambda s: gains[s], reverse=True)[: active.cap]

        normal = [
            sym for sym in held
            if sym not in winners and rank_pos.get(sym, 10**9) <= active.keep_rank
        ]
        normal = sorted(normal, key=lambda s: rank_pos[s])
        keepers = (winners + normal)[: active.max_keep]

        need = active.book - len(keepers)
        fillers = [sym for sym in ranked.index if sym not in keepers][:need]
        held = keepers + fillers
        entry = {
            sym: entry[sym] if sym in keepers and sym in entry else float(section.close[sym])
            for sym in held
        }
        return _equal_weight(held)

    return weight_fn


def core_satellite_weight_fn(
    params: CoreSatelliteParams | Callable[[MarketView], CoreSatelliteParams],
    cache: SectionCache,
):
    """Rotate ``rotate_core`` of the core each month, refill satellites fresh."""
    def weight_fn(view: MarketView) -> pd.Series:
        active = _params_at(params, view)
        section = cache.section(view)
        if section.empty:
            return pd.Series(dtype=float)

        held = _live_holdings(view)
        core_rank = {sym: i for i, sym in enumerate(section.controlled.index)}
        # Any prior holding may be retained as core, satellite names included —
        # that is what the reference does, and it is why a satellite that scores
        # its way up the controlled ranking can graduate into the core.
        valid = [sym for sym in held if sym in core_rank]
        keep_n = max(0, active.core_slots - active.rotate_core)
        chosen = sorted(valid, key=lambda s: core_rank[s])[:keep_n]
        for symbol in section.controlled.index:
            if len(chosen) >= active.core_slots:
                break
            if symbol not in chosen:
                chosen.append(symbol)
        for symbol in section.anti_chase.index:
            if len(chosen) >= active.book:
                break
            if symbol not in chosen:
                chosen.append(symbol)
        picks = _fill_to_book(section, chosen, active.book)
        return _equal_weight(picks)

    return weight_fn


def breadth_adaptive_weight_fn(
    params: BreadthParams | Callable[[MarketView], BreadthParams],
    cache: SectionCache,
):
    """Conviction 7/3 normally; a fresh actual-like book when the tape thins."""
    def weight_fn(view: MarketView) -> pd.Series:
        active = _params_at(params, view)
        section = cache.section(view)
        if section.empty:
            return pd.Series(dtype=float)

        held = _live_holdings(view)
        weak = section.breadth_pct < active.breadth
        if active.ret63_guard and section.median_ret63_pct < 0.0:
            weak = True
        if weak:
            chosen = section.actual_like.index.tolist()[: active.book]
        else:
            rank_pos = {sym: i for i, sym in enumerate(section.controlled.index)}
            valid = [sym for sym in held if sym in rank_pos]
            keep_n = max(0, active.book - active.rotate_n)
            chosen = sorted(valid, key=lambda s: rank_pos[s])[:keep_n]
            for symbol in section.controlled.index:
                if len(chosen) >= active.book:
                    break
                if symbol not in chosen:
                    chosen.append(symbol)
        picks = _fill_to_book(section, chosen, active.book)
        return _equal_weight(picks)

    return weight_fn


# --------------------------------------------------------------------------- #
# rule registry
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Rule:
    name: str
    axes: tuple[str, ...]
    default_grid: str
    build: Callable[[dict[str, list[str]]], list[Any]]
    weight_fn: Callable[[Any, SectionCache], Any]
    param_fields: dict[str, Callable[[Any], Any]]
    tie_break: Callable[[Any], float]
    book_of: Callable[[Any], int]


def _combos(
    axes: dict[str, list[str]], names: Sequence[str], make: Callable[..., Any]
) -> list[Any]:
    """Cartesian product, dropping combos the dataclass rejects as illegal."""
    out: list[Any] = []
    seen: set[str] = set()
    for values in itertools.product(*(axes[n] for n in names)):
        try:
            params = make(*values)
        except ValueError:
            continue
        if params.label in seen:  # e.g. cap=0 makes every gain_pct the same rule
            continue
        seen.add(params.label)
        out.append(params)
    if not out:
        raise ValueError("empty --grid (every combo was invalid)")
    if len(out) > 200:
        raise ValueError(f"grid has {len(out)} combos; keep it under 200")
    return out


def _anti_chase_combos(axes: dict[str, list[str]]) -> list[AntiChaseParams]:
    return _combos(
        axes, ("vol_cap", "max_ext", "book"),
        lambda v, x, b: AntiChaseParams(vol_cap=int(v), max_ext=float(x), book=int(b)),
    )


def _winner_trail_combos(axes: dict[str, list[str]]) -> list[WinnerTrailParams]:
    return _combos(
        axes, ("gain_pct", "cap", "keep_rank", "max_keep", "book"),
        lambda g, c, k, m, b: WinnerTrailParams(
            # cap=0 is the control: no exemption is ever granted, so the gain
            # threshold is meaningless and the label collapses to one combo.
            gain_pct=0.0 if int(c) == 0 else float(g),
            cap=int(c), keep_rank=int(k), max_keep=int(m), book=int(b),
        ),
    )


def _core_satellite_combos(axes: dict[str, list[str]]) -> list[CoreSatelliteParams]:
    return _combos(
        axes, ("core_slots", "rotate_core", "book"),
        lambda c, r, b: CoreSatelliteParams(
            core_slots=int(c), rotate_core=int(r), book=int(b)
        ),
    )


def _breadth_combos(axes: dict[str, list[str]]) -> list[BreadthParams]:
    return _combos(
        axes, ("breadth", "ret63_guard", "rotate_n", "book"),
        lambda t, g, r, b: BreadthParams(
            breadth=float(t), ret63_guard=wf_family.parse_bool(g),
            rotate_n=int(r), book=int(b),
        ),
    )


RULES: Final[dict[str, Rule]] = {
    "anti_chase_fresh": Rule(
        name="anti_chase_fresh",
        axes=("vol_cap", "max_ext", "book"),
        # vol_cap=100 and max_ext=999 are the off switches: that point is a plain
        # fresh top-N by anti-chase score with no screen at all.
        default_grid="vol_cap=70,100;max_ext=10,15,20,999;book=10,15",
        build=_anti_chase_combos,
        weight_fn=anti_chase_weight_fn,
        param_fields={"vol_cap": lambda p: p.vol_cap, "max_ext": lambda p: p.max_ext,
                      "book": lambda p: p.book},
        tie_break=lambda p: float(p.book),
        book_of=lambda p: p.book,
    ),
    "winner_trail": Rule(
        name="winner_trail",
        axes=("gain_pct", "cap", "keep_rank", "max_keep", "book"),
        # cap=0 is the control point: plain Conviction 7/3, no trail.
        default_grid=("gain_pct=10,25,40;cap=0,1,2;keep_rank=25,999;"
                      "max_keep=7;book=10"),
        build=_winner_trail_combos,
        weight_fn=winner_trail_weight_fn,
        param_fields={"gain_pct": lambda p: p.gain_pct, "cap": lambda p: p.cap,
                      "keep_rank": lambda p: p.keep_rank,
                      "max_keep": lambda p: p.max_keep, "book": lambda p: p.book},
        # Ties break toward no exemption: the simpler rule should win a tie.
        tie_break=lambda p: -float(p.cap),
        book_of=lambda p: p.book,
    ),
    "core_satellite": Rule(
        name="core_satellite",
        axes=("core_slots", "rotate_core", "book"),
        # core_slots=10 is the control point: no satellite sleeve at all.
        default_grid="core_slots=4,6,8,10;rotate_core=1,2,3;book=10",
        build=_core_satellite_combos,
        weight_fn=core_satellite_weight_fn,
        param_fields={"core_slots": lambda p: p.core_slots,
                      "rotate_core": lambda p: p.rotate_core, "book": lambda p: p.book},
        # Ties break toward the bigger core: it is the less embellished book.
        tie_break=lambda p: float(p.core_slots),
        book_of=lambda p: p.book,
    ),
    "breadth_adaptive": Rule(
        name="breadth_adaptive",
        axes=("breadth", "ret63_guard", "rotate_n", "book"),
        # breadth=0 with the guard off is the control point: never switches.
        default_grid="breadth=0,40,48,56;ret63_guard=true,false;rotate_n=3;book=10",
        build=_breadth_combos,
        weight_fn=breadth_adaptive_weight_fn,
        param_fields={"breadth": lambda p: p.breadth,
                      "ret63_guard": lambda p: p.ret63_guard,
                      "rotate_n": lambda p: p.rotate_n, "book": lambda p: p.book},
        # Ties break toward never switching.
        tie_break=lambda p: -float(p.breadth),
        book_of=lambda p: p.book,
    ),
}


# --------------------------------------------------------------------------- #
# fidelity check against the module the core score came from
# --------------------------------------------------------------------------- #
def verify_against_rotate3(ctx: wf_family.Context, n_dates: int = VERIFY_DATES) -> None:
    """Assert the section's ``controlled`` column reproduces ``rotate3_score``."""
    from engine import rebalance_dates

    dates = rebalance_dates(ctx.sessions, "monthly")
    picks = [dates[i] for i in np.linspace(len(dates) // 4, len(dates) - 2, n_dates).astype(int)]
    calendar = ctx.store.calendar()
    panel_cache: dict[str, pd.DataFrame] = {}
    for date in picks:
        eligible = ctx.universe.eligible_on(date)
        view = MarketView(ctx.store, date, eligible, calendar=calendar, panel_cache=panel_cache)
        theirs = rotate3_score(view, tuple(eligible))
        section = build_section(view, tuple(eligible))
        if list(theirs.index) != list(section.controlled.index):
            raise AssertionError(f"{date.date()}: ranking differs from rotate3_score")
        if not np.allclose(theirs.to_numpy(), section.controlled.to_numpy(),
                           rtol=0.0, atol=1e-12):
            raise AssertionError(f"{date.date()}: scores differ from rotate3_score")
        for name, ranking in (("anti_chase", section.anti_chase),
                              ("actual_like", section.actual_like)):
            if set(ranking.index) != set(theirs.index):
                raise AssertionError(f"{date.date()}: {name} covers a different name set")
            if not ranking.is_monotonic_decreasing:
                raise AssertionError(f"{date.date()}: {name} is not sorted best-first")
    print(f"  verified against wf_rotate3::rotate3_score on {len(picks)} sampled dates")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--rule", choices=sorted(RULES), required=True)
    known, _ = p.parse_known_args()
    rule = RULES[known.rule]
    wf_family.add_common_args(p, default_grid=rule.default_grid)
    p.add_argument("--verify-rotate3", action=argparse.BooleanOptionalAction, default=True,
                   help="check the cross-section against wf_rotate3 on sampled dates")
    args = p.parse_args()

    combos = rule.build(wf_family.parse_axes(args.grid, rule.axes))
    print(f"rule {rule.name}: {len(combos)} combos -> {[c.label for c in combos]}")
    ctx = wf_family.build_context(args)
    if args.verify_rotate3:
        verify_against_rotate3(ctx)
    cache = SectionCache()

    def run(params: Any, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
        cfg = PortfolioConfig(
            strategy=f"mlive_{rule.name}_{params.label}",
            rebalance=ctx.settings.rebalance,
            top_n=rule.book_of(params),
            cost_model=ctx.settings.cost_model,
            cost_bps=ctx.settings.cost_bps,
            capital=ctx.settings.capital,
            slippage_bps=ctx.settings.slippage_bps,
        )
        result = run_portfolio_backtest(
            ctx.store, cfg, start, end,
            weight_fn=rule.weight_fn(params, cache),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    def run_schedule(
        schedule: Sequence[wf_family.ScheduledParams],
        start: pd.Timestamp,
        end: pd.Timestamp,
    ) -> pd.Series:
        def params_at(view: MarketView) -> Any:
            matches = [
                item.params
                for item in schedule
                if item.active_start <= view.as_of <= item.active_end
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"expected one scheduled {rule.name} combo on {view.as_of.date()}, "
                    f"got {len(matches)}"
                )
            return matches[0]

        cfg = PortfolioConfig(
            strategy=f"mlive_{rule.name}_scheduled_oos",
            rebalance=ctx.settings.rebalance,
            top_n=max(rule.book_of(item.params) for item in schedule),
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
            weight_fn=rule.weight_fn(params_at, cache),
            universe=ctx.universe,
            universe_label="pit_nifty500_wf",
        )
        return pd.Series(result.nav)

    wf_family.walk_forward(
        ctx, args,
        strategy=f"mlive_{rule.name}_walkforward",
        combos=combos,
        run=run,
        run_schedule=run_schedule,
        param_fields=rule.param_fields,
        tie_break=rule.tie_break,
    )
    print(f"cache: {cache.misses} cross-sections computed, {cache.hits} reused")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
