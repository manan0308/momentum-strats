"""The skip-aware ranker must nest the published one exactly at skip=0.

If this ever fails, every row in `results/reports/LEAP_CAGRFIRST_REPORT.md` that
compares a skipped grid against the published momentum family is comparing two
different strategies and the comparison is void.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKTEST))
sys.path.insert(0, str(BACKTEST / "studies"))

from builtin_strategies import momentum_rank_fn  # noqa: E402
from engine import MarketView, OhlcvStore  # noqa: E402
from leap_cagrfirst.run_leap import skip_momentum_scheduled_weight_fn  # noqa: E402
from leap_cagrfirst.skipmom import SkipMomentumParams, skip_momentum_rank_fn  # noqa: E402
from wf_family import ScheduledParams  # noqa: E402


def _synthetic_store(n_symbols: int = 12, n_sessions: int = 500) -> OhlcvStore:
    """Deterministic random walks on one calendar; enough history for 252+21."""
    rng = np.random.default_rng(20260729)
    sessions = pd.bdate_range("2020-01-01", periods=n_sessions)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(n_symbols):
        steps = rng.normal(0.0005, 0.02, size=n_sessions)
        close = 100.0 * np.exp(np.cumsum(steps))
        frames[f"SYM{i:02d}"] = pd.DataFrame(
            {
                "open": close,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": np.full(n_sessions, 1_000_000.0),
            },
            index=sessions,
        )
    return OhlcvStore(frames, normalize=False)


@pytest.mark.parametrize("lookback", [63, 126, 252])
def test_skip_zero_reproduces_published_ranker(lookback: int) -> None:
    store = _synthetic_store()
    calendar = store.calendar()
    view = MarketView(store, calendar[-1], tuple(store.symbols), calendar=calendar)

    published = momentum_rank_fn(lookback)(view)
    skipped = skip_momentum_rank_fn(lookback, skip_recent=0)(view)

    assert not published.empty, "test panel produced no positive-return names"
    pd.testing.assert_series_equal(published.sort_index(), skipped.sort_index())


def test_skip_shifts_the_window_by_exactly_skip_sessions() -> None:
    """skip=21 must read the same return the 12-1 definition names."""
    store = _synthetic_store()
    calendar = store.calendar()
    view = MarketView(store, calendar[-1], tuple(store.symbols), calendar=calendar)

    scores = skip_momentum_rank_fn(252, skip_recent=21)(view)
    close = store.panel("close").loc[:calendar[-1]]
    expected = (close.shift(21) / close.shift(21 + 252) - 1.0).iloc[-1]

    for symbol, value in scores.items():
        assert value == pytest.approx(float(expected[symbol]))


def test_skip_drops_names_with_insufficient_history() -> None:
    store = _synthetic_store(n_sessions=260)
    calendar = store.calendar()
    view = MarketView(store, calendar[-1], tuple(store.symbols), calendar=calendar)
    # 252 + 21 needs 274 bars; 260 is short, so the ranker must decline rather
    # than silently wrap around to the start of the panel.
    assert skip_momentum_rank_fn(252, skip_recent=21)(view).empty
    assert not skip_momentum_rank_fn(126, skip_recent=21)(view).empty


def test_leap_schedule_switches_locked_rule_at_fold_boundary_without_restart() -> None:
    """The LEAP OOS callback dispatches the new fold inside one engine path."""
    store = _synthetic_store(n_symbols=5, n_sessions=40)
    calendar = store.calendar()
    boundary = calendar[-1]
    schedule = [
        ScheduledParams(
            SkipMomentumParams(lookback=5, skip_recent=0, top_n=1),
            calendar[-10],
            calendar[-2],
        ),
        ScheduledParams(
            SkipMomentumParams(lookback=5, skip_recent=2, top_n=3),
            boundary,
            boundary,
        ),
    ]
    callback = skip_momentum_scheduled_weight_fn(schedule)
    view = MarketView(
        store,
        boundary,
        tuple(store.symbols),
        calendar=calendar,
        current_weights=pd.Series({"SYM00": 1.0}),
    )

    weights = callback(view)

    expected_rank = skip_momentum_rank_fn(5, 2)(view).sort_values(ascending=False)
    assert list(weights.index) == list(expected_rank.index[:3])
    assert len(weights) == min(3, len(expected_rank))
    assert float(weights.sum()) == pytest.approx(1.0)
