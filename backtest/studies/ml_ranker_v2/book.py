#!/usr/bin/env python3
"""Turnover control and the low-volatility screen, on top of v1's score book.

THE HOLDING BUFFER
------------------
v1's book replaced itself 9.85 times a year and handed 31% of its terminal value
to friction, against 3.92x and 15.6% for the plain 12-1 feature it lost to. Its
own report's §7 measured the consequence: gross of costs the two books were a
statistical tie (26.20% vs 26.99%), so roughly three quarters of the defeat was
friction the model chose to incur.

The fix is the one ``wf_rotate3`` already proved on this panel: enter on the top
``top_n``, but do not sell a name until it falls out of a wider top
``exit_rank``. A name ranked 21st this month is not meaningfully worse than the
name ranked 20th, and paying a round trip to swap them is paying for noise.

Stated precisely, on each decision date:

  1. rank the eligible cross-section by the score;
  2. **keep** every currently-held name still inside the top ``exit_rank``;
  3. **fill** the remaining slots from the top of the ranking;
  4. equal-weight the result at ``1 / top_n``.

``exit_rank <= top_n`` degenerates to the plain top-N book, which is how the
no-buffer control in the report is produced -- same code path, one parameter.

Two properties worth stating because they are easy to get wrong:

* A held name that leaves the *universe* (PIT membership lapses, or turnover
  falls below the floor) is dropped regardless of its score, because it never
  appears in the ranking to be found. The buffer widens the sell rule; it does
  not override eligibility.
* The book is always exactly ``top_n`` names when the cross-section allows it.
  The buffer changes *which* names, never *how many*, so it cannot win by
  quietly running a more concentrated or a more diluted portfolio than the
  control.

THE LOW-VOLATILITY SCREEN
-------------------------
``wf_mom_lowvol`` -- 12-1 momentum ranked inside the calm half of the universe --
is the best blind row this repo has produced (28.89% / 1.44 / -35.6%). v1's
permutation importance found the model had discovered the same thing on its own:
``vol_63`` was its single most important input at 24.5% of the signal, and its
book sat at the 47th percentile of volatility against the 12-1 control's 74th.

So the synthesis question is whether *learned* ranking still adds anything once
the screen has been applied mechanically. ``low_vol_pool`` builds the screen the
same way ``ablate_mom_lowvol.py`` does -- 63-day trailing volatility at or below
the cross-sectional median of that date's eligible names -- and the ranker and
the 12-1 control are then both restricted to it, so they compete inside an
identical pool.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Final, Mapping, Sequence

import numpy as np
import pandas as pd

V1_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "ml_ranker"
sys.path.insert(0, str(V1_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine import BacktestResult, MarketView, PortfolioConfig, run_portfolio_backtest  # noqa: E402
from data_api import OhlcvStore, Universe  # noqa: E402
from portfolio import CAPITAL, UNIVERSE_LABEL, ScoreBook  # noqa: E402

#: Pre-specified default when a fold has no prior out-of-sample record to
#: choose from. The middle of the {30, 40, 60} grid, fixed before any result
#: was seen, so fold 1 is not chosen with hindsight.
DEFAULT_EXIT_RANK: Final[int] = 40


def low_vol_pool(
    vol: pd.DataFrame,
    dates: list[pd.Timestamp],
    eligible: pd.DataFrame,
    quantile: float = 0.5,
) -> dict[pd.Timestamp, frozenset[str]]:
    """Names at or below the cross-sectional ``quantile`` of trailing volatility.

    The cut is recomputed from scratch on every decision date over that date's
    eligible names only, so it is a pure within-date statistic and carries the
    same leakage guarantee as every feature in this study.
    """
    out: dict[pd.Timestamp, frozenset[str]] = {}
    mask = eligible.reindex(columns=vol.columns)
    for date in dates:
        if date not in vol.index:
            continue
        row = vol.loc[date].replace([np.inf, -np.inf], np.nan)
        live = row[mask.loc[date].fillna(False).to_numpy(bool)].dropna()
        if live.empty:
            continue
        cut = float(live.quantile(quantile))
        out[pd.Timestamp(date)] = frozenset(str(s) for s in live[live <= cut].index)
    return out


def buffered_weight_fn(
    book: ScoreBook,
    top_n: int,
    exit_rank: int | Mapping[int, int] | None = None,
    pool: Mapping[pd.Timestamp, frozenset[str]] | None = None,
) -> Callable[[MarketView], pd.Series]:
    """Equal-weight ``top_n`` names, holding each until it leaves ``exit_rank``.

    ``exit_rank`` may be an int, ``None``/``<= top_n`` for no buffer, or a
    ``{year: exit_rank}`` schedule for the walk-forward-selected variant. The
    schedule form is what makes the selected book a single sequential run rather
    than three curves stitched together: the holdings a year inherits are the
    ones the *previous* year's rule actually left behind.

    ``pool`` optionally restricts the tradable set to a per-date subset (the
    low-volatility half). Restricting here rather than at scoring time keeps one
    model and one set of predictions behind every book in the study, so a
    screened row differs from an unscreened one by the screen and nothing else.
    """
    held: list[str] = []

    def exit_for(date: pd.Timestamp) -> int:
        if exit_rank is None:
            return top_n
        if isinstance(exit_rank, Mapping):
            return int(exit_rank.get(int(date.year), DEFAULT_EXIT_RANK))
        return int(exit_rank)

    def weight_fn(view: MarketView) -> pd.Series:
        nonlocal held
        date = pd.Timestamp(view.as_of)
        book.calls.append(date)
        scores = book.scores.get(date)
        if scores is None or scores.empty:
            return pd.Series(dtype=float)
        book.check(date)

        allowed = [s for s in view.eligible if s in scores.index]
        if pool is not None:
            keep_pool = pool.get(date)
            # A date with no screen computed is a date the screen cannot vouch
            # for; standing aside beats silently trading the unscreened universe.
            if keep_pool is None:
                held = []
                return pd.Series(dtype=float)
            allowed = [s for s in allowed if s in keep_pool]
        live = scores.reindex(allowed).dropna()
        if live.empty:
            held = []
            return pd.Series(dtype=float)

        ranked = list(live.sort_values(ascending=False).index)
        position = {name: i for i, name in enumerate(ranked)}
        cutoff = max(exit_for(date), top_n)

        # A name absent from ``position`` is one the universe or the screen has
        # dropped, and it must fail the test outright. Standing in a sentinel
        # rank would let it survive whenever the cross-section is shorter than
        # the cutoff -- which is exactly when a name has just disappeared.
        survivors = [s for s in held
                     if (rank := position.get(s)) is not None and rank < cutoff][:top_n]
        chosen = set(survivors)
        fill = [s for s in ranked if s not in chosen][: top_n - len(survivors)]
        picks = survivors + fill

        held = picks
        book.picks[date] = picks
        return pd.Series(1.0 / top_n, index=picks, dtype=float)

    return weight_fn


def run_book(
    store: OhlcvStore,
    universe: Universe,
    book: ScoreBook,
    label: str,
    start: pd.Timestamp | str,
    end: pd.Timestamp | str,
    top_n: int = 20,
    exit_rank: int | Mapping[int, int] | None = None,
    pool: Mapping[pd.Timestamp, frozenset[str]] | None = None,
    cost_model: str = "groww",
    cost_bps: float = 10.0,
    slippage_bps: float = 5.0,
    rebalance: str = "monthly",
) -> BacktestResult:
    """One score book through the leaderboard's protocol, with the buffer applied."""
    cfg = PortfolioConfig(
        strategy=label,
        rebalance=rebalance,
        top_n=top_n,
        cost_model=cost_model,
        cost_bps=cost_bps,
        capital=CAPITAL,
        slippage_bps=slippage_bps,
    )
    return run_portfolio_backtest(
        store, cfg, start, end,
        weight_fn=buffered_weight_fn(book, top_n, exit_rank, pool),
        universe=universe,
        universe_label=UNIVERSE_LABEL,
    )


def turnover_per_year(picks: Mapping[pd.Timestamp, list[str]]) -> float:
    """One-way name turnover per year, measured from the book's own decisions.

    Identical to v1's function, so the 9.85x it reported and the numbers here
    are the same measurement.
    """
    dates = sorted(picks)
    if len(dates) < 2:
        return float("nan")
    changes = [
        len(set(picks[curr]) - set(picks[prev])) / max(len(picks[prev]), 1)
        for prev, curr in zip(dates, dates[1:])
    ]
    years = (dates[-1] - dates[0]).days / 365.25
    return float(np.sum(changes) / years) if years > 0 else float("nan")


def select_exit_rank_schedule(
    curves: Mapping[int, pd.Series],
    years: Sequence[int],
    metric: Callable[[pd.Series], float],
) -> tuple[dict[int, int], list[dict[str, object]]]:
    """Choose each year's exit rank from the record available before it started.

    The grid is a free parameter, and a free parameter chosen on the whole span
    is not a result. This is the walk-forward version: for year ``Y``, score
    every candidate on its own fixed-rule curve over ``[first year, Y-1]`` and
    take the best. The first year has no prior record and takes
    ``DEFAULT_EXIT_RANK``, which was fixed before any number was computed.

    The candidate curves are the *fixed*-rule books, so the selection input is
    not quite the path the sequential book will take. That approximation is
    one-directional and harmless: it only affects which rule is chosen, never
    what the chosen rule is then allowed to see.
    """
    ordered = sorted(years)
    schedule: dict[int, int] = {}
    trail: list[dict[str, object]] = []
    for year in ordered:
        history = [y for y in ordered if y < year]
        if not history:
            schedule[year] = DEFAULT_EXIT_RANK
            trail.append({"year": year, "chosen_exit_rank": DEFAULT_EXIT_RANK,
                          "selected_on": "pre-specified default", "score": None})
            continue
        window_start, window_end = ordered[0], year - 1
        scored: list[tuple[float, int]] = []
        for candidate, curve in sorted(curves.items()):
            piece = curve.loc[f"{window_start}-01-01":f"{window_end}-12-31"].dropna()
            value = metric(piece) if len(piece) > 60 else float("-inf")
            scored.append((value if np.isfinite(value) else float("-inf"), candidate))
        best_value, best = max(scored)
        schedule[year] = int(best)
        trail.append({
            "year": year, "chosen_exit_rank": int(best),
            "selected_on": f"{window_start}..{window_end}",
            "score": round(best_value, 4) if np.isfinite(best_value) else None,
        })
    return schedule, trail
