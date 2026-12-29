# Full momentum research engine

Use the [interactive explorer](../README.md) to compare published runs.
This guide covers the separate Python engine used to generate results.
All paths and terminal commands assume the repository root.

## What is included

- Sixteen strategy definitions and one stable strategy registry.
- Portfolio and event-driven engines with next-session execution.
- Entity-aware ticker changes and explicit corporate-action risk handling.
- Point-in-time Top 500, Top 750 and Top 1,000 liquidity universes.
- Official Nifty 500 compatibility history where available.
- Walk-forward continuity across folds and versioned result contracts.
- Groww-style transaction costs, slippage, whole shares and optional capacity
  constraints.
- Nested equity/gold selection and several ML comparison studies.
- Current G15/G16 validated outputs and human-readable reports.
- A repository-wide test runner pinned to Python 3.12.9.

Unsupported Top 1,500 artifacts, disposable caches, raw provider downloads and
superseded bulky output directories are not included.

## Working with the original environment

The historical lock in [requirements.txt](../requirements.txt) records the
versions used for the published research. Several versions have since
received security advisories, including PyArrow, requests, pytest, pypdf,
Torch and DuckDB. Review and update dependencies before creating a fresh
environment. Do not use the historical lock on a public server or process
untrusted data with it. Keep any reproduction of the exact environment
isolated. The [browser explorer](../README.md) needs none of these packages.

The optional [Modal worker](../modal_backtests.py) also pins historical
PyArrow and requests releases. Update and validate the image separately
before starting a cloud job. A cloud account and paid compute are optional.

The original repository harness expects Python 3.12.9. With a reviewed
research environment active, run these commands from the repository root
to install the [frozen dataset](https://github.com/manan0308/india-nifty-momentum-backtest/releases/tag/data-20260812)
and test the full engine. The installer verifies the release archive and
the generation manifest. The full engine needs additional disk space.

```bash
python3 scripts/install_dataset.py
./momentum test
```

## Run strategies

```bash
./momentum list
./momentum validate all
./momentum run momentum_low_volatility --mode walkforward
./momentum run calm_and_fresh_momentum --universe top1000 --mode walkforward
```

To add a strategy, start from the template.

```bash
mkdir -p strategies/my_strategy
cp strategies/_template.py strategies/my_strategy/strategy.py
python3 backtest/pipeline/run.py strategies/my_strategy/strategy.py --validate-only
python3 backtest/pipeline/run.py strategies/my_strategy/strategy.py --universe all --mode both
```

## Architecture

```text
versioned canonical dataset
    -> generation-aware loaders
    -> strategy registry
    -> portfolio/event execution engine
    -> continuous walk-forward evaluation
    -> strict-v2 atomic artifacts
    -> metrics collector and reports
```

## Read before quoting a result

- [`results/record/provenance/PIPELINE.md`](../results/record/provenance/PIPELINE.md)
- [`results/record/ENGINE_V2_MIGRATION.md`](../results/record/ENGINE_V2_MIGRATION.md)
- [`results/TOP_STRATEGIES_MATRIX.md`](../results/TOP_STRATEGIES_MATRIX.md)
- [`results/reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](../results/reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md)
- [`results/reports/CHAMPION_NESTED_G16_REPORT.md`](../results/reports/CHAMPION_NESTED_G16_REPORT.md)
- [`docs/CONSOLIDATED_PROJECT_README.md`](../docs/CONSOLIDATED_PROJECT_README.md)

Researchers used the historical walk-forward window to select strategies. The attempted July 2026 holdout was not registered before its first
session and cannot be repaired retrospectively. A future champion must be
preregistered before the next reserved session.

## Current research conclusions

- The clean Top-500 nested equity/gold result was 20.4612% CAGR, 1.1512 Sharpe
  and -42.9537% maximum drawdown for 2012-01-02 through 2026-07-24.
- Fourteen of fifteen folds chose no gold. The test did not support a fixed 40%
  gold allocation.
- The anchored ML comparison did not show a robust advantage over a simple,
  explainable momentum allocation rule after costs.

These historical findings cannot predict future returns.
