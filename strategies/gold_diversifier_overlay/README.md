# gold_diversifier_overlay

> **Driver:** `backtest/wf_gold_overlay.py` · **Runs:** [`wf_gold_overlay_rerun3/`](../../backtest/outputs/wf_gold_overlay_rerun3) · [`wf_gold_overlay_ext_rerun3/`](../../backtest/outputs/wf_gold_overlay_ext_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape B — an honest runner, not a drop-in.**
[`PIPELINE.md`](../../results/record/provenance/PIPELINE.md) §6 names this exact case as
something the contract cannot express: "anything needing an instrument outside the universe
(the gold ETF overlay, for instance). `view.eligible` is the universe; a strategy cannot reach
past it." The study gets GOLDBEES in through `wf_family.build_context`'s `extra_frames` hook,
which a drop-in has no access to; a `build()` returning only the equity leg would be the
keep-winners rotation, correctly costed and completely mislabelled. `strategy.py` is a thin
`argparse` CLI over the real driver.

Freeze the equity book at the combination `wf_rotate3`'s walk-forward chose in all ten folds
(`keep_rank=40, max_keep=5, book=10`), put `gold_w` of the portfolio in GOLDBEES and split the
rest equally across the ten equity names, and let the walk-forward search only `gold_w` — with
`0.0` in the grid, so a fold that thinks gold does not pay can say so. Its fold-causal,
research-selected walk-forward estimate for 2017-01-02 → 2026-07-24 is
**16.96% CAGR / 1.221 Sharpe / −25.52% MaxDD**, proven by
[`backtest/outputs/wf_gold_overlay_rerun3/`](../../backtest/outputs/wf_gold_overlay_rerun3);
reproduce with `python3 strategies/gold_diversifier_overlay/strategy.py`, which runs `cd
backtest && python3 wf_gold_overlay.py --grid gold_w=0.0,0.2,0.3,0.4 --out
outputs/wf_gold_overlay`.

> **What the overlay bought, stated plainly:** against the ungated rotation (18.48% / 0.97 /
> −37.6%) it costs a point and a half of CAGR and buys twelve points of drawdown and a
> quarter of a Sharpe. Whether that is worth taking is a risk preference, not a finding. The
> `--extended` grid (`wf_gold_overlay_ext`, 17.43% / 1.247 / −25.52%) confirmed the optimum
> is interior rather than at a grid edge; the `--fixed 0.0` control reproduces `wf_rotate3`
> exactly (18.4843%), which is the check that the overlay machinery is not altering the
> equity leg. And gold returned 17.34% at a 1.10 Sharpe over this window — the whole
> research-selected span is one regime for the diversifying asset.
