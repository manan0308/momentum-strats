# momentum_low_volatility

> **Current clean G15 result (2012-01-02 → 2026-07-24):** Top 500
> **20.9588% CAGR / 1.1747 Sharpe / −40.2107% MaxDD**; Top 750 **21.5950% /
> 1.2335 / −39.5469%**; Top 1,000 **22.2557% / 1.2566 / −39.5377%**.
> All three are fold-causal, research-selected strict-v2 estimates on the final
> integrated generation. The older PIT champion claim and G14 results below are historical.

> **Driver:** `backtest/wf_csmom_variants.py --family mom_lowvol` · **Runs:** [`wf_mom_lowvol_rerun3/`](../../backtest/outputs/wf_mom_lowvol_rerun3) · [`dropin_mom_lowvol_nifty500_wf/`](../../backtest/outputs/dropin_mom_lowvol_nifty500_wf) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` satisfies the `META` + `build(view, params)`
contract in [`../../results/record/provenance/PIPELINE.md`](../../results/record/provenance/PIPELINE.md).

Every month end, score the eligible names by 12-1 momentum (`close[t-21] / close[t-252] - 1`
— the last month is skipped because short-horizon reversal contaminates it), measure each
name's 63-day realised volatility, throw away the noisy half (or the noisy two-thirds) of the
universe, and hold the top `top_n` survivors by momentum at an equal `1 / top_n` each; a book
that comes up short stays under-invested rather than quietly concentrating. Its fold-causal,
research-selected estimate over ten 12-month walk-forward folds from 2017-01-02 to 2026-07-24
returned **28.89% CAGR /
1.438 Sharpe / −35.64% MaxDD** — the best honest equity row in this repo, against NIFTY500's
13.21% / 0.86 / −38.3% — proven by
[`backtest/outputs/wf_mom_lowvol_rerun3/`](../../backtest/outputs/wf_mom_lowvol_rerun3)
(bit-identical to the pre-repair `wf_mom_lowvol`, because the PIT package is a frozen
snapshot the corporate-action repair does not reach), and this file's own walk-forward
reproduces it to four decimals in
[`backtest/outputs/dropin_mom_lowvol_nifty500_wf/`](../../backtest/outputs/dropin_mom_lowvol_nifty500_wf).
Reproduce the study run with `cd backtest && python3 wf_csmom_variants.py --family mom_lowvol
--out outputs/wf_mom_lowvol_rerun3`, or this file with `python3 backtest/pipeline/run.py
strategies/momentum_low_volatility/strategy.py --universe nifty500 --mode walkforward`.

> The era study is the caveat that matters: on 2000-2016 this rule earned 14.2% against the
> index's 10.4% at no better Sharpe. It won the last decade; it did not win the one before.
