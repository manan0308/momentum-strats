# Master Results Table - Columbia Momentum

All books are **long-only Indian cash equity** on the **point-in-time Nifty-500** universe (survivorship-clean, PIT membership) unless flagged otherwise. Signals are one-day-shifted (no lookahead).

**Net of cost:** groups A-E and G use the shared Groww delivery model (~13.2 bps per unit turnover). Group F (ML) is net at 11 bps as specified. Group H benchmarks are **gross** (no costs).

**Columns.** Period = actual first tradeable year to last. TotalRet% = absolute cumulative return over the full period. CAGR%, Sharpe, MaxDD% and Turnover are full-period; Turnover is annualised one-way book turnover (0.5*sum|dExposure| / gross, x252), comparable across vol-scaled and weight books. The 2024 / 2025 / 2026 cells show `calendar return % / Sharpe`. 2026 is YTD to 2026-07-01 for strategies and to 2026-04-24 for benchmarks (TRI data end). Returns 1 dp, Sharpe 2 dp. Each section is sorted by full-period Sharpe.

## A. Paper set - vol-scaled, long-only-clip mode

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MACD | D | (2014-2026) | 50.2 | 3.4 | 1.39 | -4.6 | 7.26 | 3.4% / 1.19 | -0.5% / -0.30 | 0.0% / 0.02 |
| MACD | W | (2014-2026) | 50.0 | 3.4 | 1.37 | -5.0 | 7.61 | 3.5% / 1.20 | -0.4% / -0.23 | -0.1% / -0.10 |
| Int_w0.5 | W | (2014-2026) | 50.3 | 3.4 | 1.28 | -5.6 | 17.16 | 3.8% / 1.11 | -1.0% / -0.52 | -0.9% / -0.72 |
| MACD | M | (2014-2026) | 46.0 | 3.2 | 1.26 | -6.9 | 6.43 | 3.6% / 1.19 | -0.4% / -0.23 | -0.5% / -0.47 |
| TSMOM | W | (2014-2026) | 88.6 | 5.3 | 1.18 | -9.3 | 5.28 | 7.2% / 1.14 | -1.4% / -0.38 | -0.2% / -0.08 |
| Int_w0.5 | M | (2014-2026) | 47.5 | 3.2 | 1.15 | -5.8 | 10.18 | 3.9% / 1.07 | -0.1% / -0.05 | -1.4% / -0.98 |
| MACD | Q | (2014-2026) | 41.1 | 2.9 | 1.15 | -5.2 | 5.03 | 2.8% / 0.89 | -0.9% / -0.51 | -0.9% / -0.93 |
| TSMOM | D | (2014-2026) | 84.1 | 5.1 | 1.15 | -9.5 | 8.36 | 7.1% / 1.13 | -1.4% / -0.39 | -0.2% / -0.08 |
| Int_w0.5 | D | (2014-2026) | 42.4 | 2.9 | 1.13 | -5.3 | 33.19 | 3.1% / 0.91 | -0.8% / -0.44 | -1.0% / -0.85 |
| TSMOM | M | (2014-2026) | 83.8 | 5.1 | 1.11 | -11.8 | 3.81 | 7.2% / 1.13 | -1.4% / -0.34 | -0.4% / -0.17 |
| Int_w0.5 | Q | (2014-2026) | 44.3 | 3.1 | 1.05 | -6.9 | 5.58 | 3.7% / 0.94 | 0.1% / 0.06 | -1.2% / -1.25 |
| TSMOM | Q | (2014-2026) | 78.4 | 4.9 | 1.05 | -11.5 | 3.23 | 7.0% / 1.08 | -0.9% / -0.19 | -0.1% / -0.01 |

## B. Paper set - fully-invested mode

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MACD | W | (2014-2026) | 938.4 | 21.2 | 1.18 | -41.9 | 5.95 | 26.3% / 1.37 | -4.2% / -0.18 | 6.6% / 0.79 |
| MACD | M | (2014-2026) | 793.9 | 19.7 | 1.11 | -43.1 | 4.09 | 25.5% / 1.35 | -3.3% / -0.12 | 5.3% / 0.65 |
| TSMOM | M | (2014-2026) | 760.8 | 19.3 | 1.10 | -43.1 | 2.14 | 24.5% / 1.32 | 0.1% / 0.09 | 5.2% / 0.62 |
| TSMOM | W | (2014-2026) | 750.5 | 19.2 | 1.09 | -43.8 | 4.40 | 24.5% / 1.32 | -0.7% / 0.04 | 5.1% / 0.61 |
| TSMOM | Q | (2014-2026) | 731.7 | 19.0 | 1.09 | -43.0 | 1.24 | 23.7% / 1.29 | -1.1% / 0.03 | 4.7% / 0.57 |
| MACD | Q | (2014-2026) | 683.2 | 18.4 | 1.05 | -38.0 | 2.27 | 20.5% / 1.16 | -5.8% / -0.26 | 2.7% / 0.39 |

## C. Alpha sleeves

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mom_lowvol vol-scaled | W | (2014-2026) | 353.8 | 13.2 | 1.58 | -15.9 | 12.79 | 13.8% / 1.40 | 3.0% / 0.40 | 1.5% / 0.35 |
| mom_lowvol vol-scaled | M | (2014-2026) | 315.6 | 12.4 | 1.52 | -16.3 | 7.54 | 15.8% / 1.58 | 2.4% / 0.34 | -1.0% / -0.15 |
| mom_lowvol vol-scaled | Q | (2014-2026) | 294.3 | 12.1 | 1.48 | -16.7 | 5.27 | 20.0% / 2.04 | -1.0% / -0.10 | -2.5% / -0.47 |
| mom_lowvol EW | Q | (2014-2026) | 1595.8 | 26.6 | 1.43 | -37.3 | 2.95 | 49.5% / 2.07 | -1.1% / 0.01 | -0.7% / 0.03 |
| mom_lowvol EW | M | (2014-2026) | 1474.5 | 25.4 | 1.41 | -37.2 | 5.72 | 38.2% / 1.68 | 3.9% / 0.32 | 1.4% / 0.25 |
| mom_lowvol EW | W | (2014-2026) | 1409.1 | 25.0 | 1.39 | -35.3 | 12.62 | 26.9% / 1.28 | 2.4% / 0.23 | 5.0% / 0.60 |
| fifty_two_week_high vol-scaled | M | (2014-2026) | 192.3 | 9.2 | 1.26 | -14.9 | 9.10 | 9.1% / 1.23 | 1.9% / 0.29 | -0.8% / -0.14 |
| trend_quality vol-scaled | W | (2014-2026) | 35.9 | 2.6 | 1.14 | -4.5 | 7.57 | 3.5% / 1.12 | -0.9% / -0.59 | -0.2% / -0.19 |
| mom_lowvol EW | D | (2014-2026) | 774.8 | 19.5 | 1.13 | -35.7 | 27.55 | 20.7% / 1.07 | -0.2% / 0.07 | 4.3% / 0.53 |
| csmom_rank top-50 EW | W | (2014-2026) | 1403.6 | 24.9 | 1.13 | -43.2 | 6.54 | 31.4% / 1.15 | -2.8% / -0.02 | 12.3% / 1.12 |
| csmom_rank top-50 EW | M | (2014-2026) | 1320.6 | 24.3 | 1.11 | -44.3 | 3.21 | 35.5% / 1.26 | -0.2% / 0.10 | 8.9% / 0.86 |
| csmom_rank top-50 EW | Q | (2014-2026) | 1171.7 | 23.6 | 1.09 | -41.7 | 1.94 | 43.5% / 1.50 | -6.2% / -0.18 | 8.8% / 0.84 |

## D. Overlays & boost (best configs)

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mom_lowvol Q + index SMA20 | Q | (2014-2026) | 1134.4 | 23.3 | 1.99 | -12.7 | 12.12 | 41.3% / 2.17 | -2.0% / -0.18 | 4.3% / 0.83 |
| mom_lowvol Q + index SMA200 | Q | (2014-2026) | 1046.3 | 22.5 | 1.57 | -21.3 | 4.81 | 47.1% / 2.00 | 1.5% / 0.22 | -3.7% / -1.31 |
| controlled fresh_top20 | M | (2014-2026) | 2374.2 | 30.1 | 1.51 | -35.0 | 9.80 | 36.2% / 1.60 | -1.8% / -0.01 | 0.9% / 0.19 |
| mom_lowvol Q + sector-top5 | Q | (2014-2026) | 2732.1 | 32.1 | 1.47 | -39.0 | 3.15 | 52.2% / 1.58 | 1.5% / 0.17 | 1.9% / 0.29 |
| controlled consensus | M | (2014-2026) | 2223.6 | 29.5 | 1.44 | -35.0 | 7.92 | 48.7% / 1.94 | -1.9% / -0.01 | 0.1% / 0.12 |
| mom_lowvol top-25 (concentration) | M | (2014-2026) | 4330.9 | 36.5 | 1.35 | -34.9 | 8.11 | 118.1% / 2.58 | 18.5% / 0.81 | -6.0% / -0.36 |
| controlled fresh_top20 | Q | (2014-2026) | 1473.9 | 25.8 | 1.31 | -34.8 | 3.60 | 27.1% / 1.33 | -1.1% / 0.03 | 5.3% / 0.65 |

## E. Stack configs (regime + sector + controlled)

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stack controlled + SMA20 | M | (2014-2026) | 2120.4 | 29.1 | 2.12 | -13.5 | 18.51 | 28.1% / 1.57 | 0.7% / 0.12 | 6.8% / 1.32 |
| stack controlled full (SMA20+sector5) | M | (2014-2026) | 1646.8 | 26.6 | 2.02 | -13.7 | 17.41 | 23.7% / 1.38 | -6.1% / -0.57 | 7.4% / 1.36 |
| stack csmom full (SMA20+sector5) | Q | (2014-2026) | 1966.5 | 28.7 | 1.74 | -17.6 | 11.79 | 44.3% / 1.60 | -4.9% / -0.34 | 11.7% / 1.66 |
| stack mom_lowvol full (SMA20+sector5) | Q | (2014-2026) | 1467.3 | 25.7 | 1.72 | -14.2 | 12.26 | 39.4% / 1.39 | 2.4% / 0.29 | 5.6% / 1.02 |

## F. Machine-learning books (net @ 11 bps)

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| LSTM+CPD (lstm10) | D | (2019-2026) | 49.2 | 5.6 | 1.01 | -10.9 | 13.33 | 5.5% / 0.97 | -2.4% / -0.46 | -1.5% / -0.58 |
| LSTM+CPD (lstm10) | Q | (2019-2026) | 29.0 | 3.6 | 0.63 | -12.2 | 3.26 | 6.4% / 0.99 | 1.0% / 0.19 | -5.3% / -1.91 |
| DMN cost-aware walk-forward | Q | (2019-2026) | 3.5 | 0.5 | 0.52 | -3.6 | 5.09 | 1.2% / 1.17 | -0.2% / -0.25 | -2.7% / -3.32 |
| DMN cost-aware walk-forward | D | (2019-2026) | -0.1 | -0.0 | -0.01 | -3.2 | 91.23 | -0.7% / -0.61 | 0.1% / 0.12 | -1.8% / -3.77 |

> _net@11bps_

## G. Long-short reference (NOT deployable in cash)

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TSMOM long-short (full universe) | W | (2014-2026) | 48.2 | 3.3 | 0.91 | -8.7 | 5.44 | 6.7% / 1.24 | -3.3% / -1.68 | -0.4% / -0.39 |

> _long-short, not deployable in cash_

## H. Benchmarks (gross, no costs)

| Strategy | Freq | Period | TotalRet% | CAGR% | Sharpe | MaxDD% | Turnover | 2024 | 2025 | 2026 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NIFTY500 MOM50 TRI | - | (2010-2026) | 1603.9 | 19.3 | 1.01 | -38.1 | n/a | 27.2% / 1.10 | -7.6% / -0.31 | -1.8% / -0.10 |
| NIFTY500 TRI | - | (2010-2026) | 517.2 | 12.0 | 0.78 | -38.1 | n/a | 16.2% / 1.09 | 7.8% / 0.63 | -5.3% / -0.78 |

> _index, gross (no costs), TRI to 2026-04-24_
