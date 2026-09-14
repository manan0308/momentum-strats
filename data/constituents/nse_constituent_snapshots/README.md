# NSE PIT Constituents Archive

Built on: 2026-07-03

This archive contains only files actually served by Wayback Machine raw `id_` URLs or by today's live Nifty Indices endpoint. No data was fabricated or interpolated.

## Coverage Summary

| Index | Valid files | Valid Wayback snapshots | Earliest date | Latest date | Largest gap (months) |
| --- | ---: | ---: | --- | --- | ---: |
| Total Market | 2 | 1 | 2025-05-04 | 2026-07-03 | 14.0 |
| Microcap 250 | 3 | 2 | 2021-06-12 | 2026-07-03 | 38.2 |
| Nifty 500 | 10 | 9 | 2018-10-04 | 2026-07-03 | 44.2 |
| Midcap 150 | 6 | 5 | 2019-02-01 | 2026-07-03 | 54.0 |
| Smallcap 250 | 4 | 3 | 2018-03-09 | 2026-07-03 | 65.1 |
| Nifty 100 | 10 | 9 | 2017-11-02 | 2026-07-03 | 50.6 |

## Notes

- `wayback_timestamp` is blank only for today's live current file.
- `DISCOVERY_LOG.csv` records all domain/year regex CDX probes.
- Invalid Wayback downloads were not retained as CSV files but are recorded in `MANIFEST.csv` with `valid=FALSE`.
- If an index has zero or sparse Wayback coverage, no substitute membership data was inserted.

---

## Update 2026-07-28 — deep crawl

See `DEEP_CRAWL_LOG.md` for the full account. Summary of what changed:

- **+1 verified snapshot**: `nifty500/snapshot_20200725.csv` (Wayback, www1.nseindia.com).
  Added to `MANIFEST.csv`. Wayback is now exhausted for all four indices.
- **+149 rolled snapshots** named `snapshot_YYYYMMDD_rolled.csv`. These are
  *reconstructions*, not archived files: membership rolled between verified
  anchors using NSE Indices press-release add/drop events, taken from whichever
  anchor is nearer in time. Per-file provenance and measured accuracy are in
  `ROLLED_MANIFEST.csv`. Segment accuracy is 96.7–100% everywhere except
  smallcap250 2019-02 → 2024-07 (88.8% forward / 94.8% backward), which is the
  one long gap with no verified snapshot in the middle — treat those 31 files
  as the weakest data in this archive.
- **Full index price history** to base date written to `../../indices/*_extended.csv`
  from the live niftyindices.com API. Existing Dhan files untouched; the two
  agree to within 4e-5 relative on 3353 overlapping days.

The original rule still holds for `snapshot_YYYYMMDD.csv` and `current_*.csv`:
those are only ever files actually served by Wayback or the live endpoint.
Anything reconstructed carries the `_rolled` suffix.
