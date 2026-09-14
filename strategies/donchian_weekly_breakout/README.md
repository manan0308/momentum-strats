# donchian_weekly_breakout

> **Driver:** `backtest/wf_donchian.py` · **Runs:** [`wf_swing_donchian_pit_reference_rerun3/`](../../backtest/outputs/wf_swing_donchian_pit_reference_rerun3) · [`dropin_donchian_nifty500_wf/`](../../backtest/outputs/dropin_donchian_nifty500_wf) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in**, event mode: `strategy.py` implements `signal(symbol, hist,
params)` and is pinned bar-for-bar against `backtest/builtin_strategies.py::donchian_signal_fn`
by a unit test in `backtest/pipeline/tests/test_pipeline.py`.

Fire when today's close is both above the highest high of the previous `lookback` sessions and
above its `trend_ma`-session average — but only on the *first* session of such a run, so a
stock that stays above its channel for three weeks signals once rather than fifteen times. The
stop is the lowest low of the last ten sessions, the risk unit is trigger minus stop, the
target is `target_r` of those units, ten slots compete for capital and signals are ranked by
126-day total return when more fire than there are free slots. Its fold-causal,
research-selected walk-forward estimate for 2017-01-02 → 2026-07-24 returned
**−9.60% CAGR / −0.323 Sharpe / −58.37% MaxDD**
([`backtest/outputs/dropin_donchian_nifty500_wf/`](../../backtest/outputs/dropin_donchian_nifty500_wf)),
and the study run of the same rule returned **−10.69% / −0.422 / −75.74%**
([`backtest/outputs/wf_swing_donchian_pit_reference_rerun3/`](../../backtest/outputs/wf_swing_donchian_pit_reference_rerun3)).
Reproduce this file with `python3 backtest/pipeline/run.py
strategies/donchian_weekly_breakout/strategy.py --universe nifty500 --mode both`, or the study
run with `cd backtest && python3 -u outputs/wf_swing_donchian_pit_reference/wf_donchian_pit.py
--out outputs/wf_swing_donchian_pit_reference`.

> **It loses money.** Gross it is positive; ~1,300 trades at Groww costs plus 5 bps of
> slippage eat all of it and then some. It is kept as an honest baseline for what a naive
> breakout costs, not as a recommendation.
>
> **A note on the folder name:** the rule is a *daily-bar* 20- or 55-session channel break,
> not a weekly one. Nothing in `strategy.py` resamples to weeks. The weekly breakout system in
> this repo is [`../bollinger_extreme_weekly/`](../bollinger_extreme_weekly). A separate,
> better-behaved 20-day Donchian implementation — swing method 5, entry and exit both from
> channel breaks, simulated by `wf_swing_methods.py` — returned **15.05% / 0.742 / −54.64%**
> as a fold-causal estimate in `backtest/outputs/wf_swingm_breakout_leaderboard_rerun3/`; that is a different
> construction of the same idea and the only one of the seven swing methods to clear the index.
