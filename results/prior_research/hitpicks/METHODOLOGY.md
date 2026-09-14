# Methodology

This repo started as a reverse-engineering exercise from the original Hitpicks
trade logs. It is now split into two layers:

1. Legacy V6 reconstruction on a curated 264-name universe.
2. Current research baseline on adjusted Dhan data with point-in-time Nifty 500
   membership and signal-time liquidity gates.

The second layer is the only valid baseline for new claims.

## Source Of Truth

The original Hitpicks files in `data/hitpicks_og/` remain the source of truth
for what Hitpicks actually held and when:

- full trade history
- daily Hitpicks/NIFTY 100 index timeline
- rebalance constituents and weights

`tools/analyze_trade_log.py` and `tools/analyze_trade_log_adjusted.py` are used
to measure ledger fit against local signals.

## Signal Discovery

The robust part of the reverse-engineering work is still the 9-point technical
score:

- close above SMA20, SMA50, SMA200
- 20d return positive
- 60d return above 5%
- 60d return above 15%
- within 25% of 52-week high
- more than 20% above 52-week low
- Wilder RSI(14) between 45 and 75

The sell rule is preserved:

```text
Sell if Close < SMA20 AND RSI(14) < 45
```

This remains the locked sell discipline until contradicted by ledger evidence.

Indicator convention: signals are formed on the signal day's close and executed
on the next trading day in the adjusted backtester. Therefore SMA, RSI, and
52-week position features include the signal day's close. The 20d and 60d
returns use `close[-21]` and `close[-61]`, respectively, which are 20 and 60
close-to-close trading intervals back from the current close.

## Why The Old V6 Number Was Deprecated

The old V6 headline was about +28.59% CAGR on Jan 2022-Apr 2026. That number is
no longer treated as a target or baseline because it combined:

- a curated 264-name opportunity set
- survivorship and quality leakage
- Yahoo-vs-Dhan adjustment differences
- incomplete corporate-action auditing

It was useful for discovering the rough shape of the strategy. It is not the
number to optimize against.

## Current Honest Baseline

Current baseline:

- PIT Nifty 500 daily membership
- Dhan OHLCV adjusted/audited layer
- residual >35% gap symbols excluded
- signal-time `>=250` trading days
- signal-time 60d average turnover `>= Rs 2cr`
- strength tie-break
- original cash overlay
- score-only stock selection, no sector sleeve
- dynamic 3-8 positions for the deployable operating baseline

Gross 2020-01-01 to 2026-04-28:

| Run | CAGR | Sharpe | Max DD |
|---|---:|---:|---:|
| PIT Nifty 500 strength baseline | +18.85% | 1.06 | -27.19% |
| PIT Nifty 500 score-only 8-position isolation | +20.25% | 1.08 | -25.25% |
| NIFTY | +11.32% | 0.69 | n/a |

With the current friction model on a Rs 20L portfolio, the planning range is
about +15% to +17% CAGR before tax. The exact score-only 8-position isolation
run is +16.83% CAGR, 0.92 Sharpe, and -27.78% max drawdown after friction.

## Exit Discipline Test

The Hitpicks exit ledger suggests a practical sell discipline: most losses
cluster around -8% to -15%, winners are allowed to run, and some cash raises are
macro/discretionary. To test whether the missing piece was a mechanical stop, a
daily hard stop at -10% from weighted average entry was added on top of the
preserved weekly RSI/SMA sell rule.

Implementation:

- preserve monthly rebalance and weekly `Close < SMA20 AND RSI(14) < 45` sell
  rule
- track weighted average entry price per live position
- check every trading day's low against `entry * 0.90`
- exit at the stop threshold when breached
- compare both portfolio performance and per-trade loss distribution to the
  original Hitpicks ledger

Full-period 2020-01-01 to 2026-04-28, adjusted PIT Nifty 500, Rs 2cr liquidity
gate:

| Run | Gross CAGR | Gross Sharpe | Gross Max DD | Net CAGR | Net Sharpe | Net Max DD |
|---|---:|---:|---:|---:|---:|---:|
| 8-position score-only control | +20.25% | 1.08 | -25.25% | +16.83% | 0.92 | -27.78% |
| 8-position + daily -10% stop | +18.25% | 1.08 | -23.72% | +14.80% | 0.90 | -27.41% |
| 10-position score-only control | +18.61% | 1.05 | -27.26% | +15.18% | 0.88 | -30.14% |
| 10-position + daily -10% stop | +15.64% | 1.00 | -22.79% | +12.24% | 0.81 | -26.50% |

Walk-forward by Sharpe:

| Window | Best 8-position row | Result |
|---|---|---|
| 2020-2021 | hard stop | Sharpe 1.98 vs 1.94 control; CAGR lower than control |
| 2022-2023 | hard stop | Sharpe 1.46 vs 0.98 control; clear drawdown improvement |
| 2024-2026 | control | Sharpe 0.36 vs -0.15 hard stop; hard stop turned negative |

Ledger-fit result:

| Sample | Median loss | Worst loss | Losses -8% to -15% | Losses worse than -15% |
|---|---:|---:|---:|---:|
| Hitpicks ledger | -9.56% | -21.88% | 43.10% | 18.97% |
| 8-position control | -8.31% | -41.51% | 35.29% | 15.97% |
| 8-position + daily -10% stop | -10.00% | -10.00% | 70.83% | 0.00% |

Decision: the daily -10% hard stop is not promoted. It improves some drawdown
windows but lowers full-period net CAGR and does not match the actual Hitpicks
loss shape; it clips the modeled book into too many exact -10% exits, while the
ledger has both smaller discretionary exits and a meaningful tail beyond -15%.
Production remains the score-only 8-position baseline with the preserved weekly
sell rule.

## Expanded Buy Signal Experiment

An expanded buy score was tested as a research variant, adding volume expansion,
up-day/down-day volume accumulation, weekly SMA50/RSI confirmation, fresh
tight-base breakout, 20d RSI slope, and 60d relative strength versus NIFTY. A
max-2-per-sector cap was applied to avoid concentrated picks.

Because the expanded score has more possible points than the locked 9-point
score, two thresholds were run:

- literal min score 7
- stricter min score 10

Both produced the same selected book in the 2020-2026 run because the chosen
names were already above the stricter threshold.

| Run | Gross CAGR | Gross Sharpe | Gross Max DD | Net CAGR | Net Sharpe | Net Max DD |
|---|---:|---:|---:|---:|---:|---:|
| 8-position score-only control | +20.25% | 1.08 | -25.25% | +16.83% | 0.92 | -27.78% |
| Expanded signal + sector cap | +10.08% | 0.74 | -24.56% | +5.93% | 0.47 | -28.67% |

Walk-forward result: the expanded signal lost badly in 2020-2021 and 2022-2023,
but won in 2024-2026. That is not enough to promote it. It is retained only as a
research variant in `tools/run_adjusted_backtest.py --suite expanded`.

## Known Feature Redundancies

The 52-week-low component is currently weakly discriminating:

- among monthly PIT Nifty 500 candidates with score >=7 from 2020-2026,
  `dist_52w_low > 20` fired on 98.3% of rows
- among selected production picks in the same monthly snapshots, it fired on
  100.0% of rows

This does not make it a hygiene bug, because changing or removing it would
redefine the validated 9-point score. It is a research-backlog item: test a
stricter threshold or replacement feature with walk-forward before changing the
production signal.

## Adjusted-Price Layer

`tools/build_adjusted_ohlcv.py` is build step zero for any broad-universe
research. It:

- fetches NSE corporate actions for the window
- parses split/bonus ratios
- spot-checks raw Dhan ex-date moves before applying any adjustment
- writes an adjusted parquet cache
- reports residual >35% gaps for manual review

Dhan daily candles appear already adjusted for split/bonus actions. The current
audit therefore applied zero additional multipliers and excluded 19 residual-gap
symbols from the adjusted backtests.

Known CA spot checks confirmed adjusted-like behavior around:

- RELIANCE 1:1 bonus on 2017-09-07
- HDFCBANK 1:1 bonus on 2019-09-19
- IRCTC 1:5 split on 2021-10-28
- BRITANNIA bonus/split-style adjustment on 2018-11-29
- BSE 2:1 bonus on 2022-03-21 and 2025-05-23

Note: the user-mentioned BRITANNIA Nov 2024 and BSE May 2024 events were not
found as split/bonus events in the checked data. BRITANNIA shows dividends in
2024; BSE's later 2:1 bonus shows May 2025.

## Sector Sleeve Failure

The original adjusted/PIT sector sleeve is retired. It had a structural mapping
bug: the universe used broad PIT labels such as `Materials`, `Financials`, and
`Industrials`, while the ETF rotation buckets were granular labels such as
`Metals`, `Banks`, `PSU Banks/CPSE`, and `Defense`.

This silently disabled the sleeve. In the 2024-2025 diagnostic:

| ETF bucket | Months in ETF top-10 | Months with strategy picks classified there |
|---|---:|---:|
| Banks | 23 | 0 |
| CPSE | 22 | 0 |
| Metals | 10 | 1 |
| Defense | 10 | 4 |

This is now a permanent cautionary rule for this repo: never trust a sleeve
until the join between signal labels and tradable universe labels has been
audited directly.

The Hitpicks ledger also weakens the sector-rotation hypothesis. During
2024-2025, Hitpicks had only 1 Metals buy out of 38 stock buys, average Metals
book weight of 1.9%, max Metals book weight of 10.5%, and only a 4.3% Metals buy
share during positive METALIETF 60d regimes. Their historical performance was
not generated by chasing the Metals rotation.

## Bug-Fixed Sector Test

A cheap bug-fix test was run before building any elaborate granular PIT sector
map. The original `sector_map_v2.pkl` was not present locally, so
`data/universe.csv` was used as the V6 granular source of truth and non-264 PIT
names were mapped with deterministic NSE-sector/name fallbacks into the same
sector vocabulary.

Results on adjusted PIT Nifty 500 with the Rs 2cr liquidity gate:

| Experiment | Full CAGR | Full Sharpe | 2020-21 rank | 2022-23 rank | 2024-26 rank |
|---|---:|---:|---:|---:|---:|
| Bug-fixed breadth: sector SMA50 breadth >60% | +24.24% | 1.29 | 1 | 1 | 1 |
| Bug-fixed 60d ETF/constituent sector momentum | +17.37% | 1.02 | 3 | 2 | 2 |
| Bug-fixed 20d ETF/constituent sector momentum | +15.90% | 0.95 | 2 | 3 | 3 |

After friction on a Rs 20L portfolio, the bug-fixed breadth run is +20.57% CAGR,
1.12 Sharpe, and -21.94% max drawdown.

Decision: the old broad-label sector sleeve is dead and removed from the
default adjusted backtest suite. The sector hypothesis is not dead as a whole;
only the bug-fixed breadth version remains a research candidate. It is not the
production baseline until the quick sector map is audited or replaced.

## Experiment Evidence

Full-period gross PIT run, 2020-2026:

| Experiment | CAGR | Sharpe | Max DD |
|---|---:|---:|---:|
| Alphabetical tie-break control | +13.71% | 1.02 | -23.38% |
| Strength tie-break baseline | +18.85% | 1.06 | -27.19% |
| Retired broad-label sector sleeve | +20.29% | 1.12 | -25.67% |
| Fixed 20% cash + 15 positions | +21.02% | 1.14 | -22.38% |
| Fixed 10% cash + 15 positions | +23.51% | 1.13 | -25.04% |

The retired broad-label sector row is shown only for audit continuity; it is not
a valid sector-rotation result because of the mapping bug above.

The full-period winner is not automatically accepted. Walk-forward rankings
across 2020-2021, 2022-2023, and 2024-2026 are unstable:

- Spearman 2020-2021 vs 2022-2023: 0.181
- Spearman 2020-2021 vs 2024-2026: -0.253
- Spearman 2022-2023 vs 2024-2026: 0.518

In the original base suite, no experiment wins 2 of 3 windows. Therefore the
repo should keep the simple score-only strength baseline as the deployable
default until a research sleeve is promoted with audited data and live paper
evidence.

## Curated 264 Diagnostic

Running the old 264 names on the new adjusted engine does help:

| Run | CAGR | Sharpe | Max DD |
|---|---:|---:|---:|
| 264 strength baseline | +32.91% | 1.63 | -18.35% |
| 264 sector sleeve | +35.80% | 1.78 | -16.99% |

This is informative because it shows that universe quality matters. It is not a
deployable headline because the 264 list is curated with hindsight relative to
the full 2020-2026 window.

## Current Decision Rules

Lock:

- Wilder RSI
- 9-point score
- preserved sell rule
- adjusted-price audit before broad backtests
- PIT Nifty 500 + liquidity/history gates for headline claims
- strength tie-break over alphabetical tie-break

Keep experimental:

- bug-fixed granular sector breadth
- expanded volume/weekly/base/relative-strength buy score
- 15 positions
- fixed cash variants
- breadth cash

Retire:

- old broad-label sector sleeve
- any sector test that does not first audit signal-label to universe-label joins
- daily -10% hard stop as a production default

Do not claim:

- 10-year broad-universe performance until adjusted data is extended and audited
- any static curated-universe result as a real out-of-sample baseline
- any gross result as deployment-ready without transaction costs
