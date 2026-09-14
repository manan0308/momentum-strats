# results/app/ — the interactive layer over the results

Everything else under `results/` is a written-down finding: a report, a table, a NAV
export. This folder is the part you *drive*. Two packages, one dependency direction —
the webapp spawns the visualiser, never the other way round.

```
results/app/
  webapp/       Local browser UI: pick a strategy, set costs/rebalance/PIT, blend a
                second strategy and Gold/Silver/Gilt sleeves, hit Run. Spawns the
                engine, the combiner and the visualiser as subprocesses, caches every
                run by config hash, and renders the report inline.
  visualiser/   The repo's only rendering layer. Turns a run directory into charts, a
                single self-contained HTML report and a machine-readable metrics.json.
                Also usable straight from the CLI on any run dir.
```

## Start the UI

```bash
cd "results/app/webapp" && python3 serve.py       # http://127.0.0.1:8787
```

Binds `127.0.0.1` only, never runs a shell, and only ever spawns four whitelisted repo
CLIs: `backtest/run_backtest.py`, `backtest/combine/combine.py`,
`results/app/visualiser/plot_report.py` and `results/app/visualiser/compare_runs.py`.
Pass `--port` to move it and `--no-browser` to skip the auto-open.

The strategy list is built at startup by scanning the repo — the engine's builtins,
every run directory under `backtest/outputs/` that has an `equity_curve.csv`, the
FABLE-15 NAV and the Columbia book NAVs under `results/prior_research/navs/`. An empty
list means that scan found nothing, not that there is nothing to run.

## Render a report without the UI

```bash
cd "results/app/visualiser"
python3 plot_report.py ../../../backtest/outputs/<run_dir> --benchmarks NIFTY500,NIFTY_MIDCAP150
```

## Tests

```bash
cd "results/app/webapp" && python3 tests/test_webapp.py    # script-style, from webapp/
python3 -m pytest results/app/visualiser/tests -q          # any cwd
```

Both are registered in the repo-root `run_tests.py`. See each package's own README for
the full input contract, design system and metric conventions.

## A note on paths

Both packages resolve the repository root from their own file location — three levels
up, since they sit at `results/app/<pkg>/`. `webapp/runs/` and `webapp/compare/` are
local caches (gitignored via `webapp/.gitignore`); deleting them loses only your run
history, which the engine can recompute.
