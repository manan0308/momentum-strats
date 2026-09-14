# fable15_regime_momentum

> **Driver:** `backtest/wf_ram15.py` · **Runs:** [`wf_ram15_rerun3/`](../../backtest/outputs/wf_ram15_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `compute_cross_section` and
`ram15_weight_fn` from `backtest/wf_ram15.py`.

Every month end, divide each eligible name's 3-month and 6-month returns by its 63-day
annualised realised volatility floored at 10% — risk-adjusted momentum, not raw momentum —
z-score both cross-sectionally and clip at ±3, blend them `w6m` / `1 - w6m` renormalised over
whichever horizons actually resolved, require the name to be above its 200-day EMA *and* to
have a positive 126-day return, and hold the top `n_hold` survivors at `1 / n_hold` each so a
gate that leaves few names standing costs exposure instead of concentrating the book. Its
fold-causal, research-selected walk-forward estimate for 2017-01-02 → 2026-07-24 is
**19.05% CAGR / 0.931 Sharpe / −38.39% MaxDD**, proven by
[`backtest/outputs/wf_ram15_rerun3/`](../../backtest/outputs/wf_ram15_rerun3); reproduce with
`cd backtest && python3 wf_ram15.py --out outputs/wf_ram15_rerun3`, or run this file with
`python3 backtest/pipeline/run.py strategies/fable15_regime_momentum/strategy.py --universe
nifty500 --mode both`.

> 🚩 **This is not FABLE-15's 42.7%.** That figure is full-period in-sample on a different
> panel; FABLE-15's own out-of-sample split returned 12.1% and *lost to its own 14.9%
> equal-weight benchmark*. This is the repo's fold-causal analogue and a deliberately simplified
> subset of the locked spec: no sector RRG bonus (see [`../sector_rrg_bonus/`](../sector_rrg_bonus)),
> no ATR sizing, no crash-exposure overlay, monthly rather than weekly.
