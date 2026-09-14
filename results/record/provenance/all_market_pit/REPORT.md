# All-market PIT database — build & validation report

_Generated 2026-07-28 00:55 from `data/bhavcopies/sec_bhavdata_full_*.csv` via `data/build_all_market.py`._

## 1. What was built

| item                          | value                    |
|:------------------------------|:-------------------------|
| rows                          | 5,308,737                |
| distinct symbols              | 4,389                    |
| distinct entities (ISIN keys) | 4,058                    |
| trading sessions              | 2,610                    |
| date coverage                 | 2016-01-01 .. 2026-07-24 |
| series kept                   | EQ, BE, BZ, SM, ST       |
| prices                        | UNADJUSTED (as traded)   |
| CA candidates (clean factor)  | 707                      |
| all 1-session moves >40%      | 878                      |

| file                         | size     |
|:-----------------------------|:---------|
| all_market_pit.parquet       | 175.6 MB |
| all_market_universes.parquet | 1.3 MB   |
| all_market_entities.csv      | 0.2 MB   |
| all_market_ca_candidates.csv | 0.1 MB   |
| all_market_large_moves.csv   | 0.1 MB   |

## 2. Coverage: daily symbol counts and session gaps

|   year |   sessions |   min_symbols |   median_symbols |   max_symbols |
|-------:|-----------:|--------------:|-----------------:|--------------:|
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

Symbols quoted per session (monthly median):

```
  3154 |                                                                             #
  2928 |                                                                        ######
  2703 |                                                                   ###########
  2478 |                                                               ###############
  2252 |                                                         #####################
  2027 |                                                 #############################
  1802 |                                      ########################################
  1577 |    ##########################################################################
  1352 |##############################################################################
  1126 |##############################################################################
   901 |##############################################################################
   676 |##############################################################################
   450 |##############################################################################
   225 |##############################################################################
       +------------------------------------------------------------------------------
        2016    2017   2018   2019    2020   2021   2022    2023   2024   2025    2026
```

Average symbols per session by series:

|   date |   BE |   BZ |   EQ |   SM |   ST |
|-------:|-----:|-----:|-----:|-----:|-----:|
|   2016 |   46 |    4 | 1501 |    8 |    0 |
|   2017 |  105 |    7 | 1486 |   38 |    0 |
|   2018 |  138 |   19 | 1495 |   83 |    2 |
|   2019 |  135 |   27 | 1502 |   75 |    0 |
|   2020 |  148 |   40 | 1494 |   60 |    0 |
|   2021 |  184 |   38 | 1564 |   61 |    1 |
|   2022 |  144 |   27 | 1767 |   76 |    3 |
|   2023 |  206 |   26 | 1814 |  135 |    8 |
|   2024 |  298 |   23 | 1877 |  241 |   59 |
|   2025 |  222 |   31 | 2136 |  284 |  122 |
|   2026 |  167 |   32 | 2425 |  357 |   91 |

NSE weekend sessions present in the data (Diwali muhurat and disaster-recovery drills — these are real sessions, but muhurat is a ~1 hour window, so treat their returns and liquidity with care):

| date       |   symbols |   turnover_cr | weekday   |
|:-----------|----------:|--------------:|:----------|
| 2019-10-27 |      1684 |          5801 | Sunday    |
| 2020-11-14 |      1752 |          9485 | Saturday  |
| 2024-01-20 |      2341 |         80409 | Saturday  |
| 2024-05-18 |      2374 |         15420 | Saturday  |

- business days with no bhavcopy and not on NSE's holiday list: **83**
- runs of >3 such consecutive days: **0** (none — no unexplained gaps)

## 3. Cross-check against `data/equities_csv` (which is ADJUSTED)

Bhavcopy is unadjusted, `equities_csv` is adjusted, so the correct expectation is:
closes agree **exactly after** a symbol's last corporate action, and differ by a
clean cumulative factor **before** it. Equality everywhere would mean our data is
silently adjusted; disagreement everywhere would mean a data error.

The ratio `adjusted_close / our_close` should therefore sit on a **staircase**: flat
at 1.0 after the last corporate action, and stepping down by the cumulative CA factor
as you go back in time. Each step is a corporate action, which lets this section double
as a **recall test of `ca_flag`** — every step is an action we should have flagged.

- symbols compared: **60** (95,617 overlapping symbol-days)
- symbols whose ratio ends at exactly 1.0 (our recent closes ARE the adjusted source's closes): **60/60**
- symbols with no corporate action in the window (ratio flat at 1.0 throughout): **39**

Corporate actions implied by the adjusted source: **29** across these symbols.

| corporate actions                                                     |   n | ca_flag recall   |
|:----------------------------------------------------------------------|----:|:-----------------|
| printed a >40% move on the ex-date (inside ca_flag's detection range) |  17 | 100% caught      |
| printed a <=40% move (below the detection floor by design)            |  12 | 0% caught        |

`price_impact_pct` is the move the action *should* have caused; `observed_move_pct` is what the stock actually printed that session. They differ when the stock moved the other way on the ex-date — PTL's 1:1 bonus below landed on a +20% circuit day, so the tape only showed -40.0% and no clean 0.5 ratio existed to match.

This is the honest characterisation of `ca_flag`: it is a **>40% move detector**, so it finds nearly every split and large bonus and finds almost none of the small ones (a 1:2 bonus is only a -33% move, a 5% dividend adjustment far less).

Largest actions the flag missed:

| symbol     | date       |   factor |   price_impact_pct |   observed_move_pct |
|:-----------|:-----------|---------:|-------------------:|--------------------:|
| PTL        | 2021-12-23 |   2      |               50   |                40   |
| UEL        | 2025-06-02 |   1.68   |               40.5 |                37.5 |
| HARDWYN    | 2022-07-25 |   1.4991 |               33.3 |                30   |
| BPCL       | 2017-07-13 |   1.5    |               33.3 |                32.9 |
| KANPRPLA   | 2021-09-15 |   1.5    |               33.3 |                26.7 |
| ITC        | 2016-07-01 |   1.5    |               33.3 |                31.5 |
| DTIL       | 2021-08-05 |   1.5    |               33.3 |                33.5 |
| HARDWYN    | 2024-12-27 |   1.3999 |               28.6 |                34.3 |
| UEL        | 2024-09-23 |   1.25   |               20   |                16   |
| IBULHSGFIN | 2024-02-01 |   1.1219 |               10.9 |                12.9 |

Random (symbol, date) spot-checks — `ratio` of 1.0 means the adjusted source carries the identical raw close on that date:

| symbol     | date       |   bhav_close |   adj_close |   ratio |
|:-----------|:-----------|-------------:|------------:|--------:|
| MAHLIFE    | 2016-06-23 |       456.75 |      130.66 |  0.2861 |
| WIPRO      | 2019-08-26 |       249.1  |      124.55 |  0.5    |
| KIRLOSENG  | 2020-11-19 |       108.3  |      108.3  |  1      |
| DCMFINSERV | 2023-05-08 |         5.2  |        5.2  |  1      |
| SIMPLEXINF | 2018-04-16 |       565.95 |      565.95 |  1      |
| KSHITIJPOL | 2024-11-11 |         5.29 |        5.29 |  1      |
| SAMPANN    | 2025-03-28 |        26.07 |       26.07 |  1      |
| SBIN       | 2024-10-08 |       781.45 |      781.45 |  1      |
| ENGINERSIN | 2020-12-14 |        79.05 |       79.05 |  1      |
| HONAUT     | 2017-06-15 |     11481.7  |    11481.7  |  1      |
| MMP        | 2024-09-09 |       371.55 |      371.55 |  1      |
| REPL       | 2024-07-24 |       172.14 |      172.14 |  1      |
| KOTAKBANK  | 2017-08-09 |       992.4  |      198.48 |  0.2    |
| MARALOVER  | 2017-03-23 |        43.6  |       43.6  |  1      |
| DHUNINV    | 2022-05-04 |       670.55 |      670.55 |  1      |
| OAL        | 2020-11-26 |       503.65 |      503.65 |  1      |
| HEALTHADD  | 2025-05-21 |       141.35 |       14.14 |  0.1    |
| WEBELSOLAR | 2024-07-23 |       562.35 |       56.24 |  0.1    |
| BAGFILMS   | 2018-02-02 |         5.65 |        5.65 |  1      |
| LOWVOLIETF | 2025-03-28 |        20.54 |       20.54 |  1      |

- exact matches: **15/20** (the rest sit before a split/bonus and differ by that factor)

## 4. Survivorship hole this closes

- distinct symbols trading 2016–2019 (EQ/BE, non-ETF): **1,890**
- of those, **566 symbols / 542 distinct ISINs** have no file in `equities_csv` — they are invisible to every backtest built on that source.
- `equities_csv` holds 2,734 symbols; this database holds 4,389.

Named dead-company probes:

| symbol     | in_all_market   |   sessions | first      | last       |   last_close | in_equities_csv   |
|:-----------|:----------------|-----------:|:-----------|:-----------|-------------:|:------------------|
| DHFL       | yes             |       1345 | 2016-01-01 | 2021-06-11 |        16.7  | False             |
| JETAIRWAYS | yes             |       2172 | 2016-01-01 | 2024-11-07 |        34.16 | False             |
| MANPASAND  | yes             |        998 | 2016-01-01 | 2020-06-29 |         5.85 | False             |
| RCOM       | yes             |       2314 | 2016-01-01 | 2026-07-24 |         0.82 | True              |
| IL&FSTRANS | yes             |       2607 | 2016-01-01 | 2026-07-24 |         2.02 | True              |
| VIDEOIND   | yes             |       1345 | 2016-01-01 | 2021-06-15 |         7.35 | False             |
| KWALITY    | yes             |       1273 | 2016-01-01 | 2021-02-23 |         2.2  | False             |
| SINTEX     | yes             |       1581 | 2016-01-01 | 2023-02-10 |         2.3  | False             |
| ALOKTEXT   | yes             |       1007 | 2016-01-01 | 2020-01-30 |         3.3  | False             |
| RELCAPITAL | yes             |       1824 | 2016-01-01 | 2024-02-26 |        12.35 | False             |

Sample of recovered dead names: `3IINFOTECH, 8KMILES, AARVEEDEN, ABCIL, ABGSHIP, ABIRLANUVO, ABMINTLTD, ACROPETAL, ADHUNIK, ADHUNIKIND, ADI, ADLABS, ADORWELD, ADVANTA, AFL, AGCNET, AGLSL, AGRODUTCH, AICHAMP, AIFL, AIL, AIONJSW, ALBK, ALCHEM, ALLSEC, ALOKTEXT, ALPSINDUS, ALSTOMT&D, AMTEKAUTO, AMTL, ANANDAMRUB, ANDHRABANK, ANDHRACEMT, ANGIND, ANKITMETAL, ANSALHSG, ARCOTECH, ARROWCOAT, ARROWTEX, ARSHIYA`

**Attrition — this is the survivorship bias, measured.** Share of each historical band that no longer trades as of 2026-07-24. A survivor-only price source silently drops exactly these names, which is why microcap backtests built on one look so good:

| month_end   |   501_750 |   751_1000 |   top500 |
|:------------|----------:|-----------:|---------:|
| 2016-06-30  |      26   |       30.8 |     24.2 |
| 2018-06-29  |      19.6 |       20.4 |     18.4 |
| 2020-06-30  |      16.8 |       15.2 |     12.4 |
| 2022-06-30  |       7.6 |        7.6 |      9.8 |
| 2024-06-28  |       6.4 |        4   |      4.4 |
| 2026-06-30  |       0   |        0.4 |      0.4 |

(values are % of that month-end's band that has since stopped trading)

## 5. Microcap band (`501_750`) sanity

Bands rank by **trailing 63-session median turnover**, so they are liquidity bands, not market-cap bands: an illiquid large company can sit below a heavily traded small one.

**ETF exclusion heuristic**, in order of authority:
1. **ISIN prefix** — Indian company shares are issued in the `INE...` range, while ETF and other fund units fall in the `INF...` range. This is structural and catches every fund whose ISIN we could resolve.
2. **NSE's own ETF security list** (`eq_etfseclist.csv`), for symbols whose ISIN we could not resolve.
3. **An anchored symbol regex** (`BEES$`, `ETF$`, `ETF\d`, `^NETF`, `SDL\d`, ...) for ETFs that have since delisted and so appear on neither list. The anchoring matters: an unanchored `ETF` also matches JETFREIGHT, a real logistics company.

Rights entitlements (`XYZ-RE`, tradable for a few weeks after a rights issue) are excluded the same way.

Why the ISIN rule leads: a name-based heuristic misses fund tickers named purely after the underlying with an AMC prefix and no `ETF` token — AXISGOLD, AXISNIFTY, AXSENSEX, KOTAKGOLD, UTINEXT50, NIFMID150 and friends. It also produces false positives that are worse than the misses, because they silently delete real companies from the universe: a `GOLD` substring rule kills Shanti Gold International, a `VALUE` rule kills iValue Infosolutions, and an unanchored `ETF` rule kills Jet Freight Logistics. The ISIN range never looks at the name, so it gets all of these right by construction. It resolved 78 such symbols that the name rules alone had missed.

**2017-10-31** — 250 names, 250 traded that session. First 12: `DALMIASUG, DAAWAT, RPPINFRA, VADILALIND, MIRCELECTR, SWANENERGY, HTMEDIA, AIAENG, ASHOKA, JKLAKSHMI, ORIENTCEM, GVKPIL`

**2021-04-30** — 250 names, 250 traded that session. First 12: `HGS, PCJEWELLER, TIRUMALCHM, ITI, SAREGAMA, BBTC, FACT, ZENSARTECH, SIS, HINDOILEXP, KPRMILL, UFLEX`

**2026-07-24** — 250 names, 250 traded that session. First 12: `IRCON, LLOYDSENT, CAPLIPOINT, RELIGARE, BHARTIHEXA, MOBIKWIK, PRICOLLTD, FIRSTCRY, HEXT, BALUFORGE, TANLA, MANORAMA`

Band sizes (last 3 month-ends):

| date                | band     |   n |   traded |
|:--------------------|:---------|----:|---------:|
| 2026-05-29 00:00:00 | 501_750  | 250 |      250 |
| 2026-05-29 00:00:00 | 751_1000 | 250 |      250 |
| 2026-05-29 00:00:00 | top500   | 500 |      500 |
| 2026-06-30 00:00:00 | 501_750  | 250 |      250 |
| 2026-06-30 00:00:00 | 751_1000 | 250 |      250 |
| 2026-06-30 00:00:00 | top500   | 500 |      500 |
| 2026-07-24 00:00:00 | 501_750  | 250 |      250 |
| 2026-07-24 00:00:00 | 751_1000 | 250 |      250 |
| 2026-07-24 00:00:00 | top500   | 500 |      500 |

Median daily turnover per name, by band (Rs crore) — the liquidity ladder these bands represent, and the number that decides whether a strategy in the microcap band is actually executable:

|   year |   501_750 |   751_1000 |   top500 |
|-------:|----------:|-----------:|---------:|
|   2016 |      0.84 |       0.3  |     8.59 |
|   2017 |      1.66 |       0.59 |    16.06 |
|   2018 |      1.33 |       0.44 |    16.7  |
|   2019 |      0.68 |       0.21 |    10.54 |
|   2020 |      1.16 |       0.29 |    15.85 |
|   2021 |      4.07 |       1.43 |    34.02 |
|   2022 |      4.32 |       1.63 |    34.34 |
|   2023 |      7.09 |       3.04 |    49.36 |
|   2024 |     13.32 |       5.7  |    88.06 |
|   2025 |     12.09 |       5.12 |    74.14 |
|   2026 |     15.65 |       6.96 |   101.62 |

### Companion: true market-cap bands

The bands above are **liquidity** bands. For SEBI/AMFI's official **market-cap** definition (rank 1-100 large, 101-250 mid, 251+ small) see `db/all_market_universes_mcap.parquet`, built by `data/tools/fetch_amfi_mcap.py` from AMFI's half-yearly lists and joined to this database. Use that when you need real size buckets; use the turnover bands when you need tradability.

- 219,074 month-end rows across 102 months (2018-02 to 2026-07)
- coverage: **83.0%** of month-end rows matched to an AMFI company, **89.2%** excluding ETFs
- it starts in 2018-02, not 2016-01: AMFI's lists only begin with the 2017H2 period following SEBI's Oct-2017 categorization circular, so the turnover bands here are the only PIT universe available for 2016-2017.

## 6. Identity stitching

The modern `sec_bhavdata_full` files carry **no ISIN column**. Native ISIN is available only from the legacy bhavcopy vintage, which NSE stopped publishing after **2019-09-30**. Everything after that is resolved from NSE's current equity / SME / ETF masters and the official symbol-change list.

| ISIN source                                      |   symbols |
|:-------------------------------------------------|----------:|
| native ISIN in the bhavcopy itself               |      2167 |
| NSE master (EQUITY_L / SME / ETF list)           |      1824 |
| resolved through the symbol-rename chain         |       115 |
| unresolved, given a synthetic `SYM:<symbol>` key |       283 |

- entities whose ISIN maps to more than one symbol (renames): **301**
| isin         | symbol lineage                    |
|:-------------|:----------------------------------|
| IN9623B01058 | FRLDVR -> FELDVR                  |
| INE007B01023 | GEOJITBNPP -> GEOJITFSL           |
| INE00C501018 | AMBANIORG -> AMBANIORGO           |
| INE00FF01025 | AMIORG -> ACUTAAS                 |
| INE00ZE01026 | AHL -> AFSL                       |
| INE010A01011 | PRISMCEM -> PRSMJOHNSN            |
| INE010B01027 | CADILAHC -> ZYDUSLIFE             |
| INE019C01026 | HCIL -> HSCL                      |
| INE019J01013 | MICROSEC -> SASTASUNDR -> HEALTHX |
| INE020G01017 | AFL -> INSPIRISYS                 |
| INE023M01027 | PRAKASHCON -> SETUINFRA           |
| INE034H01016 | STOREONE -> SORILINFRA            |
| INE034S01021 | ARVINFRA -> ARVSMART              |
| INE035801013 | SAH -> AERONEU                    |
| INE03Q201024 | GLS -> ALIVUS                     |

## 7. Corporate-action flags (prices are NOT adjusted)

- `ca_flag` rows: **707** of **878** single-session moves >40%.
- `db/all_market_ca_candidates.csv` — moves matching a clean split/bonus factor.
- `db/all_market_large_moves.csv` — every >40% move, flagged or not, so a repair pass can review the ones the clean-factor test missed (a bonus landing on a day the stock also crashed will not match a clean ratio).

Most common implied factors:

|   implied_factor |   n |
|-----------------:|----:|
|              2   | 268 |
|              5   | 142 |
|             10   | 142 |
|              3   |  49 |
|              4   |  41 |
|              2.5 |  26 |
|              8   |  12 |
|              6   |   7 |
|            100   |   7 |
|             20   |   6 |
|             15   |   4 |
|             12   |   1 |

## 8. How to use it

```python
import pandas as pd
px   = pd.read_parquet("data/db/all_market_pit.parquet")
univ = pd.read_parquet("data/db/all_market_universes.parquet")

# PIT microcap universe as of a month-end
names = univ[(univ.date == "2019-06-28") & (univ.band == "501_750")].symbol

# a custom band: the 300 most liquid names outside the top 200
d = px[px.date == "2019-06-28"]
d = d[d.series.isin(["EQ", "BE"]) & ~d.is_etf & d.turnover_rank.notna()]
d = d.sort_values("turnover_rank")
custom = d.iloc[200:500].symbol
```

## 9. Honest limitations

1. **Prices are unadjusted.** Any price-level or return-based work must either skip
   `ca_flag` days or repair them first. Chaining raw closes across a 1:1 bonus produces a
   fictitious -50% day.
2. **`ca_flag` is a >40% move detector, not a corporate-action feed.** Section 3 measures this
   against an independently adjusted source: of the corporate actions that printed a >40% move
   on the ex-date it caught **100%**, and of those that printed 40% or less it caught **none**.
   So splits and 1:1 bonuses are reliably flagged, while 1:2 bonuses (a -33% move), small
   bonuses and dividend adjustments are systematically invisible. It also cannot distinguish a
   1:1 bonus from a genuine -50% crash that lands near 0.5, so the file is a list of
   *candidates*, not confirmed events. For work that needs full corporate-action coverage,
   join an actual CA feed; this flag is a safety net, not a substitute.
3. **ISIN is not native to the modern files.** `sec_bhavdata_full` carries no ISIN column.
   NSE last published the ISIN-bearing legacy vintage on **2019-09-30**; after that ISIN is
   resolved from NSE's current equity/SME/ETF masters and the official symbol-change list.
   **283 symbols** (mostly names that both listed and delisted inside the ISIN-less era, plus
   some SME scrips) could not be resolved and carry a synthetic `SYM:<symbol>` key — still a
   stable entity key, but one that will not stitch across a rename.
4. **Turnover bands are liquidity bands, not size bands.** No market-cap data is present.
5. **Delisting is inferred from absence**, not from a delisting notice; a symbol simply stops
   appearing. Suspensions look identical to delistings.
6. **No adjustment for the `BZ`/`ST` series' trading restrictions** — those names are in the
   database but are often not realistically tradable. The universe bands use `EQ`/`BE` only.
7. **NSE's archive lies about dates.** Requesting a market holiday returns the *previous*
   session's file under the holiday's name; 84 of 2,689 downloads were affected. The build
   keys every row on the `DATE1` field inside the file, not the filename, and collapses the
   duplicates — but anything else reading `data/bhavcopies/` directly must do the same or it
   will invent ~84 phantom sessions of stale prices. Two files needed manual repair
   (2019-09-30, which NSE serves as June data, recovered from the legacy zip archive; and
   2022-08-08, which NSE serves as an xlsx named `.csv`).
8. **Four weekend sessions are real** (Diwali muhurat, disaster-recovery drills). Muhurat is a
   ~1 hour window, so its volume and returns are not comparable to a normal session.
9. **The microcap band was genuinely illiquid before 2021.** The `501_750` band's median name
   traded under Rs 2 crore a day from 2016 to 2020 (and the `751_1000` band under Rs 0.6
   crore). Any backtest there must model impact and cap position size, or it will book returns
   that were never takeable. Turnover has risen roughly ten-fold since, so a strategy validated
   on 2024-26 liquidity is not validated on 2016-20 liquidity.
10. **Attrition is not only a microcap phenomenon.** 24% of the June-2016 `top500` band has
   also stopped trading, so a survivor-only source distorts large-cap studies too.
