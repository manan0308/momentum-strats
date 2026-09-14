"""Weekly Bollinger-extreme breakout: buy a 3.7-sigma weekly close, ride the trend.

THE RULE (the user's spec, in one paragraph)
--------------------------------------------
Resample daily closes into calendar weeks ending Friday (the last session of the
week when Friday is a holiday). Enter when a weekly close prints ABOVE the
55-week moving average plus 3.7 weekly standard deviations of the last 55 weekly
closes -- deliberately not an ordinary breakout, an extreme one. Fill at the next
session's open (the Monday after the signal week). Hold at most 25 names, each
sized at 4% of the ORIGINAL capital, never rebalanced afterwards: a winner is
allowed to become an outsized share of the book. When more names qualify than
there are free slots, rank by 55-week relative strength against NIFTY500. Exit on
a weekly close below 0.8x the entry price, or a weekly close below the 34-week
moving average, whichever fires first, again executed at the next session's open.

WHERE THE NUMBERS COME FROM, AND WHY NOT FROM HERE
--------------------------------------------------
This file is TWO things, and it is important not to confuse them:

1. THE RULE PRIMITIVES (``week_end_sessions`` .. ``exit_reason``) are the single
   definition of the rule. ``backtest/bband_extreme/strategy.py`` imports them
   and simulates the spec LITERALLY -- fixed-rupee sizing off the original
   capital, no rebalancing, weekly-close exit tests executed at the next open.
   Every number in ``results/reports/BBAND_EXTREME_REPORT.md`` comes from that driver.

2. ``META`` + ``signal()`` make the file a legal event-mode drop-in so the rule
   is runnable through the standard pipeline and lands in the web app catalog::

       python3 backtest/pipeline/run.py \\
           strategies/bollinger_extreme_weekly/strategy.py --universe nifty500 --mode full

   It is an APPROXIMATION, not the spec, because two parts of the spec are
   outside the drop-in contract entirely:

   | spec                                   | drop-in event mode              |
   |----------------------------------------|---------------------------------|
   | 4% of ORIGINAL capital, fixed rupees   | 1/slots = 4% of CURRENT NAV     |
   | no rebalancing, winners run            | same (event mode never trims)   |
   | exit on WEEKLY CLOSE < 0.8x entry      | intraday stop: low <= 0.8x entry|
   | exit on WEEKLY CLOSE < 34-week MA      | not expressible -> time stop    |
   | no profit target                       | target_r set high to defuse it  |

   The intraday stop is the sharper difference: it fires on wicks the weekly
   close never confirmed, so the drop-in exits earlier and more often than the
   spec does. Entries, execution timing (next open), the 25-slot book and the
   55-week RS ranking are all exact. Quote the driver's numbers, not these.

TWO GUARANTEES INHERITED FROM THE ENGINE
----------------------------------------
``hist`` ends on the decision date -- there is no future bar in it, and the
engine asserts that. A signal fired on ``hist``'s last bar fills no earlier than
the next session. Both hold for the driver too: it only ever reads weekly bars
whose week-end session is at or before the decision date, and it executes on the
first session strictly after it.
"""
from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# META -- event-mode approximation, see the module docstring
# --------------------------------------------------------------------------- #
META = {
    "name": "bband_extreme",
    "mode": "event",
    # The sweep axes the research grid explores. ``sd_mult`` and ``ma_weeks``
    # decide WHICH bars fire; ``stop_pct`` changes the stop carried by each
    # signal. The signal cache stores the whole signal payload, not just dates,
    # so all three axes must be in ``signal_axes``.
    "grid": {"ma_weeks": [55], "sd_mult": [2.0, 3.0, 3.7, 4.5], "stop_pct": [0.20, 0.30]},
    "default_params": {"ma_weeks": 55, "sd_mult": 3.7, "stop_pct": 0.20},
    "signal_axes": ["ma_weeks", "sd_mult", "stop_pct"],
    # 25 names at 1/25 = 4% each. In the spec that 4% is of the ORIGINAL capital
    # and never revisited; event mode can only express 4% of current NAV.
    "slots": 25,
    # 55 weekly closes need ~55 * 5 + a margin of daily bars behind them.
    "min_history": 290,
    # The spec's stop is 20% below entry, far wider than the house default 8%.
    "max_stop_pct": 0.35,
    # The spec has no profit target. Event mode always has one, so it is pushed
    # out to 20R where a 20%-risk trade would need a 4x to reach it.
    "target_r": 20.0,
    # The spec has no time exit either; this is the longest the engine will let a
    # position run, and it stands in for the 34-week MA exit it cannot express.
    "max_hold_days": 500,
    # The breakout is already confirmed by the signal close, so the fill is the
    # very next open and a second session of validity would never be used.
    "entry_valid_days": 1,
    "tie_break": "sd_mult",
    "description": "Weekly close above the 55-week MA + 3.7 SD, filled at the next "
                   "open, 25 slots ranked by 55-week RS vs NIFTY500, 20% stop.",
}

# The spec's own defaults, named once so the driver, the tests and the drop-in
# cannot drift apart.
MA_WEEKS: Final[int] = 55
SD_MULT: Final[float] = 3.7
RS_WEEKS: Final[int] = 55
TREND_MA_WEEKS: Final[int] = 34
STOP_PCT: Final[float] = 0.20
ATR_WEEKS: Final[int] = 14
ATR_MULT: Final[float] = 1.8
SLOTS: Final[int] = 25
POSITION_PCT: Final[float] = 0.04

EXIT_REASONS: Final[tuple[str, ...]] = ("initial_stop", "trend_stop", "chandelier")


# --------------------------------------------------------------------------- #
# rule primitives -- the single definition of the rule
# --------------------------------------------------------------------------- #
def week_end_sessions(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last trading session of each calendar week (Mon-Sun) in ``sessions``.

    This IS the spec's "weekly bars from daily closes, weeks ending Friday": a
    normal week's last session is Friday, and a week whose Friday is a holiday
    ends on the Thursday instead. It is the same construction as
    ``engine.rebalance_dates(sessions, "weekly")``, restated here so the rule
    module stands alone and can be tested without the engine.
    """
    idx = pd.DatetimeIndex(sessions).sort_values()
    if len(idx) == 0:
        return pd.DatetimeIndex([], name="date")
    last = pd.Series(idx, index=idx).groupby(idx.to_period("W")).last()
    return pd.DatetimeIndex(last.to_numpy(), name="date")


def weekly_closes(daily_close: pd.DataFrame, week_ends: pd.DatetimeIndex) -> pd.DataFrame:
    """Weekly close panel: each week-end session's close, holes carried forward.

    A symbol that missed the exact week-end session but traded earlier in the
    week keeps its last print; a symbol that had not listed yet, or has already
    stopped printing, stays NaN. Forward-filling without that second guard would
    stamp a dead symbol's final price across the rest of the backtest and let it
    be "held" forever at a frozen mark.
    """
    frame = daily_close.sort_index()
    live = frame.notna()
    inside = live.cummax() & live[::-1].cummax()[::-1]
    filled = frame.ffill().where(inside)
    return filled.reindex(pd.DatetimeIndex(week_ends))


def weekly_extreme(daily: pd.DataFrame, week_ends: pd.DatetimeIndex, how: str) -> pd.DataFrame:
    """Weekly high (``how='max'``) or low (``how='min'``) from daily bars.

    Unlike the close, these aggregate the WHOLE week rather than reading one
    session, which is what an ATR on weekly bars needs.
    """
    if how not in ("max", "min"):
        raise ValueError("how must be 'max' or 'min'")
    frame = daily.sort_index()
    grouped = frame.groupby(frame.index.to_period("W"))
    agg = grouped.max() if how == "max" else grouped.min()
    agg.index = pd.DatetimeIndex(
        pd.Series(frame.index, index=frame.index).groupby(frame.index.to_period("W")).last()
    )
    return agg.reindex(pd.DatetimeIndex(week_ends))


def bollinger_upper(
    weekly_close: pd.DataFrame | pd.Series,
    ma_weeks: int = MA_WEEKS,
    sd_mult: float = SD_MULT,
) -> pd.DataFrame | pd.Series:
    """``MA(n) + k * SD(n)`` of weekly CLOSES (not of typical price or range).

    The standard deviation is the sample one (``ddof=1``, pandas' default), taken
    over exactly the same ``ma_weeks`` closes as the mean. ``min_periods`` equals
    the window, so no row is scored off a partial history -- a 3.7-sigma band
    computed from twelve weeks would fire constantly.
    """
    if ma_weeks < 2:
        raise ValueError("ma_weeks must be >= 2")
    roll = weekly_close.rolling(ma_weeks, min_periods=ma_weeks)
    return roll.mean() + float(sd_mult) * roll.std()


def entry_mask(
    weekly_close: pd.DataFrame | pd.Series,
    ma_weeks: int = MA_WEEKS,
    sd_mult: float = SD_MULT,
) -> pd.DataFrame | pd.Series:
    """True where the weekly close sits strictly above the upper band.

    No freshness filter, deliberately: the spec has none, and it does not need
    one. A name already in the book cannot re-enter (one position per symbol),
    and a name that has exited is below its 34-week average or 20% under water,
    so it cannot simultaneously be 3.7 sigma above its 55-week mean. Repeated
    firing therefore costs nothing except a candidate row.
    """
    upper = bollinger_upper(weekly_close, ma_weeks, sd_mult)
    return (weekly_close > upper) & upper.notna()


def relative_strength(
    weekly_close: pd.DataFrame | pd.Series,
    benchmark_weekly: pd.Series,
    rs_weeks: int = RS_WEEKS,
) -> pd.DataFrame | pd.Series:
    """55-week return minus the benchmark's 55-week return.

    INTERPRETATION NOTE. The spec said to rank by "relative strength -- 55 RS
    setting", which is underdetermined: it could mean a 55-period Mansfield RS,
    a ratio-line slope, or a plain relative return. This takes the plainest
    reading -- the stock's own ``rs_weeks``-week simple return less the index's
    over the identical span -- because it needs no extra smoothing constant and
    because the alternatives are monotone transforms of it often enough that the
    resulting RANKING, which is all this is used for, rarely differs.
    """
    if rs_weeks < 1:
        raise ValueError("rs_weeks must be >= 1")
    stock = weekly_close.pct_change(rs_weeks, fill_method=None)
    bench = benchmark_weekly.reindex(weekly_close.index).pct_change(rs_weeks, fill_method=None)
    if isinstance(stock, pd.DataFrame):
        return stock.sub(bench, axis=0)
    return stock - bench


def weekly_atr(
    weekly_high: pd.DataFrame,
    weekly_low: pd.DataFrame,
    weekly_close: pd.DataFrame,
    atr_weeks: int = ATR_WEEKS,
) -> pd.DataFrame:
    """Simple (not Wilder) mean of the last ``atr_weeks`` weekly true ranges.

    AMBIGUITY NOTE. The user flagged the ATR leg of the spec as underdetermined
    and asked for it to be kept out of the base run. It is here only for the
    research sleeve that asks whether the missing leg would have helped, and the
    simple mean is chosen over Wilder's smoothing because it is the reading that
    needs no seeding convention. Nothing in the base run calls this.
    """
    if atr_weeks < 1:
        raise ValueError("atr_weeks must be >= 1")
    prev_close = weekly_close.shift(1)
    true_range = pd.concat(
        [
            weekly_high - weekly_low,
            (weekly_high - prev_close).abs(),
            (weekly_low - prev_close).abs(),
        ]
    ).groupby(level=0).max()
    true_range = true_range.reindex(weekly_close.index)
    return true_range.rolling(atr_weeks, min_periods=atr_weeks).mean()


def exit_reason(
    weekly_close: float,
    entry_price: float,
    trend_ma: float,
    stop_pct: float = STOP_PCT,
    chandelier_level: float | None = None,
) -> str | None:
    """Which exit leg fires on this weekly close, or None to keep holding.

    Precedence is the spec's declaration order and the first trigger wins, so a
    week that breaches both the initial stop and the trend average is booked as
    an initial stop. The order is not cosmetic: it decides what the trade list
    attributes the exit to, and therefore what the sleeve comparisons measure.

    ``chandelier_level`` is None in the base run -- the ambiguous ATR leg is
    excluded there rather than guessed at.
    """
    if not np.isfinite(weekly_close):
        return None
    if weekly_close < entry_price * (1.0 - stop_pct):
        return "initial_stop"
    if np.isfinite(trend_ma) and weekly_close < trend_ma:
        return "trend_stop"
    if chandelier_level is not None and np.isfinite(chandelier_level):
        if weekly_close < chandelier_level:
            return "chandelier"
    return None


# --------------------------------------------------------------------------- #
# EVENT MODE -- the pipeline-runnable approximation
# --------------------------------------------------------------------------- #
_BENCHMARK_CACHE: dict[str, pd.Series] = {}


def _benchmark_weekly(index_name: str = "NIFTY500") -> pd.Series:
    """Weekly closes of the RS benchmark, loaded once per process."""
    cached = _BENCHMARK_CACHE.get(index_name)
    if cached is None:
        import sys
        from pathlib import Path

        backtest_dir = Path(__file__).resolve().parents[2] / "backtest"
        if str(backtest_dir) not in sys.path:
            sys.path.insert(0, str(backtest_dir))
        from data_api import load_index  # noqa: PLC0415

        close = load_index(index_name)["close"]
        cached = close.groupby(close.index.to_period("W")).last()
        cached.index = pd.DatetimeIndex(
            pd.Series(close.index, index=close.index).groupby(close.index.to_period("W")).last()
        )
        _BENCHMARK_CACHE[index_name] = cached
    return cached


def signal(symbol: str, hist: pd.DataFrame, params: dict) -> dict | None:
    """An entry plan for ``symbol`` today, or None.

    Fires only on a week-end session: the rule is defined on weekly bars, so a
    Wednesday close above the band is not a signal, and testing it on every
    session would turn one weekly event into five daily ones.
    """
    ma_weeks = int(params.get("ma_weeks", MA_WEEKS))
    sd_mult = float(params.get("sd_mult", SD_MULT))
    stop_pct = float(params.get("stop_pct", STOP_PCT))

    close = hist["close"]
    today = close.index[-1]
    # The symbol slice cannot decide whether Thursday is the market's final
    # session before a Friday holiday. Use the benchmark's trading-session
    # calendar: dates are safe to inspect ahead of ``today``; no future price is.
    if not _is_week_end_session(today, _market_sessions()):
        return None

    weekly = close.groupby(close.index.to_period("W")).last()
    if len(weekly) < max(ma_weeks, RS_WEEKS) + 1:
        return None

    window = weekly.iloc[-ma_weeks:]
    upper = float(window.mean() + sd_mult * window.std())
    last = float(weekly.iloc[-1])
    if not np.isfinite(upper) or last <= upper:
        return None

    trigger = last
    stop = trigger * (1.0 - stop_pct)
    if not (0.0 < stop < trigger):
        return None

    bench = _benchmark_weekly()
    past = float(weekly.iloc[-RS_WEEKS - 1])
    own = last / past - 1.0 if past > 0.0 else 0.0
    bench_now = bench.asof(today)
    bench_then = bench.asof(weekly.index[-RS_WEEKS - 1].end_time.normalize())
    rel = own
    if np.isfinite(bench_now) and np.isfinite(bench_then) and bench_then > 0.0:
        rel = own - (bench_now / bench_then - 1.0)

    return {
        "trigger": trigger,
        "stop": stop,
        "score": float(rel),
        "reason": f"w{ma_weeks}_sd{sd_mult:g}",
    }


def _is_week_end_session(today: pd.Timestamp, sessions: pd.DatetimeIndex) -> bool:
    """Whether ``today`` is the last market session in its calendar week."""
    idx = pd.DatetimeIndex(sessions).sort_values()
    position = int(idx.searchsorted(pd.Timestamp(today), side="right"))
    if position >= len(idx):
        # At the end of an on-disk calendar, only an actual Friday is knowable as
        # a completed week. Refuse to invent an early holiday close.
        return pd.Timestamp(today).weekday() == 4
    return idx[position].to_period("W") != pd.Timestamp(today).to_period("W")


_MARKET_SESSIONS_CACHE: dict[str, pd.DatetimeIndex] = {}


def _market_sessions(index_name: str = "NIFTY500") -> pd.DatetimeIndex:
    """Reference trading calendar, cached independently of benchmark prices."""
    cached = _MARKET_SESSIONS_CACHE.get(index_name)
    if cached is None:
        # Loading lives here rather than at import time so contract validation
        # remains a cheap operation that needs no data files.
        import sys
        from pathlib import Path

        backtest_dir = Path(__file__).resolve().parents[2] / "backtest"
        if str(backtest_dir) not in sys.path:
            sys.path.insert(0, str(backtest_dir))
        from data_api import load_index  # noqa: PLC0415

        cached = pd.DatetimeIndex(load_index(index_name).index).sort_values().unique()
        _MARKET_SESSIONS_CACHE[index_name] = cached
    return cached
