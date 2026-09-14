# FILE_TREE — what every folder is, and why its data exists nowhere else

Written 2026-08-01, in answer to "too many folders — get rid of what we don't need, or explain
why each one exists and why its data is unique."

**Both were done.** The pruning is in [`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md) §"Pass 3" and
summarised at the bottom of this file. This page is the justification: every top-level folder
and every major subfolder, with what it is, **why its data is not available anywhere else in
the tree**, and its size.

> **Read the honest headline first.** The durable folder count went from **581 to 548** — a
> 6% cut, not the large one that was hoped for. That is not for lack of looking. **266 of the
> 548 directories (49%) are `backtest/outputs/`**, one directory per backtest run, and **142 of
> the 154 run directories are cited by name in a published report.** In a research repo the
> folder count *is* the evidence base; cutting it further means deleting the runs that the
> reports stand on. What could go without losing anything went. The remaining levers, all of
> which cost something real, are listed in [§Safe to delete later](#safe-to-delete-later) with
> exact sizes so the call is yours.

Sizes are `du -sh` at the time of writing. Directory counts exclude `__pycache__` and other
caches, which regenerate on every run and are not meaningful.

---

## Top level

Since the 2026-08-02 restructure (`98c5524`) there are **four** top-level folders, one per
stage of the work: the rules, the data they run on, the machinery that runs them, and what
came out.

| Folder | Size | Dirs | What it is | Why it is unique |
|---|---:|---:|---|---|
| [`strategies/`](#strategies) | 1.5 M | 31 | One folder per strategy — `strategy.py` under the drop-in contract, plus its README | **The rules themselves**, in the one form `backtest/pipeline/run.py` executes. Absorbed `strategies_dropin/` on 2026-08-02. |
| [`data/`](#data) | 2.4 G | 194 | Every price, universe and reference series the repo runs on | **Primary source.** Nothing else in the tree holds raw market data; every other folder consumes it through a path or a symlink. |
| [`backtest/`](#backtest) | 355 M | 587 | The engine, the walk-forward drivers, the ML studies, the screener backend, and the single run store | **The run store.** `outputs/` is the one place a run's contract files live; every report, the web app and the visualiser read from it. |
| [`results/`](#results) | 52 M | 88 | The published reports, [`record/`](#resultsrecord) (the numbers of record + provenance), [`app/`](#resultsapp) (web app + visualiser) and `prior_research/` | **The findings**, plus the only layer that renders and serves them. |

Root files: `README.md` (start here — it is the only root document), `run_tests.py` (the only
valid test entrypoint) and `requirements.txt`.

**Where the old top-level folders went** (all on 2026-08-02, commit `98c5524`):

| Was | Now |
|---|---|
| `docs/` | `results/record/provenance/`; `STORY.md` and this file moved up to `results/record/` |
| `webapp/` | [`results/app/webapp/`](#resultsapp) |
| `visualiser/` | [`results/app/visualiser/`](#resultsapp) |
| `strategies_dropin/` | absorbed into [`strategies/<name>/strategy.py`](#strategies); the template is `strategies/_template.py` |
| `scanners/` | [removed](#scanners--removed-2026-08-02). Screener backend kept at `backtest/scanner_tools/screener/`, OHLCV refreshers at `data/tools/`; the rest is in git history at `b1c3601`. |

---

## data

**2.4 G, 194 dirs** (was 2.3 G before the 2026-08-01 max-clean: bhavcopies compressed 486 M → 148 M archive, 295 M of db/ staging/backup parquets deleted, 9 M raw AMFI xlsx deleted). The reason the repo is self-contained. Everything else reads from here.

| Subfolder | Size | What it is | Why unique |
|---|---:|---|---|
| `db/` | 814 M | The canonical parquet layer — adjusted all-market panel 1994-2026, indices | **Built once, read by everything.** `data/tools/build_db.py` / `build_all_market*.py` derive it from the bhavcopy archive; rebuilding costs hours. The corporate-action adjustment lives only here. |
| `bhavcopies_1994_2026.tar.zst` | 148 M | All 5,238 raw NSE daily bhavcopy files 1994-2026 in one zstd archive (count-verified) | **The primary source, cold.** Everything in `db/` is derived from these; 1994-2015 is slow/flaky to re-download. Unpack only for a from-scratch rebuild. Gitignored. |
| `94-26 backtest data/` | 13 M | The 1994-2026 all-market pipeline, self-contained: `bhavcopies_raw/` (staging dir, kept empty — unpack the root archive to rebuild), `pipeline/` (the 5 builder scripts + the universe builder), `top{500,750,1000,1500}_94_26/` month-end membership, `indices/`, `qc/` | **Inputs and builders in one place.** Its outputs still land in `db/` — every consumer in `backtest/` reads from there. Own README. |
| `equities_csv/` | 310 M | 2,735 per-symbol OHLCV CSVs, all NSE | **The per-symbol layout.** Strategies that want one file per stock read this; the ported runners reach it through `backtest/strategy_sources/`. |
| `pit/` | 236 M | The point-in-time Nifty 500 membership package | **The honesty layer.** Daily membership intervals are what separates a 15.0% PIT result from a 42.5% survivorship-biased one. Cannot be reconstructed from current constituent lists. |
| ~~`equities_nifty500_csv/`~~ | ~~150 M~~ | 898 per-symbol CSVs, Nifty-500 subset — 895 of 898 byte-identical to `equities_csv/` | **Removed 2026-08-02** behind two loud-failure loader guards; see [§Safe to delete later](#safe-to-delete-later). |
| `ohlcv/` | 31 M | `daily_ohlcv.parquet` + `symbols.parquet` — the 1,239-symbol watchlist store | **A different shape and cadence to `db/`.** Refreshed by `data/tools/watchlist_parquet_db.py` and `data/tools/fetch_dhan_daily.py`. Deliberately **not** a pipeline universe: no survivorship metadata, no point-in-time membership. |
| `screener_cache_coldcopy_20260803.tar.zst` | 83 M | One zstd cold copy of the Nifty-500 screener's derived store (DuckDB + reports + README with rebuild instructions) | **Gitignored, so history never held it.** Folder removed 2026-08-03; this file is the only copy. |
| `constituents/` | 4.1 M | NSE constituent snapshots and current lists | **Index membership** as published, the input to the PIT package. |
| `indices/` | 2.3 M | Index series | Benchmarks — the comparison every result is scored against. |
| `overlays/` | 324 K | GOLDBEES / SILVERBEES / gilt ETF series | **The overlay sleeves** used by `combine/`. |
| `reference/`, `pit_patches/` | 680 K | Scrip master, symbol maps, the AMFI SHA-1 manifest (`amfi_mcap_sources.csv`), hand-applied PIT corrections | **Hand-curated.** `pit_patches/` is manual repair work that no script regenerates. The AMFI size-band history itself lives in `db/mcap_classification.parquet`; the raw xlsx were deleted 2026-08-01 and the empty `amfi_mcap/` folder followed on 2026-08-02, leaving only the manifest. |
| `tools/` | 116 K | The seven builder/maintenance scripts (§ below) | **The maintenance drawer**, moved off the top of `data/` on 2026-08-02. |

`data/tools/` (7 scripts) holds the remaining builders — `build_db.py`,
`fetch_amfi_mcap.py`, `apply_pit_patches.py`, `merge_indices_full.py`,
`export_columbia_layout.py`, plus the two OHLCV refreshers `watchlist_parquet_db.py` and
`fetch_dhan_daily.py` that came out of `scanners/engine/` when it was removed. They sat at the
top of `data/` until 2026-08-02; each
resolves `data/` as `Path(__file__).resolve().parent.parent`, so run them by path from
the repo root rather than copying them elsewhere. The all-market chain moved on 2026-08-01 into
`data/94-26 backtest data/pipeline/`: `fetch_bhavcopies.py` → `build_all_market.py` →
`extend_all_market_1994.py` → `build_all_market_adjusted.py` →
`build_universes_94_26.py`, with `test_build_all_market.py` beside them.

---

## strategies

**1.5 M, 31 dirs.** Sixteen rules, one folder each, plus `_template.py` and a `README.md`. A
strategy folder holds `strategy.py` (the rule, runnable) and `README.md` (the rule in plain
English, its blind number, and the run directory that proves it) — nothing else.

| Entry | What it is | Why unique |
|---|---|---|
| 16 × `<english_name>/` | One rule each — `bollinger_extreme_weekly/`, `calm_and_fresh_momentum/`, `champion_blend_lowvol_gold/`, `changepoint_momentum/`, `classic_12_1_momentum/`, `donchian_weekly_breakout/`, `fable15_regime_momentum/`, `gold_diversifier_overlay/`, `kaufman_adaptive_swing/`, `keep_winners_rotation/`, `momentum_low_volatility/`, `multi_timeframe_rs_swing/`, `relative_strength_vs_index/`, `sector_rrg_bonus/`, `volatility_scaled_momentum/`, `weinstein_stage2_swing/` | **The rules in executable form.** Eleven are drop-ins under `PIPELINE.md`'s contract; five are runners the contract deliberately cannot express. Each thin file *imports* the scorer from the `backtest/` study that produced the published number, so it cannot drift from it. |
| `_template.py` | The copy-me starting point — a working strategy, heavily commented | **The reference implementation** of the drop-in contract. Was `strategies_dropin/_template.py` until 2026-08-02. |
| `keep_winners_rotation/production/` | Removed 2026-08-03 — it was a vendored clone of the user's own github.com/manan0308/momentum-live; the canonical copy lives there (local snapshot recoverable at 3efe2f7) | — |

**This folder used to be something else.** Until 2026-08-02 it held seven prior research
projects copied in whole (`columbia/` 201 M, `hitpicks/` 32 M, `fable15/`, `swing_methods/`,
`sector_rotation/` …). Their written records moved to `results/prior_research/`, the few input
files their ports still read moved to `backtest/strategy_sources/`, and the code was deleted —
recoverable from git history. On the same day `strategies_dropin/` was absorbed here: its
three files became `strategies/_template.py`,
`strategies/momentum_low_volatility/strategy.py` and
`strategies/donchian_weekly_breakout/strategy.py`.

---

## backtest

**355 M, 587 dirs — 65% of the repo's folders.** The engine plus the run store.

| Subfolder | Size | Dirs | What it is | Why unique |
|---|---:|---:|---|---|
| `outputs/` | 217 M | 266 | **The canonical run store** — 154 run dirs, each with `equity_curve.csv`, `summary.json`, `config.json` (+ `folds.csv`, `trades.csv`) | **One directory per backtest run.** 142 of 154 are cited by name in a published report; the web app catalogues them; the master table is built from them. This is the evidence base. |
| `ml_ranker_v2/` | 3.9 M | 3 | LightGBM cross-sectional ranker, v2 | Its `outputs/` holds 19 diagnostic files — IC by date/year/decay, decile spread, feature importance, buffer schedule — that `ML_RANKER_V2_REPORT.md` indexes **file by file** as the source of every Study A number. Not mirrored anywhere. |
| `dmn_stock/` | 1.6 M | 2 | Stock-level Deep Momentum Network | 17 unique diagnostics (concentration per book, sizing IC, training history). |
| `ml_ranker/` | 1.5 M | 2 | The v1 ranker — highest Sharpe in the repo (1.03) | 15 unique diagnostics. |
| `combine/` | 1.2 M | 5 | NAV blending + overlay sweeps | Its `outputs/` is **100% unique** — 20 files, zero mirrored. Holds the gold/silver blends and two code-path smoke runs cited in the master table. |
| `ml_mix_timer/` | 916 K | 2 | Regime-timed sleeve mixer | 14 unique diagnostics (breadth parquet, clip stats, timing controls). |
| `tests/` | 560 K | 1 | The engine suite — 90 tests | Includes the no-lookahead proof: a store truncated 18 months early must produce bit-identical NAVs. |
| `pipeline/` | 236 K | 2 | The drop-in contract + runner | The one-command path from a `.py` file to a blind number. |
| `leap_fastrev/`, `leap_cagrfirst/`, `leap_voltarget/`, `ml_allocator*/` | 736 K | 5 | Research leaps: fast reversion, CAGR-first guard, vol-targeted leverage, sleeve allocators | Each is a distinct study with its own report. Their run outputs now live in `outputs/` only. |
| `scanner_tools/screener/` | 1.6 M | 11 | The Nifty-500 EOD screener, **backend only** — 63 Python modules across `app/`, `scripts/` and `tests/`: 9 setup templates, the Weinstein/Minervini/Hurst indicator stack, 111 tests | **The only per-stock entry-signal stack left.** Retained here on 2026-08-02 when `scanners/` was removed; the React frontend was not kept (recoverable at `b1c3601`), and its derived DuckDB is archived as `data/screener_cache_coldcopy_20260803.tar.zst`. |
| `strategy_sources/` | — | 3 | The few input files the ported strategy runners still read | Kept when the seven prior-research project trees were deleted from `strategies/` on 2026-08-02. |

Top-level `backtest/*.py`: the engine, `walkforward.py`, and ~20 `wf_*.py` study drivers.

---

## scanners — removed 2026-08-02

**The folder no longer exists.** It was removed in commit `98c5524`. Entry signals were never
portfolios, and only two parts of it had a live consumer:

| Was | Size when removed | Now |
|---|---:|---|
| `scanners/nifty500_screener/` — full-stack EOD screener (FastAPI + React), 9 setup templates, the Weinstein/Minervini/Hurst indicator stack, 111 backend tests | 148 M | **Kept**, as [`backtest/scanner_tools/screener/`](#backtest). Its 132 M DuckDB and dated report JSON were gitignored, so they could not be recovered from history — they were cold-copied to `data/screener_cache_coldcopy_20260803.tar.zst` rather than deleted. |
| `scanners/engine/fetch_dhan_daily.py`, `watchlist_parquet_db.py` — the OHLCV refreshers | — | **Kept**, as `data/tools/fetch_dhan_daily.py` and `data/tools/watchlist_parquet_db.py`. |
| `scanners/engine/` (the other 37 flat modules), `scanners/registry/` (the 154-entry inventory, the 57-scanner registry, the Minervini deep spec), `scanners/README.md` | 952 K | **Removed.** They were tracked, so **git history is their only home**: `git show b1c3601:scanners/...`, or `git checkout b1c3601 -- scanners/` to restore the tree wholesale. |

Sizes above are what `du -sh` reported before the removal; no size is quoted for the folder now,
because there is nothing left to measure.

---

## results

**52 M, 88 dirs.** What the repo exists to produce, the record behind it, and the layer that
serves it. It absorbed `docs/`, `webapp/` and `visualiser/` on 2026-08-02.

- **21 report `.md` files** — one per study, plus `all_metrics.json` (machine-readable).
  **Unique:** these are the written findings; nothing regenerates the analysis.
- [`record/`](#resultsrecord) (1.3 M) — the numbers of record and the provenance behind them.
- [`app/`](#resultsapp) (22 M) — the web app and the visualiser.
- `prior_research/` (27 M, 7 dirs) — curated legacy artefacts from the source projects:
  `swing_methods/` (23 M), `ssr_maverick/`, `portfolio_sims/`, `universes/`, `exit_rules/`,
  `adaptive_momentum/`, `meta_intelligence/`, `sector_rotation/`. **Unique:** the source folders
  these came from were deleted on 2026-07-31 and 2026-08-02; this is the only surviving copy.
- `scanner_yearwise_2021_2026/` — curated summaries of a ~1 GB replay that was left behind.

---

## results/app

**22 M.** The serving and rendering layer. Was two top-level folders, `webapp/` and
`visualiser/`, until 2026-08-02.

`results/app/webapp/` — **19 M, 36 dirs.** `python3 results/app/webapp/serve.py` →
`http://127.0.0.1:8787`. `capabilities.py`, `pipeline.py`, `runconfig.py`, `serve.py` +
`tests/` are **unique serving logic** — the run catalog, the hidden-prefix rules, the
path-traversal guards. `runs/` (17 M, 30 dirs) and `compare/` (1.5 M, 4 dirs) are
**gitignored** — the user's own run history and comparison cache. Not unique in the sense that
the engine can recompute them, but **not recoverable from git either**, because they were never
tracked.

`results/app/visualiser/` — **3.1 M, 7 dirs.** `plot_report.py` turns any run directory into an
HTML report — equity vs indices, monthly P&L grid, drawdown, rolling ratios. `demo/` (2.6 M) is
the worked example. **Unique:** the only rendering layer; the web app calls into it rather than
duplicating it.

---

## results/record

**1.3 M, 7 dirs.** The repo's memory of itself. Was `docs/` until 2026-08-02, when it was
folded into `results/record/` so the numbers of record and the paperwork behind them sit
together.

Top level: `MASTER_TABLE_ALL_STRATEGIES.md`, `WALKFORWARD_LEADERBOARD.md`, `RERUN_DELTAS.md`,
`QC_REPORT.md` (a copy of record) and the two long-form documents `STORY.md` and this file.

`provenance/`: `SOURCES.md` (where every file came from), `DELETIONS.md` (what was removed and
where it still exists), `DELETE_SAFETY.md` (the pre-delete ritual), `TAXONOMY.md` (the master
count), `GUIDE.md`, `PIPELINE.md`, `BY_MOMENTUM_STYLE.md`, `FINAL_SCAN_REPORT.md` (the
integrity scan), `dedup_scanners_report.md`, plus `pit_validation/`, `all_market_pit/`,
`all_market_adjusted/`, `amfi_mcap/` — the data-validation evidence. **Unique:** provenance is
reconstructible from nothing else, and the source folders it describes are gone.

---

## strategies_dropin — absorbed 2026-08-02

**The folder no longer exists**; nothing was lost. Its 52 K moved into
[`strategies/`](#strategies) in commit `98c5524`, one folder per strategy:
`_template.py` → `strategies/_template.py`, `dropin_mom_lowvol.py` →
`strategies/momentum_low_volatility/strategy.py`, `dropin_donchian.py` →
`strategies/donchian_weekly_breakout/strategy.py`. The contract they implement is unchanged and
still documented in [`provenance/PIPELINE.md`](provenance/PIPELINE.md) — copy the template, edit
`META` and `build()`, get a blind number in one command.

---

## archive — deleted 2026-08-02

The folder is gone, on the user's explicit instruction. It held two items, both of which were
committed, so **git history is now their only home**: `source_coldcopy_20260731.zip` (the
pre-dedup 154-entry scanner registry, cold-copied before the Desktop source folders were
deleted) and `shaktimaan_LOST_SOURCE/` (the Weinstein-style weekly stage+tag system as `.pyc`
bytecode plus a generated disassembly — never runnable, no number ever claimed for it).

Recover either with `git checkout <sha>^ -- archive/`; see
[`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md) §"Pass 4 A".

---

## What was pruned in the final consolidation (2026-08-02)

Full detail in [`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md) §"Pass 4".

| What | Before | After |
|---|---:|---:|
| `strategies/` — pruned to the live-dependency map + READMEs + results of record | 239 M | **6.3 M** |
| `archive/` — deleted entirely (committed first; git history holds it) | 492 K | **gone** |
| `data/equities_nifty500_csv/` — regenerable duplicate, retired behind two new loader guards | 150 M | **gone** |
| `by_momentum_style/` — folded into `results/record/provenance/BY_MOMENTUM_STYLE.md` + `results/record/provenance/tools/` | 156 K | **gone** |
| working tree (excl. `.git`) | 3.1 G | **2.66 G** |
| tracked files | 10,671 | **9,158** |
| directories | 1,013 | **893** |

Gate: 17/17 suites, 0 broken markdown links, `results/record/provenance/tools/verify_taxonomy.py` clean, webapp
serves its catalog (283 strategies incl. all 6 columbia NAV books) over real HTTP.

---

## What was pruned in the clutter pass (2026-08-01)

Full detail in [`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md) §"Pass 3".

| What | Dirs | Size |
|---|---:|---:|
| `__pycache__` / `.pytest_cache` / `.ruff_cache` (46 dirs) | 46 | 3.4 MB |
| `scanners/by_style/` — 32 symlinks, no content of its own | 13 | 168 KB |
| `by_momentum_style/<14 styles>/` — 166 symlinks, READMEs merged into one file | 14 | — |
| `backtest/{leap_voltarget,ml_allocator,ml_allocator_nogold}/outputs/` — byte-identical mirrors | 3 | 3.0 MB |
| 3 empty directories | 3 | 0 |

**Durable: 581 → 548 directories (−33).** The 46 caches are counted separately because they
come back on the next test run — they are noise in any folder count, which is why `.gitignore`
now covers all three kinds.

Four commits, each revertible: `5014daf` (caches), `d4a6cca` (by_style), `a370a18`
(by_momentum_style), `ed4943c` (run store).

**Proposed but deliberately kept** — verification contradicted the plan in five places:
`ml_ranker`/`ml_ranker_v2`/`ml_mix_timer`/`dmn_stock` outputs (65 files that exist nowhere else
and are indexed file-by-file by their reports), `combine/outputs` (100% unique), the
smoke/demo run dirs (live test fixtures — `test_webapp.py:113` names them), the live-trading
deployment files (then `strategies/momentum_live/`, now `strategies/keep_winners_rotation/production/`) (1 directory, but `VPS_DEPLOYMENT.md` is written around it), and the 12 fresh
`dropin_*` / `era_study_*` run dirs (written hours earlier by work that had just landed).

---

## Safe to delete later

Everything here was kept **defensively**, not because it is irreplaceable. Each row says what
it costs.

| Item | Size | Dirs | What you lose |
|---|---:|---:|---|
| `results/app/webapp/runs/` + `results/app/webapp/compare/` | 18.5 MB | 33 | **The biggest single folder win available.** Your saved runs and comparisons in the UI. The engine recomputes any of them, but these are **gitignored — deleting is not revertible.** It is your own history, which is why I did not touch it. `rm -rf results/app/webapp/runs results/app/webapp/compare` |
| ~~`data/equities_nifty500_csv/`~~ | ~~150 MB~~ | — | **Done on 2026-08-02.** Both loaders were given a loud-failure guard first (`swing_methods/data.py::_paths_for`, `columbia/code/data_layer.py::_resolve_symbol_sources`), and `export_columbia_layout.py --verify` confirmed all 898 files reproduce byte-identically before the deletion. See [`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md) §"Pass 4 C". |
| `.git/` history | 1.8 GB | — | 37% of the repo's 4.8 GB. `git gc --aggressive` will reclaim some; a shallow clone would reclaim most, at the cost of every revert command in `DELETIONS.md`. |
| `data/94-26 backtest data/bhavcopies_raw/` 1994-2015 | 482 MB | — | Re-downloadable from NSE, but slowly and unreliably for the old years. It is the primary source behind the two-decade era study. |
| `results/prior_research/swing_methods/` | 23 MB | 1 | Legacy artefacts whose source folders are already deleted — this is the only copy. Keep unless you are sure. |
| ~~`archive/shaktimaan_LOST_SOURCE/`~~ | ~~464 KB~~ | — | **Deleted 2026-08-02** on the user's instruction, together with the rest of `archive/`. It was committed first, so git history is now the only copy — recover with `git checkout <sha>^ -- archive/`. |
