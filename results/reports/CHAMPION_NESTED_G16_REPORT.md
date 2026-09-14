# Jointly nested Momentum Low-Volatility plus gold — G16 Top-500

**Verdict: the fixed 40% gold allocation does not survive joint fold-causal selection.**
Fourteen of 15 expanding walk-forward folds selected 0% gold. Only the partial 2026
fold selected 20% gold.

The study jointly selects `top_n`, `vol_split` and `gold_w` from each fold's training
prefix, then executes the selected schedule as one continuous out-of-sample book. It uses
the final canonical data generation, Groww costs and 5 bps slippage. This is a
fold-causal, research-selected estimate; the repeatedly inspected period is not an
untouched holdout.

| Window | CAGR | Sharpe | Max drawdown |
|---|---:|---:|---:|
| 2012-01-02 through 2026-07-24 | **20.4612%** | **1.1512** | **-42.9537%** |
| 2020-07-01 through 2026-07-24 subslice | **31.1449%** | **1.5269** | **-25.9248%** |

The recent subslice is descriptive only; it was not preregistered and must not replace
the full-window result.

## Validation and provenance

- Output: `backtest/outputs/canonical_g16_champion_nested_parallel_top500_wf_2012_2026`
- Contract: strict-v2 `study_aggregate`; independent validation returned zero errors and
  zero warnings.
- Execution: `continuous-live`.
- Universe: Top 500.
- Data generation: `20260812T115652.406683Z-cc4c723088b1`.
- Data manifest SHA-256:
  `20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf`.
- Successful detached Modal app: `ap-ng6wU6cQoilJRfcoq6pRnw`.

The earlier attached app `ap-rwkRqkhjTf4ouY270loIIt` was cancelled when the local client
reached its three-hour session cap. Atomic publication left no partial artifact, so it
contributes no metric.
