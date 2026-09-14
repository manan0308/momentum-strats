# FABLE15 + GOLD overlay sweep

- Window: **2020-07-01 .. 2026-07-10** (identical for every row)
- Rebalance: **monthly**, cost **10.0 bps** per side on traded notional
- Late start allowed: **False**

| Overlay % | CAGR % | Sharpe | Sortino | MaxDD % | Calmar | AnnVol % | TotalRet % | Cost % |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 42.68 | 1.63 | 2.23 | -38.60 | 1.11 | 23.99 | 750.82 | 0.00 |
| 5 | 41.73 | 1.67 | 2.29 | -36.27 | 1.15 | 22.83 | 717.22 | 0.05 |
| 10 | 40.75 | 1.71 | 2.35 | -33.88 | 1.20 | 21.72 | 683.61 | 0.10 |
| 15 | 39.73 | 1.75 | 2.41 | -31.57 | 1.26 | 20.65 | 650.08 | 0.15 |
| 20 | 38.68 | 1.79 | 2.48 | -29.24 | 1.32 | 19.63 | 616.77 | 0.18 |
| 25 | 37.60 | 1.83 | 2.54 | -26.86 | 1.40 | 18.68 | 583.77 | 0.21 |
| 30 | 36.49 | 1.86 | 2.59 | -24.43 | 1.49 | 17.79 | 551.17 | 0.24 |
| 35 | 35.35 | 1.89 | 2.64 | -21.94 | 1.61 | 16.98 | 519.08 | 0.26 |
| 40 | 34.18 | 1.92 | 2.68 | -19.39 | 1.76 | 16.26 | 487.57 | 0.28 |
| 45 | 32.98 | 1.93 | 2.71 | -17.16 | 1.92 | 15.65 | 456.71 | 0.28 |
| 50 | 31.76 | 1.92 | 2.72 | -16.20 | 1.96 | 15.15 | 426.58 | 0.29 |

## Read-out

- Baseline (0% overlay): CAGR 42.68%, Sharpe 1.63, MaxDD -38.60%
- Best CAGR: 0% overlay (42.68%)
- Best Sharpe: 45% overlay (1.93)
- Best Calmar: 50% overlay (1.96)
- Shallowest drawdown: 50% overlay (-16.20%)

In-sample on one overlay asset over one window — treat a Sharpe/Calmar improvement as a hypothesis, not a result.
