# sandeep_swing_strats/ — Seven Swing-Trading Methods, Independently Benchmarked

**TL;DR: a claimed 77%-CAGR swing-trading result was tested independently on
our own data and does not survive honest fills and transaction costs. On
point-in-time data, none of the seven classic swing methods beats equal-weight
buy-and-hold at default settings; one tuned configuration of method 7
(multi-timeframe trend + relative strength + sector strength) beats it
modestly (~21% vs ~17–19% CAGR) in both halves of the sample.**

## Why this exists

A podcast episode ("Everything about swing trading", part 1) catalogued seven
ways to identify a swing, and an external backtest table claimed, among other
things, 77.4% CAGR for a Taylor-style pullback strategy and −14.4% for a
20-day breakout. This folder replicates all seven methods from scratch on our
own local data (Dhan daily OHLCV, NSE point-in-time membership, NSE index
series) and answers four questions:

1. Do the external numbers reproduce? **No — the ranking inverts.**
2. Which method actually works here, and on which universe?
3. How do methods 6 & 7 respond to entry/exit tuning (720 configs each)?
4. Does an index-regime cash filter (NIFTY500 < 200-day SMA) help?

Full findings with tables: **[`REPORT.md`](REPORT.md)**.

## The seven methods

| # | File | Method |
|---|---|---|
| 1 | `strat_kaufman.py` | Kaufman percentage swing chart (±5% off last extreme) |
| 2 | `strat_gann.py` | Gann/Rivland 3-day swing chart |
| 3 | `strat_taylor.py` | Taylor 3-day-cycle pullback proxy (buy 2 down closes in uptrend) |
| 4 | `strat_flag.py` | Flag/pennant proxy (pole → tight consolidation → breakout) |
| 5 | `strat_breakout.py` | 20-day Donchian channel breakout |
| 6 | `strat_mtf.py` | Multi-timeframe trend alignment (daily 50/200 + weekly 30w + monthly 10m) |
| 7 | `strat_mtfrs.py` | #6 + cross-sectional RS gate + strongest-sectors gate |

Shared harness: `data.py` (universe loaders), `sim.py` (daily portfolio
simulator). Uniform conventions everywhere: signal at day-t close, fill at
day-t+1 open, long-only, 10 positions × 10%, 0.2% cost per side,
126-day-momentum tie-break, delisting force-exits, no lookahead anywhere.

## Datasets (all local, nothing external)

| Universe | What it is | Honesty |
|---|---|---|
| `pit` | Nifty 500 with true point-in-time membership 2014→, delisted names included | **the only honest one** |
| `n500full` | union of all past/present Nifty-500 members, ungated | inclusion-biased |
| `n100/mid150/small250/micro250` | NSE snapshot universes | survivorship-biased |
| `allnse` | 2,735 currently-listed NSE names | heavily survivorship-biased |
| indices | NIFTY500, NIFTY50, 10 sector indices | gap-free, bias-free |

## Headline results

- **The external table is not reproducible.** Taylor (their 77.4%) earns
  +3.5% on biased data and −0.5% on PIT with honest costs; their worst
  (20d breakout, −14.4%) is our best base method (+42.5% biased / +15.0%
  PIT). Removing costs alone lifts Taylor from +3.5% to +35.7% — the entire
  claim is a cost-free/optimistic-fill artifact. Even cost-free on gap-free
  index data, Taylor makes 1–6% vs 11% buy-hold.
- **Universe bias is bigger than strategy choice.** The same breakout does
  42.5% on n500full and 15.0% on PIT: ~2/3 of apparent edge is knowing
  today's index members in advance.
- **On PIT, all seven defaults lose to EW buy-hold (19.0% CAGR).**
- **Tuning (all cells in `out/sweep_*.csv`, nothing cherry-picked):** of 648
  S7 configs, only 4 beat the benchmark in both IS (2014–21) and OOS (2022+);
  zero S6 configs do. Best stable cell: fresh MTF alignment + 63d RS top
  quartile + top-5 sectors + 100d-SMA exit, no regime filter → 20.2% IS /
  21.7% OOS, −36% MaxDD, 305 trades. 4-in-648 is near chance level: treat as
  an overlay to monitor live, not a discovery.
- **Regime filter:** averaged over all configs it's ~free on PIT (same CAGR,
  −9pp drawdown) but costs the best cell 7pp CAGR for 13pp less drawdown.
  Index-level timing loses to buy-hold on all 11 index series.

## Reproduce

```bash
cd sandeep_swing_strats
python3 run_bench.py                 # 7 strategies x all universes + indices
python3 run_sweep.py pit s7          # 648-cell tuning sweep for S7 on PIT
```

First run builds `_cache/*.pkl` panel caches (~1 min; delete after any data
refresh). Outputs land in `out/`. `run_bench.py` accepts universe names as
args; `run_sweep.py` takes `<universe> <s6|s7>`.

## Caveats

- No intraday data: stops/fills at daily opens only; strategies whose edge
  requires intraday fills can only be bounded, not verified.
- Smallcaps that delisted without ever entering the Nifty 500 are absent from
  every universe — small/microcap results are flattered beyond snapshot bias.
- Slot contention is resolved by 126d momentum; a different tie-break shifts
  numbers a few points either way.
- CSV price panels are corporate-action adjusted cash series through
  2026-07-07 (see `../data/`).
