"""The control points must really be controls.

Every verdict in ``results/reports/MLIVE_VARIANTS_REPORT.md`` rests on one claim: each
rule's grid contains a point at which the embellishment is switched off and the
book collapses to plain Conviction 7/3. If that is not true, then "the
walk-forward chose the control in 10 of 10 folds" means nothing, and the paired
fold differences are comparing two embellishments rather than an embellishment
against its absence.

The report also states, as evidence, that ``breadth_adaptive``'s stitched curve
is bit-identical to the standalone plain-control run. Those two runs were driven
through *different* rules, so that identity is only meaningful if the three
formulations of the plain rule agree name-for-name. That is what this asserts.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

BACKTEST = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKTEST))
sys.path.insert(0, str(BACKTEST / "studies"))

from engine import MarketView, OhlcvStore  # noqa: E402
from wf_mlive_variants import (  # noqa: E402
    AntiChaseParams,
    BreadthParams,
    CoreSatelliteParams,
    SectionCache,
    WinnerTrailParams,
    anti_chase_weight_fn,
    breadth_adaptive_weight_fn,
    core_satellite_weight_fn,
    winner_trail_weight_fn,
)

BOOK = 10
ROTATE = 3


def _synthetic_store(n_symbols: int = 40, n_sessions: int = 700) -> OhlcvStore:
    """Deterministic random walks on one calendar, long enough for the EMA200."""
    rng = np.random.default_rng(20260729)
    sessions = pd.bdate_range("2019-01-01", periods=n_sessions)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(n_symbols):
        drift = 0.0002 + 0.0006 * (i / n_symbols)  # a real cross-section to rank
        close = 100.0 * np.exp(np.cumsum(rng.normal(drift, 0.018, size=n_sessions)))
        frames[f"SYM{i:02d}"] = pd.DataFrame(
            {
                "open": close,
                "high": close * 1.012,
                "low": close * 0.988,
                "close": close,
                "volume": rng.uniform(5e5, 2e6, size=n_sessions),
            },
            index=sessions,
        )
    return OhlcvStore(frames)


def _books(weight_fn, store: OhlcvStore, dates: list[pd.Timestamp]) -> list[list[str]]:
    """Walk one weight_fn across the dates, collecting the book it holds."""
    calendar = store.calendar()
    eligible = tuple(store.symbols)
    panel_cache: dict[str, pd.DataFrame] = {}
    out: list[list[str]] = []
    current = pd.Series(dtype=float)
    for date in dates:
        view = MarketView(
            store,
            date,
            eligible,
            calendar=calendar,
            panel_cache=panel_cache,
            current_weights=current,
        )
        current = weight_fn(view)
        out.append(list(current.index))
    return out


def test_keep_rule_reads_the_engine_book_when_params_switch() -> None:
    """A dynamic OOS callback must retain actual holdings across a fold edge."""
    store = _synthetic_store()
    dates = _rebalances(store, n=2)
    cache = SectionCache()
    first = BreadthParams(breadth=0.0, ret63_guard=False, rotate_n=0, book=BOOK)
    second = BreadthParams(breadth=0.0, ret63_guard=False, rotate_n=1, book=BOOK)

    def params(view: MarketView) -> BreadthParams:
        return first if view.as_of == dates[0] else second

    books = _books(breadth_adaptive_weight_fn(params, cache), store, dates)
    assert len(set(books[0]).intersection(books[1])) >= BOOK - 1


def _rebalances(store: OhlcvStore, n: int = 12) -> list[pd.Timestamp]:
    sessions = store.calendar()
    return [sessions[i] for i in range(len(sessions) - 1 - 21 * n, len(sessions) - 1, 21)]


def test_the_three_plain_rule_formulations_agree() -> None:
    """cap=0, core_slots=book and breadth=0 are all the same keep-winners book."""
    store = _synthetic_store()
    dates = _rebalances(store)
    cache = SectionCache()

    trail = _books(
        winner_trail_weight_fn(
            WinnerTrailParams(gain_pct=0.0, cap=0, keep_rank=999,
                              max_keep=BOOK - ROTATE, book=BOOK),
            cache,
        ),
        store, dates,
    )
    breadth = _books(
        breadth_adaptive_weight_fn(
            BreadthParams(breadth=0.0, ret63_guard=False, rotate_n=ROTATE, book=BOOK),
            cache,
        ),
        store, dates,
    )
    core = _books(
        core_satellite_weight_fn(
            CoreSatelliteParams(core_slots=BOOK, rotate_core=ROTATE, book=BOOK), cache
        ),
        store, dates,
    )

    assert any(book for book in trail), "the fixture produced no holdings at all"
    assert trail == breadth, "winner_trail cap=0 is not the same book as breadth=0"
    assert trail == core, "core_slots=book is not the same book as cap=0"


def test_breadth_switch_fires_when_the_threshold_is_high() -> None:
    """A threshold above every observed breadth reading must change the book.

    Without this, ``test_the_three_plain_rule_formulations_agree`` would also
    pass on a breadth rule whose switch is simply dead code.
    """
    store = _synthetic_store()
    dates = _rebalances(store)
    cache = SectionCache()
    off = _books(
        breadth_adaptive_weight_fn(
            BreadthParams(breadth=0.0, ret63_guard=False, rotate_n=ROTATE, book=BOOK), cache
        ),
        store, dates,
    )
    always_on = _books(
        breadth_adaptive_weight_fn(
            BreadthParams(breadth=101.0, ret63_guard=False, rotate_n=ROTATE, book=BOOK), cache
        ),
        store, dates,
    )
    assert off != always_on, "the breadth switch never changes the book"


def test_anti_chase_off_switch_takes_the_plain_top_n() -> None:
    """vol_cap=100 with max_ext=999 must screen nothing out."""
    store = _synthetic_store()
    dates = _rebalances(store)
    cache = SectionCache()
    unscreened = _books(
        anti_chase_weight_fn(AntiChaseParams(vol_cap=100, max_ext=999.0, book=BOOK), cache),
        store, dates,
    )
    calendar = store.calendar()
    eligible = tuple(store.symbols)
    panel_cache: dict[str, pd.DataFrame] = {}
    for date, book in zip(dates, unscreened):
        view = MarketView(store, date, eligible, calendar=calendar, panel_cache=panel_cache)
        expected = cache.section(view).anti_chase.index.tolist()[:BOOK]
        assert book == expected, f"{date.date()}: off switch still screened names out"

    screened = _books(
        anti_chase_weight_fn(AntiChaseParams(vol_cap=70, max_ext=10.0, book=BOOK), cache),
        store, dates,
    )
    assert screened != unscreened, "the anti-chase screens never bind"


def test_winner_trail_cap_changes_the_book() -> None:
    """A zero gain threshold with cap=2 must keep names the plain rule drops."""
    store = _synthetic_store()
    dates = _rebalances(store)
    cache = SectionCache()
    plain = _books(
        winner_trail_weight_fn(
            WinnerTrailParams(gain_pct=0.0, cap=0, keep_rank=10,
                              max_keep=BOOK - ROTATE, book=BOOK),
            cache,
        ),
        store, dates,
    )
    trailed = _books(
        winner_trail_weight_fn(
            WinnerTrailParams(gain_pct=0.0, cap=2, keep_rank=10,
                              max_keep=BOOK - ROTATE, book=BOOK),
            cache,
        ),
        store, dates,
    )
    assert plain != trailed, "the winner trail never grants an exemption"
