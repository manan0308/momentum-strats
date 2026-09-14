# results/record/

The numbers of record, and the paperwork behind them. Everything else in `results/` is a
single study's report — one experiment, written up when it was run. This folder is the
opposite: it is what the repo *concluded*, plus the trail that says where the inputs came
from, what was checked, and what was thrown away. If a figure is quoted anywhere — in a
README, in a report, in the web app — the row that governs it is in here, and the reports
outside this folder defer to it. Created 2026-08-02, when the top-level `docs/` folder was
retired into it; `docs/` no longer exists.

Two layers. The top level is the numbers themselves and the two long-form documents that
narrate and map them. `provenance/` is the audit trail — sources, taxonomy, deletions,
data-validation reports and the one verification script.

| File | What it is | Reach for it when… |
|---|---|---|
| [`MASTER_TABLE_ALL_STRATEGIES.md`](MASTER_TABLE_ALL_STRATEGIES.md) | Every catalog entry with a blind CAGR, plus the never-quote list | you are about to quote any performance number |
| [`WALKFORWARD_LEADERBOARD.md`](WALKFORWARD_LEADERBOARD.md) | The blind walk-forward programme, run by run, with the common protocol | you need the blind result for a specific strategy, or the exact test setup |
| [`RERUN_DELTAS.md`](RERUN_DELTAS.md) | Machine-generated diff of every rerun against its original | you are asking whether a published number survived a rerun |
| [`QC_REPORT.md`](QC_REPORT.md) | **Copy of record.** Price DB cross-checked against official NSE/BSE records. Original: `data/94-26 backtest data/qc/QC_REPORT.md` | you are about to trust the price panel underneath a result |
| [`STORY.md`](STORY.md) | The narrative — what was tried, what fell, what survived, in order | you want to understand how the conclusions were reached, not just what they are |
| [`../../FOLDER_LAYOUT.md`](../../FOLDER_LAYOUT.md) | Current canonical layout, active data flow and retention rules | you are navigating or pruning the tree now |
| [`FILE_TREE.md`](FILE_TREE.md) | Earlier detailed folder/size inventory | you are auditing the pre-cleanup organization |
| [`provenance/README.md`](provenance/README.md) | Index of the audit trail below | you are starting on provenance and do not know which document you need |

## provenance/

| File | What it is | Reach for it when… |
|---|---|---|
| [`SOURCES.md`](provenance/SOURCES.md) | Where every file in the repo came from | you need a file's origin, or you are about to delete an original |
| [`TAXONOMY.md`](provenance/TAXONOMY.md) | The de-duplicated master catalog of scanners, strategies and exit rules, with counts | you need the canonical count, or the entry a number belongs to |
| [`BY_MOMENTUM_STYLE.md`](provenance/BY_MOMENTUM_STYLE.md) | The same catalog browsed by momentum style, one section per style | you are looking for a system but only know what kind of momentum it trades |
| [`GUIDE.md`](provenance/GUIDE.md) | Plain-English map of every scanner and strategy with its honest result | you are new here and want orientation before the detail |
| [`PIPELINE.md`](provenance/PIPELINE.md) | The drop-in contract: one `.py` strategy → one blind number | you are adding your own strategy |
| [`DELETIONS.md`](provenance/DELETIONS.md) | What was removed, when, and where it still exists | you are asking "does X still exist anywhere?" |
| [`DELETE_SAFETY.md`](provenance/DELETE_SAFETY.md) | The pre-delete ritual | you are deciding whether a source folder is safe to remove |
| [`FINAL_SCAN_REPORT.md`](provenance/FINAL_SCAN_REPORT.md) | The integrity scan over the repo's published numbers | someone asks whether the published numbers were independently checked |
| [`dedup_scanners_report.md`](provenance/dedup_scanners_report.md) | Scanner alias/duplicate reconciliation | a scanner count or alias disagrees between two files |
| [`pit_validation/`](provenance/pit_validation/) | Validation and corporate-action patch reports for the PIT Nifty-500 package | you are about to trust the PIT universe |
| [`all_market_pit/`](provenance/all_market_pit/) | Build + 1994 back-extension reports for the survivorship-free all-market panel | you are using the all-market panel |
| [`all_market_adjusted/`](provenance/all_market_adjusted/) | Corporate-action adjustment build report, including what is still unrepaired | a study needs adjusted prices |
| [`amfi_mcap/`](provenance/amfi_mcap/) | AMFI semi-annual market-cap join report and parse log | you need official market-cap bands or their vintage |
| [`tools/verify_taxonomy.py`](provenance/tools/verify_taxonomy.py) | Gate script: cited paths exist, taxonomy counts agree, no futures references survive | you have edited `TAXONOMY.md` or `BY_MOMENTUM_STYLE.md` |

## Rules

- `QC_REPORT.md` here is a copy. Edit the original under `data/94-26 backtest data/qc/`,
  then re-copy. Every other file in this folder is the only copy.
- Reports in `results/` may restate a number, but this folder decides which restatement
  stands. Where they disagree, this folder wins.
