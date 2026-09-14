> **ARCHIVED INTERMEDIATE REPORT — DO NOT USE.** This file was produced by the
> legacy 709-action builder during migration and was superseded immediately by
> the canonical round-3 composition: 2,356 actions, 3,214 credible residual
> moves, adjusted SHA-256 `6f58f1957278a0172f8cf5cdba624e2d13a058c6f90a117aec69d3e1b23f0ded`,
> generation `20260810T062449.687895Z-c32ea3375bf1`. Current provenance is in
> `CURRENT_GENERATION.md` and the generation manifest.

# `all_market_adjusted.parquet` — archived intermediate build report

_Generated 2026-08-10 11:32 by `data/94-26 backtest data/pipeline/build_all_market_adjusted.py`._

Back-adjusted companion to `db/all_market_pit.parquet`. Same rows, same
survivorship-free panel; OHLC divided by the cumulative corporate-action
factor still ahead of each bar, quantities multiplied by it, turnover left
alone (it is price x quantity and so invariant).

## 1. What was applied

| item                      | value                    |
|:--------------------------|:-------------------------|
| rows                      | 11,054,059               |
| distinct symbols          | 6,114                    |
| date coverage             | 1994-11-03 .. 2026-08-07 |
| corporate actions applied | 709                      |
| symbols touched           | 613                      |
| rows whose price changed  | 1,254,152                |

Factors applied, most common first:

|   implied_factor |   n |
|-----------------:|----:|
|              2   | 269 |
|             10   | 143 |
|              5   | 142 |
|              3   |  49 |
|              4   |  41 |
|              2.5 |  26 |
|              8   |  12 |
|              6   |   7 |
|            100   |   7 |
|             20   |   6 |
|             15   |   4 |
|             12   |   1 |

## 2. Validation against `data/equities_csv` (the known-adjusted store)

Both series are back-adjusted to the same convention — raw tape from the
last corporate action onward — so after a correct repair their **daily
returns should agree day by day**, not merely their price levels. Returns
are computed on the shared session grid so both sides use the same
denominator, and a day agrees when the two returns differ by <= 0.001.

- symbols compared: **59** (29 carrying a repaired action), **183,596** compared symbol-days
- symbols at 100% agreement after adjustment: **31/59**
- symbols that got worse: **0**

| group                           |   n |   median agreement, unadjusted |   median agreement, adjusted |
|:--------------------------------|----:|-------------------------------:|-----------------------------:|
| symbols with a repaired action  |  29 |                          99.93 |                        99.96 |
| symbols with no repaired action |  30 |                         100    |                       100    |
| all                             |  59 |                          99.96 |                       100    |

Note the control group: names with no repaired action already agree, which is
what says the adjustment moved the prices it should and left the rest alone.

Large-move profile — the headline test. A >40% single-day move surviving in
the adjusted panel is either a genuine crash (the adjusted source shows it too)
or an unrepaired corporate action (it does not).

| panel                                            |   >40% days in sample |
|:-------------------------------------------------|----------------------:|
| unadjusted                                       |                    58 |
| adjusted                                         |                    25 |
| adjusted, also present in equities_csv (genuine) |                     4 |

Weakest symbols in the sample (lowest post-adjustment agreement):

| symbol     |   common_days |   agree_raw |   agree_adjusted |   ca_days |   big_moves_raw |   big_moves_adjusted |   big_moves_confirmed |
|:-----------|--------------:|------------:|-----------------:|----------:|----------------:|---------------------:|----------------------:|
| MITTAL     |          1886 |       57.69 |            57.69 |         1 |               2 |                    1 |                     0 |
| WEBELSOLAR |          4621 |       78.81 |            78.86 |         1 |               2 |                    1 |                     0 |
| ONEPOINT   |          2073 |       80.08 |            80.08 |         0 |               1 |                    1 |                     0 |
| GPIL       |          5004 |       88.69 |            88.71 |         1 |               2 |                    1 |                     0 |
| OSWALSEEDS |          1540 |       91.43 |            91.49 |         1 |               1 |                    0 |                     0 |
| SUZLON     |          5128 |       94.77 |            94.77 |         0 |               1 |                    1 |                     0 |
| BSHSL      |          2037 |       98.43 |            98.48 |         1 |               1 |                    0 |                     0 |
| AARTIDRUGS |          5648 |       98.55 |            98.57 |         1 |               2 |                    1 |                     0 |
| THEMISMED  |          4556 |       99.52 |            99.54 |         1 |               1 |                    0 |                     0 |
| BLS        |          2499 |       99.52 |            99.64 |         3 |               3 |                    0 |                     0 |
| MINDACORP  |          3134 |       99.78 |            99.78 |         0 |               1 |                    1 |                     0 |
| CLEDUCATE  |          2301 |       99.78 |            99.87 |         2 |               2 |                    0 |                     0 |

## 3. Residual risk — what is still unadjusted

The candidate list comes from a >40% one-day move detector, so it is blind
to anything smaller. This is the honest accounting of the hole.

`all_market_large_moves.csv` counts only *credible* moves — previous close
>= Rs 1 and a gap of <= 5 sessions — because below a rupee the
5-paise tick alone prints 40% moves and a stock resuming after a suspension
has no meaningful consecutive-close ratio. The same two guards are applied
here so the before/after numbers are the same measurement.

| category                                                         |    n |
|:-----------------------------------------------------------------|-----:|
| credible one-session moves >40% in the raw panel                 |  881 |
| of those, repaired here (clean factor matched)                   |  709 |
| of those, left alone (no clean factor — crash or odd ratio)      |  172 |
| credible >40% moves surviving in the adjusted panel              | 5623 |
| of which non-ETF EQ/BE (the tradable universe)                   | 5595 |
| sub-rupee / post-gap >40% moves (excluded from the counts above) | 2972 |

So the repair removes **-4742** of the 881 credible
suspect days, leaving **5623** — close to the 172 the
detector deliberately declined to touch because no clean split ratio fit them
(genuine crashes, delisting collapses, odd bonus ratios).

**Sub-40% corporate actions remain invisible and unadjusted.** A 1:2 bonus is
a -33% move, a 1:4 bonus -20%, a dividend far less; none of them trip the
detector, so none of them are repaired here. The all-market build report
(`results/record/provenance/all_market_pit/REPORT.md` §3) measures this directly on a 60-symbol
sample: of 29 corporate actions implied by the adjusted source, 17 printed
>40% (all caught) and 12 printed <=40% (none caught) — so on that evidence
roughly **40% of corporate actions by count survive into this file**, though
they are the small ones and each distorts a return by <= 33% rather than 50-90%.

Practical reading: this panel is safe for cross-sectional momentum ranking,
where a stray 25% bonus step is one name's noise in a 500-1000 name
cross-section. It is not safe for a price-level study of a single name.

Largest surviving credible moves (inspect before trusting any single name):

| symbol     | date       | series   |   prev_close |   close |   ret_pct |
|:-----------|:-----------|:---------|-------------:|--------:|----------:|
| PERLENGINF | 2002-07-09 | EQ       |         1.1  |    9.75 |     786.4 |
| UEL        | 2024-05-27 | BE       |        14.6  |   53.65 |     267.5 |
| MADRASFERT | 1998-10-07 | EQ       |         7    |   22.55 |     222.1 |
| PREMAUTOEL | 2001-12-19 | BE       |         1.6  |    4.5  |     181.2 |
| HBSTOCK    | 2001-12-31 | EQ       |         1.1  |    2.85 |     159.1 |
| ANTGRAPHIC | 2001-11-20 | EQ       |         1.55 |    4    |     158.1 |
| GINNIFILA  | 2001-09-10 | EQ       |         2.15 |    5    |     132.6 |
| CIMCOBIRLA | 2001-12-05 | BE       |         1.75 |    4    |     128.6 |
| GPELECT    | 2001-07-12 | BE       |         4    |    9.1  |     127.5 |
| TAINWALCHM | 1999-03-22 | EQ       |         5.95 |   13.45 |     126.1 |
| JAYSYNTDYE | 2001-10-29 | BE       |         1    |    2.25 |     125   |
| LOKHSG     | 1999-03-01 | EQ       |         6.45 |   14.5  |     124.8 |
| MAHAPEXLTD | 1999-10-27 | EQ       |         4    |    8.7  |     117.5 |
| INDIANORG  | 2001-07-24 | BE       |         3    |    6.45 |     115   |
| ESCORTSFIN | 2001-08-29 | EQ       |         2.1  |    4.45 |     111.9 |
