# relative_strength_vs_index

> **Driver:** `backtest/wf_relative_strength.py` · **Runs:** [`wf_relative_strength_rerun3/`](../../backtest/outputs/wf_relative_strength_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `trailing_return` and `csmom_weight_fn`
from `backtest/wf_relative_strength.py`.

Every month end, score each eligible name by its trailing return with the most recent stretch
skipped (`close[t - skip_recent] / close[t - lookback] - 1`, where `skip_recent = 21` is the
classic skip-a-month convention and `0` is the raw return — the walk-forward chooses), and
hold the top `top_n` equally weighted. "Relative strength" here means relative to the rest of
the universe rather than to an index level: the score is an ordinary trailing return and the
*ranking* is what makes it relative. The sign of the return is deliberately not a filter,
because a book of the least-bad names is what a long-only momentum index actually holds in a
bear market and screening on sign would hide the drawdown rather than avoid it. Its
fold-causal, research-selected walk-forward estimate for 2017-01-02 → 2026-07-24 is
**19.18% CAGR / 0.968 Sharpe / −44.72% MaxDD**, proven by
[`backtest/outputs/wf_relative_strength_rerun3/`](../../backtest/outputs/wf_relative_strength_rerun3);
reproduce with `cd backtest && python3 wf_relative_strength.py --out
outputs/wf_relative_strength_rerun3`, or run this file with `python3 backtest/pipeline/run.py
strategies/relative_strength_vs_index/strategy.py --universe nifty500 --mode both`.

> It clears the index by six points and loses to `momentum_low_volatility` by ten. The
> volatility screen, not the momentum, is where that gap lives.
