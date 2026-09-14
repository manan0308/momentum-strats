# Source Folder Mapping & Provenance

Consolidation date: 2026-07-26. Every relevant artifact from the source folders below was
**copied** (never moved) into this repo. Originals are untouched.

## Where everything came from

| Source | What was taken | New location |
|---|---|---|
| `~/Desktop/momentum scanners` | Canonical OHLCV parquet + symbols (refreshed to 2026-07-24 via Dhan on 2026-07-26), scanner registry docs | `data/ohlcv/`, `scanners/registry/` |
| `~/Documents/Codex/2026-05-31/momentum-continuation-scanner-py-scans-for` | All 42 scanner/backtest/pipeline modules + configs + feed schemas + spec docs; curated final results | `scanners/engine/`, `scanners/registry/`, `results/prior_research/` |
| `~/Desktop/Fable Does Momentum` | FABLE-15 engine (bt.py, sw.py, numbered pipeline), orphan inputs (sectors_final, index_bench, overlay_prices, ssrsfam_*), results of record (nav curves, holdings, stack chart) | `strategies/fable15/` |
| `~/Desktop/previous 2 years momentum/nifty500-screener` | Full project minus node_modules/dist/caches: 9 setup templates, 14 indicator modules, PIT replay harness, tests, frontend src, DuckDB, reports, README post-mortem | `scanners/nifty500_screener/` |
| `~/columbia momentum` | code/ (49 modules, hardcoded absolute paths fixed to relative), docs/ (FINAL_REPORT, AUDIT…), results CSVs+plots, sandeep_swing_strats (source+out), sector RRG exports, root README/STORY | `strategies/columbia/`, `strategies/swing_methods/`, `strategies/sector_rotation/` (the last is a README-only pointer since 2026-08-02 — its five exports were duplicates of `strategies/fable15/` copies) |
| `~/columbia momentum/shaktimaan` | **SOURCE LOST** — only .pyc bytecode existed (never git-tracked). Copied .pyc + generated full disassembly + string dumps for future reconstruction | `archive/shaktimaan_LOST_SOURCE/` (moved to `archive/` 2026-08-02) |
| `~/columbia momentum/data` | dhan_all_nse (refreshed to 2026-07-24), dhan_nifty500 (refreshed to 2026-07-24), pit_nifty500_package, constituent snapshots, current lists. dhan_futures was copied too, then deleted 2026-07-27 (`DELETIONS.md`) | `data/equities_csv/`, `data/equities_nifty500_csv/`, `data/pit/`, `data/constituents/` |
| github.com/manan0308/momentum-live (cloned 2026-07-26) | Full repo minus .git: 8 strategy specs (promoted baseline: Conviction Rotation 7/3, strict observed-calendar 45.8% CAGR net), no-lookahead engines, live signal stack | `strategies/momentum_live/` |
| `~/Desktop/Hitpicks Strat` | src, tools, config, docs (V6 spec: 9-point bull score, 264-stock curated universe + sector ETFs, monthly rebalance + weekly stops), results, small reference data. SKIPPED regenerable caches: data/cache 276M, data/instruments 71M, data/universes 75M — rebuild via its tools/dhan_*_cache.py + build_adjusted_ohlcv.py | `strategies/hitpicks/` |
| Dhan API (fresh fetch 2026-07-26) | 8 major index daily histories 2013 → 2026-07-24 | `data/indices/` |

## What was deliberately NOT copied (regenerable or junk)

- All `__pycache__/`, `.DS_Store`, `.ruff_cache`, `.pytest_cache`, `*.tsbuildinfo`
- `nifty500-screener/frontend/node_modules` (159MB — `npm install`) and `dist/`
- Fable `features.parquet` (167MB) + `ohlcv_clean.parquet` (31MB) — regenerate: `cd strategies/fable15/engine && python3 01_clean.py && python3 03_features.py`
- Columbia pickle caches (`_panel_cache_*.pkl`, `_ohlcv_cache.pkl`, ~767MB), `results/signals/`, `results/tft_tune_sig_*.pkl` (~360MB) — regenerated on first run
- `sandeep_swing_strats/_cache/` (744MB) — rebuilt on first run
- shaktimaan panel/ADX caches (~148MB) — useless without source
- Codex fetch caches (~290MB of pickles) — superseded by `data/ohlcv/daily_ohlcv.parquet`
- Codex dated scan outputs (~300MB of `eod_*`, `batch2_*`, `intraday_*` CSVs) — historical scan snapshots, kept only curated summaries in `results/prior_research/`
- `columbia momentum/code/.dhan_token` — SECRET, deliberately excluded. Dhan tokens are 1-day JWTs; paste a fresh one when fetching.

## Known issues carried forward

1. **shaktimaan**: source only recoverable from `archive/shaktimaan_LOST_SOURCE/disassembly/*.dis.txt` (moved to `archive/` 2026-08-02). Its research conclusions (stage+tag backtest rounds 1-3) survive in memory notes and prior chat history.
2. **Fable 04_*.py missing**: `sectors_final.parquet` has no producer script anywhere; treat the copied parquet as a frozen input. The FABLE-15 spec is duplicated in 4 files (06_oos.py, 07_scan.py, 10_stack.py, 11_stack_scan.py as `LOCKED`/`SPEC`/`FABLE15`) — keep in sync manually.
3. ~~dhan_futures roll-adjustment caveat~~ — **no longer applies here.** All futures data and F&O code were deleted from this repo on 2026-07-27; see [`DELETIONS.md`](DELETIONS.md). The caveat still applies to the original `~/columbia momentum/data/dhan_futures` if you go back to it.
4. **nifty500_screener DuckDB**: 6 indicator columns are NULL for all historical bars (written only on latest bar); its README documents this and other open bugs.
5. ~~scanner_feeds header-only stubs~~ — **resolved by deletion 2026-07-27.** The stub feed directory and the 15 scanner rows that read it were removed; every scanner in this repo now runs on OHLCV alone. See [`DELETIONS.md`](DELETIONS.md) §3. Their specifications survive in `scanners/registry/STRATEGY_REGISTRY.md` if a real point-in-time feed is ever wired.
6. Delisted/suspended tickers (JBCHEPHARM, ATLANTAELE, BLISSGVS, RELINFRA + ~18 dead names in equities_csv) intentionally freeze at their last trading date.
