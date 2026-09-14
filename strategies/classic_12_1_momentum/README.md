# classic_12_1_momentum

> **Driver:** `backtest/wf_momentum_pit.py` · **Runs:** [`wf_momentum_pit_rerun3/`](../../backtest/outputs/wf_momentum_pit_rerun3) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape A — a real drop-in**, `kind="rank"`: `strategy.py` returns a score per symbol and the
engine takes the top `top_n` and equal-weights them, which is exactly how
`backtest/wf_momentum_pit.py` runs it. The scorer itself is imported from
`backtest/builtin_strategies.py::momentum_rank_fn`.

Every month end, score each eligible name by its plain trailing total return over `lookback`
sessions (`close[t] / close[t - lookback] - 1`), drop anything not strictly positive — a
long-only momentum book does not buy things that have fallen — and hold the top `top_n`
equally weighted. No skip month, no volatility screen, no trend gate: it is the plainest rule
in the repo and it is here because it clears the index anyway. Its fold-causal,
research-selected walk-forward estimate over ten folds from 2017-01-02 to 2026-07-24 returned
**21.10% CAGR / 0.919 Sharpe / −51.63% MaxDD** against
NIFTY500's 13.21% / 0.86 / −38.3%, proven by
[`backtest/outputs/wf_momentum_pit_rerun3/`](../../backtest/outputs/wf_momentum_pit_rerun3).
Reproduce with `cd backtest && python3 wf_momentum_pit.py --out outputs/wf_momentum_pit_rerun3`,
or run this file with `python3 backtest/pipeline/run.py
strategies/classic_12_1_momentum/strategy.py --universe nifty500 --mode both`.

> It buys its eight extra points of return with thirteen extra points of drawdown, and the
> era study found it had little-to-no edge over the index on 2000-2016 (11.9% vs 10.4%).
