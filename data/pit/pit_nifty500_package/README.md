# Backtest Data Package

This folder is the standalone NSE-only dataset package for the Nifty 500 momentum work.

Companion docs:

- [HOW_TO_USE.md](HOW_TO_USE.md)
- [FILE_GUIDE.md](FILE_GUIDE.md)

## What It Has

- Point-in-time Nifty 500 universe reference tables.
- Normalized per-symbol daily price history cache, primarily from Dhan and backfilled with official NSE security archives where Dhan was incomplete.
- Nifty 500 TRI, Nifty 500 Momentum 50, and sector benchmark CSVs.
- A small metadata folder with audit summaries.
- An official 108-month source manifest (`metadata/nifty500_monthly_sources.csv`)
  for the April 2013-March 2022 Nifty Indices weightage archives.

## Absolutely Essential Runtime Contents

If someone only wants the minimum needed to run the packaged strategies, the essential pieces are:

- `benchmarks/`
- `prices/dhan/`
- `universe/reference/dhan_scrip_master_detailed.csv`
- `universe/reference/nifty500_current.csv`
- `universe/reference/nifty500_daily_membership.csv`
- `universe/reference/nifty500_membership_intervals.csv`
- `universe/reference/pit_symbol_reference.csv`
- `universe/reference/sector_map.csv`
- `universe/reference/size_proxy.csv`

Useful but not strictly required for runtime:

- `universe/reference/dhan_coverage_gaps.csv`
- `metadata/`

## Current Data Quality Snapshot

From the latest PIT rebuild and multisource price-gap pass:

- `validation_anomalies`: `0`
- `monthly_reconciliation_anomalies`: `0`
- `unresolved_isin_ratio`: `0.88%`
- `coverage_status_counts.ok`: `1250`
- `coverage_status_counts.partial_history`: `21`
- `coverage_status_counts.prelisting_interval`: `1`
- `coverage_status_counts.non_tradable_placeholder`: `9`
- `daily close_price missing rows`: `386 / 1,514,499` (`0.03%`)
- `daily free_float_market_cap missing rows`: `51,236 / 1,514,499` (`3.38%`)
- `remaining real symbols with any missing close_price rows`: `9`

The latest cleanup also includes a TradingView backfill pass:

- `HEIDELBERG` had a corrupted local price cache with thousands of `NaN` rows.
- Replacing that file from TradingView removed `523` missing daily membership close rows.
- The remaining close-price gaps are now concentrated in suspensions, prelisting windows, and synthetic demerger placeholders rather than broad cache corruption.

## What It Does Not Have

- No BSE-only stocks. This package is NSE-only by design.
- No official daily constituent-level `full_market_cap` file from NSE.
- No official daily constituent-level free-float file from NSE for every date.
- No perfect last-trade coverage for every suspension, merger-exit date, or demerger placeholder.
- No data after `2026-04-24`.

## What It Can Do

- Support PIT-aware Nifty 500 backtests with materially reduced survivorship and price-coverage bias.
- Support survivorship-bias-reduced universe filtering from `2013-04-30` to `2026-04-24`.
- Support causal official industry classification from `2013-04-30` through
  `2022-04-29`; sector strategies fail closed after that date.
- Support benchmark comparisons against Nifty 500 TRI and Nifty500 Momentum 50.
- Let someone rebuild or audit the PIT ledger from cached source documents.

## What It Cannot Do

- Produce a perfect official daily NSE constituent float history.
- Guarantee perfect terminal-date prices for every suspended, merged, or delisted symbol.
- Replace exchange-licensed institutional data for production NAV/index replication.

## Key Subfolders

- `benchmarks/`
- `prices/dhan/`
- `universe/reference/`
- `metadata/`

Read [HOW_TO_USE.md](HOW_TO_USE.md) for the handoff guide.
