# DELETIONS — what was removed from this repo, and where it still exists

Curation pass of **2026-07-27**. Two things were removed: everything to do with **futures /
F&O**, and **duplicate copies of strategies** that already had a canonical home here.

---

## ⚠️ READ THIS BEFORE YOU DELETE THE ORIGINAL FOLDERS

This repo is a **copy**. Every source project listed in [`SOURCES.md`](SOURCES.md) still
exists on this machine, so nothing below is lost yet.

**The moment you delete those original folders, everything on this page is gone for good.**
There is no other copy — this repo is not a git repository and nothing here is backed up.
If any of it might matter later, move it somewhere safe *before* you clear the originals.

The originals that still hold the deleted material:

| Deleted from this repo | Still lives in |
|---|---|
| Futures price data (`data/futures_csv/`) | `~/columbia momentum/data/dhan_futures/` |
| Futures/F&O code (4 modules) | `~/columbia momentum/code/` |
| Futures result CSVs (6 files) | `~/columbia momentum/results/` |
| `strategies/sector_rotation/02_sectors.py` | `~/Desktop/Fable Does Momentum/engine/02_sectors.py` (and, byte-identical, at `strategies/fable15/engine/02_sectors.py` inside this repo) |

---

## 1. Futures / F&O — code and data

**Why:** this repo is a cash-equity book. The futures work never got past paper — every
variant was negative in the 2026 H1 out-of-sample window
(`strategies/columbia/docs/FINAL_REPORT.md` §9) — and the data carried a corporate-action
trap (roll-adjusted but **not** split/bonus adjusted), which made it a standing footgun for
anyone who wandered into it. Keeping unusable data and unpromoted code in a repo whose whole
point is "what can I actually run" was costing more than it earned.

### Price data

| Path | Size | Contents |
|---|---|---|
| `data/futures_csv/` | 23 MB, 212 files | Continuous single-stock-futures series (date,open,high,low,close,volume,oi), ~209 underlyings, 2011-10 → 2026-07-01, plus `_coverage.csv` and `_futures_security_map.csv` |

### Code

| Path | Lines | What it did |
|---|---:|---|
| `strategies/columbia/code/fno_universe.py` | 147 | Built the ~209-name NSE single-stock-futures underlying universe |
| `strategies/columbia/code/run_fno.py` | 262 | F&O long-short overlay (shorting proxied with cash prices) |
| `strategies/columbia/code/run_futures_real.py` | 378 | Backtest on real futures prices vs the cash book |
| `strategies/columbia/code/fetch_futures.py` | 202 | DhanHQ downloader for the continuous futures series |
| `strategies/columbia/code/_fno_universe.csv` | 210 rows | Cached F&O membership list produced by `fno_universe.py` |

Import check before deleting: `run_fno.py` was the only importer of `fno_universe.py`, and
nothing else in the repo imported any of the four. `data_layer.py` never referenced a futures
path. No live import was broken.

### Result artefacts

Deleted from `strategies/columbia/results/` because their runners no longer exist, so no one
can reproduce or extend them: `fno_longshort_grid.csv`, `fno_oos2026.csv`,
`fno_monthly_best.csv`, `futures_real_grid.csv`, `futures_real_oos2026.csv`,
`futures_vs_cash.csv`. *(Judgment call — these were not explicitly in scope. Flagged for
review; they exist in `~/columbia momentum/results/`.)*

### Symlinks and references cleaned

- `by_momentum_style/time_series_trend/{fno_universe.py, run_fno.py, run_futures_real.py}` (symlinks)
- `strategies/columbia/data/dhan_futures` (symlink into the deleted data store)
- Runner and file tables in `strategies/columbia/README.md`, `strategies/columbia/code/README.md`,
  `strategies/columbia/results/README.md`, `strategies/README.md`
- `data/README.md`, `results/record/provenance/SOURCES.md`, `results/record/provenance/TAXONOMY.md`, `GUIDE.md`, root `README.md`
- `by_momentum_style/time_series_trend/README.md` (whole "Futures long-short TSMOM" section,
  replaced by a note that keeps the *finding* and drops the *pointer*),
  `by_momentum_style/_infrastructure/README.md`, `by_momentum_style/execution_portfolio_ops/README.md`

After the pass: `find . -type l ! -exec test -e {} \; -print` returns nothing — no dangling
symlinks anywhere in the repo.

### What was deliberately NOT edited

The narrative research reports — `strategies/columbia/docs/FINAL_REPORT.md`, `STORY.md`,
`NOTE_2PAGER.md`, `IMPLEMENTATION_NOTES.md`, `RUNBOOK.md` — still discuss the futures work.
They are a record of what was investigated and concluded, and rewriting them to pretend the
investigation never happened would be falsifying the research log. They are history, not
instructions. `strategies/columbia/README.md` now says so explicitly at the point where it
sends you to `FINAL_REPORT.md`.

---

## 2. Duplicate strategy code

The rule applied: **delete only byte-identical or provably-broken copies.** Where two files
implement the same idea but differ in a way that changes results, both survive and the
catalog cross-references them.

### Deleted

| Path | Why |
|---|---|
| `strategies/sector_rotation/02_sectors.py` | Byte-identical (`diff` clean) to `strategies/fable15/engine/02_sectors.py`, but its data paths pointed at the original `~/Desktop/Fable Does Momentum` project, so this copy could not run from inside this repo. The parquet exports in that folder (`sectors_final.parquet`, `sectors.parquet`, `rrg_ratio.parquet`, `rrg_mom.parquet`, `sector_cache.json`) are **kept** — they are the data the FABLE-15 engine consumes. |

### Consolidated in the catalog but NOT deleted

These are the same *strategy* appearing in several places. Deleting any of them would break a
working stack, so all the files stay; what changed is that
[`TAXONOMY.md`](TAXONOMY.md) now lists each as **one** entry with pointers, instead of
counting the same idea three times.

| Strategy | Canonical (runnable) | Research origin | Written spec |
|---|---|---|---|
| Keep-Winners Rotation 7/3 | `backtest/ported_strategies.py::rotate3_weight_fn` | `strategies/columbia/code/controlled_momentum.py::build_rotate3` | `strategies/momentum_live/strategies/conviction_rotation_7_3.md` |
| Fresh-Strength Top-10 | `strategies/columbia/code/controlled_momentum.py::build_fresh` | same | `strategies/momentum_live/strategies/fresh_strength_top10.md` |
| Consensus Vote Book | `strategies/columbia/code/controlled_momentum.py::build_consensus` | same | `strategies/momentum_live/strategies/consensus.md` |

### Checked and kept as genuinely distinct

- **FABLE-15's swing setups (`strategies/fable15/engine/sw.py`, 231 lines) vs the scanner-engine
  equivalents (`scanners/engine/minervini_scanners.py` 1,103 lines,
  `daily_flag_screener.py` 524 lines).** Same five families by name — VCP, breakout, pullback,
  Stage-2, episodic — but different code serving different systems: `sw.py`'s `sig_*` functions
  emit vectorised panel signals for FABLE-15's portfolio backtester and carry their own `EXITS`
  policy family, while the scanner modules produce dated per-stock candidate rows for daily
  screening. They are cross-referenced in the taxonomy as related, and counted once each.
- **A content-hash sweep of every `.py` in `strategies/`, `scanners/` and `backtest/`** found
  exactly one other collision: two empty `__init__.py` files. Not a duplicate strategy.

---

## 3. Scanner-side removals (done in the same pass, by the scanner curation)

Recorded here so this page is the single place to look. These were removed from
`scanners/engine/`, and the catalogs were updated to match.

| Removed | Why |
|---|---|
| `fundamental_feed_scanners.py` and the **12** feed-dependent rows it powered — `meet_beat_streak_counter`, `consecutive_strong_quarter_streak`, `meaningful_beat_magnitude`, `forward_estimate_trend`, `guidance_raise_scanner`, `catalyst_news`, `cockroach_sympathy_peers`, `annual_eps_floor`, `small_float_supply`, `institutional_sponsorship_trend`, `earnings_quality_red_flags`, and `own_earnings_cycle_resilience` | Every one needed a point-in-time fundamental, estimate, shareholding, news or earnings-calendar feed this repo has never had. They ran against header-only stub CSVs and had **never produced a single real signal.** A dozen catalogued scanners that cannot fire was the most misleading thing in the old catalog |
| `analyze_earnings_result_patterns.py` — `broad_acceleration`, `result_quality_score`, `quality_plus_setup` | Same reason: all four required inputs are point-in-time result extracts that do not ship here |
| `scanners/engine/data/scanner_feeds/` (7 header-only stub CSVs) | The empty feeds themselves |
| 4 spec-only earnings concepts — `earnings_urgency`, `pre_result_tape`, `post_result_vwap_acceptance`, `e2e_gandhar_similarity` | **Spec-only concepts removed with the fundamental purge.** No code ever existed for them, and each needed the same missing results feed, so cataloguing them implied a capability that was never within reach |
| `backtest_weekly_exit_rules.py` | **Merged, not dropped.** Its rules now live in `backtest_exit_rule_matrix.py`, whose `RULES` list holds all 18 policies, so the trailing stop and both hybrids are scored on the same trades as every other exit. ⚠️ The three ported rules were reimplemented with **daily-precision stops** rather than weekly-bar stops, so their returns shift slightly from the published weekly-bar figures — treat those three as approximate until the matrix is re-run |

**15 scanner rows deleted in total** (12 feed-dependent + 3 earnings-content rankers), plus 4
spec-only concepts.

**Two survivors that look like they should have gone, and did not.**
`power_earnings_gap_proxy` and `earnings_gap_down_30min_rule_proxy` carry earnings in their
names but read nothing except OHLCV — they had been mislabelled `feed_dependent` by a string
heuristic matching a metadata field, not by any real dependency. Both are now correctly
`implemented` / `daily_ohlcv`. Do not describe the earnings scanners as universally removed.

**Aliases folded during the same pass** (old → canonical, all resolving through `by_id()`):
the three post-earnings-absorption impulse thresholds and the threshold sweep →
`post_earnings_absorption`; `vcpswing_daily_flag_strict` / `_adaptive` →
`vcpswing_daily_flag`; `early_day_reversal_intraday` → `early_day_reversal_daily_proxy`;
`earnings_gap_down_30min_exact` → `earnings_gap_down_30min_rule_proxy`. 35 alias names now
fold into canonical rows, taking the registry from 154 to 131 unique entries and the formal
scanner registry from 57 to 45.

Knock-on cleanup in `by_momentum_style/`: three symlinks that dangled after the above were
removed (`event_earnings/analyze_earnings_result_patterns.py`,
`event_earnings/fundamental_feed_scanners.py`, `exit_policies/backtest_weekly_exit_rules.py`),
and the `event_earnings/` and `exit_policies/` READMEs were rewritten to match. Full detail of
the scanner pass: [`dedup_scanners_report.md`](dedup_scanners_report.md).

The specifications for the deleted feed scanners survive in
`scanners/registry/STRATEGY_REGISTRY.md`, so if a real point-in-time feed is ever wired up,
nothing has to be re-invented.

## 4. Credentials

| Removed | Why |
|---|---|
| `strategies/hitpicks/config/local.env` | Held a **real Dhan client ID and access token** (the token expired 2026-04-30). The file is gitignored in the source project but was copied in here anyway during consolidation, so it would have travelled with any copy of this tree. Deleted 2026-07-27. |

This one is **not** in the recoverable category above and should not be restored from the
source. If you need to run the hitpicks stack, recreate `config/local.env` locally with a
fresh Dhan token — they are 1-day JWTs, so the deleted one was worthless anyway. Nothing else
in the repo reads that path.

Worth a sweep of the source folders before you clear them: if that file was copied in once, its
siblings may still hold credentials too.

## Reversing any of this

Everything above is a plain file copy away from being restored, *for as long as the source
folders in [`SOURCES.md`](SOURCES.md) still exist*. Example:

```bash
cp -R ~/"columbia momentum"/data/dhan_futures \
      ~/Desktop/"consolidated momentum"/data/futures_csv
cp ~/"columbia momentum"/code/{fno_universe,run_fno,run_futures_real,fetch_futures}.py \
      ~/Desktop/"consolidated momentum"/strategies/columbia/code/
```

---

# Pass 2 — data folder cleanup and source-folder deletion (2026-07-31)

The `~/columbia momentum` restore commands above **still work**: that folder was
deliberately left untouched. The four *Desktop* source folders were deleted, so any
restore path pointing at them is now dead. See §D below.

## A. Indices from oldest available

`data/indices/*_extended.csv` (niftyindices.com backcasts) were merged into
`db/indices.parquet` as `<NAME>_FULL` series by `data/tools/merge_indices_full.py`. The existing
Dhan OHLC series were kept untouched, so `NIFTY500` still means what it always meant and
`NIFTY500_FULL` is the long history. The parquet went from 26 series / 76,986 rows to
33 series / 116,845 rows.

Splice continuity was verified on the overlap against each Dhan counterpart before writing
(the script refuses to write above 1% max relative close difference):

| Series | Range | Overlap days | Max rel diff |
|---|---|---:|---:|
| `NIFTY500_FULL` | 1995-01-01 → 2026-07-27 | 3,358 | 0.000011 |
| `NIFTY_MIDCAP150_FULL` | 2005-04-01 → 2026-07-27 | 3,353 | 0.000043 |
| `NIFTY_SMALLCAP250_FULL` | 2005-04-01 → 2026-07-27 | 1,865 | 0.000000 |
| `NIFTY_MICROCAP250_FULL` | 2005-04-01 → 2026-07-27 | new series | — |
| `NIFTY_MIDSMALLCAP400_FULL` | 2005-04-01 → 2026-07-27 | new series | — |
| `NIFTY_SMALLCAP100_FULL` | 2004-01-01 → 2026-07-27 | new series | — |
| `NIFTY_TOTALMARKET_FULL` | 2005-04-01 → 2026-07-27 | new series | — |

⚠️ These are **close-only** before NSE began publishing intraday values (1995-12-21 for
NIFTY500; 2019-01-14 for the cap tiers; 2022-01-10 for microcap/totalmarket — full table in
`data/constituents/nse_constituent_snapshots/DEEP_CRAWL_LOG.md`). Anything needing a true
range must stay inside the OHLC window. `data/indices/*.csv` were left in place because the
webapp and visualiser read them directly.

`build_db.py` was patched to apply the same `_extended` → `_FULL` renaming, so a full
rebuild reproduces this layout instead of creating `NIFTY500_extended` series.

## B. Deleted from `data/`

| Path | Freed | Why safe | How to get it back |
|---|---:|---|---|
| `data/bhavcopies/` | 622 MB | 2,689 raw NSE bhavcopies 2016-01-01 → 2026-07-24. A re-downloadable *input*, not an artefact: `db/all_market_pit.parquet` is built and validated from it (`results/record/provenance/all_market_pit/REPORT.md`, `results/record/provenance/pit_validation/REPORT.md`) | `python3 "data/94-26 backtest data/pipeline/fetch_bhavcopies.py" --start 2016-01-01 --end 2026-07-24` |

> **Superseded in part, 2026-08-01.** The raw bhavcopies exist again — unpacked to
> **`data/94-26 backtest data/bhavcopies_raw/`** (the old `data/bhavcopies/` path is
> retired) — and hold **5,232 files covering 1994-11-03 → 2015-12-31** (482 MB),
> downloaded to build the back-extension in `results/record/provenance/all_market_pit/EXTENSION_REPORT.md`.
> The **2016-01-01 → 2026-07-24 files are still deleted** and still re-downloadable
> with the command above. This asymmetry matters: `db/all_market_pit.parquet` is the
> *only* copy of the 2016+ rows, which is why
> `data/94-26 backtest data/pipeline/extend_all_market_1994.py` merges into it rather than
> rebuilding, keeps `db/_all_market_pit_2016plus_backup.parquet` as a pristine copy,
> and asserts every 2016+ column byte-identical. Re-running `build_all_market.py`
> alone would truncate the database back to 2016 — see the refresh procedure in
> `data/db/README.md`.
| `data/db.zip` | 454 MB | A Finder zip of `db/` taken 2026-07-28 01:11. Verified a strict stale subset: it lacked `all_market_adjusted.parquet`, and `all_market_pit`/`all_stocks`/`nifty500_pit` inside it were SHA-1 identical to the live files | `zip -r data/db.zip data/db` |
| `data/db/_stage_raw.parquet` | 154 MB | Build staging for `build_all_market.py`, superseded by its own outputs | rebuild via `data/94-26 backtest data/pipeline/build_all_market.py` |

**Total freed from `data/`: 1.20 GB** (2.4 GB → 1.2 GB).

`data/94-26 backtest data/pipeline/test_build_all_market.py` hard-failed a `bhavcopies
present` check once the raw files were gone. It now prints `SKIP` with the re-fetch command
instead — the raw folder is an optional input, and a permanently red test is worse than an
honest skip. Since the 1994-2015 files were restored on 2026-08-01 the parser check runs
again for the legacy vintage; the `sec_bhavdata` vintage still `SKIP`s, because no file of
that vintage is on disk. Suite is `ALL PASS`.

No `daily_ohlcv.parquet.bak*` files existed anywhere in the repo.

## C. Attempted and REVERTED — `data/equities_nifty500_csv` (150 MB)

**This deletion was executed, found to be unsafe, and rolled back the same night. The folder
is present and must stay.** Full reasoning in `strategies/columbia/data/README.md`.

The premise was that only `strategies/columbia/code/data_layer.py` read it, and that
`data_layer` degrades gracefully to the PIT package. Both were true. The premise missed a
second consumer: `strategies/swing_methods/data.py` reads the same store through
`strategies/data/dhan_nifty500`.

Its `_paths_for()` calls `Path.glob()`, which returns empty for a missing directory **without
raising**. So `load_pit()` silently stopped preferring these files and fell back to the frozen
PIT package for *every* symbol. The cached panel it wrote covered 2006-11-02 → **2026-04-24**
(947 symbols) instead of 2000-01-03 → **2026-07-24** (984 symbols) — three months of the
out-of-sample window dropped with no error message.

**Tonight's blind walk-forwards were not affected**, checked rather than assumed:
`backtest/wf_swing_methods.py` imports the strategy `build` functions from
`strategies/swing_methods/` but not its data layer — it loads prices through
`wf_ram15.load_pit_price_store` (`data/pit/` + `data/equities_csv`, neither of which was
touched). All 14 `backtest/outputs/wf_swingm_*/summary.json` report `end=2026-07-24`. The
truncation reached only the legacy standalone scripts in `strategies/swing_methods/` that read
`_cache/pit.pkl` directly.

The store was restored byte-identically with `data/tools/export_columbia_layout.py` and the poisoned
cache rebuilt. Two artefacts of the attempt were kept because they are independently useful:

- `data/tools/export_columbia_layout.py` — regenerates the folder from `equities_csv` + the
  preserved metadata; `--verify` rebuilds to a temp dir and diffs. Verified to reproduce all
  898 files byte-identically.
- `data/reference/columbia_nifty500_meta/` — `_security_id_map.csv` (895 symbols),
  `_unmapped_symbols.json`, `_FETCH_DONE`.

Reclaiming the 150 MB is only safe once both consumers read the store through a loader that
fails loudly on a missing directory. **Do not** repoint `dhan_nifty500` at
`data/equities_csv`: 2,735 symbols vs 895 would silently redefine the universe.

### Incidental fix

`GUJGASLTD`, `JBCHEPHARM` and `TAKE` were stale in `equities_csv` (ending 2026-07-01 while the
store's other 2,711 symbols reached 2026-07-24). The Nifty-500 copies held 4 extra sessions
(2026-07-02 → 07-07) and the shorter file was a clean byte-prefix of the longer one, so the
tails were appended. 15 other symbols remain stale in `equities_csv` — 14 at 2026-07-01
(mostly Axis ETFs, `ASHIKA`, `AURIGROW`, `BLISSGVS`) and `KALYANI` at 2025-07-04. Not fixed
here; no second copy existed to repair them from.

## D. Desktop source folders deleted

Verified against `DELETE_SAFETY.md`'s verdict table, then removed. **1.05 GB freed.**

| Folder | Freed | Repo copy of record |
|---|---:|---|
| `~/Desktop/momentum scanners` | 61 MB | `data/ohlcv/` (newer), `scanners/registry/` |
| `~/Desktop/Fable Does Momentum` | 230 MB | `strategies/fable15/` |
| `~/Desktop/previous 2 years momentum` | 308 MB | `scanners/nifty500_screener/` (DuckDB byte-identical) |
| `~/Desktop/Hitpicks Strat` | 455 MB | `strategies/hitpicks/` |
| `~/Desktop/columbia momentum` | symlink | symlink only — target untouched |

File-level diffs before deleting showed the only source-side extras were regenerable caches
(`__pycache__`, `.ruff_cache`, `.pytest_cache`, `tsbuildinfo`, fable's `features.parquet` /
`ohlcv_clean.parquet`) and an older `daily_ohlcv.parquet.bak_20260726`.

### Cold copy taken — `archive/source_coldcopy_20260731.zip` (23 KB)

The pre-dedup scanner registry from `momentum scanners` (`ALL_MOMENTUM_SCANNERS.md`,
`all_momentum_scanners.py`) was the one thing unique to the Desktop folders. 21 of its 154
scanner ids resolve to neither an id nor an alias in today's 131-entry registry: the 15 rows
deleted by request in §3 above, plus 6 alias-folded threshold variants whose distinct
parameterisations now survive only as a free-text note.

The *implementations* of the deleted feed scanners were **not** lost —
`fundamental_feed_scanners.py` and `analyze_earnings_result_patterns.py` live in
`~/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/`, which was not
deleted — and their specs remain in `scanners/registry/STRATEGY_REGISTRY.md`.

### Credential sweep before deletion

- `Hitpicks Strat/config/local.env` — a **real Dhan client ID and access token**. Deleted with
  the folder and deliberately **not** cold-copied (see §4 above). Dhan tokens are 1-day JWTs.
- `previous 2 years momentum/.../trendlyne_gainers_probe.py` — a false positive: a redaction
  regex listing `token|auth|session|csrf|jwt|apikey`, not a credential.
- `momentum scanners`, `Fable Does Momentum` — clean.
- The consolidated repo itself is clean: the only match is the documentation text in
  `results/record/provenance/DELETE_SAFETY.md`, and no `.env` file exists anywhere in the tree.

## E. Not deleted — flagged for your decision

- **`~/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/` (1.1 GB)** —
  not on the Desktop and not in scope. Holds ~1 GB of per-trade backtest CSVs
  (`outputs/momentum_scanner_replay_yearwise_20260726/`) whose curated summaries are already
  in `results/reports/scanner_yearwise_2021_2026/`. It is also the **only** surviving home of the
  deleted fundamental/earnings scanner implementations. Your call; deleting it makes that code
  permanently gone.
- **`~/columbia momentum` (2.9 GB, home directory)** — untouched by design. ⚠️ It remains the
  only copy of the deleted futures code and data (`code/{fetch_futures,fno_universe,run_fno,
  run_futures_real}.py`, `data/dhan_futures/`, 6 futures result CSVs). Every restore command in
  the "Reversing any of this" section above depends on it. It is also a git repo with
  uncommitted data changes — keep `.git` if you keep anything.

---

# Pass 3 — the clutter pass, 2026-08-01

**Goal from the user: "too many folders."** Unlike passes 1 and 2, which removed *material*
(futures, duplicate projects, whole source folders), this pass removed **structure**: caches,
navigation layers and mirrored copies. **No research artefact, no result and no published
number was deleted.** The repo went from **627 directories to 553**.

Everything here is in git and reversible with `git revert`, except the caches, which were
never tracked and rebuild themselves.

## What went

| # | What | Dirs | Size | Why it was safe |
|---|---|---:|---:|---|
| 1 | `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` — 46 dirs repo-wide | 46 | 3.4 MB | Untracked, already gitignored, regenerated on the next run. `.gitignore` now also covers the pytest and ruff caches. |
| 2 | 3 empty dirs: `strategies/swing_methods/_cache/`, `strategies/hitpicks/config/`, `backtest/studies/ml_allocator/models/` | 3 | 0 | `_cache` is recreated by `data.py`'s `CACHE_DIR.mkdir(exist_ok=True)`; `models/` has no code reference anywhere; `config/` held only the deleted `local.env` (see Pass 2 credential sweep) and the path is still documented in `hitpicks/tools/dhan_*_cache.py`. |
| 3 | `scanners/by_style/` — 12 folders, 32 symlinks | 13 | 168 KB | A pure navigation layer with **no README and no content of its own** — every entry was a symlink into `engine/` or `registry/`. The style→file mapping is now a table in `scanners/README.md`. Zero information lost. |
| 4 | `by_momentum_style/<14 style dirs>/` — 166 symlinks | 14 | — | Same idea, but these **did** carry content: 122 KB of research narrative across 14 READMEs. Merged into the single `by_momentum_style/README.md` rather than deleted. See the verification below. |
| 5 | `backtest/{leap_voltarget,ml_allocator,ml_allocator_nogold}/outputs/` | 3 | 3.0 MB | Byte-identical mirrors of `backtest/outputs/wf_*`, confirmed by recursive `diff` at deletion time (9, 13 and 34 files, zero differences). Each `run.py` now writes to the canonical dir, so the mirror cannot return. |

## The by_momentum_style merge — how "nothing was lost" was checked

The symlinks were disposable; the READMEs were not. Two mechanical checks, both run against
`git show HEAD:` of the pre-merge files:

1. **Prose:** all **1,121** substantive lines (≥25 chars, excluding headings and the
   cross-links that were deliberately rewritten to anchors) from the 14 style READMEs appear
   verbatim in the merged file. Missing: **0**.
2. **Citations:** the set of backticked repo-relative paths is **identical** before and after
   — 173 unique paths, 0 lost, 0 gained. This is the set `verify_taxonomy.py` checks, so the
   catalog still points at exactly the same code.

`verify_taxonomy.py` dropped its symlink check, which after the merge could only pass
vacuously, and keeps the cited-path, count and futures checks. **That makes the cited-path
check load-bearing:** with no symlinks left, a backticked path is now the only thing tying a
catalog row to real code, and a stale path is no longer caught by a broken link.

## What was proposed for deletion and deliberately kept

These were on the list. Verification said no.

| Kept | Why the plan was wrong |
|---|---|
| `backtest/{ml_ranker,ml_ranker_v2,ml_mix_timer,dmn_stock}/outputs/` | Assumed to be mirrors like the other four. They are not: they hold **65 files that exist nowhere else** — `ic_by_date.csv`, `feature_importance.csv`, `decile_spread.csv`, `all_curves.csv`, `trades_detail.csv` and so on. `ML_RANKER_V2_REPORT.md` §"Artefacts" indexes them **file by file** as "the source of every Study A number". Deleting them would have destroyed the evidence trail behind a published report. |
| `backtest/combine/outputs/` | Assumed to be a mirror. It is **100% unique** — 20 files, **0** matching anything in `backtest/outputs/`. It holds `fable15_gold_silver`, `sweep_fable15_gold`, `columbia_pair_smoke` and `engine_rundir_gilt`, all cited in `MASTER_TABLE_ALL_STRATEGIES.md`. |
| `backtest/outputs/{wf_smoke,smoke_*,demo_donchian*}` | Proposed for deletion "if already excluded from the web app". They are excluded *because* `webapp/tests/test_webapp.py:113` asserts they are hidden — the test names them literally. They are **live fixtures**; deleting them breaks the suite. |
| `strategies/momentum_live/{deployment/,Dockerfile,docker-compose.yml,Makefile}` | Called dead infra. `deployment/` is 5 files in 1 directory (20 KB) and is the subject of `momentum_live/docs/VPS_DEPLOYMENT.md`, which gives `sudo cp deployment/...` instructions line by line, plus 6 rows of `README.md`. Deleting 1 directory would orphan a whole deployment guide. Bad trade. |
| `backtest/outputs/{dropin_*,era_study_dryrun,era_study_reconcile}` | The 12 run dirs that no `.md` cites. They are not stale scratch — they were written **the same night** by work that had just landed (`e623fbe`, the drop-in pipeline layer, whose output convention `PIPELINE.md` §"outputs" documents as `backtest/outputs/dropin_<name>_<universe>/`), and the era-study agent was still writing to the repo during this pass. Left alone. |

## Reversing any of this

```bash
git log --oneline --grep="clutter pass\|Collapse\|single run store"   # the four commits
git revert <sha>
```

The caches are the one exception — they were never tracked, so there is nothing to revert and
nothing to restore; they reappear on the next run.

---

# Pass 4 — the final consolidation, 2026-08-02

The instruction was: *"bring strategies together, delete archive folder, consolidate, merge,
delete crud."* By this point every strategy in `strategies/` had been independently
re-derived by the blind walk-forward program into `backtest/` + `results/`, so the seven
project folders were museums, not dependencies. This pass shrank them to the parts something
still reads.

**Unlike every pass before it, this one had a real safety net: the repo is a git repository
with 55 commits.** Everything below is recoverable with `git checkout <sha>^ -- <path>`.
That is why deletions that were refused in Pass 2 could go ahead here.

| Before | After |
|---|---:|
| working tree (excl. `.git`) | **3.1 G → 2.66 G** |
| `strategies/` | **239 M → 6.3 M** (−97%) |
| `archive/` | 492 K → **gone** |
| `by_momentum_style/` | 156 K → **folded into `docs/`, now `results/record/provenance/`** |
| `data/` | 2.3 G → 2.2 G |
| tracked files | 10,671 → **9,158** (−1,513) |
| directories | 1,013 → **893** (−120) |
| top-level entries | 13 → **10 dirs + 3 files** |

## A. `archive/` — deleted entirely (explicit instruction)

Both items were committed, so **git history holds them and they are the only copies**:

| Deleted | What it was | Recover with |
|---|---|---|
| `archive/source_coldcopy_20260731.zip` (23 KB) | The cold copy taken before the Desktop source folders were deleted on 2026-07-31 — the pre-dedup **154-entry scanner registry**, called out in `DELETE_SAFETY.md` as "the one thing unique to those folders" | `git checkout <sha>^ -- archive/source_coldcopy_20260731.zip` |
| `archive/shaktimaan_LOST_SOURCE/` (469 KB, 20 files) | Six `.pyc` files and their generated disassembly + strings dumps. The weekly Weinstein-style stage+tag system whose Python source was never git-tracked anywhere and is lost | `git checkout <sha>^ -- archive/shaktimaan_LOST_SOURCE` |

Nothing runnable was lost — the shaktimaan material was bytecode, and no number was ever
claimed for it. `strategies/README.md`, `results/record/provenance/TAXONOMY.md`, `results/record/provenance/BY_MOMENTUM_STYLE.md` and
`results/MASTER_TABLE_ALL_STRATEGIES.md` were updated to say "deleted, in git history" rather
than pointing at a folder that no longer exists.

## B. `strategies/` — 239 M → 6.3 M

The rule was: keep (i) anything on the live-dependency map, (ii) the project README,
(iii) the results of record. Everything else went.

| Project | Before | After | What went |
|---|---:|---:|---|
| `columbia/` | 201 M | 2.1 M | `code/_ohlcv_cache.pkl` (130 M) and `code/_panel_cache_merged.pkl` (69 M) — regenerable pickle caches. **All 46 `.py` modules, `docs/` and `results/` kept**: they are the credited source for a dozen ported `backtest/wf_*.py` modules, and `results/nav_exports/` is a live webapp catalog dependency. |
| `hitpicks/` | 32 M | 796 K | 533 per-run trade / equity-curve / metric CSVs and a 2.6 M parquet cache, all superseded by the blind `backtest/outputs/wf_hitpicks*` reruns. The **58 `summary.md` files were merged** into one `results/EXPERIMENT_SUMMARIES.md` (2,041 lines), collapsing 33 nested directories to zero. |
| `sector_rotation/` | 520 K | 4 K | All five export files were `md5`-identical to copies already under `fable15/`. Deleted; the README stays and now maps each old filename to its surviving location. |
| `fable15/` | 2.4 M | 2.4 M | Nothing. Four separate live dependencies live here. |
| `momentum_live/` | 1.3 M | 724 K | Caches only — it is a live `run_tests.py` suite. |
| `swing_methods/` | 400 K | 340 K | Caches only — `backtest/wf_swing_methods.py` imports nine of its modules at runtime and asserts each is the file on disk. |

## C. `data/equities_nifty500_csv/` (150 MB) — the Pass 2 refusal, finally executed

Pass 2 §C deleted this store and restored it the same night, and set an explicit condition for
any future attempt: *"safe once `swing_methods` and `columbia` both read the store through a
loader that fails loudly on a missing directory."* **That condition was met before deleting.**

1. `strategies/swing_methods/data.py::_paths_for` now raises `FileNotFoundError` instead of
   letting `Path.glob()` return an empty mapping for a missing directory.
2. `strategies/columbia/code/data_layer.py::_resolve_symbol_sources` now raises when the
   `merged` dataset is requested and the dhan store is absent, instead of silently degrading
   to `github` and quietly ending the panel at the frozen package date.
3. Tracing every consumer showed **nothing on the live path reads it at all**. The one live
   importer of `swing_methods`, `backtest/wf_swing_methods.py`, imports the `strat_*` modules
   but builds its panels from `backtest/data_api.py`'s `OhlcvStore`.
4. `python3 data/tools/export_columbia_layout.py --verify` was run immediately beforehand and
   reported **all 898 files byte-identical**, so the store is reproducible on demand.

Deleted with it: the two now-pointless symlinks `strategies/data/dhan_nifty500` and
`strategies/columbia/data/dhan_nifty500`. No dangling symlink remains anywhere in the tree.

## D. `by_momentum_style/` — folded into `docs/` (now `results/record/provenance/`)

The folder was one README and one script after the Pass 3 merge. Both moved:
`by_momentum_style/README.md` → `results/record/provenance/BY_MOMENTUM_STYLE.md`, and
`by_momentum_style/verify_taxonomy.py` → `results/record/provenance/tools/verify_taxonomy.py` (its `REPO` anchor
and document list rewritten for the new depth, and `by_momentum_style/` dropped from its
`TOP_LEVEL` prefix tuple). Seven documents that referenced the old paths were updated.

## E. Refused — what was on the list and deliberately kept

| Kept | Why |
|---|---|
| `scanners/nifty500_screener/backend/data/` (146 M: the 132 M DuckDB + 14 M of dated report JSON) | **Git-ignored — it is not in history.** The safety net this whole pass leans on does not cover it, so deleting the dated reports would be irreversible. The DuckDB was to be kept regardless; the reports stay with it. |
| `strategies/hitpicks/results/{backtest.csv, trade_log_validation/}` | Same reason: git-ignored by the project's own `.gitignore`, so working-tree-only. Not merged into `EXPERIMENT_SUMMARIES.md` either — the merged file says so explicitly. |
| `scanners/engine/` (43 modules, 784 K) | No live importer, but it is the code that `scanners/registry/`'s five catalogs document entry by entry, and `results/record/provenance/dedup_scanners_report.md` cites 19 of its modules by name. Small, and deleting it would orphan the catalogs. |
| `strategies/columbia/code/*.py` (46 modules) | Every reference from `backtest/` is a `"Adapted from"` docstring credit rather than an import — but that credit is the provenance chain for `costs.py`, `wf_csmom_variants.py`, the three ML feature modules and `wf_relative_strength.py`. 588 K total. |
| `strategies/swing_methods/{run_bench,run_sweep}.py` | Superseded study drivers that now resolve through a deleted store. Kept because they document how the original benchmark was driven, and with the new guard in `_paths_for` they fail loudly instead of silently. |
| `strategies/sector_rotation/README.md` | The folder's five data files went, but the README carries the RRG methodology for the locked FABLE-15 spec and is the pointer telling the next reader where each file went. |

### Superseded 2026-08-02 — two of the rows above no longer hold

The table above is the record of what Pass 4 refused. **Two of those refusals were
overturned later the same day**, when the restructure removed the `scanners/` tree
altogether (commit `98c5524`). The rows are left as written; this note is the amendment.

- **`scanners/engine/` (43 modules, 784 K) and `scanners/registry/` — now removed.** They
  were tracked, so git history is a complete safety net: `git show b1c3601:scanners/<path>`
  reads any single file and `git checkout b1c3601 -- scanners/` restores the tree. The
  catalog-orphaning argument still stands — `dedup_scanners_report.md`, `TAXONOMY.md` and
  `BY_MOMENTUM_STYLE.md` do cite those modules by name, and those citations are now
  historical. They carry a banner saying exactly that rather than being rewritten.
- **`scanners/nifty500_screener/` — not deleted, moved.** The backend is retained as
  `backtest/scanner_tools/screener/` (`run_tests.py`'s `screener_backend` suite, 111 tests,
  still passes from that directory). The two OHLCV refreshers that lived in
  `scanners/engine/` — `fetch_dhan_daily.py` and `watchlist_parquet_db.py` — are retained
  as `data/tools/fetch_dhan_daily.py` and `data/tools/watchlist_parquet_db.py`.
- **The screener's DuckDB was preserved rather than deleted, and the reason is unchanged
  from the row above: it is gitignored, so it is *not* in history.** Every other removal in
  this document leans on git as the safety net; that net does not cover this file, so
  deleting it would have been the one irreversible act in the pass. It and the dated report
  JSON were cold-copied to `data/screener_cache/` (zstd, round-trip verified by SHA-256)
  instead. Nothing in the repo reads them; see `data/screener_cache/README.md`.

Everything else `scanners/` held was deleted and is recoverable only from git history at
`b1c3601`.

## Reversing Pass 4

```bash
git log --oneline --grep="final consolidation"
git checkout <sha>^ -- archive/                        # or any other path above
python3 data/tools/export_columbia_layout.py           # rebuilds equities_nifty500_csv/
```

## Gate

17/17 suites via `python3 run_tests.py`, 274 relative markdown links with 0 broken,
`python3 results/record/provenance/tools/verify_taxonomy.py` clean, and no dangling symlinks.
