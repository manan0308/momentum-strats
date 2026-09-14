# data/db/ — The Canonical Databases

Every parquet a backtest should read lives in this folder. Built 2026-07-27/28,
all-market layer extended back to 1994-11-03 on 2026-08-01.  The canonical
research path is `all_market_adjusted.parquet` plus a causally valid all-market
universe.  It is loaded through `backtest/all_market_data.py`, which stitches
ticker renames by stable entity identity, normalizes only clean 2:1/5:1/10:1
style denomination seams between independently adjusted ticker segments, and
preserves close-only legacy rows. Price scaling is computed on the complete
lineage before the requested date slice, so historical output is window-stable.
The Nifty-500 package is a narrower compatibility source for studies whose
question specifically requires official historical index membership.
Full build/validation reports: `results/record/provenance/all_market_pit/REPORT.md` (the 2016-2026 build),
`results/record/provenance/all_market_pit/EXTENSION_REPORT.md` (the 1994-2015 back-extension),
`results/record/provenance/amfi_mcap/REPORT.md`, `results/record/provenance/pit_validation/REPORT.md`.

## The files

| File | What it is | Size |
|---|---|---|
| `all_market_pit.parquet` | **Survivorship-free all-market daily prices**: 11,054,059 rows, 6,114 symbols (5,425 ISIN securities), every recovered NSE trading session 1994-11-03 → 2026-08-07 (7,857 sessions) — including 1,636 symbols that traded 1995-2010 and exist in no current dataset. Columns: symbol, isin, series, date, OHLC, volume, turnover, trades, deliv_qty/pct, turnover_rank (causal 63d), ca_flag, is_etf, is_rights. `vwap`/`deliv_qty`/`deliv_per` are null before 2016 and `trades` before 2011 — the legacy bhavcopy did not carry them | 305MB |
| `all_market_adjusted.parquet` | The same rows **back-adjusted** for 2,356 curated share-count actions: OHLC divided by the cumulative factor still ahead of each bar, volume/deliv_qty multiplied by it, turnover untouched (price x quantity is invariant). **This is the file to backtest on.** It composes 2,043 round-1 repairs inferred from >40% moves, a 216-row official/manual layer (142 additions, 61 re-factors or confirmations, 13 withdrawals), and 184 NSE-confirmed sub-40% actions. Rebuilt by `../94-26 backtest data/pipeline/run_round3.py --live`; running either lower-level adjustment builder alone produces an incomplete panel | 331MB |
| `all_market_universes.parquet` | Month-end **liquidity bands** from the above: top500 / 501_750 (microcap band) / 751_1000, 381 month-ends 1994-11 → 2026-07. `band_full` records local month-end cardinality; `band_usable` additionally requires the stable boundary in `db/_band_valid_from.json` (top500 1995-05-31, 501_750 2004-07-30, 751_1000 2007-01-31). Raw readers should filter `band_usable`; the canonical loader asserts it against the manifest | 4.1MB |
| `all_market_universes_mcap.parquet` | Completed-month-end **official SEBI size bands** (large / mid / small / micro250 / micro_deep) joined via AMFI, 219,089 rows, 4,091 symbols, 102 months 2018-02-28 → 2026-07-31. Uses the canonical completed-session calendar, so a partial terminal month is never relabelled as month-end | small |
| `mcap_classification.parquet` | The raw AMFI semi-annual lists: 91,681 rows, 18 periods 2017H2 → 2026H1, rank + band + avg mcap per company, with effective_from/to adoption dates | small |
| `nifty500_pit.parquet` + `nifty500_membership.parquet` | Legacy raw compatibility export for the validated PIT Nifty-500 package. Runtime CSV loading resolves membership aliases through `pit_symbol_reference.download_symbol` and applies the canonical CA patch layer automatically. `build_db.py` also emits that corrected compatibility view as `nifty500_pit_patched.parquet`; do not use the raw parquet for a new return backtest | 48MB |
| `nifty500_sector_intervals.parquet` | 54,072 official monthly Nifty500 industry rows, activated only on the first market session after archive publication. Exact causal coverage is 2013-04-30 through 2022-04-29; consumers reject later dates rather than carry the last label | small |
| `sector_classification_intervals.parquet` + `sector_classification_manifest.json` | Runtime hybrid sector asset: exact official PIT rows take precedence over explicitly noncausal observed-edge extensions, then the static/unsynchronised Desktop fallback. The 76,529-row 2026-08-12 build contains 54,072 exact causal rows, 19,298 official-observed future/stale fallback rows and 3,159 Desktop fallback rows. Both files are published in the same immutable generation as prices, entities, the CA risk ledger and `nifty500_sector_intervals.parquet`; the generation contract rejects a partial pair or mismatched input hashes | small |
| `all_stocks.parquet` | All 2,876 currently-listed NSE names, 2002 → 2026-07-24, adjusted (pit-package series preferred, spliced + boundary-rescaled) | 107MB |
| `indices.parquet` | 33 canonical long-format benchmark/asset series: official broad-market and sector price indices, Nifty 500/Momentum 50 TRI, and gold/silver/gilt ETFs. Official index series are current through 2026-08-07; each ETF remains unavailable before its real first trade | varies |
| `index_asset_coverage.csv` / `index_asset_manifest.json` | Machine-readable per-series first/last date, row count, close-only depth, internal/tail session gaps, source lineage and equity-calendar usability. Rebuilt by `tools/validate_index_assets.py` | tiny |
| `all_market_entities.csv` | ISIN ↔ symbol lineage map (635 multi-symbol entity lineages, incl. multi-step chains), plus an `issuer` column — the ISIN's first 9 chars, which survive a face-value change that the full ISIN does not (TISCO `INE081A01020` and TATASTEEL `INE081A01012` are one company). 5,425 ISINs map to 5,359 entity IDs and 4,746 issuers; 326 issuers span >1 ISIN. Group on `entity_id` for the maintained lineage, `issuer` for the company, and `isin` for the security | 533K |
| `all_market_ca_candidates.csv` / `all_market_large_moves.csv` | Suspected corporate actions, 2016+ (709 curated / 881 full recall) | tiny |
| `all_market_ca_candidates_pre2016.csv` / `all_market_large_moves_pre2016.csv` | Same for 1994-2015 (1,334 curated / 5,466 full recall). The repair is much thinner in the old era — 85% of >40% one-day moves in the 1990s and 74% in the 2000s match no clean split ratio, against 14-20% after 2010 — so exclude days around `ca_flag` when backtesting pre-2010 | 132K |
| `all_market_ca_fixes_official.csv` | **Official/session/manual correction layer**: 216 rows — 142 additions, 61 re-factors or same-factor confirmations, and 13 removals. This includes 59 of the 60 official large-move actions that round 1 had silently excluded as `unrepaired_move_of_other_size`; each passed the same ±25% tape-factor confirmation. The name-by-name closeout also confirmed 16 formerly unverified actions, corrected SUNTV's combined factor to 4, and withdrew false repairs | tiny |
| `all_market_ca_fixes_refused.csv` | The 3 explicitly unresolved official actions: LAKSHVILAS 2006 and AHLEAST 2022 disagree with the official factor by 29.9%/32.9%; JINDALSTEL 2008's tape implies 6.826 against the official 5:1 split (36.5% disagreement). They remain unadjusted rather than being forced through. SUNTV is no longer refused: its BSE annual report proves a Rs10->Rs5 subdivision plus 1:1 bonus, combined factor 4 | tiny |
| `all_market_ca_unverified.csv` | Empty after the August 2026 name-by-name closeout. The former 24 rows resolved into 16 confirmed share-count actions (kept) and eight false repairs (withdrawn); regeneration will repopulate this only if a future unexplained row is not covered by either decision ledger | tiny |
| `all_market_ca_sub40_official.csv` | Current audit universe of 227 official bonus/split actions below the original >40% detector floor | tiny |
| `all_market_ca_fixes_sub40.csv` | Round-3 layer: 184 source-confirmed actions applied to the canonical adjusted panel. The current 227-row audit universe leaves 43 unapplied; each requires separate corroboration rather than a blind factor. The added row is HARDWYN 2026-07-28, whose factor-1.4 official bonus is confirmed by a -26.3% tape move versus -28.6% theoretical | tiny |

Support files: `_isin_stats.json`, `_redated_files.txt` (the 84 holiday-bug files),
`_stage_raw.parquet` (build staging — safe to delete).

**Cumulative universes.** `all_market_universes.parquet`'s bands are *disjoint*
(501_750 excludes the top 500). The active engine unions them into `top500`,
`top750`, and `top1000`. Matching cumulative snapshots are under
`../94-26 backtest data/top{500,750,1000}_94_26/`. The retained top1500 folder
is archival and unsupported. Prices are not duplicated there — memberships
join back to `all_market_adjusted.parquet`.

## Which file do I use?

- **Default research backtest (1994+)** → `all_market_adjusted.parquet`, loaded
  by `backtest/all_market_data.py` and gated by a full all-market universe. The
  loader joins rename histories by `entity_id`, uses the real trailing
  63-session **median** turnover gate, validates and filters `band_usable`, and refuses dates
  before the universe's validity manifest. Coverage begins at 1994-11-03, but
  each supported top-N universe starts later when that many eligible securities
  continuously exist (top500 1995-05-31; top750 2004-07-30; top1000 2007-01-31).
- **Official-index compatibility backtest (2013-04-30+)** → the PIT Nifty-500 package
  gated by `nifty500_membership.parquet`. Use `backtest/data_api.py`'s PIT CSV
  loader or `nifty500_pit_patched.parquet`: both resolve historical membership
  aliases and include the verified CA patch layer. The unpatched
  `nifty500_pit.parquet` remains only for legacy/audit compatibility.
- **Backtest microcaps / beyond the 500 (1995+)** → `all_market_adjusted.parquet`
  gated by one of the two universe files. The repair is already applied; of the
  878 credible >40% suspect days in the 2016+ era, 755 are gone after round 2 and
  the 123 that remain are the ones no clean split ratio fits (genuine crashes,
  composite events, odd ratios). The 184 tape-confirmed sub-40% actions are also
  repaired; the current audit has 43 source rows unapplied because the evidence does
  not support a safe one-factor correction. `backtest/all_market_data.py` puts this file plus the bands behind
  the same loader interface the walk-forward studies use.
- **Audit what actually printed** → `all_market_pit.parquet`. Prices UNADJUSTED,
  by design: this is the exchange's own record and the input the adjusted file is
  derived from. Use it when the question is "what did the tape say", not "what
  would a holder have earned".
- **Live scanning today's market** → `all_stocks.parquet` (adjusted, current names).
- **Benchmarks / metals sleeves** → `indices.parquet`. Check
  `index_asset_coverage.csv` before choosing a start date. Nifty 50 begins
  1990-07-03, Nifty 500 price/TRI 1995-01-01, and the newer cap-tier indices
  2004/2005. GOLDBEES begins 2007-03-19, gilt ETFs in 2019/2021, and SILVERBEES
  in 2022; no asset is backfilled before inception. `_FULL`/early official
  backcast rows may be close-only and are suitable for close-to-close returns,
  not intraday execution.

## Recipes

```python
import pandas as pd
DB = "data/db"

# 1. Honest microcap universe at a date (liquidity definition)
u = pd.read_parquet(f"{DB}/all_market_universes.parquet")
micro = u[(u.date == "2020-03-31") & (u.band == "501_750")
          & u.band_usable].symbol.tolist()

# 2. Same, official SEBI definition
m = pd.read_parquet(f"{DB}/all_market_universes_mcap.parquet")
micro_sebi = m[(m.date == "2020-03-31") & (m.band == "micro250")].symbol.tolist()

# 3. What size band was TRENT in, March 2024?
c = pd.read_parquet(f"{DB}/mcap_classification.parquet")
asof = pd.Timestamp("2024-03-31")
c[(c.effective_from <= asof) & (asof <= c.effective_to) & (c.symbol_nse == "TRENT")]
# -> 2023H2, rank 80, large

# 4. Survivorship-safe returns for a dead company
d = pd.read_parquet(f"{DB}/all_market_pit.parquet")
dhfl = d[d.symbol == "DHFL"].set_index("date")["close"]  # 679 -> 16.70, all there

# 5. Was the Nifty-500 member on a date? (PIT gate)
mem = pd.read_parquet(f"{DB}/nifty500_membership.parquet")
mem["exit_date"] = pd.to_datetime(mem.exit_date).fillna(pd.Timestamp("2099-01-01"))
def in_n500(sym, date):
    r = mem[mem.symbol == sym]
    return bool(((pd.to_datetime(r.entry_date) <= date) & (date < r.exit_date)).any())
```

## Methodology (why these are bias-free)

1. **Primary sources only.** `all_market_pit` is parsed from 7,921 raw NSE daily
   bhavcopies — the exchange's own end-of-day record. Whoever traded that day is in
   the file; nobody is removed retroactively. That closes the survivorship hole, and
   the old era is where it gapes: **57.7% of the symbols that traded 1995-2010
   (1,636 of 2,836) never appear in the 2016+ data at all**, against 613 vanished
   symbols measured on 2016-2019 alone. Verified against a freshly re-downloaded NSE
   archive (12/12 exact closes) and, for 2003-2015, day-by-day against the
   independently built `../equities_csv` (99.97% raw / 100.00% adjusted return
   agreement over 91,909 symbol-days).
2. **Identity = entity/ISIN lineage, not symbol.** Renames
   (CADILAHC→ZYDUSLIFE etc.) stitch through `all_market_entities.csv`; 635
   lineages are mapped. The loader keeps the membership ticker as the external
   key but obtains its entire price history from the stable entity. Three
   caveats, all in
   `results/record/provenance/all_market_pit/EXTENSION_REPORT.md` §9: NSE stopped shipping ISINs in
   2019-vintage files (283 post-2019 listings carry synthetic `SYM:` keys), the
   1990s files never carried one (1,136 pre-2016 symbols likewise), and a full ISIN
   identifies a *security* not a company — it changes on a face-value change, so
   TISCO and TATASTEEL are two ISINs and one `issuer`.
3. **Causality everywhere.** turnover_rank uses a trailing 63d window only;
   universe bands are computed from information available at that month-end;
   AMFI lists apply from their SEBI adoption date (Feb-1/Aug-1 following the
   measurement half-year) — the list was always public before any month it
   classifies.
4. **Funds excluded structurally**: ISIN prefix INE = company, INF = fund unit
   (name heuristics failed: 78 leaked funds, 1 wrongly-blocked real company).
5. **Corporate actions flagged, never silently edited.** Unadjusted prices are
   the truth of what printed; `ca_flag` marks >40% moves matching clean split/
   bonus ratios (validated 60/60 against adjusted series). Smaller CAs (1:2
   bonus, dividends) are invisible — repair before price-level work.
6. **Known traps handled**: NSE serves the previous session's file for holiday
   dates (84 affected files re-keyed by in-file date — reading `../bhavcopies/`
   by filename is WRONG, always use DATE1); two corrupt files repaired from
   legacy archives.
7. **Independent verification.** The Nifty-500 membership ledger was validated
   against 26 raw bhavcopies + 10 archived constituent lists (100%/99.6%+ match);
   the AMFI layer agrees with AMFI's own published band on 91,681/91,681 rows;
   the all-market rebuild was reproduced end-to-end by a second agent.

## The round-2 official-seeded CA layer

`qc/qc_crosscheck.py` cross-checked the round-1 repairs against NSE's own
corporate-action feed and found the inference running the wrong way round: round 1
reads the factor **out of the price move** and snaps it to a grid of 17 clean
ratios, so it fails exactly when the ex-date close is bid away from the theoretical
price, and it cannot represent an off-grid ratio (bonus 3:4, 4:5, 5:2) at all.
Round 2 reverses that — the factor comes from the exchange's published ratio, and
the panel's own move is used only to **confirm** it.

Applied by `apply_official_ca_fixes.py` (deterministic, idempotent, single
entrypoint; `--stage plan` re-derives the fix list, `--stage apply` rebuilds the
parquet). It composes over the round-1 lists rather than replacing them:

The table below is the historical round-2 measurement. The live round-3 panel is
the 2,356-action composition reported in the file table above. It also includes a
later closeout of the 60 official actions formerly labelled
`unrepaired_move_of_other_size`: 59 passed the official-factor/tape confirmation
and one (JINDALSTEL 2008) was explicitly refused.

| | round 1 | round 2 |
|---|---:|---:|
| curated actions | 2,041 | 2,120 |
| recall on >40% official actions | 82.1% | **92.9%** |
| repairs at a factor the exchange disputes | 47 | **3** |
| exact-match precision, 2007+ | 77.0% | **81.9%** |
| credible >45% one-day moves surviving in the adjusted panel | 2,256 | **2,186** |

**The 92.9% figure is historical, not the live planner's ceiling.** The old status
filter wrongly treated all 60 `unrepaired_move_of_other_size` rows as if their
official ratios were unusable. The source rows show ordinary bonuses/splits as well
as composites. The planner now audits them individually: 59 agree with the tape
inside the stated tolerance and are repaired; JINDALSTEL does not and is refused.

Guardrails, because a feed-seeded pass can do damage a move-seeded one cannot:

- A fix is written only when the panel's own ex-date move confirms the official
  factor to within **±25%**. Three unresolved actions remain in
  `all_market_ca_fixes_refused.csv` instead of into the data.
- One repair was **removed**: JETAIRWAYS 2019-06-20 carried factor 0.5, i.e. the
  pipeline read a +89.9% insolvency-news rebound as a 2:1 consolidation and doubled
  every earlier price. Removing it restores that +89.9% day to the adjusted series
  — the one new >45% residual move in the table above, and the correct outcome.
- The name-by-name closeout withdrew eight additional false repairs and confirmed
  the other 16 formerly-unverified rows. SUNTV's company filing proved that its
  apparent factor-4 gap combined a factor-2 subdivision and factor-2 bonus.
- Round 2 did not lower the >40% detector floor. Round 3 subsequently applied the
  separately validated 184-row sub-40 layer; it did not blindly accept the full feed.

One caveat worth internalising before reading a single-name chart: seeding from the
published ratio makes the *share count* right, which sometimes leaves a large but
**genuine** ex-date return where round 1 had smoothed it away. EXIDEIND's 2006-09-08
Rs 10 → Re 1 split is the clearest case — the tape fell 88.3% where a 10:1 split
implies 90%, so the correct factor of 10 leaves a real +17.3% day, while round 1's
inferred factor of 8 flattened it to −6% and corresponds to no legal face value.

## Refresh procedure

The all-market chain lives in `../94-26 backtest data/pipeline/` (moved there
2026-08-01, together with the raw bhavcopies it reads). Its outputs still land
here in `db/` — that did not move, because every consumer in `backtest/` resolves
its panels from `data/db/`. Run from the repo root; the folder name has a space in
it, so quote the paths.

```bash
P="data/94-26 backtest data/pipeline"
mkdir -p "data/94-26 backtest data/bhavcopies_raw"
tar --strip-components=1 -xf data/bhavcopies_1994_2026.tar.zst \
  -C "data/94-26 backtest data/bhavcopies_raw"       # restores 1994-2015
python3 "$P/fetch_bhavcopies.py" --start 2016-01-01 --end <today>  # resumable
python3 "$P/build_all_market.py"                    # full rebuild + report
python3 "$P/build_all_market_adjusted.py"           # back-adjusted view + report
# build_all_market reads every restored 1994+ bhavcopy. It refuses to replace a
# longer canonical panel if the raw set is incomplete; do not bypass that guard.
# Refresh commands now share data/db/.refresh.lock and publish files atomically.
# A concurrent copy refuses to start instead of corrupting db/.
python3 "$P/apply_official_ca_fixes.py"             # round-2 official-seeded CA layer
# ^ MUST follow any rebuild of all_market_adjusted.parquet. The adjust stages above
#   emit the round-1 panel only; this re-derives the fix list from NSE's feed.
python3 "$P/run_round3.py" --live
# ^ Canonical publication step: recovered sessions, official corrections, the
#   sub-40 layer, adjusted-panel rebuild, universe rebuild, validation, then one
#   atomic generation-pointer swap. Failed validation leaves readers on the old set.
python3 "$P/build_universes_94_26.py"               # top500/750/1000 membership
python3 data/tools/fetch_amfi_mcap.py all           # new AMFI period + universes
python3 data/tools/build_db.py                      # nifty500/all_stocks/indices layer
python3 run_tests.py -k build_all_market            # 34 checks must pass
```

Backtests do not follow the mutable compatibility filenames once
`current_generation.json` exists. They bind that pointer once per process and
verify every inventoried SHA-256, so prices, universes, entities and validity
metadata always come from the same immutable directory under `generations/`.
For a refresh outside `run_round3.py`, publish only after its complete QC chain:

```bash
python3 data/tools/publish_data_generation.py
python3 data/tools/publish_data_generation.py --verify-only
```

## Honest limitations

- `all_market_pit` prices are unadjusted by design. `all_market_adjusted` now repairs
  184 official actions hidden by the original >40% detector floor. The current
  remaining 43 are recorded non-applications, not silent misses: their tape does not support
  a safe one-factor correction, or the event is composite/unmeasurable. See
  `../94-26 backtest data/qc/SUB40_PREP_NOTES.md`.
- **Dividends are never adjusted, in either panel, and the residue is now measured.**
  Parsing every dividend NSE has published (25,123 events, 22,315 joinable to a prior
  close) gives **617 ex-dates where the dividend exceeds 5% of the share price, 112
  above 10%, 14 above 20% and 6 above 40%** — each one an uncompensated single-day
  drop that survives into `all_market_adjusted`. 36 of the >10% cases fall in
  2004-2026, where 92% are confirmed by a matching price fall; the other 76 are
  pre-2004 percentage-of-par dividends that cannot be verified, because the feed
  holds one face-value-change row before 2004 and 1990s quotes are too stale to
  corroborate. Six mega-dividends cross the >40% detector floor and therefore look
  exactly like a split: **two were in fact mis-repaired and are now withdrawn**
  (SWELECTES 2012-07-17, Rs 123/share; STAR 2013-12-19, Rs 500/share), and three more (SETCO
  2026-06-02, WEIZMANIND 2020-03-16, KILITCH 2012-09-24) sit unrepaired as genuine
  40-45% one-day falls that a momentum or drawdown screen will read as crashes.
  Those two are the only dividend/split collisions found in the repair audit, so the
  detector is not systematically fooled. Unlike the bonus/split floor above, this
  gap cannot be closed by lowering a threshold — a share-count adjustment cannot
  remove cash. The only clean fix is a total-return series built from the dividend
  feed, which the DB does not carry. Full workings and per-event lists:
  `../94-26 backtest data/qc/QC_REPORT.md` §5 and `qc/out/dividend_events.csv`.
- Microcap liquidity regime shifted ~6x between 2016-20 (₹2cr/day median) and today
  (₹12-16cr) — validate strategies against era-appropriate liquidity. The 1990s are
  thinner again by orders of magnitude; a band being *full* means 500 names were
  quoted, not that 500 were tradable.
- The pre-2016 corporate-action repair is much thinner than the 2016+ one (85% of
  1990s and 74% of 2000s >40% one-day moves match no clean split ratio, against
  14-20% after 2010). That is not the same as "85% of actions were missed" — genuine
  crashes and sub-₹10 tick artefacts are in there too — but the residual big-move
  population is 5-10x denser before 2010, so exclude days around `ca_flag`.
- NSE's own archive holds genuinely short sessions in the old era (1997-06-02 has
  780 rows against ~1,250 the next day and omits SBIN and RELIANCE). See
  `_short_sessions_pre2016.csv`; skip them when rebalancing cross-sectionally.
- SME-platform names (series SM/ST) have no AMFI band — never assume one.
- AMFI's own files carry 70 duplicate rows + 4 malformed ISINs (reproduced
  faithfully; dedup recipe in `results/record/provenance/amfi_mcap/REPORT.md` §8).
- The frozen Nifty-500 package ends before the May 2026 ad-hoc amalgamation
  replacement. Runtime and `build_db.py` apply the provenance ledger at
  `../pit_patches/nifty500_membership_fixes.csv`. It records the corrected
  official effective dates for VEDL/SBICARD (2020-07-31),
  AARTIIND/GMRINFRA (2022-05-04), and GSPL/CIEINDIA (2026-05-12), with the NSE
  Indices press-release URL beside every operation. The frozen source CSV
  remains untouched for reproducibility.
