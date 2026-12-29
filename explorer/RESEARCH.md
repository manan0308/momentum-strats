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

## Install the research tools

Use Python 3.12.9 and a clean virtual environment. The [requirements](../requirements.txt)
include PyTorch for the ML studies and the Modal client for local worker
contract tests. Those tests can check the frozen data pointer without
starting a cloud job.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
./momentum test -k explorer
```

Most engine tests additionally require the
[frozen dataset](https://github.com/manan0308/india-nifty-momentum-backtest/releases/tag/data-20260812).
Use a `tar` installation that can unpack Zstandard archives. The installer
checks the release archive and each generation file. To reuse a downloaded
archive, pass `--archive path/to/file.tar.zst` to the installer.

```sh
python scripts/install_dataset.py
python scripts/install_dataset.py --verify-only
mkdir -p work/test-scratch
export TMPDIR="$PWD/work/test-scratch"
./momentum test --list
./momentum test -k pipeline
```

The scratch directory keeps test artifacts out of system paths such as
`/tmp`, which the publication checks deliberately reject as staging areas.

Run `./momentum test` for the complete suite, including the local web server
and optional network tests. The screener suite checks network availability
and may request market data. Use the suite selector for targeted checks.
The runner uses each suite’s native harness, including script-based ML tests.

## Reproducing the published research

The [original dependency pins](https://github.com/manan0308/momentum-strats/blob/9b68b486039a3b0c5ede46bbaeeb0a48c747a266/requirements.txt)
and [original Modal image](https://github.com/manan0308/momentum-strats/blob/9b68b486039a3b0c5ede46bbaeeb0a48c747a266/modal_backtests.py)
document the historical environment. Several of those package versions now
have security advisories. Use the current requirements for fresh installs.

The published curves and reports were preserved. Updated numerical libraries
can affect subsequent runs. Verify any reproductions independently before
comparing them with the archived reports. The optional cloud worker needs
a separate Modal account and may incur charges. The browser explorer needs
none of these dependencies.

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
