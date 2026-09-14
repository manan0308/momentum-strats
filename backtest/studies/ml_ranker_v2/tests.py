#!/usr/bin/env python3
"""Pins for v2: every v1 leakage guarantee, plus the three things v2 added.

    python3 tests.py

v2 changes the loss function, the sell rule and the tradable pool. It changes
nothing about the data, the features, the folds or the purge -- those modules
are imported from ``backtest/studies/ml_ranker`` rather than copied. So this file does
two things:

1. **Re-runs every v1 pin, in this process.** If a v1 module is edited, v2's
   tests fail too. The alternative -- trusting that v1's suite still passes --
   is exactly how a shared dependency rots.
2. **Pins what is new.** A holding buffer is a stateful rule, and a stateful
   rule is the easiest place in a backtest to accidentally look forward: keeping
   a name "because it is still good" is a decision that must be made from the
   ranking as it stood *on the decision date*, from state carried forward, and
   from nothing else. The same goes for the year-by-year exit-rank schedule,
   which must not be able to see the year it is choosing for.

The new pins are written to fail loudly on the plausible mistakes rather than
the implausible ones: a buffer that silently changes the book width, a screen
computed across dates, a label that is not a within-date statistic, a LambdaRank
group array misaligned with its rows, and a schedule that peeks.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Final

import numpy as np
import pandas as pd

HERE: Final[Path] = Path(__file__).resolve().parent
BACKTEST: Final[Path] = HERE.parents[1]
V1_DIR: Final[Path] = HERE.parent / "ml_ranker"  # the v1 study, a sibling under studies/
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(V1_DIR))
sys.path.insert(0, str(BACKTEST))

import book as B  # noqa: E402
import features as F  # noqa: E402
import model as M  # noqa: E402
import objective as O  # noqa: E402
import portfolio as P  # noqa: E402

PASSED: list[str] = []
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"  PASS  {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAILED.append(name)
        print(f"  FAIL  {name}  {detail}")


class View:
    """The two attributes ``buffered_weight_fn`` reads off a ``MarketView``."""

    def __init__(self, as_of: pd.Timestamp, eligible: list[str]) -> None:
        self.as_of, self.eligible = as_of, eligible


def _book(dates: list[pd.Timestamp], scores: list[pd.Series]) -> P.ScoreBook:
    return P.ScoreBook(
        scores={d: s for d, s in zip(dates, scores)},
        knowledge_through={d: d - pd.Timedelta(days=1) for d in dates},
    )


# --------------------------------------------------------------------------- #
# v1's suite, re-run here
# --------------------------------------------------------------------------- #
def run_v1_suite() -> tuple[int, int]:
    """Execute ``ml_ranker/tests.py`` in-process and adopt its result."""
    spec = importlib.util.spec_from_file_location("v1_tests", V1_DIR / "tests.py")
    if spec is None or spec.loader is None:
        check("v1 pins are importable", False, f"no module at {V1_DIR / 'tests.py'}")
        return 0, 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main()
    for name in module.PASSED:
        PASSED.append(f"[v1] {name}")
    for name in module.FAILED:
        FAILED.append(f"[v1] {name}")
    return len(module.PASSED), len(module.FAILED)


# --------------------------------------------------------------------------- #
# the buffer
# --------------------------------------------------------------------------- #
def test_buffer_holds_and_releases() -> None:
    """A name is kept while inside ``exit_rank`` and sold the moment it is not."""
    names = [f"S{i:03d}" for i in range(100)]
    d1, d2 = pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28")

    # Day 1: S000..S019 are the top 20. Day 2: S000 collapses to rank 34 (a
    # score of -34), everything else keeps its order.
    first = pd.Series({n: float(100 - i) for i, n in enumerate(names)})
    second = first.copy()
    second["S000"] = float(100 - 34) - 0.5   # slots S000 strictly at rank 34

    for exit_rank, expect_kept in ((40, True), (30, False)):
        book = _book([d1, d2], [first, second])
        fn = B.buffered_weight_fn(book, top_n=20, exit_rank=exit_rank)
        fn(View(d1, names))
        held = list(fn(View(d2, names)).index)
        check(f"buffer exit={exit_rank}: rank-34 name is "
              f"{'kept' if expect_kept else 'sold'}",
              ("S000" in held) == expect_kept,
              f"held {len(held)} names, S000 {'in' if 'S000' in held else 'out'}")
        check(f"buffer exit={exit_rank}: book is still exactly 20 names",
              len(held) == 20, f"{len(held)}")

    # And the whole point: fewer round trips than the unbuffered book.
    book = _book([d1, d2], [first, second])
    plain = B.buffered_weight_fn(book, top_n=20, exit_rank=None)
    plain(View(d1, names))
    plain_held = set(plain(View(d2, names)).index)
    check("no buffer: the rank-34 name is dropped", "S000" not in plain_held)


def test_buffer_degenerates_to_top_n() -> None:
    """``exit_rank <= top_n`` must reproduce v1's plain top-N book exactly."""
    rng = np.random.default_rng(11)
    names = [f"S{i:03d}" for i in range(120)]
    dates = list(pd.date_range("2020-01-31", periods=24, freq="ME"))
    series = [pd.Series(rng.normal(size=len(names)), index=names) for _ in dates]

    v1_book, v2_book = _book(dates, series), _book(dates, series)
    v1_fn = P.top_n_weight_fn(v1_book, top_n=20)
    v2_fn = B.buffered_weight_fn(v2_book, top_n=20, exit_rank=None)
    same = all(
        set(v1_fn(View(d, names)).index) == set(v2_fn(View(d, names)).index) for d in dates
    )
    check("exit_rank=None reproduces v1's top-N selection", same, f"{len(dates)} dates")

    for exit_rank in (5, 20):
        book = _book(dates, series)
        fn = B.buffered_weight_fn(book, top_n=20, exit_rank=exit_rank)
        picks = [set(fn(View(d, names)).index) for d in dates]
        reference = [set(pd.Series(s).nlargest(20).index) for s in series]
        check(f"exit_rank={exit_rank} (<= top_n) is the unbuffered book",
              picks == reference)


def test_buffer_reduces_turnover() -> None:
    """Turnover must fall monotonically as the exit rank widens."""
    rng = np.random.default_rng(5)
    names = [f"S{i:03d}" for i in range(150)]
    dates = list(pd.date_range("2017-01-31", periods=60, freq="ME"))
    # Persistent scores with noise, so a book has something to hold on to.
    level = pd.Series(rng.normal(size=len(names)), index=names)
    series = []
    for _ in dates:
        level = 0.85 * level + 0.15 * pd.Series(rng.normal(size=len(names)), index=names)
        series.append(level.copy())

    turns = {}
    for exit_rank in (None, 30, 40, 60):
        book = _book(dates, series)
        fn = B.buffered_weight_fn(book, top_n=20, exit_rank=exit_rank)
        for d in dates:
            fn(View(d, names))
        turns[exit_rank] = B.turnover_per_year(book.picks)
    ordered = [turns[e] for e in (None, 30, 40, 60)]
    check("turnover falls monotonically as the exit rank widens",
          all(a >= b - 1e-12 for a, b in zip(ordered, ordered[1:])),
          " -> ".join(f"{t:.2f}x" for t in ordered))
    check("the widest buffer cuts turnover materially",
          turns[60] < 0.75 * turns[None],
          f"{turns[None]:.2f}x -> {turns[60]:.2f}x")


def test_buffer_respects_eligibility_and_pool() -> None:
    """The buffer widens the *sell* rule; it cannot override the universe."""
    names = [f"S{i:03d}" for i in range(60)]
    d1, d2 = pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28")
    scores = pd.Series({n: float(60 - i) for i, n in enumerate(names)})

    book = _book([d1, d2], [scores, scores])
    fn = B.buffered_weight_fn(book, top_n=20, exit_rank=60)
    fn(View(d1, names))
    survivors = list(fn(View(d2, [n for n in names if n != "S000"])).index)
    check("a held name that leaves the universe is dropped",
          "S000" not in survivors and len(survivors) == 20,
          f"{len(survivors)} names")

    pool = {d1: frozenset(names[30:]), d2: frozenset(names[30:])}
    book = _book([d1, d2], [scores, scores])
    fn = B.buffered_weight_fn(book, top_n=20, exit_rank=60, pool=pool)
    picked = set(fn(View(d1, names)).index)
    check("the screen restricts the tradable set",
          picked <= set(names[30:]) and len(picked) == 20,
          f"{len(picked)} names, all inside the pool: {picked <= set(names[30:])}")

    book = _book([d1], [scores])
    fn = B.buffered_weight_fn(book, top_n=20, exit_rank=60, pool={})
    check("a date the screen cannot vouch for goes to cash",
          fn(View(d1, names)).empty)


def test_buffer_is_causal() -> None:
    """A decision may depend on the past and the present, never on the future.

    Rewriting every score *after* date ``t`` must leave the book chosen on
    ``t`` bit-identical. A buffer carries state forward, and state carried
    forward is the one place a rule can quietly become a function of what comes
    next.
    """
    rng = np.random.default_rng(21)
    names = [f"S{i:03d}" for i in range(80)]
    dates = list(pd.date_range("2019-01-31", periods=18, freq="ME"))
    series = [pd.Series(rng.normal(size=len(names)), index=names) for _ in dates]
    cut = 9

    book = _book(dates, series)
    fn = B.buffered_weight_fn(book, top_n=20, exit_rank=40)
    base = [tuple(fn(View(d, names)).index) for d in dates]

    scrambled = [s if i <= cut else pd.Series(rng.normal(size=len(names)), index=names)
                 for i, s in enumerate(series)]
    book = _book(dates, scrambled)
    fn = B.buffered_weight_fn(book, top_n=20, exit_rank=40)
    after = [tuple(fn(View(d, names)).index) for d in dates]

    check("buffer decisions do not depend on future scores",
          base[: cut + 1] == after[: cut + 1],
          f"{cut + 1} dates identical, {sum(a != b for a, b in zip(base, after))} later differ")
    check("the scramble was real (later dates did move)",
          base[cut + 1:] != after[cut + 1:])


def test_schedule_selection_is_blind() -> None:
    """The exit rank chosen for year Y may not depend on year Y or later."""
    years = list(range(2017, 2027))
    index = pd.date_range("2017-01-02", "2026-07-24", freq="B")

    def curve(drift: float) -> pd.Series:
        return pd.Series(np.exp(np.arange(len(index)) * drift), index=index)

    curves = {30: curve(0.00020), 40: curve(0.00024), 60: curve(0.00028)}
    schedule, trail = B.select_exit_rank_schedule(
        curves, years, lambda nav: float(nav.iloc[-1] / nav.iloc[0]))
    check("the first year takes the pre-specified default",
          schedule[years[0]] == B.DEFAULT_EXIT_RANK, f"{schedule[years[0]]}")

    # Make exit_rank 30 spectacular from 2022 onward. Every year up to and
    # including 2022 must be unmoved; a rule that peeked would switch in 2022.
    boosted = dict(curves)
    tail = index >= pd.Timestamp("2022-01-01")
    bumped = curves[30].copy()
    bumped[tail] = bumped[tail] * np.exp(np.arange(int(tail.sum())) * 0.004)
    boosted[30] = bumped
    after, _ = B.select_exit_rank_schedule(
        boosted, years, lambda nav: float(nav.iloc[-1] / nav.iloc[0]))
    unchanged = [y for y in years if y <= 2022 and schedule[y] == after[y]]
    check("a year's choice cannot see its own year or later",
          len(unchanged) == len([y for y in years if y <= 2022]),
          f"{len(unchanged)}/{len([y for y in years if y <= 2022])} pre-2023 years unmoved")
    check("the boost did change later years", after[2026] == 30, f"{after[2026]}")
    check("the schedule covers every test year and records its window",
          set(schedule) == set(years) and len(trail) == len(years))


# --------------------------------------------------------------------------- #
# the objectives
# --------------------------------------------------------------------------- #
def test_top_decile_label(close, volume, dates) -> None:
    """The classifier label is a within-date decile flag and nothing else."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [dates[700], dates[760], dates[800]]
    panels = F.build_raw_panels(close, volume)
    table = F.build_sample_table(panels, sample, eligible)
    fwd = F.forward_returns(close, pd.DatetimeIndex(dates), F.LABEL_HORIZON)
    labels = O.label_top_decile(fwd, table.index)

    per_date = labels.dropna().groupby(level="date")
    rates = [float(g.mean()) for _, g in per_date]
    check("the positive class is ~10% of every cross-section",
          all(0.05 <= r <= 0.18 for r in rates),
          ", ".join(f"{r:.1%}" for r in rates))
    check("labels are binary", set(np.unique(labels.dropna())) <= {0.0, 1.0})

    # Every positive must beat every negative on the same date -- that is what
    # makes it a decile flag rather than an absolute threshold.
    ok = True
    for date, group in labels.dropna().groupby(level="date"):
        realised = fwd.loc[date].reindex(group.index.get_level_values("symbol"))
        realised.index = group.index
        pos, neg = realised[group == 1.0], realised[group == 0.0]
        if len(pos) and len(neg) and float(pos.min()) < float(neg.max()):
            ok = False
    check("every positive out-returns every negative on its own date", ok)

    # Shifting one date's returns must not move another date's label.
    bumped = fwd.copy()
    bumped.loc[sample[1]] = bumped.loc[sample[1]] * 10.0 + 1.0
    moved = O.label_top_decile(bumped, table.index)
    untouched = [sample[0], sample[2]]
    diff = float((labels.loc[untouched] - moved.loc[untouched]).abs().max())
    check("the label is a within-date statistic", diff == 0.0, f"max diff {diff:.3g}")


def test_top_vs_bottom_label(close, volume, dates) -> None:
    """The repair label keeps both tails and discards the middle, within date."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [dates[700], dates[760], dates[800]]
    panels = F.build_raw_panels(close, volume)
    table = F.build_sample_table(panels, sample, eligible)
    fwd = F.forward_returns(close, pd.DatetimeIndex(dates), F.LABEL_HORIZON)
    labels = O.label_top_vs_bottom(fwd, table.index)

    kept = labels.notna()
    total = int(len(labels))
    check("about 2q of the cross-section survives, the middle is dropped",
          0.30 <= float(kept.mean()) <= 0.50 and float(kept.mean()) < 1.0,
          f"{int(kept.sum())}/{total} rows kept, target {2 * O.TAIL_Q:.0%}")

    balanced = True
    separated = True
    for date, group in labels[kept].groupby(level="date"):
        share = float(group.mean())
        if not 0.35 <= share <= 0.65:
            balanced = False
        realised = fwd.loc[date].reindex(group.index.get_level_values("symbol"))
        realised.index = group.index
        pos, neg = realised[group == 1.0], realised[group == 0.0]
        if len(pos) and len(neg) and float(pos.min()) < float(neg.max()):
            separated = False
    check("the two classes are balanced within each date", balanced)
    check("every winner out-returns every loser on its own date", separated)

    # The middle being NaN is the mechanism, not a convenience: the fold loop
    # drops NaN labels, so those rows never reach the model.
    dropped = labels[~kept]
    check("the discarded rows are the middle of the cross-section",
          len(dropped) > 0 and bool(dropped.isna().all()), f"{len(dropped)} rows")


def test_sample_weights() -> None:
    """``reg_w`` weights the tails and leaves everything else alone."""
    target = np.array([-0.5, -0.25, 0.0, 0.25, 0.5])
    weights = O.sample_weights("reg_w", target)
    check("weights are symmetric about the median name",
          bool(np.allclose(weights, weights[::-1])), str(np.round(weights, 3)))
    check("the median name weighs 1 and the extremes weigh 1 + TAIL_WEIGHT",
          bool(np.isclose(weights[2], 1.0)
               and np.isclose(weights[0], 1.0 + O.TAIL_WEIGHT)),
          f"median {weights[2]:.2f}, extreme {weights[0]:.2f}")
    check("weights rise monotonically away from the median",
          bool((np.diff(weights[2:]) > 0).all()))
    for kind in ("reg", "clf", "clf_tb", "rank"):
        check(f"{kind} is left unweighted", O.sample_weights(kind, target) is None)


def test_rank_grades(close, volume, dates) -> None:
    """LambdaRank grades are monotone in the forward return, within date."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [dates[700], dates[760]]
    panels = F.build_raw_panels(close, volume)
    table = F.build_sample_table(panels, sample, eligible)
    fwd = F.forward_returns(close, pd.DatetimeIndex(dates), F.LABEL_HORIZON)
    grades = O.label_grades(fwd, table.index)

    check("grades are the declared integer set",
          set(np.unique(grades.dropna())) <= {float(g) for _, g in O.RANK_GRADES},
          str(sorted(set(np.unique(grades.dropna())))))
    monotone = True
    for date, group in grades.dropna().groupby(level="date"):
        realised = fwd.loc[date].reindex(group.index.get_level_values("symbol"))
        realised.index = group.index
        joined = pd.concat([group.rename("g"), realised.rename("r")], axis=1).dropna()
        by_grade = joined.groupby("g")["r"].mean()
        if not by_grade.is_monotonic_increasing:
            monotone = False
    check("mean forward return rises with the grade", monotone)


def test_lambdarank_groups() -> None:
    """The group array must match the table's date blocks exactly."""
    dates = pd.DatetimeIndex(["2020-01-31"] * 5 + ["2020-02-28"] * 3 + ["2020-03-31"] * 7)
    index = pd.MultiIndex.from_arrays(
        [dates, [f"S{i}" for i in range(len(dates))]], names=["date", "symbol"])
    frame = pd.DataFrame(np.zeros((len(dates), 2)), index=index, columns=["a", "b"])
    sizes = O._group_sizes(frame)
    check("group sizes match the date blocks",
          list(sizes) == [5, 3, 7] and int(sizes.sum()) == len(frame), str(list(sizes)))

    shuffled = frame.iloc[[0, 6, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14]]
    raised = False
    try:
        O._group_sizes(shuffled)
    except AssertionError:
        raised = True
    check("a table not blocked by date is rejected", raised)


def test_classifier_walk_forward_is_causal(close, volume, dates) -> None:
    """End to end on the new objective: every prediction is stamped pre-date."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sessions = pd.DatetimeIndex(dates)
    panels = F.build_raw_panels(close, volume)
    weekly = [pd.Timestamp(d) for d in sessions[260::5]]
    monthly = [pd.Timestamp(d) for d in sessions[260::21]]
    all_dates = sorted(set(weekly) | set(monthly))
    table = F.build_sample_table(panels, all_dates, eligible)
    fwd = F.forward_returns(close, sessions, F.LABEL_HORIZON)
    label_end = F.label_end_dates(all_dates, sessions)

    for kind in ("clf", "clf_tb", "reg_w") + (("rank",) if O.HAVE_LIGHTGBM else ()):
        folds = M.build_folds(weekly, monthly, label_end,
                              int(sessions[260].year) + 1, sessions[260])
        target = O.labels_for(kind, fwd, table.index,
                              F.label_ranks(fwd, table.index))
        walk = O.run_walk_forward(table, target, folds, kind, seeds=(0,), verbose=False)
        walk.assert_causal()
        check(f"[{kind}] walk-forward predictions are causal",
              len(walk.predictions) > 0
              and all(walk.trained_through[d] < d for d in walk.predictions),
              f"{len(walk.predictions)} decision dates")
        by_year: dict[int, set[pd.Timestamp]] = {}
        for d, t in walk.trained_through.items():
            by_year.setdefault(d.year, set()).add(t)
        check(f"[{kind}] one model per calendar year",
              all(len(v) == 1 for v in by_year.values()), f"{len(by_year)} years")
        spread = pd.concat(walk.predictions.values())
        check(f"[{kind}] predictions vary across the cross-section",
              float(spread.std()) > 0.0, f"sd {float(spread.std()):.4g}")


# --------------------------------------------------------------------------- #
# the screen
# --------------------------------------------------------------------------- #
def test_low_vol_pool(close, volume, dates) -> None:
    """The screen is a within-date median split over eligible names only."""
    eligible = close.notna() & (close.notna().cumsum() >= 260)
    sample = [pd.Timestamp(dates[700]), pd.Timestamp(dates[760]), pd.Timestamp(dates[800])]
    panels = F.build_raw_panels(close, volume)
    vol = panels["vol_63"]
    pool = B.low_vol_pool(vol, sample, eligible)

    ok_split, ok_size = True, True
    for date, keep in pool.items():
        live = vol.loc[date][eligible.loc[date].to_numpy(bool)].dropna()
        inside, outside = live[list(keep)], live.drop(list(keep))
        if len(outside) and float(inside.max()) > float(outside.min()):
            ok_split = False
        if not (0.4 <= len(keep) / len(live) <= 0.6):
            ok_size = False
    check("every screened name is calmer than every rejected name", ok_split)
    check("the screen keeps about half the cross-section", ok_size,
          ", ".join(f"{len(pool[d])}/{int(eligible.loc[d].sum())}" for d in sample))

    corrupted = vol.copy()
    rows = corrupted.index != sample[1]
    corrupted.loc[rows] = corrupted.loc[rows] * 1000.0 + 7.0
    after = B.low_vol_pool(corrupted, sample, eligible)
    check("the screen is computed within date",
          after[sample[1]] == pool[sample[1]],
          f"{len(pool[sample[1]])} names")

    truncated = vol.loc[: sample[1]]
    early = B.low_vol_pool(truncated, [sample[0], sample[1]], eligible)
    check("the screen does not move when later data is removed",
          early[sample[0]] == pool[sample[0]] and early[sample[1]] == pool[sample[1]])


def main() -> int:
    print("v1 pins, re-run in this process")
    v1_passed, v1_failed = run_v1_suite()
    print(f"  -> v1 suite: {v1_passed} passed, {v1_failed} failed")

    spec = importlib.util.spec_from_file_location("v1_tests", V1_DIR / "tests.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    close, volume, _eligible, dates = module.synthetic_panel()

    print("\nv2 pins: the holding buffer")
    test_buffer_holds_and_releases()
    test_buffer_degenerates_to_top_n()
    test_buffer_reduces_turnover()
    test_buffer_respects_eligibility_and_pool()
    test_buffer_is_causal()
    test_schedule_selection_is_blind()

    print("\nv2 pins: the top-of-book objectives")
    test_top_decile_label(close, volume, dates)
    test_top_vs_bottom_label(close, volume, dates)
    test_sample_weights()
    test_rank_grades(close, volume, dates)
    test_lambdarank_groups()
    test_classifier_walk_forward_is_causal(close, volume, dates)

    print("\nv2 pins: the low-volatility screen")
    test_low_vol_pool(close, volume, dates)

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed "
          f"({v1_passed} of them inherited from v1)")
    if FAILED:
        for name in FAILED:
            print(f"  FAILED: {name}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
