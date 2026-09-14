# backtest/outputs/

This is the evidence store. Historical artifacts are retained so every published figure can
still be traced to the exact directory that produced it. They are not one homogeneous schema.
The active-versus-legacy writer classification is in
[`WRITER_AUDIT.md`](WRITER_AUDIT.md).

## Evidence generations

| generation | meaning | validation |
|---|---|---|
| implicit **v1** | Existing directories without `artifact_manifest.json`. Shapes differ by driver and vintage. They remain readable and must not be silently rewritten. | `artifact_contract.py ... validate` reports compatibility warnings. |
| strict **v2** | A newly published, separately named run. `summary.json` and `config.json` declare `artifact_contract_version: 2` and `run_type`; the completed directory has a hashed `artifact_manifest.json`. | Publication fails on a missing, unknown or malformed artifact. |

Corrected results use a new `*_v2` output directory. The old path is preserved as legacy
evidence; “fixed” never means overwriting the curve a report already cited.

## Run types, not one universal four-file promise

| v2 run type | required | important allowed optionals |
|---|---|---|
| `engine` | `equity_curve.csv`, `summary.json`, `config.json`, `trades.csv` | exposure, candidates, signals, benchmark, calendar splits, HTML report |
| `walkforward` | `equity_curve.csv`, `summary.json`, `config.json`, `folds.csv` | hindsight reference, gross curve, trades when the driver can define them, diagnostics |
| `combine` | `equity_curve.csv`, `summary.json`, `config.json` | components, attribution, rebalance log, calendar splits |
| `study_aggregate` | `summary.json` | nested child runs and study-specific tables |

The complete allowed-name sets and required summary fields live in
[`../artifact_contract.py`](../artifact_contract.py). A walk-forward stitch has no single
trade list by construction and legacy studies often have no `nav_gross`; consumers must check
the manifest/run type rather than infer capabilities from a `wf_` prefix.

## Directory-name clues are not contracts

- `wf_*` normally means walk-forward, but posture comes from config/folds and the report.
- `*_capatch` is the narrow legacy PIT corporate-action diagnostic, not the full entity-aware
  v2 data/engine rebuild.
- `blend_momlowvol_gold40*` is the fixed 60/40 comparator. Its equity component is blind, but
  the 40% gold weight is fixed with hindsight; the blend itself is not nested walk-forward.
- `wf_champ_blend*` is the later per-fold defensive-mix study. Its mix is selected on each
  fold's training data, but its equity top-8 sleeve was frozen after earlier research. A fully
  nested run that jointly selects equity parameters and gold must be published separately.
- `*_full` is full-period/in-sample unless its config explicitly proves otherwise.
- `demo_*` and smoke runs are plumbing proofs, not strategy evidence.
- all-market width runs use a different panel/window from PIT Nifty-500 runs.

## Metric conventions

- Canonical MaxDD is non-positive. Strict v2 rejects a positive sign. The collector can
  normalise a positive legacy value only when it retains the published value and records the
  convention change.
- CAGR is 365.25-calendar-day annualised. Three legacy ML allocator summaries used a
  trading-day convention; `collect_all_metrics.py` re-scores their curves and records both.
- `total_cost_pct` and Sortino changed definition in old files. Do not compare those legacy
  vintages. V2 engine/combine summaries use the shared `metrics_contract.py` definitions.

## Commands

```bash
# Read metrics, inventory aggregates, validate paths and include the current OMD runs
python3 backtest/collect_all_metrics.py

# Compatibility audit of the retained tree (warnings are expected for implicit v1)
python3 backtest/artifact_contract.py validate backtest/outputs --tree

# Strict validation of one new publication
python3 backtest/artifact_contract.py validate backtest/outputs/<run> --strict
```
