"""Research Leap 3 — re-asking the walk-forward questions with CAGR as the objective.

Every walk-forward in this repo selected its parameters by **train Sharpe**. That
is a conservative objective, and it is conservative in a specific, directional
way: Sharpe rewards a calm equity curve, so it systematically prefers wide books
over concentrated ones and cash over exposure. If the question is "how much can
this compound", Sharpe is the wrong scoreboard to tune on.

This package re-runs the two best families under three objectives (Sharpe,
Calmar, and CAGR-subject-to-a-sanity-guard), extends their grids downward into
concentrated books, and fixes the one structural understatement the engine has
carried throughout: idle cash compounding at 0%.

Nothing about the protocol changes. Same PIT panel, same expanding train from
2014, same ten 12-month blind folds from 2017, same Groww costs plus 5 bps, same
₹1 cr turnover filter. Only the objective, the grid and the cash rate move, so
every number here is directly comparable with `results/record/WALKFORWARD_LEADERBOARD.md`.
"""
