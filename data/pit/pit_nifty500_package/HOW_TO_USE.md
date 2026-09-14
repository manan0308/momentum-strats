# How To Use This Backtest Data Folder

This folder is designed so you can hand off only this dataset package to someone else.

## If Someone Just Wants The Data

Give them this folder:

- [backtest data](.)

They do not need the rest of the repo to inspect the PIT universe tables, benchmark CSVs, or cached Dhan histories.

The Columbia strategy code that once shipped alongside this package has been deleted; only
its write-up survives, and the code itself is recoverable from git history:

- [`results/prior_research/columbia/`](../../../results/prior_research/columbia/) — documentation only, no runnable code

## Folder Contents

### `benchmarks/`
Use this for benchmark/index series.

Important files:

- `NIFTY500_TRI.csv`
- `NIFTY500_PRICE.csv`
- `NIFTY500_MOM50_TRI.csv`
- `NIFTY500_MOM50_PRICE.csv`
- Sector benchmark CSVs such as `SECTOR_IT.csv` and `SECTOR_BANKS.csv`

### `prices/dhan/`
Use this for per-symbol daily price histories in the backtest-ready cache format.

Important notes:

- One CSV per symbol.
- The folder name is legacy for code compatibility, but the files are now a merged cache from Dhan plus official NSE security archives.
- Coverage is now strong across both live and many dead historical NSE names.
- The remaining gaps are mostly suspensions, merger exit dates, prelisting windows, and synthetic demerger placeholders.

### `universe/reference/`
Use this for PIT universe logic and audit tables.

Most important files:

- `nifty500_daily_membership.csv`
- `nifty500_membership_intervals.csv`
- `dhan_coverage_gaps.csv`
- `pit_symbol_reference.csv`
- `dhan_scrip_master_detailed.csv`
- `nifty500_current.csv`
- `sector_map.csv`
- `size_proxy.csv`

### `metadata/`
Use this for quick health checks before trusting the dataset. This folder is optional for runtime.

Most important files:

- `pit_universe_buildout_report.md`
- `pit_universe_buildout_summary.json`
- `parser_bug_audit_summary.json`
- `price_gap_fill_report.csv`
- `price_gap_fill_summary.json`
- `tradingview_gap_fill_report.csv`
- `tradingview_gap_fill_summary.json`

## Minimal Files Needed For Backtests

If someone does not need the raw audit trail, the minimum useful set is:

- `benchmarks/`
- `prices/dhan/`
- `universe/reference/nifty500_daily_membership.csv`
- `universe/reference/nifty500_membership_intervals.csv`
- `universe/reference/dhan_scrip_master_detailed.csv`
- `universe/reference/nifty500_current.csv`
- `universe/reference/pit_symbol_reference.csv`
- `universe/reference/sector_map.csv`
- `universe/reference/size_proxy.csv`

Everything else in this folder is either documentation or audit support.

## If Someone Wants To Use This With The Current Codebase

The Columbia code package that used to carry compatibility links back to this folder is no
longer in the tree — see [`results/prior_research/columbia/CODE_CONTRACT.md`](../../../results/prior_research/columbia/CODE_CONTRACT.md)
for the paths it expected, and recover the code from git history if you need to run it.

## What To Check Before Trusting A Backtest

1. Open `metadata/pit_universe_buildout_summary.json`.
2. Open `universe/reference/dhan_coverage_gaps.csv`.
3. Confirm that `missing_security_id` is no longer part of the active coverage problem set.
4. Inspect the small residual `partial_history` bucket. Most of it is terminal corporate-action or suspension behavior, not broad missing history.
5. Check whether your strategy requires exact daily free-float data or whether the carried-forward approximation is acceptable.

## Practical Limits

- This package is strong enough for research-grade NSE momentum backtests and materially better than the earlier Dhan-only cache.
- It is not perfect for institutional-grade production replication.
- The biggest remaining weakness is point-in-time float completeness and a small set of genuine no-trade terminal dates, not PIT membership logic.
