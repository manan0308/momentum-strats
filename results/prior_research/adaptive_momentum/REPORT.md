# Adaptive Momentum Scanner

## Verdict

No validated upgrade yet: the model selected only from 2025 did not beat the simple 252-day Sharpe baseline in untouched 2026.

The best-looking 2026 model is reported as a post-hoc research candidate, not promoted to production.

## OOS comparison

| model | split | weeks | total_return | annualized_return | annualized_volatility | sharpe_zero_rf | max_drawdown | positive_weeks | average_turnover |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| slow_momentum_fast_confirmation | oos_2026 | 27 | 0.219 | 0.464 | 0.210 | 1.922 | -0.099 | 0.630 | 0.223 |
| risk_adjusted_multi_horizon | oos_2026 | 27 | 0.214 | 0.454 | 0.211 | 1.881 | -0.105 | 0.593 | 0.157 |
| baseline_sharpe252 | oos_2026 | 27 | 0.188 | 0.394 | 0.199 | 1.772 | -0.104 | 0.630 | 0.183 |
| dual_horizon_quality | oos_2026 | 27 | 0.186 | 0.388 | 0.207 | 1.691 | -0.100 | 0.630 | 0.226 |
| robust_training_ensemble | oos_2026 | 27 | 0.165 | 0.341 | 0.201 | 1.559 | -0.107 | 0.593 | 0.185 |
| low_risk_persistent_momentum | oos_2026 | 27 | 0.149 | 0.307 | 0.195 | 1.468 | -0.120 | 0.593 | 0.175 |
| balanced_relative_strength | oos_2026 | 27 | 0.140 | 0.286 | 0.209 | 1.306 | -0.104 | 0.593 | 0.205 |

Selected from training: **low_risk_persistent_momentum**.
Best post-hoc 2026 candidate: **slow_momentum_fast_confirmation**.

## Latest selected-model ranking

| rank | symbol | score |
| --- | --- | --- |
| 1.000 | GRANULES | 0.947 |
| 2.000 | LAURUSLABS | 0.945 |
| 3.000 | BHARATFORG | 0.944 |
| 4.000 | ANANDRATHI | 0.943 |
| 5.000 | JBCHEPHARM | 0.939 |
| 6.000 | FEDERALBNK | 0.937 |
| 7.000 | ACUTAAS | 0.923 |
| 8.000 | HONASA | 0.918 |
| 9.000 | TORNTPHARM | 0.916 |
| 10.000 | WELCORP | 0.913 |
| 11.000 | SYRMA | 0.912 |
| 12.000 | NAVINFLUOR | 0.912 |
| 13.000 | AUROPHARMA | 0.910 |
| 14.000 | CUPID | 0.908 |
| 15.000 | SANSERA | 0.908 |

Execution assumptions: Thursday-close information, next effective session open, equal weight, and 15 bps one-way turnover cost.
