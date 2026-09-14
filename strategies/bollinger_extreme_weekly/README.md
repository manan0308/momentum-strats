# bollinger_extreme_weekly

> **Driver:** `backtest/bband_extreme/run.py` · **Runs:** [`bband_extreme/`](../../backtest/outputs/bband_extreme) · [`dropin_bband_extreme_nifty500/`](../../backtest/outputs/dropin_bband_extreme_nifty500) · **Report:** [`BBAND_EXTREME_REPORT.md`](../../results/reports/BBAND_EXTREME_REPORT.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

> ### ⚠ No fold-causal walk-forward run of record — the number here is full-period in-sample.
> `MASTER_TABLE_ALL_STRATEGIES.md` has no comparable walk-forward row for this rule and neither does
> `WALKFORWARD_LEADERBOARD.md`. The obstacle is stated in
> [`results/reports/BBAND_EXTREME_REPORT.md`](../../results/reports/BBAND_EXTREME_REPORT.md) §5: the literal
> spec's fixed-rupee sizing does not fit the drop-in contract, so the driver in
> `backtest/bband_extreme/` would need a fold loop added before a walk-forward is possible.
> The report's own expectation, based on every other family in this repo, is that a fold-causal
> number would land **several points below** the figures below.

**Shape A — a real drop-in**, event mode. `strategy.py` is two things at once, and the
distinction matters: its rule primitives (`week_end_sessions` … `exit_reason`) are the single
definition of the rule and `backtest/bband_extreme/strategy.py` imports them to simulate the
spec literally, while its `META` + `signal()` make the file a legal event-mode drop-in so the
rule is runnable through the standard pipeline. The drop-in is an *approximation* — it sizes
at 4% of current NAV rather than 4% of original capital, and it exits on an intraday stop
rather than on a weekly close, so it exits earlier and more often than the spec does.

Resample daily closes into calendar weeks; enter when a weekly close prints above the 55-week
moving average plus 3.7 weekly standard deviations — deliberately an extreme move rather than
an ordinary breakout — filled at the following Monday's open. Hold at most 25 names, each 4%
of the original capital and never rebalanced, so a winner is allowed to become an outsized
share of the book; rank competing signals by 55-week relative strength against NIFTY500; exit
on a weekly close below either 0.8× the entry price or the 34-week moving average, again at
the next open. **Full-period, in-sample, 2014-01-01 → 2026-07-24 the driver returned 10.77%
CAGR / 0.937 Sharpe / −19.23% MaxDD** over 285 trades
([`backtest/outputs/bband_extreme/C_full_base/`](../../backtest/outputs/bband_extreme/C_full_base)),
against NIFTY500's 13.03% and NIFTY_MIDCAP150's 18.82% over the same span; the drop-in's own
full-period run reads 18.72% / 1.264 / −19.93%
([`backtest/outputs/dropin_bband_extreme_nifty500/`](../../backtest/outputs/dropin_bband_extreme_nifty500))
and the gap between the two is the sizing-and-exit approximation, not a better strategy.
Reproduce the driver with `python3 backtest/bband_extreme/run.py`, or this file with `python3
backtest/pipeline/run.py strategies/bollinger_extreme_weekly/strategy.py --universe nifty500
--mode full`.

> **Quote the driver's 10.77%, not the drop-in's 18.72%**, and quote neither as a forecast.
> The rule makes money in ten of thirteen calendar years and still loses to buying the index.
> Its single largest drag is not the entry rule at all: fixed-rupee sizing leaves ~60% of
> capital in idle cash by construction.
