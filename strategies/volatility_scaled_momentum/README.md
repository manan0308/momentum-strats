# volatility_scaled_momentum

> **Current clean G15 result (2012-01-02 → 2026-07-24):** Top 500
> **20.1807% CAGR / 0.8830 Sharpe / −58.3072% MaxDD**; Top 750 **20.1159% /
> 0.8806 / −64.0522%**; Top 1,000 **19.8470% / 0.8778 / −64.1761%**.
> All three are fold-causal, research-selected strict-v2 estimates on the final
> integrated generation. The older PIT and G14 results below are historical context.

> **Driver:** `backtest/wf_csmom_variants.py --family csmom_volscaled` · **Runs:** [`wf_csmom_volscaled_rerun3/`](../../backtest/outputs/wf_csmom_volscaled_rerun3) · [`dropin_csmom_volscaled_nifty500_wf/`](../../backtest/outputs/dropin_csmom_volscaled_nifty500_wf) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `compute_features` and
`csmom_volscaled_weights` straight out of `backtest/wf_csmom_variants.py` rather than
restating them, so it cannot drift from the published number.

Every month end, take the top `top_n` eligible names by 12-1 momentum and weight them
proportional to `1 / (63-day realised volatility)` instead of equally — the calmest name in
the book gets the most money — normalised to sum to one and capped at 15% in any single name,
because at `top_n = 15` an uncapped inverse-vol tilt puts a fifth of the portfolio in one
stock. Its fold-causal, research-selected walk-forward estimate over ten folds from
2017-01-02 to 2026-07-24 returned **23.20% CAGR /
1.124 Sharpe / −41.72% MaxDD**, beating plain cross-sectional momentum on both axes, proven
by [`backtest/outputs/wf_csmom_volscaled_rerun3/`](../../backtest/outputs/wf_csmom_volscaled_rerun3).
This file's own walk-forward reproduces those three numbers exactly, with the same parameter
chosen in all ten folds
([`backtest/outputs/dropin_csmom_volscaled_nifty500_wf/`](../../backtest/outputs/dropin_csmom_volscaled_nifty500_wf)).
Reproduce the study with `cd backtest && python3 wf_csmom_variants.py --family csmom_volscaled
--out outputs/wf_csmom_volscaled_rerun3`, or this file with `python3
backtest/pipeline/run.py strategies/volatility_scaled_momentum/strategy.py --universe
nifty500 --mode walkforward`.
