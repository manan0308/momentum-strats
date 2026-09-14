# Sector classification import

This directory deliberately keeps two truths separate:

- `desktop_stock_industry_snapshot.parquet` is a compact copy of the Desktop
  sector-rotation mapping. It contains the 2026 TheWrap industry snapshot and
  no API tokens, credentials, prices, market caps or RRG quadrants.
- `sector_classification_intervals.parquet` combines that snapshot with the
  official dated Nifty 500 industry intervals. Runtime resolution always uses
  the highest `precedence`: `official_pit` (100) wins; an observed official
  label may fill an uncovered archive edge/gap only as an explicitly noncausal
  future/stale fallback (30/20); the Desktop snapshot remains the final visibly
  labelled static/unsynchronised fallback (10/5/1).
- `manifest.json` hashes the original Desktop Parquet/CSV, the compact copy,
  the official interval source, the historical entity linkage and the final
  asset. It also records the inspected OG Claude files. OG Claude's Yahoo
  snapshot is superseded because it covers only 1,242 stocks and includes
  unknown classifications; it is not silently mixed into the chosen taxonomy.

The fallbacks make sector strategies runnable outside the exact 2013-04-30 to
2022-04-29 official window. They do **not** make those classifications causal:
the earliest official observation may be backfilled, a last observation can go
stale, the 2026 industry label can be applied to older dates, and historical
industry changes are not known. Every consumer must retain `quality_status` /
`is_causal` in its audit output and must not describe a fallback-assisted run
as a pure PIT sector backtest.

For an actually causal sector study, MTF-RS supports `--sector-mode
official-pit`. That mode is restricted to Nifty 500 and 2013-04-30 through
2022-04-29, uses no fallback rows, and intersects entry eligibility with exact
archive classification rows. The intersection is reported rather than hidden.

Rebuild from the Desktop source:

```bash
python3.12 data/tools/build_sector_classifications.py
```

Use `--stage-dir work/sector_history_candidate` to build a review bundle without
changing the canonical database or current immutable generation.
