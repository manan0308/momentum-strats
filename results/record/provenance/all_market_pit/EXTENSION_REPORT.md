# All-market PIT database — 1994 back-extension report

_Generated 2026-08-01 10:04 by `data/extend_all_market_1994.py`. Companion to `REPORT.md`, which documents the original 2016-2026 build._

## 1. What changed

| item              | added (pre-2016)         | existing (2016+)         | total                    |
|:------------------|:-------------------------|:-------------------------|:-------------------------|
| rows              | 5,705,843                | 5,308,737                | 11,014,580               |
| distinct symbols  | 3,328                    | 4,389                    | 6,094                    |
| distinct entities | 2,981                    | 4,058                    | 5,406                    |
| trading sessions  | 5,232                    | 2,610                    | 7,842                    |
| coverage          | 1994-11-03 .. 2015-12-31 | 2016-01-01 .. 2026-07-24 | 1994-11-03 .. 2026-07-24 |

The 2016+ rows were **not rebuilt** — the bhavcopies that produced them were deleted after the original build (see `results/record/provenance/DELETIONS.md`), so `db/all_market_pit.parquet` is their only copy. They are carried through and asserted byte-identical column by column, with one deliberate exception:

- `turnover_rank` changed on **91,854** of **5,308,737** 2016+ rows (62 sessions, last affected **2016-04-01**). It is a trailing-63-session statistic, so the start of 2016 previously ranked off a cold window and now ranks off 2015 — which is the point of the extension. Beyond the warm-up the values are unchanged.

A pristine copy of the original 2016+ rows is kept at `db/_all_market_pit_2016plus_backup.parquet`.

## 2. Coverage: symbols quoted per session, 1994-2026

|   year |   sessions |   min_symbols |   median_symbols |   max_symbols |
|-------:|-----------:|--------------:|-----------------:|--------------:|
|   1994 |         40 |            18 |            139.5 |           195 |
|   1995 |        245 |           203 |            689   |          1034 |
|   1996 |        249 |           866 |           1072   |          1239 |
|   1997 |        242 |           705 |           1188   |          1330 |
|   1998 |        247 |           586 |           1003   |          1225 |
|   1999 |        249 |           886 |           1076   |          1150 |
|   2000 |        250 |           630 |            911   |          1129 |
|   2001 |        244 |           417 |            816.5 |           926 |
|   2002 |        251 |           636 |            767   |           804 |
|   2003 |        249 |           603 |            713   |           747 |
|   2004 |        252 |           720 |            757   |           813 |
|   2005 |        249 |           808 |            836   |           874 |
|   2006 |        247 |           872 |            926   |          1001 |
|   2007 |        249 |           998 |           1117   |          1191 |
|   2008 |        246 |          1155 |           1228   |          1260 |
|   2009 |        241 |           587 |           1268   |          1308 |
|   2010 |        251 |          1306 |           1371   |          1442 |
|   2011 |        247 |          1435 |           1470   |          1513 |
|   2012 |        247 |          1480 |           1513   |          1543 |
|   2013 |        247 |          1304 |           1387   |          1546 |
|   2014 |        243 |          1358 |           1517   |          1549 |
|   2015 |        247 |          1435 |           1491   |          1541 |
|   2016 |        246 |          1492 |           1562.5 |          1613 |
|   2017 |        248 |          1581 |           1630   |          1716 |
|   2018 |        246 |          1683 |           1737   |          1776 |
|   2019 |        245 |          1684 |           1740   |          1781 |
|   2020 |        251 |          1560 |           1746   |          1811 |
|   2021 |        248 |          1766 |           1841   |          1958 |
|   2022 |        248 |          1714 |           2009   |          2139 |
|   2023 |        245 |          2102 |           2155   |          2351 |
|   2024 |        248 |          2338 |           2492   |          2685 |
|   2025 |        248 |          2646 |           2777.5 |          2991 |
|   2026 |        137 |          2951 |           3071   |          3179 |

Median symbols quoted per session, by year:

```
  3071 |                                                                ##
  2879 |                                                                ##
  2687 |                                                              ####
  2495 |                                                              ####
  2303 |                                                            ######
  2111 |                                                          ########
  1919 |                                                        ##########
  1727 |                                                ##################
  1536 |                                            ######################
  1344 |                                ##################################
  1152 |      ##                    ######################################
   960 |    ########              ########################################
   768 |    ############      ############################################
   576 |  ################################################################
   384 |  ################################################################
   192 |  ################################################################
       +------------------------------------------------------------------
          1995      2000      2005      2010      2015      2020      2025
```

NSE opened for equities on **1994-11-03** with a median of 139 names quoted per session and grew far faster than the round-number universe rules assume — see section 7 for when each band first fills.

Average symbols per session by series:

|   date |   BE |   BZ |   EQ |   SM |   ST |
|-------:|-----:|-----:|-----:|-----:|-----:|
|   1994 |    0 |    0 |  128 |    0 |    0 |
|   1995 |    0 |    0 |  650 |    0 |    0 |
|   1996 |    0 |    0 | 1069 |    0 |    0 |
|   1997 |    0 |    0 | 1169 |    0 |    0 |
|   1998 |    0 |    0 | 1016 |    0 |    0 |
|   1999 |    0 |    0 | 1060 |    0 |    0 |
|   2000 |   41 |    0 |  891 |    0 |    0 |
|   2001 |  121 |    0 |  699 |    0 |    0 |
|   2002 |    1 |    0 |  759 |    0 |    0 |
|   2003 |   28 |    0 |  680 |    0 |    0 |
|   2004 |   33 |    0 |  735 |    0 |    0 |
|   2005 |   97 |    0 |  741 |    0 |    0 |
|   2006 |   80 |    0 |  846 |    0 |    0 |
|   2007 |   60 |    0 | 1046 |    0 |    0 |
|   2008 |   60 |    0 | 1167 |    0 |    0 |
|   2009 |  114 |    0 | 1147 |    0 |    0 |
|   2010 |   75 |    0 | 1302 |    0 |    0 |
|   2011 |   50 |    0 | 1420 |    0 |    0 |
|   2012 |   88 |    0 | 1425 |    0 |    0 |
|   2013 |   83 |    0 | 1327 |    1 |    0 |
|   2014 |  168 |    2 | 1333 |    1 |    0 |
|   2015 |   47 |    5 | 1438 |    3 |    0 |
|   2016 |   46 |    4 | 1501 |    8 |    0 |

- pre-2016 business days with no bhavcopy and not on NSE's holiday list: **0**
- runs of >3 such consecutive days: **0** (none)

- dates in `_holidays.txt` for this era: **289** over 21.2 years = **13.7 per year**. NSE closes roughly 13-15 days a year, so this list is holidays rather than archive holes. That distinction matters because the two are indistinguishable to the fetcher — it records any date the archive will not serve.
- years with the most non-serving dates: 2009 (20), 1997 (19), 2014 (18), 2001 (17), 2008 (16)

- sessions whose entire close vector repeats the previous session (a stale re-served file): **0**. The legacy `cm<DD><MON><YYYY>bhav.csv.zip` endpoint 404s on holidays rather than serving the previous day, so the holiday-bug that affected 84 of the 2016+ downloads does not apply to this era.

- **short sessions**: **8** pre-2016 dates quote under 70% of the names their surrounding fortnight does. These are NSE's own files, not a parse loss: re-downloading 1997-06-02 gives 780 rows against 1,252 the next day, and it omits SBIN and RELIANCE entirely — which is why that session's most liquid name on the tape ranks 3rd, not 1st. A cross-sectional strategy rebalancing on one of these dates sees a truncated market, so they are worth skipping:

| date       |   symbols |   typical_nearby |
|:-----------|----------:|-----------------:|
| 1994-11-28 |        18 |              109 |
| 1995-10-24 |       606 |              873 |
| 1995-10-25 |       565 |              873 |
| 1997-02-28 |       705 |             1216 |
| 1997-06-02 |       762 |             1191 |
| 1998-03-23 |       586 |             1094 |
| 2001-07-23 |       417 |              777 |
| 2009-05-18 |       587 |             1261 |

(full list in `db/_short_sessions_pre2016.csv`)

## 3. Spot-checks against a freshly re-fetched source

Ten `(symbol, date)` closes read back out of the parquet and compared with the raw `cm<DD><MON><YYYY>bhav.csv.zip` archive downloaded again from NSE at report time — a source with no memory of this build.

| date       | symbol     |   db_close |   refetched_close | match   |
|:-----------|:-----------|-----------:|------------------:|:--------|
| 2001-11-15 | MELSTAR    |      18.95 |             18.95 | True    |
| 2001-11-15 | BHARATHOT  |      19.5  |             19.5  | True    |
| 2001-11-15 | PNC        |      28    |             28    | True    |
| 2001-11-15 | IBP        |     366.7  |            366.7  | True    |
| 2010-11-04 | GPIL       |     206.1  |            206.1  | True    |
| 2010-11-04 | MID-DAY    |      39.25 |             39.25 | True    |
| 2010-11-04 | GOACARBON  |      99.8  |             99.8  | True    |
| 2010-11-04 | NTPC       |     194.7  |            194.7  | True    |
| 2012-05-22 | ABB        |     724.4  |            724.4  | True    |
| 2012-05-22 | ELDERPHARM |     321    |            321    | True    |
| 2012-05-22 | JSWISPAT   |      10.1  |             10.1  | True    |
| 2012-05-22 | SYMPHONY   |     212.2  |            212.2  | True    |

- exact matches: **12/12**

### Cross-check against `data/equities_csv` (independent, adjusted, back to 2003)

`equities_csv` is a separately sourced, corporate-action-adjusted store that reaches back to **2003-09** for long-lived names. It was built by a different pipeline from a different vendor, so for the overlapping 2003-2015 window it is a genuine second opinion on the era this extension adds.

Price *levels* must differ (ours is unadjusted), so the test is on **daily returns**: they should agree day by day except across corporate actions, and the back-adjusted panel `all_market_adjusted.parquet` should agree even there.

| cross-check (2003-2015)                              | value   |
|:-----------------------------------------------------|:--------|
| symbols compared                                     | 37      |
| pre-2016 symbol-days compared                        | 91,909  |
| median day-by-day return agreement, UNADJUSTED panel | 99.97%  |
| median day-by-day return agreement, ADJUSTED panel   | 100.00% |
| symbols at >=99% agreement after adjustment          | 32/37   |

Two independently built price histories agreeing day by day on the 2003-2015 window is the single strongest evidence that the parse, the date keying and the corporate-action repair of the new era are all correct.

Weakest symbols in the sample (worth inspecting before trusting them):

| symbol     |   days | first      | last       |   agree_raw |   agree_adj |
|:-----------|-------:|:-----------|:-----------|------------:|------------:|
| DWARKESH   |   2713 | 2004-12-31 | 2015-12-31 |       73.24 |       73.24 |
| IRB        |   1929 | 2008-02-25 | 2015-12-31 |       91.19 |       91.19 |
| RSYSTEMS   |   2379 | 2006-04-26 | 2015-12-31 |       97.9  |       97.94 |
| RALLIS     |   3045 | 2003-09-05 | 2015-12-31 |       98.26 |       98.29 |
| WOCKPHARMA |   3465 | 2002-01-01 | 2015-12-31 |       98.35 |       98.35 |
| BLUESTARCO |   3465 | 2002-01-01 | 2015-12-31 |       99.71 |       99.74 |

## 4. Famous histories — does the tape say what it should?

| symbol      |   sessions | first      | last       |   peak_close | peak_date   |   last_close | note                                                                     |
|:------------|-----------:|:-----------|:-----------|-------------:|:------------|-------------:|:-------------------------------------------------------------------------|
| INFY        |       3719 | 2011-06-29 | 2026-07-24 |       4365.9 | 2014-11-27  |      1040.9  | Infosys — NSE listing 1995, the single most-checked Indian price history |
| INFOSYSTCH  |       4063 | 1994-11-03 | 2011-06-28 |      16855.9 | 2000-01-04  |      2865.3  | Infosys under its pre-2011 ticker                                        |
| WIPRO       |       7541 | 1994-12-21 | 2026-07-24 |       9587.5 | 2000-02-21  |       177.12 | Wipro — the 2000 dot-com peak and the collapse after it                  |
| SATYAMCOMP  |       4555 | 1995-02-08 | 2013-07-03 |       7081.6 | 2000-03-07  |       115.15 | Satyam — the Jan-2009 fraud collapse                                     |
| SATYAM      |          0 |            |            |        nan   |             |       nan    | Satyam (alternate ticker)                                                |
| KINGFISHER  |          0 |            |            |        nan   |             |       nan    | Kingfisher Airlines — decline to delisting                               |
| RELIANCE    |       7841 | 1994-11-03 | 2026-07-24 |       3220.8 | 2008-01-14  |      1278    | Reliance Industries                                                      |
| ACC         |       7839 | 1994-11-03 | 2026-07-24 |       4636.8 | 1994-11-03  |      1340.9  | ACC — present on the very first session                                  |
| TATASTEEL   |       5127 | 2005-10-17 | 2026-07-24 |       1519.4 | 2021-08-16  |       182.67 | Tata Steel (TISCO)                                                       |
| TISCO       |       2714 | 1994-11-03 | 2005-10-14 |        456.4 | 2004-01-14  |       379    | Tata Steel under its pre-2005 ticker                                     |
| HINDLEVER   |       3145 | 1994-11-03 | 2007-07-18 |       3141.2 | 2000-02-25  |       198.8  | Hindustan Lever, pre-2007 ticker for HINDUNILVR                          |
| DSQSOFTWARE |          0 |            |            |        nan   |             |       nan    | DSQ Software — the 2001 Ketan Parekh scam K-10 basket                    |
| HFCL        |       3796 | 2011-03-09 | 2026-07-24 |        226   | 2026-07-07  |       196.85 | Himachal Futuristic — K-10, 99% drawdown after 2000                      |
| GLOBALTELE  |       2416 | 1995-04-03 | 2005-01-13 |       3310.8 | 2000-03-08  |       114.4  | Global Telesystems — K-10                                                |
| ZEETELE     |       2977 | 1995-02-09 | 2007-02-27 |       6731.6 | 1999-11-30  |       238.35 | Zee Telefilms — K-10                                                     |

These are **unadjusted** closes, so a peak level is the price that printed, not a split-adjusted one.

- **SATYAMCOMP** 2008-12-15..2009-02-15: 42 sessions, close 225.65 -> 46.35 (high 226.55, low 20.30, drawdown -91%)

## 5. The old-era survivorship number

- distinct EQ/BE non-ETF symbols trading **1995-2010**: **2,836**
- of those, **1,636 symbols / 1,579 entities** never appear in the 2016+ data at all — they delisted, merged or were suspended before 2016 and are invisible to *every* dataset in this repo that starts in 2016 or later.
- that is **57.7%** of the 1995-2010 tradable universe. This is the survivorship number for the old era, and it dwarfs the 2016-2019 figure (566 symbols) in the original report.

Sample: `20THCENFIN, A2ZMES, ABANLLOYD, ABANLOYD, ABBALPO, ABBOTTLAB, ABGHEAVY, ABHISHEK, ABSHEKINDS, ABSIND, ACELAB, ACKRUTI, ADANIEXPO, ADARSHCHEM, ADITYAINTL, ADITYASPIN, ADLABSFILM, ADVANIORLI, AEC, AFTEK, AFTEKINFO, AGEEGOLD, AGRE, AGREVOIND, AGRIHATCH, AHMEDELEC, AHMEDFORGE, AIMCOPEST, AIRDECCAN, AKAIMPEX, AKARLAMIN, AKGACOUST, AKRUTI, ALBRMORARJ, ALCHEMIST, ALFALAVAL, ALFREDHERB, ALIANCREDT, ALLIEDRES, ALMBICHEM`

Share of each year's tradable universe that had stopped trading by 2016:

|   year |   symbols |   still_trading_2016plus |   pct_gone |
|-------:|----------:|-------------------------:|-----------:|
|   1995 |      1233 |                      294 |       76.2 |
|   1996 |      1452 |                      340 |       76.6 |
|   1997 |      1491 |                      367 |       75.4 |
|   1998 |      1359 |                      377 |       72.3 |
|   1999 |      1307 |                      388 |       70.3 |
|   2000 |      1263 |                      428 |       66.1 |
|   2001 |      1045 |                      426 |       59.2 |
|   2002 |       952 |                      427 |       55.1 |
|   2003 |       831 |                      425 |       48.9 |
|   2004 |       863 |                      484 |       43.9 |
|   2005 |       952 |                      572 |       39.9 |
|   2006 |      1081 |                      728 |       32.7 |
|   2007 |      1237 |                      893 |       27.8 |
|   2008 |      1321 |                      984 |       25.5 |
|   2009 |      1344 |                     1034 |       23.1 |
|   2010 |      1492 |                     1164 |       22   |
|   2011 |      1567 |                     1262 |       19.5 |
|   2012 |      1593 |                     1325 |       16.8 |
|   2013 |      1589 |                     1370 |       13.8 |
|   2014 |      1577 |                     1414 |       10.3 |
|   2015 |      1615 |                     1513 |        6.3 |

## 6. Does the 2015/2016 seam join cleanly?

The two halves come from different builds, so the first thing to prove is that they are on the **same price basis**. Both are the raw unadjusted tape, so a name quoted on the last 2015 session and the first 2016 session should print an ordinary overnight return. A systematic step would mean one side is adjusted and the merge is worthless.

| seam check                                                 | value   |
|:-----------------------------------------------------------|:--------|
| symbols quoted on both sides of the seam                   | 1,508   |
| median |overnight return|                                  | 1.35%   |
| 90th percentile |overnight return|                         | 5.87%   |
| moves >25% (corporate actions and genuine gaps)            | 1       |
| median signed return (a basis mismatch would show up here) | +0.91%  |

A median absolute overnight move of well under 5% across the seam is an ordinary trading night, and the near-zero *signed* median rules out a one-directional offset. The build asserts this and refuses to write the parquet if the median exceeds 5%. Full per-symbol detail in `db/_boundary_seam_returns.csv`.

Largest seam moves (expected to be corporate actions, not errors):

| symbol     |   close_pre |   close_post |    ret |
|:-----------|------------:|-------------:|-------:|
| VKSPL      |        0.15 |         0.2  | 0.3333 |
| SRGINFOTEC |        0.2  |         0.25 | 0.25   |
| SMPL       |        3    |         3.6  | 0.2    |
| PARASPETRO |        0.25 |         0.3  | 0.2    |
| BSELINFRA  |        2.5  |         3    | 0.2    |
| TPLPLASTEH |      192    |       230.4  | 0.2    |
| INDBANK    |        8.75 |        10.5  | 0.2    |
| SUDAR      |        3.75 |         4.5  | 0.2    |

### Turnover-rank continuity

If the trailing-median rank flowed across the boundary correctly, band membership either side of it should churn at the normal month-to-month rate, not reset.

| month_end   |   501_750 |   751_1000 |   top500 |
|:------------|----------:|-----------:|---------:|
| 2015-07-31  |      24   |       20.8 |      5.6 |
| 2015-08-31  |      21.6 |       20.8 |      5.2 |
| 2015-09-30  |      17.2 |       16   |      4.8 |
| 2015-10-30  |      18.8 |       18.8 |      4.6 |
| 2015-11-30  |      15.6 |       16.4 |      4.4 |
| 2015-12-31  |      23.2 |       25.2 |      4.8 |
| 2016-01-29  |      23.6 |       24.4 |      6   |
| 2016-02-29  |      19.6 |       17.2 |      4.4 |
| 2016-03-31  |      21.2 |       23.6 |      4.4 |
| 2016-04-29  |      20   |       19.2 |      4.4 |
| 2016-05-31  |      21.2 |       21.2 |      5   |
| 2016-06-30  |      26.4 |       24   |      6.8 |
| 2016-07-29  |      26.4 |       28.4 |      6.4 |

(% of the month-end band that was not in the band a month earlier; the 2015-12 -> 2016-01 row is the boundary)

## 7. Universe bands and when they start meaning anything

| band     |   needs rank <= | band_valid_from   |
|:---------|----------------:|:------------------|
| top500   |             500 | 1995-05-31        |
| 501_750  |             750 | 2004-07-30        |
| 751_1000 |            1000 | 2007-01-31        |

`band_valid_from` is the first month-end after which the eligible pool (EQ/BE, non-ETF, non-rights, with a warm turnover rank) stays large enough to fill the band for every month that follows. **Before that date the band is short and is not a like-for-like universe** — `band_full` in `all_market_universes.parquet` marks each row's month as complete or not.

Eligible-name pool at month-ends, by year:

|   date |   min |   median |   max |
|-------:|------:|---------:|------:|
|   1994 |    69 |       96 |   123 |
|   1995 |   280 |      652 |   924 |
|   1996 |   934 |     1074 |  1218 |
|   1997 |   701 |     1168 |  1268 |
|   1998 |   873 |      983 |  1124 |
|   1999 |   914 |     1078 |  1130 |
|   2000 |   813 |      904 |  1092 |
|   2001 |   767 |      824 |   857 |
|   2002 |   707 |      752 |   786 |
|   2003 |   654 |      707 |   734 |
|   2004 |   738 |      757 |   804 |
|   2005 |   807 |      832 |   865 |
|   2006 |   875 |      916 |   970 |
|   2007 |  1001 |     1102 |  1169 |
|   2008 |  1163 |     1206 |  1231 |
|   2009 |  1202 |     1252 |  1285 |
|   2010 |  1302 |     1344 |  1408 |
|   2011 |  1412 |     1438 |  1464 |
|   2012 |  1451 |     1478 |  1496 |
|   2013 |  1286 |     1354 |  1485 |
|   2014 |  1389 |     1470 |  1490 |
|   2015 |  1415 |     1436 |  1474 |
|   2016 |  1459 |     1504 |  1532 |
|   2017 |  1520 |     1538 |  1555 |
|   2018 |  1558 |     1568 |  1588 |
|   2019 |  1544 |     1568 |  1585 |
|   2020 |  1532 |     1556 |  1592 |
|   2021 |  1582 |     1640 |  1711 |
|   2022 |  1748 |     1780 |  1813 |
|   2023 |  1815 |     1828 |  1904 |
|   2024 |  1911 |     1958 |  2012 |
|   2025 |  2033 |     2082 |  2180 |
|   2026 |  2187 |     2226 |  2349 |

**A full band is not a liquid band.** Median daily turnover per name, Rs crore, pre-2016 (the same ladder `REPORT.md` §5 shows for 2016-2026, where the microcap band runs Rs 0.8-15 crore):

|   year |   501_750 |   751_1000 |   top500 |
|-------:|----------:|-----------:|---------:|
|   1994 |   nan     |    nan     |    0.009 |
|   1995 |     0.002 |      0.001 |    0.009 |
|   1996 |     0.003 |      0.001 |    0.02  |
|   1997 |     0.002 |      0.001 |    0.024 |
|   1998 |     0.002 |      0     |    0.029 |
|   1999 |     0.006 |      0.001 |    0.128 |
|   2000 |     0.003 |      0.001 |    0.079 |
|   2001 |     0.001 |      0     |    0.041 |
|   2002 |     0.002 |      0     |    0.091 |
|   2003 |     0.004 |    nan     |    0.306 |
|   2004 |     0.014 |      0.003 |    0.627 |
|   2005 |     0.096 |      0.009 |    1.605 |
|   2006 |     0.107 |      0.01  |    1.99  |
|   2007 |     0.197 |      0.04  |    3.646 |
|   2008 |     0.098 |      0.023 |    2.141 |
|   2009 |     0.16  |      0.035 |    3.585 |
|   2010 |     0.535 |      0.147 |    6.175 |
|   2011 |     0.218 |      0.058 |    4.111 |
|   2012 |     0.194 |      0.046 |    3.762 |
|   2013 |     0.133 |      0.029 |    2.55  |
|   2014 |     0.528 |      0.118 |    6.193 |
|   2015 |     0.63  |      0.174 |    7.686 |

A band being *full* from 1995 says 500 names were quoted, not that 500 names were tradable. Size any pre-2005 backtest against this table, not against the band labels.

## 8. Corporate actions found in 1994-2015

- credible one-session moves >40%: **5,466**
- of those matching a clean split/bonus factor (`ca_flag`): **1,334** -> `db/all_market_ca_candidates_pre2016.csv`
- these are applied in `db/all_market_adjusted.parquet` alongside the 707 curated 2016+ actions, with the same tolerance rules (+/-8% to the nearest clean factor, previous close >= Rs 1, gap <= 5 sessions).

Most common implied factors:

|   implied_factor |   n |
|-----------------:|----:|
|              2   | 754 |
|              5   | 196 |
|             10   | 121 |
|              0.5 | 107 |
|              2.5 |  46 |
|              3   |  41 |
|              4   |  27 |
|              6   |  11 |
|              8   |  10 |
|             20   |   9 |
|              0.4 |   3 |
|             15   |   2 |

By year:

|   year |   actions |
|-------:|----------:|
|   1995 |        21 |
|   1996 |        17 |
|   1997 |        16 |
|   1998 |       206 |
|   1999 |       120 |
|   2000 |       110 |
|   2001 |       182 |
|   2002 |        16 |
|   2003 |        16 |
|   2004 |        35 |
|   2005 |        72 |
|   2006 |        70 |
|   2007 |        61 |
|   2008 |        59 |
|   2009 |        36 |
|   2010 |        98 |
|   2011 |        39 |
|   2012 |        36 |
|   2013 |        30 |
|   2014 |        37 |
|   2015 |        57 |

## 9. Identity stitching in the pre-ISIN era — the weak point

The 1990s legacy bhavcopy has **no ISIN column**; NSE only began printing one in the legacy vintage from **2011-06-22**. So for the earliest era the only key is the ticker itself.

| entity key source (pre-2016 symbols)                  |   symbols |
|:------------------------------------------------------|----------:|
| already carried by the 2016+ database for that symbol |      1623 |
| native ISIN printed in the old bhavcopy               |       306 |
| NSE master (EQUITY_L / SME / ETF list)                |         0 |
| resolved through the symbol-rename chain              |       263 |
| unresolved, synthetic `SYM:<symbol>` key              |      1136 |

For **112** symbols the old bhavcopy printed a *different* ISIN from the one the 2016+ database carries for the same ticker — almost always a face-value change (see the worked examples below). Continuity wins there: the 2016+ key is used, so the company stays one entity. That is the same choice `build_all_market` already made inside the modern era, where it takes each symbol's most frequent ISIN.

**Does the stitch actually work?** Six renames whose answer is checkable by hand:

| pre_2016   | post_2016   | pre_isin     | post_isin    | stitched    | what                                                |
|:-----------|:------------|:-------------|:-------------|:------------|:----------------------------------------------------|
| INFOSYSTCH | INFY        | INE009A01021 | INE009A01021 | yes         | Infosys, renamed 2011                               |
| HINDLEVER  | HINDUNILVR  | INE030A01027 | INE030A01027 | yes         | Hindustan Lever -> Hindustan Unilever, 2007         |
| ZEETELE    | ZEEL        | INE256A01028 | INE256A01028 | yes         | Zee Telefilms -> Zee Entertainment, 2007            |
| TISCO      | TATASTEEL   | INE081A01020 | INE081A01012 | issuer only | Tata Steel, renamed 2005 + face value Rs 10 -> Rs 1 |
| KOTAKMAH   | KOTAKBANK   | INE237A01036 | INE237A01028 | issuer only | Kotak Mahindra, renamed 2004 + face-value change    |
| SATYAMCOMP | TECHM       | INE275A01028 | INE669C01036 | NO          | Satyam -> Mahindra Satyam -> Tech Mahindra, 2013    |

Three of the six join cleanly. The other three expose a limitation that is not about the 1990s at all — **an ISIN's last three characters identify the *security*, not the company**, and they change when a company changes its shares' face value. Tata Steel is `INE081A01020` as TISCO and `INE081A01012` as TATASTEEL: same issuer code `INE081A`, different security. Keying on the full ISIN therefore splits one company into two entities across a stock split of the face value, in *both* eras.

`db/all_market_entities.csv` now carries an **`issuer`** column (the ISIN's first 9 characters) alongside `isin`. The database has **5,406** full-ISIN entities but only **4,731** issuers, and **324** issuers are split across more than one ISIN. Group on `issuer` when you want the company; group on `isin` when you want the security as quoted. The `isin` column in the parquet is unchanged — the 2016+ rows are byte-preserved, so this is an addition, not a re-key.

**Two failure modes, both real:**

1. *Under-stitching.* A company that renamed before ISINs existed (TISCO -> TATASTEEL, HINDLEVER -> HINDUNILVR, SATYAMCOMP -> disappeared) appears as two entities unless NSE's symbol-change file happens to cover it — that file only goes back to the mid-2000s. Treat pre-2005 entity counts as an **upper bound** on the number of distinct companies.

2. *Over-stitching (ticker recycling).* 39 symbols traded before 2016, went dormant for more than three years, and then reappeared under a 2016+ ISIN. Rule 1 above glues those into one entity, which is wrong whenever NSE reissued the ticker to a different company. They are listed in `db/_recycling_suspects.csv`; a study that cares about entity continuity should drop them.

Neither problem touches prices — every row's `(symbol, date, close)` is exactly what the exchange printed. It only affects *joining a 1990s series to a modern one*.

### ETF detection where there is no ISIN

For symbols that resolve to no ISIN the `INF...` fund-range rule cannot fire and only the anchored name regex is left — lower confidence, and it is the era where the regex was never tuned. Two guards:

- **The ISIN prefix vetoes the name.** A symbol carrying a company ISIN (`INE.../IN9...`) is never flagged as a fund on name evidence alone. This rescued **1** pre-2016 symbols, the important one being **KOTAKMAH** — Kotak Mahindra Bank's own pre-2004 ticker, ISIN INE237A01036, which the `^KOTAKM` pattern (written for Kotak's ETF tickers) would otherwise have deleted from the entire 1990s universe. Applied to the 2016+ era this refinement changes nothing — zero symbols there are name-flagged while holding a company ISIN — so the two eras stay consistent.

- **There was almost nothing to detect.** The first Indian ETF (Nifty BeES) listed in **December 2001**; the build flags 2959 ETF rows before 2002, and they are closed-end SBI Magnum fund units, which genuinely are funds.

## 10. Honest limitations specific to this extension

1. **Everything in `REPORT.md` §9 still applies** — unadjusted prices, a >40%
   corporate-action detector, delisting inferred from absence.
2. **The 1990s are thin.** Under 200 names quoted per session in 1994-95 and under
   1,000 until ~1999. Cross-sectional strategies need a cross-section; there isn't one
   before about 2000, and the `top500` band is not full until `band_valid_from` above.
3. **No delivery data, no VWAP, no trade counts before the modern file format.** The
   legacy bhavcopy carries only OHLC, previous close, volume and traded value, so
   `vwap`, `deliv_qty`, `deliv_per` are null for the whole pre-2016 era and
   `trades` is null before the legacy file began carrying it.
4. **Pre-2005 entity identity is ticker-based** (section 9). Renames split a company
   in two; recycled tickers merge two companies into one.
5. **Corporate actions in the 1990s are found by the same >40% detector**, on a market
   where sub-Rs-10 stocks and 5-paise ticks were far more common. The `prev_close >= Rs 1`
   guard is doing more work here than it does after 2016.
6. **Turnover in the 1990s is not comparable to today's** in rupee terms, but the bands
   are cross-sectional ranks, so they remain internally valid — a 1997 `top500` name is
   the 500th most liquid stock of 1997, not a stock that would rank 500th today.
7. **The 2016+ rows were never re-derived from source.** If the original build had a
   parse bug, this extension inherits it; the raw files are gone (`results/record/provenance/DELETIONS.md`)
   and can only be re-downloaded from NSE.
