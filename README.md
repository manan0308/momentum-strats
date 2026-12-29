# Momentum Strats

A self-contained Indian-equity momentum research engine: canonical data loader,
strategy catalogue, walk-forward backtests, execution and cost modelling,
capacity constraints, validated artifacts, ML experiments and reports.

The companion repository, `india-nifty-momentum-backtest`, documents and builds
the frozen 1994-2026 data generation used here. Its versioned dataset release is
also installable directly into this repository.

> Research software only. Historical results are hypothetical, dividends are
> excluded, and nothing here is investment advice.

## Explore the historical backtests

[Open the interactive explorer](https://www.mananagarwal.in/ai-tinkering/backtests/)
or run it on your machine. The five files in [explorer/site](explorer/site/)
contain the published daily portfolio values and do not require a market data
download, a broker account or a separate application server.

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory explorer/site
```

Open [the local explorer](http://127.0.0.1:8000/) and choose two strategies.
Select **All sizes** to compare liquidity universes. The chart tracks ₹100
from the first close in your selected period. Change the dates to recompute
returns and risk, inspect calendar returns or switch to drawdowns. You can
download the daily comparison and the filtered strategy table as CSV.

The archive spans 3,598 common trading sessions from 2 January 2012 through
24 July 2026. It contains 15 G15 matrix runs using information available at
each decision, three repaired Weinstein Stage 2 runs and one G16 Top 500
equity-and-gold study. Three additional multi-timeframe studies used sector
labels with hindsight. The explorer keeps those studies out of the rankings
and displays them only when requested.

All 22 runs use the same historical window, 15 walk-forward folds, Groww-style
charges and five basis points of slippage. The Top 500, 750 and 1,000
universes rank stocks by liquidity. These portfolios exclude dividends
and full market-impact constraints. Researchers repeatedly inspected this
window. It cannot provide independent confirmation of future performance.

### Rebuild and verify the explorer

```sh
python3 explorer/build.py
python3 -m unittest discover -s explorer -p 'test_explorer.py' -v
```

The builder uses only the Python standard library. It checks the SHA-256
digests of the selected run summaries and equity curves against their
artifact manifests, verifies alignment across daily calendars and compares
three full-period measures with the published reports. It packages daily
strategy net asset values rounded to ten decimal places, without individual
security prices or trade logs. The browser calculations use the
[shared metrics conventions](backtest/metrics_contract.py). Periods shorter
than 365 days show total return in place of CAGR. Installing Node enables
an additional test of all 22 browser calculations against the reports.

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
