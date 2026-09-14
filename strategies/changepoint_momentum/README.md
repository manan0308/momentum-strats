# changepoint_momentum

> **Current clean G15 result (2012-01-02 → 2026-07-24):** Top 500
> **21.6287% CAGR / 0.9186 Sharpe / −56.6133% MaxDD**; Top 750 **20.6871% /
> 0.8800 / −58.0905%**; Top 1,000 **21.1282% / 0.9048 / −58.3545%**.
> All three are fold-causal, research-selected strict-v2 estimates on the final
> integrated generation. The older PIT and G14 results below are historical context.

> **Driver:** `backtest/wf_csmom_variants.py --family cpd_lite` · **Runs:** [`wf_cpd_lite_rerun3/`](../../backtest/outputs/wf_cpd_lite_rerun3) · [`dropin_cpd_lite_nifty500_wf/`](../../backtest/outputs/dropin_cpd_lite_nifty500_wf) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `compute_features` and `cpd_lite_weights`
from `backtest/wf_csmom_variants.py` rather than restating them.

Every month end, score each eligible name for 12-1 momentum and for a 63-day changepoint
severity — a `tanh` of how far the recent mean daily return has moved from the older one, in
pooled standard deviations — then drop every name whose severity sits above the
cross-sectional `cpd_quantile` and hold the top `top_n` of what remains by momentum, equal
weight. The threshold is cross-sectional rather than absolute on purpose: the score's scale
moves with the volatility regime, so a fixed cut chosen on 2014-2016 would fire on a
different fraction of 2021 by construction. Its fold-causal, research-selected walk-forward
estimate for 2017-01-02 → 2026-07-24 returned
**21.69% CAGR / 1.020 Sharpe / −46.59% MaxDD**, clearing NIFTY500 on both axes, proven by
[`backtest/outputs/wf_cpd_lite_rerun3/`](../../backtest/outputs/wf_cpd_lite_rerun3) — and
this file's own walk-forward reproduces all three to four decimals with identical fold-by-fold
choices ([`backtest/outputs/dropin_cpd_lite_nifty500_wf/`](../../backtest/outputs/dropin_cpd_lite_nifty500_wf)).
Reproduce the study with `cd backtest && python3 wf_csmom_variants.py --family cpd_lite --out
outputs/wf_cpd_lite_rerun3`, or this file with `python3 backtest/pipeline/run.py
strategies/changepoint_momentum/strategy.py --universe nifty500 --mode walkforward`.
