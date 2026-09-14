# Canonical repository layout

The repository has one execution path and separates source data, runtime code,
published evidence, and disposable scratch. The cleanup policy enforcing this
boundary is in [`maintenance/cleanup_policy.json`](maintenance/cleanup_policy.json).

```text
consolidated momentum/
├── data/
│   ├── db/                         canonical databases read by backtests
│   │   └── generations/            immutable, hash-manifested data snapshots
│   ├── 94-26 backtest data/        raw-source/build/QC pipeline, not a runtime DB
│   ├── indices/                    official index source histories
│   ├── overlays/                   generated compatibility views of index assets
│   ├── pit/                        official Nifty-500 compatibility package
│   ├── constituents/               official constituent source snapshots
│   ├── ohlcv/                      separate current-watchlist store
│   ├── equities_csv/               validation/tail vendor cache, not canonical
│   ├── reference/                  manifests and imported reference metadata
│   └── tools/                      refresh/build/validation commands
├── strategies/                     strategy definitions and adapters
├── backtest/                       engine, walk-forward, studies, tests
│   └── outputs/                    immutable published and legacy evidence
├── results/
│   ├── record/                     methodology/provenance records
│   ├── reports/                    human-readable research conclusions
│   ├── prior_research/             retained source research artifacts
│   └── app/                        result viewer and web UI
├── maintenance/                    dry-run cleanup policy/tooling
└── work/                           ignored runtime scratch only
```

## The active data flow

1. Exchange/source files and reference snapshots enter `data/94-26 backtest
   data/`, `data/indices/`, `data/constituents/`, or `data/reference/`.
2. Builders under `data/tools/` and `data/94-26 backtest data/pipeline/`
   validate and atomically publish a complete snapshot under
   `data/db/generations/<generation-id>/`.
3. `data/db/current_generation.json` pins the active generation. The convenient
   files directly under `data/db/` are hard links to that generation, so they do
   not consume duplicate disk blocks.
4. Backtests load the pin through `backtest/canonical_data.py` and
   `backtest/data_api.py`; no strategy should load raw source folders directly.
5. Validated artifacts publish under `backtest/outputs/`. The collector builds
   `results/all_metrics.json`; reports and apps read those results.

## Retention rules

- Keep canonical generations, the 1994-2026 raw bhavcopy cold archive, current
  strict G15 outputs, frozen strict G14 audit outputs, tracked legacy evidence,
  reports, and user-authored research.
- The unsupported Top-1500 membership snapshot and its obsolete backtest outputs
  were removed from the active tree on 2026-08-12 and moved to the adjacent
  SHA-manifested quarantine. The maintained universes are Top 500/750/1000.
- Clear Python/test caches and disposable environments freely.
- Move bulky generated UI history and completed diagnostic scratch to the
  adjacent SHA-manifested quarantine. Do not silently delete ambiguous data.
- Never estimate duplication from apparent file sizes alone: current-generation
  files are hard links and `.git` is version history, not a runtime data copy.
