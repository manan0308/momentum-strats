# Constrained anchored-residual ML — G15 clean Top-1000

**Verdict: reject the ML challenger.** No learned model established a robust
after-cost advantage over the static or simple momentum controls. This remains
fold-causal, research-selected evidence through 2026-07-24, never an untouched
holdout result.

The equity input is the strict-v2 G15 clean Top-1000 Momentum Low-Volatility
walk-forward sleeve. Gold and benchmark prices are loaded from the same
immutable canonical data generation. The study fails closed if the sleeve's
generation, manifest or research cutoff differs from the process-bound index
generation.

All books begin at 60% equity / 40% gold, decide monthly, execute next session,
and pay 10 bps one-way turnover costs. Learned models retrain yearly on an
expanding window with a full 12-month label embargo and can tilt only plus or
minus 10 percentage points from the anchor. Results are also stressed at 50
bps.

| Book | CAGR | Sharpe | Max drawdown | Turnover/year | Sharpe at 50 bps |
|---|---:|---:|---:|---:|---:|
| 12-month relative-momentum rule | 23.39% | **1.579** | **-22.79%** | 0.74x | 1.558 |
| Logistic residual | **23.59%** | 1.579 | -28.14% | 0.55x | 1.564 |
| Histogram gradient boosting residual | 22.95% | 1.577 | -26.75% | 0.83x | 1.553 |
| Static 60/40 control | 21.92% | 1.575 | -25.47% | **0.37x** | **1.564** |
| Ridge residual, designated primary | 23.01% | 1.560 | -28.14% | 0.57x | 1.544 |

The designated primary ridge model lost 0.015 Sharpe to static 60/40 and had a
worse drawdown. Logistic beat static by only 0.004 Sharpe at 10 bps, lost that
advantage at 50 bps, and had a 2.67 percentage-point worse drawdown. Histogram
gradient boosting also lost at the cost stress. The simple 12-month rule had
the best 10-bps Sharpe and drawdown, but its edge is extremely small and remains
research-selected.

Reproduce with Python 3.12:

```bash
cd backtest/studies/ml_anchored_residual
python3.12 tests.py
python3.12 run.py
```

Strict-v2 result directory:
`backtest/outputs/wf_ml_anchored_residual_top1000_g15_clean/`.
