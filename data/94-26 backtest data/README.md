# `94-26 backtest data/` — the 1994-2026 all-market pipeline

Everything needed to rebuild the survivorship-free Indian equity panel that the
long-history backtests run on: the raw exchange files, the scripts that parse
them, and the month-end universe definitions derived from the result.

**Its outputs are not in this folder.** Every parquet the pipeline produces is
written to `../db/`, because that is where the whole `backtest/` tree resolves
its panels from. Moving them here would break ~15 consumers to gain nothing —
the prices exist once, and the membership files below join back to them.

```
INPUTS                          PIPELINE                        OUTPUTS (in ../db/)
──────                          ────────                        ───────────────────

  NSE archives                                                  all_market_pit.parquet
  (archives.nseindia.com) ──►  pipeline/fetch_bhavcopies.py       11,054,059 rows, 6,114 symbols
                                       │                          1994-11-03 → 2026-08-07
                                       ▼                          UNADJUSTED — the tape
                               bhavcopies_raw/                            │
                               5,232 CSVs, 1994-2015                      │
                               + _holidays.txt + logs                     │
                                       │                                  │
             ┌─────────────────────────┴───────────┐                      │
             ▼                                     ▼                      │
   pipeline/build_all_market.py       pipeline/extend_all_market_1994.py   │
   (2016+ era: parse→enrich→          (pre-2016 era: parse→merge→          │
    universes→validate)                universes→adjust→validate)         │
             │                                     │                      │
             └─────────────────┬───────────────────┘                      │
                               │                                          ▼
                               ├──────────────────────────►  all_market_adjusted.parquet
                               │   pipeline/build_all_          2,356 curated CAs applied
                               │   market_adjusted.py           ** BACKTEST ON THIS ONE **
                               │                                          │
                               └──────────────────────────►  all_market_universes.parquet
                                                                disjoint bands: top500 /
                                                                501_750 / 751_1000
                                                                + _band_valid_from.json
                                                                          │
                                                                          │ (same panel,
   pipeline/build_universes_94_26.py  ◄───────────────────────────────────┘  same rules)
             │
             ▼
   top500_94_26/  top750_94_26/  top1000_94_26/
   membership.parquet each — CUMULATIVE ranks 1..N, month-end, + own README

   top1500_94_26/ is retained only as a recoverable historical archive. The
   builder, loader and CLI do not publish or accept top1500.

   Benchmark sources live once in ../indices/ and are merged into
   ../db/indices.parquet; this build folder carries no duplicate index copies.
   qc/               official NSE constituent lists — the independent cross-check
   pipeline/test_build_all_market.py   34 invariant checks; run via ../../run_tests.py
```

## Where each band becomes honest

A band is a *name* until the eligible cross-section is actually wide enough to
fill it. Before that, "the top 1,000" quietly means "every listed company",
which is a different universe and a different backtest.

| band | valid from | month-ends full | note |
|---|---|---:|---|
| `top500` | **1995-05-31** | 375 / 381 | usable for essentially the whole panel |
| `top750` | **2004-07-30** | 347 / 381 | first touched 750 in 1995, then the post-dot-com delisting wave pulled it back for years |
| `top1000` | **2007-01-31** | 272 / 381 | same story, longer |

Each membership row keeps `band_full` as the local cardinality fact and adds
`band_usable`, which is true only when the band is full and on/after its stable
boundary. Raw readers should filter `band_usable`; the canonical loader also
asserts it against the manifest. Machine-readable boundaries are in
`_band_valid_from_94_26.json`. `top500`/`top750`/`top1000`
agree exactly with `../db/_band_valid_from.json`'s `top500`/`501_750`/`751_1000`,
which is the same question asked of the same pool.

## Two traps that have already cost a rebuild

**1. Bhavcopies are keyed by their in-file `DATE1`, never by their filename.**
NSE's modern endpoint serves the *previous* session's file when you ask for a
holiday, so 84 downloads in `bhavcopies_raw/` carry a filename one date and
contents another. `build_all_market.py` re-keys on `DATE1` and records the
casualties in `../db/_redated_files.txt`. Any code that globs this folder and
parses the date out of the filename will silently duplicate one session and lose
another. (The 1994-2015 legacy endpoint 404s on holidays instead, so that era is
clean — the trap is a 2016+ one, and 2016+ files are not currently on disk.)

**2. Run `extend_all_market_1994.py` once, serially.** Two concurrent copies
corrupted `../db/` on 2026-08-01: both read `all_market_pit.parquet`, both
appended the pre-2016 era, and the loser's write landed on top of the winner's.
The script now refuses to start if the panel already begins before 2016 and keeps
`../db/_all_market_pit_2016plus_backup.parquet` as a pristine copy of the 2016+
rows — which matter more than the rest, because the bhavcopies that produced them
were deleted and the parquet is their only copy. Do not background two stages.

## What `bhavcopies_raw/` actually holds

The cold archive contains **5,232 CSVs covering 1994-11-03 → 2015-12-31, plus
`_holidays.txt` and five run logs.** The extracted staging folder currently has
only 11 sessions: the recovered 2009-08-12 file and 2026-07-27 → 2026-08-07.
Most 2016-2026 raw files were deleted after the original build
(`../../results/record/provenance/DELETIONS.md`), so `db/all_market_pit.parquet`
is their only local copy. That asymmetry is why pre-2016 work is a *merge* into
the existing parquet rather than a rebuild.

To get the modern era back:
`python3 "data/94-26 backtest data/pipeline/fetch_bhavcopies.py" --start 2016-01-01 --end YYYY-MM-DD`
(hours, and re-downloadable; the 1994-2015 legacy endpoints are the slow flaky
ones, which is why `../bhavcopies_1994_2026.tar.zst` is kept as cold insurance).
The folder is gitignored.

## Cross-checking the universes

`qc/` holds NSE's own published constituent lists (Nifty 100/500, Midcap 150,
Smallcap 250, Microcap 250, Total Market) — see its `SOURCES.md`. Those are the
**official** definition of an index membership; the `topN_94_26/` folders are a
**liquidity-ranked** one computed from the tape. They are not supposed to be
identical, and the disagreement is informative: NSE's committee applies free-float
market cap, impact cost and a listing-history minimum, none of which a 63-day
median-turnover rank knows about. Use `qc/` to sanity-check that the liquidity
rank is not producing something wild, not as ground truth for it.

For point-in-time *index* membership proper, use `../db/nifty500_membership.parquet`
and the frozen package in `../pit/` — those are validated ledgers, not a proxy.

## Refresh

Run from the repo root. The folder name has a space, so quote the paths.

```bash
P="data/94-26 backtest data/pipeline"
python3 "$P/fetch_bhavcopies.py" --start 2026-07-25 --end <today>
python3 "$P/build_all_market.py"                 # 2016+ era ONLY; resets start to 2016-01-01
python3 "$P/extend_all_market_1994.py" --stage all   # restores 1994-2015; SERIALLY
python3 "$P/build_all_market_adjusted.py"        # 2016+ CA list only — see ../db/README.md
python3 "$P/build_universes_94_26.py"            # top500/750/1000 membership + verify
python3 run_tests.py -k build_all_market         # 34 invariant checks
```

⚠ `build_all_market_adjusted.py` standalone reads only the 2016+ candidate list
and would silently drop every pre-2016 corporate-action repair. The adjusted
panel that ships is built by `extend_all_market_1994.py --stage adjust`, which
merges both eras' candidates. `../db/README.md` says this too; it is the easiest
way to quietly ruin the file.

## Full documentation

- `../db/README.md` — what each parquet is, recipes, honest limitations
- `../../results/record/provenance/all_market_pit/REPORT.md` — the 2016-2026 build and its validation
- `../../results/record/provenance/all_market_pit/EXTENSION_REPORT.md` — the 1994-2015 back-extension
- `../../results/record/provenance/DELETIONS.md` — what was deleted from `data/` and how to restore it
