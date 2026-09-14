"""WORKED EXAMPLE (event mode): a fresh Donchian breakout above the 200-day SMA.

Every other example in this repo is a rebalanced book. This one is not: it fires
discrete entry signals, and the engine replays them -- entry no earlier than the
next session at the trigger price, exit on a stop, a profit target in units of
initial risk, or a time limit, with a fixed number of concurrent slots competing
for capital.

    python3 backtest/pipeline/run.py \\
        strategies/donchian_weekly_breakout/strategy.py --universe nifty500 --mode full

THE RULE
--------
Fire when today's close is BOTH above the highest high of the previous
``lookback`` sessions AND above its ``trend_ma``-session average -- but only on
the first session of a run, so a stock that stays above its channel for three
weeks signals once, not fifteen times. The stop is the lowest low of the last
ten sessions. Signals are ranked by 126-day total return when more of them fire
than there are free slots.

It is the same rule as ``backtest/builtin_strategies.py::donchian_signal_fn``,
written here in the drop-in contract's own terms so the file stands alone.

WHAT EVENT MODE COSTS YOU
-------------------------
``signal()`` is called once per symbol per session, which is why
``META["min_history"]`` matters: it is the number of bars a symbol needs before
the pipeline bothers calling at all, and setting it to the longest lookback
(here the 200-session average plus a bar) skips the work on every early bar
where the answer would have been None anyway.
"""
from __future__ import annotations

import pandas as pd

META = {
    "name": "donchian",
    "mode": "event",
    # Two of the three axes decide WHICH signals exist; target_r decides only
    # how they are exited, so it is free to add to the search.
    "grid": {"lookback": [20, 55], "trend_ma": [100, 200], "target_r": [2.0, 3.0]},
    "default_params": {"lookback": 20, "trend_ma": 200, "target_r": 2.0},
    # Ten concurrent positions, matching outputs/demo_donchian20_pit: a wider
    # universe then shows up as more competition for the same capital rather
    # than as a bigger book.
    "slots": 10,
    # The longest lookback any parameter set needs, so early bars are skipped.
    "min_history": 201,
    # Only these two axes change WHICH bars fire; target_r is purely an exit
    # rule and reuses the signal list. Declaring it turns eight signal builds
    # per walk-forward into four. Leave this out and every axis is treated as
    # signal-affecting -- always correct, just slower.
    "signal_axes": ["lookback", "trend_ma"],
    "max_hold_days": 20,
    "entry_valid_days": 2,
    # An equal train score goes to the slower filter: it is the more selective
    # bet, and the one whose signals are scarcest per slot.
    "tie_break": "trend_ma",
    "description": "Fresh Donchian breakout above the long-run average, stop at the "
                   "10-day low, target in units of initial risk.",
}

STOP_LOOKBACK = 10
SCORE_LOOKBACK = 126


def signal(symbol: str, hist: pd.DataFrame, params: dict) -> dict | None:
    """An entry plan for ``symbol`` today, or None.

    ``hist`` ends on the decision date, so ``hist.iloc[-1]`` is today and there
    is no later bar in it. The breakout channel is built from bars STRICTLY
    before today (``.iloc[-lookback-1:-1]``): comparing today's close against a
    high that includes today's own bar would make the condition self-fulfilling
    on every up day.
    """
    lookback = int(params["lookback"])
    trend_ma = int(params["trend_ma"])
    if len(hist) < max(trend_ma + 1, SCORE_LOOKBACK + 1, lookback + 2):
        return None

    close = hist["close"]
    high = hist["high"]

    if not _breaks_out(close, high, lookback, trend_ma, offset=0):
        return None
    # Freshness: if yesterday also satisfied the condition, this is the middle
    # of a run, not a breakout. Without it a strong name re-signals every day
    # and monopolises the slots.
    if _breaks_out(close, high, lookback, trend_ma, offset=1):
        return None

    trigger = float(high.iloc[-lookback - 1 : -1].max())
    stop = float(hist["low"].iloc[-STOP_LOOKBACK:].min())
    # The engine refuses a stop at or above the trigger, and rightly: there
    # would be no risk unit to size or target against.
    if not (0.0 < stop < trigger):
        return None

    past = float(close.iloc[-SCORE_LOOKBACK - 1])
    score = float(close.iloc[-1]) / past - 1.0 if past > 0.0 else 0.0
    return {
        "trigger": trigger,
        "stop": stop,
        "score": score,
        "reason": f"donchian{lookback}_above{trend_ma}dma",
    }


def _breaks_out(
    close: pd.Series, high: pd.Series, lookback: int, trend_ma: int, offset: int
) -> bool:
    """The raw (non-fresh) breakout condition ``offset`` sessions back."""
    end = len(close) - offset
    if end < max(trend_ma, lookback + 1):
        return False
    last = float(close.iloc[end - 1])
    channel = float(high.iloc[end - lookback - 1 : end - 1].max())
    average = float(close.iloc[end - trend_ma : end].mean())
    return last > channel and last > average
