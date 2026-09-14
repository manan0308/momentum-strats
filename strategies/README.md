# strategies/ — the sixteen rules this repo keeps, one folder each

One folder is one strategy. Each holds exactly two things:

| file | what it is |
|---|---|
| `strategy.py` | the rule, runnable |
| `README.md` | the rule in plain English, its fold-causal, research-selected walk-forward estimate, the run directory that proves it, and the command that reproduces it |

**Two files, and no third.** The walk-forward driver that produced a strategy's number is
*not* in its folder — drivers are shared plumbing and live centrally in `../backtest/`, because
most of them serve several strategies at once (`wf_csmom_variants.py` alone drives three of the
sixteen, `wf_swing_methods.py` two) and because the drop-in loader only puts `backtest/` on
`sys.path`, so a driver moved down here would break the very `strategy.py` that imports it. A
strategy folder is a **contract** (`strategy.py`) plus a **record** (`README.md`). Each README
opens with its own driver, run directories and report; the full strategy-to-driver map is
[`../backtest/README.md`](../backtest/README.md) §6.1a.

Nothing here is a research notebook and nothing here is a result. **The current strict-v2
common-window results live in
[`../results/TOP_STRATEGIES_MATRIX.md`](../results/TOP_STRATEGIES_MATRIX.md)** — every figure
there is read from a finalized G15 `summary.json`, with its research posture stated.
[`../results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../results/record/MASTER_TABLE_ALL_STRATEGIES.md)
is now explicitly the legacy-v1 catalog snapshot. The per-strategy READMEs retain that older
research history, but their G15 banners and the current matrix supersede it for current
comparisons.

`_template.py` is the copy-me starting point. It is a working strategy, heavily commented, and
it is not one of the sixteen.

> **This folder used to be something else.** Until 2026-08-02 it held seven prior research
> projects copied in whole — `fable15/`, `columbia/`, `hitpicks/`, `swing_methods/`,
> `sector_rotation/` and the rest. Their written records moved to
> [`../results/prior_research/`](../results/prior_research), the few input files their ports
> still read moved to `backtest/strategy_sources/`, and the code was deleted. Nothing on this
> page describes that layout any more.

---

## The two shapes a `strategy.py` can take

**Shape A — a drop-in.** A `META` dict plus one function (`build(view, params)` for a
rebalanced book, `signal(symbol, hist, params)` for discrete entries). The full contract is
[`../results/record/provenance/PIPELINE.md`](../results/record/provenance/PIPELINE.md). Eleven
of the sixteen are this shape, and they are kept deliberately thin: each one *imports* the
scorer and the weighting function from the study module under `backtest/` that produced the
published number rather than restating them, because a restatement can drift from the number
it claims and an import cannot.

**Shape B — a runner.** Five rules genuinely cannot be expressed as drop-ins, and `PIPELINE.md`
§6 says why: the contract covers one book over one universe, so it excludes multi-sleeve blends
(that is `backtest/combine/`'s job) and anything needing an instrument outside the universe —
and, in event mode, anything needing the cross-section or a moving exit level. For those five,
`strategy.py` is a small `argparse` CLI whose module docstring states plainly that it is not a
drop-in and why, and which shells out to the real study script with the exact published flags.
Choosing Shape B is the correct answer for those rules; a Shape-A file that silently dropped
the gold leg or the cross-sectional gate would print a number that is not the strategy.

---

## Latest comparable strict-v2 baseline

G15 compares six retained strategies across Top 500, 750 and 1,000 on exactly the same
2012-01-02 → 2026-07-24 OOS window. The highest causal equity CAGR is Calm & Fresh on Top
1,000 at **26.5055% / 1.1196 / −42.6612%**; the highest causal equity Sharpe is Momentum
Low-Vol on Top 1,000 at **22.2557% / 1.2566 / −39.5377%**. MTF-RS is explicitly
`noncausal-research` because of its static sector fallback outside official PIT coverage.
All 18 artifacts use the final integrated generation and pass strict-v2 validation. Read the
[G15 matrix](../results/TOP_STRATEGIES_MATRIX.md) for every cell, provenance and posture label.

## The sixteen — retained 2017-2026 legacy catalog

The **fold-causal, research-selected walk-forward estimate** uses ten 12-month folds, with
parameters locked by train Sharpe before each fold opened, over **2017-01-02 → 2026-07-24**.
It uses PIT Nifty-500 with delisted names kept, a ≥ ₹1cr / 63-day turnover floor, Groww
itemised costs + 5 bps slippage, and ₹10 lakh capital. The folds are causal, but the research
program repeatedly inspected this window, so these are not blind or untouched holdout
results. The one fixed-mix diagnostic is labelled separately. Benchmarks are interleaved in
italics, because the benchmark is the bar.

| # | Folder | Shape | The rule in one line | **Fold-causal estimate CAGR** | **Sharpe** |
|---|---|:--:|---|---:|---:|
| 1 | [`momentum_low_volatility`](momentum_low_volatility) | A | 12-1 momentum ranked inside the calm half of the universe | **28.89%** | **1.44** |
| — | [`champion_blend_lowvol_gold`](champion_blend_lowvol_gold) | B | Fixed-mix diagnostic: 60% of the above + 40% GOLDBEES | **25.24% fixed research-selected comparator** | **1.77** |
| 3 | [`volatility_scaled_momentum`](volatility_scaled_momentum) | A | Top-N by 12-1 momentum, weighted 1/vol, capped at 15% | 23.20% | 1.12 |
| 4 | [`changepoint_momentum`](changepoint_momentum) | A | 12-1 momentum, standing aside from names in a 63-day regime break | 21.69% | 1.02 |
| 5 | [`classic_12_1_momentum`](classic_12_1_momentum) | A | Top-N by plain trailing total return, equal weight | 21.10% | 0.92 |
| — | *NIFTY500_MOM50_TRI buy & hold* | — | *a buyable momentum index fund* | *20.16%* | *1.01* |
| 6 | [`relative_strength_vs_index`](relative_strength_vs_index) | A | Top-N by trailing return with a reversal skip | 19.18% | 0.97 |
| 7 | [`fable15_regime_momentum`](fable15_regime_momentum) | A | Risk-adjusted 3m/6m momentum behind a 200-EMA trend gate | 19.05% | 0.93 |
| 8 | [`keep_winners_rotation`](keep_winners_rotation) | A | Keep top-ranked incumbents, refill the rest from the top | 18.48% | 0.97 |
| — | *NIFTY_MIDCAP150 buy & hold* | — | *the bar most rows here do not clear* | *17.70%* | *1.03* |
| 9 | [`gold_diversifier_overlay`](gold_diversifier_overlay) | B | The rotation book plus a walk-forward-chosen gold weight | 16.96% | 1.22 |
| 10 | [`calm_and_fresh_momentum`](calm_and_fresh_momentum) | A | The rotation score, bought fresh every month, no incumbency | 16.47% | 0.95 |
| — | ***NIFTY500 buy & hold*** | — | ***the bar*** | ***13.21%*** | ***0.86*** |
| 11 | [`weinstein_stage2_swing`](weinstein_stage2_swing) | B | Cross up a rising 150-SMA, outperforming, on volume | 6.47% | 0.70 |
| 12 | [`multi_timeframe_rs_swing`](multi_timeframe_rs_swing) | B | Timeframe alignment + RS percentile + top-k sectors | **15.42% bounded 2017-22** | **0.80** |
| 13 | [`kaufman_adaptive_swing`](kaufman_adaptive_swing) | B | Percentage swing chart: reverse `pct` off the last extreme | 3.46% | 0.27 |
| 14 | [`donchian_weekly_breakout`](donchian_weekly_breakout) | A | First fresh close above the N-day channel *and* the trend MA | **−9.60%** | **−0.32** |
| 15 | [`sector_rrg_bonus`](sector_rrg_bonus) | A | JdK RRG sector-quadrant bonus on top of risk-adjusted momentum | **28.98% bounded 2017-22** | **1.33** |
| 16 | [`bollinger_extreme_weekly`](bollinger_extreme_weekly) | A | Weekly close above the 55-week MA + 3.7σ, 25 fixed-rupee slots | **no comparable full-window estimate** | — |

**Three entries need a posture qualifier, and none is a bookkeeping gap.** The fixed 60/40
champion blend applies one hand-set mix across the whole window. Sector RRG and multi-timeframe
RS have bounded fold-causal estimates only through 2022-04-29, the end of verified official
sector history; neither is comparable to a full 2017-2026 row. The 19.05% on row 7 remains the
FABLE-15 port *without* the sector leg. The weekly Bollinger system's literal
fixed-rupee sizing does not fit the drop-in contract, so its driver needs a fold loop before a
walk-forward is possible; its full-period in-sample figure is 10.77% / 0.94, below the index.
All three folders state their evidence posture explicitly.

**Continuity migration note.** Historical `rerun3` rows for Keep-Winners, Kaufman, and
multi-timeframe RS restarted the book at annual fold boundaries. Their drivers now execute
continuously; the final-v2 Kaufman row and bounded multi-timeframe row above use that corrected
path. Weinstein Stage-2 now carries one continuous book across fold boundaries and implements
the literal moving-150-SMA exit. Its final-generation 2012-2026 strict-v2 results are Top
500 **3.7411% / 0.3341 / −41.2737%**, Top 750 **2.7481% / 0.2572 /
−50.6464%**, and Top 1,000 **4.6958% / 0.3772 / −48.8651%**. The old three-way
G14 row is retained only as a fixed-exit approximation. The current G15 matrix is published
separately because its six-family batch does not mix exit specifications.

**Four of the thirteen that do have a fold-causal estimate lose to NIFTY500, and one loses money.**
That is in the table on purpose. Rows 11-14 are kept because they are the honest measurement
of ideas that circulate with much larger figures attached — swing method 7 shows 24.35% pinned
against a 6.22% fold-causal estimate, the largest honesty gap in the repo, and the naive Donchian breakout is
gross-positive and eaten entirely by cost on ~1,300 trades.

**Row 8 also ships a live stack.** `keep_winners_rotation/production/` is the Dockerised
deployment of that rule, filed under the strategy it implements rather than off on its own.

---

## Running one

```bash
# one catalog, generated from the strategy files themselves
python3 backtest/run_strategy.py list

# validate all 11 native contracts and all 5 dedicated runners
python3 backtest/run_strategy.py validate all

# Shape A is recognized and routed to the unified pipeline
python3 backtest/run_strategy.py run momentum_low_volatility --validate-only

# the default: canonical top500, full period + walk-forward
python3 backtest/run_strategy.py run momentum_low_volatility

# every universe, both modes
python3 backtest/run_strategy.py run momentum_low_volatility \
    --universe all --mode both

# just the fold-causal walk-forward estimate
python3 backtest/run_strategy.py run momentum_low_volatility \
    --mode walkforward
```

```bash
# Shape B is recognized and routed to its authoritative dedicated runner.
# --help and --dry-run pass through unchanged.
python3 backtest/run_strategy.py run champion_blend_lowvol_gold --help
python3 backtest/run_strategy.py run gold_diversifier_overlay --dry-run
```

The older direct commands remain supported. The front door exists so users do not need to
know which shape a strategy uses and never receive a misleading missing-`META` error.

Results land in `backtest/outputs/dropin_<name>_<universe>/` (full period, in-sample) and
`backtest/outputs/dropin_<name>_<universe>_wf/` (fold-causal, research-selected walk-forward) for Shape A, and in the
study's own directory for Shape B. `webapp/runconfig.py::strategy_catalog` rescans
`backtest/outputs/` on every request, so a finished run is in the web app the next time the
page loads — there is no registration step.

**Quote the fold-causal estimate column, with its research-selection caveat.** The full-period column is one parameter set applied over the whole
history with knowledge of how it ended; it exists because it carries the trade list, the
exposure series and the itemised cost breakdown, which a stitched walk-forward curve cannot
show. It is not a forecast.

## Writing a new one

```bash
mkdir -p strategies/my_strat
cp strategies/_template.py strategies/my_strat/strategy.py
# edit META and build()
python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --validate-only
```

Nothing else has to be registered anywhere. Two guarantees come with the contract and cannot
be switched off: a strategy never sees data past its decision date (the engine asserts it at
runtime), and a decision at `t` executes at `t+1`.

## Caveats that apply to every row above

- **Ten annual folds is ten observations.** No Sharpe difference under ~0.15 is
  distinguishable from noise.
- **Current continuous-live drivers carry holdings and state across fold boundaries.** The
  explicitly labelled legacy-v1 or fold-restart diagnostic artifacts do not; their extra
  annual turnover is one reason they are not interchangeable with the final-v2 rows.
- **2014-2026 was a bull market**, and most of this was fitted inside it. The columbia AUDIT
  recommends a 0.2-0.35 Sharpe haircut for best-of-many-configs selection on top of everything
  reported.
- **The rank order inverts on older history.** The era study
  ([`../results/reports/ERA_STUDY_1999_2016.md`](../results/reports/ERA_STUDY_1999_2016.md)) ran the top rows
  with the same fold-causal process on 2000-2016: 12-1 momentum and the low-volatility screen show little-to-no edge over
  the index there, and `keep_winners_rotation` is the only rule that wins in both decades.
  Read the table above as "what won the last decade", not "what wins".
- **The fixed champion blend is a NAV-level combine, not a joint order replay.** Its sleeves
  drift between monthly rebalances and the combiner charges those scheduled trades; it does
  not claim or simulate daily constant-weight correction. The walk-forward gold overlay is a
  different, directly replayed study, so the two gold rows do not share one blanket cost caveat.
