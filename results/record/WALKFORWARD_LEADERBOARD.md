# Walk-forward leaderboard — every engine strategy, blind out-of-sample

> **ARCHIVED LEGACY-V1 RESEARCH — NOT CURRENTLY QUOTE-ELIGIBLE.** The canonical
> data and engine publication contract changed after these runs. As of 2026-08-10,
> no row below has both a verified v2 artifact manifest and the current data hash.
> Current publication status is machine-readable in `results/all_metrics.json`.

> **Looking for one table with every strategy in the repo?**
> [`MASTER_TABLE_ALL_STRATEGIES.md`](MASTER_TABLE_ALL_STRATEGIES.md) carries a CAGR
> row for **all 41 catalog entries** — including the skips, the negatives, the
> in-sample-only rows and the archived one — plus the ML experiments, the research
> leaps, the blends and the benchmarks, each labelled with its bias posture and its
> run directory. Coverage as of 2026-08-01 is **34/41 blind, 0 open**.
> This file remains the detailed record of how each blind family was run; the
> master table is the index over all of them.

> **Evidence boundary.** This is the detailed record of the retained legacy-v1
> walk-forward program. `_capatch` runs are narrow diagnostics, not the completed
> entity-aware engine-v2 rebuild. A fixed 40% gold blend is hindsight-weak;
> per-fold defensive-mix selection and a fully nested equity-plus-mix selection
> are different postures and must be labelled separately.

Generated 2026-07-27. Ranked by out-of-sample Sharpe.

Each number below is what a trader who knew nothing about the future would have
earned. Parameters for every 12-month test window were chosen using only data
that ended before that window opened, the winner was locked, the window was
traded, and the pieces were chain-linked into one curve. No parameter anywhere
in these curves was selected with knowledge of the period it trades.

Common protocol (identical across all four families, so the table compares
strategies rather than setups):

| | |
|---|---|
| Price panel | `data/pit/pit_nifty500_package/prices/dhan`, tail-spliced with `data/equities_csv` after 2026-04-24 |
| Universe | point-in-time Nifty 500 membership, ≥ ₹1 cr median turnover over 63 sessions |
| Train | expanding window from 2014-01-01 |
| Test | 12-month blind folds, 2017-01-01 → 2026-07-24 (10 folds) |
| Selection | highest train Sharpe |
| Costs | Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital |

The PIT panel matters more than it sounds. `data/equities_csv` holds only 375 of
the 500 Nifty 500 members alive in January 2014, and the 125 it is missing are
the *delisted* ones. Every number here is computed on a panel that keeps the
companies that went to zero.

---

Everything in this first half is measured **inside the Nifty 500**. The same
three momentum families run against the wider top-500 / 750 / 1000 liquidity
universes of the survivorship-free all-market database are in
[Widening the universe](#widening-the-universe--top-500--750--1000-on-the-all-market-database)
at the end of this file. That study covers 2018-2026 rather than 2017-2026, so
its rows are not directly comparable with the ones below.

## The table

Strategies and buy-and-hold benchmarks are interleaved deliberately — the
benchmark is the bar, not a footnote.

### Full blind window, 2017-01-02 → 2026-07-24

| Rank | Family | CAGR | **Sharpe** | MaxDD | Calmar | Fold hit rate |
|---:|---|---:|---:|---:|---:|---:|
| — | *NIFTY_MIDCAP150 buy & hold* | *17.70%* | ***1.03*** | *-44.2%* | *0.40* | — |
| 1 | Keep-Winners Rotation (`wf_rotate3`) | 18.48% | **0.97** | -37.6% | 0.49 | 9/10 |
| 2 | RAM-15 risk-adjusted momentum (`wf_ram15`) | 19.05% | **0.93** | -38.4% | 0.50 | 7/10 |
| 3 | Naive momentum, same protocol (`wf_momentum_pit`) | 21.10% | **0.92** | -51.6% | 0.41 | 9/10 |
| — | *NIFTY_SMALLCAP250 buy & hold* † | *17.48%* | *0.93* | *-46.3%* | *0.38* | — |
| — | *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | — |
| 4 | Bull-Score / Hitpicks V6 on PIT (`wf_hitpicks`) | 4.61% | **0.36** | -39.9% | 0.12 | 5/10 |

† NIFTY_SMALLCAP250 data begins 2019-01-14, so its row covers 2019-01-14 →
2026-07-24 — a 7.5-year window that skips the 2018 small-cap crash and is
therefore flattered relative to every other row in this block. It is shown for
completeness, not as a like-for-like comparison. Its sub-slice row below has
full coverage and is comparable.

### Sub-slice, 2020-07-01 → 2026-07-24

The post-COVID bull run, which is the window most of the repo's older full-period
backtests were run over.

| Family | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| *NIFTY_MIDCAP150 buy & hold* | *25.81%* | ***1.46*** | *-21.6%* | *1.19* |
| *NIFTY_SMALLCAP250 buy & hold* | *27.19%* | *1.40* | *-26.9%* | *1.01* |
| Naive momentum (`wf_momentum_pit`) | 33.66% | **1.27** | -31.9% | 1.05 |
| Keep-Winners Rotation (`wf_rotate3`) | 25.10% | **1.26** | **-21.3%** | **1.18** |
| RAM-15 (`wf_ram15`) | 29.19% | **1.25** | -32.4% | 0.90 |
| *NIFTY500 buy & hold* | *17.65%* | *1.20* | *-18.8%* | *0.94* |
| Bull-Score on PIT (`wf_hitpicks`) | 8.86% | **0.62** | -32.7% | 0.27 |

---

## What the table says

**No strategy in this repo beat mid-cap beta on a risk-adjusted basis.**
NIFTY_MIDCAP150 bought and held returns a 1.03 Sharpe over the blind window and
1.46 over the sub-slice; the best walk-forwarded strategy manages 0.97 and 1.26.
The three momentum families do beat it on raw CAGR (18–21% vs 17.7%) and
rotation does it with a materially smaller drawdown (-37.6% vs -44.2%), so they
are not worthless — but the honest summary is "roughly mid-cap beta, delivered
with more machinery", not "alpha". Against NIFTY500 the picture is better: all
three clear it on CAGR by 5-8 points at comparable drawdown.

**The complicated momentum score is not what earns the return.** Naive
cross-sectional momentum — rank by trailing return, take the top N, equal
weight — produces the *highest* blind CAGR of the four (21.10%). RAM-15's
risk-adjustment, trend gate and z-score blending buy no extra return; what they
buy is a 13-point smaller drawdown (-38.4% vs -51.6%), which is why RAM-15's
Sharpe edges ahead. Rotation's keep-winners rule buys a bit more of the same.
That is a real and defensible contribution, but it is a risk-control
contribution, not a return contribution, and it should be sold as such.

**The Bull-Score family's published numbers were the universe, not the
strategy.** `outputs/hitpicks_v6_full` reports 27.2% CAGR at a 1.53 Sharpe. Run
on a point-in-time universe with no curated list, the same rules return 4.61% at
a 0.36 Sharpe — worse than NIFTY500 buy-and-hold on every axis. See the caveat
below for exactly what changed.

---

## Per-family detail

### 1. Keep-Winners Rotation — `backtest/outputs/wf_rotate3/`

Blind OOS 18.48% CAGR / 0.97 Sharpe / -37.6% MaxDD. In-sample hindsight
reference 26.07% / 1.22 / -39.4%. Monthly rebalance.

Grid: `keep_rank ∈ {15,25,40} × max_keep ∈ {5,7} × book ∈ {10,15}` (12 combos).

**Parameter stability: perfect — the best in the study.** All 10 folds chose
`keep_rank=40, max_keep=5, book=10`, and that is also the hindsight winner over
the whole span. The walk-forward and the in-sample fit are literally the same
strategy, which means the entire 26.07% → 18.48% gap is *period*, not
curve-fitting: 2014-2016 was simply a better market than 2017-2026 for this
book. A family whose tuning never moves is a family whose tuning was never doing
much work — reassuring here, since it means there is nothing to overfit.

Fold returns: +32.5, -14.5, +13.9, +57.4, +33.4, +13.6, +40.9, +12.0, +0.7,
+3.3%. Nine of ten positive, and the two flat years (2025, 2026 YTD) are recent.

### 2. RAM-15 — `backtest/outputs/wf_ram15/`

Blind OOS 19.05% CAGR / 0.93 Sharpe / -38.4% MaxDD. In-sample reference 24.86% /
1.12 / -43.3%. Monthly rebalance. (Pre-existing run; re-reported here.)

Grid: `w6m ∈ {0.5,0.7,0.9} × n_hold ∈ {10,15,20}`.

**Parameter stability: moderate.** Three distinct combos across ten folds, and
they flip between two quite different books — `w6m=0.5, n_hold=20` (balanced
horizon blend, wide book) and `w6m=0.9, n_hold=10` (6-month momentum, tight
book). The flip is not random drift: folds 1-4 favour the wide book, folds 5-10
mostly favour the tight one, so it reads as a genuine regime shift rather than
noise chasing. Still, this is the least stable of the three surviving families,
and its 7/10 fold hit rate is the weakest of them.

### 3. Naive momentum, same protocol — `backtest/outputs/wf_momentum_pit/`

Blind OOS 21.10% CAGR / 0.92 Sharpe / **-51.6% MaxDD**. In-sample reference
28.38% / 1.07 / -48.6%. Monthly rebalance.

Grid: `lookback ∈ {63,126,252} × top_n ∈ {10,15,25}`.

**This run is new and it supersedes the headline from `wf_momentum_full`.** That
earlier run reports 5.22% CAGR at a 0.34 Sharpe, and it is easy to read as "the
naive baseline is broken". It is not: `walkforward.py` reads the engine's parquet
store, which starts in 2020, so after a two-year train window its stitched curve
covers only 2022-06 → 2026-07, in 6-month rather than 12-month folds. Over that
same 2022-06 → 2026-07 window NIFTY500 itself only compounded at 12.46%. The
5.22% was a window, not a verdict. Re-run on the shared protocol, naive momentum
is the *highest-CAGR* family in the study.

The catch is the drawdown: -51.6%, the worst of the four and 13 points worse
than RAM-15. This is precisely the hole the risk-adjusted families were built to
fill, and the comparison shows they do fill it.

**Parameter stability: two regimes, clean break.** Folds 1-5 (2017-2021) chose
`lookback=126, top_n=25`; folds 6-10 (2022-2026) chose `lookback=252, top_n=10`.
No oscillation within either regime.

For contrast, the older `wf_momentum_full` chose 5 distinct combos across 9
folds and flipped lookback between 63 and 252 three times — genuine instability,
and another reason to prefer the new run as the family's representative number.

### 4. Bull-Score / Hitpicks V6 — `backtest/outputs/wf_hitpicks/`

Blind OOS 4.61% CAGR / 0.36 Sharpe / -39.9% MaxDD. In-sample reference 11.67% /
0.72 / -35.0%. Weekly rebalance so the stop-loss checks can fire; picks refresh
monthly.

Grid: `min_score ∈ {6,7,8} × n_sectors_allowed ∈ {8,10,12}`.

**Parameter stability: high.** All 10 folds chose `min_score=8`; the sector gate
went 8 for the first two folds and 10 for the remaining eight. Stability is not
worth much when the thing being stably selected does not work.

Fold returns: +27.8, -25.7, -4.7, +28.3, +42.8, -7.8, +25.1, +3.6, -14.2, -9.3%.
Five of ten positive, and four of the last five folds are negative.

Note the sector gate never chose its widest setting (`n_sectors_allowed=12`,
which with 11 classified sectors turns the gate off entirely). The gate does
earn its place inside this strategy — the strategy just does not clear the bar
regardless.

#### The caveat that explains the gap to `hitpicks_v6_full`

`strategies/hitpicks/data/universe.csv` is a curated 264-name list of companies
that are alive and interesting **today**. Backtesting a stock picker against it
lets the picker choose only from names already known to have survived to 2026 —
the exact survivorship bias the PIT package exists to remove. Only 229 of those
264 names are even in the PIT universe. So this run drops the curated filter and
uses the same PIT panel as the other three families.

`outputs/hitpicks_v6_full` (27.2% CAGR, 1.53 Sharpe, 2020-06 onward, curated
universe, in-sample) and this run are **not comparable**, and the difference
between them is the honest measure of how much that curated list was worth.
Three things change at once — universe, period, and blind-vs-in-sample — so the
gap should not be attributed entirely to survivorship. But the direction is
unambiguous and the magnitude is large.

Two further disclosures on this run:

- The sector gate needs a sector for every PIT name including the delisted ones.
  The PIT package's `sector_map.csv` covers all 1075 symbols but leaves 348
  unclassified; those are filled where possible from
  `strategies/fable15/engine/sectors_final.parquet` and the two vocabularies are
  normalised onto one. 255 names — almost all delisted — still have none.
- Those unclassified names **bypass** the sector gate rather than being dropped
  by it. Dropping them would quietly delete the dead companies again. Letting
  them through only ever makes the gate weaker, so it cannot flatter the result.
  It does mean the gate binds more in later years: unclassified names are 23% of
  the eligible universe in 2016 and 0% by 2026. The full series is in
  `sector_coverage` in that run's `summary.json`.

---

## The one family without a blind number

`donchian20_above200` — the engine's event-mode reference strategy — has no
walk-forward here, and building one would not tell us anything.

It is not structurally impossible: it would need an event-mode harness
(`run_event_backtest` + `generate_signals`) rather than the portfolio-mode one
these four share, plus signal caching keyed on the geometry parameters. Perhaps
an hour of work.

The reason to skip it is that its *in-sample, full-hindsight* result over
2020-06 → 2026-07 is already **-3.23% CAGR at a -0.03 Sharpe and -56.7%
drawdown**, on 1300 trades with a 0.99 profit factor — it grosses +4.95% and
gives all of it and more to costs (39.3% of capital). A walk-forward can only
be worse than the hindsight fit. There is no parameter setting to discover here;
the strategy is a demonstration of the event harness, not a research candidate.
If a blind number is wanted for completeness, say so and it is an hour's work —
but it will be a negative number.

---

## How to reproduce

```bash
cd backtest
python3 wf_rotate3.py      --out outputs/wf_rotate3       # ~60s
python3 wf_hitpicks.py     --out outputs/wf_hitpicks      # ~80s
python3 wf_momentum_pit.py --out outputs/wf_momentum_pit  # ~50s
python3 wf_ram15.py        --out outputs/wf_ram15

# reports
cd ..
for r in wf_rotate3 wf_hitpicks wf_momentum_pit wf_ram15; do
  python3 results/app/visualiser/plot_report.py backtest/outputs/$r \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
```

Benchmark buy-and-hold figures were computed from `data/indices/*.csv` with
`engine.performance_metrics`, over the exact start and end dates of the
strategy curve they sit beside.

## Shared caveats

- **Fold boundaries cost money that a live trader would not have paid.** Every
  fold's backtest starts flat, so the book is rebuilt from cash each January
  rather than carried across. That is roughly one extra full-book round trip per
  year charged against these curves. All four families are treated identically,
  so the ranking is unaffected, but each absolute CAGR is a touch pessimistic.
- **Selection is by train Sharpe only.** A different selection metric would pick
  different parameters; `--select-by calmar` and `--select-by cagr_pct` are
  supported on all four scripts if someone wants to check how load-bearing that
  choice is.
- **One panel, one country, one decade.** Ten non-overlapping annual folds is
  ten observations. A 0.05 Sharpe difference between the top three families is
  not distinguishable from noise at that sample size — treat rows 1-3 of the
  main table as a tie, and note that the tie includes the naive baseline.
- **Feature windows are truncated** to a trailing 750 sessions (rotation) or 400
  (bull score) so per-date features can be cached across folds. For rotation
  this was verified to reproduce the untruncated
  `ported_strategies.py::_rotate3_score` exactly on sampled dates. Each script's
  module docstring lists its deviations in full.

## Files

| Run | Directory | Script |
|---|---|---|
| Keep-Winners Rotation | `backtest/outputs/wf_rotate3/` | `backtest/wf_rotate3.py` |
| Bull-Score on PIT | `backtest/outputs/wf_hitpicks/` | `backtest/wf_hitpicks.py` |
| Naive momentum (shared protocol) | `backtest/outputs/wf_momentum_pit/` | `backtest/wf_momentum_pit.py` |
| RAM-15 | `backtest/outputs/wf_ram15/` | `backtest/wf_ram15.py` |
| Naive momentum (superseded, 2022-06 start) | `backtest/outputs/wf_momentum_full/` | `backtest/walkforward.py` |

Each run directory holds `summary.json`, `equity_curve.csv`, `folds.csv`,
`config.json`, `full_period_reference_curve.csv` and a `report/` with charts and
`report.html`.

---

# Addendum — Regime-Switching Crash Hedge (`wf_regime_stack`)

Added 2026-07-27. Same protocol as everything above (PIT panel, expanding train
from 2014, ten 12-month blind folds, selection by train Sharpe, Groww costs +
5 bps slippage), so this row is comparable with the main table.

**The strategy.** Keep-Winners Rotation in normal markets; gold / long-gilt /
silver ETFs plus cash when the regime turns risk-OFF; an optional
mean-reversion leg that buys equities back at the panic low. Risk-OFF fires when
NIFTY500 closes below its 200DMA *and* breadth (share of eligible PIT members
above their own 200DMA) drops under `breadth_off`; it clears when the index
recovers its 200DMA *or* breadth passes `breadth_off + 0.15`. Grid:
`breadth_off ∈ {0.25,0.35} × gold_w ∈ {0.4,0.6} × mr_dd ∈ {20,30}% ×
mr_frac ∈ {0.0,0.5}` — 16 combos. `mr_frac = 0` disables the mean-reversion leg,
so the walk-forward was free to reject it.

The equity sleeve is **frozen** at `wf_rotate3`'s walk-forward winner
(`keep_rank=40, max_keep=5, book=10`) and is not retuned here; only the four
overlay knobs are searched. Rebalance is weekly so a regime can be caught
mid-month; the equity sleeve's *names* still refresh monthly.

## The result

| Run | Selection | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---|---:|---:|---:|---:|
| Keep-Winners Rotation, monthly (`wf_rotate3`) | blind | 18.48% | **0.97** | -37.6% | 0.49 |
| Same book, weekly, overlay disabled — **the control** | blind | 19.56% | **0.97** | -42.5% | 0.46 |
| **Regime stack** (`wf_regime_stack`) | blind | **17.03%** | **0.93** | **-39.8%** | 0.43 |
| Regime stack, `gold_w=0.6, mr_dd=30, mr_frac=0.5` | *hindsight* | *18.59%* | *1.01* | *-31.9%* | *0.58* |
| …same, `mr_frac=0` | *hindsight* | *17.47%* | *0.96* | *-31.9%* | *0.55* |
| Full-period, single best combo | *in-sample* | *26.66%* | *1.33* | *-28.3%* | *0.94* |

**Blind, the crash hedge loses on every axis.** 17.03% / 0.93 / -39.8% against
the rotation book's 18.48% / 0.97 / -37.6%. It does not even reduce drawdown,
which is the one thing a crash hedge is bought for.

## Why the comparison needs a control

Moving from monthly to weekly rebalancing is not neutral — it changes the equity
sleeve substantially on its own (+1.1 points of CAGR, +5 points of drawdown),
and it shifts the name-refresh date from month-end to the first weekly
rebalance of the month. Those are two changes that have nothing to do with the
regime switch. So the overlay's real contribution is measured against the
**weekly control**: the identical book with the switch disabled
(`breadth_off=0.01`, which never fires).

Against that control the overlay costs **2.5 points of CAGR and 0.04 Sharpe**,
and buys back **2.7 points of drawdown**. In the four years the switch never
activated (2017, 2021, 2023, 2024) the two curves are identical to the decimal,
which is the implementation check that the attribution below is real.

### Year by year (percent), and what the overlay did

| Year | rotate3 monthly | weekly control | regime stack | overlay effect |
|---|---:|---:|---:|---:|
| 2017 | 32.5 | 43.9 | 43.9 | 0.0 |
| 2018 | -14.5 | -14.8 | -17.1 | **-2.2** |
| 2019 | 13.9 | 19.6 | 3.5 | **-16.1** |
| 2020 | 57.4 | 39.6 | 39.2 | -0.4 |
| 2021 | 33.4 | 52.2 | 52.2 | 0.0 |
| 2022 | 13.6 | -0.2 | -7.7 | **-7.6** |
| 2023 | 40.9 | 58.0 | 58.0 | 0.0 |
| 2024 | 12.0 | 27.2 | 27.2 | 0.0 |
| 2025 | 0.7 | -9.4 | 1.3 | **+10.7** |
| 2026 YTD | 3.3 | -2.6 | -8.7 | **-6.0** |

The switch activated in six years and **helped in exactly one**. 2025 is a real
save: gold returned +71.8% and silver +157.3% that year, the switch was risk-OFF
from mid-January to early May, and it turned the control's -9.4% into +1.3% —
the same shape as EQ-STACK's 2025 rescue. But 2019 (-16.1 points) and 2022
(-7.6) more than gave it back. Both were whipsaws: the index dipped under its
200DMA with weak breadth, the book went defensive, and equities recovered while
it sat in gold and cash.

**2018 is the damning one.** The 2018 small/mid-cap bear is the textbook case for
a crash hedge, the switch was risk-OFF for 68 sessions of it, and the hedged book
still finished 2.2 points *worse* than the unhedged one. Gold returned 6.7% in
2018 and the defensive book was 60% cash at 0%.

### Risk-OFF episodes, blind OOS

Sessions spent risk-OFF, by month, under each fold's own chosen parameters —
14.3% of all OOS sessions (339 of 2,369):

- **2018:** Jun (3), Jul (7), Sep (5), Oct (21), Nov (20), Dec (12)
- **2019:** Jan (4), Feb (20), Mar (2), Aug (7), Sep (13)
- **2020 (Covid):** Mar (14), Apr (18), May (19), Jun (22), Jul (2)
- **2022:** May (17), Jun (22), Jul (20)
- **2025:** Jan (6), Feb (20), Mar (19), Apr (19), May (6)
- **2026:** Mar (11), Apr (10)

Covid is caught late and left late. Risk-OFF starts around 10 March 2020, by
which point the index had already fallen roughly 12%, and it does not clear
until July — well after the rebound began.

## Did buying the panic earn its place?

**All ten folds chose `mr_frac = 0.5`,** so the walk-forward always wanted the
mean-reversion leg. It fired exactly once in the whole blind window: March–July
2020. Every other risk-OFF episode was too shallow or never got RSI under 30.

Holding the rest of the overlay fixed, the leg is worth **+13.7 points in 2020
and nothing in any other year** (58.0% vs 44.3%; 18.59% vs 17.47% CAGR
stitched). That is a genuinely large effect resting on a single observation.

It also shows how the choice can go wrong. Fold 4 — the Covid fold — was the one
fold that picked `mr_dd = 20` instead of 30, i.e. buy the panic after a 20%
drawdown rather than 30%. It re-entered equities in the second week of March
2020 and ate the rest of the crash: 2020 came in at **+39.2%** blind, versus
**+58.0%** for the same strategy with `mr_dd = 30`. The walk-forward picked the
aggressive threshold for the one year it mattered, and it cost 19 points.

## Parameter stability

Three distinct combos across ten folds. `breadth_off = 0.25` and
`mr_frac = 0.5` in all ten; `gold_w` was 0.6 in nine folds and 0.4 in the Covid
fold; `mr_dd` was 30 in eight and 20 in two (including Covid). Stable enough —
the failure here is not parameter thrash.

**The failure is that train Sharpe systematically preferred the overlay.** In
nine of the ten training windows the best overlay combo beat the no-overlay
control on train Sharpe (2.01 vs 1.83, 2.08 vs 1.94, 1.61 vs 1.50, 1.50 vs 1.51,
1.56 vs 1.43, 1.64 vs 1.52, 1.45 vs 1.39, 1.59 vs 1.51, 1.54 vs 1.48, 1.44 vs
1.33 — fold 4 is the single exception). The overlay then lost money
out-of-sample in five of the six windows where it activated. Note the control's
`breadth_off=0.01` is not a point in the search grid, so this is a comparison
across two runs rather than something the selector itself chose between; it
still shows what the selector was being told. An in-sample-Sharpe selector will buy a crash hedge
every time, because inside a long training window the hedge's cost is diluted
across many quiet years while its rare payoffs are fully counted.

## Honesty notes

- **Cash earns 0%.** The defensive book holds 20% cash by construction and 40–60%
  before the gilt sleeve exists. A liquid fund would have paid roughly 6%/yr, so
  a fair version of this strategy earns perhaps 0.5–1.0 points/yr more than
  reported. That is not enough to close a 2.5-point gap, but the direction is
  in the strategy's favour and it should be stated.
- **The defensive sleeves join late.** GOLDBEES is tradable from 2013-01-28,
  LTGILTBEES only from 2019-11-28 and SILVERBEES only from 2022-03-07 (each is
  first date + 20 sessions). The 2018 and 2019 episodes were gold-and-cash only;
  the three-sleeve book the grid describes has existed since 2022, so its
  diversification rests on about four years of evidence.
- **Weekly rebalancing pays drift turnover** the monthly benchmark does not, and
  it is charged here in full. That cost is inside the weekly control too, which
  is why the control is the right comparison.
- **Ten annual folds contain three crashes.** The 0.93-vs-0.97 Sharpe gap is not
  distinguishable from noise, and neither is the hindsight combo's 1.01.
- The defensive ETFs are traded as ordinary NSE symbols under the same Groww
  delivery cost model. Their dates were verified to be a strict subset of the
  equity trading calendar with no interior holes, so adding them leaves the
  session grid of every other run in this repo unchanged.

## Verdict

**The regime overlay does not earn its place under blind selection.** Reported
as the headline number it is 17.03% / 0.93 / -39.8%, worse than doing nothing on
all three axes. The concept is not obviously dead — with `gold_w=0.6` and
`mr_dd=30` held fixed it produces a 1.01 Sharpe at a **-31.9%** drawdown, the
smallest in this study, and 2025 shows the metals sleeve can genuinely rescue a
bad equity year. But those parameters were chosen after seeing the answer, the
Sharpe edge over doing nothing is inside the noise, and the walk-forward that
was supposed to find them blind found the ones that lost money instead.

If this is pursued further, the thing to change is the **selector**, not the
strategy: train Sharpe over an expanding window is structurally biased toward
buying insurance, and something like train Calmar or crash-window-conditional
selection would be a more honest test of a crash hedge.

## Reproduce

```bash
cd backtest
python3 studies/wf_regime_stack.py --out outputs/wf_regime_stack                      # ~125s

# the control: identical book, switch disabled
python3 studies/wf_regime_stack.py --grid "breadth_off=0.01;gold_w=0.4;mr_dd=20;mr_frac=0.0" \
  --no-full-reference --out outputs/wf_regime_stack/control

# mean-reversion ablation (hindsight parameters, labelled as such)
for f in 0.0 0.5; do
  python3 studies/wf_regime_stack.py --grid "breadth_off=0.25;gold_w=0.6;mr_dd=30;mr_frac=$f" \
    --no-full-reference --out "outputs/wf_regime_stack/ablation_mrfrac$f"
done

cd ..
python3 results/app/visualiser/plot_report.py backtest/outputs/wf_regime_stack \
  --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
```

| Artefact | Path |
|---|---|
| Script | `backtest/studies/wf_regime_stack.py` |
| Blind run | `backtest/outputs/wf_regime_stack/` (`summary.json`, `folds.csv`, `regime_series.csv`, `report/`) |
| Control + ablations | `backtest/outputs/wf_regime_stack/{control,ablation_mrfrac0.0,ablation_mrfrac0.5}/` |
| Cross-run tables | `backtest/outputs/wf_regime_stack/comparison_{metrics,yearly}.csv` |

---

# Addendum — Tier-2 / Tier-3 families (`wf_relative_strength`, `wf_calm_fresh`, `wf_gold_overlay`, `wf_mtf_trend`)

Added 2026-07-27. Same protocol as everything above — PIT panel, expanding train
from 2014, ten 12-month blind folds to 2026-07-24, selection by train Sharpe,
Groww costs + 5 bps slippage, ₹1 cr turnover filter, monthly rebalance — so
every row below is directly comparable with the main table.

These four scripts share one driver, `backtest/wf_family.py`, rather than each
carrying its own copy of the fold loop. The protocol constants are imported from
`wf_ram15`, so a family cannot silently drift onto a different setup and then be
compared as if it had not.

## The full leaderboard, all nine families

### Full blind window, 2017-01-02 → 2026-07-24

| Rank | Family | CAGR | **Sharpe** | MaxDD | Calmar | Fold hit rate |
|---:|---|---:|---:|---:|---:|---:|
| **1** | **Gold-overlay rotation (`wf_gold_overlay`)** | 16.96% | **1.22** | **-25.5%** | **0.66** | 9/10 |
| — | *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.03* | *-44.2%* | *0.40* | — |
| 2 | Relative strength / CSMOM (`wf_relative_strength`) | 19.18% | **0.97** | -44.7% | 0.43 | 9/10 |
| 3 | Keep-Winners Rotation (`wf_rotate3`) | 18.48% | **0.97** | -37.6% | 0.49 | 9/10 |
| 4 | Calm-Momentum, fresh top-N (`wf_calm_fresh`) | 16.45% | **0.95** | -38.3% | 0.43 | 9/10 |
| 5 | RAM-15 risk-adjusted momentum (`wf_ram15`) | 19.05% | **0.93** | -38.4% | 0.50 | 7/10 |
| 6 | Regime-switching crash hedge (`wf_regime_stack`) | 17.03% | **0.93** | -39.8% | 0.43 | — |
| — | *NIFTY_SMALLCAP250 buy & hold* † | *17.48%* | *0.93* | *-46.3%* | *0.38* | — |
| 7 | Naive momentum (`wf_momentum_pit`) | **21.10%** | **0.92** | -51.6% | 0.41 | 9/10 |
| — | *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | — |
| 8 | Multi-timeframe trend / S6 (`wf_mtf_trend`) | 13.84% | **0.70** | -56.5% | 0.24 | 7/10 |
| 9 | Bull-Score / Hitpicks V6 (`wf_hitpicks`) | 4.61% | **0.36** | -39.9% | 0.12 | 5/10 |

† See the footnote in the main table: the small-cap index series begins
2019-01-14, so its row skips the 2018 small-cap crash and is flattered.

### Sub-slice, 2020-07-01 → 2026-07-24

| Family | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| Calm-Momentum, fresh top-N (`wf_calm_fresh`) | 28.03% | **1.54** | **-17.5%** | **1.60** |
| Gold-overlay rotation (`wf_gold_overlay`) | 21.15% | **1.51** | **-14.3%** | 1.47 |
| *NIFTY_MIDCAP150 buy & hold* | *25.81%* | *1.46* | *-21.6%* | *1.19* |
| *NIFTY_SMALLCAP250 buy & hold* | *27.19%* | *1.40* | *-26.9%* | *1.01* |
| Relative strength / CSMOM (`wf_relative_strength`) | 29.64% | **1.36** | -23.6% | 1.26 |
| Naive momentum (`wf_momentum_pit`) | **33.66%** | **1.27** | -31.9% | 1.05 |
| Keep-Winners Rotation (`wf_rotate3`) | 25.10% | **1.26** | -21.3% | 1.18 |
| RAM-15 (`wf_ram15`) | 29.19% | **1.25** | -32.4% | 0.90 |
| *NIFTY500 buy & hold* | *17.65%* | *1.20* | *-18.8%* | *0.94* |
| Multi-timeframe trend / S6 (`wf_mtf_trend`) | 26.03% | **1.15** | -25.5% | 1.02 |
| Bull-Score on PIT (`wf_hitpicks`) | 8.86% | **0.62** | -32.7% | 0.27 |

## What survives blind testing

The main table's verdict — "no strategy in this repo beat mid-cap beta on a
risk-adjusted basis" — **no longer holds, and the thing that broke it is not a
stock-selection idea.** Adding a static gold sleeve to the existing rotation book
produces a 1.22 blind Sharpe against mid-cap's 1.03, at a drawdown 19 points
smaller. Every equity-selection family added here still fails to clear mid-cap
beta on Sharpe.

Of the four new families:

- **Gold overlay: survives, and wins the study.** Detail below — it is the one
  result here that changes what the repo should conclude.
- **Relative strength (CSMOM): survives, ties the Tier-1 trio.** 19.18% / 0.97
  is statistically the same result as rotation (18.48% / 0.97) and RAM-15
  (19.05% / 0.93), and it is the *simplest* strategy in the study: rank on one
  trailing return, hold 50 names, no gate, no risk adjustment, no keep rule. It
  earns its CAGR with a -44.7% drawdown, worse than either.
- **Calm-Momentum fresh top-N: survives, but it is the weaker half of
  `wf_rotate3`.** It matters mainly for what it proves about the keep-winners
  rule (below).
- **Multi-timeframe trend (S6): fails.** 13.84% / 0.70 / -56.5% is the worst
  drawdown in the entire study and the only new family that loses to NIFTY500
  buy-and-hold on Sharpe.

The most uncomfortable reading of the whole table is unchanged and now has more
support: **the ranking signal barely matters.** Naive momentum, CSMOM, RAM-15
and rotation all land between 0.92 and 0.97 blind Sharpe and 18.5–21.1% CAGR
despite completely different scores. What separates them is drawdown control,
and the largest single improvement in drawdown available anywhere in this repo
came from holding a second asset class, not from a better stock score.

---

## 1. Relative strength / CSMOM — `backtest/outputs/wf_relative_strength/`

Blind OOS **19.18% CAGR / 0.97 Sharpe / -44.7% MaxDD**, 9/10 folds positive.
In-sample hindsight reference 23.82% / 1.12 / -45.7%. Monthly rebalance.

Grid: `lookback ∈ {126,252} × skip_recent ∈ {0,21} × top_n ∈ {25,50}`
(8 combos). Models `strategies/columbia/code/sleeves.py::csmom_rank`, whose
score is `close.shift(skip) / close.shift(lookback) - 1` — the Jegadeesh-Titman
12-1 at `252/21`.

This differs from `wf_momentum_pit` in two ways that matter: there is **no
positive-return filter** (a long-only momentum index holds its top names
whatever the sign, and hiding that would hide the drawdown), and the books are
wider (25/50 rather than 10/15/25).

**Parameter stability: high.** Two distinct combos across ten folds. Folds 1-8
chose `lookback=126, skip=21, top_n=50`; folds 9-10 switched to
`lookback=252, skip=0`. `top_n=50` in all ten — the walk-forward never wanted
the tighter book.

**The 12-1 skip is not free.** Eight of ten folds wanted the skip at the 126-day
horizon, but the hindsight winner over the whole span is `lookback=252, skip=0`
— i.e. plain 12-month momentum with no skip. The blind and in-sample answers
disagree about the one parameter the academic literature is most confident
about, which is worth knowing before anyone treats the skip as settled.

Fold returns: +46.8, -15.9, +1.1, +25.4, +57.1, +4.9, +57.2, +8.4, +4.4, +16.5%.

## 2. Calm-Momentum, fresh top-N — `backtest/outputs/wf_calm_fresh/`

Blind OOS **16.45% CAGR / 0.95 Sharpe / -38.3% MaxDD**, 9/10 folds positive.
In-sample reference 22.71% / 1.26 / -36.3%. Monthly rebalance.

Grid: `n ∈ {10,20,30} × gate_strict ∈ {true,false}` (6 combos). The score is
`wf_rotate3::rotate3_score`, **imported rather than copied**, and the run asserts
on six sampled dates that the strict variant reproduces it name-for-name and
value-for-value (`--verify-rotate3`, on by default).

### What the keep-winners rule is worth

This run exists to separate `wf_rotate3`'s two hypotheses — the score, and the
keep-winners book rule. The clean ablation holds the book width and the gate
fixed at rotation's own frozen winner and removes only the keep rule:

| Book | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| Keep-winners `keep_rank=40, max_keep=5, book=10` (`wf_rotate3`) | 18.48% | 0.97 | -37.6% |
| Fresh top-10, same score, same gate (`ablation_n10_strict`) | 16.22% | 0.87 | -37.6% |

**The keep-winners rule is worth +2.3 points of CAGR and +0.10 Sharpe at an
identical drawdown.** That is the clearest evidence in this repo that a specific
piece of portfolio machinery earns its place — and note that it earns it through
*return*, by not selling winners into turnover costs, rather than through risk
control. It is also the only such result here: every other overlay tested
(regime switch, sector gate, monthly trend leg) either did nothing or cost money.

### The 52-week-high gate

`gate_strict` split 4 loose / 6 strict across the ten folds, with the loose
setting concentrated in folds 1-3 and 5 (2017-2021) and strict from fold 6 on.
The hindsight winner is strict. The leg is doing real work but the walk-forward
is genuinely unsure about it, which is the honest summary.

**Best sub-slice risk-adjusted number in the study**: 28.03% / **1.54** /
**-17.5%**, ahead of mid-cap's 1.46. On the full blind window it is only 0.95,
so this is a post-2020 result and should not be sold as more.

## 3. Gold overlay — `backtest/outputs/wf_gold_overlay/`

Blind OOS **16.96% CAGR / 1.22 Sharpe / -25.5% MaxDD**, 9/10 folds positive.
In-sample reference 21.40% / 1.48 / -25.7%. Monthly rebalance.

Grid: `gold_w ∈ {0.0, 0.2, 0.3, 0.4}`. Equity sleeve **frozen** at `wf_rotate3`'s
walk-forward winner (`keep_rank=40, max_keep=5, book=10`) — all ten of its folds
chose that combo, so freezing it costs nothing and makes the gold weight the only
thing being tuned. GOLDBEES is held at a constant weight and rebalanced back to
it monthly. **There is no timing.**

**Implementation check:** the `gold_w=0.0` control reproduces `wf_rotate3`'s
blind curve exactly — 18.48% / 0.97 / -37.6%, to the decimal. The equity sleeve
here is provably the same book, so every difference below is the gold.

### The finding, stated plainly

**Blind selection chose gold > 0 in all ten folds** — `0.2, 0.2, 0.3, 0.4, 0.4,
0.4, 0.4, 0.4, 0.4, 0.4` — and it was right to. The result is the highest blind
Sharpe and the smallest blind drawdown in this entire study, and the only row
anywhere in it that beats NIFTY_MIDCAP150 buy-and-hold on risk-adjusted return.

The price is 1.5 points of CAGR (16.96% vs 18.48%).

### But it is diversification, not alpha, and the distinction is the whole story

GOLDBEES on its own over this exact window returned **17.34% CAGR at a 1.10
Sharpe with a -24.4% drawdown**, and its daily correlation with the equity book
is **0.028**. Mixing a 0.97-Sharpe book with an uncorrelated 1.10-Sharpe asset
*must* produce a higher Sharpe than either. Nothing here predicted anything. The
walk-forward tested a **weight**, not a signal, and the answer it found is the
one two-asset portfolio theory guarantees when both assets happen to be good.

So the honest claim is not "we found an edge". It is: **over 2017-2026, Indian
gold was an equity-grade asset that was uncorrelated with Indian equities, and
any book that ignored it was leaving free risk reduction on the table.** Whether
that persists is a bet on gold, and nobody knew in 2017 that gold would compound
at 17% in rupees.

### Is it just 2025?

No — and this is the check that makes the result worth reporting. Gold returned
+71.8% in 2025 and that single year is +21.1 points of the overlay's
outperformance. Cutting the curve off before it:

| Window | Book | CAGR | Sharpe | MaxDD |
|---|---|---:|---:|---:|
| 2017-01 → 2024-12 | overlay | 17.53% | **1.29** | **-25.5%** |
| 2017-01 → 2024-12 | control (no gold) | 21.86% | 1.10 | -37.6% |
| 2017-01 → 2026-07 | overlay | 16.96% | **1.22** | **-25.5%** |
| 2017-01 → 2026-07 | control (no gold) | 18.48% | 0.97 | -37.6% |

**The risk reduction is structural; the return rescue is 2025-specific.** Through
2024 the overlay already had a 0.19 Sharpe edge and a 12-point smaller drawdown,
while *costing* 4.3 points of CAGR. 2025 is what closed the return gap. Both
curves' worst drawdown is the same date (2020-03-23, Covid), where the overlay
lost -25.5% against the control's -37.6% — a 2020 effect, five years before
gold's big year.

### Year by year (percent)

| Year | control (no gold) | gold overlay | overlay effect | GOLDBEES |
|---|---:|---:|---:|---:|
| 2017 | 32.5 | 25.1 | -7.4 | 2.4 |
| 2018 | -14.5 | -11.0 | **+3.5** | 6.7 |
| 2019 | 13.9 | 15.5 | **+1.6** | 22.9 |
| 2020 | 57.4 | 43.7 | -13.7 | 27.0 |
| 2021 | 33.4 | 18.5 | -14.9 | -5.2 |
| 2022 | 13.6 | 13.4 | -0.2 | 12.8 |
| 2023 | 40.9 | 27.2 | -13.7 | 14.7 |
| 2024 | 12.0 | 15.2 | **+3.2** | 19.4 |
| 2025 | 0.7 | 21.8 | **+21.1** | 71.8 |
| 2026 YTD | 3.3 | 0.8 | -2.5 | 7.1 |

This is exactly the shape a permanent hedge should have: it bleeds in the good
years and pays in the bad ones. Note 2018 and 2025 — the two worst equity years
— are two of the four the overlay helped.

### The comparison that matters: this vs `wf_regime_stack`

Both runs allocate to gold. They reach opposite verdicts, on the same panel, the
same equity sleeve and the same protocol:

| Approach | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| No gold (`wf_rotate3` book) | 18.48% | 0.97 | -37.6% |
| Gold **always on**, weight chosen blind (`wf_gold_overlay`) | 16.96% | **1.22** | **-25.5%** |
| Gold **switched on by a regime signal** (`wf_regime_stack`) | 17.03% | 0.93 | -39.8% |

**The gold was never the problem. The switch was.** `wf_regime_stack`'s verdict
should be read as "the regime signal does not work", not "hedging does not work";
that addendum's own conclusion — that the thing to fix is the selector rather
than the strategy — is too generous to the design. Holding the hedge
unconditionally beats trying to time it by 0.29 Sharpe and 14 points of
drawdown, and it requires no signal at all.

### Caveats

- **One asset, one decade, one currency.** Ten annual folds is ten observations
  and the sleeve is a single ETF. The 1.22-vs-0.97 Sharpe gap is larger than the
  differences the main table calls noise, but it rests on gold's realised
  behaviour over one unusually good stretch for it.
- **The blind selector never chose `gold_w = 0`,** even in folds trained only on
  2014-2016. That is reassuring about stability, but it also means this run never
  demonstrates the selector *rejecting* gold, so we have not seen it behave in a
  world where gold is bad.
- **`gold_w = 0.4` is the grid edge.** Six of ten folds sat at the maximum
  allowed weight, so the walk-forward was still asking for more gold when the
  grid stopped it. The optimum is outside what was searched, and a wider grid
  would likely have gone further — into territory where this stops being an
  equity strategy at all.
- No currency hedging, no gold-lease/storage drag beyond what GOLDBEES' NAV
  already carries, and the ETF is traded under the same Groww delivery cost
  model as the equities.

## 4. Multi-timeframe trend / swing method S6 — `backtest/outputs/wf_mtf_trend/`

Blind OOS **13.84% CAGR / 0.70 Sharpe / -56.5% MaxDD**, 7/10 folds positive.
In-sample reference 17.77% / 0.87 / -47.4%. Monthly rebalance.

The filter: daily `close > SMA50 > SMA200`, weekly `close > 30-week SMA`, and
optionally monthly `close > 10-month SMA`. Qualifiers are ranked by 126-session
return and the top `top_n` held equal weight; a short book holds cash.
Grid: `top_n ∈ {20,40} × require_monthly_up ∈ {true,false}` (4 combos).

**This family fails, and it fails in the way trend filters fail.** It is the only
new family below NIFTY500 buy-and-hold on Sharpe, and its -56.5% drawdown is the
worst number in the study — worse even than naive momentum's -51.6%. Ranking the
*same universe* by the *same 126-day return* without the filter
(`wf_relative_strength`, `wf_momentum_pit`) returns 19.18% and 21.10%. The
three-timeframe filter costs 5-7 points of CAGR and adds 5-12 points of drawdown.
It is not a weaker version of momentum; it is actively harmful.

The mechanism is visible in the fold returns: +57.4, **-28.9**, +1.8, **-1.2**,
+64.2, +4.5, +51.6, +16.5, -4.8, +6.2%. The filter is fully invested at tops
(2017, 2021, 2023 are the study's best fold returns anywhere) and it exits after
the damage — 2018 is -28.9% against rotation's -14.5%, and 2020 is -1.2% against
rotation's +57.4%, because the filter sat out the recovery waiting for SMA50 to
cross back above SMA200.

**The `require_monthly_up` axis is not a real degree of freedom, and the run says
so.** All ten folds chose `true`, but that is meaningless: `close > SMA200` spans
~9.5 months and therefore very nearly implies `monthly close > 10-month SMA`. The
recorded diagnostic (`filter_breadth` in `summary.json`) shows the monthly leg
removes **0 names at the median**, at most 3, and binds at all on only **8.6% of
dates**. The effective grid was 2 combos, not 4, and the ten unanimous `true`
votes are the tie-break rule firing on identical curves, not a preference.

`top_n` went 20 for folds 1-7 and 40 for folds 8-10.

---

## Families deliberately NOT walk-forwarded, and why

Four more candidate families were considered and skipped. Each is skipped for a
reason that a blind test could not overturn, not for lack of time.

**LSTM / TFT deep-learning sleeves (`strategies/columbia`).** These were already
trained walk-forward in the columbia study — that is how the models were fit, on
expanding windows with held-out evaluation — and the verdict there is that they
are **net-negative after costs**. Re-running them through this harness would
change the universe filter and the cost model but not the finding, because the
finding is not about parameter selection: the models produce a gross signal whose
turnover eats more than the signal is worth. A walk-forward can only re-select
hyperparameters, and the failure is downstream of hyperparameters. Additionally
these are the only candidates whose retraining cost is measured in GPU-hours
rather than seconds, so the cost/information ratio is the worst on the list.

**Diluted TSMOM and MACD books.** Structurally these compound at roughly **5%
CAGR** — they are breadth-diluted, signal-averaged books that hold a small
position in every member rather than concentrating. More importantly they are
built for a **vol-targeting engine** that scales gross exposure up and down,
which this leaderboard's engine does not have: every family here is equal-weight
and fully invested. Running them on this harness would strip out the mechanism
that makes them work and then report the resulting number as the strategy's,
which would be a misleading comparison rather than a conservative one. If these
are wanted, the honest way is a vol-targeted harness, and that is a different
piece of work.

**Hitpicks / Bull-Score and the regime-switching crash hedge.** Already done —
`wf_hitpicks` (4.61% / 0.36) and `wf_regime_stack` (17.03% / 0.93) are in the
tables above. The gold-overlay run supersedes the *interpretation* of the second
one; see §3.

**`momentum-live` variants.** These call the same builders as families 1 and 2 —
the CSMOM ranker and the controlled-momentum score — with different packaging
(live scanner output formats, different refresh cadences). `wf_relative_strength`
and `wf_calm_fresh` already walk-forward the underlying hypotheses. Running the
variants would produce near-duplicate rows and invite double-counting a single
result as independent evidence.

---

## Reproduce

```bash
cd backtest
python3 wf_relative_strength.py --out outputs/wf_relative_strength  # ~35s
python3 wf_calm_fresh.py        --out outputs/wf_calm_fresh         # ~35s
python3 wf_gold_overlay.py      --out outputs/wf_gold_overlay       # ~30s
python3 wf_mtf_trend.py         --out outputs/wf_mtf_trend          # ~25s

# gold overlay controls: the pure book, and gold pinned at the grid maximum
python3 wf_gold_overlay.py --grid "gold_w=0.0" --no-full-reference \
  --out outputs/wf_gold_overlay/control_nogold
python3 wf_gold_overlay.py --grid "gold_w=0.4" --no-full-reference \
  --out outputs/wf_gold_overlay/fixed_gold0.4

# keep-winners ablation: rotation's frozen book with the keep rule removed
python3 wf_calm_fresh.py --grid "n=10;gate_strict=true" --no-full-reference \
  --no-verify-rotate3 --out outputs/wf_calm_fresh/ablation_n10_strict

# reports
cd ..
for r in wf_relative_strength wf_calm_fresh wf_gold_overlay wf_mtf_trend; do
  python3 results/app/visualiser/plot_report.py backtest/outputs/$r \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
```

| Run | Directory | Script |
|---|---|---|
| Relative strength / CSMOM | `backtest/outputs/wf_relative_strength/` | `backtest/wf_relative_strength.py` |
| Calm-Momentum fresh top-N | `backtest/outputs/wf_calm_fresh/` | `backtest/wf_calm_fresh.py` |
| Gold overlay | `backtest/outputs/wf_gold_overlay/` | `backtest/wf_gold_overlay.py` |
| Multi-timeframe trend | `backtest/outputs/wf_mtf_trend/` | `backtest/wf_mtf_trend.py` |
| Shared walk-forward driver | — | `backtest/wf_family.py` |

## Caveats specific to this addendum

- **Every shared caveat from the main table still applies**, in particular that
  fold boundaries charge one extra full-book round trip per year against these
  curves, and that ten annual folds is ten observations.
- **The four families here were specified as a batch and run once.** No grid was
  widened after seeing a result, and no family was dropped for producing a bad
  number — `wf_mtf_trend` is reported at 0.70 Sharpe rather than retuned. The two
  extra runs in the gold section (`control_nogold`, `fixed_gold0.4`) and the
  keep-winners ablation are single-combo reruns of grid points, labelled as
  controls, not searches.
- **`wf_gold_overlay` is the one place where a result should change behaviour**,
  and it is also the one place where the result is a bet on an asset rather than
  a measurement of a signal. Those two facts should be held together.

### Follow-up: closing the grid-edge caveat — `backtest/outputs/wf_gold_overlay_ext/`

The run above flagged that `gold_w = 0.4` was the grid maximum and six of ten
folds sat on it, so the optimum was outside what had been searched. Re-run with
the grid extended to `gold_w ∈ {0.0, 0.2, 0.3, 0.4, 0.5, 0.6}`:

Blind OOS **17.43% CAGR / 1.25 Sharpe / -25.5% MaxDD**, 9/10 folds positive.
Chosen weights: `0.2, 0.2, 0.3, 0.4, 0.4, 0.4, 0.4, 0.4, 0.5, 0.5`.

**The optimum is interior. Blind selection stopped at 0.5 and never once took
the new 0.6 edge**, so the caveat is closed rather than merely pushed outward.
Eight of ten folds still chose 0.4 or less; only 2025 and 2026 wanted more. The
hindsight winner over the whole span is also 0.5, not 0.6.

The full-span selection surface — what the selector is actually looking at — is
cleanly concave, with the Sharpe peak at 0.5 and a genuine turn-over above it:

| `gold_w` | CAGR | Sharpe | MaxDD | Calmar |
|---:|---:|---:|---:|---:|
| 0.0 | 26.07% | 1.222 | -39.4% | 0.66 |
| 0.2 | 23.92% | 1.362 | -32.8% | 0.73 |
| 0.3 | 22.71% | 1.430 | -29.3% | 0.78 |
| 0.4 | 21.40% | 1.482 | -25.7% | 0.83 |
| **0.5** | 20.00% | **1.498** | -22.1% | 0.91 |
| 0.6 | 18.51% | 1.458 | -20.4% | 0.91 |
| 0.7 | 16.93% | 1.353 | -21.5% | 0.79 |

(0.7 is outside the search grid and is shown only to confirm the surface keeps
falling. Note the *drawdown* keeps improving to 0.6 and only then reverses —
past ~0.5 the book is buying risk reduction with more return than it is worth.)

The extended run is identical to the original through 2024 — the first eight
folds choose the same weights — and differs only in 2025 (+27.5% vs +21.8%) and
2026 YTD (+0.1% vs +0.8%). It is the better representative number for the family
and it strengthens the finding slightly (1.25 vs 1.22 Sharpe), but it does not
change any conclusion above: the risk edge is still structural (both runs are
1.29 Sharpe / -25.5% through 2024-12, against the no-gold control's 1.10 /
-37.6%), and this is still a weight rather than a signal.

```bash
python3 wf_gold_overlay.py --grid "gold_w=0.0,0.2,0.3,0.4,0.5,0.6" \
  --out outputs/wf_gold_overlay_ext        # ~35s
```

---

# Widening the universe — top-500 / 750 / 1000 on the all-market database

_Added 2026-07-28. **Restated 2026-08-02 on the round-3 panel** — every number in
this section moved, because this section reads the all-market parquet and that is
the file the corporate-action repair rewrote. Old figures are carried in a `was`
column or parenthesised. Deltas:
[`../results/RERUN_DELTAS.md`](RERUN_DELTAS.md). Runs:
`backtest/outputs/wf_<family>_<universe>_rerun3/`._

> **The PIT sections of this document are untouched.** Everything above this line
> re-ran bit-identical — `wf_rotate3` 18.48% / 0.971, `wf_mom_lowvol` 28.89% /
> 1.438, `wf_gold_overlay` 16.96% / 1.221. The repair reaches the all-market panel,
> not the frozen PIT package.

The four families above are all measured inside the Nifty 500. The obvious
question is whether the momentum edge is bigger outside it — more small
names, more dispersion, more momentum to harvest — or whether widening the
net just buys drawdown and illiquidity. The survivorship-free all-market
database (`data/db/`) makes that testable for the first time: it keeps the
613 symbols that stopped trading, which is precisely the population a
microcap backtest on a survivor-only source silently deletes.

## Protocol

|  |  |
|---|---|
| Price panel | `data/db/all_market_adjusted.parquet` — the unadjusted all-market tape back-adjusted for the 707 curated corporate actions (`data/94-26 backtest data/pipeline/build_all_market_adjusted.py`, validated in `results/record/provenance/all_market_adjusted/REPORT.md`) |
| Universe | month-end liquidity bands from `db/all_market_universes.parquet`, forward-filled causally; **top500** = band top500, **top750** = + 501_750, **top1000** = + 751_1000. Non-ETF, EQ/BE only (baked into the bands file), ≥ ₹1 cr median turnover over 63 sessions on top |
| Train | expanding window from 2016-01-01 (the database starts there) |
| Test | 12-month blind folds, 2018-01-01 → 2026-07-24 (9 folds) |
| Selection | highest train Sharpe, locked before the window opens |
| Costs | Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital |
| Grids | identical to the Nifty-500 runs of the same family |

### The window caveat, stated once and meant throughout

The all-market database begins 2016-01-01, so this study trains from 2016 and
tests **2018-2026**. The Nifty-500 leaderboard above trains from 2014 and tests
**2017-2026**. Those are different windows, and 2017 was a strong year for
Indian mid- and small-caps, so the Nifty-500 rows are flattered relative to
everything in this section. **Do not read the nifty500 column as a like-for-like
comparison.** The `top500` column is the control that matters: it is the same
panel, the same window and the same code as `top750`/`top1000`, differing only
in how wide the net is thrown. Universe-width conclusions are drawn from that
column across, never from the nifty500 column.

## Blind out-of-sample, 2018-01-01 → 2026-07-24

| Family / universe | CAGR | **Sharpe** | MaxDD | Calmar ‡ | *was (CAGR / Sharpe)* |
|---|---:|---:|---:|---:|---:|
| *NIFTY500 buy & hold* | *10.92%* | ***0.71*** | *-38.3%* | *0.29* | *unchanged* |
| *NIFTY_MIDCAP150 buy & hold* | *14.16%* | ***0.83*** | *-44.2%* | *0.32* | *unchanged* |
| *NIFTY_SMALLCAP250 buy & hold* | *10.88%* | ***0.63*** | *-60.8%* | *0.18* | *unchanged* |
| *NIFTY_MICROCAP250 buy & hold* | *14.51%* | ***0.74*** | *-71.2%* | *0.20* | *unchanged* |
| Naive momentum — **top500** | 18.75% | **0.79** | -53.7% | 0.35 | *16.05% / 0.70* |
| Naive momentum — **top750** | 22.73% | **0.92** | -51.7% | 0.44 | *22.12% / 0.90* |
| Naive momentum — **top1000** | 10.83% | **0.53** | -65.4% | 0.17 | *11.41% / 0.55* |
| RAM-15 risk-adjusted momentum — **top500** | 15.72% | **0.74** | -47.9% | 0.33 | *17.03% / 0.78* |
| RAM-15 risk-adjusted momentum — **top750** | 11.80% | **0.60** | -51.4% | 0.23 | *12.89% / 0.64* |
| RAM-15 risk-adjusted momentum — **top1000** | 12.32% | **0.63** | -47.6% | 0.26 | *10.07% / 0.54* |
| **Keep-Winners Rotation — top500** | **21.98%** | **1.03** | **-38.9%** | **0.57** | *17.34% / 0.84* |
| **Keep-Winners Rotation — top750** | **21.44%** | **0.98** | **-39.4%** | **0.54** | *16.14% / 0.79* |
| **Keep-Winners Rotation — top1000** | **21.81%** | **0.98** | **-38.7%** | **0.56** | *20.40% / 0.93* |

‡ Calmar is recomputed here as CAGR / |MaxDD| from the two columns to its left,
because `RERUN_DELTAS.md` carries CAGR, Sharpe and MaxDD only. **Fold-hit counts
are dropped rather than carried**: the rerun record does not report them, and the
round-1 values would be stale.

Benchmarks are buy-and-hold price indices measured over the exact same dates.
NIFTY_MICROCAP250 is included because it is the honest bar for the widened
universes — beating NIFTY500 while trading microcaps proves nothing if plain
microcap beta did better.

Two readings worth taking before the detail. First, on **this** window the
momentum families do clear mid-cap beta on Sharpe, which they did not on the
2017-2026 window at the top of this file: NIFTY_MIDCAP150 returns 0.83 here
against 1.03 there, because 2018 was a mid-cap bear year and this study starts
in it. That is a statement about the window, not a new edge — read it as a
warning about how much these rankings move with the start date. Second, the
microcap index itself compounds at 14.5% with a 0.74 Sharpe and a **-71.2%**
drawdown; four of the nine strategy rows fail to beat even that Sharpe, and
they are trading the same population with more machinery and more turnover.

## The answer: does widening help?

| Family (CAGR / Sharpe / MaxDD) | top500 | top750 | top1000 | nifty500 † |
|---|---:|---:|---:|---:|
| Naive momentum | 18.8% / 0.79 / -54% | 22.7% / 0.92 / -52% | 10.8% / 0.53 / -65% | *21.1% / 0.92 / -52%* |
| RAM-15 risk-adjusted momentum | 15.7% / 0.74 / -48% | 11.8% / 0.60 / -51% | 12.3% / 0.63 / -48% | *19.1% / 0.93 / -38%* |
| **Keep-Winners Rotation** | **22.0% / 1.03 / -39%** | **21.4% / 0.98 / -39%** | **21.8% / 0.98 / -39%** | *18.5% / 0.97 / -38%* |

† different panel *and* different window (2017-2026, PIT Nifty 500 prices) —
shown for continuity with the table at the top of this file, not as a
controlled comparison. The nifty500 column is **unchanged** by the rerun.

**There is still no consistent direction, and the round-3 panel makes the point
more cleanly than the round-1 one did.** Widening helps naive momentum at top750
(+3.98 points of CAGR, +0.12 Sharpe over its own top500 control) and destroys it
at top1000 (−7.92 points, and a −65.4% drawdown). It hurts RAM-15 at top750
(−3.92 points) and recovers part of that at top1000, which is not a monotone
either. Three families, three different shapes, nine folds each: universe width is
not a lever with a reliable sign, and reporting only the family that went your way
would be selecting a result rather than finding one.

**What changed is the rotation row, and it sharpens the conclusion rather than
overturning it.** On the round-1 panel rotation read 17.34% / 16.14% / 20.40% —
a jagged line that invited a story about which width suited it. On repaired data
it is **21.98% / 21.44% / 21.81%: a spread of 0.54 points of CAGR and 0.05 of
Sharpe across a universe that doubles in size.** The jaggedness was
corporate-action noise. A rule that keeps its incumbents is close to *indifferent*
to how many names it is offered — which is the strongest form the "width is a bet
on your filter" claim has yet taken, because now one family is flat and the other
two are not. Rotation also now leads every other family at every width, and clears
its own nifty500 row (18.5%) at all three.

That the deltas run **both ways** is what makes this a data correction rather than
a flattering one: rotation gained 4.65 / 5.30 / 1.41 points at the three widths,
while RAM-15 top500 **lost 1.31** and — outside this table — CSMOM top750 **lost
3.08**.

Note the sign convention in the delta table below: max drawdown is negative,
so a **positive** ΔMaxDD means a shallower drawdown.

**What does generalise is the drawdown, and it explains the spread.** In the
deep band the families separate by how much junk their score lets in. Naive
momentum has no volatility control at all and takes **-65.4%** at top1000, 11.7
points worse than its own top500 run. The rotation score explicitly penalises
high realised vol, high ATR/price, wide Bollinger width and stretched
extension, and it takes **-38.7%** — its *smallest* drawdown of the three
universes, and the three sit within 0.7 points of each other. Those gates were
built as return filters; what this section shows is that their real job is
surviving the low-quality tail of the market, and that job only becomes visible
once you look for names outside the liquid 500.

**And it is not that the extra names are good — it is that a selective score
can leave them alone.** The band-alone runs below are the decisive test, and on
the repaired panel they are unanimous. Traded on their own, the added bands beat
their family's own top500 control in **zero of six** cases — on round-1 data
there was one exception (the rotation score on 501-750), and the repair removed
it. The deep 751-1000 band alone manages **0.42-0.70 Sharpe against 0.74-1.03**
for the same three families' top500, and for the rotation score it produces the
worst drawdown anywhere in this study, **-80.6%** — the same gates that protect
it at top1000 cannot save a book with nowhere better to go. So rotation's
top1000 row is not the deep band contributing; it is a wider pool to *choose
from*, most of which the score declines. Widening the universe is a bet on your
filter, not on the names you have added.

Change versus the same family's `top500` control — the clean read on universe
width, since nothing else moves. Round-3 panel; the round-1 deltas are in
parentheses:

| Widening | ΔCAGR | ΔSharpe | ΔMaxDD |
|---|---:|---:|---:|
| Naive momentum → top750 | +3.98 pp *(+6.07)* | +0.12 *(+0.19)* | +2.1 pp *(+1.2)* |
| Naive momentum → top1000 | -7.92 pp *(-4.64)* | -0.27 *(-0.15)* | -11.7 pp *(-14.3)* |
| RAM-15 risk-adjusted momentum → top750 | -3.92 pp *(-4.14)* | -0.14 *(-0.14)* | -3.5 pp *(+1.4)* |
| RAM-15 risk-adjusted momentum → top1000 | -3.40 pp *(-6.96)* | -0.11 *(-0.25)* | +0.3 pp *(+0.7)* |
| **Keep-Winners Rotation → top750** | **-0.54 pp** *(-1.20)* | **-0.05** *(-0.05)* | -0.5 pp *(-2.9)* |
| **Keep-Winners Rotation → top1000** | **-0.17 pp** *(+3.06)* | **-0.05** *(+0.08)* | +0.2 pp *(+2.9)* |

Read the last two rows together: rotation's response to doubling its universe is
now **half a point of CAGR and a twentieth of a Sharpe, in either direction.**
That is not a lever. It is the absence of one, measured.

## Trading the added band on its own

A nested universe dilutes whatever the extra names contribute — 250 new
names compete with 500 incumbents for 10-15 slots, so most of the book
stays where it was. Trading each band alone measures the marginal
population directly, and is the sharper test of "is there more momentum
juice down there?"

| Family / band | CAGR | **Sharpe** | MaxDD | Calmar ‡ | *was (CAGR / Sharpe)* |
|---|---:|---:|---:|---:|---:|
| *NIFTY_SMALLCAP250 buy & hold* | *10.88%* | ***0.63*** | *-60.8%* | *0.18* | *unchanged* |
| *NIFTY_MICROCAP250 buy & hold* | *14.51%* | ***0.74*** | *-71.2%* | *0.20* | *unchanged* |
| Naive momentum — top500 | 18.75% | **0.79** | -53.7% | 0.35 | *16.05% / 0.70* |
| Naive momentum — 501-750 alone | 12.24% | **0.60** | -55.0% | 0.22 | *11.70% / 0.58* |
| Naive momentum — 751-1000 alone | 10.31% | **0.58** | -50.1% | 0.21 | *9.99% / 0.56* |
| RAM-15 risk-adjusted momentum — top500 | 15.72% | **0.74** | -47.9% | 0.33 | *17.03% / 0.78* |
| RAM-15 risk-adjusted momentum — 501-750 alone | 11.91% | **0.61** | -51.9% | 0.23 | *11.38% / 0.59* |
| RAM-15 risk-adjusted momentum — 751-1000 alone | 12.34% | **0.70** | -38.9% | 0.32 | *12.03% / 0.68* |
| Keep-Winners Rotation — top500 | 21.98% | **1.03** | -38.9% | 0.57 | *17.34% / 0.84* |
| Keep-Winners Rotation — 501-750 alone | 20.36% | **0.95** | -56.0% | 0.36 | *18.92% / 0.91* |
| Keep-Winners Rotation — 751-1000 alone | 7.76% | **0.42** | **-80.6%** | 0.10 | *8.86% / 0.46* |

The `top500` row of each family is repeated here as its own control. ‡ Calmar
recomputed as CAGR / |MaxDD|; fold-hit counts dropped, as above.

**On the round-3 panel this table is unanimous: no added band, traded alone,
beats its own family's top500 control on Sharpe.** Round-1 data had one exception
— rotation on 501-750 at 0.91 against 0.84 — and the repair removed it: the band
now reads 0.95 against a top500 control that rose further, to 1.03. The one case
that had complicated the story turned out to be an artefact of the dirty panel.

## Is the deep-band result a data artefact?

The obvious suspicion is that the microcap bands look worse because their
prices are dirtier — an unrepaired bonus prints as a fake -33% and the
momentum rank picks up the rebound. Counted directly, that is not big
enough to matter: below is every >40% one-day move that survives the
corporate-action repair, intersected with the dates each universe was
actually allowed to hold that name.

| Universe | Contaminated name-days | Eligible name-days | Share |
|---|---:|---:|---:|
| top500 | 53 | 1,283,146 | 0.413 bp |
| top750 | 71 | 1,871,440 | 0.379 bp |
| top1000 | 87 | 2,296,439 | 0.379 bp |

Under half a basis point of name-days in every universe, and *lower* in
the wide ones than in top500 — the contamination does not concentrate in
the microcap bands. Even granting that each such day can push one name to
the top of a 15-name book for a month, 87 events spread over 103 months
cannot move a nine-year CAGR by five points. The deep band underperforms
because it is a worse band, not because the file is broken. What the
repair pass genuinely bought is the *absence* of the 707 large actions it
did fix — before it, the same panel carried 878 fake ±50-90% days for a
momentum rank to chase.

> **Update, 2026-08-02.** The counts in this subsection describe the **round-1**
> repair and have not been recounted. Two further rounds have landed since, seeded
> from NSE's published ratios rather than inferred from the price move
> (`data/94-26 backtest data/qc/QC_REPORT.md`), and the tables above are the
> rerun on that repaired panel. The conclusion this subsection was written to
> support survives and is now better evidenced: contamination was never large
> enough to explain the deep band's underperformance, and cleaning it further did
> not rescue the deep band — 751-1000 alone still returns 7.76% at **−80.6%**.
> What the repair *did* move is the top of the table, where rotation gained ~5
> points at two of three widths.

## Sub-slice, 2020-07-01 → 2026-07-24

The post-COVID run, on the same footing as the sub-slice table above.

> ⚠ **This table is round-1 and has not been restated.** `RERUN_DELTAS.md` reports
> full-window CAGR, Sharpe and MaxDD only, so the sub-slice metrics cannot be
> re-derived from it without re-scoring each `_rerun3` curve. Given how much the
> full-window rows moved, **treat every number below as superseded in magnitude**;
> the relative shape is the most that should be read from it until it is re-scored.

| Family / universe | CAGR | **Sharpe** | MaxDD | Calmar |  |
|---|---:|---:|---:|---:|---:|
| *NIFTY500 buy & hold* | *17.65%* | ***1.20*** | *-18.8%* | *0.94* | *—* |
| *NIFTY_MIDCAP150 buy & hold* | *25.81%* | ***1.46*** | *-21.6%* | *1.20* | *—* |
| *NIFTY_SMALLCAP250 buy & hold* | *27.19%* | ***1.40*** | *-26.9%* | *1.01* | *—* |
| *NIFTY_MICROCAP250 buy & hold* | *35.94%* | ***1.58*** | *-28.5%* | *1.26* | *—* |
| Naive momentum — **top500** | 28.89% | **1.10** | -37.0% | 0.78 | — |
| Naive momentum — **top750** | 37.96% | **1.34** | -35.6% | 1.06 | — |
| Naive momentum — **top1000** | 25.63% | **1.05** | -46.4% | 0.55 | — |
| RAM-15 risk-adjusted momentum — **top500** | 28.39% | **1.14** | -27.6% | 1.03 | — |
| RAM-15 risk-adjusted momentum — **top750** | 22.67% | **1.01** | -30.2% | 0.75 | — |
| RAM-15 risk-adjusted momentum — **top1000** | 18.60% | **0.86** | -41.6% | 0.45 | — |
| Keep-Winners Rotation — **top500** | 28.10% | **1.23** | -27.4% | 1.03 | — |
| Keep-Winners Rotation — **top750** | 28.55% | **1.25** | -29.8% | 0.96 | — |
| Keep-Winners Rotation — **top1000** | 32.81% | **1.34** | -33.9% | 0.97 | — |

## Do the same parameters get chosen?

If widening the universe changed what the strategy *is*, the fold-by-fold
parameter choices would move with it. Mostly they do not.

> ⚠ **Round-1 selections; not restated.** `RERUN_DELTAS.md` carries CAGR, Sharpe
> and MaxDD, not the chosen parameters, so this table and the fold-by-fold returns
> below have not been re-read from the `_rerun3` folds. Since a cleaner panel
> changes the train-Sharpe surface the selector optimises over, **some of these
> choices have probably moved** — the rotation rows changed CAGR by up to 5.30
> points, which a fixed parameter set would not do on its own. Re-read
> `outputs/wf_*_rerun3/folds.csv` before relying on any cell here.

| Family / universe | Most-chosen parameters | Folds choosing it | Distinct combos |
|---|---:|---:|---:|
| Naive momentum — top500 | lookback=252, top_n=15 | 8/9 | 2 |
| Naive momentum — top750 | lookback=252, top_n=10 | 8/9 | 2 |
| Naive momentum — top1000 | lookback=252, top_n=25 | 4/9 | 3 |
| Naive momentum — *nifty500* † | lookback=126, top_n=25 | 5/10 | 2 |
| RAM-15 risk-adjusted momentum — top500 | w6m=0.5, n_hold=20 | 4/9 | 3 |
| RAM-15 risk-adjusted momentum — top750 | w6m=0.5, n_hold=10 | 3/9 | 3 |
| RAM-15 risk-adjusted momentum — top1000 | w6m=0.5, n_hold=10 | 3/9 | 4 |
| RAM-15 risk-adjusted momentum — *nifty500* † | w6m=0.5, n_hold=20 | 4/10 | 3 |
| Keep-Winners Rotation — top500 | keep_rank=40, max_keep=5, book=10 | 7/9 | 3 |
| Keep-Winners Rotation — top750 | keep_rank=40, max_keep=5, book=10 | 4/9 | 4 |
| Keep-Winners Rotation — top1000 | keep_rank=40, max_keep=5, book=10 | 9/9 | 1 |
| Keep-Winners Rotation — *nifty500* † | keep_rank=40, max_keep=5, book=10 | 10/10 | 1 |

Two things stand out. The rotation family picks `keep_rank=40, max_keep=5,
book=10` in **9 of 9** folds at top1000 and in 10 of 10 on the Nifty 500 — the
same book rule wins on a completely different panel, universe and window,
which is about as strong a stability result as this repo has. And naive
momentum moves its lookback from 126 sessions on the Nifty 500 to **252 in
every all-market universe**: given a wider, noisier cross-section the
selector reaches for the slower signal, consistently and without being told
to. That is the one place where widening the universe visibly changed what
gets chosen rather than only what it earns.

## Fold-by-fold blind returns (%)

| Family / universe | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Naive momentum — top500 | -21.4 | -4.9 | +80.6 | +57.9 | -26.9 | +85.0 | +1.5 | -6.0 | +29.9 |
| Naive momentum — top750 | -25.4 | +1.8 | +77.0 | +139.0 | -16.1 | +51.1 | +24.8 | -18.1 | +32.9 |
| Naive momentum — top1000 | +0.2 | -24.1 | +12.4 | +103.1 | -38.4 | +81.0 | +17.3 | -6.1 | +18.3 |
| RAM-15 risk-adjusted momentum — top500 | -13.8 | +5.9 | +66.3 | +55.2 | -11.6 | +49.5 | -1.8 | -6.7 | +34.8 |
| RAM-15 risk-adjusted momentum — top750 | -12.8 | +11.2 | +11.4 | +32.4 | -3.7 | +39.3 | +16.3 | -1.6 | +28.4 |
| RAM-15 risk-adjusted momentum — top1000 | -11.5 | +10.8 | +21.3 | +33.3 | -25.8 | +41.6 | +30.2 | -10.2 | +16.9 |
| Keep-Winners Rotation — top500 | -11.2 | +12.6 | +36.2 | +59.1 | +19.1 | +36.9 | -4.2 | +6.8 | +8.7 |
| Keep-Winners Rotation — top750 | -14.8 | +4.4 | +27.1 | +84.7 | -2.4 | +51.2 | -6.6 | +4.0 | +20.3 |
| Keep-Winners Rotation — top1000 | -14.0 | +16.5 | +28.3 | +89.3 | -3.8 | +63.5 | -7.8 | +7.6 | +29.1 |

The last fold is a part-year (2026-01-01 → 2026-07-24).

## Capacity — the caveat that decides whether any of this is tradable

Median daily turnover per name at the month-end, ₹ crore, by band (from `db/all_market_universes.parquet`):

| Year | top500 | 501_750 | 751_1000 |
|---|---:|---:|---:|
| 2016 | 8.59 | 0.84 | 0.30 |
| 2017 | 16.06 | 1.66 | 0.59 |
| 2018 | 16.70 | 1.33 | 0.44 |
| 2019 | 10.54 | 0.68 | 0.21 |
| 2020 | 15.85 | 1.16 | 0.29 |
| 2021 | 34.02 | 4.07 | 1.43 |
| 2022 | 34.34 | 4.32 | 1.63 |
| 2023 | 49.36 | 7.09 | 3.04 |
| 2024 | 88.06 | 13.32 | 5.70 |
| 2025 | 74.14 | 12.09 | 5.12 |
| 2026 | 101.62 | 15.65 | 6.96 |

This is the number that decides whether the wider universes are real. The
`751_1000` band traded a **median ₹0.21-0.59 crore a day in 2016-2019** — a
single name, both sides. A ₹10 lakh book spread over 15 names puts roughly
₹67,000 into each position, which is a few percent of a day's volume and is
fine. Scale that book to ₹5 crore and each position is ₹33 lakh against a
₹30 lakh median day: you are the market, and the 5 bps slippage assumption in
these runs becomes fiction. **The top750 and top1000 results are honest at ₹10
lakh-₹1 crore and meaningless above roughly ₹5 crore in the early years.** The
₹1 cr turnover floor already removes the worst of it — it is why the top1000
universe only carries a median 656-725 eligible names in 2016-2020 against
994 after 2021 — but a floor that binds on a third of the universe is itself
evidence that the deep band was not investable then.

Median eligible names per day after the ₹1 cr floor — the universe that actually gets traded, not the one on paper:

| Universe | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| top500 | 497 | 498 | 499 | 498 | 499 | 498 | 498 | 498 | 496 | 497 | 497 |
| top750 | 685 | 745 | 743 | 646 | 704 | 748 | 747 | 747 | 745 | 746 | 745 |
| top1000 | 710 | 886 | 837 | 656 | 725 | 992 | 994 | 995 | 994 | 994 | 994 |

## Runs and how to reproduce

```bash
python3 "data/94-26 backtest data/pipeline/build_all_market_adjusted.py"   # one-off: the adjusted panel
cd backtest
for fam in momentum ram15 rotate3; do
  for uni in top500 top750 top1000; do
    python3 wf_all_market.py --family $fam --universe $uni \
      --out outputs/wf_${fam}_${uni}
  done
done
cd .. && for r in backtest/outputs/wf_*_top*/; do
  python3 results/app/visualiser/plot_report.py "$r" \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
python3 backtest/studies/report_all_market.py --append results/WALKFORWARD_LEADERBOARD.md
```

The rerun wrote its output to the same paths with a `_rerun3` suffix, so both
generations sit side by side on disk. Numbers below are round-3.

| Run directory (`_rerun3` twin) | CAGR | Sharpe | MaxDD | *was* |
|---|---:|---:|---:|---:|
| `backtest/outputs/wf_momentum_band_501_750` | 12.24% | 0.60 | -55.0% | *11.70% / 0.58* |
| `backtest/outputs/wf_momentum_band_751_1000` | 10.31% | 0.58 | -50.1% | *9.99% / 0.56* |
| `backtest/outputs/wf_momentum_top1000` | 10.83% | 0.53 | -65.4% | *11.41% / 0.55* |
| `backtest/outputs/wf_momentum_top500` | 18.75% | 0.79 | -53.7% | *16.05% / 0.70* |
| `backtest/outputs/wf_momentum_top750` | 22.73% | 0.92 | -51.7% | *22.12% / 0.90* |
| `backtest/outputs/wf_ram15_band_501_750` | 11.91% | 0.61 | -51.9% | *11.38% / 0.59* |
| `backtest/outputs/wf_ram15_band_751_1000` | 12.34% | 0.70 | -38.9% | *12.03% / 0.68* |
| `backtest/outputs/wf_ram15_top1000` | 12.32% | 0.63 | -47.6% | *10.07% / 0.54* |
| `backtest/outputs/wf_ram15_top500` | 15.72% | 0.74 | -47.9% | *17.03% / 0.78* |
| `backtest/outputs/wf_ram15_top750` | 11.80% | 0.60 | -51.4% | *12.89% / 0.64* |
| `backtest/outputs/wf_rotate3_band_501_750` | 20.36% | 0.95 | -56.0% | *18.92% / 0.91* |
| `backtest/outputs/wf_rotate3_band_751_1000` | 7.76% | 0.42 | -80.6% | *8.86% / 0.46* |
| `backtest/outputs/wf_rotate3_top1000` | 21.81% | 0.98 | -38.7% | *20.40% / 0.93* |
| `backtest/outputs/wf_rotate3_top500` | 21.98% | 1.03 | -38.9% | *17.34% / 0.84* |
| `backtest/outputs/wf_rotate3_top750` | 21.44% | 0.98 | -39.4% | *16.14% / 0.79* |

## Known limits of this section

- **Sub-40% corporate actions are still unadjusted.** The repair pass keys off
a >40% one-day move detector, so a 1:2 bonus (-33%) survives into the panel.
`results/record/provenance/all_market_adjusted/REPORT.md` §3 quantifies it: 707 of 878 credible
suspect days repaired, 171 left (all of them cases where no clean split ratio
fit), and on a 60-symbol sample roughly 40% of corporate actions by count are
below the detection floor. In a 500-1000 name cross-section a stray bonus step
is one name's noise; it would not be acceptable for a single-name study.

- **Nine folds, one market.** 2018-2026 contains one crash and one very long
bull run. Nine annual observations cannot separate a universe effect worth 2
points of CAGR from luck, and none of the differences in the tables above clear
that bar on their own.

- **Fold boundaries still cost a round trip.** Every fold starts flat, as in
the runs above, so all rows are penalised identically.

- **The bands are liquidity, not size.** `top1000` means the 1000 most traded
non-ETF EQ/BE names, which is not the same as the 1000 largest. For true size
buckets use `db/all_market_universes_mcap.parquet` (AMFI, 2018+).


---

# The full grid — all eight families, top-500 vs top-750

_Added 2026-07-29. **Restated 2026-08-02 on the round-3 panel**
([`RERUN_DELTAS.md`](RERUN_DELTAS.md)). Full document:
[`results/reports/FULL_GRID_500_750.md`](../reports/FULL_GRID_500_750.md). Runs:
`backtest/outputs/wf_<family>_<universe>_rerun3/`._

The section above tests universe width on three momentum families and concludes that widening is a bet on your filter. This extends the same blind protocol to **every** engine-runnable family — adding relative strength, Calm-Momentum, multi-timeframe trend, Bull-Score and an event-driven Donchian breakout — and tests whether that conclusion holds.

Blind out-of-sample, 2018-01-01 → 2026-07-24, CAGR / Sharpe / MaxDD:

| Family | **top500** | **top750** | ΔCAGR | t (round-1) ‡ |
|---|---:|---:|---:|---:|
| Naive momentum | 18.8% / **0.79** / -54% | 22.7% / **0.92** / -52% | +3.98 | *+0.75* |
| RAM-15 risk-adjusted momentum | 15.7% / **0.74** / -48% | 11.8% / **0.60** / -51% | -3.92 | *-0.87* |
| **Keep-Winners Rotation** | **22.0% / 1.03 / -39%** | **21.4% / 0.98 / -39%** | **-0.54** | *+0.09* |
| Relative strength / CSMOM | 16.6% / **0.78** / -58% | 10.9% / **0.55** / -58% | **-5.71** | *+0.18* |
| Calm-Momentum, fresh top-N | 16.4% / **0.85** / -39% | 15.1% / **0.79** / -48% | -1.31 | *-0.48* |
| Multi-timeframe trend (S6) | 10.7% / **0.54** / -54% | 9.9% / **0.51** / -58% | -0.85 | *-0.35* |
| Bull-Score / Hitpicks V6 | 3.7% / **0.31** / -49% | 8.2% / **0.57** / -44% | +4.43 | *+1.62* |
| **Donchian breakout (event mode)** | **-6.7% / -0.19 / -57%** | **-20.1% / -0.82 / -87%** | **-13.34** | *-5.04* |

‡ **The t-statistics are round-1 and have NOT been recomputed.** They need
per-fold returns, which `RERUN_DELTAS.md` does not carry. They are shown only to
indicate which comparisons were and were not significant on the old panel; do not
pair a round-3 ΔCAGR with a round-1 t as if they described the same run.

**The conclusion still does not hold in the form it was originally stated, and the restatement makes it less ambiguous rather than more.** The seven rebalanced books scatter in both directions: naive momentum gains 3.98 points from widening, CSMOM now *loses* 5.71 (on round-1 data it gained 0.4 — the sign reversed), RAM-15 loses 3.92, Bull-Score gains 4.43, and rotation moves 0.54. Whatever the mechanism is, it is not one that sorts families by filter quality: the two biggest gainers are the family with almost no quality filter (naive momentum) and the one with the most restrictive filter in the library (Bull-Score).

**Rotation is the row to look at.** It is now the best family at *both* widths and the flattest across them — 22.0% against 21.4%, a difference of half a point. On round-1 data it was mid-table and moved 1.2 points. A rule that keeps its incumbents turns out to be nearly indifferent to how many candidates it is shown, which is the cleanest illustration of the law this section exists to state.

**The one large, clean effect is still the family that is not a book, and the repair made it larger.** Donchian is an event replay into ten fixed slots, and widening now costs it **-13.34 points** of CAGR (round-1: -12.4, losing 9/9 folds at t = -5.04). A ranker is indifferent to how many names it declines; a queue cannot decline anything, so every extra name is competition for scarce capital and the added band is the worst of it. The caveat is unchanged: Donchian loses money on both universes, so this measures how fast a losing system loses, not forfeited edge.

So: **width is safe for a ranker and dangerous for a queue**, and for the rankers it is not a lever with a reliable sign — while the 501-750 band traded under ₹2 cr a day for the first five years of the window. The spread *down* the top500 column, from 22.0% to -6.7%, is several times larger than any book's movement *across* the two columns. Which strategy you run matters far more than how wide you run it.


---

# The Columbia sleeve file — the five variants that had never been walked forward

_Added 2026-07-29. Runs: `backtest/outputs/wf_{mom_lowvol,csmom_volscaled,trend_quality,high52w,cpd_lite}/`. Driver: [`backtest/wf_csmom_variants.py`](../../backtest/wf_csmom_variants.py). Control: [`backtest/studies/ablate_mom_lowvol.py`](../../backtest/studies/ablate_mom_lowvol.py)._

`strategies/columbia/code/sleeves.py` holds six long-only alpha sleeves. One of
them (`csmom_rank`) has been on this leaderboard since the start as
`wf_relative_strength`; the other five had only ever been run as full-period
backtests inside the Columbia project. This section puts all five on the
protocol at the top of this file — same PIT panel, same universe filter, same
expanding train from 2014, same 12-month blind folds, same Groww costs — so the
sleeve file is now covered end to end by numbers a live trader could have earned.

Every formula is copied from `sleeves.py`; the deviations are listed under each
row and in the driver's docstring. The one they all share: Columbia's sleeves
emit a *signal* for a vol-targeting engine, which decides gross exposure. Every
row on this leaderboard is instead a fixed-width, fully-invested book, because
vol targeting is position sizing rather than part of the selection hypothesis
and bolting it onto five rows would make them incomparable with the twenty
already here.

## The table

Blind out-of-sample, 2017-01-02 → 2026-07-24, ten 12-month folds. Benchmarks and
the existing best-in-class rows are interleaved, because the bar is the point.

| Family | CAGR | **Sharpe** | MaxDD | Calmar | ₹10L becomes | Folds up |
|---|---:|---:|---:|---:|---:|---:|
| **`wf_mom_lowvol`** | **28.89%** | **1.44** | **-35.6%** | **0.81** | **₹1,12,99,969** | 9/10 |
| `wf_csmom_volscaled` | 23.20% | **1.12** | -41.7% | 0.56 | ₹73,39,765 | 8/10 |
| — *pinned 12-1 top20 (`wf_leap_cagrfirst_mom121_fixed`)* | *24.12%* | *1.08* | *-47.1%* | *0.51* | *₹78,79,837* | — |
| `wf_cpd_lite` | 21.69% | **1.02** | -46.6% | 0.47 | ₹65,25,942 | 9/10 |
| — *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.03* | *-44.2%* | *0.40* | *₹47,44,975* | — |
| — *Keep-Winners Rotation (`wf_rotate3`)* | *18.48%* | *0.97* | *-37.6%* | *0.49* | *₹50,56,325* | — |
| `wf_trend_quality` | 16.42% | **0.92** | -37.0% | 0.44 | ₹42,75,165 | 9/10 |
| — *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | *₹32,72,160* | — |
| `wf_high52w` | 10.77% | **0.68** | -47.7% | 0.23 | ₹26,57,085 | 7/10 |

Sub-slice 2020-07-01 → 2026-07-24, for comparison with the repo's older
full-period runs: `mom_lowvol` 41.28% / **1.88** / -21.1%; `csmom_volscaled`
34.27% / 1.51 / -28.1%; `cpd_lite` 33.86% / 1.46 / -29.6%; `trend_quality`
27.99% / 1.42 / -20.3%; `high52w` 20.67% / 1.18 / -23.1%; pinned 12-1
36.16% / 1.47 / -33.1%.

> The pinned book is quoted elsewhere in this project as 24.75% / 1.05 / -47%.
> The run on disk measures 24.12% / 1.08% / -47.1% over 2017-01-02 → 2026-07-24.
> The numbers above are the ones this study actually computed from
> `wf_leap_cagrfirst_mom121_fixed/equity_curve.csv`, on the same dates as the
> five new curves; the gap does not change any conclusion below.

## `mom_lowvol` is the best blind row this repo has produced — and here is the control

28.89% CAGR at a 1.44 Sharpe and a -35.6% drawdown beats every strategy and
every benchmark in this document on all three axes simultaneously. A claim like
that deserves an audit rather than a victory lap, so `ablate_mom_lowvol.py`
strips out the walk-forward entirely and runs three *fixed* books over the whole
blind span, differing only by the volatility screen
(`outputs/wf_mom_lowvol/ablation_volsplit.csv`):

| Book width | Screen | CAGR | Sharpe | MaxDD | Calmar |
|---:|---|---:|---:|---:|---:|
| 8 | low-vol half | 29.84% | **1.39** | **-35.7%** | **0.84** |
| 8 | high-vol half | 28.26% | 1.05 | -48.5% | 0.58 |
| 8 | no screen | 27.46% | 1.03 | -47.2% | 0.58 |
| 25 | low-vol half | 19.59% | **1.12** | **-38.1%** | **0.51** |
| 25 | high-vol half | 20.13% | 0.89 | -57.5% | 0.35 |
| 25 | no screen | 23.10% | 1.01 | -50.4% | 0.46 |

**The volatility screen is a risk-control device, not a return device.** At both
widths it buys +0.11 to +0.36 of Sharpe and 12 points of drawdown, and at the
wider width it *costs* 3.5 points of CAGR. The return comes from concentration:
an unscreened 8-name momentum book already returns 27.46%. This is the same
verdict the top of this file reaches about RAM-15's machinery, and it is the
honest way to sell `mom_lowvol` — "concentrated momentum with a screen that
removes a third of the drawdown", not "a 29% strategy".

It is nevertheless the *right* combination, and it is the combination the blind
folds chose on their own: eight of the ten folds locked `top_n=8`, all ten
locked `vol_split=median`, and the hindsight winner over the whole span is the
same `top_n=8, median` the walk-forward converged on. The in-sample reference
returns 31.50% / 1.47 against the blind 28.89% / 1.44 — a 2.6-point honesty gap,
against 4.6 to 7.6 points for the four tuned families already on this
leaderboard. (`cpd_lite` at +0.2 and `csmom_volscaled` at +1.5 are narrower
still, but for the opposite reason: a family with no edge has nothing to
overfit, so a small gap is only reassuring when the blind number is good.)

## Correlation to the pinned 12-1 book — is anything diversifying?

Monthly-return correlation against `wf_leap_cagrfirst_mom121_fixed`, and what a
50/50 daily-rebalanced blend with it does to Sharpe:

| Family | Corr (monthly) | Corr (daily) | Blend CAGR | Blend Sharpe | Δ Sharpe vs pinned alone |
|---|---:|---:|---:|---:|---:|
| `mom_lowvol` | **0.77** | 0.77 | 26.83% | **1.32** | **+0.24** |
| `trend_quality` | 0.82 | 0.84 | 20.44% | 1.05 | -0.03 |
| `high52w` | 0.83 | 0.77 | 17.57% | 0.96 | -0.12 |
| `cpd_lite` | 0.95 | 0.94 | 23.00% | 1.07 | -0.01 |
| `csmom_volscaled` | 0.96 | 0.95 | 23.74% | 1.11 | +0.04 |

**Only `mom_lowvol` is meaningfully different from the pinned book, and even it
is not really a diversifier — it is a replacement.** It is the sole row whose
blend improves the pinned book's Sharpe (1.08 → 1.32), but blending *hurts*
`mom_lowvol`: alone it is 28.89% / 1.44 / -35.6%, and the 50/50 blend is 26.83%
/ 1.32 / -40.5%, worse on every axis. Nothing here argues for running the pinned
book alongside it.

The other four are the pinned book wearing different clothes. `csmom_volscaled`
and `cpd_lite` sit at 0.95-0.96 correlation, which is what you would expect:
both start from the identical 12-1 ranking and only re-weight or thin it, so
neither can be a distinct bet. Their cross-correlations confirm it — every pair
among the five sits between 0.79 and 0.96.

## Per-family notes

**`csmom_volscaled` — inverse-vol weighting is worth about 4 points of drawdown.**
23.20% / 1.12 / -41.7% against `wf_relative_strength`'s 19.18% / 0.97 / -44.7%,
which is the same 12-1 selection equal-weighted. The gain is real but it comes
with a caveat: the folds moved from `top_n=50` to `top_n=25` halfway through and
never moved back, so half the curve is a different book from the other half.
The 15% weight cap specified for this study turns out to be inert — across 115
rebalances it never binds at any of the three widths, and the largest weight
averages 10.0% at `top_n=15`, 6.4% at 25 and 3.5% at 50. These numbers are
therefore uncapped inverse-vol, and the cap is worth keeping only as a guard.

**`cpd_lite` — the changepoint gate does almost nothing.** 21.69% / 1.02 /
-46.6% against the pinned 12-1's 24.12% / 1.08 / -47.1%, at 0.95 correlation. It
chose the loose `cpd_quantile=0.85` in 7 of 10 folds — i.e. it kept 85% of the
universe and dropped the 15% in the most violent regime break — and the result
is the 12-1 book with slightly worse numbers. Standing aside from names in a
changepoint is not, on this evidence, worth doing cross-sectionally.

**`trend_quality` — smoothness is a drawdown filter that costs too much return.**
16.42% / 0.92 / -37.0%. The -37.0% drawdown is among the best in this document
and the fold hit rate is 9/10, but 16.42% CAGR is below mid-cap beta, so it
fails the only test that matters. It is also the least stable family here: three
distinct combos across ten folds, with the window flipping 126 → 252 in 2022 and
staying. Ranking purely on R² ignores return magnitude by construction, and the
result is a book of clean, slow trends.

**`high52w` — the George-Hwang anomaly does not survive on this universe.**
10.77% / 0.68 / -47.7%, below NIFTY500 buy-and-hold on every axis and the worst
row of the five. Its hindsight in-sample reference (9.73% / 0.60) is *worse*
than its blind result, which is the signature of a family with no signal to
overfit rather than one that was overfitted. Note this row is more favourable to
the anomaly than the sleeve is: the sleeve holds everything within 5% of the
52-week high, and this ranks on the same ratio and adds a `close > EMA200` gate.
It still does not work.

## Fold concentration

Share of the whole run's log growth contributed by the best two of ten folds:

| Family | Top-2 fold share | Best fold | Worst fold | Distinct combos chosen |
|---|---:|---:|---:|---:|
| `mom_lowvol` | **42.7%** | +91.8% (2021) | -8.4% | 2 |
| `csmom_volscaled` | 52.7% | +69.5% | -17.0% | 2 |
| `trend_quality` | 53.1% | +51.7% | -13.9% | 3 |
| `cpd_lite` | 61.2% | +88.5% | -22.5% | 2 |
| `high52w` | **68.6%** | +44.0% | -12.5% | 2 |

Two flags, in opposite directions. `mom_lowvol` is the *least* concentrated of
the five at 42.7% and has the shallowest worst fold at -8.4%, which is unusual
for an 8-name book and is the strongest single piece of evidence that it is not
a 2021 artefact — though a +91.8% fold in 2021 is still a fifth of the curve and
should be read as "this needs a small-cap melt-up to produce its headline
number". `high52w` and `cpd_lite` are the concentrated ones: two-thirds of
`high52w`'s already-poor growth is two folds, so its 10.77% is closer to
"nothing, plus 2021" than to a shallow positive edge.

## Which variants earn a place

**`mom_lowvol` earns a place, on the strength of the screen rather than the
headline.** It is the best risk-adjusted row in this document, its parameters
were stable and blind, its honesty gap is the narrowest here, its fold
concentration is the lowest of the five, and the ablation shows the mechanism is
real and repeats at both book widths. Sell it as concentrated momentum plus a
low-volatility screen that removes a third of the drawdown, and size it knowing
that eight names and a -35.6% drawdown is not a conservative book.

**`csmom_volscaled` earns a conditional place as a weighting rule, not a
strategy.** Inverse-vol weighting beats equal weighting on the identical
selection (+4 points of CAGR, +0.15 Sharpe, 3 points of drawdown), which is
worth adopting wherever a 12-1 book is already being run. It does not earn a
separate line in a portfolio: at 0.96 correlation to the pinned book it is the
pinned book.

**`cpd_lite`, `trend_quality` and `high52w` do not earn a place.** `cpd_lite` is
the pinned book with worse numbers at 0.95 correlation. `trend_quality` beats
its drawdown target but lands below mid-cap beta on return, which no amount of
smoothness redeems. `high52w` is beaten by NIFTY500 buy-and-hold on every axis
and is two-thirds two folds. All three are worth keeping as negative results —
they are the reason to stop re-deriving the sleeve file — but none belongs in a
book.

---

# Addendum — Classical trend books, the DMA ladder, the final stack, and EQ-STACK

_Added 2026-07-29. Full document:
[`results/reports/CLASSICAL_OVERLAYS_REPORT.md`](../reports/CLASSICAL_OVERLAYS_REPORT.md). Script:
`backtest/studies/wf_classical_overlays.py`. Runs: `backtest/outputs/wf_classical_*`,
`wf_dma_ladder/`, `wf_final_stack/`, `wf_eqstack/`._

Same protocol as everything above — PIT panel with the delisted names kept,
expanding train from 2014, ten 12-month blind folds to 2026-07-24, selection by
train Sharpe, Groww costs + 5 bps slippage, ₹1 cr turnover filter, monthly
rebalance — so these rows are directly comparable with the tables above. The
`eqstack` row is a NAV-level blend and is labelled per component rather than
presented as a single blind number.

## The rows

| Family | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits |
|---|---:|---:|---:|---:|---:|
| *12-1 top-20 pinned — the base book studies 2-3 sit on* | *24.12%* | *1.08* | *-47.1%* | *0.51* | *9/10* |
| *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.03* | *-44.2%* | *0.40* | — |
| EQ-STACK residual: MOM sleeve + 0.25x gold + 0.25x gilt, no VCP | 22.34% | **1.03** | -36.4% | 0.61 | — |
| DMA ladder over the pinned book (`wf_dma_ladder`) | 16.61% | **0.95** | -36.7% | 0.45 | 6/10 |
| Classical MACD, wide clip grid (`wf_classical_macd_ext`) | 15.75% | **0.94** | -37.7% | 0.42 | 9/10 |
| *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | — |
| Classical MACD, original clip grid (`wf_classical_macd`) | 12.65% | **0.81** | -41.7% | 0.30 | 9/10 |
| EQ-STACK 70/30, both sleeves blind (`wf_eqstack`) | 16.71% | **1.02** | -29.9% | 0.56 | — |
| Final stack: sector + regime (`wf_final_stack`) | 14.01% | **0.80** | **-57.3%** | 0.24 | 6/10 |
| Classical Intermediate (`wf_classical_intermediate`) | 11.20% | **0.74** | -45.8% | 0.24 | 8/10 |
| Classical TSMOM (`wf_classical_tsmom`) | 11.20% | **0.74** | -45.9% | 0.24 | 8/10 |

## This supersedes the "Diluted TSMOM and MACD books" skip note above

That note gave two reasons for skipping these books: they are breadth-diluted and
compound at roughly 5%, and they were built for a vol-targeting engine this
harness does not have. **The first reason was directionally right but the number
was wrong, and the second has since been settled elsewhere.**

Run blind on this protocol, TSMOM compounds at **11.20% at a 0.74 Sharpe** — well
above the 5% the note predicted, and still *below* NIFTY500 buy-and-hold on both
axes. So the skip reached the right verdict for a slightly wrong reason: these
books do not fail because they earn nothing, they fail because a 243-name
equal-weight book cannot beat the index it is diluted towards once it pays
monthly turnover.

On vol-targeting, the note said the honest way to run these is a vol-targeted
harness and that this is different work. That work was done:
[`results/reports/LEAP_VOLTARGET_REPORT.md`](../reports/LEAP_VOLTARGET_REPORT.md) unpins exposure on the
champion mix and finds the briefed configuration turns 22.30% CAGR at −23.73%
drawdown into **19.58% at −26.40%**. So the missing mechanism has been measured
and it costs return *and* drawdown — which removes the last reason to treat these
rows as understated.

## The finding that spans all four studies

**Every overlay that decides *when to be invested* failed blind, and they failed
the same way.** The DMA ladder's index filter, the final stack's regime filter and
`wf_regime_stack`'s breadth switch are all "stand aside below the moving
average". All three were chosen by the walk-forward in essentially every fold.
All three lost. All three made **2018** — the textbook case for a trend filter —
worse than doing nothing. Three independent confirmations on one panel that
train-Sharpe selection over an expanding window systematically buys market-timing
insurance that does not pay: the premium is diluted across many quiet training
years while the rare payoff is fully counted.

**The one overlay that keeps working has no signal in it.** A constant weight in
an uncorrelated asset improved the rotation book (`wf_gold_overlay`, 1.22-1.25
Sharpe) and improves the EQ-STACK residual here (0.94 → 1.03 Sharpe, +3.1 points
of CAGR, from two ETFs held at a fixed weight with no timing). Everything in this
repo that tries to *time* exposure has now been tested and lost; the thing that
just *holds* a second asset class has been tested twice and won twice.

## Detail worth pulling out of the full report

**The DMA ladder contains a good cell and blind selection could not find it.**
Pinned over the blind window, `index+stock gate at MA100` returns 22.43% / **1.26**
/ **-29.4%** — better Sharpe and 18 points less drawdown than the ungated book,
for 1.7 points of CAGR. Blind selection got 0.95, because it chose MA200 in seven
of ten folds. The ladder's Sharpe surface along MA length runs 0.89 → 1.26 → 0.95
for 50/100/200: **a spike, not a slope**, which is the canonical signature of a
fitted knob and precisely the opposite of the cleanly concave gold-weight surface
documented above. The columbia audit's "most overfit" label is now measured
rather than asserted. Splitting the ladder in two: the **stock-level** gate is
roughly free (24.21% / 1.08 / −45.0% at MA200, versus the ungated 24.12% / 1.08 /
−47.1%); the **index-level** market-timing filter is what costs eight points a
year **on this book** — see the robustness note below, which shows that last
clause is load-bearing.

**The final stack's sector mask is destructive on all three axes at once** — top-3
costs 5.9 points of CAGR, 0.18 Sharpe *and* 5 points of extra drawdown — and it
does so despite a survivorship-flavoured advantage, because `top_k_allow` drops
the unclassified names, which on this panel are mostly delisted companies. The
gate is below the repo's own coverage bar (worst year 58.4% against
`wf_sectors.MIN_CLASSIFIED_PCT` = 60%); its negative verdict survives that only
because the bias runs in the gate's favour.

**EQ-STACK's VCP sleeve is a drag on two independent constructions.** With our
blind VCP sleeve the 70/30 book returns 16.71% against the MOM-only control's
22.34% over the same window. With fable's own in-sample VCP export — the sleeve at
its most flattering, tuned on the very window it is scored over — it returns
28.13% against 33.46%. Roughly 5.5 points of CAGR surrendered either way, for
6-7 points of drawdown and no meaningful Sharpe. The tactical short leg was
excluded as already-adjudicated by `wf_regime_stack`. Strip both and EQ-STACK is a
momentum book plus a constant gold/gilt sleeve — which is the row above, and the
same finding `wf_gold_overlay` already reached.

Two refinements from `wf_fable_swings`, both of which cut in the sleeve's favour
and neither of which changes the verdict. First, the blind VCP sleeve's **exits
are an engine approximation**: `sig_vcp`'s entries were verified cell-for-cell
against `sw.py`, but the chandelier 3.0×ATR trail and EMA50-break exit have no
event-mode equivalent and are replaced by a searched profit target plus a
60-session hold cap, so its 0.45% CAGR understates the specified sleeve by an
unknown amount. That is exactly why the verdict is stated on **two** sleeves —
fable's own in-sample export carries no exit approximation, and it agrees.
Second, VCP genuinely is the least-correlated sleeve available (**0.30 daily /
0.26 monthly** against this study's MOM sleeve), but decorrelation only buys
Sharpe when the added asset has a Sharpe of its own, and VCP's is 0.10. The 30%
leg takes book volatility from 21.77% to 15.96% and book return from 19.67% to
14.04% — a 27% cut in risk for a 29% cut in return, which is why the stack's
Sharpe is unchanged. **It is a de-risking lever, not a diversifier**; 73%
momentum plus 27% cash gets there without paying 37 trades a year.

**And the classical signals lose to the concentrated book they dilute.** TSMOM at
a median 243 names returns 11.20%; the same panel ranked 12-1 and cut to 20 names
returns 24.12%. The MACD clip axis walks the book from 216 names down to 52 and
the blind return improves monotonically the whole way (12.65% → 15.75%), with the
grid edge still binding at the widest clip searched. The signal is not doing the
work; the book width is.

## Robustness: re-run over `wf_mom_lowvol`, and one conclusion above is overturned

Both overlay studies gate "the best equity book", and that answer changed while
they were running: `wf_mom_lowvol` is now the leaderboard's best blind row at
28.89% / 1.44 / −35.6%. Both were therefore re-run on it (`--book mom_lowvol`;
runs in `backtest/outputs/wf_{dma_ladder,final_stack}_lowvol/`). The base book is
pinned at `top_n=8, vol_split=median` — its own winner in 8 of 10 folds — which
over the blind window returns **30.83% / 1.48 / −38.5%**. That control is
**hindsight-pinned**, unlike the 12-1 book which is a pure prior, so the overlay
comparison is internally valid but the control's own number is not blind.

| Cell | on 12-1 top-20 | on `mom_lowvol` top-8 |
|---|---|---|
| ungated control | 24.12% / 1.08 / −47.1% | **30.83% / 1.48 / −38.5%** |
| index MA100, pinned | 21.20% / 1.23 / −31.0% | 24.29% / **1.54** / **−17.7%** |
| index MA200, pinned | **16.11% / 0.92** / −38.2% | 24.67% / **1.50** / −24.0% |
| stock MA200, pinned | 24.21% / 1.08 / −45.0% | 30.20% / 1.47 / −37.7% |
| both MA100, pinned | 22.43% / 1.26 / −29.4% | 25.86% / **1.57** / **−16.6%** |
| **DMA ladder, BLIND** | **16.61% / 0.95 / −36.7%** | **21.19% / 1.21 / −41.8%** |
| sector top-3, pinned | 18.25% / 0.90 / −52.3% | 21.18% / 1.06 / −52.9% |
| **final stack, BLIND** | **14.01% / 0.80 / −57.3%** | **24.21% / 1.35 / −41.8%** |

**Both headline verdicts survive, and the DMA one strengthens** — blind, the
ladder now costs 9.6 points of CAGR, 0.27 Sharpe *and* 3 points of extra
drawdown. **The sector mask stays destructive**, and here blind selection
switched it off in all ten folds, having switched it on in all ten on the 12-1
book. **The 2020 fold failed the same way a third time**: the final stack's blind
−41.8% against its pinned cell's −24.0% is entirely fold 4 dropping the regime
filter and entering COVID unhedged.

**What does not survive is the attribution.** On `mom_lowvol` the index filter's
sign flips — it *raises* Sharpe (1.48 → 1.50 at MA200, 1.54 at MA100) and roughly
halves drawdown, for about six points of CAGR — while the stock gate stays inert
on both books. So **"the 200-DMA index filter is destructive" is a property of the
book it was measured on, not of the filter.** The mechanism is that a
market-timing filter can only help where the residual risk is market risk: the
12-1 top-20 book's drawdown is largely single-name blowups the index cannot see,
while `mom_lowvol` has already screened those out, so what remains of its −38.5%
is beta — exactly what an index filter can remove.

Relatedly, the ladder's Sharpe surface stops being a spike: 0.89 → 1.26 → 0.95
across MA 50/100/200 on the 12-1 book, but MA100 *and* MA200 both work on
`mom_lowvol`. The narrow interior optimum was a property of the pairing, which
sharpens the columbia audit's complaint — the ladder-plus-that-book was overfit,
not necessarily the ladder.

The best cell in the table (`both, MA100` on `mom_lowvol`, 25.86% / **1.57** /
**−16.6%**) is the highest Sharpe and smallest drawdown in this addendum and is
**hindsight twice over** — the book's `top_n` was pinned after seeing which value
won, and the MA length after seeing this table. Blind selection on that book got
1.21. It is a hypothesis for a prospective test, not a result.

## Reproduce

```bash
cd backtest
python3 studies/wf_classical_overlays.py --study classical --family tsmom        --out outputs/wf_classical_tsmom
python3 studies/wf_classical_overlays.py --study classical --family intermediate --out outputs/wf_classical_intermediate
python3 studies/wf_classical_overlays.py --study classical --family macd         --out outputs/wf_classical_macd
python3 studies/wf_classical_overlays.py --study classical --family macd \
  --grid "w=0;clip=0.0,0.25,0.5,0.65,0.8" --out outputs/wf_classical_macd_ext
python3 studies/wf_classical_overlays.py --study dma        --out outputs/wf_dma_ladder
python3 studies/wf_classical_overlays.py --study finalstack --out outputs/wf_final_stack
python3 studies/wf_classical_overlays.py --study eqstack    --out outputs/wf_eqstack

# the robustness re-run: same two overlay studies, mom_lowvol base book
python3 studies/wf_classical_overlays.py --study dma        --book mom_lowvol --out outputs/wf_dma_ladder_lowvol
python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --out outputs/wf_final_stack_lowvol
```

Controls and pinned-cell ablations are listed in
[`results/reports/CLASSICAL_OVERLAYS_REPORT.md`](../reports/CLASSICAL_OVERLAYS_REPORT.md) §Reproduce.
The `mode=none` control of the DMA study and the `sector_k=0, regime_ma=0`
control of the final-stack study each reproduce the pinned 12-1 book to the
decimal (24.1155% / 1.0762 / −47.118%, all ten fold returns identical to
`outputs/wf_leap_cagrfirst_mom121_fixed`), which is the implementation check that
the overlays are the only thing being measured.

---

# The momentum-live embellishments — four rules, tested blind for the first time

_Added 2026-07-29. Full document: [`results/reports/MLIVE_VARIANTS_REPORT.md`](../reports/MLIVE_VARIANTS_REPORT.md). Code: `backtest/studies/wf_mlive_variants.py`. Runs: `backtest/outputs/wf_mlive_*/`._

`strategies/momentum_live` ships one production rule — Conviction Rotation 7/3, the `wf_rotate3` row above — and four research-only variants that dress it up: an anti-chase screen, a winner trailing exemption, a core-satellite split, and a breadth-adaptive regime switch. Its own rulebook says each was designed after inspecting where the production rule went wrong. None had ever been tested on data chosen before the rule was.

Same protocol as every row above. Each grid contains a **control point that switches the embellishment off**, so the walk-forward is asked not only "which parameters?" but "does the extra machinery get chosen at all?" The plain rule is also run standalone with **no search whatsoever**, at book 10 and book 15.

Blind out-of-sample, 2017-01-02 → 2026-07-24:

| Rule | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Control chosen | Paired Δ vs plain (t) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Plain keep-winners, book 15 — no search** | **20.36%** | **1.08** | -40.0% | **0.51** | 9/10 | — | — |
| **Plain keep-winners, book 10 — no search** | 19.57% | **0.99** | -39.0% | 0.50 | 7/10 | — | — |
| `breadth_adaptive` | 19.57% | **0.99** | -39.0% | 0.50 | 7/10 | **10 of 10** | +0.00 pp (—) |
| `core_satellite` | 18.83% | **0.99** | -46.9% | 0.40 | 8/10 | 3 of 10 | -0.52 pp (-0.19) |
| Keep-Winners Rotation (`wf_rotate3`, tuned) | 18.48% | **0.97** | **-37.6%** | 0.49 | 9/10 | — | -2.42 pp (-0.49) |
| `winner_trail` | 17.91% | **0.92** | **-34.8%** | 0.51 | 9/10 | 0 of 10 | -2.64 pp (-0.89) |
| `anti_chase_fresh` (book free, picked 15) | 16.73% | **0.97** | -53.3% | 0.31 | 7/10 | 0 of 10 | -4.43 pp (-0.99) |
| `anti_chase_fresh` (book pinned to 10) | 15.06% | **0.84** | -55.2% | 0.27 | 7/10 | 0 of 10 | -5.57 pp (-1.00) |
| *pinned 12-1 momentum, top-20 (ml_ranker study)* | *24.75%* | *1.05* | *-47.0%* | *0.53* | — | — | — |

**Every embellishment has a negative mean fold difference and none clears |t| = 2** — so the strict reading is that all four are noise around the plain rule. Two of the four have a mechanism behind the sign worth naming:

- **`breadth_adaptive` was rejected 10 folds out of 10.** Its stitched curve is bit-for-bit identical to the plain control's, because train Sharpe preferred the never-switch point in every window. This is not a vacuous rejection: at the spec's own condition the switch would have fired on **66 of 115 blind rebalances (57%)**, and gate breadth's median over the study is 47.6% — sitting almost exactly on the 48% threshold the spec chose. The rule was live, frequently triggered, and declined every year.

- **`winner_trail` was chosen 10 folds out of 10 and lost anyway.** Train Sharpe never once picked `cap=0`; out of sample the trail cost -1.66 pp of CAGR and -0.07 of Sharpe. Its hindsight-best config returns 27.93% / 1.27 over the whole span against 17.91% / 0.92 walked forward — **a 10-point honesty gap, the largest in the study**. It does buy the smallest drawdown of any row here (-34.8%), but Calmar 0.51 against the control's 0.50 says the defence does not pay for the return it forfeits.

- **`core_satellite` never selected its own spec.** 6 core / 4 satellite / rotate 2 was chosen in zero folds; the walk-forward shrank the satellite sleeve to two names in six folds and to zero in three, and still finished behind having no sleeve, with 7.9 more points of drawdown.

- **`anti_chase_fresh` is the one that is actively bad**, and it survives the book-size confound: pinned to book 10 it returns 15.06% / 0.84 / -55.2%, the worst row in the family on all three. Refusing to buy a name more than 10-15% above its 20-day EMA is a rule against buying strength, imposed on a strategy whose hypothesis is that strength persists.

**The finding underneath all four: the plain rule with no search at all beat every embellishment and beat the searched version of itself.** Conviction 7/3 pinned at book 15 returns 20.36% / 1.08 blind; `wf_rotate3`, which searches twelve combos a year, returns 18.48% / 0.97. At t = +0.26 that gap is noise, so read it as "searching bought nothing" rather than "searching cost something" — which is the same conclusion the [`LEAP_CAGRFIRST` study](../reports/LEAP_CAGRFIRST_REPORT.md) reached from the other direction when it found that handing the pinned 12-1 config to a walk-forward search made it worse in every objective. **None of the four variants should be promoted, and the production baseline should stay where the rulebook already puts it.**

---

# FABLE's six swing sleeves — the last untested rows of the strategy table

_Added 2026-07-29. Full document: [`results/reports/FABLE_SWING_SLEEVES_REPORT.md`](../reports/FABLE_SWING_SLEEVES_REPORT.md). Code: `backtest/wf_fable_swings.py`. Runs: `backtest/outputs/wf_swing_*/`._

`sw.py`'s five swing setups — breakout, VCP, episodic, pullback, Stage 2 — and `09_swingx.py`'s breadth-gated SWING-X book are rows 3-8 of the strategy table and had **never been run on this engine**. Each was measured only by FABLE's own backtester, over one fixed 2.5-year out-of-sample window, with a parameter set that was never re-chosen. This is the blind version: same signal logic, PIT Nifty 500, parameters re-selected before each of ten 12-month test windows.

The signal code is copied rather than reimplemented, and that was verified rather than asserted — `sw.py`'s own `sig_*` functions were imported and run against this module's panels, and at each sleeve's published default the two agree on **every cell of a 3,100 × 1,023 boolean panel** (zero disagreements, all six).

These are **event-mode** rows: entries at t+1, stop/target/time exits, 10 concurrent slots, risk-sized — not rebalanced books. `sw.py`'s chandelier trail and MA-break exit have no engine equivalent and are replaced by the `target_r` grid axis and a per-sleeve hold cap, so the NAV columns are the engine's version of each sleeve. The signal-level columns, which cover every plan generated inside a blind window whether or not a slot was free, are measured under a policy identical across all six sleeves and the Donchian control.

Blind out-of-sample, 2017-01-02 → 2026-07-24:

| Sleeve | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Signal PF | Win % | Avg net / signal | Slots refused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| *Keep-Winners Rotation (`wf_rotate3`) — the bar* | *18.48%* | ***0.97*** | *-37.6%* | *0.49* | *9/10* | — | — | — | — |
| *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | — | — | — | — | — |
| **stage2** | **6.47%** | **0.70** | **-22.7%** | **0.29** | 6/10 | **1.56** | **48.0%** | **+3.27%** | 47.6% |
| SWING-X | 3.47% | **0.27** | -46.0% | 0.08 | 5/10 | 1.18 | 37.9% | +1.02% | 91.9% |
| VCP | 0.45% | **0.10** | -23.3% | 0.02 | 3/10 | 1.22 | 38.0% | +0.84% | 36.5% |
| breakout | -1.57% | **0.04** | -54.1% | -0.03 | 5/10 | 1.23 | 38.8% | +1.19% | 96.8% |
| episodic | -3.10% | **-0.36** | -38.5% | -0.08 | 5/10 | **0.87** | 31.7% | **-0.58%** | 2.8% |
| pullback | -8.76% | **-0.29** | -70.5% | -0.12 | 4/10 | 1.09 | 33.9% | +0.34% | 96.4% |
| *Donchian breakout, **same PIT protocol** (control)* | *-10.69%* | *-0.42* | *-75.7%* | *-0.14* | *4/10* | — | — | — | — |
| *Donchian breakout, all-market top500, 2018-2026* | *-9.00%* | *-0.30* | *-60.6%* | *-0.15* | *3/9* | — | — | — | — |

The PIT Donchian control was run for this study: the existing Donchian row is on a different panel *and* a different window, so comparing the sleeves to it would confound three changes at once. Under the identical protocol the engine's own reference breakout returns **-10.69% / -0.42**, the worst line in the table.

**Not one of the six clears the bar, and only stage2 clears zero.** Three lose money and a fourth makes 0.45%.

**FABLE's own ranking of the sleeves does not survive.** Its study found breakout the only sleeve still positive out of sample (+16.4%) and stage2 negative (-4.2%). Over nine and a half blind years the order is close to reversed — breakout is 4th at -1.57%, stage2 is 1st at +6.47%. A single 2.5-year window ranked five strategies and got the top one backwards; 2025 alone cost breakout -30.0% here. Anything resting on that split should be re-derived.

**The signal quality is real; the 10-slot book is where it dies.** Five of six sleeves have a candidate-level profit factor above 1.0 — including breakout (1.23, second best of the six) and pullback (1.09) — and both lose money as books. Breakout generates ~3,400 setups a year on the Nifty 500 and can hold ten; pullback generates ~5,900. Ranking the family by signal quality gives a materially different order than ranking it by NAV. **On this evidence the allocation rule — rank the day's setups by 126-day momentum, take the top ten — is subtracting more than the signals add**, and it needs its own test before any of these sleeves is judged again. The Donchian control refuses a comparable share of its plans and posts the worst NAV of all, so this is a property of the shape, not of FABLE's setups.

**stage2 is the only sleeve that behaves like a real effect.** `rs_lookback=63, vol_x=1.3, target_r=2` was chosen in **10 folds out of 10**, the only sleeve that never once changed its mind (next most stable are breakout and pullback at 8 of 10, and both lose money — so it is stability *plus* a positive curve that matters, not stability alone); the blind curve **beats its own hindsight reference** (6.47% / 0.70 against 5.14% / 0.56), which is the signature of an effect that is not fitted; and it is the only sleeve that survived the bad years, worst blind year -8.2% against 28-41% losses for breakout, pullback and SWING-X in 2018. It still loses to the index, trades 36 times a year and correlates 0.62 with rotation, so it is evidence of an effect rather than a strategy to fund.

**episodic has no edge at any level and should be retired.** It is the only sleeve with a profit factor below 1.0 (0.87) and a negative average net R, and the only one that is *not* slot-constrained — 97.2% of its plans were actually taken — so there is no book-construction excuse available. Negative in FABLE's in-sample window, its out-of-sample window, and here.

**SWING-X's breadth kill-switch is load-bearing but insufficient.** The stricter gate, 0.40, was chosen in 10 folds out of 10; the search never once preferred 0.35. It is the best sub-slice row in the family (9.37% / 0.50) — but the 32.5% CAGR / 1.29 Sharpe figure in circulation for SWING-X is **full-period in-sample** with no OOS curve ever exported. The honest number is 3.47% / 0.27 with a -46.0% drawdown.

**VCP's 30% EQ-STACK weight is not supported.** The sleeve returns 0.45% / 0.10 blind, and even the hindsight-best parameter set returns only 3.52% / 0.65 — there is no parameter choice, honest or dishonest, that makes it a 30% allocation. The slot-pressure excuse does not apply: VCP refuses only 36.5% of its plans, so its book is a fair reading of its signals. Its edge is real but thin and rare (PF 1.22, +0.84% per signal, **37 trades a year**). The one honest argument in its favour is decorrelation — at 0.22-0.34 against every other sleeve and 0.29 against rotation it is the least correlated thing in this study — but a 30% allocation to an uncorrelated 0.45% sleeve is still a 30% allocation to nothing.

**The breakout-shaped sleeves are one trade.** breakout, pullback, SWING-X and the Donchian control run at 0.69-0.80 monthly correlation to each other. Only VCP and episodic are genuinely decorrelated, and both return approximately nothing.

---

# The changepoint detector as an exposure throttle — hysteresis fixes the whipsaw, and it still does not pay

_Added 2026-08-01. Full document: [`results/reports/CPD_THROTTLE_REPORT.md`](../reports/CPD_THROTTLE_REPORT.md). Code: [`backtest/studies/wf_cpd_throttle.py`](../../backtest/studies/wf_cpd_throttle.py). Runs: `backtest/outputs/wf_cpd_throttle/{rotation,mom_lowvol,rotation_calmar,mom_lowvol_calmar}/`._

[`results/reports/LEAP_FASTREV_REPORT.md`](../reports/LEAP_FASTREV_REPORT.md) §5 found that the cheap changepoint score carries real information — the rotation book earns **+17.7% annualised** while the gate is quiet against **-5.1%** after it fires, and the episodes it finds unsupervised are Covid to the week, the 2018 midcap unwind and the 2022 bear — but that trading it directly returns **6.49% CAGR at -53.8%**, because **255 exposure switches** in 9.5 years is whipsaw. Its closing recommendation was to keep the score and change the prescription: an exposure throttle with **hysteresis** (the level that turns risk off is stricter than the one that turns it back on) and a **minimum dwell**. This is that study, run blind on both books under the house protocol.

The state machine turns risk down after `d_on` consecutive sessions above a trailing `q_on` severity quantile and restores it after `d_off = 10` below `q_off = q_on - 0.15`. Searched per fold on training data only: `q_on ∈ {0.85, 0.92}`, `e_low ∈ {0.5, 0.0}`, `d_on ∈ {3, 5}` — **plus a no-throttle cell**, placed first so ties resolve toward not trading.

**The whipsaw fix works completely.** Switches fall from 255 to **46** (rotation) and **48** (mom_lowvol) — a 4× cut against even the raw undwelt gate at the same threshold (190 at q0.85), leaving 23 episodes of median 22 sessions and 48 bps/yr of overlay friction (0.5 exposure units per switch at 20 bps per unit).

Blind, 2017-01-01 → 2026-07-24. **The row that matters is the constant-exposure control** — the throttle's own realised average exposure held every session with the balance in cash, which has the sizing and none of the timing, and is deliberately given hindsight so it is a harder bar than the throttle must clear:

| | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| *`wf_rotate3` leaderboard row* | *18.48%* | *0.97* | *-37.6%* | *0.49* |
| rotation, unthrottled continuous book | 20.29% | **1.00** | -39.4% | 0.52 |
| rotation, constant E = 0.873 (control) | 18.72% | **1.04** | -35.2% | 0.53 |
| **rotation + CPD throttle, BLIND (Sharpe selection)** | **19.46%** | **1.08** | **-29.1%** | **0.67** |
| rotation + CPD throttle, BLIND (Calmar selection) | 19.98% | **1.04** | -39.4% | 0.51 |
| *`wf_mom_lowvol` leaderboard row* | *28.89%* | *1.44* | *-35.6%* | *0.81* |
| mom_lowvol, unthrottled continuous book | 31.73% | **1.46** | -35.6% | 0.89 |
| mom_lowvol, constant E = 0.853 (control) | 27.99% | **1.51** | -31.1% | 0.90 |
| **mom_lowvol + CPD throttle, BLIND (Sharpe selection)** | 25.77% | **1.40** | **-24.3%** | **1.06** |
| mom_lowvol + CPD throttle, BLIND (Calmar selection) | 24.25% | **1.34** | **-24.3%** | 1.00 |

The unthrottled bars are *higher* than the leaderboard rows above them because the book here is one continuous simulation with only the overlay walked forward — no re-selection, no per-fold restart round trip. The throttle is therefore measured against a harder bar than the headline numbers, not an easier one.

**Against its own sizing control the throttle is noise on rotation (+0.91 pp, t = +0.71) and negative on `mom_lowvol` (-2.26 pp, t = -0.68).** Against the unthrottled book it is -1.31 pp (t = -0.90) and -6.74 pp (t = -1.61). Nothing in the study clears |t| = 2 under either selection metric.

**The drawdown reduction is real on `mom_lowvol` and fragile on rotation.** Switching selection from Sharpe to **Calmar** — one word, and arguably the more natural objective for a de-risking overlay — makes the 2020 fold pick `q0.92/0.5/5`, the slowest cell in the grid, which **never fires during the Covid crash at all** (2020 difference exactly 0.00 pp). Rotation's MaxDD returns to the unthrottled -39.4% and the whole 10-point gain disappears. `mom_lowvol` keeps its -24.3% under both metrics but pays 6-7 points of CAGR for it. A defensive overlay whose defence depends on which metric chose its parameters has not been shown to defend anything.

**The defect is the statistic, not the wrapper.** `tanh(|mean_recent - mean_older| / pooled_std)` is an *absolute* mean shift, so it cannot tell a crash from a melt-up: **14 of the 23 blind episodes fired into a rising NIFTY 500**, and the largest severity readings of the whole window are 11-18 December 2023, a midcap surge. The five costliest episodes are all rallies, led by 94 sessions from July to December 2022 during which the index rose 7.6% (-6.14 pp rotation, **-10.41 pp** mom_lowvol). Covid nets to about zero — the gate caught the crash to the week (2020-03-12 → 04-24, +4.23 / +6.36 pp saved) and then re-armed on the rebound (2020-05-15 → 06-16, -5.88 / -5.04 pp). **2025 is the one clean win**: three episodes into a falling market, +6.02 pp on rotation (-13.37% → -7.35%) and +5.59 pp on mom_lowvol.

**A wide forward spread is not a tradable edge, and this study is the cleanest demonstration of it in the repo.** The Calmar-selected rotation run separates **5.56% annualised after the gate is high from 24.81% after it is low** — nearly 20 points, the widest spread anywhere in this program — and converts it into 19.98% / 1.04 against a control at 19.05% / 1.03, t = +0.81. The high-severity population is a mix of crashes and melt-ups whose average is poor and whose variance is enormous.

**Blind selection chose no-throttle in 2 of 10 folds on both books under both metrics** — 2017 and 2018, the two shortest training windows — and switched it on in every fold from 2019. So this is not a quiet rejection; the search wanted the feature and the feature did not pay. Under Sharpe selection it picked **`q_on = 0.85` in all 8 throttled folds on both books, never the stricter 0.92**, and `d_on = 3` in 15 of 16 — training Sharpe consistently preferred the faster, more sensitive trigger, the opposite of what the blind record rewards.

**Do not add the throttle to either production book**, and drop `e_low = 0.0` from any future grid: it was selected in three fold-runs across the study and produced its worst numbers every time, including cutting mom_lowvol's +87.89% 2021 to +48.12%.

### Addendum: the signed severity closes the question

The follow-up above was run (`--signed`: arm only when `mean_recent - mean_older < 0`, thresholds and grid untouched, so the signed episodes are a strict subset of the unsigned ones — verified). It **repairs three of the four defects and does not change the verdict**:

| | CAGR | **Sharpe** | MaxDD | Calmar | switches | vs constant control |
|---|---:|---:|---:|---:|---:|---:|
| rotation, unsigned (Sharpe) | 19.46% | **1.08** | -29.1% | 0.67 | 46 | +0.91 pp (t = +0.71) |
| **rotation, SIGNED (Calmar)** | **19.98%** | **1.06** | **-32.0%** | **0.63** | **24** | +0.95 pp (t = +0.66) |
| rotation, SIGNED (Sharpe) | 19.04% | **1.03** | -32.2% | 0.59 | **24** | +0.75 pp (t = +0.35) |
| mom_lowvol, unsigned (Sharpe) | 25.77% | **1.40** | -24.3% | 1.06 | 48 | -2.26 pp (t = -0.68) |
| **mom_lowvol, SIGNED (both metrics)** | 28.58% | **1.44** | -32.0% | 0.89 | **24** | -0.58 pp (t = -0.22) |

**Fixed:** the `mom_lowvol` spread inversion (35.96% high / 31.12% low, pointing the wrong way, becomes a correctly ordered 22.85% / 33.67%); **Covid**, by exactly the intended mechanism — the crash episode arms on a shift of -31 to -86 bp and survives, the rebound episode arms on **+120 to +207 bp** and is correctly dropped, taking the 2020 fold from -5.01 pp to **+7.26 pp** on rotation and -0.56 pp to **+9.81 pp** on mom_lowvol; and the **selection-metric fragility** — rotation's drawdown is -32.2% under Sharpe and -32.0% under Calmar, against -29.1% / -39.4% unsigned. Switches halve again to 24.

**Not fixed — 2022 gets worse**, from -3.03 pp to **-12.94 pp** on rotation and -12.93 pp to **-18.13 pp** on mom_lowvol. The 94-session July-December rally episode *survives* (shortened to 56 sessions, cost up from -6.14 to -6.63 pp) because its trailing mean was still **negative** when it armed, while the 11-session episode that caught the actual May selloff is *dropped* because its trailing shift was **+46 bp**. **The sign is exactly as lagged as the severity** — same two 31-session windows — so it reports the move that already happened, and at turning points that is the opposite of the one coming. 12 of the 23 episodes survive; the 11 dropped outright were collectively worth -2.53 pp.

**Across all eight blind rows — both books, both selection metrics, signed and unsigned — not one beats its own constant-exposure control by as much as one standard error.** The best row in the study is signed rotation under Calmar selection at 19.98% / 1.06 / -32.0%, which gives up 0.09 pp of CAGR (t = -0.08) for 7.4 points of drawdown, stably across metrics — a reasonable risk trade, and still not alpha, since its own sizing control returns 19.57% / 1.02. **The regime-timing question is closed for this detector family; no further variants are worth running.**

---

# Two upgrades to the champion equity book — a holding buffer and a four-asset blend, both rejected blind

_Added 2026-08-01. Full document: [`results/reports/CHAMPION_UPGRADES_REPORT.md`](../reports/CHAMPION_UPGRADES_REPORT.md).
Code: [`backtest/studies/wf_champion_upgrades.py`](../../backtest/studies/wf_champion_upgrades.py).
Tests: `backtest/tests/test_wf_champion_upgrades.py` — **25 passed**.
Runs: `backtest/outputs/wf_champ_*/`._

`wf_mom_lowvol` is this leaderboard's best honest equity row at **28.89% / 1.44 /
−35.6%**. Two components validated elsewhere in this repo had never been pointed
at it: the **holding buffer** from `ML_RANKER_V2_REPORT` §2.2 (enter on the top
8, sell only when a name falls out of a wider top `exit_rank`) with
inverse-volatility weighting alongside it, and a **four-asset blend** that puts
GOLDBEES, SILVERBEES and LTGILTBEES on the menu and picks the mix blind before
each window opens — the stricter version of `blend_momlowvol_gold40`, whose 40%
gold was fixed by hand over the whole window rather than chosen per fold.

The equity sleeve is **frozen** at `top_n=8, vol_split=median` so the upgrades
cannot win by re-tuning book width. That freeze was verified rather than
asserted: against the real PIT store the frozen control and
`wf_csmom_variants.mom_lowvol_weights` agree at **max |NAV difference| =
0.000000** with **0 of 48 rebalance dates differing**, and the control's fold
returns are identical to the published run's in all eight folds where the
published run also chose width 8.

Blind out-of-sample, 2017-01-02 → 2026-07-24:

| Row | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Name turnover / yr |
|---|---:|---:|---:|---:|---:|---:|
| **Frozen top-8, no upgrade on the menu** | **30.83%** | **1.48** | -38.5% | 0.80 | 9/10 | 7.32× |
| Study 1 — buffer × weighting, 8 combos | 29.67% | 1.43 | -40.8% | 0.73 | 9/10 | 6.87× |
| Study 2 — four-asset blend, 19 combos | 25.68% | 1.63 | -27.0% | 0.95 | 9/10 | — |
| Study 2 ablation — gold-only menu, 4 combos | 25.89% | **1.65** | -27.0% | 0.96 | 9/10 | — |
| *`wf_mom_lowvol` — the published equity bar* | *28.89%* | *1.44* | *-35.6%* | *0.81* | *9/10* | — |
| *`blend_momlowvol_gold40` — the published blend bar* | *25.24%* | ***1.77*** | *-24.6%* | ***1.03*** | — | — |

**Study 1: blind selection took the buffer in 2 of 10 folds and lost in both.**
It chose no-buffer in 8 of 10 and equal weight in **10 of 10** — inverse-vol was
never selected once. The two folds that took `exit_rank=16` returned +52.82% and
−8.28% against the control's +54.11% and −0.97%, so the paired difference is
−1.29 pp and −7.31 pp: mean −0.86 pp, **0 wins in 10**, t = −1.18. All the damage
landed in 2018, the one down year in the window, and the stitched drawdown
widened from −38.5% to −40.8%.

**The turnover saving was real and it still did not pay.** Held continuously
(in-sample diagnostic, not quotable), name turnover falls monotonically with the
cutoff — 6.97× at no-buffer to **4.43× at `k24`, a 36% cut** — and CAGR does not
follow: `nobuf` 29.84%, `k12` **26.52%**, `k16` 29.91% at the family's deepest
drawdown (−45.4%), `k24` 28.88%. A real effect would order itself in the cutoff;
this one does not. **What the buffer saves in friction it more than loses in
stale holdings** — plausibly because a stale name is 12.5% of an 8-name book
against 5% of the 20-name book where the buffer was first measured, and because
a volatility screen is already a stability filter, so a name that has fallen out
of the top 8 *within the calm half* has genuinely deteriorated rather than
jittered. Even with full hindsight the buffer is a bad trade: best-in-sample
`k16_equal` returns 31.90% / 1.475 / **−45.3%** against `nobuf_equal`'s 31.50% /
1.466 / **−35.6%** — 0.40 pp of CAGR for 9.7 more points of drawdown, Calmar 0.70
against 0.88. **The `ml_ranker_v2` buffer result does not generalise from a wide
unscreened book to a narrow screened one** (there, blind, it helped: 24.75% →
25.35%).

**Study 2: blind selection converged on almost exactly the 40% gold the
published blend fixed by hand.** It kept a defensive sleeve in 8 of 10 folds and
ramped monotonically — 0%, 0%, 30%, then **40% gold for six consecutive folds**,
then 50%. **It funded silver or gilt exactly once** (2022, `thirds`) **and lost
doing it**: restricting the menu to gold changes that one fold from +14.10% to
+15.95% and improves the whole row to 25.89% / 1.65. Widening the defensive menu
beyond gold bought nothing. The rejection was on the merits, not by default —
silver posted *higher* CAGR than gold at all three equity weights and *lower*
Sharpe at all three, and train Sharpe is the house objective; gilt was the worst
defensive at every weight.

**Walk-forward weighting does not beat the hand-fixed 40%.** The blind blend
appears to win on CAGR by 0.44 pp while giving up 0.14 of Sharpe, 2.4 points of
drawdown and 0.08 of Calmar — but **the CAGR win is entirely 2017**, worth
+27.76 pp of the difference, and the blend beats `gold40` in only 3 of 10
calendar years. Start both at 2018-01-01 and the ranking reverses on every metric
at once: blind blend 22.72% / 1.47 / −27.0% / 0.84 against `gold40`'s **25.06% /
1.70 / −24.6% / 1.02**. 2017 is also not what the study was testing — the blind
blend's equity sleeve is frozen at top-8 where `gold40`'s component held top-25
that year (+54.11% against +44.39%), *and* blind selection happened to decline
gold entirely in the best equity year of the decade. Both differences flatter the
blend and neither is "choosing the mix per fold beats fixing it". **Adaptivity
bought variance, not edge.**

**One thing does survive: the blend is not fitted.** Both blind blends beat their
own hindsight reference (25.68% and 25.89% against `eq0.6_gold`'s 24.42%) — a
negative honesty gap, the same signature `stage2` showed in the swing study. The
buffer search has this study's largest positive gap at −2.23 pp, which is another
way of saying the buffer only ever looked good with hindsight.

**No new champion, and the near-miss should not be quoted as one.** The
no-upgrade control at **30.83% / 1.48 / −38.5%** beats `wf_mom_lowvol` on CAGR by
1.94 pp and Sharpe by 0.04 — but `top_n=8` was frozen here *because it was the
modal winner of the published study's own per-fold search*, which is a parameter
pinned with hindsight, not chosen blind. What the row measures is the cost of the
width search: pinning bought +1.94 pp of CAGR and +2.9 points of drawdown, for
Calmar **0.80 against 0.81** — a wash risk-adjusted. It belongs beside
`wf_mom_lowvol` as a PINNED row, not above it. **The production recommendation is
unchanged: `wf_mom_lowvol` for the equity book, `blend_momlowvol_gold40` for the
blend.**

**Caveat, stated once.** Ten folds is ten observations and no paired difference
in this study clears |t| = 2, so the strict reading of every rejection here is
"the upgrade bought nothing", not "the upgrade is proven harmful". What raises
confidence above the t-statistic is that the losses are unanimous in direction —
0 wins in 10 for the buffer, 0 in 10 for the wider defensive menu — and that the
fixed-rule diagnostics agree with the blind rows.
