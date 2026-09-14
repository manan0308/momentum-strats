# Delete-Safety Verdict — Source Folders (2026-07-27)

> ## ✅ EXECUTED 2026-07-31 — the Desktop sources are gone
>
> The four Desktop folders and the Desktop `columbia momentum` symlink were deleted on
> 2026-07-31, **1.05 GB freed**. A separate `data/` cleanup freed another **1.20 GB**.
> The full record — what was deleted, what was verified first, what was kept and why — is
> in [`DELETIONS.md`](DELETIONS.md) §"Pass 2".
>
> | Source | Status | Freed |
> |---|---|---:|
> | `~/Desktop/momentum scanners` | **DELETED** | 61 MB |
> | `~/Desktop/Fable Does Momentum` | **DELETED** | 230 MB |
> | `~/Desktop/previous 2 years momentum` | **DELETED** | 308 MB |
> | `~/Desktop/Hitpicks Strat` | **DELETED** | 455 MB |
> | `~/Desktop/columbia momentum` | **symlink DELETED** — target untouched | — |
> | `~/columbia momentum` (home dir) | **KEPT** — see the standing warning below | — |
> | `~/Documents/Codex/2026-05-31/...` | **KEPT** — your call, 1.1 GB | — |
>
> Cold copy taken before deleting: `archive/source_coldcopy_20260731.zip` (23 KB) — the
> pre-dedup 154-entry scanner registry, the one thing unique to those folders.
>
> The pre-delete ritual below was followed: the credential sweep found a real Dhan token in
> `Hitpicks Strat/config/local.env` (deleted with the folder, deliberately not preserved) and
> one false positive. Item 4 — **`git init` this repo — is still not done, and is now the
> single largest remaining risk**, because the sources that used to be the backup no longer
> exist.

## Safe to delete (fully captured here)

| Source folder | Verdict | Notes |
|---|---|---|
| `~/Desktop/momentum scanners` | **SAFE** | Parquet+symbols live in `data/ohlcv/` (newer than source); registry docs in `scanners/registry/`; its `data/` was already just a symlink to columbia. |
| `~/Desktop/Fable Does Momentum` | **SAFE** | Engine, orphan inputs, results of record all in `strategies/fable15/`. The 198MB of caches are regenerable (`01_clean.py` → `03_features.py`). |
| `~/Desktop/previous 2 years momentum` | **SAFE** | Full project (minus node_modules/dist — `npm install` rebuilds) in `scanners/nifty500_screener/`, including the 138MB DuckDB. |
| `~/Desktop/Hitpicks Strat` | **SAFE with caveat** | src/tools/config/docs/results + small reference data copied. **NOT copied: data/cache (276MB), data/instruments (71MB), data/universes (75MB)** — regenerable via its own tools + a Dhan token, but regeneration in the future fetches *future* data; the exact April-2026 snapshots die with the folder. If you care about bit-exact reproduction of its published results, copy those three dirs first. |
| `~/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for` | **SAFE with caveat** | All 42 modules + configs + curated results copied. NOT copied: ~290MB fetch caches (superseded), ~300MB dated scan CSVs (historical snapshots — only curated summaries kept), 57 SSR bhavcopy CSVs (re-downloadable from NSE, annoying). The yearwise backtest outputs generated this weekend WERE copied (`results/reports/scanner_yearwise_2021_2026/`), but the full signals/trades CSVs per window (~1GB) live only in the source — copy `outputs/momentum_scanner_replay_yearwise_20260726/` if you want per-trade drilldown later. |
| `~/columbia momentum` | **SAFE with two caveats** | Code (paths fixed), docs, results, swing methods, sector exports, and ALL data (equities CSVs refreshed here to Jul-24, PIT package, constituents) copied. Caveat 1: **futures code + data were deleted from this repo by your instruction** — `~/columbia momentum/{code/fetch_futures.py, fno_universe.py, run_fno.py, run_futures_real.py}`, `data/dhan_futures/` and 6 futures result CSVs exist ONLY in the source. Deleting it makes the futures deletion permanent (see `DELETIONS.md`). Caveat 2: it's a git repo with uncommitted data changes — if you keep anything, keep `.git`. |
| github.com/manan0308/momentum-live | **N/A** | Lives on GitHub; local copy in `strategies/momentum_live/`. Its backtest artifacts were never in git anywhere — the 45.8% headline is unreproducible from files, already flagged in the catalog. |

## Deleted-by-request items — the permanence warning

> **Status after the 2026-07-31 pass.** The Desktop sources are gone, so this warning has
> partly come due — but the two items it was written about both survive, because neither lived
> on the Desktop:
>
> - **Futures code + data** — still only in `~/columbia momentum/`, which was **not** deleted.
>   The warning below stands in full: deleting that home-directory folder makes the futures
>   work permanently gone.
> - **Fundamental / earnings-feed scanner code** — `fundamental_feed_scanners.py` and
>   `analyze_earnings_result_patterns.py` still exist in
>   `~/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for/`, also not
>   deleted. Their specs remain in `scanners/registry/STRATEGY_REGISTRY.md`, and the pre-dedup
>   catalogue rows are in `archive/source_coldcopy_20260731.zip`.


Per your instruction, fundamental/earnings-feed scanner code and all futures
code/data were **deleted from this repo** (full inventory + restore commands in
`DELETIONS.md`). They currently survive only inside the source folders. **The moment
you delete the sources, those are gone from this machine permanently.** If there is
any chance you'll want the futures research or the fundamental overlay skeletons
back, copy them somewhere cold first (they're ~25MB total).

Also gone from everywhere except sources: shaktimaan's caches (worthless without its
already-lost source; the .pyc + disassembly ARE preserved here).

## Recommended pre-delete ritual

1. `python3 results/record/provenance/tools/verify_taxonomy.py` — must exit 0.
2. Run the credential sweep on sources before deletion (a gitignored `local.env` with
   real credentials was found copied here once; sources may hold more):
   `grep -rlE "eyJ0eXAiOiJKV1Q|ACCESS_TOKEN=" ~/Desktop/"Hitpicks Strat" ~/columbia\ momentum ...`
3. Optional cold copies: Hitpicks' three data dirs, Codex `momentum_scanner_replay_yearwise_20260726/`, columbia futures files.
4. `git init` this repo and commit — it is currently NOT under version control, which
   is the single biggest remaining risk to all of this work.
