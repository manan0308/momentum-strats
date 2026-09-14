# Hitpicks — experiment summaries (merged)

Every per-experiment `summary.md` the Hitpicks study wrote, in one file. The 33
directories that held them were removed on 2026-08-02 along with their trade,
equity-curve and metric CSVs (32 MB); git history holds the originals. The blind
re-derivation of this strategy lives in `backtest/outputs/wf_hitpicks*`, reported in
[`../../record/MASTER_TABLE_ALL_STRATEGIES.md`](../../record/MASTER_TABLE_ALL_STRATEGIES.md).

`results/trade_log_validation/` is not merged here: it is git-ignored by this
project's own `.gitignore`, so it exists only in the working tree and was left alone.

The path above each section is where the file used to live.

---

## `adjusted_backtests/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with top-1000 adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover |
|---|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +13.71% | 1.02 | -23.38% | 38.5% | 8.6 | 1261.9% |
| exp1_strength_tiebreak | +18.85% | 1.06 | -27.19% | 36.7% | 8.8 | 1291.9% |
| exp2_breadth_cash_strength | +17.55% | 0.96 | -29.59% | 34.1% | 8.8 | 1346.8% |
| exp2_fixed10_strength_15pos | +23.51% | 1.13 | -25.04% | 20.0% | 13.0 | 1620.9% |
| exp2_fixed20_strength | +19.06% | 0.99 | -28.67% | 28.5% | 8.8 | 1455.0% |
| exp2_fixed20_strength_15pos | +21.02% | 1.14 | -22.38% | 28.8% | 13.0 | 1441.9% |
| exp2_score8_fixed20_strength | +19.06% | 0.99 | -28.67% | 28.5% | 8.8 | 1455.0% |
| exp2_sector_sleeve_strength | +20.29% | 1.12 | -25.67% | 36.7% | 8.8 | 1321.1% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (1.14, CAGR +21.02%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +23.51%, Sharpe 1.13)

---

## `adjusted_price_audit/summary.md`

## Adjusted Price Audit

- Window: 2019-01-01 to 2026-04-28
- Symbol scope: top 1021 cached symbols by latest 60d turnover
- NSE corporate-action records fetched: 16718
- Parsed split/bonus event rows in scope: 287
- Adjustment event rows applied: 0
- Raw detected >35% close gaps: 33
- Residual adjusted >35% close gaps: 33

### Applied Adjustments
- none

### Residual Gaps Needing Review
- IDEA 2019-03-29: -37.1% (29.00 -> 18.25); no nearby parsed split/bonus event
- IDEA 2019-11-19: +36.0% (4.45 -> 6.05); no nearby parsed split/bonus event
- IDEA 2020-02-19: +40.0% (3.00 -> 4.20); no nearby parsed split/bonus event
- INDUSINDBK 2020-03-26: +44.7% (301.30 -> 435.90); no nearby parsed split/bonus event
- MOTHERSON 2019-10-29: +46.9% (41.59 -> 61.09); no nearby parsed split/bonus event
- YESBANK 2020-03-06: -56.1% (36.80 -> 16.15); no nearby parsed split/bonus event
- YESBANK 2020-03-11: +35.5% (21.25 -> 28.80); no nearby parsed split/bonus event
- YESBANK 2020-03-16: +45.2% (25.55 -> 37.10); no nearby parsed split/bonus event
- YESBANK 2020-03-17: +58.1% (37.10 -> 58.65); no nearby parsed split/bonus event
- BANDHANBNK 2020-03-26: +39.3% (154.75 -> 215.60); no nearby parsed split/bonus event
- ZEEL 2021-09-14: +40.0% (186.85 -> 261.55); no nearby parsed split/bonus event
- PATANJALI 2019-04-30: +210.4% (2.40 -> 7.45); no nearby parsed split/bonus event
- PATANJALI 2019-05-02: -63.5% (7.45 -> 2.72); no nearby parsed split/bonus event
- PATANJALI 2019-11-01: +200.0% (1.20 -> 3.60); no nearby parsed split/bonus event
- PATANJALI 2019-11-06: -65.3% (3.60 -> 1.25); Yahoo split 2019-11-14 ratio=0.01
- PATANJALI 2020-01-27: +406.2% (1.12 -> 5.67); no nearby parsed split/bonus event
- TATACHEM 2020-03-04: -56.5% (724.45 -> 314.95); no nearby parsed split/bonus event
- HEXT 2025-02-19: +223.9% (235.40 -> 762.55); no nearby parsed split/bonus event
- SHRIPISTON 2021-05-12: +90.0% (414.58 -> 787.70); no nearby parsed split/bonus event
- SHRIPISTON 2021-05-14: -50.5% (787.70 -> 389.90); no nearby parsed split/bonus event
- AGI 2019-08-19: -73.7% (234.85 -> 61.75); no nearby parsed split/bonus event
- JTLIND 2021-12-24: -75.3% (231.70 -> 57.26); no nearby parsed split/bonus event
- DIACABS 2023-09-18: +1065.0% (0.20 -> 2.33); no nearby parsed split/bonus event
- INDOTHAI 2021-05-12: +941.7% (5.28 -> 55.00); no nearby parsed split/bonus event
- INDOTHAI 2021-05-14: -90.5% (55.00 -> 5.23); no nearby parsed split/bonus event
- DOLPHIN 2023-08-21: +2913.2% (0.38 -> 11.45); no nearby parsed split/bonus event
- THOMASCOOK 2019-11-01: -53.4% (133.75 -> 62.28); no nearby parsed split/bonus event
- THOMASCOOK 2019-11-06: +109.7% (60.06 -> 125.95); no nearby parsed split/bonus event
- THOMASCOOK 2019-12-05: -55.6% (149.50 -> 66.45); no nearby parsed split/bonus event
- SIRCA 2019-07-22: +96.0% (102.50 -> 200.85); no nearby parsed split/bonus event
- SIRCA 2023-03-01: -51.0% (621.20 -> 304.50); no nearby parsed split/bonus event
- BCG 2025-07-14: +102.0% (10.25 -> 20.71); no nearby parsed split/bonus event
- SUVEN 2020-01-21: -94.7% (301.45 -> 15.95); no nearby parsed split/bonus event

### Notes
- Dhan says its historical candles are adjusted for bonuses/splits, so this tool only applies a split/bonus event when the raw gap confirms an unadjusted ex-date move.
- Dividends are retained in the fetched NSE source file but do not create a split-style price multiplier.
- Residual gaps are blocked from being treated as clean alpha until reviewed or explained.

---

## `ca_spotcheck/summary.md`

## Corporate Action Spot Check

- Rule: if the observed close-to-close move is closer to 0% than to the unadjusted split/bonus drop, the Dhan series is treated as adjusted-like.

| Ticker | Event date | Event | Observed move | Expected unadjusted | Adjusted-like | Note |
|---|---:|---|---:|---:|---:|---|
| RELIANCE | 2017-09-07 | 1:1 bonus | -0.56% | -50.00% | True | Yahoo/NSE historical CA |
| HDFCBANK | 2019-09-19 | 1:1 bonus | +0.66% | -50.00% | True | Yahoo/NSE historical CA |
| IRCTC | 2021-10-28 | 1:5 split | +10.59% | -80.00% | True | Yahoo/NSE historical CA |
| BRITANNIA | 2018-11-29 | 1:1 bonus | +1.73% | -50.00% | True | Yahoo shows split/bonus-style adjustment on 2018-11-29; no 2024 split/bonus found |
| BSE | 2022-03-21 | 2:1 bonus | -0.44% | -66.67% | True | Yahoo/NSE historical CA |
| BSE | 2025-05-23 | 2:1 bonus | +4.97% | -66.67% | True | Yahoo/NSE historical CA; user-mentioned May 2024 appears to be May 2025 |
| RELIANCE | 2024-10-28 | 1:1 bonus | +0.49% | -50.00% | True | Yahoo/NSE historical CA |
| HDFCBANK | 2025-08-26 | 1:1 bonus | -0.88% | -50.00% | True | Yahoo/NSE historical CA |

---

## `cache_audit/summary.md`

## Dhan Cache Audit

- Universe rows: 500
- Cached symbols: 854
- Missing universe symbols: 0
- Extra cached symbols: 354
- Passing >=250 trading days: 826/854
- Passing latest 60d turnover > Rs 2cr: 795/854
- Symbols with duplicate dates: 20
- Symbols with >30% one-day moves: 37
- Symbols with >50% one-day moves: 17

### Latest Date Distribution
- 2026-04-28: 851
- 2026-04-27: 3

### Missing Universe Symbols
- none

### Extra Cached Symbols
- 63MOONS
- AARTIDRUGS
- ACI
- ADVENTHTL
- ADVENZYMES
- AETHER
- AGARWALEYE
- AGI
- AHLUCONT
- AKUMS
- ALEMBICLTD
- ALIVUS
- ALKYLAMINE
- ALLCARGO
- ALOKINDS
- ANSALAPI
- APLLTD
- APTECHT
- ARVIND
- ARVINDFASN
- ASHIANA
- ASHOKA
- ASTRAZEN
- AUTOAXLES
- AVANTIFEED
- BAJAJCON
- BAJAJELEC
- BAJAJHIND
- BALAMINES
- BALMLAWRIE
- BASF
- BCG
- BFUTILITIE
- BGRENERGY
- BHARATRAS
- BIRLACORPN
- BLISSGVS
- BOMDYEING
- BORORENEW
- BOSCH-HCIL
- CAMLINFINE
- CAMPUS
- CARERATING
- CCAVENUE
- CELLO
- CENTENKA
- CENTURYPLY
- CERA
- CHEMPLASTS
- CIEINDIA

### Largest Absolute Daily Moves
- PATANJALI: max abs daily return 406.2% (1 days >30%, 1 days >50%)
- HEXT: max abs daily return 223.9% (1 days >30%, 1 days >50%)
- GVKPIL: max abs daily return 128.0% (1 days >30%, 1 days >50%)
- THOMASCOOK: max abs daily return 109.7% (3 days >30%, 3 days >50%)
- BCG: max abs daily return 102.0% (1 days >30%, 1 days >50%)
- SUVEN: max abs daily return 94.7% (1 days >30%, 1 days >50%)
- TCI: max abs daily return 94.0% (8 days >30%, 4 days >50%)
- HATSUN: max abs daily return 92.1% (2 days >30%, 1 days >50%)
- GFLLIMITED: max abs daily return 89.1% (1 days >30%, 1 days >50%)
- COFFEEDAY: max abs daily return 75.0% (1 days >30%, 1 days >50%)
- AGI: max abs daily return 73.7% (1 days >30%, 1 days >50%)
- CCAVENUE: max abs daily return 70.8% (1 days >30%, 1 days >50%)
- MASTEK: max abs daily return 66.0% (1 days >30%, 1 days >50%)
- YESBANK: max abs daily return 58.1% (7 days >30%, 2 days >50%)
- TATACHEM: max abs daily return 56.5% (1 days >30%, 1 days >50%)
- RCOM: max abs daily return 56.2% (5 days >30%, 1 days >50%)
- BALMLAWRIE: max abs daily return 51.5% (2 days >30%, 1 days >50%)
- PNB: max abs daily return 46.2% (1 days >30%, 0 days >50%)
- INDUSINDBK: max abs daily return 44.7% (1 days >30%, 0 days >50%)
- PCJEWELLER: max abs daily return 43.8% (2 days >30%, 0 days >50%)

### Notes
- Large one-day moves are not automatically bad, but they are where split/bonus/rename adjustment risk usually hides.
- Use this audit before trusting multi-year backtests on raw broker OHLCV.

---

## `cache_audit_current/summary.md`

## Dhan Cache Audit

- Universe rows: 500
- Cached symbols: 500
- Missing universe symbols: 0
- Extra cached symbols: 0
- Passing >=250 trading days: 474/500
- Passing latest 60d turnover > Rs 2cr: 500/500
- Symbols with duplicate dates: 17
- Symbols with >30% one-day moves: 18
- Symbols with >50% one-day moves: 4

### Latest Date Distribution
- 2026-04-28: 499
- 2026-04-27: 1

### Missing Universe Symbols
- none

### Extra Cached Symbols
- none

### Largest Absolute Daily Moves
- PATANJALI: max abs daily return 406.2% (1 days >30%, 1 days >50%)
- HEXT: max abs daily return 223.9% (1 days >30%, 1 days >50%)
- YESBANK: max abs daily return 58.1% (7 days >30%, 2 days >50%)
- TATACHEM: max abs daily return 56.5% (1 days >30%, 1 days >50%)
- PNB: max abs daily return 46.2% (1 days >30%, 0 days >50%)
- INDUSINDBK: max abs daily return 44.7% (1 days >30%, 0 days >50%)
- IDEA: max abs daily return 40.0% (5 days >30%, 0 days >50%)
- ZEEL: max abs daily return 40.0% (3 days >30%, 0 days >50%)
- BANDHANBNK: max abs daily return 39.3% (1 days >30%, 0 days >50%)
- CANBK: max abs daily return 38.7% (1 days >30%, 0 days >50%)
- MOTHERSON: max abs daily return 35.5% (2 days >30%, 0 days >50%)
- RPOWER: max abs daily return 34.8% (2 days >30%, 0 days >50%)
- TATACOMM: max abs daily return 34.8% (1 days >30%, 0 days >50%)
- SAMMAANCAP: max abs daily return 34.4% (3 days >30%, 0 days >50%)
- UNIONBANK: max abs daily return 34.2% (1 days >30%, 0 days >50%)
- BANKINDIA: max abs daily return 34.1% (1 days >30%, 0 days >50%)
- FORCEMOT: max abs daily return 31.9% (1 days >30%, 0 days >50%)
- BANKBARODA: max abs daily return 31.4% (1 days >30%, 0 days >50%)
- CGPOWER: max abs daily return 29.8% (0 days >30%, 0 days >50%)
- CHOLAFIN: max abs daily return 29.6% (0 days >30%, 0 days >50%)

### Notes
- Large one-day moves are not automatically bad, but they are where split/bonus/rename adjustment risk usually hides.
- Use this audit before trusting multi-year backtests on raw broker OHLCV.

---

## `cache_audit_nse_es_all/summary.md`

## Dhan Cache Audit

- Universe rows: 2911
- Cached symbols: 2909
- Missing universe symbols: 2
- Extra cached symbols: 0
- Passing >=250 trading days: 2508/2909
- Passing latest 60d turnover > Rs 2cr: 1353/2909
- Symbols with duplicate dates: 32
- Symbols with >30% one-day moves: 216
- Symbols with >50% one-day moves: 171

### Latest Date Distribution
- 2026-04-28: 2806
- 2026-04-27: 51
- 2026-04-24: 15
- 2026-04-23: 8
- 2026-04-22: 4
- 2026-04-17: 4
- 2026-04-21: 3
- 2026-04-15: 3

### Missing Universe Symbols
- ABNINT
- BDR

### Extra Cached Symbols
- none

### Largest Absolute Daily Moves
- GLOBAL: max abs daily return 13650.0% (2 days >30%, 2 days >50%)
- INDPRUD: max abs daily return 8348.1% (1 days >30%, 1 days >50%)
- DRAGARWQ: max abs daily return 8098.4% (2 days >30%, 2 days >50%)
- NIRAJ: max abs daily return 5755.7% (2 days >30%, 2 days >50%)
- NGLFINE: max abs daily return 5606.7% (1 days >30%, 1 days >50%)
- WINSOME: max abs daily return 5600.0% (15 days >30%, 2 days >50%)
- PRADPME: max abs daily return 3480.7% (1 days >30%, 1 days >50%)
- SYNCOMF: max abs daily return 3354.6% (2 days >30%, 2 days >50%)
- DOLPHIN: max abs daily return 2913.2% (1 days >30%, 1 days >50%)
- SVPGLOB: max abs daily return 2605.0% (1 days >30%, 1 days >50%)
- RAJRILTD: max abs daily return 2600.0% (1 days >30%, 1 days >50%)
- INVPRECQ: max abs daily return 2567.1% (1 days >30%, 1 days >50%)
- RAMAPHO: max abs daily return 2458.5% (2 days >30%, 2 days >50%)
- BOHRAIND: max abs daily return 2351.8% (1 days >30%, 1 days >50%)
- GLOSTERLTD: max abs daily return 2232.5% (1 days >30%, 1 days >50%)
- ARIHANT: max abs daily return 2188.9% (1 days >30%, 1 days >50%)
- ACL: max abs daily return 2158.8% (1 days >30%, 1 days >50%)
- BENGALASM: max abs daily return 2047.7% (1 days >30%, 1 days >50%)
- MICEL: max abs daily return 2021.4% (1 days >30%, 1 days >50%)
- DIGJAMLMTD: max abs daily return 1816.7% (2 days >30%, 2 days >50%)

### Notes
- Large one-day moves are not automatically bad, but they are where split/bonus/rename adjustment risk usually hides.
- Use this audit before trusting multi-year backtests on raw broker OHLCV.

---

## `cache_audit_pit/summary.md`

## Dhan Cache Audit

- Universe rows: 858
- Cached symbols: 854
- Missing universe symbols: 4
- Extra cached symbols: 0
- Passing >=250 trading days: 826/854
- Passing latest 60d turnover > Rs 2cr: 795/854
- Symbols with duplicate dates: 20
- Symbols with >30% one-day moves: 37
- Symbols with >50% one-day moves: 17

### Latest Date Distribution
- 2026-04-28: 851
- 2026-04-27: 3

### Missing Universe Symbols
- ABAN
- EMBDL
- FCONSUMER
- RHFL

### Extra Cached Symbols
- none

### Largest Absolute Daily Moves
- PATANJALI: max abs daily return 406.2% (1 days >30%, 1 days >50%)
- HEXT: max abs daily return 223.9% (1 days >30%, 1 days >50%)
- GVKPIL: max abs daily return 128.0% (1 days >30%, 1 days >50%)
- THOMASCOOK: max abs daily return 109.7% (3 days >30%, 3 days >50%)
- BCG: max abs daily return 102.0% (1 days >30%, 1 days >50%)
- SUVEN: max abs daily return 94.7% (1 days >30%, 1 days >50%)
- TCI: max abs daily return 94.0% (8 days >30%, 4 days >50%)
- HATSUN: max abs daily return 92.1% (2 days >30%, 1 days >50%)
- GFLLIMITED: max abs daily return 89.1% (1 days >30%, 1 days >50%)
- COFFEEDAY: max abs daily return 75.0% (1 days >30%, 1 days >50%)
- AGI: max abs daily return 73.7% (1 days >30%, 1 days >50%)
- CCAVENUE: max abs daily return 70.8% (1 days >30%, 1 days >50%)
- MASTEK: max abs daily return 66.0% (1 days >30%, 1 days >50%)
- YESBANK: max abs daily return 58.1% (7 days >30%, 2 days >50%)
- TATACHEM: max abs daily return 56.5% (1 days >30%, 1 days >50%)
- RCOM: max abs daily return 56.2% (5 days >30%, 1 days >50%)
- BALMLAWRIE: max abs daily return 51.5% (2 days >30%, 1 days >50%)
- PNB: max abs daily return 46.2% (1 days >30%, 0 days >50%)
- INDUSINDBK: max abs daily return 44.7% (1 days >30%, 0 days >50%)
- PCJEWELLER: max abs daily return 43.8% (2 days >30%, 0 days >50%)

### Notes
- Large one-day moves are not automatically bad, but they are where split/bonus/rename adjustment risk usually hides.
- Use this audit before trusting multi-year backtests on raw broker OHLCV.

---

## `curated264_adjusted_backtests/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: static universe from data/universe.csv
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +21.88% | 1.38 | -21.06% | 37.8% | 8.5 | 1228.9% | 0.00% |
| exp1_strength_tiebreak | +32.91% | 1.63 | -18.35% | 37.0% | 8.6 | 1244.8% | 0.00% |
| exp2_breadth_cash_strength | +33.46% | 1.64 | -18.20% | 36.3% | 8.6 | 1258.3% | 0.00% |
| exp2_fixed10_strength_15pos | +40.89% | 1.76 | -22.98% | 20.3% | 12.6 | 1539.5% | 0.00% |
| exp2_fixed20_strength | +35.78% | 1.59 | -24.57% | 28.8% | 8.6 | 1407.8% | 0.00% |
| exp2_fixed20_strength_15pos | +36.11% | 1.76 | -20.55% | 28.9% | 12.7 | 1371.9% | 0.00% |
| exp2_score8_fixed20_strength | +35.78% | 1.59 | -24.57% | 28.8% | 8.6 | 1407.8% | 0.00% |
| exp2_sector_sleeve_strength | +35.80% | 1.78 | -16.99% | 36.7% | 8.7 | 1264.2% | 0.00% |

### Best Rows
- Best Sharpe: exp2_sector_sleeve_strength (1.78, CAGR +35.80%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +40.89%, Sharpe 1.76)

---

## `exit_hard_stop/exit_discipline_summary.md`

## Exit Discipline Experiment

Scope: adjusted PIT Nifty 500, 60d turnover >= Rs 2cr, score-only strength baseline, weekly RSI/SMA sell rule preserved.
Experiment: add a daily hard stop at -10% from weighted average entry, filled at the stop threshold when daily low breaches it.

### Full-Period Gross Metrics

| Experiment | CAGR | Sharpe | Max DD | Annual Turnover |
| --- | ---: | ---: | ---: | ---: |
| exit_hardstop10_8pos | +18.25% | 1.08 | -23.72% | +1343.56% |
| exit_control_8pos | +20.25% | 1.08 | -25.25% | +1317.71% |
| exit_control_10pos | +18.61% | 1.05 | -27.26% | +1296.87% |
| exit_hardstop10_10pos | +15.64% | 1.00 | -22.79% | +1317.29% |

### Full-Period Friction Metrics

| Experiment | Net CAGR | Sharpe | Max DD | Annual Cost |
| --- | ---: | ---: | ---: | ---: |
| exit_control_8pos | +16.83% | 0.92 | -27.78% | +2.92% |
| exit_hardstop10_8pos | +14.80% | 0.90 | -27.41% | +2.98% |
| exit_control_10pos | +15.18% | 0.88 | -30.14% | +2.97% |
| exit_hardstop10_10pos | +12.24% | 0.81 | -26.50% | +3.02% |

### Walk-Forward Sharpe

| Window | Experiment | CAGR | Sharpe | Max DD | Sharpe Rank |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2020_2021 | exit_hardstop10_8pos | +41.19% | 1.98 | -11.02% | 1 |
| 2020_2021 | exit_control_8pos | +43.98% | 1.94 | -18.21% | 2 |
| 2020_2021 | exit_hardstop10_10pos | +37.79% | 1.90 | -10.52% | 3 |
| 2020_2021 | exit_control_10pos | +40.25% | 1.87 | -15.94% | 4 |
| 2022_2023 | exit_hardstop10_8pos | +25.61% | 1.46 | -17.30% | 1 |
| 2022_2023 | exit_hardstop10_10pos | +17.70% | 1.17 | -18.98% | 2 |
| 2022_2023 | exit_control_8pos | +17.83% | 0.98 | -25.25% | 3 |
| 2022_2023 | exit_control_10pos | +11.53% | 0.73 | -27.26% | 4 |
| 2024_2026 | exit_control_10pos | +8.36% | 0.54 | -15.52% | 1 |
| 2024_2026 | exit_control_8pos | +4.88% | 0.36 | -16.89% | 2 |
| 2024_2026 | exit_hardstop10_10pos | -1.87% | -0.05 | -22.79% | 3 |
| 2024_2026 | exit_hardstop10_8pos | -3.49% | -0.15 | -23.72% | 4 |

### Loss Distribution

| Sample | Losses | Mean Loss | Median Loss | Worst Loss | -8% to -15% | Worse Than -15% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| hitpicks_ledger | 58 | -9.99% | -9.56% | -21.88% | +43.10% | +18.97% |
| exit_control_10pos | 305 | -8.91% | -8.29% | -41.51% | +35.74% | +15.41% |
| exit_control_8pos | 238 | -9.07% | -8.31% | -41.51% | +35.29% | +15.97% |
| exit_hardstop10_10pos | 335 | -8.07% | -10.00% | -10.00% | +70.75% | +0.00% |
| exit_hardstop10_8pos | 264 | -8.06% | -10.00% | -10.00% | +70.83% | +0.00% |

### Decision

The -10% hard stop is not promoted. It improves drawdown and wins two of three walk-forward windows by Sharpe, but it reduces full-period net CAGR and does not match the Hitpicks ledger shape closely enough: the ledger has a median losing trade near -9.6% with about 19% of losses worse than -15%, while the modeled hard stop clips nearly all losing trades at exactly -10%.

Production remains the score-only 8-position baseline with the preserved weekly RSI/SMA sell rule.

---

## `exit_hard_stop/friction_2020_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exit_control_10pos | +15.18% | 0.88 | -30.14% | 36.6% | 8.8 | 1301.2% | 2.97% |
| exit_control_8pos | +16.83% | 0.92 | -27.78% | 36.3% | 7.1 | 1322.1% | 2.92% |
| exit_hardstop10_10pos | +12.24% | 0.81 | -26.50% | 42.7% | 7.9 | 1321.3% | 3.02% |
| exit_hardstop10_8pos | +14.80% | 0.90 | -27.41% | 42.7% | 6.3 | 1347.6% | 2.98% |

### Best Rows
- Best Sharpe: exit_control_8pos (0.92, CAGR +16.83%)
- Best CAGR: exit_control_8pos (CAGR +16.83%, Sharpe 0.92)

---

## `exit_hard_stop/full_2020_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exit_control_10pos | +18.61% | 1.05 | -27.26% | 36.7% | 8.8 | 1296.9% | 0.00% |
| exit_control_8pos | +20.25% | 1.08 | -25.25% | 36.4% | 7.1 | 1317.7% | 0.00% |
| exit_hardstop10_10pos | +15.64% | 1.00 | -22.79% | 42.9% | 7.9 | 1317.3% | 0.00% |
| exit_hardstop10_8pos | +18.25% | 1.08 | -23.72% | 42.9% | 6.3 | 1343.6% | 0.00% |

### Best Rows
- Best Sharpe: exit_hardstop10_8pos (1.08, CAGR +18.25%)
- Best CAGR: exit_control_8pos (CAGR +20.25%, Sharpe 1.08)

---

## `exit_hard_stop/walk_forward/2020_2021/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2021-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exit_control_10pos | +40.25% | 1.87 | -15.94% | 35.4% | 8.7 | 1284.0% | 0.00% |
| exit_control_8pos | +43.98% | 1.94 | -18.21% | 34.8% | 7.1 | 1289.3% | 0.00% |
| exit_hardstop10_10pos | +37.79% | 1.90 | -10.52% | 40.9% | 7.9 | 1303.6% | 0.00% |
| exit_hardstop10_8pos | +41.19% | 1.98 | -11.02% | 41.0% | 6.3 | 1314.1% | 0.00% |

### Best Rows
- Best Sharpe: exit_hardstop10_8pos (1.98, CAGR +41.19%)
- Best CAGR: exit_control_8pos (CAGR +43.98%, Sharpe 1.94)

---

## `exit_hard_stop/walk_forward/2022_2023/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2022-01-01 to 2023-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exit_control_10pos | +11.53% | 0.73 | -27.26% | 36.8% | 9.0 | 1261.1% | 0.00% |
| exit_control_8pos | +17.83% | 0.98 | -25.25% | 36.3% | 7.2 | 1247.8% | 0.00% |
| exit_hardstop10_10pos | +17.70% | 1.17 | -18.98% | 42.0% | 8.1 | 1264.6% | 0.00% |
| exit_hardstop10_8pos | +25.61% | 1.46 | -17.30% | 41.2% | 6.6 | 1253.0% | 0.00% |

### Best Rows
- Best Sharpe: exit_hardstop10_8pos (1.46, CAGR +25.61%)
- Best CAGR: exit_hardstop10_8pos (CAGR +25.61%, Sharpe 1.46)

---

## `exit_hard_stop/walk_forward/2024_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2024-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exit_control_10pos | +8.36% | 0.54 | -15.52% | 38.1% | 8.7 | 1321.6% | 0.00% |
| exit_control_8pos | +4.88% | 0.36 | -16.89% | 38.2% | 7.0 | 1383.4% | 0.00% |
| exit_hardstop10_10pos | -1.87% | -0.05 | -22.79% | 45.6% | 7.5 | 1364.1% | 0.00% |
| exit_hardstop10_8pos | -3.49% | -0.15 | -23.72% | 46.2% | 6.0 | 1436.3% | 0.00% |

### Best Rows
- Best Sharpe: exit_control_10pos (0.54, CAGR +8.36%)
- Best CAGR: exit_control_10pos (CAGR +8.36%, Sharpe 0.54)

---

## `expanded_buy_signal/expanded_buy_signal_summary.md`

## Expanded Buy Signal Experiment

Scope: adjusted PIT Nifty 500, 60d turnover >= Rs 2cr, original cash overlay,
8-position cap, no sector rotation sleeve.

New experimental points:

- 5d/50d volume expansion > 1.3
- up-day/down-day volume accumulation ratio > 1.2
- weekly close above weekly SMA50
- weekly RSI between 50 and 75
- fresh breakout above a tight 60-200d base
- 20d RSI slope positive
- 60d relative strength vs NIFTY > 1.0 and > 1.1
- max 2 positions per sector

Two thresholds were run:

- `expanded_signal_min7_sectorcap2`: literal use of the old min score 7
- `expanded_signal_min10_sectorcap2`: stricter threshold for the larger score scale

Both produced identical picks in this run because selected names were already
above the stricter threshold.

### Full-Period Gross

| Experiment | CAGR | Sharpe | Max DD | Annual Turnover |
|---|---:|---:|---:|---:|
| Current 8-pos control | +20.25% | 1.08 | -25.25% | 1317.71% |
| Expanded signal, min 7 | +10.08% | 0.74 | -24.56% | 1579.30% |
| Expanded signal, min 10 | +10.08% | 0.74 | -24.56% | 1579.30% |

### Full-Period With Friction

| Experiment | Net CAGR | Sharpe | Max DD | Annual Cost |
|---|---:|---:|---:|---:|
| Current 8-pos control | +16.83% | 0.92 | -27.78% | 2.92% |
| Expanded signal, min 7 | +5.93% | 0.47 | -28.67% | 3.88% |
| Expanded signal, min 10 | +5.93% | 0.47 | -28.67% | 3.88% |

### Walk-Forward Gross

| Window | Current Control CAGR / Sharpe | Expanded CAGR / Sharpe | Winner |
|---|---:|---:|---|
| 2020-2021 | +43.98% / 1.94 | +17.71% / 1.11 | control |
| 2022-2023 | +17.83% / 0.98 | -0.90% / 0.00 | control |
| 2024-2026 | +4.88% / 0.36 | +13.06% / 0.96 | expanded |

### Decision

Do not promote the expanded buy signal. It is useful as a research variant, but
it cuts full-period gross CAGR roughly in half, raises turnover, performs much
worse after friction, and only wins the most recent walk-forward window.

Production remains the score-only 8-position baseline.

---

## `expanded_buy_signal/friction_2020_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| expanded_control_8pos | +16.83% | 0.92 | -27.78% | 36.3% | 7.1 | 1322.1% | 2.92% |
| expanded_signal_min10_sectorcap2 | +5.93% | 0.47 | -28.67% | 36.5% | 7.1 | 1586.2% | 3.88% |
| expanded_signal_min7_sectorcap2 | +5.93% | 0.47 | -28.67% | 36.5% | 7.1 | 1586.2% | 3.88% |

### Best Rows
- Best Sharpe: expanded_control_8pos (0.92, CAGR +16.83%)
- Best CAGR: expanded_control_8pos (CAGR +16.83%, Sharpe 0.92)

---

## `expanded_buy_signal/full_2020_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| expanded_control_8pos | +20.25% | 1.08 | -25.25% | 36.4% | 7.1 | 1317.7% | 0.00% |
| expanded_signal_min10_sectorcap2 | +10.08% | 0.74 | -24.56% | 36.6% | 7.1 | 1579.3% | 0.00% |
| expanded_signal_min7_sectorcap2 | +10.08% | 0.74 | -24.56% | 36.6% | 7.1 | 1579.3% | 0.00% |

### Best Rows
- Best Sharpe: expanded_control_8pos (1.08, CAGR +20.25%)
- Best CAGR: expanded_control_8pos (CAGR +20.25%, Sharpe 1.08)

---

## `expanded_buy_signal/walk_forward/2020_2021/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2021-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| expanded_control_8pos | +43.98% | 1.94 | -18.21% | 34.8% | 7.1 | 1289.3% | 0.00% |
| expanded_signal_min10_sectorcap2 | +17.71% | 1.11 | -12.36% | 35.8% | 7.1 | 1553.2% | 0.00% |
| expanded_signal_min7_sectorcap2 | +17.71% | 1.11 | -12.36% | 35.8% | 7.1 | 1553.2% | 0.00% |

### Best Rows
- Best Sharpe: expanded_control_8pos (1.94, CAGR +43.98%)
- Best CAGR: expanded_control_8pos (CAGR +43.98%, Sharpe 1.94)

---

## `expanded_buy_signal/walk_forward/2022_2023/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2022-01-01 to 2023-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| expanded_control_8pos | +17.83% | 0.98 | -25.25% | 36.3% | 7.2 | 1247.8% | 0.00% |
| expanded_signal_min10_sectorcap2 | -0.90% | 0.00 | -21.88% | 37.4% | 7.1 | 1566.1% | 0.00% |
| expanded_signal_min7_sectorcap2 | -0.90% | 0.00 | -21.88% | 37.4% | 7.1 | 1566.1% | 0.00% |

### Best Rows
- Best Sharpe: expanded_control_8pos (0.98, CAGR +17.83%)
- Best CAGR: expanded_control_8pos (CAGR +17.83%, Sharpe 0.98)

---

## `expanded_buy_signal/walk_forward/2024_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2024-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/weekly RSI-SMA stop executes on next trading day close
- Hard stop experiments: daily low check exits at the stop threshold when triggered
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| expanded_control_8pos | +4.88% | 0.36 | -16.89% | 38.2% | 7.0 | 1383.4% | 0.00% |
| expanded_signal_min10_sectorcap2 | +13.06% | 0.96 | -13.86% | 37.0% | 7.1 | 1574.1% | 0.00% |
| expanded_signal_min7_sectorcap2 | +13.06% | 0.96 | -13.86% | 37.0% | 7.1 | 1574.1% | 0.00% |

### Best Rows
- Best Sharpe: expanded_signal_min7_sectorcap2 (0.96, CAGR +13.06%)
- Best CAGR: expanded_signal_min7_sectorcap2 (CAGR +13.06%, Sharpe 0.96)

---

## `friction_top3/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_strength_tiebreak | +15.18% | 0.88 | -30.14% | 36.6% | 8.8 | 1301.2% | 2.97% |
| exp2_fixed10_strength_15pos | +19.06% | 0.95 | -26.33% | 19.7% | 13.0 | 1629.5% | 3.80% |
| exp2_fixed20_strength_15pos | +17.10% | 0.96 | -23.68% | 28.6% | 13.0 | 1449.1% | 3.41% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (0.96, CAGR +17.10%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +19.06%, Sharpe 0.95)

---

## `hitpicks_sector_composition/summary.md`

## Hitpicks Sector Composition

Period: 2024-01-01 to 2025-12-31
- Stock buys in period: 38
- Metals buys in period: 1 (2.6%)
- Buys while METALIETF 60d momentum was positive: 23
- Metals share of buys during positive METALIETF 60d regimes: 4.3%
- Rebalance constituents unresolved: 0/385
- Avg metals book weight: 1.9%
- Max metals book weight: 10.5%

### Buy Sector Mix

| Sector | Buys | Share | Buys while metal 60d positive |
|---|---:|---:|---:|
| NBFC | 8 | 21.1% | 5 |
| Banks | 7 | 18.4% | 5 |
| Chemicals | 4 | 10.5% | 3 |
| Infra | 2 | 5.3% | 2 |
| Power | 2 | 5.3% | 2 |
| FMCG | 2 | 5.3% | 1 |
| Media | 1 | 2.6% | 0 |
| Sugar | 1 | 2.6% | 0 |
| Realty | 1 | 2.6% | 1 |
| Pharma | 1 | 2.6% | 0 |
| Metals | 1 | 2.6% | 1 |
| AutoAnc | 1 | 2.6% | 1 |
| Logistics | 1 | 2.6% | 0 |
| IT | 1 | 2.6% | 0 |
| Healthcare | 1 | 2.6% | 0 |
| Energy | 1 | 2.6% | 0 |
| Defense | 1 | 2.6% | 1 |
| Capgoods | 1 | 2.6% | 1 |
| Telecom | 1 | 2.6% | 0 |

### Metal ETF 60d Positive Episodes

| Episode start | Episode end | First Hitpicks metals buy | Ticker | Lag days | Metal buys |
|---|---|---|---|---:|---:|
| 2024-12-03 | 2024-12-16 |  |  |  | 0 |
| 2025-03-18 | 2025-04-03 |  |  |  | 0 |
| 2025-04-15 | 2025-04-15 |  |  |  | 0 |
| 2025-04-21 | 2025-05-08 |  |  |  | 0 |
| 2025-05-12 | 2025-06-18 |  |  |  | 0 |
| 2025-06-24 | 2025-08-07 |  |  |  | 0 |
| 2025-08-11 | 2025-12-31 | 2025-09-10 | NMDC | 30 | 1 |

### Files

- `buy_sector_composition.csv`: each original buy with sector and METALIETF signal state on the buy date.
- `rebalance_sector_weights.csv`: resolved holding weight by sector at each rebalance window.
- `metals_weight_over_time.csv`: total book weight and Metals weight by rebalance.
- `metal_etf_signal.csv`: daily METALIETF 20d/60d momentum state.

---

## `position_count_isolation/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| isolation_default_cash_15pos | +20.33% | 1.20 | -18.27% | 36.9% | 13.0 | 1278.3% | 0.00% |
| isolation_default_cash_8pos | +20.25% | 1.08 | -25.25% | 36.4% | 7.1 | 1317.7% | 0.00% |

### Best Rows
- Best Sharpe: isolation_default_cash_15pos (1.20, CAGR +20.33%)
- Best CAGR: isolation_default_cash_15pos (CAGR +20.33%, Sharpe 1.20)

---

## `production_baseline_8pos_friction/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| isolation_default_cash_15pos | +16.80% | 1.02 | -20.41% | 36.8% | 13.0 | 1282.6% | 3.02% |
| isolation_default_cash_8pos | +16.83% | 0.92 | -27.78% | 36.3% | 7.1 | 1322.1% | 2.92% |

### Best Rows
- Best Sharpe: isolation_default_cash_15pos (1.02, CAGR +16.80%)
- Best CAGR: isolation_default_cash_8pos (CAGR +16.83%, Sharpe 0.92)

---

## `quality_filter_comparison/summary.md`

## Quality Filter Comparison

Scope: PIT Nifty 500, adjusted Dhan OHLCV, 2020-01-01 to 2026-04-28, base-8 configs.
Market-cap data uses `free_float_market_cap` from `nifty500_daily_membership.csv`; `full_market_cap` is empty in the local PIT file.
DD constraint for selection: max drawdown no worse than -30%. A stricter -25% flag is shown separately.

### Friction-Aware DD-Constrained Winners

| Variant | Winner | CAGR | Sharpe | Max DD | Cost/yr | <=25% DD? |
|---|---|---:|---:|---:|---:|---:|
| 60d turnover >= Rs 10cr | exp2_fixed20_strength_15pos | +17.81% | 0.99 | -23.50% | 3.36% | yes |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_sector_sleeve_strength | +16.10% | 0.96 | -26.80% | 2.95% | no |

### Gross Winners Under DD Constraint

| Variant | Winner | CAGR | Sharpe | Max DD |
|---|---|---:|---:|---:|
| 60d turnover >= Rs 10cr | exp2_fixed20_strength_15pos | +21.78% | 1.17 | -22.16% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_sector_sleeve_strength | +19.53% | 1.13 | -24.03% |

### Walk-Forward Rank Correlations

| Variant | Window Pair | Spearman |
|---|---|---:|
| 60d turnover >= Rs 10cr | 2020_2021 vs 2022_2023 | 0.08 |
| 60d turnover >= Rs 10cr | 2020_2021 vs 2024_2026 | -0.25 |
| 60d turnover >= Rs 10cr | 2022_2023 vs 2024_2026 | 0.52 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2020_2021 vs 2022_2023 | -0.16 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2020_2021 vs 2024_2026 | -0.30 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2022_2023 vs 2024_2026 | 0.71 |

### Window Rank Table

| Variant | Experiment | 2020-21 | 2022-23 | 2024-26 | Wins |
|---|---|---:|---:|---:|---:|
| 60d turnover >= Rs 10cr | exp1_control_alpha_tiebreak | 1 | 7 | 8 | 1 |
| 60d turnover >= Rs 10cr | exp1_strength_tiebreak | 6 | 6 | 1 | 1 |
| 60d turnover >= Rs 10cr | exp2_breadth_cash_strength | 4 | 8 | 7 | 0 |
| 60d turnover >= Rs 10cr | exp2_fixed10_strength_15pos | 3 | 2 | 3 | 0 |
| 60d turnover >= Rs 10cr | exp2_fixed20_strength | 7 | 4 | 5 | 0 |
| 60d turnover >= Rs 10cr | exp2_fixed20_strength_15pos | 2 | 1 | 4 | 1 |
| 60d turnover >= Rs 10cr | exp2_score8_fixed20_strength | 7 | 4 | 5 | 0 |
| 60d turnover >= Rs 10cr | exp2_sector_sleeve_strength | 5 | 3 | 2 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp1_control_alpha_tiebreak | 1 | 6 | 8 | 1 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp1_strength_tiebreak | 4 | 7 | 4 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_breadth_cash_strength | 3 | 8 | 7 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_fixed10_strength_15pos | 6 | 3 | 1 | 1 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_fixed20_strength | 7 | 4 | 5 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_fixed20_strength_15pos | 5 | 2 | 2 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_score8_fixed20_strength | 7 | 4 | 5 | 0 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | exp2_sector_sleeve_strength | 2 | 1 | 3 | 1 |

---

## `quality_friction/liquidity_10cr/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +11.29% | 0.85 | -26.00% | 38.1% | 8.6 | 1255.4% | 2.89% |
| exp1_strength_tiebreak | +13.44% | 0.80 | -32.62% | 36.8% | 8.8 | 1308.2% | 2.98% |
| exp2_breadth_cash_strength | +13.45% | 0.78 | -34.82% | 34.8% | 8.8 | 1348.1% | 3.06% |
| exp2_fixed10_strength_15pos | +19.87% | 0.98 | -26.16% | 19.9% | 13.0 | 1630.7% | 3.75% |
| exp2_fixed20_strength | +13.56% | 0.75 | -34.50% | 28.5% | 8.8 | 1472.5% | 3.35% |
| exp2_fixed20_strength_15pos | +17.81% | 0.99 | -23.50% | 28.7% | 13.0 | 1450.3% | 3.36% |
| exp2_score8_fixed20_strength | +13.56% | 0.75 | -34.50% | 28.5% | 8.8 | 1472.5% | 3.35% |
| exp2_sector_sleeve_strength | +15.03% | 0.88 | -29.21% | 36.7% | 8.8 | 1333.3% | 3.04% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (0.99, CAGR +17.81%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +19.87%, Sharpe 0.98)

---

## `quality_friction/liquidity_10cr_mcap_2000cr/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: on
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +11.98% | 0.90 | -29.99% | 38.1% | 8.6 | 1244.6% | 2.83% |
| exp1_strength_tiebreak | +12.91% | 0.80 | -29.08% | 37.1% | 8.7 | 1304.9% | 2.94% |
| exp2_breadth_cash_strength | +12.73% | 0.78 | -30.59% | 35.8% | 8.7 | 1331.8% | 2.99% |
| exp2_fixed10_strength_15pos | +16.84% | 0.90 | -27.58% | 20.5% | 12.9 | 1613.4% | 3.66% |
| exp2_fixed20_strength | +13.02% | 0.75 | -30.93% | 28.9% | 8.7 | 1469.0% | 3.31% |
| exp2_fixed20_strength_15pos | +15.11% | 0.90 | -24.75% | 29.2% | 12.9 | 1434.6% | 3.28% |
| exp2_score8_fixed20_strength | +13.02% | 0.75 | -30.93% | 28.9% | 8.7 | 1469.0% | 3.31% |
| exp2_sector_sleeve_strength | +16.10% | 0.96 | -26.80% | 36.9% | 8.7 | 1318.2% | 2.95% |

### Best Rows
- Best Sharpe: exp2_sector_sleeve_strength (0.96, CAGR +16.10%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +16.84%, Sharpe 0.90)

---

## `quality_liquidity_10cr/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +14.52% | 1.06 | -22.99% | 38.2% | 8.6 | 1251.4% | 0.00% |
| exp1_strength_tiebreak | +16.83% | 0.97 | -29.78% | 36.9% | 8.8 | 1303.8% | 0.00% |
| exp2_breadth_cash_strength | +16.94% | 0.95 | -31.88% | 34.9% | 8.8 | 1343.5% | 0.00% |
| exp2_fixed10_strength_15pos | +24.38% | 1.17 | -24.70% | 20.1% | 13.0 | 1624.0% | 0.00% |
| exp2_fixed20_strength | +17.39% | 0.92 | -31.28% | 28.7% | 8.8 | 1467.1% | 0.00% |
| exp2_fixed20_strength_15pos | +21.78% | 1.17 | -22.16% | 28.9% | 13.0 | 1445.0% | 0.00% |
| exp2_score8_fixed20_strength | +17.39% | 0.92 | -31.28% | 28.7% | 8.8 | 1467.1% | 0.00% |
| exp2_sector_sleeve_strength | +18.54% | 1.05 | -26.60% | 36.8% | 8.8 | 1328.8% | 0.00% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (1.17, CAGR +21.78%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +24.38%, Sharpe 1.17)

---

## `quality_liquidity_10cr_mcap_2000cr/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +15.16% | 1.11 | -27.06% | 38.3% | 8.6 | 1240.8% | 0.00% |
| exp1_strength_tiebreak | +16.23% | 0.97 | -26.34% | 37.2% | 8.7 | 1300.7% | 0.00% |
| exp2_breadth_cash_strength | +16.12% | 0.95 | -27.79% | 35.9% | 8.7 | 1327.4% | 0.00% |
| exp2_fixed10_strength_15pos | +21.14% | 1.09 | -24.66% | 20.7% | 12.9 | 1607.0% | 0.00% |
| exp2_fixed20_strength | +16.78% | 0.93 | -27.75% | 29.0% | 8.7 | 1463.7% | 0.00% |
| exp2_fixed20_strength_15pos | +18.90% | 1.09 | -22.14% | 29.4% | 12.9 | 1429.5% | 0.00% |
| exp2_score8_fixed20_strength | +16.78% | 0.93 | -27.75% | 29.0% | 8.7 | 1463.7% | 0.00% |
| exp2_sector_sleeve_strength | +19.53% | 1.13 | -24.03% | 37.0% | 8.7 | 1313.9% | 0.00% |

### Best Rows
- Best Sharpe: exp2_sector_sleeve_strength (1.13, CAGR +19.53%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +21.14%, Sharpe 1.09)

---

## `quality_walk_forward/liquidity_10cr/2020_2021/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2021-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +41.65% | 2.33 | -9.74% | 36.9% | 8.5 | 1074.3% | 0.00% |
| exp1_strength_tiebreak | +37.45% | 1.77 | -13.13% | 35.7% | 8.7 | 1295.1% | 0.00% |
| exp2_breadth_cash_strength | +41.05% | 1.89 | -12.58% | 34.3% | 8.7 | 1310.0% | 0.00% |
| exp2_fixed10_strength_15pos | +53.71% | 2.08 | -21.59% | 19.7% | 12.9 | 1542.2% | 0.00% |
| exp2_fixed20_strength | +38.17% | 1.66 | -21.41% | 28.6% | 8.7 | 1433.6% | 0.00% |
| exp2_fixed20_strength_15pos | +47.20% | 2.09 | -19.27% | 28.4% | 12.9 | 1374.1% | 0.00% |
| exp2_score8_fixed20_strength | +38.17% | 1.66 | -21.41% | 28.6% | 8.7 | 1433.6% | 0.00% |
| exp2_sector_sleeve_strength | +38.35% | 1.82 | -13.13% | 35.6% | 8.7 | 1308.6% | 0.00% |

### Best Rows
- Best Sharpe: exp1_control_alpha_tiebreak (2.33, CAGR +41.65%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +53.71%, Sharpe 2.08)

---

## `quality_walk_forward/liquidity_10cr/2022_2023/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2022-01-01 to 2023-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +6.41% | 0.54 | -21.72% | 38.2% | 8.8 | 1344.7% | 0.00% |
| exp1_strength_tiebreak | +8.55% | 0.58 | -29.78% | 37.0% | 8.9 | 1271.8% | 0.00% |
| exp2_breadth_cash_strength | +7.97% | 0.52 | -31.88% | 33.9% | 8.9 | 1332.4% | 0.00% |
| exp2_fixed10_strength_15pos | +17.10% | 0.91 | -24.70% | 19.3% | 13.3 | 1657.1% | 0.00% |
| exp2_fixed20_strength | +10.00% | 0.60 | -31.28% | 27.8% | 8.9 | 1447.9% | 0.00% |
| exp2_fixed20_strength_15pos | +15.39% | 0.91 | -22.16% | 28.2% | 13.3 | 1473.4% | 0.00% |
| exp2_score8_fixed20_strength | +10.00% | 0.60 | -31.28% | 27.8% | 8.9 | 1447.9% | 0.00% |
| exp2_sector_sleeve_strength | +12.90% | 0.81 | -26.60% | 36.9% | 9.0 | 1298.8% | 0.00% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (0.91, CAGR +15.39%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +17.10%, Sharpe 0.91)

---

## `quality_walk_forward/liquidity_10cr/2024_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2024-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: off
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +1.45% | 0.18 | -21.09% | 39.5% | 8.5 | 1320.7% | 0.00% |
| exp1_strength_tiebreak | +8.31% | 0.54 | -15.52% | 38.1% | 8.7 | 1321.6% | 0.00% |
| exp2_breadth_cash_strength | +6.66% | 0.45 | -18.59% | 36.6% | 8.7 | 1365.0% | 0.00% |
| exp2_fixed10_strength_15pos | +8.67% | 0.51 | -21.81% | 21.5% | 12.8 | 1646.8% | 0.00% |
| exp2_fixed20_strength | +7.97% | 0.50 | -19.59% | 29.8% | 8.7 | 1496.1% | 0.00% |
| exp2_fixed20_strength_15pos | +7.90% | 0.51 | -19.53% | 30.2% | 12.8 | 1464.1% | 0.00% |
| exp2_score8_fixed20_strength | +7.97% | 0.50 | -19.59% | 29.8% | 8.7 | 1496.1% | 0.00% |
| exp2_sector_sleeve_strength | +8.03% | 0.53 | -17.66% | 38.0% | 8.7 | 1348.1% | 0.00% |

### Best Rows
- Best Sharpe: exp1_strength_tiebreak (0.54, CAGR +8.31%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +8.67%, Sharpe 0.51)

---

## `quality_walk_forward/liquidity_10cr_mcap_2000cr/2020_2021/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2021-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +40.59% | 2.26 | -11.00% | 36.8% | 8.6 | 1091.6% | 0.00% |
| exp1_strength_tiebreak | +38.30% | 1.92 | -12.56% | 35.7% | 8.7 | 1276.2% | 0.00% |
| exp2_breadth_cash_strength | +40.48% | 2.00 | -12.01% | 35.2% | 8.7 | 1279.0% | 0.00% |
| exp2_fixed10_strength_15pos | +43.01% | 1.86 | -21.92% | 20.8% | 12.8 | 1558.5% | 0.00% |
| exp2_fixed20_strength | +39.74% | 1.79 | -20.41% | 28.5% | 8.7 | 1413.4% | 0.00% |
| exp2_fixed20_strength_15pos | +37.94% | 1.86 | -19.56% | 29.4% | 12.8 | 1387.9% | 0.00% |
| exp2_score8_fixed20_strength | +39.74% | 1.79 | -20.41% | 28.5% | 8.7 | 1413.4% | 0.00% |
| exp2_sector_sleeve_strength | +42.52% | 2.11 | -12.56% | 35.7% | 8.7 | 1274.5% | 0.00% |

### Best Rows
- Best Sharpe: exp1_control_alpha_tiebreak (2.26, CAGR +40.59%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +43.01%, Sharpe 1.86)

---

## `quality_walk_forward/liquidity_10cr_mcap_2000cr/2022_2023/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2022-01-01 to 2023-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +3.82% | 0.37 | -25.68% | 39.0% | 8.7 | 1324.2% | 0.00% |
| exp1_strength_tiebreak | +4.26% | 0.35 | -26.34% | 37.3% | 8.9 | 1307.4% | 0.00% |
| exp2_breadth_cash_strength | +4.12% | 0.33 | -27.79% | 35.1% | 8.9 | 1350.2% | 0.00% |
| exp2_fixed10_strength_15pos | +7.13% | 0.48 | -24.66% | 20.0% | 13.2 | 1612.5% | 0.00% |
| exp2_fixed20_strength | +5.31% | 0.39 | -27.75% | 28.2% | 8.9 | 1486.8% | 0.00% |
| exp2_fixed20_strength_15pos | +6.54% | 0.49 | -22.14% | 28.9% | 13.2 | 1433.0% | 0.00% |
| exp2_score8_fixed20_strength | +5.31% | 0.39 | -27.75% | 28.2% | 8.9 | 1486.8% | 0.00% |
| exp2_sector_sleeve_strength | +9.62% | 0.66 | -24.03% | 37.2% | 8.9 | 1314.4% | 0.00% |

### Best Rows
- Best Sharpe: exp2_sector_sleeve_strength (0.66, CAGR +9.62%)
- Best CAGR: exp2_sector_sleeve_strength (CAGR +9.62%, Sharpe 0.66)

---

## `quality_walk_forward/liquidity_10cr_mcap_2000cr/2024_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2024-01-01 to 2026-04-28
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +6.00% | 0.52 | -17.99% | 39.2% | 8.5 | 1287.7% | 0.00% |
| exp1_strength_tiebreak | +9.55% | 0.61 | -19.17% | 38.6% | 8.6 | 1296.1% | 0.00% |
| exp2_breadth_cash_strength | +7.92% | 0.52 | -21.04% | 37.5% | 8.6 | 1329.8% | 0.00% |
| exp2_fixed10_strength_15pos | +15.87% | 0.84 | -19.06% | 21.4% | 12.8 | 1632.3% | 0.00% |
| exp2_fixed20_strength | +9.04% | 0.56 | -23.90% | 30.4% | 8.6 | 1468.5% | 0.00% |
| exp2_fixed20_strength_15pos | +14.23% | 0.84 | -17.04% | 30.1% | 12.8 | 1451.6% | 0.00% |
| exp2_score8_fixed20_strength | +9.04% | 0.56 | -23.90% | 30.4% | 8.6 | 1468.5% | 0.00% |
| exp2_sector_sleeve_strength | +10.33% | 0.65 | -20.36% | 38.2% | 8.6 | 1323.7% | 0.00% |

### Best Rows
- Best Sharpe: exp2_fixed10_strength_15pos (0.84, CAGR +15.87%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +15.87%, Sharpe 0.84)

---

## `sector_bugfix_hypotheses/friction_2020_2026/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 2cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_bugfix_breadth_sma50_gt60 | +20.57% | 1.12 | -21.94% | 38.2% | 7.8 | 1348.9% | 3.05% |
| sector_bugfix_60d_etf | +13.78% | 0.83 | -23.22% | 37.3% | 8.6 | 1324.6% | 3.14% |
| sector_bugfix_20d_etf | +12.02% | 0.75 | -21.48% | 36.7% | 8.6 | 1427.4% | 3.44% |

---

## `sector_bugfix_hypotheses/full_2020_2026/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 2cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_bugfix_breadth_sma50_gt60 | +24.24% | 1.29 | -20.38% | 38.3% | 7.8 | 1344.1% | 0.00% |
| sector_bugfix_60d_etf | +17.37% | 1.02 | -21.27% | 37.4% | 8.6 | 1319.9% | 0.00% |
| sector_bugfix_20d_etf | +15.90% | 0.95 | -20.64% | 36.8% | 8.6 | 1421.8% | 0.00% |

---

## `sector_bugfix_hypotheses/summary.md`

## Bug-Fixed Sector Sleeve Test

Run date: 2026-04-29

Scope:

- PIT Nifty 500 membership.
- Adjusted Dhan OHLCV.
- Signal-time 60d turnover >= Rs 2cr.
- Existing 9-point score, strength tie-break, default cash overlay, preserved sell rule.
- Cheap V6-style granular sector labels from `data/universes/nifty500_pit_for_dhan_v6_granular.csv`.

The original `sector_map_v2.pkl` was not present in this repo or nearby searched workspaces, so the bug-fixed universe uses `data/universe.csv` as the in-repo V6 granular source of truth and deterministic NSE-sector/name fallbacks for non-264 PIT names. This is a bug-fix validation map, not a deployable PIT sector taxonomy.

### Full Period

2020-01-01 to 2026-04-28, gross:

| Experiment | CAGR | Sharpe | Max DD | Turnover/yr |
|---|---:|---:|---:|---:|
| Bug-fixed breadth, sector SMA50 breadth > 60% | +24.24% | 1.29 | -20.38% | 1344.1% |
| Bug-fixed 60d ETF/constituent sector momentum | +17.37% | 1.02 | -21.27% | 1319.9% |
| Bug-fixed 20d ETF/constituent sector momentum | +15.90% | 0.95 | -20.64% | 1421.8% |

2020-01-01 to 2026-04-28, friction on Rs 20L:

| Experiment | CAGR | Sharpe | Max DD | Turnover/yr |
|---|---:|---:|---:|---:|
| Bug-fixed breadth, sector SMA50 breadth > 60% | +20.57% | 1.12 | -21.94% | 1348.9% |
| Bug-fixed 60d ETF/constituent sector momentum | +13.78% | 0.83 | -23.22% | 1324.6% |
| Bug-fixed 20d ETF/constituent sector momentum | +12.02% | 0.75 | -21.48% | 1427.4% |

### Walk-Forward

Ranked by Sharpe:

| Experiment | 2020-21 | 2022-23 | 2024-26 | Wins |
|---|---:|---:|---:|---:|
| Bug-fixed breadth, sector SMA50 breadth > 60% | 1 | 1 | 1 | 3 |
| Bug-fixed 60d ETF/constituent sector momentum | 3 | 2 | 2 | 0 |
| Bug-fixed 20d ETF/constituent sector momentum | 2 | 3 | 3 | 0 |

### Decision

The old broad-label sector sleeve is dead and removed from the default adjusted backtest suite.

The sector hypothesis as a whole is not dead: the bug-fixed breadth version survives 3/3 walk-forward windows and remains a research candidate. It is not the production baseline yet because the quick V6-style sector map is not a fully audited point-in-time sector taxonomy.

---

## `sector_bugfix_hypotheses_walk_forward/2020_2021/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2021-12-31
- Liquidity gate: 60d turnover >= Rs 2cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_bugfix_breadth_sma50_gt60 | +33.83% | 1.68 | -15.15% | 38.6% | 8.0 | 1338.0% | 0.00% |
| sector_bugfix_20d_etf | +25.39% | 1.31 | -17.94% | 35.8% | 8.3 | 1377.4% | 0.00% |
| sector_bugfix_60d_etf | +22.71% | 1.19 | -18.04% | 36.5% | 8.3 | 1294.7% | 0.00% |

---

## `sector_bugfix_hypotheses_walk_forward/2022_2023/summary.md`

## Sector Hypothesis Backtest

Period: 2022-01-01 to 2023-12-31
- Liquidity gate: 60d turnover >= Rs 2cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_bugfix_breadth_sma50_gt60 | +34.49% | 1.73 | -20.38% | 35.9% | 7.8 | 1340.7% | 0.00% |
| sector_bugfix_60d_etf | +25.45% | 1.50 | -20.89% | 37.2% | 8.8 | 1286.5% | 0.00% |
| sector_bugfix_20d_etf | +19.87% | 1.21 | -20.64% | 37.2% | 8.9 | 1411.8% | 0.00% |

---

## `sector_bugfix_hypotheses_walk_forward/2024_2026/summary.md`

## Sector Hypothesis Backtest

Period: 2024-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 2cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_bugfix_breadth_sma50_gt60 | +8.98% | 0.57 | -19.39% | 40.3% | 7.6 | 1327.9% | 0.00% |
| sector_bugfix_60d_etf | +6.72% | 0.47 | -14.18% | 38.6% | 8.5 | 1340.4% | 0.00% |
| sector_bugfix_20d_etf | +4.90% | 0.37 | -15.53% | 37.7% | 8.7 | 1428.7% | 0.00% |

---

## `sector_hypotheses/liquidity_10cr/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_h2_breadth_sma50_gt60 | +18.64% | 1.06 | -27.55% | 46.9% | 6.7 | 1211.5% | 0.00% |
| sector_h1_etf20_top10 | +18.20% | 1.05 | -25.54% | 37.3% | 8.5 | 1297.5% | 0.00% |
| sector_control_current_broad60 | +18.54% | 1.05 | -26.60% | 36.8% | 8.8 | 1328.8% | 0.00% |
| sector_h3_etf_acceleration | +9.19% | 0.77 | -20.26% | 58.5% | 4.9 | 1020.4% | 0.00% |

---

## `sector_hypotheses/liquidity_10cr_mcap_2000cr/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_control_current_broad60 | +19.53% | 1.13 | -24.03% | 37.0% | 8.7 | 1313.9% | 0.00% |
| sector_h1_etf20_top10 | +17.79% | 1.08 | -28.92% | 37.8% | 8.4 | 1289.7% | 0.00% |
| sector_h2_breadth_sma50_gt60 | +11.44% | 0.72 | -43.78% | 44.0% | 6.9 | 1305.1% | 0.00% |
| sector_h3_etf_acceleration | +7.05% | 0.64 | -26.26% | 58.8% | 4.6 | 1019.5% | 0.00% |

---

## `sector_hypotheses_summary/summary.md`

## Sector Hypotheses Summary

These are pre-registered tests after the sector diagnostic, not mined from Trendlyne gainers.
Sector map limitation remains: ETF sectors are mapped into broad PIT sectors because the PIT Nifty 500 file does not contain granular Metals/Banks/Defense labels.

### Full-Period Results

| Variant | Experiment | CAGR | Sharpe | Max DD | Turnover/yr |
|---|---|---:|---:|---:|---:|
| 60d turnover >= Rs 10cr | H2: broad-sector breadth >60% above SMA50 | +18.64% | 1.06 | -27.55% | 1211.5% |
| 60d turnover >= Rs 10cr | H1: shorter-window 20d ETF broad proxy momentum | +18.20% | 1.05 | -25.54% | 1297.5% |
| 60d turnover >= Rs 10cr | Control: current broad-sector 60d candidate momentum sleeve | +18.54% | 1.05 | -26.60% | 1328.8% |
| 60d turnover >= Rs 10cr | H3: ETF broad proxy 20d return > 60d return | +9.19% | 0.77 | -20.26% | 1020.4% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | Control: current broad-sector 60d candidate momentum sleeve | +19.53% | 1.13 | -24.03% | 1313.9% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H1: shorter-window 20d ETF broad proxy momentum | +17.79% | 1.08 | -28.92% | 1289.7% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H2: broad-sector breadth >60% above SMA50 | +11.44% | 0.72 | -43.78% | 1305.1% |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H3: ETF broad proxy 20d return > 60d return | +7.05% | 0.64 | -26.26% | 1019.5% |

### Walk-Forward Rank Table

| Variant | Experiment | 2020-21 | 2022-23 | 2024-26 | Wins | Avg rank |
|---|---|---:|---:|---:|---:|---:|
| 60d turnover >= Rs 10cr | Control: current broad-sector 60d candidate momentum sleeve | 3 | 2 | 3 | 0 | 2.67 |
| 60d turnover >= Rs 10cr | H1: shorter-window 20d ETF broad proxy momentum | 2 | 3 | 2 | 0 | 2.33 |
| 60d turnover >= Rs 10cr | H2: broad-sector breadth >60% above SMA50 | 4 | 1 | 1 | 2 | 2.00 |
| 60d turnover >= Rs 10cr | H3: ETF broad proxy 20d return > 60d return | 1 | 4 | 4 | 1 | 3.00 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | Control: current broad-sector 60d candidate momentum sleeve | 1 | 1 | 2 | 2 | 1.33 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H1: shorter-window 20d ETF broad proxy momentum | 2 | 2 | 1 | 1 | 1.67 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H2: broad-sector breadth >60% above SMA50 | 4 | 3 | 3 | 0 | 3.33 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | H3: ETF broad proxy 20d return > 60d return | 3 | 4 | 4 | 0 | 3.67 |

### Rank Correlations

| Variant | Window pair | Spearman |
|---|---|---:|
| 60d turnover >= Rs 10cr | 2020_2021 vs 2022_2023 | -1.00 |
| 60d turnover >= Rs 10cr | 2020_2021 vs 2024_2026 | -0.80 |
| 60d turnover >= Rs 10cr | 2022_2023 vs 2024_2026 | 0.80 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2020_2021 vs 2022_2023 | 0.80 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2020_2021 vs 2024_2026 | 0.60 |
| 60d turnover >= Rs 10cr + free-float mcap >= Rs 2,000cr | 2022_2023 vs 2024_2026 | 0.80 |

---

## `sector_hypotheses_walk_forward/liquidity_10cr/2020_2021/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2021-12-31
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_h3_etf_acceleration | +26.40% | 1.96 | -18.31% | 64.6% | 4.1 | 821.9% | 0.00% |
| sector_h1_etf20_top10 | +37.89% | 1.88 | -14.35% | 37.6% | 7.8 | 1211.8% | 0.00% |
| sector_control_current_broad60 | +38.35% | 1.82 | -13.13% | 35.6% | 8.7 | 1308.6% | 0.00% |
| sector_h2_breadth_sma50_gt60 | +32.88% | 1.63 | -10.07% | 41.8% | 7.4 | 1275.5% | 0.00% |

---

## `sector_hypotheses_walk_forward/liquidity_10cr/2022_2023/summary.md`

## Sector Hypothesis Backtest

Period: 2022-01-01 to 2023-12-31
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_h2_breadth_sma50_gt60 | +13.85% | 0.89 | -22.59% | 48.6% | 6.5 | 1131.5% | 0.00% |
| sector_control_current_broad60 | +12.90% | 0.81 | -26.60% | 36.9% | 9.0 | 1298.8% | 0.00% |
| sector_h1_etf20_top10 | +10.41% | 0.68 | -25.47% | 36.8% | 9.0 | 1318.4% | 0.00% |
| sector_h3_etf_acceleration | +1.61% | 0.19 | -19.51% | 52.4% | 5.9 | 1145.4% | 0.00% |

---

## `sector_hypotheses_walk_forward/liquidity_10cr/2024_2026/summary.md`

## Sector Hypothesis Backtest

Period: 2024-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: off
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_h2_breadth_sma50_gt60 | +11.38% | 0.69 | -16.48% | 50.1% | 6.2 | 1212.5% | 0.00% |
| sector_h1_etf20_top10 | +9.45% | 0.60 | -19.60% | 37.8% | 8.7 | 1340.1% | 0.00% |
| sector_control_current_broad60 | +8.03% | 0.53 | -17.66% | 38.0% | 8.7 | 1348.1% | 0.00% |
| sector_h3_etf_acceleration | +2.85% | 0.28 | -20.26% | 58.6% | 4.6 | 1043.9% | 0.00% |

---

## `sector_hypotheses_walk_forward/liquidity_10cr_mcap_2000cr/2020_2021/summary.md`

## Sector Hypothesis Backtest

Period: 2020-01-01 to 2021-12-31
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_control_current_broad60 | +42.52% | 2.11 | -12.56% | 35.7% | 8.7 | 1274.5% | 0.00% |
| sector_h1_etf20_top10 | +36.39% | 1.98 | -15.58% | 38.2% | 7.8 | 1202.7% | 0.00% |
| sector_h3_etf_acceleration | +21.47% | 1.72 | -17.49% | 65.2% | 3.9 | 836.0% | 0.00% |
| sector_h2_breadth_sma50_gt60 | +29.26% | 1.57 | -13.89% | 39.0% | 7.6 | 1279.2% | 0.00% |

---

## `sector_hypotheses_walk_forward/liquidity_10cr_mcap_2000cr/2022_2023/summary.md`

## Sector Hypothesis Backtest

Period: 2022-01-01 to 2023-12-31
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_control_current_broad60 | +9.62% | 0.66 | -24.03% | 37.2% | 8.9 | 1314.4% | 0.00% |
| sector_h1_etf20_top10 | +1.77% | 0.19 | -28.92% | 38.0% | 8.8 | 1335.1% | 0.00% |
| sector_h2_breadth_sma50_gt60 | -1.66% | -0.02 | -37.09% | 44.8% | 6.7 | 1319.0% | 0.00% |
| sector_h3_etf_acceleration | -1.37% | -0.07 | -25.54% | 52.4% | 5.8 | 1143.6% | 0.00% |

---

## `sector_hypotheses_walk_forward/liquidity_10cr_mcap_2000cr/2024_2026/summary.md`

## Sector Hypothesis Backtest

Period: 2024-01-01 to 2026-04-28
- Liquidity gate: 60d turnover >= Rs 10cr
- Market-cap gate: free_float_market_cap >= Rs 2000cr
- Sector map limitation: PIT Nifty 500 has broad sectors, so ETF sectors are mapped into broad proxy sectors.

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| sector_h1_etf20_top10 | +17.07% | 0.99 | -12.87% | 37.5% | 8.7 | 1308.9% | 0.00% |
| sector_control_current_broad60 | +10.33% | 0.65 | -20.36% | 38.2% | 8.6 | 1323.7% | 0.00% |
| sector_h2_breadth_sma50_gt60 | +8.40% | 0.54 | -22.77% | 47.8% | 6.4 | 1279.5% | 0.00% |
| sector_h3_etf_acceleration | +3.31% | 0.32 | -14.46% | 59.1% | 4.3 | 1034.7% | 0.00% |

---

## `sector_sleeve_diagnostic_2024_2025/summary.md`

## Sector Sleeve Diagnostic

Period: 2024-01-01 to 2025-12-31; monthly signal dates, using current adjusted/PIT sector sleeve and Rs 2cr liquidity gate.
Important implementation finding: the current sleeve ranks broad PIT sectors from stock candidates, not ETF sector momentum directly.
That means `Materials` cannot cleanly express `Metals`, and `Financials` cannot cleanly express PSU-bank rotation.

### Focus Sectors

| ETF sector | Months in ETF top-10 | Months with picks classified there | Avg ETF next-month | Avg pick next-month | Pick minus ETF |
|---|---:|---:|---:|---:|---:|
| Banks | 23 | 0 | +1.24% |  |  |
| CPSE | 22 | 0 | +1.95% |  |  |
| Metals | 10 | 1 | +1.87% | -3.25% | -5.11% |
| Defense | 10 | 4 | -0.13% | -6.79% | -6.65% |

### All ETF Buckets

| ETF sector | Months top-10 | Months with picks | Avg ETF next-month | Avg pick next-month | Pick minus ETF | Total picks |
|---|---:|---:|---:|---:|---:|---:|
| Auto | 23 | 5 | +1.98% | -4.72% | -6.70% | 7 |
| NBFC | 23 | 14 | +1.75% | +0.03% | -1.72% | 21 |
| Healthcare | 23 | 11 | +1.60% | -1.21% | -2.81% | 22 |
| Pharma | 23 | 3 | +1.47% | +4.88% | +3.42% | 3 |
| ConsDisc | 23 | 10 | +1.30% | -4.19% | -5.48% | 14 |
| Banks | 23 | 0 | +1.24% |  |  | 0 |
| CPSE | 22 | 0 | +1.95% |  |  | 0 |
| FMCG | 21 | 7 | +0.03% | +8.15% | +8.12% | 8 |
| IT | 18 | 10 | -0.20% | -2.72% | -2.52% | 12 |
| Metals | 10 | 1 | +1.87% | -3.25% | -5.11% | 1 |
| Defense | 10 | 4 | -0.13% | -6.79% | -6.65% | 8 |

### Monthly Files

- `monthly_diagnostic.csv`: top ETF sectors, top ETFs, current broad-sector ranks, and selected picks by month.
- `monthly_etf_sector_vs_picks.csv`: one row per top-10 ETF sector per month with ETF forward return vs classified picks.
- `monthly_strategy_picks.csv`: one row per picked stock with score, broad sector, curated sector if available, and 1-month forward return.

---

## `strategy_metrics/summary.md`

## Strategy Metrics

- Return interval: daily close-to-close equity curve changes
- Annualization: 252 trading days for volatility/Sharpe, calendar years for CAGR
- Risk-free rate: 0%

### Sources
- data/hitpicks_og/hitpicks historical index values.csv
- results/backtest.csv

### Summary

| Curve | Period | Total Return | CAGR | Ann Vol | Sharpe | Max DD |
|---|---:|---:|---:|---:|---:|---:|
| OG Hitpicks Quant | 2021-06-29 to 2026-04-28 | +181.43% | +23.89% | +15.19% | 1.52 | -21.74% |
| OG NIFTY 100 | 2021-06-29 to 2026-04-28 | +56.05% | +9.65% | +14.15% | 0.74 | -17.56% |
| Legacy V6 backtest | 2022-01-03 to 2026-04-29 | +162.89% | +25.09% | +15.43% | 1.56 | -14.95% |

### Daily Extremes

| Curve | Best Day | Worst Day | Observations | Years |
|---|---:|---:|---:|---:|
| OG Hitpicks Quant | +4.96% | -6.18% | 1191 | 4.83 |
| OG NIFTY 100 | +3.94% | -6.60% | 1191 | 4.83 |
| Legacy V6 backtest | +3.72% | -8.26% | 1066 | 4.32 |

---

## `strategy_suite_comparison_2020_2026/summary.md`

## Strategy Suite Comparison

- Period: 2020-01-01 to 2026-04-28
- Source: adjusted Dhan cache; no friction in this comparison
- Liquidity gate: 60d average turnover >= Rs 2cr
- Curated V6 rows are diagnostics, not deployable PIT claims.

### Full Period

| Strategy | Total Return | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover |
|---|---:|---:|---:|---:|---:|---:|---:|
| v6_curated_no_sector_strength | +504.05% | +32.91% | 1.63 | -18.35% | 37.0% | 8.6 | 1244.8% |
| og_v6_curated_sector_alpha | +313.38% | +25.17% | 1.57 | -21.73% | 37.8% | 8.2 | 1263.1% |
| sector_breadth_bugfix_sleeve | +294.32% | +24.24% | 1.29 | -20.38% | 38.3% | 7.8 | 1344.1% |
| hard_stop10_exit_sleeve | +188.52% | +18.25% | 1.08 | -23.72% | 42.9% | 6.3 | 1343.6% |
| locked_pit_score_only_8pos | +220.91% | +20.25% | 1.08 | -25.25% | 36.4% | 7.1 | 1317.7% |
| expanded_volume_weekly_base_sleeve | +83.50% | +10.08% | 0.74 | -24.56% | 36.6% | 7.1 | 1579.3% |

### Strategy Notes

- `locked_pit_score_only_8pos`: Deployable PIT Nifty 500 score-only strength baseline, max 8 positions.
- `expanded_volume_weekly_base_sleeve`: Experimental expanded score: volume, weekly trend/RSI, base breakout, RS, max 2 per sector.
- `hard_stop10_exit_sleeve`: Exit experiment: locked PIT baseline plus daily -10% hard stop.
- `v6_curated_no_sector_strength`: Curated 264 diagnostic, no sector restriction, strength tie-break.
- `sector_breadth_bugfix_sleeve`: Research-only PIT sleeve: V6 granular sectors where >60% members are above SMA50.
- `og_v6_curated_sector_alpha`: OG-style V6 diagnostic: curated 264, 60d ETF sector sleeve, alphabetical tie-break.

---

## `trade_log_validation_adjusted/summary.md`

## Adjusted/PIT Hitpicks Ledger Fit

- Trade source: `data/hitpicks_og/Hitpicks - Full Trade History.csv`
- Price source: adjusted Dhan OHLCV cache
- Universe path: PIT Nifty 500 daily membership
- Candidate order: strength tie-break
- Stock rows: 118
- Scoreable rows: 116
- In adjusted cache: 117/118
- In PIT membership on buy date: 83/118
- Dirty residual-gap symbols: 1/118

### Entry Signal Coverage

- score >= 7: 102/116 = 87.9%
- score >= 8: 79/116 = 68.1%
- score == 9: 48/116 = 41.4%
- passes liquidity: 113/116 = 97.4%
- ranked in strength candidate pool: 70/116 = 60.3%
- ranked top 10 among eligible candidates: 4/116 = 3.4%

### Missing Or Excluded Tickers

- 2022-07-12 CIEINDIA->CIEINDIA: cache=True, pit=False, dirty=False
- 2022-10-19 UJJIVAN->UJJIVAN: cache=False, pit=False, dirty=False
- 2023-11-13 ABREL->ABREL: cache=True, pit=False, dirty=False
- 2024-04-19 STAR->STAR: cache=True, pit=False, dirty=False
- 2022-11-17 WABAG->WABAG: cache=True, pit=False, dirty=False
- 2024-03-01 HERITGFOOD->HERITGFOOD: cache=True, pit=False, dirty=False
- 2022-10-19 KIRLFER->KIRLFER: cache=True, pit=False, dirty=False
- 2023-01-17 KIRLOSENG->KIRLOSENG: cache=True, pit=False, dirty=False
- 2025-07-07 HIRECT->HIRECT: cache=True, pit=False, dirty=False
- 2021-09-01 TDPOWERSYS->TDPOWERSYS: cache=True, pit=False, dirty=False
- 2025-06-06 ZYDUSWELL->ZYDUSWELL: cache=True, pit=False, dirty=False
- 2022-07-05 TNPL->TNPL: cache=True, pit=False, dirty=False
- 2023-12-26 SASKEN->SASKEN: cache=True, pit=False, dirty=False
- 2022-04-04 SATIA->SATIA: cache=True, pit=False, dirty=False
- 2021-08-12 APARINDS->APARINDS: cache=True, pit=False, dirty=False
- 2022-05-04 TIMETECHNO->TIMETECHNO: cache=True, pit=False, dirty=False
- 2025-11-17 UJJIVANSFB->UJJIVANSFB: cache=True, pit=False, dirty=False
- 2025-09-16 MOTHERSON->MOTHERSON: cache=True, pit=True, dirty=True
- 2025-09-15 SHREEPUSHK->SHREEPUSHK: cache=True, pit=False, dirty=False
- 2025-06-27 SOUTHBANK->SOUTHBANK: cache=True, pit=False, dirty=False
- 2024-12-12 EMSLIMITED->EMSLIMITED: cache=True, pit=False, dirty=False
- 2025-06-09 DBL->DBL: cache=True, pit=False, dirty=False
- 2022-08-10 KOLTEPATIL->KOLTEPATIL: cache=True, pit=False, dirty=False
- 2022-09-23 APCOTEXIND->APCOTEXIND: cache=True, pit=False, dirty=False
- 2022-03-10 HINDOILEXP->HINDOILEXP: cache=True, pit=False, dirty=False
- 2021-06-29 ROHLTD->ROHLTD: cache=True, pit=False, dirty=False
- 2022-01-03 GUFICBIO->GUFICBIO: cache=True, pit=False, dirty=False
- 2024-08-20 SURYODAY->SURYODAY: cache=True, pit=False, dirty=False
- 2021-06-29 PRICOLLTD->PRICOLLTD: cache=True, pit=False, dirty=False
- 2022-03-22 ARVINDFASN->ARVINDFASN: cache=True, pit=False, dirty=False
- 2022-04-07 LAOPALA->LAOPALA: cache=True, pit=False, dirty=False
- 2025-09-09 HIRECT->HIRECT: cache=True, pit=False, dirty=False
- 2022-01-10 ORIENTCEM->ORIENTCEM: cache=True, pit=False, dirty=False
- 2022-03-23 ACE->ACE: cache=True, pit=False, dirty=False
- 2024-08-29 MAWANASUG->MAWANASUG: cache=True, pit=False, dirty=False
- 2025-06-27 SURYAROSNI->SURYAROSNI: cache=True, pit=False, dirty=False

---

## `walk_forward/2020_2021/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2020-01-01 to 2021-12-31
- Indicator warm-up starts: 2019-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +38.64% | 2.21 | -11.88% | 37.3% | 8.5 | 1090.2% | 0.00% |
| exp1_strength_tiebreak | +40.25% | 1.87 | -15.94% | 35.4% | 8.7 | 1284.0% | 0.00% |
| exp2_breadth_cash_strength | +38.44% | 1.72 | -22.03% | 32.8% | 8.7 | 1331.2% | 0.00% |
| exp2_fixed10_strength_15pos | +47.78% | 1.89 | -25.04% | 19.6% | 13.0 | 1561.5% | 0.00% |
| exp2_fixed20_strength | +39.37% | 1.68 | -25.01% | 28.3% | 8.7 | 1426.0% | 0.00% |
| exp2_fixed20_strength_15pos | +42.13% | 1.90 | -22.38% | 28.3% | 13.0 | 1390.5% | 0.00% |
| exp2_score8_fixed20_strength | +39.37% | 1.68 | -25.01% | 28.3% | 8.7 | 1426.0% | 0.00% |
| exp2_sector_sleeve_strength | +45.60% | 2.07 | -13.64% | 35.7% | 8.7 | 1294.2% | 0.00% |

### Best Rows
- Best Sharpe: exp1_control_alpha_tiebreak (2.21, CAGR +38.64%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +47.78%, Sharpe 1.89)

---

## `walk_forward/2022_2023/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2022-01-01 to 2023-12-31
- Indicator warm-up starts: 2021-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +8.77% | 0.77 | -17.38% | 41.6% | 8.3 | 1282.1% | 0.00% |
| exp1_strength_tiebreak | +12.30% | 0.79 | -22.46% | 39.8% | 8.6 | 1188.6% | 0.00% |
| exp2_breadth_cash_strength | +11.84% | 0.73 | -25.02% | 35.8% | 8.6 | 1265.0% | 0.00% |
| exp2_fixed10_strength_15pos | +20.60% | 1.09 | -20.80% | 22.1% | 12.8 | 1567.3% | 0.00% |
| exp2_fixed20_strength | +14.02% | 0.80 | -25.25% | 30.6% | 8.6 | 1360.8% | 0.00% |
| exp2_fixed20_strength_15pos | +18.46% | 1.09 | -18.65% | 30.7% | 12.8 | 1393.7% | 0.00% |
| exp2_score8_fixed20_strength | +14.02% | 0.80 | -25.25% | 30.6% | 8.6 | 1360.8% | 0.00% |
| exp2_sector_sleeve_strength | +12.67% | 0.82 | -20.95% | 39.7% | 8.6 | 1235.9% | 0.00% |

### Best Rows
- Best Sharpe: exp2_fixed20_strength_15pos (1.09, CAGR +18.46%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +20.60%, Sharpe 1.09)

---

## `walk_forward/2024_2026/summary.md`

## Adjusted Backtest Experiments

- Performance period: 2024-01-01 to 2026-04-28
- Indicator warm-up starts: 2023-01-01
- Price source: adjusted Dhan OHLCV cache
- Universe: PIT Nifty 500 daily membership, intersected with adjusted cache
- Liquidity gate: signal-time 60d average turnover >= Rs 2cr
- Listing gate: >=250 trading days at signal time
- Execution: signal on close, rebalance/stop executes on next trading day close
- Friction model: off
- Excluded residual gap symbols: 19

### Results

| Experiment | CAGR | Sharpe | Max DD | Avg Cash | Avg Pos | Annual Turnover | Annual Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| exp1_control_alpha_tiebreak | +2.22% | 0.24 | -21.09% | 42.2% | 8.2 | 1272.6% | 0.00% |
| exp1_strength_tiebreak | +4.50% | 0.35 | -15.52% | 41.2% | 8.3 | 1272.7% | 0.00% |
| exp2_breadth_cash_strength | +2.92% | 0.25 | -18.59% | 39.7% | 8.3 | 1316.1% | 0.00% |
| exp2_fixed10_strength_15pos | +4.85% | 0.34 | -21.81% | 25.0% | 12.2 | 1589.6% | 0.00% |
| exp2_fixed20_strength | +4.22% | 0.32 | -19.59% | 32.9% | 8.3 | 1447.2% | 0.00% |
| exp2_fixed20_strength_15pos | +4.50% | 0.34 | -19.53% | 33.3% | 12.2 | 1413.0% | 0.00% |
| exp2_score8_fixed20_strength | +4.22% | 0.32 | -19.59% | 32.9% | 8.3 | 1447.2% | 0.00% |
| exp2_sector_sleeve_strength | +3.72% | 0.30 | -17.66% | 41.1% | 8.3 | 1299.1% | 0.00% |

### Best Rows
- Best Sharpe: exp1_strength_tiebreak (0.35, CAGR +4.50%)
- Best CAGR: exp2_fixed10_strength_15pos (CAGR +4.85%, Sharpe 0.34)

---

## `walk_forward/summary.md`

## Walk-Forward Robustness

- Windows: 2020-2021, 2022-2023, 2024-2026
- Ranking metric: Sharpe, rank 1 is best

### Spearman Rank Correlation

|  | 2020_2021 | 2022_2023 | 2024_2026 |
|---|---|---|---|
| 2020_2021 | 1.000 | 0.181 | -0.253 |
| 2022_2023 | 0.181 | 1.000 | 0.518 |
| 2024_2026 | -0.253 | 0.518 | 1.000 |

### Sharpe Ranks

| experiment | 2020_2021 | 2022_2023 | 2024_2026 |
|---|---|---|---|
| exp1_control_alpha_tiebreak | 1 | 7 | 8 |
| exp2_sector_sleeve_strength | 2 | 3 | 6 |
| exp2_fixed20_strength_15pos | 3 | 1 | 3 |
| exp2_fixed10_strength_15pos | 4 | 2 | 2 |
| exp1_strength_tiebreak | 5 | 6 | 1 |
| exp2_breadth_cash_strength | 6 | 8 | 7 |
| exp2_fixed20_strength | 7 | 4 | 4 |
| exp2_score8_fixed20_strength | 7 | 4 | 4 |

### Window Wins

- exp1_control_alpha_tiebreak: 1/3 windows rank 1
- exp1_strength_tiebreak: 1/3 windows rank 1
- exp2_fixed20_strength_15pos: 1/3 windows rank 1

### Window Metrics

| window | experiment | CAGR | Sharpe | Max DD |
|---|---|---|---|---|
| 2020_2021 | exp1_control_alpha_tiebreak | +38.64% | 2.21 | -11.88% |
| 2020_2021 | exp2_sector_sleeve_strength | +45.60% | 2.07 | -13.64% |
| 2020_2021 | exp2_fixed20_strength_15pos | +42.13% | 1.90 | -22.38% |
| 2020_2021 | exp2_fixed10_strength_15pos | +47.78% | 1.89 | -25.04% |
| 2020_2021 | exp1_strength_tiebreak | +40.25% | 1.87 | -15.94% |
| 2020_2021 | exp2_breadth_cash_strength | +38.44% | 1.72 | -22.03% |
| 2020_2021 | exp2_fixed20_strength | +39.37% | 1.68 | -25.01% |
| 2020_2021 | exp2_score8_fixed20_strength | +39.37% | 1.68 | -25.01% |
| 2022_2023 | exp2_fixed20_strength_15pos | +18.46% | 1.09 | -18.65% |
| 2022_2023 | exp2_fixed10_strength_15pos | +20.60% | 1.09 | -20.80% |
| 2022_2023 | exp2_sector_sleeve_strength | +12.67% | 0.82 | -20.95% |
| 2022_2023 | exp2_fixed20_strength | +14.02% | 0.80 | -25.25% |
| 2022_2023 | exp2_score8_fixed20_strength | +14.02% | 0.80 | -25.25% |
| 2022_2023 | exp1_strength_tiebreak | +12.30% | 0.79 | -22.46% |
| 2022_2023 | exp1_control_alpha_tiebreak | +8.77% | 0.77 | -17.38% |
| 2022_2023 | exp2_breadth_cash_strength | +11.84% | 0.73 | -25.02% |
| 2024_2026 | exp1_strength_tiebreak | +4.50% | 0.35 | -15.52% |
| 2024_2026 | exp2_fixed10_strength_15pos | +4.85% | 0.34 | -21.81% |
| 2024_2026 | exp2_fixed20_strength_15pos | +4.50% | 0.34 | -19.53% |
| 2024_2026 | exp2_fixed20_strength | +4.22% | 0.32 | -19.59% |
| 2024_2026 | exp2_score8_fixed20_strength | +4.22% | 0.32 | -19.59% |
| 2024_2026 | exp2_sector_sleeve_strength | +3.72% | 0.30 | -17.66% |
| 2024_2026 | exp2_breadth_cash_strength | +2.92% | 0.25 | -18.59% |
| 2024_2026 | exp1_control_alpha_tiebreak | +2.22% | 0.24 | -21.09% |

---
