# The full grid — every strategy family, top-500 vs top-750

_Generated 2026-07-29. Runs: `backtest/outputs/wf_<family>_<universe>/`._

`results/reports/all_market_universes_section.md` asked whether widening the universe helps, using the three momentum families. It found no consistent direction and concluded that **widening the universe is a bet on your filter, not on the names you have added**. That conclusion rested on three families. This document runs the same blind protocol on *every* engine-runnable family — eight of them, including a stock-picker and an event-driven breakout system that are not momentum books at all — and asks whether it survives contact with the full library.

**It does not survive in the form it was stated, and it fails in an instructive way.** The short version is at [the reading](#the-reading); the matrix is first.

## Protocol

Identical for every cell, which is the only reason the cells can be compared.

|  |  |
|---|---|
| Price panel | `data/db/all_market_adjusted.parquet` — survivorship-free, back-adjusted for the 707 curated corporate actions |
| Universe | month-end liquidity bands, forward-filled causally. **top500** = band top500; **top750** = + band 501_750. Non-ETF EQ/BE only, ≥ ₹1 cr median turnover over 63 sessions on top |
| Train | expanding window from 2016-01-01 (the database starts there) |
| Test | 12-month blind folds, 2018-01-01 → 2026-07-24 (9 folds) |
| Selection | highest train Sharpe, locked before the window opens |
| Costs | Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital |
| Grids | identical to each family's own Nifty-500 run |

Five families are new to this panel (`csmom`, `calm_fresh`, `mtf_trend`, `hitpicks`, `donchian`); three were already run and are read from their existing outputs, not recomputed. Every family's scoring code is *imported* from the module that defines it rather than copied, so a row here and its Nifty-500 counterpart differ in the panel and the universe and in nothing else. `calm_fresh` re-verifies its score against `wf_rotate3::rotate3_score` on sampled dates of this panel at the start of every run.

### The window caveat, stated once and meant throughout

The all-market database begins 2016-01-01, so this study trains from 2016 and tests **2018-2026**. The Nifty-500 leaderboard trains from 2014 and tests **2017-2026**. Those are different windows and 2017 was a strong year for Indian mid- and small-caps, so the `nifty500` column below is flattered relative to everything else and **is not a control**. The control is `top500`: same panel, same window, same code, differing from `top750` only in width.

## The matrix

Blind out-of-sample, 2018-01-01 → 2026-07-24. Each cell is CAGR / Sharpe / MaxDD. **Stability** counts the distinct parameter combinations the walk-forward chose across the folds — a low number means the grid search kept landing in the same place, a high one means it never settled.

| Family | **top500** | **top750** | Stability | Fold hits | nifty500 † |
|---|---:|---:|---:|---:|---:|
| Naive momentum | 16.1% / **0.70** / -51% | 22.1% / **0.90** / -50% | 2/9 / 2/9 | 5/9 / 6/9 | *21.1% / 0.92 / -52%* |
| RAM-15 risk-adjusted momentum | 17.0% / **0.78** / -49% | 12.9% / **0.64** / -48% | 3/9 / 3/9 | 5/9 / 6/9 | *19.1% / 0.93 / -38%* |
| Keep-Winners Rotation | 17.3% / **0.84** / -42% | 16.1% / **0.79** / -45% | 3/9 / 4/9 | 7/9 / 6/9 | *18.5% / 0.97 / -38%* |
| Relative strength / CSMOM ‡ | 13.6% / **0.66** / -59% | 14.0% / **0.67** / -57% | 4/9 / 2/9 | 6/9 / 5/9 | *19.2% / 0.97 / -45%* |
| Calm-Momentum, fresh top-N ‡ | 15.8% / **0.81** / -42% | 13.3% / **0.72** / -48% | 3/9 / 4/9 | 8/9 / 7/9 | *16.4% / 0.95 / -38%* |
| Multi-timeframe trend (S6) ‡ | 9.6% / **0.50** / -57% | 8.3% / **0.45** / -60% | 2/9 / 2/9 | 4/9 / 5/9 | *13.8% / 0.70 / -57%* |
| Bull-Score / Hitpicks V6 ‡ | 2.3% / **0.22** / -51% | 7.0% / **0.50** / -47% | 3/9 / 2/9 | 5/9 / 5/9 | *4.6% / 0.36 / -40%* |
| Donchian breakout (event mode) ‡ | -9.0% / **-0.30** / -61% | -21.4% / **-0.89** / -88% | 1/9 / 5/9 | 3/9 / 2/9 | *—* |

‡ new in this document. † different panel *and* different window (2017-2026, PIT Nifty 500 prices); Donchian has no Nifty-500 walk-forward at all, only the fixed-parameter demo in `outputs/demo_donchian20_pit` (-3.23% CAGR, -0.03 Sharpe, 2020-2026).

### Benchmarks over the same dates

Buy-and-hold price indices, measured on the exact window the strategy rows cover. The microcap index is the honest bar for `top750`: beating NIFTY500 while trading small names proves nothing if plain small-cap beta did better.

| Benchmark | CAGR | **Sharpe** | MaxDD | Sub CAGR (from 2020-07-01) | Sub Sharpe |
|---|---:|---:|---:|---:|---:|
| *NIFTY500 buy & hold* | *10.92%* | ***0.71*** | *-38.3%* | *17.65%* | *1.20* |
| *NIFTY_MIDCAP150 buy & hold* | *14.16%* | ***0.83*** | *-44.2%* | *25.81%* | *1.46* |
| *NIFTY_SMALLCAP250 buy & hold* | *10.88%* | ***0.63*** | *-60.8%* | *27.19%* | *1.40* |
| *NIFTY_MICROCAP250 buy & hold* | *14.51%* | ***0.74*** | *-71.2%* | *35.94%* | *1.58* |

Only 2 of the 16 strategy cells clear the NIFTY_MIDCAP150 Sharpe of 0.83, and the best of them reaches 0.90. That is the first thing to notice about the matrix and it has nothing to do with universe width.

## Does widening help? The per-family delta

Change from a family's own `top500` control to its `top750` run — the clean read on width, since nothing else moves.

| Family → top750 | ΔCAGR | ΔSharpe | ΔMaxDD | Mean fold Δ | Folds won | t |
|---|---:|---:|---:|---:|---:|---:|
| Naive momentum | +6.07 pp | +0.19 | +1.2 pp | +7.91 pp | 5/9 | +0.75 |
| RAM-15 risk-adjusted momentum | -4.14 pp | -0.14 | +1.4 pp | -6.30 pp | 5/9 | -0.87 |
| Keep-Winners Rotation | -1.20 pp | -0.05 | -2.9 pp | +0.43 pp | 3/9 | +0.09 |
| Relative strength / CSMOM | +0.37 pp | +0.01 | +1.6 pp | +1.07 pp | 5/9 | +0.18 |
| Calm-Momentum, fresh top-N | -2.44 pp | -0.09 | -6.4 pp | -1.58 pp | 4/9 | -0.48 |
| Multi-timeframe trend (S6) | -1.27 pp | -0.05 | -3.9 pp | -1.47 pp | 4/9 | -0.35 |
| Bull-Score / Hitpicks V6 | +4.77 pp | +0.28 | +4.2 pp | +4.72 pp | 6/9 | +1.62 |
| Donchian breakout (event mode) | -12.41 pp | -0.59 | -27.8 pp | -11.64 pp | 0/9 | -5.04 |

Max drawdown is negative, so a **positive** ΔMaxDD means a shallower drawdown.

**Among the 7 rebalanced books, not one difference clears |t| = 2.** The largest is Bull-Score / Hitpicks V6 at +1.62. Pooling all 63 of their paired fold observations gives a mean of +0.68 pp with t = +0.30 — and pooling *overstates* the evidence, because the families trade the same market in the same years and their errors are correlated, so the true degrees of freedom are nearer nine than 63. Every headline gap in the ΔCAGR column for those seven rows is consistent with noise.

**Donchian breakout (event mode) is the exception, and it is emphatically not noise:** t = -5.04, and top750 lost to top500 in 9 of 9 folds. It is also the only family here that is not a rebalanced book, and that is the reason — see [below](#the-one-family-where-width-genuinely-matters).

## One year decides it

For the books, the paired differences are not spread across the folds. They are concentrated in **2021**, the year Indian small-caps ran hardest:

| Family, 2021 fold | top500 | top750 | Δ |
|---|---:|---:|---:|
| Naive momentum | +57.9% | +139.0% | +81.1 pp |
| RAM-15 risk-adjusted momentum | +55.2% | +32.4% | -22.8 pp |
| Keep-Winners Rotation | +59.1% | +84.7% | +25.6 pp |
| Relative strength / CSMOM | +53.6% | +95.3% | +41.7 pp |
| Calm-Momentum, fresh top-N | +49.5% | +46.8% | -2.7 pp |
| Multi-timeframe trend (S6) | +36.1% | +37.4% | +1.3 pp |
| Bull-Score / Hitpicks V6 | +39.1% | +45.3% | +6.3 pp |
| Donchian breakout (event mode) | +14.9% | -10.0% | -24.8 pp |

Drop that single fold and the picture inverts. Mean paired fold difference, with and without 2021:

| Family | Mean Δ, all folds | Mean Δ, ex-2021 |
|---|---:|---:|
| Naive momentum | +7.91 pp | -1.24 pp |
| RAM-15 risk-adjusted momentum | -6.30 pp | -4.24 pp |
| Keep-Winners Rotation | +0.43 pp | -2.72 pp |
| Relative strength / CSMOM | +1.07 pp | -4.01 pp |
| Calm-Momentum, fresh top-N | -1.58 pp | -1.44 pp |
| Multi-timeframe trend (S6) | -1.47 pp | -1.82 pp |
| Bull-Score / Hitpicks V6 | +4.72 pp | +4.53 pp |
| Donchian breakout (event mode) | -11.64 pp | -9.99 pp |

Pooled over the books, the mean goes from +0.68 pp to -1.56 pp (t = -0.86) — **the sign flips**. Naive momentum, the family whose +6 points of CAGR is the single most quoted number in the earlier study, has a mean fold difference of -1.24 pp once 2021 is removed. Its entire advantage from widening is one fold in which the wider net happened to catch a set of small-caps that tripled.

Donchian breakout (event mode) is again the exception: its penalty is -11.64 pp with 2021 and -9.99 pp without it. Removing the pivot year barely moves it, because its loss is not a small-cap-beta story — it is structural.

## Sub-slice, 2020-07-01 onward

The post-COVID run, on the same footing as the sub-slice tables elsewhere in the leaderboard.

| Family | **top500** | **top750** |
|---|---:|---:|
| Naive momentum | 28.9% / **1.10** / -37% | 38.0% / **1.34** / -36% |
| RAM-15 risk-adjusted momentum | 28.4% / **1.14** / -28% | 22.7% / **1.01** / -30% |
| Keep-Winners Rotation | 28.1% / **1.23** / -27% | 28.5% / **1.25** / -30% |
| Relative strength / CSMOM | 30.2% / **1.23** / -32% | 30.3% / **1.23** / -32% |
| Calm-Momentum, fresh top-N | 26.2% / **1.24** / -21% | 26.0% / **1.23** / -29% |
| Multi-timeframe trend (S6) | 23.9% / **0.98** / -29% | 24.5% / **0.99** / -30% |
| Bull-Score / Hitpicks V6 | 12.9% / **0.80** / -29% | 19.1% / **1.12** / -26% |
| Donchian breakout (event mode) | -2.2% / **0.04** / -47% | -15.8% / **-0.54** / -76% |

## The reading

**Which families gain from the wider universe?** On Sharpe, 3 of 8: Naive momentum, Relative strength / CSMOM, Bull-Score / Hitpicks V6. The other 5 lose: RAM-15 risk-adjusted momentum, Keep-Winners Rotation, Calm-Momentum, fresh top-N, Multi-timeframe trend (S6), Donchian breakout (event mode). But the delta table is the reason not to write that sentence as a finding. For the seven rebalanced books no difference is distinguishable from zero, the split is the coin-toss you would get from noise alone, and it reverses when one of nine folds is removed. The eighth family, Donchian, is not a book and is a genuine and large negative — treated separately below.

**Does "widening is a bet on your filter" hold across all families?** Not as a predictive statement, and the full matrix is what shows it. The three-family version of the claim was built on a plausible mechanism: selective scores that penalise volatility and extension should decline most of the added names, so a good filter converts a wider pool into better choices while a crude one just buys junk. On eight families that mechanism does not sort the results. The families whose Sharpe improves most are **Bull-Score / Hitpicks V6** (+0.28) and **Naive momentum** (+0.19) — opposite ends of the selectivity range. Naive momentum has no quality filter beyond a positive trailing return; Bull-Score has the most restrictive gate in the library, a nine-point score threshold with a sector gate and an index-level cash overlay. The families in the middle, whose filters are exactly the volatility-and-extension screens the mechanism is about — Calm-Momentum, fresh top-N (-0.09), Keep-Winners Rotation (-0.05), RAM-15 risk-adjusted momentum (-0.14) — all move the other way. If filter quality were the lever, that ordering would not look like this.

**What the matrix does support** is the weaker and more useful half of the original claim: *the added names are not a source of return in themselves.* For a rebalanced book, widening changes performance by a couple of points in either direction, unpredictably, while the 501-750 band traded a median of well under ₹2 cr a day for the first five years of the window. That is a real cost and a real capacity ceiling in exchange for a difference the data cannot sign. The practical conclusion is not "pick the right filter and widen" but **"for a ranked book, width is not a lever — spend the effort elsewhere."**

**The sharper replacement for the filter story is about book construction, not filter quality.** What separates Donchian from the seven books is not that its filter is worse; it is that it does not *rank*. A book that scores the whole universe and takes the best ten is largely indifferent to how many names it declines, which is why widening does so little to any of them, good filter or bad. A system that fills a fixed number of slots with whatever fires next has no way to decline anything, so every extra name is extra competition for scarce capital, and the extra names are the worst ones. If there is a rule here it is **"widening is safe for a ranker and dangerous for a queue"** — which is a claim about how the book is built, not about how selective the score is, and it rests on one family.

**The one thing that does separate the families is not width at all.** The spread down the `top500` column — from 0.84 to -0.30 Sharpe — is several times larger than any family's movement across the two columns. Which strategy you run matters far more than how wide you run it, and both matter less than whether you beat mid-cap beta, which most of these rows do not.

## Notes on the families new to this panel

### The Bull-Score sector gate survived the coverage test

The sector gate needs a sector for every name it might hold, and the all-market universe contains names the two reference files were never built for. Unclassified names *bypass* the gate rather than being dropped by it — dropping them would quietly delete the delisted companies, the bias this whole database exists to remove — so poor coverage would turn the gate into a restriction on whichever names happen to be documented. The rule set before the run: if the classified share of the **eligible** universe falls below 60% in any year, the gate is not measurable and the `n_sectors_allowed` axis is dropped.

| Universe | Worst-year classified share of eligible names | That year | Gate |
|---|---:|---:|---:|
| top500 | 68.9% | 2016 | **kept** |
| top750 | 63.7% | 2016 | **kept** |

Both universes clear the bar, so **the gate was kept on both and nothing was dropped**; the fallback logic is implemented and documented in `backtest/wf_sectors.py` but was not triggered. Two things make the coverage better than the raw symbol lists suggest. First, coverage is measured on the eligible universe on a given day, not on the list of every name that was ever a member — the undocumented names are disproportionately ones that were briefly liquid and then were not. Second, `wf_sectors.all_market_sector_map` keys the map on the union of both reference files instead of on the PIT file alone, which adds 401 symbols. It **agrees with `wf_hitpicks.load_sector_map` on all 1,075 shared symbols**, so the hitpicks `top500` cell is the same classification the Nifty-500 run used, applied to a panel that knows more names.

Worth recording separately: with only 11 classified sectors, `n_sectors_allowed=12` admits every one of them and therefore turns the gate **off**. The walk-forward chose an off setting in 5/9 on top500 and 3/9 on top750. Given the chance to reject the sector gate, the blind protocol frequently took it.

### The one family where width genuinely matters

The brief allowed skipping the event-mode family if the harness did not adapt cheaply. It did adapt cheaply, so it was run rather than assumed. `build_donchian_signals` is vectorised over the whole store and depends only on the breakout window and the trend filter, so one signal list per parameter pair is built once and `run_event_backtest` slices it per fold; a fold-year costs about a second. Donchian was worth the twenty minutes because it is the one shape whose relationship with universe width has a mechanism the books do not have.

**A ranked book and an event system consume a wider universe differently.** A monthly book ranks every eligible name and takes the top ten; adding 250 names changes the book only if some of them out-rank the incumbents, and mostly they do not, which is why the seven book rows barely move. Donchian does not rank — it fills ten concurrent slots with whatever breaks out next, first come first served. Widening the universe therefore does not give it better choices, it gives it *more competition for a fixed resource*, and since the added band is the least liquid and most erratic part of the market, the extra breakouts crowding into those slots are worse than the ones they displace.

The signal counts show the crowding directly: for `d20_ma100`, top500 generates 39,264 breakout signals over the window and top750 generates 54,422 — 1.4× as many chasing the same ten slots.

The result is the largest and only statistically clear effect in this document: -9.0% CAGR at top500 against -21.4% at top750, a Sharpe drop of -0.59, a maximum drawdown that goes from -61% to -88%, and top750 losing in 9 of 9 folds (t = -5.04).

**Two honest qualifications.** First, the strategy does not work on either universe — both cells lose money, consistent with the -3.23% CAGR the fixed-parameter Nifty-500 demo already reported, and the walk-forward makes it worse rather than better because the grid is choosing among variants of a losing system. A 20-day breakout above a 200-day average, bought at the next open with a 2R target, does not clear its costs on Indian equities over 2018-2026. Reading "widening hurts" off a strategy with no edge means reading how fast it loses, not how much edge it gave up. Second, one family is one family; the mechanism above is a post-hoc explanation of a t = -5.04 that was not predicted in advance. It is a hypothesis worth testing on a slot-limited system that actually works, not a result to carry forward as established.

### The multi-timeframe monthly leg still never binds

On top500 the daily+weekly legs admit a median of 161 names (min 11, max 407), and adding the monthly leg removes a median of 0 of them, binding at all on 8.6% of dates. `close > SMA200` spans about nine and a half months, so it very nearly implies `monthly close > 10-month SMA`. The `require_monthly_up` axis is therefore not a real degree of freedom on this panel either — the walk-forward chose `True` in every fold of both universes, which costs it nothing.

## Runs and how to reproduce

```bash
cd backtest
for uni in top500 top750; do
  for fam in csmom calm_fresh mtf_trend hitpicks donchian; do
    python3 wf_all_market.py --family $fam --universe $uni \
      --out outputs/wf_${fam}_${uni}
  done
done
cd .. && for r in backtest/outputs/wf_*_top{500,750}/; do
  python3 results/app/visualiser/plot_report.py "$r" \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
python3 backtest/studies/report_full_grid.py --out results/reports/FULL_GRID_500_750.md
```

`momentum`, `ram15` and `rotate3` are not in that loop: their runs predate this document and are read as they stand.

| Run directory | CAGR | Sharpe | MaxDD | Rebalance | Grid |
|---|---:|---:|---:|---:|---:|
| `backtest/outputs/wf_momentum_top500` | 16.05% | 0.70 | -51.4% | monthly | `lookback=63,126,252;top_n=10,15,25` |
| `backtest/outputs/wf_momentum_top750` | 22.12% | 0.90 | -50.2% | monthly | `lookback=63,126,252;top_n=10,15,25` |
| `backtest/outputs/wf_ram15_top500` | 17.03% | 0.78 | -49.1% | monthly | `w6m=0.5,0.7,0.9;n_hold=10,15,20` |
| `backtest/outputs/wf_ram15_top750` | 12.89% | 0.64 | -47.7% | monthly | `w6m=0.5,0.7,0.9;n_hold=10,15,20` |
| `backtest/outputs/wf_rotate3_top500` | 17.34% | 0.84 | -41.7% | monthly | `keep_rank=15,25,40;max_keep=5,7;book=10,15` |
| `backtest/outputs/wf_rotate3_top750` | 16.14% | 0.79 | -44.6% | monthly | `keep_rank=15,25,40;max_keep=5,7;book=10,15` |
| `backtest/outputs/wf_csmom_top500` | 13.62% | 0.66 | -59.0% | monthly | `lookback=126,252;skip_recent=0,21;top_n=25,50` |
| `backtest/outputs/wf_csmom_top750` | 13.99% | 0.67 | -57.4% | monthly | `lookback=126,252;skip_recent=0,21;top_n=25,50` |
| `backtest/outputs/wf_calm_fresh_top500` | 15.77% | 0.81 | -41.6% | monthly | `n=10,20,30;gate_strict=true,false` |
| `backtest/outputs/wf_calm_fresh_top750` | 13.32% | 0.72 | -48.0% | monthly | `n=10,20,30;gate_strict=true,false` |
| `backtest/outputs/wf_mtf_trend_top500` | 9.62% | 0.50 | -56.5% | monthly | `top_n=20,40;require_monthly_up=true,false` |
| `backtest/outputs/wf_mtf_trend_top750` | 8.35% | 0.45 | -60.4% | monthly | `top_n=20,40;require_monthly_up=true,false` |
| `backtest/outputs/wf_hitpicks_top500` | 2.27% | 0.22 | -51.5% | weekly | `min_score=6,7,8;n_sectors_allowed=8,10,12` |
| `backtest/outputs/wf_hitpicks_top750` | 7.04% | 0.50 | -47.3% | weekly | `min_score=6,7,8;n_sectors_allowed=8,10,12` |
| `backtest/outputs/wf_donchian_top500` | -9.00% | -0.30 | -60.6% | event | `lookback=20,55;trend_ma=100,200;target_r=2,3` |
| `backtest/outputs/wf_donchian_top750` | -21.41% | -0.89 | -88.4% | event | `lookback=20,55;trend_ma=100,200;target_r=2,3` |

## Known limits

- **Nine folds is not enough to answer the question this document asks.** That is the headline result, not a caveat bolted on to it. The t-statistics are reported precisely so nobody reads the ΔCAGR column as a ranking.

- **The 501-750 band is thin.** It traded a median of ₹0.68-1.66 cr a day from 2016 to 2020. On ₹10 lakh with a ten-name book each position is ~₹1 lakh, which is a material share of a day's volume in that band in the early years. The backtest charges 5 bps of slippage and no market impact, so the `top750` column is optimistic in a way the `top500` column is not — which cuts against widening beyond what the tables show.

- **Sub-40% corporate actions are still unadjusted.** The repair pass keys off a >40% one-day move detector, so a 1:2 bonus (-33%) survives. `results/record/provenance/all_market_adjusted/REPORT.md` §3 quantifies it. In a 500-750 name cross-section a stray bonus step is one name's noise.

- **Two universes, one market, one regime sequence.** 2018-2026 contains one crash and one very long bull run, and as the pivot-year table shows, a single small-cap melt-up decides the sign of the whole comparison.

- **Fold boundaries cost a round trip.** Every fold starts flat, so all rows are penalised identically.

- **The bands are liquidity, not size.** `top750` means the 750 most traded non-ETF EQ/BE names, which is not the 750 largest. For true size buckets use `db/all_market_universes_mcap.parquet` (AMFI, 2018+).
