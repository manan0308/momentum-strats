# kaufman_adaptive_swing

> **Current clean G15 result (2012-01-02 → 2026-07-24):** Top 500
> **7.9096% CAGR / 0.4638 Sharpe / −64.4113% MaxDD**; Top 750 **6.2899% /
> 0.3851 / −62.8193%**; Top 1,000 **4.6115% / 0.3145 / −76.9401%**.
> All three are fold-causal, research-selected strict-v2 estimates from one
> continuous OOS book on the final integrated generation.

> **Continuity migration complete:** the driver composes selected entry/exit panels by
> effective date and simulates one uninterrupted position book. The `rerun3` link below is
> retained as legacy-v1 evidence. G14 is a frozen pre-integration baseline; the clean G15
> estimates above are the current comparable record.

> **Driver:** `backtest/wf_swing_methods.py --method kaufman` · **Runs:** [`wf_swingm_kaufman_leaderboard_rerun3/`](../../backtest/outputs/wf_swingm_kaufman_leaderboard_rerun3) · **Report:** [`SWING_METHODS_BLIND_REPORT.md`](../../results/reports/SWING_METHODS_BLIND_REPORT.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape B — an honest runner, not a drop-in.** The exit is a *ratcheting* level: a Kaufman
swing exits when the close falls `pct` below the highest point reached since the upswing
began, and that reference moves up on every new high inside the trade. The drop-in event
contract asks `signal()` for one `stop` price fixed at signal time and the engine never moves
it, so a drop-in would exit on a level set weeks earlier — a different strategy that happens to
enter on the same days. The entry is stateful in the same way (whether today is an entry
depends on whether the swing is currently up or down, which depends on every prior bar), which
is why `strat_kaufman.build` works on the whole panel at once and returns paired entry/exit
masks. `backtest/wf_swing_methods.py` also asserts the on-disk identity of every strategy
module it imports; `strategy.py` calls the study rather than copying it.

Swing method 1: track a percentage swing chart on closes. While the swing is down, remember
the lowest close — when the close rebounds `pct` above it the swing turns up and that session
is an entry. While it is up, remember the highest close — when the close falls `pct` below it
the swing turns down and that session is an exit. No trend filter, no volume condition, no
target; ten slots at 10% of NAV each. The final-v2 fold-causal, research-selected walk-forward
estimate for 2017-01-02 → 2026-07-24 is **3.46% CAGR / 0.271 Sharpe / −60.31% MaxDD** over
1,300 trades (`outputs/wf_swingm_kaufman_catalog-final-v2-20260810`). The earlier **4.10% /
0.299 / −61.78%** fold-restart result remains at
[`backtest/outputs/wf_swingm_kaufman_leaderboard_rerun3/`](../../backtest/outputs/wf_swingm_kaufman_leaderboard_rerun3);
reproduce with `python3 strategies/kaufman_adaptive_swing/strategy.py`, which runs `cd
backtest && python3 wf_swing_methods.py --method kaufman --costs leaderboard --out
outputs/wf_swingm_kaufman_leaderboard`.

> **Under a third of the index, with a roughly 60% drawdown.** And the
> warning sign: fold-causal parameter selection chose `pct = 0.08` in all ten folds, which is the *edge* of
> the grid. The gradient pointed off the grid the whole way, so the published figure is a
> boundary rather than an optimum.
