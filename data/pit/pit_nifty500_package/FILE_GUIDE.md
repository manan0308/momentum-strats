# Backtest Data File Guide

## Root Files

- [README.md](README.md)
  Dataset overview and current quality snapshot.
- [HOW_TO_USE.md](HOW_TO_USE.md)
  Handoff and usage instructions.
- [MANIFEST.csv](MANIFEST.csv)
  Machine-readable file inventory.

## `benchmarks/`

Essential benchmark series used by the packaged strategy runner.

- `NIFTY500_PRICE.csv`
- `NIFTY500_TRI.csv`
- `NIFTY500_MOM50_PRICE.csv`
- `NIFTY500_MOM50_TRI.csv`
- `SECTOR_*.csv`

## `prices/dhan/`

Essential runtime price cache.

- One normalized OHLCV CSV per symbol.
- Despite the folder name, this cache now includes Dhan plus official NSE security-archive backfills.

## `universe/reference/`

### Absolutely essential runtime files

- [dhan_scrip_master_detailed.csv](universe/reference/dhan_scrip_master_detailed.csv)
  Current Dhan master used for metadata joins and runtime symbol resolution.
- [nifty500_current.csv](universe/reference/nifty500_current.csv)
  Current Nifty 500 reference file used by the runtime loader.
- [nifty500_daily_membership.csv](universe/reference/nifty500_daily_membership.csv)
  Daily PIT membership and float table.
- [nifty500_membership_intervals.csv](universe/reference/nifty500_membership_intervals.csv)
  Compact PIT interval table.
- [pit_symbol_reference.csv](universe/reference/pit_symbol_reference.csv)
  Symbol/ISIN/security-id reference backbone.
- [sector_map.csv](universe/reference/sector_map.csv)
  Cached sector map used by the runner.
- [size_proxy.csv](universe/reference/size_proxy.csv)
  Cached size proxy used by the runner.

### Useful but not strictly required

- [dhan_coverage_gaps.csv](universe/reference/dhan_coverage_gaps.csv)
  Coverage audit showing the small remaining edge-case gaps.

## `metadata/`

Small health and audit summaries retained for transparency.

- [pit_universe_buildout_report.md](metadata/pit_universe_buildout_report.md)
- [pit_universe_buildout_summary.json](metadata/pit_universe_buildout_summary.json)
- [parser_bug_audit_summary.json](metadata/parser_bug_audit_summary.json)
- [price_gap_fill_report.csv](metadata/price_gap_fill_report.csv)
- [price_gap_fill_summary.json](metadata/price_gap_fill_summary.json)
- [tradingview_gap_fill_report.csv](metadata/tradingview_gap_fill_report.csv)
- [tradingview_gap_fill_summary.json](metadata/tradingview_gap_fill_summary.json)
