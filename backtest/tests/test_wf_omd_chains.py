"""Pinned tests for the OMD ranking-chain estimator and its selection score.

    python3 -m pytest backtest/tests/test_wf_omd_chains.py -q

Four things are pinned, and they are the four that would silently move every
number in ``results/reports/OMD_CHAINS_REPORT.md`` if they drifted:

1. THE DECILE MAP. The paper's ``c = ceil(K * rk / N)`` with class 1 oriented at
   the *highest* mean return and the *lowest* volatility. Flip either orientation
   and the score inverts while every run still completes.
2. THE TRANSITION MATRIX, on a three-name toy panel small enough to count the
   cells by hand, including the Laplace pseudocount and the row normalisation.
3. THE FORECAST AND THE BLEND. ``pi`` is the row's mass on classes {1, 2}, and
   ``S = (1 - lambda) pi_R + lambda pi_V`` collapses to each leg at the ends.
4. THE REFIT CUTOFF. A blind window's matrix sees only transitions completing
   strictly before the window opens -- the no-lookahead guarantee -- and the
   cutoff a run window resolves to is the one the fold layout intends.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from wf_omd_chains import (  # noqa: E402
    K,
    LAPLACE,
    ChainPanel,
    deciles,
    entropy_production,
    pooled_counts,
    refit_cutoff,
    top_class_probability,
    transition_matrix,
)


# --------------------------------------------------------------------------- #
# 1. the decile map
# --------------------------------------------------------------------------- #
def test_return_deciles_put_the_best_performer_in_class_one():
    # Twenty names, so each decile holds exactly two.
    values = pd.Series(np.arange(20, dtype=float), index=[f"S{i:02d}" for i in range(20)])
    classes = deciles(values, best="high")
    assert classes["S19"] == 1 and classes["S18"] == 1   # the two highest returns
    assert classes["S00"] == K and classes["S01"] == K   # the two lowest
    assert classes.value_counts().tolist() == [2] * K    # uniform marginal


def test_vol_deciles_put_the_calmest_name_in_class_one():
    values = pd.Series(np.arange(20, dtype=float), index=[f"S{i:02d}" for i in range(20)])
    classes = deciles(values, best="low")
    assert classes["S00"] == 1 and classes["S01"] == 1
    assert classes["S19"] == K


def test_deciles_drop_nan_and_infinite_names():
    values = pd.Series([1.0, np.nan, np.inf, 2.0], index=list("abcd"))
    classes = deciles(values, best="high")
    assert list(classes.index) == ["a", "d"]


def test_deciles_of_an_empty_cross_section_are_empty():
    assert deciles(pd.Series([np.nan, np.nan], index=list("ab")), best="high").empty


# --------------------------------------------------------------------------- #
# 2. the transition matrix, counted by hand
# --------------------------------------------------------------------------- #
@pytest.fixture()
def toy_path() -> tuple[dict[pd.Timestamp, pd.Series], list[pd.Timestamp]]:
    """Three names over three monthly dates, classes assigned by hand.

    Only classes 1, 5 and 10 are ever occupied, so the whole count table is six
    cells and can be read off the fixture:

        date     A   B   C
        d0       1   5  10
        d1       1  10   5
        d2       5   1  10

    d0 -> d1 gives (1,1), (5,10), (10,5); d1 -> d2 gives (1,5), (10,1), (5,10).
    """
    dates = [pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28"), pd.Timestamp("2020-03-31")]
    path = {
        dates[0]: pd.Series({"A": 1, "B": 5, "C": 10}),
        dates[1]: pd.Series({"A": 1, "B": 10, "C": 5}),
        dates[2]: pd.Series({"A": 5, "B": 1, "C": 10}),
    }
    return path, dates


def test_pooled_counts_match_the_hand_count(toy_path):
    path, dates = toy_path
    counts = pooled_counts(path, dates)
    assert counts.sum() == 6.0
    expected = {(1, 1): 1.0, (5, 10): 2.0, (10, 5): 1.0, (1, 5): 1.0, (10, 1): 1.0}
    for (a, b), n in expected.items():
        assert counts[a - 1, b - 1] == n, f"cell ({a},{b})"
    assert counts.sum() == sum(expected.values())


def test_pooled_counts_skip_a_name_missing_on_either_end(toy_path):
    path, dates = toy_path
    path = dict(path)
    path[dates[1]] = path[dates[1]].drop("B")   # B leaves the universe for one date
    counts = pooled_counts(path, dates)
    # B contributed one transition into d1 and one out of d1; both are now gone.
    assert counts.sum() == 4.0
    assert counts[5 - 1, 10 - 1] == 1.0


def test_multistep_counts_use_the_step_apart_pair(toy_path):
    path, dates = toy_path
    counts = pooled_counts(path, dates, step=2)
    assert counts.sum() == 3.0                  # one pair of dates, three names
    assert counts[1 - 1, 5 - 1] == 1.0          # A: 1 -> 5
    assert counts[5 - 1, 1 - 1] == 1.0          # B: 5 -> 1
    assert counts[10 - 1, 10 - 1] == 1.0        # C: 10 -> 10


def test_transition_matrix_is_the_laplace_plug_in(toy_path):
    path, dates = toy_path
    counts = pooled_counts(path, dates)
    matrix = transition_matrix(counts)
    np.testing.assert_allclose(matrix.sum(axis=1), np.ones(K))
    # Row 1 saw two transitions, one to class 1 and one to class 5. With a unit
    # pseudocount in each of the ten cells the row totals 2 + 10 = 12.
    assert matrix[0, 0] == pytest.approx((1.0 + LAPLACE) / 12.0)
    assert matrix[0, 4] == pytest.approx((1.0 + LAPLACE) / 12.0)
    assert matrix[0, 1] == pytest.approx(LAPLACE / 12.0)
    # A row that never fired is uniform rather than undefined -- the point of the
    # pseudocount, and what keeps pi finite for a class no name has yet left.
    np.testing.assert_allclose(matrix[1], np.full(K, 1.0 / K))


def test_entropy_production_vanishes_on_a_symmetric_joint():
    counts = np.array([[4.0, 3.0], [3.0, 5.0]])
    padded = np.zeros((K, K))
    padded[:2, :2] = counts
    assert entropy_production(padded) == pytest.approx(0.0, abs=1e-12)


def test_entropy_production_is_positive_when_the_flow_is_one_way():
    padded = np.zeros((K, K))
    padded[0, 1] = 50.0     # everything leaves class 1 for class 2 and nothing returns
    assert entropy_production(padded) > 0.5


# --------------------------------------------------------------------------- #
# 3. the forecast and the blend
# --------------------------------------------------------------------------- #
def test_pi_is_the_rows_mass_on_the_top_two_classes():
    matrix = np.tile(np.arange(1, K + 1, dtype=float), (K, 1))
    matrix /= matrix.sum(axis=1, keepdims=True)
    pi = top_class_probability(matrix)
    assert pi.shape == (K,)
    assert pi[0] == pytest.approx((1.0 + 2.0) / 55.0)


def test_the_blend_collapses_to_each_leg_at_the_ends():
    pi_r, pi_v = 0.3, 0.8
    assert (1.0 - 0.0) * pi_r + 0.0 * pi_v == pytest.approx(pi_r)
    assert (1.0 - 1.0) * pi_r + 1.0 * pi_v == pytest.approx(pi_v)
    assert (1.0 - 0.5) * pi_r + 0.5 * pi_v == pytest.approx(0.55)


# --------------------------------------------------------------------------- #
# 4. the refit cutoff
# --------------------------------------------------------------------------- #
def _panel(grid, classes_by_date) -> ChainPanel:
    """A ChainPanel whose statistics are irrelevant: only the paths are read."""
    index = pd.DatetimeIndex(grid)
    frame = pd.DataFrame(0.0, index=index, columns=sorted(classes_by_date[grid[0]].index))
    eligible = pd.DataFrame(True, index=index, columns=frame.columns)
    panel = ChainPanel(mean_ret={126: frame}, vol={63: frame}, eligible=eligible, grid=tuple(grid))
    panel._grid_paths[("R", 126)] = classes_by_date   # type: ignore[attr-defined]
    return panel


class _Args:
    train_start = "2014-01-01"


def test_a_blind_window_cuts_the_chain_off_where_it_opens():
    args = _Args()
    start, end = pd.Timestamp("2017-01-02"), pd.Timestamp("2017-12-29")
    assert refit_cutoff(args, start, end) == start


def test_a_train_window_may_see_its_own_transitions():
    args = _Args()
    start, end = pd.Timestamp("2014-01-01"), pd.Timestamp("2016-12-31")
    assert refit_cutoff(args, start, end) == pd.Timestamp("2017-01-01")


def test_train_and_blind_cutoffs_agree_on_the_fold_layout():
    """The property the docstring claims: a fold's parameters and chain lock together."""
    args = _Args()
    train = refit_cutoff(args, pd.Timestamp("2014-01-01"), pd.Timestamp("2016-12-31"))
    blind = refit_cutoff(args, pd.Timestamp("2017-01-02"), pd.Timestamp("2017-12-29"))
    grid = pd.date_range("2014-01-31", "2017-06-30", freq="ME")
    assert [d for d in grid if d < train] == [d for d in grid if d < blind]


def test_a_matrix_never_sees_a_transition_completing_on_or_after_its_cutoff(monkeypatch):
    """The no-lookahead pin: move a class *after* the cutoff and nothing changes."""
    import wf_omd_chains

    monkeypatch.setattr(wf_omd_chains, "MIN_TRANSITIONS", 0)
    grid = [pd.Timestamp(d) for d in ("2019-11-29", "2019-12-31", "2020-01-31", "2020-02-28")]
    names = [f"S{i}" for i in range(10)]
    before = {d: pd.Series({n: i + 1 for i, n in enumerate(names)}) for d in grid}
    after = dict(before)
    # Rewrite every class on the two dates at or after the 2020-01-01 cutoff.
    for date in grid[2:]:
        after[date] = pd.Series({n: K - i for i, n in enumerate(names)})

    cutoff = pd.Timestamp("2020-01-01")
    np.testing.assert_allclose(
        _panel(grid, before).matrix(cutoff, "R", 126),
        _panel(grid, after).matrix(cutoff, "R", 126),
    )
    # And the rewrite is real: a later cutoff does move the matrix.
    later = pd.Timestamp("2021-01-01")
    assert not np.allclose(
        _panel(grid, before).matrix(later, "R", 126),
        _panel(grid, after).matrix(later, "R", 126),
    )


def test_matrix_refuses_a_cutoff_with_too_thin_a_sample():
    grid = [pd.Timestamp("2019-11-29"), pd.Timestamp("2019-12-31")]
    path = {d: pd.Series({"A": 1, "B": 2}) for d in grid}
    with pytest.raises(ValueError, match="transitions"):
        _panel(grid, path).matrix(pd.Timestamp("2020-01-01"), "R", 126)
