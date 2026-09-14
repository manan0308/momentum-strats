# results/record/provenance/

The paperwork. Where things came from, what they are called, what was deleted, and — the largest
part — whether the data underneath every result in this repo can be trusted.

Nothing here is a strategy result. Strategy results live in
[`results/`](../../README.md); the narrative that ties both together is
[`results/record/STORY.md`](../STORY.md).

| File | Consult it when… |
|---|---|
| [`SOURCES.md`](SOURCES.md) | you need to know where a file came from, or before deleting an original |
| [`TAXONOMY.md`](TAXONOMY.md) | you are about to quote any strategy or scanner number |
| [`DELETIONS.md`](DELETIONS.md) | you are asking "does X still exist anywhere on this machine?" |
| [`DELETE_SAFETY.md`](DELETE_SAFETY.md) | you are deciding whether a source folder is safe to remove |
| [`FINAL_SCAN_REPORT.md`](FINAL_SCAN_REPORT.md) | someone asks whether this repo's published numbers were independently checked |
| [`FOLDER_CLEANUP_20260812.md`](FOLDER_CLEANUP_20260812.md) | you need the exact 2026-08-12 folder cleanup, byte counts, quarantine and restore evidence |
| [`dedup_scanners_report.md`](dedup_scanners_report.md) | a scanner count or an alias does not match between two files |
| [`pit_validation/`](pit_validation/) | you are about to trust the PIT Nifty-500 package |
| [`all_market_pit/`](all_market_pit/) | you are using the survivorship-free all-market panel |
| [`all_market_adjusted/`](all_market_adjusted/) | a study needs corporate-action-adjusted prices |
| [`amfi_mcap/`](amfi_mcap/) | a strategy needs the official SEBI size band, not a liquidity band |
| [`../../../data/94-26 backtest data/qc/`](../../../data/94-26%20backtest%20data/qc/) | **you are about to trust a corporate-action repair** — the audit against NSE's own published records (see the last section below) |

---

## Provenance and catalog

### `SOURCES.md` — where everything came from (2026-07-26, annotated 2026-07-27)
The consolidation record: a table mapping **nine source trees** on this machine to the folders
they became here, plus what was deliberately left behind (caches, `node_modules`, pickle stores
— all regenerable) and six known issues carried forward. Sources were **copied, never moved**.

Consult it before deleting any original folder, or when you cannot tell which project a file in
this repo belongs to. It is also the record that Dhan tokens are 1-day JWTs and that
`code/.dhan_token` was deliberately excluded as a secret.

### `TAXONOMY.md` — the de-duplicated master catalog (2026-08-01)
Every distinct runnable or spec'd thing in the repo, listed **exactly once**, with its bias
posture and its best honest result. The counts: **74 scanners, 42 strategies, 68 exit rules and
overlays — 184 unique entries** (151 runnable, 32 spec-only, 1 archived).

If you have seen the number 230 in older notes, that was the same material counted once per file
that mentioned it. Nothing was deleted to get from 230 to 184 except the two families in
`DELETIONS.md`; the rest is de-duplication.

**This is the file to check before repeating any number**, because it labels each entry's
posture — walk-forward validated, OOS split, full-period in-sample, or spec-only. The master
table indexes against it.

### `dedup_scanners_report.md` — the scanner cleanup (2026-07-27)
Records which scanner IDs were merged, which were deleted, and why the exit-rule matrix has 18
policies rather than 15 or 21. The catalog went **154 → 131 entries** (all unique) via 15
deletions plus collapsing parameter-variant duplicates, and the formal registry went **57 → 45**.

Consult it when two files disagree about a scanner count or an alias — this is where the
reconciliation is written down.

---

## What was removed

### `DELETIONS.md` — the deletion ledger (Pass 1: 2026-07-27, Pass 2: 2026-07-31)
Everything removed from the repo, **with an exact restore path for each item.** Two families
were deleted rather than archived:

- **Futures / F&O** — four code modules, `data/futures_csv/` (23 MB, 212 files, 209
  underlyings), six result CSVs. Deleted because this is a cash-equity repo, every futures
  variant was out-of-sample negative, and the data carried an unresolved corporate-action trap
  (roll-adjusted but not split-adjusted). Still exists in `~/columbia momentum/`, which was
  deliberately *not* deleted.
- **Fundamental / earnings-feed scanners** — 15 scanner rows (12 feed-dependent plus 3
  earnings-content rankers), seven header-only stub feed CSVs, four spec-only concepts. Deleted
  because every one needed a point-in-time fundamentals feed this repo never had; they ran
  against empty stubs and **never produced a single real signal**. Still exists in the Codex
  source folder. Two OHLCV-only scanners with earnings-sounding names were mislabelled
  feed-dependent and were kept.

Also records one duplicate strategy file, the permanent deletion of a real (expired) Dhan
credential, and the space recovered: **1.05 GB** from the Desktop sources and **1.20 GB** from
the `data/` cleanup.

### `DELETE_SAFETY.md` — the pre-deletion verdicts (2026-07-27, executed 2026-07-31)
Written *before* anything was deleted: a per-folder verdict on whether the original was fully
captured here. All four Desktop folders came back SAFE and were subsequently removed. Two
folders were explicitly **kept** because they are the only remaining copies of deleted material
— `~/columbia momentum` (futures code and data) and the Codex folder (fundamental scanners).

Consult it before removing a source folder, and to see what was deliberately *not* captured.

---

## Is this repo trustworthy?

### `FINAL_SCAN_REPORT.md` — the integrity pass (2026-08-01)
The single document that says the published numbers were independently reconciled rather than
just asserted. Every test suite run, every published number re-derived from its raw equity
curve, a duplicate and junk sweep, and two real bugs found and fixed.

**687 table cells checked, 664 reconcile exactly.** Twenty differ only by the CAGR
annualisation convention (252 trading days vs 365.25 calendar days — flagged, not fabricated)
and three are checker artefacts. It also caught a missing `strategies/data/` symlink directory
that was silently producing an empty `(0, 0)` universe panel for the swing methods — a failure
that degraded results without raising anything.

Its §1 is also the test inventory that `run_tests.py` uses. Three different harness styles are
in play, which is why a bare repo-root `pytest` is actively misleading rather than merely
incomplete.

---

## Data validation — the largest section, and the one that mattered most

Four studies, in the order they were run. Together they are the reason every strategy number in
this repo is worth reading; `STORY.md` §2 tells them as one story.

### `pit_validation/` — the PIT Nifty-500 package, checked against raw bhavcopies

**`REPORT.md`** (2026-07-27) validated the point-in-time membership ledger and its price layer
against **26 raw NSE bhavcopies** and 10 independent constituent snapshots.
- **Membership: VALIDATED.** 100% trading-existence match on 23 of 26 dates, 99.6-99.8% on the
  other three; Jaccard overlap 99.2-100% against the snapshots; the famous delistings land
  exactly right.
- **Prices: VALIDATED WITH CAVEATS.** Back-adjustment confirmed (exact-match rate rises from
  ~66% in 2014 to 100% by 2026-04-23), but a spike scan found **37 one-day drops steeper than
  −45%, of which 25 match clean split or bonus factors** — missed corporate actions.

**`PATCH_REPORT.md`** (2026-08-01) is the repair, and it is worth reading for the result nobody
expected. **49 of 50 candidate factors were applied across 27 symbols** as a new non-mutating
layer (`nifty500_pit_patched.parquet`), removing **33 fake crash days and introducing none.**
One candidate (TATASTEEL) was refused after the raw bhavcopy showed the apparent step was a
defect in the *reference* series.

The prediction was that repairing corporate actions would flatter momentum. Half of it was
right: `wf_rotate3` improved (18.48% → **19.28%**, Sharpe 0.97 → 1.01) but the champion
`wf_mom_lowvol` got slightly **worse** (28.89% → **28.41%**, Sharpe 1.44 → 1.42). A missed
action injects a fake crash *and* fabricates trailing momentum that ranks the name into the
book; which effect dominates depends on the selector. **The repair was adopted because it is
correct, not because it helped.** `results/` subfolder holds the evidence; `scripts/` holds the
checkers.

**Consult this pair whenever you are about to trust a Nifty-500 backtest**, and to decide which
price layer you mean — the repaired figures and the master table's figures differ, and both are
correct about their own input.

### `all_market_pit/` — the survivorship-free full-market panel

**`REPORT.md`** (2026-07-28) documents the build of `db/all_market_pit.parquet` from raw
bhavcopies: **5,308,737 rows, 4,389 symbols, 2,610 sessions, 2016-01-01 → 2026-07-24**,
unadjusted by design. The survivorship hole it closes is measurable — **566 of 1,890 symbols
from 2016-2019 exist in it and have no file at all in `equities_csv`.** Its `ca_flag` is a
>40%-move detector, which catches 100% of actions above that threshold and 0% below it.

**`EXTENSION_REPORT.md`** (2026-08-01) pushes the panel back to **1994-11-03**, NSE's
equity-market opening — **11,014,580 rows over 7,842 sessions**, with **1,334 further corporate
actions** applied for 1994-2015. It verifies that the 2016+ rows were preserved byte-identical,
that 12 of 12 spot-checked closes match a freshly re-downloaded independent NSE archive, that
the 2003-2015 overlap agrees to a median **99.97% unadjusted / 100.00% adjusted**, and that the
2015→2016 seam carries no systematic price-basis mismatch.

Its headline is the number that should govern any old-era claim: **57.7% of the 1995-2010
tradable universe — 1,636 of 2,836 symbols — never appears in 2016+ data at all.** It also
records when each liquidity band becomes genuinely full: `top500` from 1995-05-31, `501_750`
from 2004-07-30, `751_1000` from 2007-01-31. This report is what made
[`../../ERA_STUDY_1999_2016.md`](../../reports/ERA_STUDY_1999_2016.md) possible.

*(The raw bhavcopies these were built from are an input, not an artefact. They are archived as
`data/bhavcopies_1994_2026.tar.zst` — 5,238 daily files; unpack before a from-scratch rebuild.)*

### `all_market_adjusted/REPORT.md` — the back-adjusted companion (2026-07-28)
Builds `all_market_adjusted.parquet`: OHLC divided by the cumulative forward corporate-action
factor, quantities multiplied by it, turnover left alone. **707 corporate actions applied across
612 symbols, changing 579,776 rows.** Validation against `equities_csv` gave 44 of 59 symbols at
100% agreement after adjustment, and **zero symbols got worse.**

Read its residual-gap section before using it. Of 878 credible >40% one-day moves, 707 were
repaired and **171 remain unrepaired**, and — the more important limitation — **sub-40%
corporate actions such as a 1:2 bonus are entirely invisible to the detector**, leaving roughly
40% of actions by count unadjusted. Its own verdict: *safe for cross-sectional momentum ranking,
**not** safe for a price-level study of a single name.*

**This is the panel every all-market backtest should load.** The unadjusted
`all_market_pit.parquet` prints a 1:1 bonus as a −50% day and is the wrong input for any
momentum score; the pipeline never loads it.

### `corporate_action_audit/REPORT.md` — name-by-name evidence closeout (2026-08-10)

Closes the later 24-row inferred-action review, three official refusals and the
current sub-40 layer: 16 inferred actions confirmed, eight false repairs withdrawn,
SUNTV's combined factor 4 proved, HARDWYN added, two official refusals and 43 sub-40
non-applications left explicit. The canonical panel now applies **2,296 actions**.
This folder also carries exact file hashes plus the protected-window full-value and
scale-free digests.

### `amfi_mcap/REPORT.md` — the official size bands (2026-07-27)
Joins AMFI's semi-annual large/mid/small-cap classification (rank 1-100 / 101-250 / 251+) to the
price database with a no-lookahead effective-date convention. **18 half-year periods, 2017H2 →
2026H1.** AMFI's own stated band agrees with the rank-derived band on **100% of 91,681 rows**,
and 97.7% of main-board equity month-end rows carry a band (the headline 83.0% is diluted by
ETF and SME rows that are structurally outside AMFI's scope and correctly match at 0%).

Consult it when a strategy needs the *official* SEBI band rather than the liquidity/turnover
bands in `all_market_pit`. `parse_log.json` alongside it is the per-file sheet and column
mapping behind §9.

---

## The QC program — the panel checked against the exchange's own records

Lives outside `results/record/`, in [`../../../data/94-26 backtest data/qc/`](../../../data/94-26%20backtest%20data/qc/),
because it ships with the datasets it is built from. Everything above validates the panel against
itself and against raw bhavcopies; **this is the only work that asks an outside authority whether
the corporate-action repairs were right.** The narrative is [`results/record/STORY.md`](../STORY.md) §10.

| Artifact | What it is |
|---|---|
| **`QC_REPORT.md`** | The audit. Repair precision and recall against NSE's published ratios, delisting corroboration, the reverse check on live listings, special dividends, rename lineage, and session completeness. Its §8 is a direct list of corrections owed to `data/db/README.md`. |
| **`KNOWN_TRAPS_SURVEY.md`** | Eight documented NSE data traps sourced from circulars, brokers, data-library maintainers and the press — deliberately excluding the ones this pipeline already handles. Three verified against the panel the same day (all passed); one popular claim rejected as conflated; three items left open. |
| **`SOURCES.md`** | Provenance and re-download commands for every QC dataset, plus §5 and §9, which record the sources that were **not** obtainable and exactly why. |
| **`qc_crosscheck.py`** | The single entrypoint that regenerates the whole report. |
| **`normalized/`** | The official datasets, cleaned: NSE corporate actions (**43,044 rows, 1995-2026**), ticker symbol-changes (1,053), company name-changes (2,319), NSE/BSE delisted and suspended lists, demerger circulars (67), trading holidays (302 CM rows 2011-2026 authoritative, 485 best-effort 1996-2010), and price-band revisions (13,490) with 53,432 point-in-time snapshots. |
| **`raw/`** | The unmodified pulls behind `normalized/`, including circular PDFs. |
| **`out/`** | Thirteen detail CSVs — one per finding, each enumerating the rows behind a headline: `precision_detail`, `recall_detail`, `vanished_symbols`, `dividend_repair_collisions`, `rename_identity_breaks`, `session_missing_2011_2026` and the rest. |

**Consult `QC_REPORT.md` before quoting any claim about corporate-action coverage.** Three of its
findings changed what the repo believes about its own data: the sub-40% blind spot is **17.0%**
of official bonus/splits and not the ~40% previously estimated; recall on actions the detector
should catch is **82.1%**, which the report explicitly calls a finding rather than a pass; and
the delisting-corroboration rate is **61.5%, not 67.6%** — a correction the report makes to its
own earlier section after finding the defect that caused it.

### Related: `backtest/RERUN_MANIFEST.md`

Not a QC artifact, but produced by the same program and the reason it matters. **~180 walk-forward
jobs across 15 families**, each reconstructed from the recorded `argv` of 197 run configs and
cross-checked against every report's Reproduce block — the work order for re-running the whole
catalog on the repaired panel. ML/torch studies are excluded as closed verdicts. Until that rerun
lands, **every strategy number in `results/` predates the current data layer.**
