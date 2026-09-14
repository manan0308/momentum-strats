# PIT Nifty-500 Universe Validation — Independent Check vs Raw NSE Bhavcopies

Date: 2026-07-27. Validator: independent agent + lead review. Raw evidence in
`results/` (13 check CSVs), scripts in `scripts/`.

## What the package itself claims

`data/pit/pit_nifty500_package` ships `nifty500_membership_intervals.csv`
(1,307 intervals, 1,075 unique symbols, 2014-01-31 →), prices for all historical
members validated through 2026-04-24, and its own README/MANIFEST describing
construction from NSE archives. This exercise re-checked it against primary
sources: 26 daily bhavcopies (14 archive-era, 7 freshly downloaded, 5 local) and
10 independent constituent snapshots.

## Results

### 1. Membership — VALIDATED

- **Trading existence (check1):** on 26 sampled dates 2014→2026, 100% of claimed
  members appear in that day's raw bhavcopy on 23 dates; the other three dates are
  99.6-99.8% (1-2 names each — transition-day/series quirks). No systematic misses.
- **Snapshot cross-check (check2):** vs 10 independent NSE constituent snapshots,
  Jaccard overlap 99.2-100%; every sub-100% case is a review-boundary or
  beyond-package-coverage artifact, quantified in the detail CSV.
- **Member-count sanity (check3):** monthly grid 2014→2026, 147 points, max
  deviation from 500/501 is 0.6%; zero points beyond the 2% tolerance.
- **Famous delistings (check5):** HDFC merger, DHFL, RCOM, YESBANK, RELINFRA exit
  dates EXACT; JETAIRWAYS within days (same review cycle). Nothing anachronistic.

**Verdict for the universe file: VALIDATED.** Backtests gated on this membership
ledger are standing on solid ground.

### 2. Prices — VALIDATED WITH CAVEATS

- **Adjusted-vs-raw reconciliation (check6):** package prices are back-adjusted;
  bhavcopies are not. Exact agreement rises monotonically from ~66% (2014) to
  **100% (2026-04-23)** — precisely the signature of consistent back-adjustment
  (old prices differ exactly where later corporate actions occurred). Median
  relative error 0 bps on every sampled date.
- **Price coverage (check4):** full sweep of all 1,307 membership windows: median
  in-window price coverage 94.8%; only a handful below 80%, explained by real
  trading suspensions (e.g. DHFL 58.7% during its insolvency halt).
- **⚠ Suspected unadjusted corporate actions (checks 10-13):** a spike scan of all
  member price files found 37 one-day drops >45% inside membership windows, of
  which **25 match clean split/bonus ratios (2:1, 3:1, 5:2…) and are likely
  missed adjustments** — e.g. ABFRL 2025 demerger, ASHOKLEY 2025 bonus,
  TATAMOTORS 2025 demerger, AXISBANK, BRITANNIA, BAJAJFINSV, MINDTREE, GRUH.
  Check9 classifies 49 of 67 large return mismatches as "adjusted series is the
  wild one". These create fake crash days in affected names.

## Impact on our backtest results

- Membership-driven conclusions (universe honesty, survivorship measurements):
  **unaffected** — the ledger is clean.
- Price-driven results: the 25 suspect names/dates inject fake -50%-style days.
  The engine's **glitch filter** (drops symbols with >50% 1-day moves) already
  excludes most of them in engine runs — but note the walk-forward scripts
  (wf_ram15 etc.) ran with `glitch_filter: false`, so their stitched OOS numbers
  carry this noise. Direction of bias: mostly *pessimistic* for momentum books
  (fake crashes trigger fake exits), not flattering.

## Recommendations

1. Re-fetch full adjusted histories from Dhan for the 25 flagged symbols (same
   CA-repair procedure used on 2026-07-26 for JLHL/POCL/TRIVENI) or patch the
   specific dates with the implied factors in `check12/13` CSVs.
2. Re-run the walk-forwards with the glitch filter ON (or after the repair) —
   expect slightly better, not worse, numbers.
3. The package's frozen-snapshot policy stays right: fix via a NEW versioned
   price layer, don't mutate the validated snapshot.

## Overall verdict

**VALIDATED WITH CAVEATS** — the point-in-time membership universe is confirmed
correct against primary sources (the thing that matters most for bias-free
backtesting); the price layer is consistently adjusted except for ~25 identified
missed corporate actions, list and repair path provided.
