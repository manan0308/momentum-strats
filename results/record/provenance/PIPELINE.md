# PIPELINE — paste a strategy, get it run

One `.py` file is one strategy. One command runs it on this repo's databases,
walks it forward blind, benchmarks it against the indices, renders the report,
and registers it in the web app. Nothing else has to be edited or registered.

```bash
mkdir -p strategies/my_strat
cp strategies/_template.py strategies/my_strat/strategy.py
# edit META and build()
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --universe all --mode both
```

That is the whole workflow. The rest of this document is what the pieces mean.

For the sixteen built-in strategies, use the registry front door. It discovers
the files rather than maintaining a second list, and routes the eleven native
drop-ins here while sending the five intentional composite/stateful strategies
to their dedicated runners:

```bash
python3 backtest/run_strategy.py list
python3 backtest/run_strategy.py validate all
python3 backtest/run_strategy.py run momentum_low_volatility --mode walkforward
python3 backtest/run_strategy.py run gold_diversifier_overlay --dry-run
```

The direct `pipeline/run.py` commands remain supported for compatibility and
for developing a new native drop-in.

---

## 1. Quickstart

### Write the file

`strategies/_template.py` is a working strategy — copy it and change the
rule. The contract is a `META` dict plus one function:

```python
META = {
    "name": "my_strat",                       # names the output directories
    "mode": "portfolio",                      # or "event"
    "kind": "weight",                         # portfolio only: "weight" | "rank"
    "grid": {"lookback": [63, 126], "top_n": [10, 15]},   # walk-forward axes
    "default_params": {"lookback": 126, "top_n": 15},     # the full-period run
    "rebalance": "monthly",                   # weekly | monthly | quarterly
}

def build(view, params) -> pd.Series:         # portfolio mode
    ...                                       # weights (or scores, if kind="rank")
```

Event mode replaces `build` with:

```python
def signal(symbol, hist, params) -> dict | None:
    ...
    return {"trigger": 148.5, "stop": 141.0, "score": 0.31, "reason": "20d_break"}
```

Two guarantees you inherit for free, and cannot switch off:

- **No lookahead.** `view.panel("close")` ends on the decision date; `hist`'s
  last row *is* the decision date. The engine asserts both at runtime.
- **Decide at `t`, trade at `t+1`.** Weights are executed at the next session's
  close; an event signal fills no earlier than the next session.

Check the file parses before spending compute on it:

```bash
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --validate-only
```

### Run it

```bash
# the default: nifty500, full period + walk-forward
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py

# every universe, both modes
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --universe all --mode both

# just the blind number
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --mode walkforward

# a shorter window
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --start 2018-01-01 --end 2024-12-31
```

### Read the output

```
universe  window                   blind CAGR  blind SR  blind DD  full CAGR   full SR   full DD
------------------------------------------------------------------------------------------------
nifty500  2014-01-01..2026-07-24        28.89      1.44     -35.6      25.66      1.36     -37.2
top500    2016-01-01..2026-07-24        21.38      1.11     -38.1      22.77      1.21     -37.4
top750    2016-01-01..2026-07-24        22.76      1.13     -43.7      25.10      1.27     -39.7
top1000   2016-01-01..2026-07-24        23.17      1.15     -40.4      25.98      1.30     -45.8
```

**`blind` is the number to quote.** It is the walk-forward stitch: for each
12-month test window the parameters were locked using only data from before that
window opened, and the out-of-sample pieces were chain-linked into one curve.

**`full` is in-sample.** One parameter set applied over the whole history. It is
worth having because it is the run that carries the trade list, the exposure
series and the itemised cost breakdown — things a stitched curve cannot show —
but it is not a forecast, and the gap between the two columns is the honest cost
of not knowing the future in advance.

### Where results land

```
backtest/outputs/dropin_<name>_<universe>/       full period (in-sample)
backtest/outputs/dropin_<name>_<universe>_wf/    walk-forward (blind)
```

Each directory carries the repo's standard output contract:

| file | what it is |
|---|---|
| `equity_curve.csv` | daily NAV, net and gross |
| `summary.json` | every metric, cost breakdown, config |
| `trades.csv` / `trades_detail.csv` | every closed position (full-period runs) |
| `exposure.csv` | daily invested fraction |
| `folds.csv` | per-fold chosen parameters and OOS return (`_wf` runs) |
| `full_period_reference_curve.csv` | the hindsight-best single parameter set (`_wf` runs) |
| `report/report.html` | charts, monthly heatmap, benchmark comparison |

### How it shows up in the UI

It already has. `results/app/webapp/runconfig.py::strategy_catalog` scans
`backtest/outputs/` on every request, so a finished run is in the catalog the
next time the page loads — there is no registration step and no file to edit.

```bash
python3 results/app/webapp/serve.py   # then pick "dropin_my_strat_nifty500" from the list
```

Walk-forward runs are labelled `[walk-forward OOS]` in the picker automatically,
because they ship a `folds.csv`. From there they can be blended, compared
against other runs, and re-reported like any other strategy in the repo.

---

## 2. Universe and date coverage

| universe | database | prices from | run starts | blind from | eligibility gate |
|---|---|---|---|---|---|
| `nifty500` | `data/db/all_market_adjusted.parquet` | 2012-01-01 (warm-up) | **2014-01-01** | **2017-01-01** | point-in-time Nifty 500 membership **and** ≥ ₹1cr / 63-day turnover |
| `top500` | `data/db/all_market_adjusted.parquet` | 2016-01-01 | **2016-01-01** | **2018-01-01** | month-end `top500` liquidity band + ≥ ₹1cr / 63-day turnover |
| `top750` | same | 2016-01-01 | **2016-01-01** | **2018-01-01** | `top500` + `501_750` bands + same turnover floor |
| `top1000` | same | 2016-01-01 | **2016-01-01** | **2018-01-01** | `top750` + `751_1000` bands + same turnover floor |
| `all` | — | — | — | — | runs all four of the above, in that order |

The different start dates are protocol/universe boundaries, not separate price
databases. Both official `nifty500` and causal liquidity bands load canonical
adjusted history with enough warm-up for their indicators. The tape begins
1994-11-03; each universe starts only when its causal gate and protocol allow it.

**A `nifty500` row and a `top500` row therefore cover different windows** (2017–
2026 vs 2018–2026) as well as different universes, and 2017 was a strong year
for Indian mid-caps. Comparing the two columns measures both effects at once.
Running `--universe top500` is the control that separates them: it is the same
panel and protocol as `top750`/`top1000`, differing only in width.

Data hygiene: the all-market panel is the **back-adjusted** one. The unadjusted
`all_market_pit.parquet` prints a 1:1 bonus as a −50% day and is the wrong input
for any momentum score; the pipeline never loads it.

The third loader in the repo — `data_api.load_ohlcv`, the 1,239-symbol watchlist
parquet — is deliberately **not** a pipeline universe. It carries no survivorship
metadata and no point-in-time membership, so a backtest on it silently trades
only the names that still exist today. It stays available by importing
`data_api` directly for ad-hoc work.

---

## 3. What the walk-forward actually does

The protocol is `backtest/wf_family.py`'s, unchanged — the same one every row on
the leaderboard was produced by:

```
train              test        train              test
[2014 ........ 2016][2017]     [2014 ........ 2017][2018]     ...
 expanding           12m        expanding           12m
```

1. every point of `META["grid"]` is run over the expanding train window;
2. the one with the best **train** Sharpe is locked in (`--select-by` changes the
   objective to `calmar` or `cagr_pct`);
3. that one — and only that one — is run over the next 12 blind months;
4. the out-of-sample pieces are chain-linked into one curve.

Ties are broken toward the wider book: an equal train score goes to the larger
`top_n`, because it is the less concentrated bet. `META["tie_break"]` points that
at a different axis.

Event-mode strategies get one extra knob. Signals are built once over the whole
span and sliced per fold (safe: a signal's inputs all end on its own signal
date), keyed by every grid axis. `META["signal_axes"]` narrows that key to the
axes that actually change *which bars fire* — a `lookback × trend_ma × target_r`
grid has eight points but only four distinct signal lists, because `target_r` is
an exit rule. It is purely an optimisation, and an unsafe one if it is wrong:
an omitted axis means another parameter set's signals get reused. Leave it out
and every axis counts, which is always correct and merely slower.

Costs are the house settings on every run: Groww brokerage (`--cost-model groww`,
10 bps cap) plus 5 bps slippage, charged per order on traded notional, on ₹10
lakh of capital. A drop-in's number is therefore directly comparable with the
existing leaderboard rows.

**Narrowing the window moves the folds with it.** `--start 2018-01-01` trains the
folds from 2018, not from the universe's default 2014, and the first blind window
is pushed out by the same initial-train span the universe was designed with —
three years for `nifty500`, two for the all-market bands. So that run's first
test window is 2021, and no fold falls outside the range you asked for.
`--train-start` and `--first-test-start` override both and always win.

**No grid, no walk-forward.** A strategy with no `META["grid"]` has nothing for a
fold to select between, so `--mode walkforward` prints a note and only the
full-period run happens. That is a deliberate refusal: running the same fixed
parameters in every fold would produce a curve that looks blind and is not.

The walk-forward also reports a `full_period_reference` block — the best single
parameter set chosen with full knowledge of the whole span. It is there as the
honesty gap: the distance between it and the stitched blind number is what
hindsight was worth.

---

## 4. Verifying the pipeline did not change the answer

This layer is glue. Glue that changes the answer is a bug, so the claim is
tested rather than asserted:

```bash
python3 backtest/pipeline/run.py strategies/momentum_low_volatility/strategy.py \
    --universe nifty500 --mode both
```

`strategies/momentum_low_volatility/strategy.py` re-states, in the drop-in contract's own
terms, the rule that `backtest/wf_csmom_variants.py` runs as `--family mom_lowvol`.
Its walk-forward reproduces `backtest/outputs/wf_mom_lowvol/` **bit for bit**:

| | published run | drop-in run |
|---|---:|---:|
| CAGR | 28.8876% | 28.8876% |
| Sharpe | 1.4376 | 1.4376 |
| MaxDD | −35.6375% | −35.6375% |
| Sortino / Calmar | 2.0407 / 0.8106 | 2.0407 / 0.8106 |
| chosen parameters, all 10 folds | — | identical |
| max NAV difference over 2,360 sessions | — | **0.0** |

Two cheap unit tests keep it that way without a five-minute backtest
(`backtest/pipeline/tests/test_pipeline.py`): the drop-in's `build()` is compared
against `wf_csmom_variants.mom_lowvol_weights` on real data, and
`donchian_weekly_breakout/strategy.py`'s `signal()` against `builtin_strategies.donchian_signal_fn`
bar by bar. If either copy drifts, those fail before anyone quotes a number.

---

## 5. Running the tests

```bash
python3 run_tests.py            # all 18 current suite entries
python3 run_tests.py --list     # the inventory and the harness each one needs
python3 run_tests.py --fast     # skip suites explicitly marked slow
python3 run_tests.py -k pipeline
```

Exits non-zero if any suite fails.

**Do not run a repo-wide `pytest` from the root instead.** Three separate harness
styles are in play, and a root `pytest` is not merely incomplete — it is
actively misleading. The script-style suites (`ml_ranker`, `ml_ranker_v2`,
`ml_allocator`, `ml_allocator_nogold`, `ml_mix_timer`, `dmn_stock`, `webapp`)
record results with a `check()` helper that appends to a list instead of
asserting; only their own `main()` inspects that list and sets an exit code. Any
of their tests pytest can collect therefore pass **unconditionally**, producing a
green tick with no evidence behind it. `screener_backend` imports by relative
path and only passes from its own directory. `run_tests.py` honours all three
styles; its `SUITES` tuple is the live inventory. Historical scan reports may
describe an older checkout.

---

## 6. Honest limits

**The full-period column is in-sample.** One parameter set over the whole
history. It exists for the trade list and the cost breakdown. Quote the blind
column.

**A drop-in cannot express everything this repo can do.** The contract covers
one book or one signal stream over one universe. It deliberately does not cover:

- **ML strategies.** `ml_ranker`, `ml_ranker_v2`, `ml_allocator`, `ml_mix_timer`
  and `dmn_stock` need a training loop with its own fold discipline, feature
  caching and model persistence — a fitted model is state that has to be
  reset per fold, and `build(view, params)` has nowhere to put it. Those remain
  study-level drivers in their own directories with their own test suites.
- **Multi-sleeve blends and overlays.** Combining runs is `backtest/combine/`'s
  job and the web app exposes it; a drop-in produces the sleeve, not the blend.
- **Anything needing an instrument outside the universe** (the gold ETF overlay,
  for instance). `view.eligible` is the universe; a strategy cannot reach past
  it. `wf_family.build_context`'s `extra_frames` hook is the study-level route.

**Pre-2016 history does not exist for the all-market universes.** Not "is not
loaded" — is not on disk. Any comparison between a `nifty500` row and a
`top500`/`top750`/`top1000` row spans different windows.

**Turnover floors are honest but coarse.** Every universe applies the same ≥ ₹1cr
/ 63-day gate. The deep bands traded around ₹0.3cr/day in 2016–19, so `top1000`'s
capacity claim is weaker than its CAGR suggests; `all_market_data.band_turnover_floor`
reports the per-band medians per year, and the all-market summaries carry them.

**The glitch filter is off by default and is not a trading rule.**
`--glitch-filter` drops symbols with a >50% one-day close move. That scan covers
the whole window, so it removes names a live trader could not have known to
avoid — it is forward-looking data hygiene, not a causal filter. It applies to
`nifty500` only; the all-market panel is already back-adjusted.

---

## 7. Files

| path | what it is |
|---|---|
| `strategies/_template.py` | copy this to start; a working strategy, heavily commented |
| `strategies/momentum_low_volatility/strategy.py` | worked example, portfolio mode; the reproduction test |
| `strategies/donchian_weekly_breakout/strategy.py` | worked example, event mode |
| `backtest/run_strategy.py` | registry front door for every built-in strategy |
| `backtest/pipeline/registry.py` | discovers and classifies native versus dedicated runners |
| `backtest/pipeline/run.py` | native drop-in execution pipeline |
| `backtest/pipeline/contract.py` | loads and validates a drop-in file |
| `backtest/pipeline/data.py` | `get_universe_loader()` — one call per universe |
| `backtest/pipeline/runner.py` | drop-in callable → engine calls, full period and folds |
| `backtest/pipeline/tests/` | the pipeline's own suite, including the equivalence tests |
| `run_tests.py` | every suite, each in its correct harness |

Nothing under `backtest/` outside `backtest/pipeline/` was modified to build
this, and no existing study, output or web app file was touched. The pipeline
calls `engine.py`, `data_api.py`, `all_market_data.py`, `wf_family.py`,
`wf_ram15.py` and `results/app/visualiser/plot_report.py` exactly as they were.
