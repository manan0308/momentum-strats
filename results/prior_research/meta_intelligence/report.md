# Pole Base + Prebreak Intelligence Research

Walk-forward meta-model. Each test quarter is scored using only prior trades.

## Portfolio Tests

| label | plans | executed | rejected | net_pct | win_rate_pct | profit_factor | max_dd_pct | avg_net_r |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_same_oos_period | 322 | 291 | 31 | 43.83 | 50.52 | 1.34 | -13.09 | 0.16 |
| model_pred_r_gt_0 | 262 | 245 | 17 | 28.08 | 49.80 | 1.27 | -12.01 | 0.13 |
| model_top_50pct_each_q | 165 | 163 | 2 | 26.62 | 52.76 | 1.42 | -8.94 | 0.18 |
| model_top_40pct_each_q | 131 | 130 | 1 | 20.04 | 52.31 | 1.45 | -6.50 | 0.17 |
| model_top_30pct_each_q | 101 | 100 | 1 | 27.39 | 56.00 | 1.91 | -4.45 | 0.30 |

## OOS Year Breakdown

| exit_year | plans | selected | avg_pred_r | avg_real_r | win_rate |
| --- | --- | --- | --- | --- | --- |
| 2022 | 24 | 24 | 0.392 | -0.152 | 0.375 |
| 2023 | 110 | 87 | 0.178 | 0.384 | 0.600 |
| 2024 | 114 | 100 | 0.232 | 0.122 | 0.491 |
| 2025 | 43 | 34 | 0.185 | -0.111 | 0.395 |
| 2026 | 31 | 17 | 0.048 | 0.098 | 0.419 |

## Top Model Features

| feature | importance |
| --- | --- |
| day_change_pct | 0.1365 |
| breadth200 | 0.1190 |
| volume_vs20 | 0.1134 |
| market_cap_cr | 0.1009 |
| breadth50 | 0.0797 |
| signal_close_to_entry_pct | 0.0687 |
| median_ret20 | 0.0675 |
| breadth20 | 0.0661 |
| close_location | 0.0656 |
| upper_wick_pct | 0.0612 |
| rank_score | 0.0541 |
| risk_pct | 0.0424 |
| score | 0.0117 |
| stop_source_structure | 0.0081 |
| stop_source_fractal | 0.0047 |
| strategy_pole_base+prebreak_watch+short_reversal | 0.0002 |
| strategy_pole_base+prebreak_watch | 0.0002 |
