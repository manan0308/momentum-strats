# Corporate-action evidence closeout

> **STALE EVIDENCE SNAPSHOT — DO NOT USE FOR CURRENT RESULTS.** The canonical
> adjusted panel was rebuilt on 2026-08-10 after this report, increasing applied
> actions from 2,296 to 2,356. This report attests to SHA-256 `fd2eb184...`, while
> the current panel is `6f58f195...` in generation
> `20260810T062449.687895Z-c32ea3375bf1`. See `INVALIDATED.json`; a fresh audit report
> is required before corrected backtests are published.

Generated 2026-08-10. This audit closed the three standing evidence gaps without
changing the raw PIT tape: three official-ratio refusals, 44 unapplied sub-40%
actions, and 24 inferred repairs without an official counterpart.

## Canonical result

- Applied action count: **2,296**.
- Official/manual correction layer: **156 rows** — 82 additions, 61 re-factors
  or same-factor evidence confirmations, 13 withdrawals.
- Sub-40% layer: **184 applied of 227**, leaving **43 explicit non-applications**.
- Unverified inferred repairs: **0**. The former 24 resolved into 16 proved
  share-count actions and eight false repairs.
- Official refusals: **2**. SUNTV was resolved; LAKSHVILAS and AHLEAST remain.
- Raw `all_market_pit.parquet`, universes, and entity lineage were not rebuilt.

## Proved fixes

### Eight false inferred repairs withdrawn

| Symbol | Date | Old factor | Why it is not a share-count action |
|---|---:|---:|---|
| COREPROTEC | 2008-10-13 | 2.5 | genuine high-volume market crash; the issuer later suffered the same lender/margin-selling pattern |
| UNITECH | 2008-10-24 | 2 | contemporaneous reports record a one-day halving during the GFC; company filing retained Rs2 face value |
| PIRGLASS | 2009-08-11 | 2 | 7:2 rights issue at Rs30; rights value transfer is not a split |
| WEIZMANIND | 2010-12-08 | 3 | demerger of forex and power businesses into resulting companies |
| GTL | 2011-06-20 | 2.5 | reported 62% panic selloff tied to debt, fund-raising and rumours |
| COREEDUTEC | 2013-02-25 | 2.5 | reported 62% pledged-share/margin crash |
| FINANTECH | 2013-08-01 | 3 | NSEL contract suspension/news crash |
| FOURSOFT | 2013-10-17 | 3 | Rs29 special dividend plus 50% capital repayment, recorded by SEBI |

Primary/contemporaneous evidence includes the [SEBI Four Soft order](https://www.sebi.gov.in/sebi_data/attachdocs/aug-2019/1565704620655.pdf),
[SEBI NSEL/FTIL record](https://www.sebi.gov.in/sebi_data/attachdocs/mar-2018/1520937673925.pdf),
[GTL crash report](https://www.financialexpress.com/archive/gtl-scrips-crash-on-intense-selling/806317/),
and [Core Education crash report](https://www.business-standard.com/article/markets/core-education-falls-80-in-three-days-on-margin-calls-113022700109_1.html).

### Seventeen actions confirmed and retained

The 16 real rows from the old unverified ledger plus SUNTV are now pinned in
`MANUALLY_VERIFIED_ACTIONS`, so regeneration cannot send them back to review.

| Symbol | Date | Factor | Proved action |
|---|---:|---:|---|
| NIRMA | 2007-03-14 | 2 | Rs10 to Rs5 subdivision |
| SUNTV | 2007-07-23 | 4 | Rs10 to Rs5 subdivision and 1:1 bonus |
| MBSWITCH | 2012-12-21 | 10 | Rs10 to Re1 subdivision |
| VIKASGLOB | 2014-03-27 | 10 | 10-for-1 subdivision |
| VIKASGLOB | 2014-11-13 | 2.5 | 3:2 bonus |
| TIDEWATER | 2016-03-16 | 4 | Rs10 to Rs5 subdivision and 1:1 bonus |
| EXCEL | 2018-01-23 | 3 | 2:1 bonus |
| PHILIPCARB | 2018-04-19 | 5 | Rs10 share split into five Rs2 shares |
| MCDOWELL-N | 2018-06-15 | 5 | 1:5 stock split |
| GUJGASLTD | 2019-01-15 | 5 | Rs10 to Rs2 subdivision |
| KARDA | 2020-07-02 | 5 | Rs10 to Rs2 subdivision |
| TIDEWATER | 2021-07-26 | 5 | Rs5 to Rs2 subdivision and 1:1 bonus |
| KARDA | 2021-08-12 | 10 | Rs2 to Re1 subdivision and 4:1 bonus |
| GODHA | 2022-01-20 | 2 | 1:1 bonus |
| INTEGRA | 2022-02-07 | 3 | Rs3 to Re1 subdivision; first post-action tape print |
| GODHA | 2022-03-24 | 10 | Rs10 to Re1 subdivision |
| TIPSINDLTD | 2023-04-21 | 10 | Rs10 to Re1 subdivision |

The decisive SUNTV source is its [BSE-filed 2006-07 annual report](https://www.bseindia.com/HIS_ANN_RPT/HISTANNR/2007/SUN_TV_NETWORK_LTD-532733-MARCH-2007.PDF),
which states both legs under the same book closure. Other primary examples:
[PHILIPCARB](https://www.bseindia.com/xml-data/corpfiling/AttachHis/76e0fafc-7e9e-42e5-8ccf-54052c9e893d.pdf),
[MCDOWELL-N](https://www.bseindia.com/bseplus/annualreport/532432/5324320319.pdf),
[GUJGASLTD](https://www.bseindia.com/bseplus/AnnualReport/539336/5393360319.pdf),
[KARDA](https://www.bseindia.com/bseplus/AnnualReport/541161/68958541161.pdf),
[TIDEWATER](https://www.bseindia.com/bseplus/AnnualReport/590005/73959590005.pdf),
[INTEGRA](https://www.integraessentia.com/wp-content/uploads/2022/11/6BM_Outcome-22.12.2021.pdf),
and [TIPSINDLTD](https://www.bseindia.com/xml-data/corpfiling/Attachhis/0fef3542-280c-4279-8bfe-b3661e1c223f.pdf).

### One newly arrived sub-40 action added

HARDWYN 2026-07-28, bonus 2:5, factor 1.4. The tape moved -26.3% versus
-28.6% theoretical, a 2.3 percentage-point difference inside the existing
7.1-point tolerance. Its absence was a stale 183-row layer, not an evidence refusal.

## Remaining 43 sub-40 non-applications

These stay unapplied. The exact machine-readable population is the set difference
between `all_market_ca_sub40_official.csv` and `all_market_ca_fixes_sub40.csv`.

Highest backtest priority, but still ambiguous: **KARURVYSYA 2018-08-14,
TTKPRESTIG 2019-05-15, MANINFRA 2021-11-17, BERGEPAINT 2023-09-22,
GOLDIAM 2026-07-10**. Each was inside the causal top 500 near the event. TTKPRESTIG
and BERGEPAINT are near the tape tolerance boundary; price-band or independent BSE
bar evidence could resolve them. The other three diverge too far to adjust blindly.

Composite or non-equity events — keep unapplied: **SCICI 1995-08-02,
UNIWESTBNK 2006-01-17, LAKSHVILAS 2006-11-17, RADIOCITY 2023-01-13,
TVSHLTD 2023-03-24**. The last two issued NCRPS, not equity bonus shares.

Economically unmeasurable tiny ratios — keep unapplied: **GODREJIND 2015-01-05,
INFINITE 2017-11-01, AJRINFRA 2013-01-23**. Suspended/stale prior close — keep
unapplied: **VIJIFIN 2017-08-04**.

Tape mismatch requiring a price-band circular, independent BSE close, or a second
official leg before any repair: **OPTOCIRCUI 2007-10-25, BANKRAJAS 2008-09-18,
GUJNRECOKE 2008-10-17, BIRLAPOWER 2010-10-20, PRADIP 2013-02-12,
TTML 2013-08-07, OMAXE 2013-11-11, GMBREW 2014-05-16,
GMBREW 2016-05-30, GATECH 2017-01-10, MUTHOOTCAP 2017-06-12,
AURUS 2017-07-12, PANAMAPET 2017-10-03, IGARASHI 2018-09-27,
CUPID 2018-10-11, DVL 2021-08-05, MITTAL 2021-08-31,
BHARATGEAR 2022-09-27, AHLEAST 2022-10-06, RUCHIRA 2022-10-10,
SADHNANIQ 2023-07-05, DPWIRES 2023-11-08, AXITA 2023-12-22,
SBC 2024-01-19, ORIENTTECH 2026-01-05, IVC 2008-07-28,
RSSOFTWARE 2010-06-21, ENTEGRA 2011-09-26, DIAPOWER 2013-08-26**.

## Exact data impact

Relative to the prior 2,303-action generation, adjustment factors changed on
**14,151 rows across nine symbols**:

| Symbol | Changed rows | Affected dates | New/old cumulative factor |
|---|---:|---|---:|
| UNITECH | 3,331 | 1995-01-02..2008-10-23 | 0.5 |
| WEIZMANIND | 2,804 | 1995-02-03..2010-12-07 | 0.333333 |
| FOURSOFT | 2,379 | 2004-03-12..2013-10-15 | 0.333333 |
| FINANTECH | 2,009 | 2005-06-20..2013-07-31 | 0.333333 |
| GTL | 1,590 | 2005-01-14..2011-06-17 | 0.4 |
| HARDWYN | 1,060 | 2022-04-12..2026-07-27 | 1.4 |
| COREEDUTEC | 364 | 2011-09-07..2013-02-22 | 0.4 |
| COREPROTEC | 346 | 2007-05-25..2008-10-10 | 0.4 |
| PIRGLASS | 268 | 2008-05-12..2009-08-10 | 0.5 |

## Protected 2014-01-01..2026-07-24 window

The full-value digest changed from `d129c580...` to `52e848d3...`. This is expected:
HARDWYN's 2026-07-28 factor back-scales its 1,059 earlier protected-window rows.
Reconstructing both action generations on the same unchanged PIT tape, the
scale-free return/signal digest is identical before and after:
`0977a1dfd03b0e69a6a402dc54efca13968bfefaecfbe5984849af21ee7f788c`.

Therefore percentage returns, normalized OHLC paths, turnover ranks and action flags
inside the old research window are invariant. Absolute prices and quantities are not;
whole-share rounding and fixed-fee backtests must be rerun and old full-file Modal
lineage must be treated as provisional.

The exact hash contract and scripts live beside this report in `MANIFEST.json`,
`hash_adjusted_window.py`, and `compare_action_generations.py`.

## Validation

`uv run python run_tests.py` passed **19/19 suites** in 269 seconds, including
256 backtest tests, 69 pipeline tests, 35 round-3 tests (4 source-dependent skips),
refresh-safety, rerun-manifest, ML, screener, visualiser and webapp suites.
The canonical adjusted parquet SHA-256 is
`fd2eb184b8bc7a01e0e8e34449967fcbd06488a028746ba12589a7b2248e4f5b`.
