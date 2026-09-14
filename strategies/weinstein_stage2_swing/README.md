# weinstein_stage2_swing

> **Current status:** the runner now uses one continuous out-of-sample book and
> a literal, causal SMA150 exit. The three G15 outputs below are its comparable
> strict-v2 record. Older Stage-2 artifacts used fixed profit targets and a
> 120-session cap and are obsolete diagnostics.

> **Driver:** `backtest/wf_fable_swings.py --sleeve stage2` · **Runs:** [`wf_swing_stage2_rerun3/`](../../backtest/outputs/wf_swing_stage2_rerun3) · **Report:** [`FABLE_SWING_SLEEVES_REPORT.md`](../../results/reports/FABLE_SWING_SLEEVES_REPORT.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape B — a dedicated runner, not a drop-in.** The entry test is
cross-sectional: `sig_stage2` requires the stock's `rs_lookback`-session return to beat the
*equal-weight return of the whole eligible universe* over the same window, while a drop-in
`signal()` receives only one symbol's history. The shared walk-forward driver therefore owns
the entry calculation. The exit no longer needs an approximation: the event engine supports
the sleeve's close-below-SMA rule directly.

A Stage-2 transition in Weinstein's sense: the close crosses up through a *rising* 150-day
SMA, the stock is outperforming the universe over `rs_lookback` sessions, and the 10-session
average volume is above `vol_x` times the 60-session average, so the move comes with
participation. Risk is 1% of NAV against a stop 3 ATR below entry, capped at 10% of the book,
with ten concurrent slots. There is no profit target and no maximum holding period. A close
below the rolling 150-day SMA (100 observations required during warm-up) creates a sell order
for the next available open. This avoids using the close that first reveals the signal as if
it were known beforehand, retains normal costs/slippage, and leaves positions intact when a
walk-forward fold changes.

Run `python3 strategies/weinstein_stage2_swing/strategy.py`. The default grid now selects only
the two entry axes (`rs_lookback` and `vol_x`); `target_r=1` remains in the generic grid schema
as a compatibility placeholder but is disabled by the Stage-2 event configuration.

The final continuous-live OOS window is 2012-01-02 through 2026-07-24. All three outputs use
data generation `20260812T115652.406683Z-cc4c723088b1`, Groww costs, 5 bps slippage, and pass
strict-v2 artifact validation:

| Universe | CAGR | Sharpe | Max drawdown | Output |
|---|---:|---:|---:|---|
| Top-500 | 3.7411% | 0.3341 | -41.2737% | `canonical_g15_weinstein_literal_sma_top500_wf_2012_2026` |
| Top-750 | 2.7481% | 0.2572 | -50.6464% | `canonical_g15_weinstein_literal_sma_top750_wf_2012_2026` |
| Top-1000 | 4.6958% | 0.3772 | -48.8651% | `canonical_g15_weinstein_literal_sma_top1000_wf_2012_2026` |

The previous **2.77% / 0.330 / -27.38%** final-v2 row and older **6.47% / 0.698 /
-22.70%** row used the superseded target/time proxy and remain obsolete diagnostics.
