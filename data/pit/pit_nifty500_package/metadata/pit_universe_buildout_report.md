# PIT Nifty 500 Buildout Report

## Headline
- Semi-annual review releases captured: 32
- Off-cycle change releases captured: 89
- Total add/remove action rows: 1477
- Unique stocks observed in monthly official Nifty 500 snapshots: 894
- Monthly official snapshot dates parsed: 99
- Official monthly float window: 2014-01-31 to 2022-03-31
- Membership interval rows generated: 1281

## Data Quality
- Press release parse failures: 0
- Effective-date validation anomalies: 0
- Month-end reconciliation anomalies: 0
- Unresolved ISIN ratio on change rows: 0.88%
- Dhan coverage intervals with issues: 21

## Daily Membership Build
- Daily membership rows written: 1514499
- Symbols with missing daily price rows: 9
- Symbols with missing metadata rows: 0

## TradingView Backfill Addendum
- A post-build TradingView repair pass replaced the corrupted `HEIDELBERG` local price cache.
- That single repair removed 523 missing `close_price` rows from the daily membership table.
- Remaining missing daily prices are now concentrated in prelisting windows, suspensions/no-trade pockets, and synthetic demerger placeholders.

## Coverage Status Counts
- `non_tradable_placeholder`: 9
- `ok`: 1250
- `partial_history`: 21
- `prelisting_interval`: 1

## Change Rows by Year
- 2014: adds=33, removes=33
- 2015: adds=41, removes=41
- 2016: adds=106, removes=105
- 2017: adds=63, removes=63
- 2018: adds=65, removes=65
- 2019: adds=65, removes=65
- 2020: adds=52, removes=52
- 2021: adds=50, removes=50
- 2022: adds=62, removes=62
- 2023: adds=44, removes=44
- 2024: adds=66, removes=65
- 2025: adds=59, removes=59
- 2026: adds=35, removes=32

## Reason Counts
- `delisting_or_suspension`: 4
- `demerger_or_spin_off`: 52
- `ipo_fast_track_or_listing_criteria`: 2
- `merger_or_amalgamation`: 13
- `monthly_review`: 3
- `replacement_other`: 15
- `semi_annual_review`: 32

## Known Limits
- Official historical monthly Nifty 500 constituent PDFs provide close price, index market cap, and weightage. Full market cap is not exposed there, so `full_market_cap` remains blank in the daily membership table.
- Daily `free_float_market_cap` is derived by carrying forward the latest official monthly free-float-share equivalent and multiplying by Dhan daily close. This is a strong point-in-time approximation, but not an official daily NSE constituent float file.
- The public monthly `Indices Market Capitalisation & Weightage` archive currently exposes full Nifty 500 constituent snapshots only through the latest date shown above. Dates after that rely on exact membership-event replay plus carried-forward float-share equivalents unless a newer official archive surface is discovered.
- Dhan coverage depends on whether a historical symbol still resolves to a live security id or a clean continuity rename. Merged/delisted symbols will show explicit gaps where Dhan cannot be resolved from the current master.

## April 2026 Repair Addendum
- Archived Wayback anchor validations are now exact on all four checked post-2022 checkpoints: `2022-05-04`, `2022-10-10`, `2023-04-03`, `2024-02-26`.
- The live current constituent snapshot also reconciles exactly on `2026-04-24` with `500/500` names and `0` false negatives / `0` false positives.
- The PIT namespace was canonicalized using NSE exchange-side `CH_SYMBOL` transitions, not just static alias guesses.
- The packaged runner now prefers `download_symbol.csv` over stale alias stubs, which prevents tiny shadow caches like `IDFCBANK.csv` from overriding the correct full-history file.
- Mixed-scale price corruption was materially reduced: only `12` cached files still show any `>|80%|` daily move, down to a small residual tail that is mostly isolated corporate-action events rather than broad alternating-series contamination.
- Files with `>=5` extreme `>|45%|` daily moves are down to `2`.
