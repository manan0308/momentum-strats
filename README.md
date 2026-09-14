# Momentum Strats

A self-contained Indian-equity momentum research engine: canonical data loader,
strategy catalogue, walk-forward backtests, execution and cost modelling,
capacity constraints, validated artifacts, ML experiments and reports.

The companion repository, `india-nifty-momentum-backtest`, documents and builds
the frozen 1994-2026 data generation used here. Its versioned dataset release is
also installable directly into this repository.

> Research software only. Historical results are hypothetical, dividends are
> excluded, and nothing here is investment advice.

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

## Install

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python3 scripts/install_dataset.py
./momentum test
```

The dataset installer verifies both the release archive and every asset in the
immutable generation manifest.

## Run strategies

```bash
./momentum list
./momentum validate all
./momentum run momentum_low_volatility --mode walkforward
./momentum run calm_and_fresh_momentum --universe top1000 --mode walkforward
```

For a new strategy:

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

- [`results/record/provenance/PIPELINE.md`](results/record/provenance/PIPELINE.md)
- [`results/record/ENGINE_V2_MIGRATION.md`](results/record/ENGINE_V2_MIGRATION.md)
- [`results/TOP_STRATEGIES_MATRIX.md`](results/TOP_STRATEGIES_MATRIX.md)
- [`results/reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](results/reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md)
- [`results/reports/CHAMPION_NESTED_G16_REPORT.md`](results/reports/CHAMPION_NESTED_G16_REPORT.md)
- [`docs/CONSOLIDATED_PROJECT_README.md`](docs/CONSOLIDATED_PROJECT_README.md)

The historical walk-forward window is **research-selected**, not an untouched
holdout. The attempted July 2026 holdout was not registered before its first
session and cannot be repaired retrospectively. A future champion must be
preregistered before the next reserved session.

## Current research conclusions

- The clean Top-500 nested equity/gold result was 20.4612% CAGR, 1.1512 Sharpe
  and -42.9537% maximum drawdown for 2012-01-02 through 2026-07-24.
- Fourteen of fifteen folds chose no gold; the test did not support a fixed 40%
  gold allocation.
- The anchored ML comparison did not show a robust advantage over a simple,
  explainable momentum allocation rule after costs.

These are historical research findings, not forecasts.
