# keep_winners_rotation

> **Driver:** `backtest/wf_rotate3.py` · **Runs:** [`wf_rotate3_rerun3/`](../../backtest/outputs/wf_rotate3_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `rotate3_score` from
`backtest/wf_rotate3.py`. The book depends on what was held last month, so both
the drop-in and the study read the engine-owned `MarketView.current_weights`.
The OOS schedule is one uninterrupted run: holdings survive fold boundaries and
only the causally selected parameters change.

Every month end, rank the eligible names by a composite of trend, RSI and nearness to the
52-week high; keep an incumbent if it is still inside the top `keep_rank` (much wider than the
book, so a name that is merely still good is not sold to buy one that is marginally better),
keep at most `max_keep` of them, refill to `book` names from the top of the ranking, and equal-
weight whatever is held. The historical `wf_rotate3_rerun3` figure (**18.48% CAGR / 0.971
Sharpe / −37.57% MaxDD**) is legacy-v1 fold-restart evidence; it is retained for
reproducibility, not as the corrected continuous number. A fresh run now uses
continuous execution:
[`backtest/outputs/wf_rotate3_rerun3/`](../../backtest/outputs/wf_rotate3_rerun3);
reproduce with `cd backtest && python3 wf_rotate3.py --out outputs/wf_rotate3_rerun3`, or run
this file with `python3 backtest/pipeline/run.py strategies/keep_winners_rotation/strategy.py
--universe nifty500 --mode both`.

> re-derivable from anything in this repo, it ran on a top-700 proxy universe its own README
> admits inflates against point-in-time, and an earlier version of that pipeline had a
> confirmed lookahead bug. **18.48%** is the number.

**This is also the only rule that wins in both eras** — 22.5% on 2000-2016 and 18.5% on
2017-2026, earning *more* on the unseen decade — and the only family that is flat across a
universe that doubles in size (21.98% / 21.44% / 21.81% at top-500 / 750 / 1000). A filter
that keeps its incumbents is indifferent to how many names it is offered.

## Where the production system lives

The live trading implementation of this rule is the user's own repository —
**github.com/manan0308/momentum-live** — which was vendored here until 2026-08-03
and then removed as redundant (the canonical copy is on GitHub; the vendored
snapshot is recoverable at commit 3efe2f7). This folder's `strategy.py` is the
engine port; publish only a new v2 run carrying `oos_execution=continuous-live`.
