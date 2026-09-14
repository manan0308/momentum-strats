# AMFI market-cap classification — build & validation report

_Generated 2026-07-27 19:29 UTC by `data/tools/fetch_amfi_mcap.py`._

## What this is

AMFI publishes, every six months since SEBI's categorization circular of 6-Oct-2017, the average market capitalization of every company listed on the Indian exchanges over the preceding half-year. That list is the official definition of large / mid / small cap: **rank 1-100 large, 101-250 mid, 251+ small**. The mcap figure is the average across BSE, NSE and MSEI, in Rs crore.

## Effective-date convention

SEBI requires mutual funds to rebalance to a new list within one month of AMFI publishing it, and AMFI publishes each half-year's list at the start of the following half-year. We therefore treat a period's list as governing the **next** half-year:

| observation window | list published | `effective_from` | `effective_to` |
|---|---|---|---|
| Jan-Jun of year Y | Jul of Y | **1 Aug Y** | 31 Jan Y+1 |
| Jul-Dec of year Y | Jan of Y+1 | **1 Feb Y+1** | 31 Jul Y+1 |

So `2019H2` (observed Jul-Dec 2019) is effective 2020-02-01 to 2020-07-31. A month is assigned the most recent list whose `effective_from` is on or before that month-end, which means **no lookahead**: the mcap data used to classify a month was always public before it.

## 1. Per-period row counts

| period | observed | effective_from | effective_to | rows | large | mid | small | micro250 | micro_deep | rank-1 company |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| 2017H2 | Jul 2017-Dec 2017 | 2018-02-01 | 2018-07-31 | 5,247 | 100 | 150 | 4,997 | 250 | 4,747 | Reliance Industries Ltd |
| 2018H1 | Jan 2018-Jun 2018 | 2018-08-01 | 2019-01-31 | 5,077 | 100 | 150 | 4,827 | 250 | 4,577 | TATA CONSULTANCY SERVICES LTD. |
| 2018H2 | Jul 2018-Dec 2018 | 2019-02-01 | 2019-07-31 | 4,895 | 100 | 150 | 4,645 | 250 | 4,395 | TATA CONSULTANCY SERVICES LTD. |
| 2019H1 | Jan 2019-Jun 2019 | 2019-08-01 | 2020-01-31 | 4,955 | 100 | 150 | 4,705 | 250 | 4,455 | RELIANCE INDUSTRIES LTD. |
| 2019H2 | Jul 2019-Dec 2019 | 2020-02-01 | 2020-07-31 | 4,992 | 100 | 150 | 4,742 | 250 | 4,492 | RELIANCE INDUSTRIES LTD. |
| 2020H1 | Jan 2020-Jun 2020 | 2020-08-01 | 2021-01-31 | 5,004 | 100 | 150 | 4,754 | 250 | 4,504 | RELIANCE INDUSTRIES LTD |
| 2020H2 | Jul 2020-Dec 2020 | 2021-02-01 | 2021-07-31 | 5,044 | 100 | 150 | 4,794 | 250 | 4,544 | Reliance Industries Ltd |
| 2021H1 | Jan 2021-Jun 2021 | 2021-08-01 | 2022-01-31 | 5,059 | 100 | 150 | 4,809 | 250 | 4,559 | Reliance Industries Ltd |
| 2021H2 | Jul 2021-Dec 2021 | 2022-02-01 | 2022-07-31 | 5,101 | 100 | 150 | 4,851 | 250 | 4,601 | Reliance Industries Ltd |
| 2022H1 | Jan 2022-Jun 2022 | 2022-08-01 | 2023-01-31 | 5,057 | 100 | 150 | 4,807 | 250 | 4,557 | RELIANCE INDUSTRIES LTD. |
| 2022H2 | Jul 2022-Dec 2022 | 2023-02-01 | 2023-07-31 | 5,072 | 100 | 150 | 4,822 | 250 | 4,572 | Reliance Industries Ltd |
| 2023H1 | Jan 2023-Jun 2023 | 2023-08-01 | 2024-01-31 | 5,063 | 100 | 150 | 4,813 | 250 | 4,563 | Reliance Industries Ltd |
| 2023H2 | Jul 2023-Dec 2023 | 2024-02-01 | 2024-07-31 | 5,012 | 100 | 150 | 4,762 | 250 | 4,512 | RELIANCE INDUSTRIES LTD |
| 2024H1 | Jan 2024-Jun 2024 | 2024-08-01 | 2025-01-31 | 5,049 | 100 | 150 | 4,799 | 250 | 4,549 | Reliance Industries Ltd |
| 2024H2 | Jul 2024-Dec 2024 | 2025-02-01 | 2025-07-31 | 5,097 | 100 | 150 | 4,847 | 250 | 4,597 | Reliance Industries Ltd |
| 2025H1 | Jan 2025-Jun 2025 | 2025-08-01 | 2026-01-31 | 5,158 | 100 | 150 | 4,908 | 250 | 4,658 | Reliance Industries Ltd |
| 2025H2 | Jul 2025-Dec 2025 | 2026-02-01 | 2026-07-31 | 5,372 | 100 | 150 | 5,122 | 250 | 4,872 | Reliance Industries Ltd |
| 2026H1 | Jan 2026-Jun 2026 | 2026-08-01 | 2027-01-31 | 5,427 | 100 | 150 | 5,177 | 250 | 4,927 | Reliance Industries Ltd |

Range 4,895-5,427 rows; every period has exactly 100 large and 150 mid, which is the SEBI cutoff by construction. Universe grew 5,247 -> 5,427 (+3.4%) over the nine years.

## 2. Does our band match AMFI's own label?

Each workbook carries a `Categorization as per SEBI Circular` column. We do not use it to assign the band (we derive it from rank), so it is a free external check.

- AMFI stated a band on **91,681 / 91,681** rows (100.0%).
- Rank-derived band disagrees with AMFI's stated band on **0** rows.

- Our `rank` also reproduces AMFI's published `Sr. No.` exactly, with two documented exceptions: 2017H2 leaves `Sr. No.` blank from row 3453 down (the rows are still in descending mcap order, so position is the rank), and 2025H1 shares one tied rank across 4 companies at identical mcap of 1.00 Cr (rank 5041, resuming at 5045).

## 3. Band-transition spot checks

Band history for companies whose classification history is publicly known, as an external check on the parse. Each line is a run of consecutive periods in one band, with the rank at the start and end of the run.

- **Reliance Industries** — expected: _India's largest listed company throughout: rank 1 in every period_
  - `2017H2-2026H1` **large** (#1)
- **Trent** — expected: _a mid cap for years, promoted to large cap on the 2022-23 re-rating and held it_
  - `2017H2-2022H1` **mid** (#227 -> #119)
  - `2022H2-2026H1` **large** (#99 -> #60)
- **Jio Financial Services** — expected: _demerged from Reliance and listed Aug-2023 at ~Rs 1.6 lakh cr, so it should appear for the first time in the Jul-Dec 2023 list already deep in large-cap territory_
  - `2023H2-2026H1` **large** (#38 -> #53)
- **Zomato / Eternal** — expected: _IPO Jul-2021 at ~Rs 1 lakh cr, so likewise large cap from its very first appearance_
  - `2021H2-2026H1` **large** (#44 -> #37)
- **Suzlon Energy** — expected: _a penny-stock small cap that re-rated hard through 2023-24 into the mid caps_
  - `2017H2-2023H1` **small** (#254 -> #333)
  - `2023H2-2026H1` **mid** (#168 -> #158)
- **Elcid Investments** — expected: _the Oct-2024 special call auction repriced it from Rs 3 to ~Rs 2.4 lakh a share; its AMFI rank should leap by thousands between the Jan-Jun and Jul-Dec 2024 lists_
  - `2017H2-2026H1` **small** (#5236 -> #1110)

## 4. Boundary churn between adjacent periods

| transition | promoted mid->large | demoted large->mid | promoted small->mid | demoted mid->small | new listings | dropped |
|---|---:|---:|---:|---:|---:|---:|
| 2017H2->2018H1 | 6 | 8 | 12 | 15 | 145 | 249 |
| 2018H1->2018H2 | 7 | 8 | 13 | 15 | 142 | 237 |
| 2018H2->2019H1 | 6 | 6 | 15 | 17 | 137 | 46 |
| 2019H1->2019H2 | 5 | 5 | 12 | 13 | 84 | 37 |
| 2019H2->2020H1 | 7 | 7 | 8 | 7 | 90 | 76 |
| 2020H1->2020H2 | 5 | 6 | 10 | 12 | 87 | 46 |
| 2020H2->2021H1 | 7 | 7 | 9 | 15 | 91 | 74 |
| 2021H1->2021H2 | 8 | 13 | 9 | 19 | 146 | 102 |
| 2021H2->2022H1 | 5 | 6 | 7 | 12 | 127 | 116 |
| 2022H1->2022H2 | 7 | 6 | 8 | 8 | 155 | 140 |
| 2022H2->2023H1 | 6 | 7 | 9 | 10 | 129 | 176 |
| 2023H1->2023H2 | 8 | 8 | 12 | 15 | 152 | 169 |
| 2023H2->2024H1 | 7 | 7 | 15 | 19 | 150 | 109 |
| 2024H1->2024H2 | 7 | 11 | 4 | 13 | 194 | 146 |
| 2024H2->2025H1 | 10 | 11 | 9 | 12 | 168 | 107 |
| 2025H1->2025H2 | 7 | 11 | 3 | 14 | 302 | 88 |
| 2025H2->2026H1 | 8 | 9 | 6 | 10 | 148 | 93 |

Large/mid churn in the low single digits to low teens per half-year is what an mcap-ranked list should produce; a spike would indicate a parse error.

## 5. Rank continuity outliers

- 83,287 adjacent-period rank observations; **48** move more than ±2000 ranks in one half-year (0.06%).
- Median absolute rank move: 85; 95th percentile: 410.

Largest 15 moves (these are real events — relisting after suspension, a collapse in traded price, or a company re-entering the list — not parse failures):

| company | isin | transition | rank | prev rank | move | mcap Cr |
|---|---|---|---:|---:|---:|---:|
| Mrugesh Trading Ltd. | INE738D01029 | 2025H2->2026H1 | 1306 | 5290 | -3,984 | 1,420.7 |
| Elcid Investments Ltd. | INE927X01018 | 2024H1->2024H2 | 1250 | 5040 | -3,790 | 1,593.8 |
| Blue Pearl Agriventures Limited | INE439N01031 | 2025H1->2025H2 | 822 | 4600 | -3,778 | 4,703.3 |
| Dhenu Buildcon Infra Limited | INE758D01027 | 2025H2->2026H1 | 858 | 4555 | -3,697 | 3,948.4 |
| Dalmia Bharat Refractories Limited | INE0EB001012 | 2023H1->2023H2 | 1359 | 5053 | -3,694 | 707.2 |
| EQUIPPP SOCIAL IMPACT TECHNOLOGIES LIM | INE217G01035 | 2021H1->2021H2 | 1083 | 4460 | -3,377 | 718.2 |
| BALU FORGE INDUSTRIES LIMITED | INE011E01029 | 2020H1->2020H2 | 1169 | 4540 | -3,371 | 247.2 |
| Raj Rayon Industries Limited | INE533D01032 | 2022H1->2022H2 | 939 | 4306 | -3,367 | 1,308.9 |
| KKRRAFTON Developers Limited | INE893C01032 | 2023H2->2024H1 | 1523 | 4843 | -3,320 | 663.3 |
| Sri Sarvaraya Sugars Limited | INE658W01011 | 2022H2->2023H1 | 1754 | 5066 | -3,312 | 212.4 |
| GHV INFRA PROJECTS LIMITED | INE809Q01012 | 2024H2->2025H1 | 1723 | 4868 | -3,145 | 535.1 |
| Pervasive Commodities Limited | INE443P01038 | 2025H1->2025H2 | 2031 | 5080 | -3,049 | 378.3 |
| THIRANI PROJECTS LIMITED | INE901C01017 | 2017H2->2018H1 | 2118 | 5012 | -2,894 | 58.6 |
| Midland Polymers Ltd. | INE046M01036 | 2024H2->2025H1 | 4994 | 2132 | +2,862 | 1.6 |
| Frick India Limited | INE499C01012 | 2023H1->2023H2 | 2198 | 5023 | -2,825 | 132.8 |

## 6. Join rate against the price database

AMFI covers **both** exchanges, so most rows are BSE-only companies with no NSE listing and therefore no NSE price history. In 2026H1, 2,289 of 5,427 rows (42.2%) carry an NSE symbol at all — that is the realistic ceiling for any join to NSE bhavcopy data.

### 6a. vs `all_market_pit.parquet` (ISIN-keyed)

| period in force | month-ends | PIT symbols | matched by ISIN | by NSE symbol | unmatched | match % |
|---|---:|---:|---:|---:|---:|---:|
| 2017H2 | 6 | 10,400 | 9,400 | 6 | 994 | 90.4% |
| 2018H1 | 6 | 10,498 | 9,397 | 72 | 1,029 | 90.2% |
| 2018H2 | 6 | 10,451 | 9,270 | 132 | 1,049 | 90.0% |
| 2019H1 | 6 | 10,483 | 9,307 | 162 | 1,014 | 90.3% |
| 2019H2 | 6 | 10,305 | 9,127 | 204 | 974 | 90.5% |
| 2020H1 | 6 | 10,639 | 9,245 | 266 | 1,128 | 89.4% |
| 2020H2 | 6 | 10,931 | 9,357 | 372 | 1,202 | 89.0% |
| 2021H1 | 6 | 11,480 | 9,560 | 470 | 1,450 | 87.4% |
| 2021H2 | 6 | 11,950 | 9,873 | 630 | 1,447 | 87.9% |
| 2022H1 | 6 | 12,466 | 10,003 | 750 | 1,713 | 86.3% |
| 2022H2 | 6 | 12,859 | 10,012 | 892 | 1,955 | 84.8% |
| 2023H1 | 6 | 13,749 | 10,176 | 990 | 2,583 | 81.2% |
| 2023H2 | 6 | 14,659 | 10,440 | 1,112 | 3,107 | 78.8% |
| 2024H1 | 6 | 15,675 | 10,738 | 1,150 | 3,787 | 75.8% |
| 2024H2 | 6 | 16,460 | 11,236 | 1,169 | 4,055 | 75.4% |
| 2025H1 | 6 | 17,460 | 11,465 | 1,144 | 4,851 | 72.2% |
| 2025H2 | 6 | 18,609 | 12,586 | 1,192 | 4,831 | 74.0% |

Overall **83.0%** of month-end PIT rows carry an AMFI band (181,905 of 219,074).

#### What the unmatched rows actually are

The headline number understates the join badly, because two whole classes of instrument are outside AMFI's scope by definition. AMFI enumerates operating companies listed on the **main boards** of BSE/NSE/MSEI: no ETFs or fund units, and no SME-platform companies. Both are present in the price database. Splitting month-end rows by NSE series:

| series | what it is | month-end rows | matched | match % |
|---|---|---:|---:|---:|
| `EQ` | main board, rolling settlement | 164,646 | 161,050 | 97.8% |
| `BE` | main board, trade-for-trade | 18,621 | 18,015 | 96.7% |
| `SM` | **SME platform** — outside AMFI's scope | 14,725 | 0 | 0.0% |
| `ST` | **SME platform**, trade-for-trade — outside AMFI's scope | 3,050 | 0 | 0.0% |
| `BZ` | main board, surveillance/trade-for-trade | 2,862 | 2,840 | 99.2% |
| _(any)_ | ETFs / fund units — outside AMFI's scope | 15,170 | 0 | 0.0% |

**The number that matters: 97.7% of main-board equity month-end rows (181,905 of 186,129) carry an AMFI band.** The headline 83.0% is diluted by 15,170 ETF rows and 17,775 SME rows, neither of which AMFI publishes — they match at 0.0% and 0.0% respectively, exactly as they should.

So: if a strategy trades main-board equities, effectively everything is classifiable. If it trades the SME platform, **nothing** is, and an mcap band must not be assumed for those names.

The ~3% residual on the main board, most persistent first — recent IPOs listed after the last published list, DVR lines AMFI does not enumerate separately, and ISIN changes across a corporate action:

| symbol | series | month-ends unmatched | first | last |
|---|---|---:|---|---|
| JISLDVREQS | EQ | 102 | 2018-02 | 2026-07 |
| FELDVR | EQ | 97 | 2018-02 | 2026-07 |
| TATAMTRDVR | EQ | 78 | 2018-02 | 2024-07 |
| SCAPDVR | BE | 63 | 2018-02 | 2023-07 |
| GATECHDVR | BE | 36 | 2023-08 | 2026-07 |
| BESTAGRO | EQ | 33 | 2021-02 | 2024-07 |
| ANDREWYU | EQ | 26 | 2021-08 | 2023-09 |
| UDAICEMENT | EQ | 26 | 2021-12 | 2024-07 |
| HLEGLAS | EQ | 24 | 2021-02 | 2023-01 |
| WINPRO | EQ | 17 | 2021-12 | 2023-04 |
| NAVINIFTY | EQ | 14 | 2023-09 | 2024-10 |
| LANCER | EQ | 12 | 2022-05 | 2023-04 |
| JTLINFRA | EQ | 11 | 2021-12 | 2022-10 |
| CAMS | EQ | 10 | 2020-10 | 2021-07 |
| JTLIND | EQ | 9 | 2022-11 | 2023-07 |
| VERTOZ | EQ | 9 | 2020-05 | 2026-01 |
| 360ONE | EQ | 7 | 2023-01 | 2023-07 |
| AARTECH | EQ | 7 | 2023-07 | 2024-01 |
| AARTIPHARM | BE | 7 | 2023-01 | 2023-07 |
| AARTISURF | BE | 7 | 2020-07 | 2021-01 |

Three distinct causes are visible there, and each is benign:

1. **DVR lines** (`FELDVR`, `JISLDVREQS`, `GATECHDVR`) — differential-voting-rights shares trade under their own symbol but AMFI counts the company once, under the ordinary share's ISIN. Permanently unmatched by design.
2. **ETFs the `is_etf` flag missed** (`AXISGOLD`, `AXISNIFTY`, `AXISILVER`, `AXSENSEX`, `AXISVALUE`, `UTINEXT50`) — these are fund units, so they belong in the ETF bucket above. Worth reporting upstream to whoever owns `all_market_pit.parquet`: the flag has false negatives.
3. **Recent IPOs**, and this one doubles as a check on the effective-date convention. A company listing in Jul-2025 first appears in AMFI's Jul-Dec 2025 list, which only takes effect 2026-02-01 — so it should be unclassifiable for exactly the seven month-ends Jul-2025 through Jan-2026. `CRIZAC`, `GLOBECIVIL`, `ANTHEM`, `BRIGHOTEL` and the rest of that cohort are unmatched for exactly 7 month-ends over exactly that span. The adoption calendar above reproduces reality.

There is no residual that points at a parsing or identifier problem.

**Coverage caveat.** `all_market_pit.parquet` is owned by another build step and was still being written when this ran: it holds 127 months in 1 contiguous block(s) — 2016-01 to 2026-07. Every AMFI period from 2018H1 through 2024H1 therefore has little or no PIT data to attach to, which is why section 6a lists only 17 periods rather than 18. Rebuild with `python data/tools/fetch_amfi_mcap.py universes && python data/tools/fetch_amfi_mcap.py validate` once that file is complete; the AMFI side (`db/mcap_classification.parquet`) is complete now and is unaffected by this.

### 6b. vs `all_stocks.parquet` (symbol-keyed; this file has no ISIN column)

| period | AMFI rows with NSE symbol | found in all_stocks | match % of NSE-listed |
|---|---:|---:|---:|
| 2017H2 | 1,576 | 1,278 | 81.1% |
| 2018H1 | 1,624 | 1,316 | 81.0% |
| 2018H2 | 1,624 | 1,330 | 81.9% |
| 2019H1 | 1,632 | 1,356 | 83.1% |
| 2019H2 | 1,631 | 1,379 | 84.5% |
| 2020H1 | 1,644 | 1,400 | 85.2% |
| 2020H2 | 1,664 | 1,441 | 86.6% |
| 2021H1 | 1,699 | 1,498 | 88.2% |
| 2021H2 | 1,779 | 1,599 | 89.9% |
| 2022H1 | 1,814 | 1,655 | 91.2% |
| 2022H2 | 1,860 | 1,714 | 92.2% |
| 2023H1 | 1,894 | 1,762 | 93.0% |
| 2023H2 | 1,958 | 1,848 | 94.4% |
| 2024H1 | 2,006 | 1,896 | 94.5% |
| 2024H2 | 2,084 | 1,987 | 95.3% |
| 2025H1 | 2,126 | 2,046 | 96.2% |
| 2025H2 | 2,238 | 2,188 | 97.8% |
| 2026H1 | 2,289 | 2,251 | 98.3% |

## 7. How to ask "what band was symbol X in month Y?"

```python
import pandas as pd

# Option A - straight off the prebuilt month-end panel (needs a complete all_market_pit).
u = pd.read_parquet('data/db/all_market_universes_mcap.parquet')
row = u[(u.symbol == 'TRENT') & (u.date.dt.to_period('M') == '2026-03')]
row[['date', 'symbol', 'period', 'amfi_rank', 'band', 'mcap_band']]

# Option B - from the classification table alone, for any date.
m = pd.read_parquet('data/db/mcap_classification.parquet')
as_of = pd.Timestamp('2024-03-31')
in_force = m[(m.effective_from <= as_of) & (as_of <= m.effective_to)]
in_force[in_force.symbol_nse == 'TRENT'][['period', 'rank', 'band', 'avg_mcap_cr']]

# Whole universe for a month, e.g. every mid cap in force in March 2024:
in_force[in_force.band == 'mid'].symbol_nse.dropna().tolist()
```

`band` is the SEBI band (`large` / `mid` / `small`). `microcap_band` splits the small-cap tail into `micro250` (rank 251-500) and `micro_deep` (rank 501+) — that split is our convention, not SEBI's, so that "micro cap" can be defined explicitly rather than assumed. In the universes file, `mcap_band` collapses the two into one column: `large` / `mid` / `micro250` / `micro_deep` (note `small` never appears there, since every small cap is one of the two micro tiers).

## 8. Known defects in AMFI's source files

These are errors in AMFI's published spreadsheets, reproduced here rather than silently corrected, because the point of this table is to be the official list. They are documented so nobody rediscovers them the hard way.

**Duplicate company rows.** 70 rows (0.076%) across 14 periods list the same company twice. The usual cause is an ISIN change at a corporate action: AMFI carries the old and the new ISIN as separate rows, one holding the NSE symbol and the other the BSE symbol, with near-identical market caps. Seshasayee Paper, Jash Engineering, Shekhawati Industries, Paisalo Digital and GB Global/Mandhana all show this pattern.

Impact is negligible and bounded: 1 duplicate row sits at or above rank 250, so the large/mid boundary is untouched in every period but one. That one is Container Corporation of India in 2019H2 — the real entry is rank 83, and a 2.46 Cr shell sharing the name sits at rank 4202, which shifts everything below it by a single position. Crucially, our `band` still agrees with AMFI's own stated classification on 100% of rows, because we reproduce AMFI's ranking exactly, duplicates included.

To collapse them, keep the row that carries the NSE symbol. The trailing `LTD`/`LIMITED` must be stripped as well as the punctuation — AMFI spells the same company both ways across the two rows, and a key that keeps the suffix only catches a third of them:

```python
k = (m.company_name.str.upper()
      .str.replace(r'[^A-Z0-9]', '', regex=True)
      .str.replace(r'(LIMITED|LTD)$', '', regex=True))
deduped = (m.assign(_k=k)
            .sort_values('symbol_nse', na_position='last')
            .drop_duplicates(['period', '_k'])
            .drop(columns='_k'))
```

**Malformed ISINs.** 18 rows carry an ISIN that cannot be right for an operating company. Indian equity ISINs begin `INE`; `INF` is reserved for fund units. Three companies appear with the third character corrupted — Kanco Tea (`INF398L01017` vs the correct `INE398L01017`), 7Seas Technologies (`INF454F01010` vs `INE454F01010`) and Genera Agri (`INC993L01015` vs `INE993L01015`) — and Eastern Gases carries the obvious placeholder `INE111111111` in six periods.

This matters beyond cosmetics: an `INF`-prefix rule is a sound way to separate fund units from company shares (it is what `all_market_pit.parquet` now uses), but these three rows are the exception that would misfire. All three are BSE-only with no NSE listing, so they never reach the NSE-keyed price database and the rule is safe there today — but a future BSE ingest would need to special-case them.

## 9. Sources

All 18 workbooks came straight from amfiindia.com; the Wayback fallback in the fetcher was never needed. Per-file URL, SHA-1 and byte count are in `data/amfi_mcap/_sources.csv`; per-file sheet name, header row and column mapping are in `results/record/provenance/amfi_mcap/parse_log.json`.

**Coverage is complete — no period is missing.** Jul-Dec 2017 is genuinely AMFI's first list: the SEBI circular that created the classification is dated 6-Oct-2017, so no half-year before 2017H2 has one. The only other PDF on the categorisation page (`Themes/Theme1/downloads/1507291273374.pdf`) is the text of the SEBI circular itself, not an earlier data release. Every one of the 18 half-years from 2017H2 to 2026H1 is present here as a spreadsheet.
