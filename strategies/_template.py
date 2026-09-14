"""COPY THIS FILE TO WRITE A STRATEGY. One .py file = one strategy.

    mkdir -p strategies/my_strat
    cp strategies/_template.py strategies/my_strat/strategy.py
    # edit META and build()
    python3 backtest/pipeline/run.py strategies/my_strat/strategy.py

Nothing else has to be registered anywhere. The pipeline imports this file,
checks the contract, runs it on the chosen universe(s), walks it forward if it
declares a grid, renders the report, and drops the results in
``backtest/outputs/dropin_<name>_<universe>/`` -- which the web app already
scans, so the run shows up in the UI on its own.

Everything below the META block is documentation of what you are allowed to do
and what the engine guarantees. Read the two guarantees first; they are the
reason numbers out of this repo are worth anything.

GUARANTEE 1 -- YOU CANNOT SEE THE FUTURE
----------------------------------------
``view`` (portfolio mode) and ``hist`` (event mode) are already sliced at the
decision date. ``view.panel("close")`` ends on the decision date; ``hist``'s
last row IS the decision date. The engine asserts this at runtime, so a lookahead
is not a mistake you can make by accident here -- you would have to go around the
arguments and read a file yourself.

GUARANTEE 2 -- YOU DECIDE AT t, YOU TRADE AT t+1
------------------------------------------------
Portfolio mode: weights returned on a rebalance date are executed at the NEXT
session's close. Event mode: a signal fired on ``hist``'s last bar can fill no
earlier than the next session. You never get the close you decided on.

So: do not try to "buy today's close because the signal is strong today". You
already are not; the engine will not let you.
"""
from __future__ import annotations

import pandas as pd

# --------------------------------------------------------------------------- #
# META -- the only required block
# --------------------------------------------------------------------------- #
META = {
    # REQUIRED. Names the output directories: dropin_<name>_<universe>/.
    # Letters, digits, dot, dash, underscore.
    "name": "template",

    # REQUIRED. "portfolio" = a book you rebalance on a cadence.
    #           "event"     = discrete entry signals with stop/target/time exits.
    "mode": "portfolio",

    # PORTFOLIO ONLY. "weight" (default): build() returns weights that sum to
    # <= 1. "rank": build() returns a score per symbol and the engine takes the
    # top_n, equal weight. Use "rank" when you only have an ordering; use
    # "weight" when the sizing is part of your idea.
    "kind": "weight",

    # OPTIONAL. The walk-forward search axes. Every combination is trained on
    # data before each test window and the best (by train Sharpe) is locked in
    # before that window opens. Declaration order is the search order and is
    # what breaks a tie the tie-break cannot, so keep it stable.
    # No grid = no walk-forward: there would be nothing to select between.
    "grid": {"lookback": [63, 126, 252], "top_n": [10, 15, 25]},

    # OPTIONAL. The single parameter set the full-period (in-sample) run uses.
    # Defaults to the FIRST point of the grid. Every key must be a grid axis.
    # Do not point this at the parameters you know worked best -- that is what
    # the walk-forward's own hindsight reference is for, and it is labelled.
    "default_params": {"lookback": 126, "top_n": 15},

    # PORTFOLIO ONLY. "weekly" | "monthly" | "quarterly". Default "monthly".
    "rebalance": "monthly",

    # REQUIRED FOR AN AUDITABLE UNIVERSE. A security is not eligible until it
    # has this many observed closes. Set this from the longest feature warm-up,
    # not from a generic house default. This template's 252-session grid needs
    # the decision close plus the close 252 sessions ago.
    "min_history": 253,

    # OPTIONAL, and only read when "top_n" is not a grid axis: the book width
    # for kind="rank", and the PortfolioConfig width otherwise.
    # "top_n": 15,

    # EVENT ONLY.
    # "slots": 10,           # concurrent positions competing for capital
    # For event mode the same META field also prevents signal() from being
    # called before this many bars exist.
    # "target_r": 2.0,       # profit target in units of initial risk
    # "max_stop_pct": 0.08,  # the stop can never be wider than this
    # "max_hold_days": 20,   # time exit
    # "entry_valid_days": 2, # sessions the trigger stays live
    #
    # EVENT ONLY, optimisation: the subset of grid axes that change WHICH bars
    # fire. Axes that only change how a trade is exited (target_r, max_hold_days)
    # reuse the same signal list, so naming just the real ones can cut the
    # walk-forward's work several-fold. Getting it WRONG is silently incorrect:
    # an omitted axis means the pipeline reuses another parameter set's signals.
    # Leave it out and every axis is treated as signal-affecting -- always
    # correct, merely slower.
    # "signal_axes": ["lookback", "trend_ma"],

    # OPTIONAL. Which grid axis an equal train score is broken toward (larger
    # wins). Defaults to "top_n" when that is an axis -- an equal score goes to
    # the wider, less concentrated book, as every family in this repo does.
    # "tie_break": "top_n",

    # OPTIONAL. Copied into config.json and the report. Say what the idea is.
    "description": "Template: top-N by trailing total return, equal weight.",
}


# --------------------------------------------------------------------------- #
# PORTFOLIO MODE -- delete this and write signal() instead for event mode
# --------------------------------------------------------------------------- #
def build(view, params: dict) -> pd.Series:
    """Return the book to hold from the next session, as a pandas Series.

    ``view`` is a ``MarketView``, sliced at the decision date:

        view.as_of              the decision date (a pd.Timestamp)
        view.eligible           symbols passing the universe filter TODAY --
                                point-in-time index membership plus the >=Rs 1cr
                                / 63-day turnover floor. Always intersect with
                                this; the panel has columns for names that were
                                not tradeable on this date.
        view.panel("close")     date x symbol DataFrame, last row = as_of.
                                Also "open", "high", "low", "volume".
        view.history(symbol)    one symbol's OHLCV frame, last row = as_of.

    ``params`` is one point of the grid (or ``default_params``), e.g.
    ``{"lookback": 126, "top_n": 15}``.

    RETURN, for kind="weight":
        a Series indexed by symbol, values >= 0, summing to <= 1. Weights that
        sum to less than 1 leave the balance in cash -- that is how you express
        "I only found four names I like" without secretly concentrating.
        Negative weights are refused: this engine is long-only.
        Return an empty Series to hold nothing.

    RETURN, for kind="rank":
        a Series of scores indexed by symbol. The engine sorts descending, takes
        top_n, and equal-weights them. Drop the names you do not want scored
        rather than giving them a low score.

    Called once per rebalance date. Keep it cheap; it runs a few hundred times
    per backtest and once per parameter combination per fold.
    """
    lookback = int(params["lookback"])
    top_n = int(params["top_n"])

    panel = view.panel("close")
    if len(panel) <= lookback:
        return pd.Series(dtype=float)          # not enough history yet

    names = [s for s in view.eligible if s in panel.columns]
    if not names:
        return pd.Series(dtype=float)

    window = panel.loc[:, names]
    total_return = window.iloc[-1] / window.iloc[-(lookback + 1)] - 1.0
    picks = total_return.dropna().nlargest(top_n)
    if picks.empty:
        return pd.Series(dtype=float)

    # Equal weight at 1/top_n rather than 1/len(picks): when fewer than top_n
    # names qualify the book stays under-invested instead of quietly doubling
    # up on whatever is left.
    return pd.Series(1.0 / top_n, index=picks.index, dtype=float)


# --------------------------------------------------------------------------- #
# EVENT MODE -- use this INSTEAD of build() when META["mode"] == "event"
# --------------------------------------------------------------------------- #
# def signal(symbol: str, hist: pd.DataFrame, params: dict) -> dict | None:
#     """Return an entry plan for ``symbol``, or None for no signal today.
#
#     ``hist`` is this symbol's OHLCV frame with columns open/high/low/close/
#     volume, indexed by date, ENDING on the decision date. ``hist.iloc[-1]`` is
#     today; there is no tomorrow in it.
#
#     RETURN a dict, or None:
#         {"trigger": 148.5,        # required: the entry price. The fill happens
#                                   #   at this price from the next session on,
#                                   #   or at the open if the bar gapped past it.
#          "stop":    141.0,        # required: MUST be below trigger. The exit
#                                   #   and the risk unit R = trigger - stop.
#          "score":   0.31,         # optional: ranks competing signals when more
#                                   #   fire than there are free slots.
#          "reason":  "20d_break"}  # optional: copied onto the trade row.
#
#     The engine handles the rest: entry validity window, stop-first precedence
#     when one bar spans both stop and target, the profit target at target_r * R,
#     the time exit, and slot competition.
#
#     Called once per symbol per session, so set META["min_history"] to your
#     longest lookback -- it skips the bars where you would return None anyway.
#     """
#     lookback = int(params["lookback"])
#     if len(hist) < lookback + 2:
#         return None
#     close = hist["close"]
#     high = hist["high"]
#     trigger = float(high.iloc[-lookback - 1:-1].max())   # excludes today
#     if float(close.iloc[-1]) <= trigger:
#         return None
#     stop = float(hist["low"].iloc[-10:].min())
#     if not (0.0 < stop < trigger):
#         return None
#     return {"trigger": trigger, "stop": stop, "reason": f"{lookback}d_break"}
