# Next Validation Summary

Run date: 2026-04-29

## Quality Gates

Friction-aware, DD-constrained winner with max DD no worse than -30%:

| Variant | Winner | CAGR | Sharpe | Max DD | Annual cost |
|---|---|---:|---:|---:|---:|
| 60d turnover >= Rs 10cr | exp2_fixed20_strength_15pos | +17.81% | 0.99 | -23.50% | 3.36% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_sector_sleeve_strength | +16.10% | 0.96 | -26.80% | 2.95% |

Walk-forward rank stability is still mixed. The cap-floor variant has better rank correlations, but the pure liquidity variant has the better friction-adjusted top row.

## Sector Diagnosis

The current sector sleeve is not really using ETF sector rotation. It ranks broad PIT stock sectors such as `Materials`, `Financials`, and `Industrials`, while the ETF research buckets are `Metals`, `Banks`, `Defense`, `NBFC`, and similar. This label mismatch explains much of the rotation miss.

2024-25 focus sectors:

| ETF sector | Months in ETF top-10 | Months with picks classified there | Avg ETF next-month | Avg pick next-month |
|---|---:|---:|---:|---:|
| Banks | 23 | 0 | +1.24% | n/a |
| CPSE | 22 | 0 | +1.95% | n/a |
| Metals | 10 | 1 | +1.87% | -3.25% |
| Defense | 10 | 4 | -0.13% | -6.79% |

Interpretation: ETF rotation was visible often enough; the current sleeve mostly failed to translate it into the right stock bucket and, when it did, stock selection was not consistently better than the ETF.

## Hitpicks Ledger Composition

2024-25 original Hitpicks buys:

- Stock buys: 38
- Metals buys: 1 (2.6%)
- Buys during positive METALIETF 60d regimes: 23
- Metals share during positive METALIETF 60d regimes: 4.3%
- Avg Metals book weight: 1.9%
- Max Metals book weight: 10.5%

Interpretation: the original ledger was not strongly metals-led either. It leaned more into NBFC/Banks during this period.

## Sector Hypotheses

Pre-registered tests:

| Variant | Best full-period row | CAGR | Sharpe | Max DD |
|---|---|---:|---:|---:|
| 60d turnover >= Rs 10cr | H2 breadth >60% above SMA50 | +18.64% | 1.06 | -27.55% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | Current broad-60 control | +19.53% | 1.13 | -24.03% |

Walk-forward:

- Pure liquidity gate: breadth wins 2/3 windows, but rank correlations are unstable across 2020-21 vs later windows.
- Liquidity + cap floor: current broad-60 control wins 2/3 windows; 20d ETF proxy wins 2024-26 and is close, but not enough to lock.
- Acceleration is not worth keeping right now.

## Recommendation

Lock production research on PIT Nifty 500 with adjusted prices, 60d turnover >= Rs 10cr, and the existing sell rule. Keep both cash/position candidates alive until a longer validation window exists.

Do not lock a sector sleeve yet. Before more sector experiments, build a granular, point-in-time Nifty 500 sector map that can distinguish Metals, PSU Banks, Private Banks, NBFC, Defense, CPSE, Power, Capgoods, Chemicals, Cement, Auto OEM, and Auto Ancillaries. The current broad PIT sector labels are too blunt for sector rotation.
