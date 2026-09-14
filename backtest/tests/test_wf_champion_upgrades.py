"""The two upgrades must be measurable against a control that is really the champion.

``results/reports/CHAMPION_UPGRADES_REPORT.md`` reads both studies as differences against
a baseline: Study 1 against ``exit_rank=8, equal``, Study 2 against pure equity.
Neither reading survives if those points are not what they claim to be.

  * ``exit_rank=8`` must reproduce ``wf_csmom_variants.mom_lowvol_weights`` at
    ``top_n=8, vol_split=median`` name for name. If it does not, "blind selection
    chose the no-buffer point in 8 of 10 folds" is a statement about some other
    book, and the -1.16 pp the search cost is measured against nothing.
  * the buffer must actually bind at a wider ``exit_rank`` -- otherwise the eight
    combos are eight spellings of one rule and the rejection is vacuous.
  * a pattern naming an ETF that does not yet trade must be *identical to
    gold-only*, because the report's answer to "does blind selection ever fund
    silver?" counts fold 6 as the single time it did. If the late-start hole
    leaked to cash instead, every pattern would carry a defensive discount
    through 2018 and 2020 and the fold table would be reporting silver choices
    that traded no silver.

The full-panel version of the first claim -- both books driven through the engine
over 2017-2020, max |NAV difference| = 0.000000 -- was run once against the real
PIT store and is recorded in the report. This suite is its synthetic-fixture
equivalent, fast enough to run on every commit.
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

from engine import MarketView, OhlcvStore  # noqa: E402
from wf_champion_upgrades import (  # noqa: E402
    DEFENSIVES,
    EQUITY_ONLY,
    GILT,
    GOLD,
    INVVOL_CAP_MULT,
    PATTERNS,
    SILVER,
    TOP_N,
    VOL_SPLIT,
    BlendParams,
    BufferParams,
    EquityBook,
    _weights_for,
    blend_combos,
    buffer_combos,
    defensive_weights,
    equity_weight_fn,
    screened_ranking,
)
from wf_csmom_variants import FeatureCache, MomLowVolParams, mom_lowvol_weights  # noqa: E402


def _synthetic_store(n_symbols: int = 40, n_sessions: int = 700) -> OhlcvStore:
    """Deterministic random walks on one calendar, long enough for the 12-1 score."""
    rng = np.random.default_rng(20260801)
    sessions = pd.bdate_range("2019-01-01", periods=n_sessions)
    frames: dict[str, pd.DataFrame] = {}
    for i in range(n_symbols):
        # A spread of drifts and of volatilities, so both the momentum ranking
        # and the volatility screen have something real to separate.
        drift = 0.0002 + 0.0008 * (i / n_symbols)
        sigma = 0.010 + 0.016 * ((i * 7) % n_symbols) / n_symbols
        close = 100.0 * np.exp(np.cumsum(rng.normal(drift, sigma, size=n_sessions)))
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


def _rebalances(store: OhlcvStore, n: int = 12) -> list[pd.Timestamp]:
    sessions = store.calendar()
    return [sessions[i] for i in range(len(sessions) - 1 - 21 * n, len(sessions) - 1, 21)]


def _views(store: OhlcvStore, dates: list[pd.Timestamp]) -> list[MarketView]:
    calendar = store.calendar()
    eligible = tuple(store.symbols)
    panel_cache: dict[str, pd.DataFrame] = {}
    return [
        MarketView(store, date, eligible, calendar=calendar, panel_cache=panel_cache)
        for date in dates
    ]


def _walk_books(store: OhlcvStore, dates: list[pd.Timestamp], picker) -> list[list[str]]:
    calendar = store.calendar()
    eligible = tuple(store.symbols)
    panel_cache: dict[str, pd.DataFrame] = {}
    current = pd.Series(dtype=float)
    books: list[list[str]] = []
    for date in dates:
        view = MarketView(
            store,
            date,
            eligible,
            calendar=calendar,
            panel_cache=panel_cache,
            current_weights=current,
        )
        current, picks = picker(view)
        books.append(picks)
    return books


# --------------------------------------------------------------------------- #
# the control really is the published book
# --------------------------------------------------------------------------- #
def test_no_buffer_control_is_the_published_mom_lowvol_book() -> None:
    """``exit_rank=8, equal`` picks what ``mom_lowvol_weights`` picks, every date."""
    store = _synthetic_store()
    views = _views(store, _rebalances(store))
    cache = FeatureCache()
    picker = equity_weight_fn(EquityBook(exit_rank=TOP_N, weighting="equal"), cache)
    params = MomLowVolParams(top_n=TOP_N, vol_split=VOL_SPLIT)

    compared = 0
    for view in views:
        control = picker(view)[0]
        published = mom_lowvol_weights(cache.features(view), params)
        assert set(control.index) == set(published.index), (
            f"{view.as_of.date()}: the no-buffer control is not the published book"
        )
        pd.testing.assert_series_equal(
            control.sort_index(), published.sort_index(), check_names=False
        )
        compared += 1
    assert compared, "the fixture produced no rebalance dates"
    assert any(len(picker(v)[1]) for v in views), "the fixture produced no holdings at all"


def test_the_screen_keeps_only_the_calm_half() -> None:
    """``screened_ranking`` is a median volatility gate, ordered by momentum."""
    store = _synthetic_store()
    cache = FeatureCache()
    checked = 0
    for view in _views(store, _rebalances(store)):
        features = cache.features(view)
        ranked = screened_ranking(features)
        if ranked.empty:
            continue
        both = pd.concat([features.mom, features.vol], axis=1).dropna()
        assert ranked["vol"].max() <= float(both.iloc[:, 1].quantile(0.5)) + 1e-12
        assert len(ranked) <= (len(both) + 1) // 2 + 1
        assert ranked["mom"].is_monotonic_decreasing
        checked += 1
    assert checked, "no date produced a ranking"


# --------------------------------------------------------------------------- #
# the buffer binds, and never overrides the screen
# --------------------------------------------------------------------------- #
def test_a_wider_buffer_changes_the_book() -> None:
    """Otherwise the eight combos are one rule and rejecting them means nothing."""
    store = _synthetic_store()
    dates = _rebalances(store, n=20)
    control = equity_weight_fn(EquityBook(exit_rank=TOP_N, weighting="equal"), FeatureCache())
    buffered = equity_weight_fn(EquityBook(exit_rank=24, weighting="equal"), FeatureCache())

    control_books = [tuple(sorted(book)) for book in _walk_books(store, dates, control)]
    buffered_books = [tuple(sorted(book)) for book in _walk_books(store, dates, buffered)]
    assert control_books != buffered_books, "exit_rank=24 held the same names as no buffer"


def test_the_buffer_keeps_a_slipping_name_until_it_leaves_the_cutoff() -> None:
    """A held name inside ``exit_rank`` survives; one outside it is sold."""
    store = _synthetic_store()
    dates = _rebalances(store, n=20)
    cache = FeatureCache()
    picker = equity_weight_fn(EquityBook(exit_rank=16, weighting="equal"), cache)

    held: list[str] = []
    observed_a_kept_slipper = False
    calendar = store.calendar()
    eligible = tuple(store.symbols)
    panel_cache: dict[str, pd.DataFrame] = {}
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
        ranked = screened_ranking(cache.features(view))
        current, picks = picker(view)
        if not ranked.empty:
            position = {name: i for i, name in enumerate(ranked.index)}
            for name in picks:
                assert position.get(name, 10**9) < 16, (
                    f"{name} was held at rank {position.get(name)} beyond exit_rank=16"
                )
            for name in held:
                rank = position.get(name)
                if rank is not None and TOP_N <= rank < 16:
                    # Inside the buffer but outside the book: it may only be
                    # dropped because the book filled up with better survivors.
                    observed_a_kept_slipper |= name in picks
                if rank is None or rank >= 16:
                    assert name not in picks, f"{name} survived past the cutoff"
        held = picks
    assert observed_a_kept_slipper, "the fixture never exercised the keep rule"


def test_a_name_that_leaves_the_screen_is_sold_however_wide_the_buffer() -> None:
    """The screen is a gate; the buffer widens the sell rule only inside it."""
    store = _synthetic_store()
    views = _views(store, _rebalances(store, n=20))
    cache = FeatureCache()
    picker = equity_weight_fn(EquityBook(exit_rank=999, weighting="equal"), cache)
    for view in views:
        ranked = screened_ranking(cache.features(view))
        picks = picker(view)[1]
        assert set(picks) <= set(ranked.index), "a book held a name outside the screen"


# --------------------------------------------------------------------------- #
# weighting conventions
# --------------------------------------------------------------------------- #
def test_a_full_book_is_fully_invested_under_both_weightings() -> None:
    picks = [f"S{i}" for i in range(TOP_N)]
    vols = pd.Series(np.linspace(0.01, 0.05, TOP_N), index=picks)
    for weighting in ("equal", "invvol"):
        weights = _weights_for(picks, vols, weighting)
        assert weights.sum() == pytest.approx(1.0), weighting


def test_a_short_book_leaves_the_balance_in_cash() -> None:
    """Both schemes divide by the frozen width, never by the names found."""
    picks = [f"S{i}" for i in range(5)]
    vols = pd.Series(np.linspace(0.01, 0.05, 5), index=picks)
    for weighting in ("equal", "invvol"):
        weights = _weights_for(picks, vols, weighting)
        assert weights.sum() == pytest.approx(5.0 / TOP_N), weighting


def test_inverse_vol_tilts_toward_calm_names_but_respects_the_cap() -> None:
    picks = [f"S{i}" for i in range(TOP_N)]
    vols = pd.Series([0.001] + [0.04] * (TOP_N - 1), index=picks)
    weights = _weights_for(picks, vols, "invvol")
    assert weights["S0"] == weights.max(), "the calmest name is not the largest holding"
    assert weights["S0"] <= INVVOL_CAP_MULT / TOP_N + 1e-12, "the cap did not bind"
    assert weights.sum() == pytest.approx(1.0)


def test_a_pick_with_no_usable_volatility_keeps_a_position() -> None:
    """It takes the book's median rather than vanishing and shrinking exposure."""
    picks = [f"S{i}" for i in range(TOP_N)]
    vols = pd.Series([np.nan, 0.0] + [0.02] * (TOP_N - 2), index=picks)
    weights = _weights_for(picks, vols, "invvol")
    assert set(weights.index) == set(picks)
    assert weights.sum() == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# the late-start rule
# --------------------------------------------------------------------------- #
LIVE_FROM = {
    GOLD: pd.Timestamp("2013-01-28"),
    SILVER: pd.Timestamp("2022-03-07"),
    GILT: pd.Timestamp("2019-11-28"),
}


@pytest.mark.parametrize("pattern", sorted(PATTERNS))
def test_every_pattern_is_gold_only_before_its_assets_exist(pattern: str) -> None:
    params = BlendParams(equity_w=0.6, pattern=pattern)
    early = defensive_weights(params, pd.Timestamp("2018-06-01"), LIVE_FROM)
    assert early[GOLD] == pytest.approx(0.4), pattern
    assert early[SILVER] == 0.0 and early[GILT] == 0.0, pattern


def test_the_hole_is_never_left_in_cash() -> None:
    """A defensive discount in 2018 and 2020 would flatter every pattern."""
    for pattern in PATTERNS:
        for as_of in ("2018-06-01", "2020-06-01", "2021-06-01", "2023-06-01"):
            weights = defensive_weights(
                BlendParams(equity_w=0.6, pattern=pattern), pd.Timestamp(as_of), LIVE_FROM
            )
            assert sum(weights.values()) == pytest.approx(0.4), (pattern, as_of)


def test_a_pattern_diverges_from_gold_once_its_asset_trades() -> None:
    params = BlendParams(equity_w=0.6, pattern="thirds")
    late = defensive_weights(params, pd.Timestamp("2023-06-01"), LIVE_FROM)
    assert late[SILVER] == pytest.approx(0.4 / 3.0)
    assert late[GILT] == pytest.approx(0.4 / 3.0)
    assert late[GOLD] == pytest.approx(0.4 / 3.0)

    # Gilt is live from 2019 but silver is not: silver's third goes to gold.
    middle = defensive_weights(params, pd.Timestamp("2021-06-01"), LIVE_FROM)
    assert middle[GILT] == pytest.approx(0.4 / 3.0)
    assert middle[SILVER] == 0.0
    assert middle[GOLD] == pytest.approx(0.8 / 3.0)


def test_the_equity_only_control_holds_no_defensives() -> None:
    weights = defensive_weights(
        BlendParams(equity_w=1.0, pattern=EQUITY_ONLY), pd.Timestamp("2023-06-01"), LIVE_FROM
    )
    assert set(weights) == set(DEFENSIVES)
    assert sum(weights.values()) == 0.0


# --------------------------------------------------------------------------- #
# grid guards
# --------------------------------------------------------------------------- #
def test_the_default_buffer_grid_contains_its_own_control() -> None:
    combos = buffer_combos(f"exit_rank={TOP_N},12,16,24;weighting=equal,invvol")
    assert len(combos) == 8
    assert BufferParams(exit_rank=TOP_N, weighting="equal") in combos


def test_the_default_blend_grid_contains_the_pure_equity_control() -> None:
    combos = blend_combos("equity_w=0.5,0.6,0.7;pattern=" + ",".join(PATTERNS))
    assert len(combos) == 19, "18 blends plus the equity control"
    assert sum(1 for c in combos if c.pattern == EQUITY_ONLY) == 1


def test_a_buffer_narrower_than_the_book_is_refused() -> None:
    with pytest.raises(ValueError, match="exit_rank"):
        EquityBook(exit_rank=TOP_N - 1, weighting="equal")


def test_a_hand_written_equity_control_is_refused() -> None:
    """It is added automatically; a second one would double-count the control."""
    with pytest.raises(ValueError, match="added automatically"):
        blend_combos("equity_w=0.6,1.0;pattern=gold")


# --------------------------------------------------------------------------- #
# the tie-breaks, which decide what the fold table reports
# --------------------------------------------------------------------------- #
def test_gold_wins_a_tie_against_every_pattern_that_is_still_holding_gold() -> None:
    """Before 2022 several patterns have identical train curves; gold must be named.

    ``run_blend_study`` breaks ties on ``equity_w * 100 + gold_share``. Without
    the second term the fold table would report a silver or a gilt choice in a
    window where the book traded neither, and the report's count of how often
    blind selection funded them would be wrong.
    """
    gold = BlendParams(equity_w=0.6, pattern="gold")
    for pattern in PATTERNS:
        if pattern == "gold":
            continue
        rival = BlendParams(equity_w=0.6, pattern=pattern)
        assert gold.gold_share > rival.gold_share, pattern


def test_the_equity_control_wins_a_tie_against_every_blend() -> None:
    """The defensive sleeve has to earn its place, not inherit it from a tie."""
    control = BlendParams(equity_w=1.0, pattern=EQUITY_ONLY)
    score = lambda c: c.equity_w * 100.0 + c.gold_share  # noqa: E731 -- run_blend_study's
    for equity_w in (0.5, 0.6, 0.7):
        for pattern in PATTERNS:
            assert score(control) > score(BlendParams(equity_w=equity_w, pattern=pattern))


def test_the_narrow_book_and_equal_weight_win_a_buffer_tie() -> None:
    """Both upgrades must beat the incumbent outright, not merely match it."""
    score = lambda c: -float(c.exit_rank) - (0.5 if c.weighting == "invvol" else 0.0)  # noqa: E731
    control = BufferParams(exit_rank=TOP_N, weighting="equal")
    for combo in buffer_combos(f"exit_rank={TOP_N},12,16,24;weighting=equal,invvol"):
        if combo != control:
            assert score(control) > score(combo), combo.label
