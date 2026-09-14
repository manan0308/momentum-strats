#!/usr/bin/env python3
"""Tests for the strategies ported onto this engine in ``ported_strategies.py``.

Runnable either way::

    python3 tests/test_ported.py
    pytest tests/test_ported.py

Everything here is synthetic and deterministic. The two ports carry rules that
are easy to break silently — a trend gate that stops gating, an incumbency rule
that stops holding, a nine-point score that drifts by a point, a cash overlay
that picks the wrong tier — so each rule is pinned against a hand-built series
whose expected answer is worked out in the docstring, not recomputed from the
implementation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_BACKTEST_DIR = Path(__file__).resolve().parent.parent
if str(_BACKTEST_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKTEST_DIR))

import ported_strategies  # noqa: E402
from data_api import OhlcvStore  # noqa: E402
from engine import MarketView  # noqa: E402
from ported_strategies import (  # noqa: E402
    _bull_score,
    _cash_fraction,
    _rotate3_score,
    hitpicks_v6_weight_fn,
    rotate3_weight_fn,
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _dates(n: int, start: str = "2020-01-01") -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.bdate_range(start, periods=n), name="date")


def _store(closes: dict[str, np.ndarray], start: str = "2020-01-01") -> OhlcvStore:
    """Build a store from close paths. Bars are tight so wicks stay uniform."""
    frames = {}
    for symbol, path in closes.items():
        idx = _dates(len(path), start)
        frames[symbol] = pd.DataFrame(
            {
                "open": path,
                "high": path * 1.005,
                "low": path * 0.995,
                "close": path,
                "volume": np.full(len(path), 1_000_000.0),
            },
            index=idx,
        )
    return OhlcvStore(frames)


def _view(store: OhlcvStore, as_of: pd.Timestamp | None = None) -> MarketView:
    calendar = store.panel("close").index
    return MarketView(store, as_of or calendar[-1], eligible=store.symbols, calendar=calendar)


def _ema_last(path: np.ndarray, span: int) -> float:
    return float(pd.Series(path).ewm(span=span, adjust=False).mean().iloc[-1])


def _ramp(start: float, stop: float, n: int) -> np.ndarray:
    return np.linspace(start, stop, n)


# --------------------------------------------------------------------------- #
# (a) rotate3 trend gate
# --------------------------------------------------------------------------- #
def _gate_universe() -> dict[str, np.ndarray]:
    """Twelve clean uptrends plus four names that each fail one gate leg.

    ``LOWEMA``  — 130 bars on a 300 plateau, a collapse to 150, then a slow
        drift to 152. The plateau still sits inside the 200-span EMA's memory,
        so EMA200 finishes above the last close, while the post-collapse drift
        keeps the 126-day return positive and the 52w high is only 152.
        Isolates ``close > EMA200``.
    ``NEGRET``  — flat at 100, a run to 200 by bar 260, then a fade to 185. The
        fade leaves the last close above a lagging EMA200 and well inside 70%
        of the 200 high, but 126 days back it was ~198, so the return is
        negative. Isolates ``126d return >= 0``.
    ``NEARLOW`` — a run to 300, a crash to 120, then a recovery to 200. The
        recovery clears a lagging EMA200 and the 126-day return is +52%, but
        200 is under 70% of the 300 high still inside the 52-week window.
        Isolates ``close >= 70% of the 52w high``.
    ``DOWNTREND`` — a straight 200 to 100 slide, which fails all three legs.
    """
    universe = {
        f"UP{i:02d}": _ramp(100.0, 180.0 + 4.0 * i, 400) for i in range(12)
    }
    universe["LOWEMA"] = np.concatenate([np.full(130, 300.0), _ramp(150.0, 152.0, 270)])
    universe["NEGRET"] = np.concatenate(
        [np.full(151, 100.0), _ramp(100.0, 200.0, 110), _ramp(200.0, 185.0, 139)]
    )
    universe["NEARLOW"] = np.concatenate(
        [_ramp(100.0, 300.0, 171), _ramp(300.0, 120.0, 80), _ramp(120.0, 200.0, 149)]
    )
    universe["DOWNTREND"] = _ramp(200.0, 100.0, 400)
    return universe


def test_rotate3_gate_excludes_broken_trends() -> None:
    """A name below EMA200, with a negative 126d return, or far off its 52w
    high, never scores and never reaches the book.

    The preconditions are asserted first so that a construction that stops
    isolating one gate leg fails loudly instead of passing for the wrong reason.
    """
    universe = _gate_universe()
    store = _store(universe)
    view = _view(store)

    # LOWEMA fails only the EMA leg.
    path = universe["LOWEMA"]
    assert path[-1] < _ema_last(path, 200), "LOWEMA should sit below EMA200"
    assert path[-1] / path[-127] - 1.0 >= 0.0, "LOWEMA's 126d return should be positive"
    assert path[-1] >= 0.70 * path[-252:].max(), "LOWEMA should clear the 52w-high leg"

    # NEGRET fails only the 126d-return leg.
    path = universe["NEGRET"]
    assert path[-1] > _ema_last(path, 200), "NEGRET should sit above EMA200"
    assert path[-1] / path[-127] - 1.0 < 0.0, "NEGRET's 126d return should be negative"
    assert path[-1] >= 0.70 * path[-252:].max(), "NEGRET should clear the 52w-high leg"

    # NEARLOW fails only the 52w-high leg.
    path = universe["NEARLOW"]
    assert path[-1] > _ema_last(path, 200), "NEARLOW should sit above EMA200"
    assert path[-1] / path[-127] - 1.0 >= 0.0, "NEARLOW's 126d return should be positive"
    assert path[-1] < 0.70 * path[-252:].max(), "NEARLOW should sit under 70% of its 52w high"

    broken_names = ["LOWEMA", "NEGRET", "NEARLOW", "DOWNTREND"]
    ranked = _rotate3_score(view)
    for broken in broken_names:
        assert broken not in ranked.index, f"{broken} passed a gate it should have failed"
    assert set(ranked.index) == {f"UP{i:02d}" for i in range(12)}

    # and the same names never reach the book on any rebalance date.
    weight_fn = rotate3_weight_fn()
    calendar = store.panel("close").index
    for as_of in (calendar[300], calendar[350], calendar[-1]):
        weights = weight_fn(_view(store, as_of))
        assert not weights.index.intersection(broken_names).size
        assert np.isclose(weights.sum(), 1.0)


# --------------------------------------------------------------------------- #
# (b) rotate3 incumbency
# --------------------------------------------------------------------------- #
class _FakeRanking:
    """Feeds ``rotate3_weight_fn`` a ranking chosen by the test."""

    def __init__(self) -> None:
        self.order: list[str] = []

    def __call__(self, view: MarketView) -> pd.Series:
        n = len(self.order)
        return pd.Series(np.arange(n, 0, -1, dtype=float), index=self.order)


def _with_fake_ranking(fake: _FakeRanking):
    ported_strategies._rotate3_score = fake  # noqa: SLF001 - test seam
    return fake


def test_rotate3_incumbency_keeps_top25_and_drops_below() -> None:
    """A holding still ranked 20th survives the rebalance; ranked 26th does not.

    ``keep_rank`` is 25, so position 20 is inside the retention band and 26 is
    outside it. Both runs start from a one-name ranking so the incumbent list is
    exactly ``ALPHA`` and the retention decision is unambiguous.
    """
    real_score = ported_strategies._rotate3_score
    fake = _with_fake_ranking(_FakeRanking())
    try:
        others = [f"S{i:02d}" for i in range(29)]

        # kept: ALPHA sits at position 20 of 30.
        weight_fn = rotate3_weight_fn()
        fake.order = ["ALPHA"]
        assert list(weight_fn(None).index) == ["ALPHA"]
        fake.order = others[:19] + ["ALPHA"] + others[19:]
        held = list(weight_fn(None).index)
        assert "ALPHA" in held, "an incumbent ranked 20th must be retained"
        assert len(held) == 10
        assert held == ["ALPHA"] + others[:9], "keepers lead, then the book refills by rank"

        # dropped: ALPHA sits at position 26 of 30.
        weight_fn = rotate3_weight_fn()
        fake.order = ["ALPHA"]
        assert list(weight_fn(None).index) == ["ALPHA"]
        fake.order = others[:25] + ["ALPHA"] + others[25:]
        held = list(weight_fn(None).index)
        assert "ALPHA" not in held, "an incumbent ranked 26th must be dropped"
        assert held == others[:10]
    finally:
        ported_strategies._rotate3_score = real_score


def test_rotate3_keeps_at_most_seven_incumbents() -> None:
    """Ten holdings all inside the top 25 still surrender three slots.

    ``max_keep`` is 7. On the second pass the incumbents occupy ranks 11-20 and
    ten fresh names occupy ranks 1-10, so the seven best incumbents are kept and
    the book refills with the three top-ranked newcomers.
    """
    real_score = ported_strategies._rotate3_score
    fake = _with_fake_ranking(_FakeRanking())
    try:
        old = [f"OLD{i:02d}" for i in range(10)]
        new = [f"NEW{i:02d}" for i in range(10)]
        weight_fn = rotate3_weight_fn()
        fake.order = old
        assert set(weight_fn(None).index) == set(old)

        fake.order = new + old
        held = list(weight_fn(None).index)
        assert len(held) == 10
        assert len(set(held) & set(old)) == 7, "at most seven incumbents may be carried"
        assert held == old[:7] + new[:3]
        assert np.isclose(weight_fn(None).sum(), 1.0)
    finally:
        ported_strategies._rotate3_score = real_score


# --------------------------------------------------------------------------- #
# (c) hitpicks nine-point score
# --------------------------------------------------------------------------- #
def _paired_path(base: float, up: float, down: float, pairs: int = 10, flat: int = 280) -> np.ndarray:
    """``flat`` bars at ``base``, then ``pairs`` ``+up``/``-down`` pairs.

    The flat run leaves Wilder's average gain and loss both at zero, so the RSI
    at the last bar is driven only by the crafted pairs.
    """
    tail: list[float] = []
    value = base
    for _ in range(pairs):
        value += up
        tail.append(value)
        value -= down
        tail.append(value)
    return np.concatenate([np.full(flat, base), np.array(tail)])


def _strong_path(base: float = 90.0) -> np.ndarray:
    """280 flat bars at ``base``, then ten +3/-1 pairs. Ends at ``base + 20``.

    With base 90 the last close is 110 and, condition by condition:

    ==  ================================  ======================  =====
    #   condition                         value                   point
    ==  ================================  ================================
    1   close > SMA20                     110 > 101.5             1
    2   close > SMA50                     110 > 94.6              1
    3   close > SMA200                    110 > 91.15             1
    4   20d return > 0                    +22.2%                  1
    5   60d return > 5                    +22.2%                  1
    6   60d return > 15                   +22.2%                  1
    7   -25 <= dist to 52w high <= 0      110/111-1 = -0.83%      1
    8   dist off 52w low > 20             110/90-1 = +22.2%       1
    9   45 <= RSI14 <= 75                 73.58                   1
    ==  ================================  ======================  =====

    Total: 9. The RSI is Wilder's, seeded by 280 zero-change bars, so the ten
    +3/-1 pairs drive it alone; the test re-derives it with an explicit
    recursion rather than trusting the vectorised implementation.
    """
    return _paired_path(base, 3.0, 1.0)


def _wilder_rsi_by_hand(path: np.ndarray, period: int = 14) -> float:
    """Wilder RSI written as a plain recursion, as a cross-check on ``_rsi``."""
    avg_gain = avg_loss = 0.0
    for previous, current in zip(path[:-1], path[1:]):
        delta = current - previous
        avg_gain += (max(delta, 0.0) - avg_gain) / period
        avg_loss += (max(-delta, 0.0) - avg_loss) / period
    if avg_loss == 0.0:
        return float("nan")
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def test_hitpicks_bull_score_hand_computed() -> None:
    """The nine-point score on four crafted series: 9, 8, 1 and NaN.

    ``HOT`` is ``STRONG`` with a steeper tail (+5/-1 pairs). Every trend and
    structure condition still holds, but Wilder's RSI reaches 82.28, above the
    45-75 band, so it must score exactly one point less than ``STRONG``.

    ``MIDBAND`` runs 104.35 up to 200 and back down to 120, which puts it 40%
    under its 52w high and 15% above its 52w low. Both distances sit inside the
    band a loosened threshold would admit and outside the real one, so it must
    score zero.

    ``BOUNCE`` sits on 150 for 250 bars, slides to 100, then rebounds to 115.
    That leaves it above SMA20 (107.5) but below SMA50 (118) and SMA200 (142) —
    the only crafted series where the three moving-average conditions disagree.
    It scores 4: above SMA20, positive 20d return, 23.3% off its 52w high, and
    an RSI of 63.3.
    """
    strong = _strong_path()
    hot = _paired_path(90.0, 5.0, 1.0)
    flat = np.full(300, 100.0)
    bounce = np.concatenate([np.full(250, 150.0), _ramp(150.0, 100.0, 30), _ramp(100.0, 115.0, 20)])
    midband = np.concatenate(
        [np.full(48, 104.35), _ramp(104.35, 200.0, 103), _ramp(200.0, 120.0, 149)]
    )

    rsi_by_hand = _wilder_rsi_by_hand(strong)
    assert np.isclose(rsi_by_hand, 73.5849056603, rtol=1e-9), rsi_by_hand
    assert 45.0 <= rsi_by_hand <= 75.0, "the crafted RSI must land inside the band"

    hot_rsi_by_hand = _wilder_rsi_by_hand(hot)
    assert np.isclose(hot_rsi_by_hand, 82.2784810127, rtol=1e-9), hot_rsi_by_hand
    assert hot_rsi_by_hand > 75.0, "the overbought RSI must land outside the band"

    assert np.isclose(midband[-1] / midband[-252:].max() - 1.0, -0.40, atol=1e-3)
    assert np.isclose(midband[-1] / midband[-252:].min() - 1.0, 0.15, atol=1e-3)

    assert bounce[-1] > bounce[-20:].mean() and bounce[-1] < bounce[-50:].mean()

    closes = pd.DataFrame(
        {"STRONG": strong, "HOT": hot, "FLAT": flat, "MIDBAND": midband, "BOUNCE": bounce},
        index=_dates(300),
    )
    closes["SHORT"] = np.where(np.arange(300) < 100, np.nan, 100.0)

    score, sma20, rsi = _bull_score(closes)

    assert score["STRONG"] == 9, f"crafted 9-point series scored {score['STRONG']}"
    assert score["HOT"] == 8, f"overbought series scored {score['HOT']}, want 8"
    # FLAT sits exactly on every average, so only the distance-to-52w-high
    # condition (0% off the high) is satisfied.
    assert score["FLAT"] == 1, f"flat series scored {score['FLAT']}"
    assert score["MIDBAND"] == 0, f"mid-band series scored {score['MIDBAND']}, want 0"
    assert score["BOUNCE"] == 4, f"bounce series scored {score['BOUNCE']}, want 4"
    assert np.isnan(score["SHORT"]), "under 250 bars of history must score NaN"

    assert np.isclose(sma20["STRONG"], 101.5)
    assert np.isclose(rsi["STRONG"], rsi_by_hand)
    assert np.isclose(rsi["HOT"], hot_rsi_by_hand)
    assert np.isclose(sma20["FLAT"], 100.0)


# --------------------------------------------------------------------------- #
# (d) hitpicks cash overlay
# --------------------------------------------------------------------------- #
def _nifty(last: float, n: int = 200) -> pd.Series:
    """``n``-bar index at 100 with the final bar moved to ``last``."""
    path = np.full(n, 100.0)
    path[-1] = last
    return pd.Series(path, index=_dates(n))


def test_hitpicks_cash_tiers() -> None:
    """The four NIFTY-vs-SMA200 tiers, plus the short-history default.

    SMA200 includes the final bar, so with 199 bars at 100 the mean is
    ``(19900 + X) / 200``: X=110 is +9.9% (>5), X=102 is +2.0% (0..5), X=98 is
    -2.0% (-3..0) and X=90 is -10.0% (below -3). X=106 (+6.0%) and X=96 (-4.0%)
    straddle the +5 and -3 cuts closely enough to catch a moved boundary.
    """
    cases = [
        (110.0, 0.20),
        (106.0, 0.20),
        (102.0, 0.30),
        (98.0, 0.45),
        (96.0, 0.55),
        (90.0, 0.55),
    ]
    for last, expected in cases:
        series = _nifty(last)
        got = _cash_fraction(series, series.index[-1])
        assert np.isclose(got, expected), f"NIFTY last={last}: cash {got}, want {expected}"

    short = _nifty(110.0, n=100)
    assert np.isclose(_cash_fraction(short, short.index[-1]), 0.30), "under 200 bars defaults to 30% cash"

    # the as_of truncation is honoured: judged 199 bars in, the index is flat.
    full = _nifty(110.0)
    assert np.isclose(_cash_fraction(full, full.index[-2]), 0.30)


def test_hitpicks_weights_leave_the_cash_tier_uninvested() -> None:
    """End to end: twelve 9-point names, ten picked, weights sum to 1 - cash.

    Four flat 1-point names and two overbought 8-point names are seeded
    alongside them under ``A``- and ``B``-prefixed tickers. Picks inside a tier
    are taken alphabetically and tier 9 is exhausted before tier 8, so both a
    score gate that stopped excluding weak names and a tier order that stopped
    preferring 9s would pull those names to the front of the book.

    The universe and index loaders are swapped for synthetic ones so the tier is
    the only thing moving between the two runs.
    """
    real_sectors = ported_strategies._load_hitpicks_sectors
    real_nifty = ported_strategies._load_nifty_close
    names = [f"H{i:02d}" for i in range(12)]
    weak = [f"A{i:02d}" for i in range(4)]
    overbought = [f"B{i:02d}" for i in range(2)]
    try:
        ported_strategies._load_hitpicks_sectors = lambda: {
            **{name: ("ALPHA" if i < 6 else "BETA") for i, name in enumerate(names)},
            **{name: "GAMMA" for name in weak},
            **{name: "DELTA" for name in overbought},
        }
        paths = {name: _strong_path(90.0 + i) for i, name in enumerate(names)}
        paths.update({name: np.full(300, 100.0) for name in weak})
        paths.update({name: _paired_path(90.0 + i, 5.0, 1.0) for i, name in enumerate(overbought)})
        store = _store(paths)
        as_of = store.panel("close").index[-1]

        for last, cash in ((110.0, 0.20), (90.0, 0.55)):
            index = _nifty(last)
            index.index = store.panel("close").index[-len(index):]
            ported_strategies._load_nifty_close = lambda index=index: index

            weights = hitpicks_v6_weight_fn()(_view(store, as_of))
            assert len(weights) == 10, f"expected the ten-name tier, got {len(weights)}"
            assert not weights.index.intersection(weak).size, "a sub-7 name was picked"
            assert not weights.index.intersection(overbought).size, "tier 8 jumped tier 9"
            assert list(weights.index) == names[:10], "tier 9 is taken alphabetically"
            assert np.isclose(weights.sum(), 1.0 - cash), (
                f"NIFTY last={last}: invested {weights.sum():.4f}, want {1.0 - cash:.4f}"
            )
            assert np.allclose(weights.to_numpy(), (1.0 - cash) / 10.0), "picks are equal weight"
    finally:
        ported_strategies._load_hitpicks_sectors = real_sectors
        ported_strategies._load_nifty_close = real_nifty


def test_hitpicks_weekly_stop_drops_a_broken_holding() -> None:
    """Inside a month the picks are frozen, but a breakdown still exits.

    Both calls land in the same calendar month, so the second one takes the
    weekly branch rather than re-picking. ``H00`` collapses after the pick date
    until it closes at 62.7 against an SMA20 of 92.6 with an RSI of 13.3 —
    both legs of ``close < SMA20 and RSI < 45`` — while the other nine holdings
    keep making highs. Nine names should survive, still equally weighted and
    still leaving the cash tier uninvested.
    """
    real_sectors = ported_strategies._load_hitpicks_sectors
    real_nifty = ported_strategies._load_nifty_close
    names = [f"H{i:02d}" for i in range(12)]
    bars = 320
    calendar = _dates(bars)
    last_month = calendar[-1].strftime("%Y-%m")
    in_month = [i for i, day in enumerate(calendar) if day.strftime("%Y-%m") == last_month]
    assert len(in_month) >= 10, "need a final month long enough to hold two calls"
    pick_bar, stop_bar = in_month[0], in_month[-1]

    try:
        ported_strategies._load_hitpicks_sectors = lambda: {
            name: ("ALPHA" if i < 6 else "BETA") for i, name in enumerate(names)
        }
        paths = {
            name: _paired_path(90.0 + i, 3.0, 1.0, pairs=20)
            for i, name in enumerate(names)
        }
        broken = paths["H00"].copy()
        broken[pick_bar + 1:] = _ramp(
            broken[pick_bar] - 2.0, broken[pick_bar] * 0.55, bars - pick_bar - 1
        )
        paths["H00"] = broken
        store = _store(paths)
        index = pd.Series(np.full(bars, 100.0), index=calendar)
        index.iloc[-1] = 110.0  # +9.9% over its own SMA200 -> the 20% cash tier
        ported_strategies._load_nifty_close = lambda: index

        weight_fn = hitpicks_v6_weight_fn()
        picked = weight_fn(_view(store, calendar[pick_bar]))
        assert list(picked.index) == names[:10], "the monthly pick should take H00..H09"

        after_stop = weight_fn(_view(store, calendar[stop_bar]))
        assert "H00" not in after_stop.index, "a holding under SMA20 with RSI<45 must exit"
        assert list(after_stop.index) == names[1:10], "only the broken name should leave"
        assert np.allclose(after_stop.to_numpy(), 0.80 / 9.0), "survivors re-weight equally"
    finally:
        ported_strategies._load_hitpicks_sectors = real_sectors
        ported_strategies._load_nifty_close = real_nifty


def main() -> int:
    tests = [(name, fn) for name, fn in sorted(globals().items()) if name.startswith("test_")]
    failures: list[str] = []
    for name, fn in tests:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - test harness reports every failure
            failures.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
        else:
            print(f"PASS {name}", flush=True)
    print(f"\n{len(tests) - len(failures)}/{len(tests)} passed")
    if failures:
        print("\n".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
