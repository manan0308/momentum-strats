# champion_blend_lowvol_gold

> **Frozen pre-min-history G14 fixed-comparator diagnostics (2012-01-02 → 2026-07-24):** Top
> 500 equity sleeve **17.74% CAGR / 1.38 Sharpe / −26.75% MaxDD**; Top 750
> **17.93% / 1.43 / −25.42%**; Top 1,000 **18.37% / 1.45 / −25.42%**. Each is
> a strict-v2 but **quote-ineligible fixed 60/40 comparator**—not a nested
> walk-forward allocation. The clean G15 equity sleeves now exist, but no replacement
> fixed-comparator artifact has been published. The genuinely nested G16 Top-500
> replacement is complete at **20.4612% CAGR / 1.1512 Sharpe / −42.9537% MaxDD**.
> It selected 0% gold in 14 of 15 folds and 20% only in the partial 2026 fold, so it
> rejects the fixed 40% weight as fold-causal evidence. The older fixed blend below is
> historical context; the G16 result is research-selected, not untouched.

> **Driver:** `backtest/combine/combine.py`, blending `wf_mom_lowvol` with GOLDBEES at 0.4 · **Runs:** [`blend_momlowvol_gold40_rerun3/`](../../backtest/outputs/blend_momlowvol_gold40_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape B — an honest runner, not a drop-in.** A drop-in covers one book over one universe;
[`PIPELINE.md`](../../results/record/provenance/PIPELINE.md) §6 excludes both multi-sleeve
blends (that is `backtest/combine/`'s job) and any instrument outside the universe — and
GOLDBEES is outside it, because `view.eligible` *is* the universe and `build()` cannot reach
past it. A drop-in here would silently drop 40% of the portfolio. `strategy.py` is therefore
a thin `argparse` CLI over the blender that produced the published run.

Hold 60% of the portfolio in the walk-forward NAV of `momentum_low_volatility` and 40% in
GOLDBEES, rebalanced back to those weights monthly at 10 bps; nothing is timed. This is a
**fixed research-selected comparator, not a fold-causal jointly selected blend**: the 40%
weight was fixed by hand over the whole
2017-01-02 → 2026-07-24 window. It returned **25.24% CAGR / 1.769 Sharpe /
−24.58% MaxDD** — the highest Sharpe and the second-smallest drawdown of any row in the repo
— proven by
[`backtest/outputs/blend_momlowvol_gold40_rerun3/`](../../backtest/outputs/blend_momlowvol_gold40_rerun3)
(identical to the pre-repair `blend_momlowvol_gold40`). Reproduce with `python3
strategies/champion_blend_lowvol_gold/strategy.py --legacy-fixed-comparator`, which runs `cd backtest && python3
combine/combine.py --component "MOMLOWVOL:outputs/wf_mom_lowvol:0.6" --component
"GOLD:index:ETF_GOLDBEES:0.4" --rebalance monthly --cost-bps 10 --out
outputs/blend_momlowvol_gold40 --allow-legacy-components`. The resulting
summary/config explicitly records `explicit-legacy-override`; this reproduces a
historical comparator and cannot be cited as strict-v2 upstream evidence.

For a corrected v2 publication, pass `--equity-sleeve` pointing at the freshly
published v2 momentum-low-volatility run. Reproducing the labelled historical
fixed-40 comparator requires the explicit `--legacy-fixed-comparator` flag, so
the legacy source can never be selected silently. The runner stages the complete
blend in a sibling directory, verifies the combiner's strict-v2 manifest, and
only then atomically replaces `--out`.

> Three caveats, all real: the 40% was not selected before each test fold; this is a NAV-level
> combine of two finished curves rather than a joint replay of the underlying orders; and gold
> returned 17.34% at a 1.10 Sharpe over this window, which is one regime for the diversifying
> asset and something no walk-forward can test. The combiner does let the weights drift and
> charges the monthly rebalances; there is no uncharged daily drift correction. The 60% is an
> allocation to the equity sleeve's NAV, including any cash already inside that sleeve, not a
> promise of 60% look-through stock exposure on every day.
