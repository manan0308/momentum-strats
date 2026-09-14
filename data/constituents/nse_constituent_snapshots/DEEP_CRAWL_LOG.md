# Deep Crawl Log — PIT constituents & index history

Run date: 2026-07-28. Scope: NIFTY Smallcap 250, Microcap 250, Midcap 150, plus
any Nifty 500 material found along the way.

Two things came out of this run:

1. **Full index price history** for Smallcap 250 / Midcap 150 / Microcap 250
   (and four bonus indices) back to their base dates, pulled live from
   niftyindices.com. This is exact, vendor-published data.
2. **149 rolled constituent snapshots** reconstructed from NSE Indices
   press-release add/drop events, anchored on and validated against the
   verified Wayback snapshots. These are *reconstructions*, accuracy measured
   and recorded per segment, filenames suffixed `_rolled`.

Wayback itself yielded exactly **one** new verified snapshot. The archive is
genuinely exhausted — see "What provably does not exist" below.

---

## 1. Wayback CDX — exhaustive sweep

Two passes were run.

**Pass A — domain-wide regex sweep.** For each of `niftyindices.com` (matchType
domain), `www.niftyindices.com`, `nseindia.com`, `www.nseindia.com`,
`www1.nseindia.com`, `archives.nseindia.com`, `nsearchives.nseindia.com`
(matchType prefix), crossed with four filename regexes covering
`smallcap250|smallcap_250|SMALLCAP250`, `midcap150|…`, `microcap250|…`,
`nifty500|…`, all `.csv`, `collapse=digest`. 28 queries.

| Domain | smallcap250 | midcap150 | microcap250 | nifty500 |
| --- | ---: | ---: | ---: | ---: |
| niftyindices.com (domain) | 3 | 3 | 0 | 24 |
| www.niftyindices.com | 3 | 3 | 0 | 24 |
| nseindia.com | 0 | 0 | 0 | 2 |
| www.nseindia.com | 0 | 0 | 0 | 2 |
| www1.nseindia.com | 0 | 0 | 0 | 2 |
| archives.nseindia.com | 1 | 2 | 1 | 7 |
| nsearchives.nseindia.com | 1 | 1 | 1 | 1 |

Most `nifty500` hits are *other* indices whose filenames contain the string
(`ind_nifty500Momentum50_list.csv`, `ind_nifty500Quality50_list.csv`,
`ind_nifty500Multicap502525_list.csv`, …), not the Nifty 500 list itself.

**Pass B — per-URL capture enumeration.** 38 exact URLs (every host × every
filename variant tried: `ind_niftysmallcap250list.csv`,
`ind_niftysmallcap250_list.csv`, `ind_niftymidcap150list.csv`,
`ind_niftymidcap150_list.csv`, `ind_niftymicrocap250_list.csv`,
`ind_niftymicrocap250list.csv`, `ind_nifty500list.csv`, under both
`/IndexConstituent/` and `/content/indices/`). No `collapse`, so every capture
was listed; captures were grouped by content digest and up to 4 timestamps per
digest were fetched via `http://web.archive.org/web/<TS>id_/<original>` until
one returned a real CSV.

Result — distinct content versions ever archived, anywhere:

| Index | Distinct digests | Fetched OK | New to this repo |
| --- | ---: | ---: | ---: |
| Smallcap 250 | 4 | 3 | 0 |
| Midcap 150 | 3 | 3 | 0 |
| Microcap 250 | 2 | 2 | 0 |
| Nifty 500 | 11 | 9 | **1** |

**New verified snapshot: `nifty500/snapshot_20200725.csv`** — 501 rows, from
`https://www1.nseindia.com/content/indices/ind_nifty500list.csv`, Wayback
timestamp `20200725142023`. This fills the old 2019-02 → 2022-10 hole. It was
missed previously because the earlier crawl's `www1.nseindia.com` probes were
run year-by-year with a regex that returned 0 rows; a prefix match finds it.

Digests that exist in CDX but will not replay (Wayback stored NSE's bot-block
page, not the CSV): smallcap250 `20260404124710`, nifty500 `20220504103923`,
`20230404164710`, `20240226224931`, `20260530123407`. These are the same
entries already marked `valid=FALSE` in `MANIFEST.csv`; retrying them with
different timestamps and headers did not help, so they are permanently dead.

## 2. niftyindices.com live API — index values (major win)

The site is directly reachable and its ASP.NET back end is open. The endpoint
moved from the old `Backpage.aspx/getHistoricaldatatabletoString` (now 302s to
an error page) to:

```
POST https://niftyindices.com/BackPage/getHistoricaldatatabletoString
Content-Type: application/json; charset=UTF-8
Referer: https://niftyindices.com/reports/historical-data
{"cinfo":"{'name':'NIFTY SMALLCAP 250','startDate':'01-Apr-2005','endDate':'31-Dec-2005','indexName':'NIFTY SMALLCAP 250'}"}
```

Returns `HistoricalDate/OPEN/HIGH/LOW/CLOSE` rows. Queried year by year, ~1 s
apart. `/BackPage/getTotalReturnIndexString` works the same way and would give
TRI if wanted later.

Written to `REPO/data/indices/*_extended.csv` (`date,open,high,low,close`).
Existing Dhan files were **not** touched.

| File | Range | Rows | Previous coverage |
| --- | --- | ---: | --- |
| `NIFTY_SMALLCAP250_extended.csv` | 2005-04-01 → 2026-07-27 | 5287 | 2019-01-14 (+14.0 yr) |
| `NIFTY_MIDCAP150_extended.csv` | 2005-04-01 → 2026-07-27 | 5287 | 2013-01-01 (+7.8 yr) |
| `NIFTY_MICROCAP250_extended.csv` | 2005-04-01 → 2026-07-27 | 5287 | none (new) |
| `NIFTY500_extended.csv` | 1995-01-01 → 2026-07-27 | 7822 | 2013-01-01 (+18.0 yr) |
| `NIFTY_SMALLCAP100_extended.csv` | 2004-01-01 → 2026-07-27 | 5602 | none (bonus) |
| `NIFTY_MIDSMALLCAP400_extended.csv` | 2005-04-01 → 2026-07-27 | 5287 | none (bonus) |
| `NIFTY_TOTALMARKET_extended.csv` | 2005-04-01 → 2026-07-27 | 5287 | none (bonus) |

**Validation against the existing Dhan files on their overlap:**

| Pair | Overlapping days | Max relative diff | Mean |
| --- | ---: | ---: | ---: |
| NIFTY_SMALLCAP250 | 1865 | 0.000000 | 0.000000 |
| NIFTY_MIDCAP150 | 3353 | 0.000040 | 0.000004 |
| NIFTY500 | 3358 | 0.000010 | 0.000000 |

**Note on OHLC depth — read before backtesting.** NSE backcast these indices to
a 2005-04-01 base of 1000, and the backcast series is **close-only**. Every file
carries all five columns throughout, but open/high/low are blank until NSE began
publishing intraday values:

| File | Close from | Open/high/low from |
| --- | --- | --- |
| `NIFTY500_extended.csv` | 1995-01-01 | 1995-12-21 |
| `NIFTY_SMALLCAP100_extended.csv` | 2004-01-01 | 2011-10-03 |
| `NIFTY_SMALLCAP250_extended.csv` | 2005-04-01 | 2019-01-14 |
| `NIFTY_MIDCAP150_extended.csv` | 2005-04-01 | 2019-01-14 |
| `NIFTY_MIDSMALLCAP400_extended.csv` | 2005-04-01 | 2019-01-14 |
| `NIFTY_MICROCAP250_extended.csv` | 2005-04-01 | 2022-01-10 |
| `NIFTY_TOTALMARKET_extended.csv` | 2005-04-01 | 2022-01-10 |

So the answer to "are there Smallcap 250 / Microcap 250 values before 2019?" is
**yes — daily closes back to 2005-04-01 for both** (3411 extra trading days
each), but anything needing intraday range must stay inside the OHLC windows
above. The empty cells are left empty rather than back-filled.

## 3. Press releases → rolled constituent snapshots (the gap filler)

`https://niftyindices.com/media` renders its **entire** press-release archive
into one 890 KB page — 1448 items, 1998 → 2026, each linking
`/Press_Release/ind_prsDDMMYYYY[_n].pdf`. 567 releases from 2017 onward were
downloaded (excluding fixed-income/SDL/G-Sec/riskometer titles); 564 converted
with `pdftotext -layout`; 3 failed to download.

84 of those releases carry add/drop tables for our four indices — 696
smallcap250 events, 574 nifty500, 556 microcap250, 313 midcap150. Section
headers look like `f)    Nifty Smallcap 250` followed by
"The following companies are being excluded:" / "…included:" tables with
Sr. No. / Company Name / Symbol columns.

*Parser note worth keeping:* pre-2022 releases write the brand as **NIFTY** in
caps. A case-sensitive `Nifty` header match silently drops every event before
May 2022 and quietly ruins the roll — the first attempt scored 76% because of
exactly this.

**Method.** Membership is rolled between each pair of consecutive *verified*
snapshots, re-anchoring at every one rather than rolling from the earliest
anchor throughout. Each segment is rolled forward from its left anchor and
backward from its right anchor (undoing events); each intermediate review date
takes whichever direction's anchor is closer in time. Company/Industry/ISIN for
added symbols are looked up from any snapshot in the archive that contains that
symbol; Series is `EQ`.

**Measured accuracy** — the forward roll's terminal agreement with the *next*
verified snapshot, i.e. the worst case for that segment:

| Index | Segment | Rolled dates | Fwd acc. | Bwd acc. | Max days to nearest anchor |
| --- | --- | ---: | ---: | ---: | ---: |
| smallcap250 | 2018-03-09 → 2019-02-02 | 6 | 99.2% | 99.2% | 152 |
| smallcap250 | 2019-02-02 → 2024-07-08 | 31 | 88.8% | 94.8% | 971 |
| smallcap250 | 2024-07-08 → 2026-07-03 | 11 | 97.2% | 97.2% | 283 |
| midcap150 | 2019-02-01 → 2023-08-03 | 17 | 96.7% | 97.3% | 789 |
| midcap150 | 2023-08-12 → 2024-08-19 | 2 | 98.7% | 99.3% | 144 |
| midcap150 | 2024-08-19 → 2026-07-03 | 4 | 98.7% | 99.3% | 276 |
| microcap250 | 2021-06-12 → 2024-08-19 | 19 | 97.2% | 96.8% | 566 |
| microcap250 | 2024-08-19 → 2026-07-03 | 11 | 97.6% | 96.4% | 283 |
| nifty500 | 2018-10-04 → 2019-02-01 | 2 | 99.6% | 99.6% | 35 |
| nifty500 | 2019-02-01 → 2020-07-25 | 11 | 98.4% | 99.0% | 238 |
| nifty500 | 2020-07-25 → 2022-10-09 | 17 | 97.4% | 97.8% | 374 |
| nifty500 | 2022-10-09 → 2024-02-07 | 7 | 98.0% | 98.2% | 209 |
| nifty500 | 2024-02-07 → 2025-06-16 | 7 | 97.0% | 98.0% | 246 |
| nifty500 | 2025-08-21 → 2026-01-07 | 3 | 99.4% | 99.4% | 40 |
| nifty500 | 2026-01-07 → 2026-05-02 | 1 | 98.8% | 99.4% | 33 |
| nifty500 | 2026-05-02 → 2026-07-03 | 1 | 100.0% | 99.2% | 10 |

Every segment except one lands at 96.7–100%. The exception is
**smallcap250 2019-02 → 2024-07** (88.8% forward, 94.8% backward) — a 5.4-year
gap with no verified snapshot in the middle. Rolled files in that window,
especially 2021–2022, are the least reliable in the archive; the backward roll
is the better side of it.

**Validation applied to every rolled file** (`install_rolled.py`): row count
within ±5% of index size, no duplicate symbols, and symbol coverage against
`data/equities_csv/` no worse than 3 points below the *bracketing verified
anchors'* own coverage. That last relative test matters — the verified
2018-03-09 smallcap250 snapshot only scores 81.2% against today's price
universe because delisted names are absent, so a flat 90% bar rejects good
data. One file was rejected: smallcap250 2021-09-30 (228 rows, deep in the weak
segment).

**Installed: 149 files**, named `snapshot_YYYYMMDD_rolled.csv`, alongside the
verified ones. Per-file provenance and accuracy are in
`ROLLED_MANIFEST.csv` (index, date, rows, roll direction, segment, fwd/bwd
accuracy, days to nearest anchor, universe coverage, rows missing ISIN).

| Index | Verified before | Verified after | Rolled added |
| --- | ---: | ---: | ---: |
| smallcap250 | 3 | 3 | 47 |
| midcap150 | 5 | 5 | 23 |
| microcap250 | 2 | 2 | 30 |
| nifty500 | 9 | **10** | 49 |

## 4. Sources tried that produced nothing

- **`niftyindices.com/IndexConstituent/`** serves only the *current* list per
  index. No dated/archived constituent endpoint exists; there is no
  `?date=` parameter and no historical constituent report on the site.
- **Index factsheets** (`/reports/index-factsheet`) list top-10 constituents and
  sector weights only — never the full 150/250/500. Not worth harvesting, as
  anticipated.
- **`/reports/daily-reports`, `/reports/monthly-reports`** carry index *values*
  and P/E–P/B–div-yield, not membership.
- **`/BackPage/` endpoint probing**: `getHistoricaldatatabletoString`,
  `getTotalReturnIndexString`, `gethistoricaltypedata1`,
  `gethistoricaltypeindexdata`, `gethistoricaltypeSubindexdata` are live.
  `getHistoricaldata`, `getHistoricaldatatable`, `gethistoricalgraphdata`,
  `getpepbHistoricaldatatabletoString`, `getDivYieldHistoricaldata` all return
  the site's HTML shell (route does not exist).
- **ETF / index-fund monthly portfolio disclosures — not harvested.** This is
  the one genuinely promising avenue left. The correct entry point is
  `https://www.amfiindia.com/online-center/portfolio-disclosure` (AMC sites host
  the same Excel files). It returns a 239 KB JavaScript-rendered SPA with zero
  forms, `<select>` elements, or `.xls` links in the raw HTML, so it needs
  browser automation plus per-AMC, per-month navigation across ~80 months.
  Given the press-release roll already covers the same gap years at 96–99%
  measured accuracy, this was left undone rather than half-done. If it is ever
  picked up, the Motilal Oswal Nifty Smallcap 250 Index Fund (launched Sep 2019)
  and the Nifty Midcap 150 index funds are the right schemes, and their holdings
  would independently *check* the rolled snapshots in the weak
  smallcap250 2019–2024 window.

## 5. What provably does not exist

- **No Smallcap 250 or Midcap 150 constituent list is archived anywhere before
  2018-03-09 / 2019-02-01.** Both indices launched in 2016; the Internet Archive
  holds 4 and 3 distinct content versions of their list files respectively,
  across every host and filename variant NSE has ever used. There is nothing
  earlier to find.
- **Nothing for Microcap 250 before 2021-06-12.** The index launched April 2021,
  so this is a hard floor, as expected. Only 2 versions were ever archived.
- **The 2019–2024 Smallcap 250 window contains no verified snapshot and no
  archived copy.** It cannot be recovered from Wayback by any query. The 31
  rolled files are the only membership data available for it, and their
  ~89–95% segment accuracy is the honest ceiling until an independent source
  (ETF disclosures) is added.
- Index *values*, by contrast, are no longer a constraint for any of these
  indices — full daily history to base date is now local.

## Reproduction

Scripts are in the scratch dir
`/private/tmp/claude-501/-Users-mananagarwal/d3845c1b-9dbf-48fb-adbd-97f32f99b0e0/scratchpad/deep_crawl/`:
`cdx.py` (domain sweep), `fetch_wb.py` (per-URL capture fetch), `ni_hist.py`
(index history), `dl_press.py` + `parse_press.py` (press releases),
`gen_rolled.py` + `install_rolled.py` (roll and validate), `install.py`
(verified snapshot + index files). All rate-limited ~1 req/s with a browser
User-Agent and retries.

---

## 6. Validation results (all 185 snapshot files re-checked 2026-07-28)

| Index | Kind | Files | Row count | All within ±5%? | Universe coverage |
| --- | --- | ---: | --- | --- | --- |
| smallcap250 | verified | 3 | 250–251 | yes | 81.2–98.4% |
| smallcap250 | rolled | 47 | 250–253 | yes | 83.6–100.0% |
| smallcap250 | current | 1 | 250 | yes | 100.0% |
| midcap150 | verified | 5 | 150 | yes | 86.7–98.7% |
| midcap150 | rolled | 23 | 148–152 | yes | 87.3–100.0% |
| midcap150 | current | 1 | 150 | yes | 100.0% |
| microcap250 | verified | 2 | 250 | yes | 87.6–94.8% |
| microcap250 | rolled | 30 | 250–254 | yes | 88.8–99.6% |
| microcap250 | current | 1 | 251 | yes | 99.6% |
| nifty500 | verified | 10 | 501–504 | yes | 86.8–99.2% |
| nifty500 | rolled | 49 | 499–504 | yes | 87.4–99.2% |
| nifty500 | current | 1 | 500 | yes | 100.0% |

**Hard failures: 0.** No file has a wrong header, a duplicate symbol, a row
count outside ±5%, or a date after today. Max snapshot date is 2026-05-15;
`*_extended.csv` index data ends 2026-07-27. All 185 files carry the exact
header `Company Name,Industry,Symbol,Series,ISIN Code`.

### On the "≥90% of symbols resolvable" criterion

**A flat 90% bar is not a valid test for pre-2020 snapshots and was not used as
the pass/fail rule.** `data/equities_csv/` holds only currently-listed symbols,
so any old membership list — reconstructed *or* archived — scores low simply
because delisted and renamed companies are absent. The verified,
Wayback-sourced `smallcap250/snapshot_20180309.csv` scores **81.2%**, lower than
every rolled file in the archive.

31 of the 149 rolled files score below 90%. Each was instead checked against the
two verified anchors that bracket it, and **every one scores at or above the
weaker of its own bracketing anchors** — minimum margin **+0.4 pp**, typical
+1 to +3 pp:

| Index | Rolled date | Universe | Left anchor | Right anchor | Margin |
| --- | --- | ---: | ---: | ---: | ---: |
| smallcap250 | 2018-04-02 | 83.6% | 81.2% | 86.4% | +2.4 |
| smallcap250 | 2019-03-29 | 86.8% | 86.4% | 98.4% | +0.4 |
| midcap150 | 2019-03-29 | 87.3% | 86.7% | 98.7% | +0.7 |
| microcap250 | 2021-09-30 | 88.8% | 87.6% | 94.8% | +1.2 |
| nifty500 | 2018-12-28 | 87.4% | 86.8% | 87.6% | +0.6 |

(Representative rows; the full set of 31 is reproducible with the
`ROLLED_MANIFEST.csv` `symbols_in_price_universe` and `segment` columns.)

The installer's rule was therefore: row count within ±5%, no duplicate symbols,
and universe coverage no worse than 3 pp below the weaker bracketing anchor.
One file failed and was **not** installed: smallcap250 2021-09-30, 228 rows.

## 7. Provenance of every new file — no ETF-derived data exists

Three provenance classes are present, and **none of the 150 new snapshot files
came from ETF or index-fund holdings**:

| Provenance | Count | Naming | Nature |
| --- | ---: | --- | --- |
| Wayback raw `id_` fetch of an official NSE/NSE-Indices list | **1** | `snapshot_20200725.csv` (nifty500) | Byte-for-byte the official published list |
| Rolled from NSE Indices press-release add/drop events | **149** | `snapshot_YYYYMMDD_rolled.csv` | Reconstruction from official NSE change notices, anchored on verified lists |
| ETF / index-fund holdings (tracking-fund approximation) | **0** | — | **Not harvested — see §4** |

Both classes trace to NSE Indices' own publications. The rolled files are
reconstructions and are marked by the `_rolled` filename suffix, by a `kind`
column in `ROLLED_MANIFEST.csv`, and by their absence from `MANIFEST.csv`
(which lists only files actually served by Wayback or the live endpoint).

If ETF-derived snapshots are ever added they must **not** reuse either name.
They are tracking-fund approximations, not index membership — a fund may hold a
partial replication, carry cash, or lag a rebalance by days — and should be
written as `snapshot_YYYYMMDD_fund.csv` with a `_source.txt` sidecar naming the
AMC, scheme and disclosure month.
