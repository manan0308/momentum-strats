# Consolidated Momentum

Every momentum scanner, strategy, dataset, backtest engine and report from seven prior
research projects, merged into one repo on 2026-07-26 and then put through a comparable
walk-forward program. The current clean G15 matrix uses one frozen code/data generation and the
same 2012-01-02 → 2026-07-24 OOS window across Top 500, 750 and 1,000. Its folds are causal,
but repeated research inspected that window, so the results are research-selected estimates
rather than an untouched holdout.

---

## Map

Four main research/runtime folders, plus maintenance and the one-page canonical
layout.

| folder | what lives there |
|---|---|
| [`strategies/`](strategies/) | One folder per kept strategy, English-named. Each holds a runnable `strategy.py` and a README with that strategy's fold-causal, research-selected walk-forward estimate and how to reproduce it. |
| [`data/`](data/README.md) | Every price, membership and overlay series, plus the tools that refresh them. `db/` is the canonical layer. |
| [`backtest/`](backtest/README.md) | The engine, the walk-forward drivers, the drop-in pipeline, the ML studies, and `outputs/` — the run store every number is read from. |
| [`results/`](results/README.md) | The reports. `record/` holds the numbers of record and the provenance trail; `app/` holds the local UI. |
| [`maintenance/`](maintenance/README.md) | Dry-run repository housekeeping, protected-path policy, and recoverable quarantine tooling. |
| [`FOLDER_LAYOUT.md`](FOLDER_LAYOUT.md) | The canonical tree, active data flow, and retention rules in one page. |

The long-form documents:

- [`results/record/provenance/GUIDE.md`](results/record/provenance/GUIDE.md) — **start here.**
  Plain-English map of every strategy and exit rule, each with its honest result.
- [`results/record/STORY.md`](results/record/STORY.md) — the narrative. What was tried, what
  fell, what survived.
- [`results/record/provenance/PIPELINE.md`](results/record/provenance/PIPELINE.md) — add a
  strategy. The drop-in contract, end to end.
- [`FOLDER_LAYOUT.md`](FOLDER_LAYOUT.md) — the current canonical layout, data flow and
  retention rules. [`results/record/FILE_TREE.md`](results/record/FILE_TREE.md) is the
  earlier detailed inventory.

---

## START HERE

Pick the door that matches your question. Each of these is written to be read on its own.

| If you want to know… | Read |
|---|---|
| **"What is all this, and what did it conclude?"** — the research narrative, in order, in plain English | [`results/record/STORY.md`](results/record/STORY.md) |
| **"What strategies exist?"** — plain-English map of every system, with its honest result | [`results/record/provenance/GUIDE.md`](results/record/provenance/GUIDE.md) |
| **"What is the latest comparable baseline?"** — final-generation strict-v2 G15 clean rows | [`results/TOP_STRATEGIES_MATRIX.md`](results/TOP_STRATEGIES_MATRIX.md) |
| **"What did the older catalog contain?"** — the retained legacy-v1 snapshot and never-quote list | [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](results/record/MASTER_TABLE_ALL_STRATEGIES.md) |
| **"Does trading a wider universe help?"** — the retained comparison across the three supported synthetic-liquidity widths | [`results/TOP_STRATEGIES_MATRIX.md`](results/TOP_STRATEGIES_MATRIX.md) |
| **"What has been studied, and what did each study find?"** — every report, indexed | [`results/README.md`](results/README.md) |
| **"Where does the data come from and can I trust it?"** | [`data/db/README.md`](data/db/README.md), then [`results/record/provenance/README.md`](results/record/provenance/README.md) |
| **"How do I add my own strategy and get a comparable walk-forward estimate?"** | [`results/record/provenance/PIPELINE.md`](results/record/provenance/PIPELINE.md) |
| **"How does the engine work?"** — modes, costs, no-lookahead guarantees, every study script | [`backtest/README.md`](backtest/README.md) |
| **"Why does this folder exist?"** — current layout, flow and retention policy | [`FOLDER_LAYOUT.md`](FOLDER_LAYOUT.md) |
| **"Where is the provenance / what was deleted?"** | [`results/record/provenance/SOURCES.md`](results/record/provenance/SOURCES.md), [`results/record/provenance/DELETIONS.md`](results/record/provenance/DELETIONS.md) |

**The latest comparable baseline:** the strict-v2 G15 clean matrix is complete for 18/18
strategy/universe cells. The highest causal equity CAGR is `calm_and_fresh_momentum` on
Top 1,000 at **26.5055% CAGR / 1.1196 Sharpe / −42.6612% MaxDD**. The highest
causal equity Sharpe is `momentum_low_volatility` on Top 1,000 at **22.2557% /
1.2566 / −39.5377%**. MTF-RS remains explicitly noncausal because it uses a static
sector fallback outside official PIT coverage. See
[`results/TOP_STRATEGIES_MATRIX.md`](results/TOP_STRATEGIES_MATRIX.md) for all 18 cells,
the separate final-generation Weinstein results and every posture qualifier. Older G14 and
2017-2026 numbers remain archived for audit only.

The clean G15 ML challenge is also complete and rejected: no learned allocator established
a robust advantage over its mechanical controls. The G16 jointly nested Top-500 equity-plus-
gold study is complete at **20.4612% CAGR / 1.1512 Sharpe / −42.9537% MaxDD**.
It selected 0% gold in 14 of 15 folds, so it does not support the fixed 40% blend as
fold-causal evidence. All of these remain research-selected, not untouched holdouts.

---

## Layout

```
consolidated momentum/
├── strategies/          One folder per kept strategy, English-named. Each holds a
│   ├── _template.py     runnable strategy.py plus a README with its walk-forward estimate.
│   ├── momentum_low_volatility/     strategy.py + README.md
│   ├── keep_winners_rotation/       strategy.py + README.md + production/
│   └── ...                          (16 in all)
├── data/                Self-contained cash-equity data — db/ is the canonical layer.
│   ├── db/              The survivorship-free all-market panel and the liquidity bands
│   ├── pit/             The point-in-time Nifty 500 package
│   ├── 94-26 backtest data/   The 1994-2026 rebuild pipeline, QC and universes
│   └── tools/           Refresh scripts
├── backtest/            The engine, the walk-forward drivers, the ML studies,
│   ├── pipeline/        the drop-in pipeline (one file in, comparable estimate out),
│   ├── combine/         blending, scanner_tools/, strategy_sources/, and
│   └── outputs/         outputs/ — the run store every published number is read from.
└── results/             The reports.
    ├── record/          The numbers of record + provenance/ (the full paper trail)
    └── app/             webapp/ (local UI) and visualiser/ (HTML reports)
```

No futures. F&O code and single-stock-futures data were deleted 2026-07-27
([`results/record/provenance/DELETIONS.md`](results/record/provenance/DELETIONS.md)) — cash
equity only.

---

## Quick start

### The UI

```bash
cd results/app/webapp && python3 serve.py     # opens http://127.0.0.1:8787
```

Pick a strategy, set rebalance frequency / costs / slippage / capital, slide in gold-silver-gilt
sleeves, press Run — the full report renders inline, with a run history sidebar and multi-run
compare. Local only.

### The CLI

```bash
# Run a backtest (portfolio mode, honest PIT universe, real Groww delivery costs)
cd backtest
python3 run_backtest.py --mode portfolio --signals mom126_top15 \
    --start 2021-01-01 --end 2026-07-24 --pit --out outputs/myrun

# Visualise it against the indices
cd ../results/app/visualiser
python3 plot_report.py ../../../backtest/outputs/myrun --benchmarks NIFTY500,NIFTY50

# Blend it with gold/silver and see if that helps
cd ../backtest/combine
python3 combine.py --component "STRAT:../outputs/myrun:0.7" \
    --component "GOLD:../../data/overlays/GOLDBEES.csv:0.2" \
    --component "SILVER:../../data/overlays/SILVERBEES.csv:0.1" \
    --rebalance monthly --cost-bps 10 --out ../outputs/myrun_gold_silver
```

### Your own strategy, with a fold-causal walk-forward estimate, in one command

```bash
mkdir -p strategies/my_strat
cp strategies/_template.py strategies/my_strat/strategy.py   # edit META and build()
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --universe all --mode both
```

`--universe all` covers the three supported synthetic-liquidity universes:
`top500`, `top750`, and `top1000`. `nifty500` remains an explicit official-index
compatibility choice. Full contract in
[`results/record/provenance/PIPELINE.md`](results/record/provenance/PIPELINE.md).

### The tests

```bash
pyenv install -s 3.12.9       # or use any Python 3.12 environment
python3 -m pip install -r requirements.txt
./momentum test                 # all 20 current suite entries under Python 3.12
./momentum holdout-status       # session counts only; never computes reserved returns
# After research is frozen, and before its first future market session:
./momentum holdout-preregister --specification final_spec.json \
    --protocol future_protocol.json --code-sha256 <64-hex> \
    --data-sha256 <64-hex> --confirm-immutable-lock
```

The preregistration is one-time and immutable. It stores the exact readable
specification and protocol as well as their hashes; do not create it until the final
champion and the first genuinely future exchange session are known.

Do **not** run a bare repo-root `pytest` — three different harness styles are in play and a
root pytest reports green with no evidence behind it.
[`results/record/provenance/PIPELINE.md`](results/record/provenance/PIPELINE.md) §5 explains
why.

---

## The output contract

Every run — engine, walk-forward, blend, drop-in — writes `equity_curve.csv`
(`date,nav,nav_gross`), `summary.json` and `config.json` into its output directory, plus
`trades.csv` where per-trade records exist and `folds.csv` on walk-forward runs. Any tool in
the repo can consume any run. `nav_gross` is the same path with costs suppressed, so every
run carries its own cost attribution.

---

## Honesty rules baked in

These are enforced by the code and the tests, not by convention.

- **Signals only ever see data through the decision date.** `MarketView.panel()` returns
  `.loc[:as_of]` and asserts it; `generate_signals` asserts each callback slice ends exactly
  on its decision date. `tests/test_engine.py` runs both modes against a store physically
  truncated 18 months early and requires the overlapping NAVs, trades and signals to be
  **bit-identical** — verified at full scale at exactly 0.0 difference.
- **Decide at `t`, trade at `t+1`.** Always a later session than the decision.
- **Universe honesty dominates every other choice here.** `--pit` restricts to point-in-time
  Nifty 500 membership; `--no-pit` is the current watchlist and is survivorship-biased. The
  same 20-day breakout earns **42.5% on the biased universe and 15.0% point-in-time**. Any
  figure not labelled PIT is inflated.
- **Costs are itemised, not assumed.** The default model charges real Groww delivery
  brokerage, STT, stamp duty, exchange/SEBI/IPFT fees, DP charge and GST per order, plus 5
  bps slippage, and every run reports gross NAV alongside net so the drag is visible.
- **Stop-first on ambiguous bars**; entries refused above no-chase.
- **Fold-causal walk-forward beats full-period as evidence, and the gap is published.** A full-period backtest picked its
  parameters knowing how the window ended. The walk-forward harness tunes on a training
  window, locks the winner, trades the next 12 months out-of-sample, rolls forward and
  stitches the fold-causal curve. Repeated research selection on 2017-2026 means it is not an
  untouched holdout. **34 of the 41 catalog strategies now carry a comparable estimate**
  (the other 7 are 5 justified skips and 2 decompositions, each with its reason recorded) —
  see [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](results/record/MASTER_TABLE_ALL_STRATEGIES.md) §5.
- **There is a never-quote list, and it is not short.** Several numbers that circulate about
  this work — Rotation at 45.78%, Hitpicks at 32.9%, the DMN's gross Sharpe 1.83, FABLE-15 at
  42.7%, Taylor pullback at 77.4% — are wrong or unquotable, and each has a defensible
  replacement. The red-flag appendix of the master table is the authority.
- **The bar is higher than it looks.** NIFTY500 buy-and-hold returned 13.21% / 0.86 over the
  fold-causal 2017-2026 window, NIFTY_MIDCAP150 17.70% / 1.03, and the buyable momentum index fund
  NIFTY500_MOM50_TRI **20.16% / 1.01**. Of the 55 fold-causal rows in the master table, six beat
  that last one on both CAGR and Sharpe, and two of those six are hindsight-flavoured.

---

## Data refresh

The canonical databases (all-market survivorship-free DB, PIT Nifty-500, SEBI size bands)
live in [`data/db/`](data/db/README.md) — its README has usage recipes, the methodology and
the refresh procedure.

Dhan tokens are 1-day JWTs. See [`data/README.md`](data/README.md) for the refresh procedure
and the corporate-action warning (always CA-check overlap closes before appending).
