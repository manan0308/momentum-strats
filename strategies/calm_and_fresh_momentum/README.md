# calm_and_fresh_momentum

> **Current clean G15 result (2012-01-02 → 2026-07-24):** Top 500
> **24.8989% CAGR / 1.0981 Sharpe / −40.0292% MaxDD**; Top 750 **23.8714% /
> 1.0395 / −44.0993%**; Top 1,000 **26.5055% / 1.1196 / −42.6612%**.
> All three are fold-causal, research-selected strict-v2 estimates on the final
> integrated generation. The older PIT and G14 results below are historical context.

> **Driver:** `backtest/wf_calm_fresh.py` · **Runs:** [`wf_calm_fresh_rerun3/`](../../backtest/outputs/wf_calm_fresh_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in.** `strategy.py` imports `calm_section` and `calm_fresh_weight_fn`
from `backtest/wf_calm_fresh.py`.

Every month end, score the eligible names with the same trend / RSI / 52-week-high composite
the keep-winners rotation uses, and buy the top `n` outright, equal weight — no incumbency,
whatever was held last month has no claim on this month's book. `gate_strict` switches the
52-week-high leg of the qualifying gate on or off; strict is the variant that reproduces
`rotate3_score` exactly, which the study asserts on sampled dates. A short book leaves the
balance in cash. The fold-causal, research-selected walk-forward estimate for
2017-01-02 → 2026-07-24 is **16.47% CAGR / 0.952 Sharpe / −38.34%
MaxDD**, proven by [`backtest/outputs/wf_calm_fresh_rerun3/`](../../backtest/outputs/wf_calm_fresh_rerun3);
reproduce with `cd backtest && python3 wf_calm_fresh.py --out outputs/wf_calm_fresh_rerun3`,
or run this file with `python3 backtest/pipeline/run.py
strategies/calm_and_fresh_momentum/strategy.py --universe nifty500 --mode both`.

> **The number moved, slightly.** `MASTER_TABLE_ALL_STRATEGIES.md` quotes 16.45% / 0.95,
> which is the pre-repair `wf_calm_fresh` (16.4455 / 0.9507). The `_rerun3` twin on the
> corporate-action-repaired panel reads 16.4676 / 0.9518. This is the only PIT Nifty-500 row
> in the keep-list that did not re-run bit-identical; the difference is 0.02 pp and changes
> nothing, but the figure above is the one on disk in the run dir cited.
>
> **And the honesty gap:** this rule was rank-1 in four consecutive financial-year holdouts.
> Its fold-causal estimate merely matches the index (16.47% against NIFTY500's 13.21%, and below
> NIFTY_MIDCAP150's 17.70%). The holdout ranking did not survive.
