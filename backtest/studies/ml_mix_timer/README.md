# `ml_mix_timer` — anchored asset-mix timer

The second redesigned ML attempt, built directly on the diagnosis in
`results/reports/ML_ALLOCATOR_REPORT.md`. Findings and numbers live in
`results/reports/ML_MIX_TIMER_REPORT.md`; this file is the map of the code.

## What the previous attempt taught us

1. **Choosing between our strategy sleeves is a no-op.** The six equity sleeves
   are 0.84 correlated on the blind window. Gold is 0.07 correlated to them,
   gilt 0.00. The only decision with consequences is equity vs gold vs gilt vs
   cash.
2. **An unanchored model collapses to equal weight.** Its conviction decayed
   every year as the training window grew, bottoming out in 2025 — the one year
   conviction was worth anything. It held 11.6% gold through a +71.8% gold year.

## The redesign

**Four assets, not nine sleeves.** `equity` (the `wf_rotate3` walk-forward OOS
curve), `gold` (GOLDBEES), `gilt` (LTGILTBEES, genuinely absent before
2019-11), `cash` at 0%.

**The model outputs a bounded tilt, not a portfolio.** It starts from the
champion static mix and may move at most **±15pp per asset per month** away from
it, hard-clipped. With no edge the tilts are noise inside the clip and the book
degrades towards the anchor rather than towards equal weight — the downside is
bounded by construction, which is what makes the increment measurable.

**Two anchors, both reported.** `primary` = 55% equity / 40% gold / 5% cash;
`sixty_forty` = 60/40, the undiluted mix `wf_gold_overlay_ext` chose for five of
the seven blind years and the one the prior report published. No part of the
verdict rests on which anchor was picked.

## Layout

| file | what it is |
|---|---|
| `assets.py` | the four-asset panel, the pre-2017 training extension and its documented bias |
| `breadth.py` | PIT Nifty 500 breadth (share of members above their 200DMA), cached |
| `features.py` | 15 monthly causal features: 9 per-asset, 6 cross-asset |
| `tilts.py` | the anchors, the ±15pp clip, and the exact projection onto it |
| `models.py` | pooled `(month, asset)` dataset; logistic / HistGB / ridge |
| `portfolio.py` | monthly drift-aware book, next-close execution, turnover costs |
| `metrics.py` | CAGR / Sharpe / Sortino / MaxDD / Calmar / alpha+beta |
| `run.py` | the walk-forward, the benchmarks, the timing controls, the artefacts |
| `tests.py` | 22 pins on causality, leakage, the clip, the lag and the costs |

## Protocol

|  |  |
|---|---|
| Decisions | monthly, at the last session of the month |
| Execution | next close; new weights first earn on `t+2` |
| Blind window | 2020-01-02 → 2026-07-24 (80 decisions) |
| Retrain | yearly, expanding; the model trading year *Y* sees only rows whose **label window closed** on or before 31 Dec *Y-1* |
| Cost | 10bps one-way on turnover; re-scored at 50bps |
| Seeds | 3 for HistGB (the only stochastic estimator) |

## Reproduce

```bash
cd backtest/studies/ml_mix_timer
python3 tests.py           # 21 pins, ~25s
python3 tests.py --slow    # adds the breadth-causality rebuild (22 pins), ~3 min
python3 run.py             # ~2 min CPU
```

`breadth.py` reads the entity-aware canonical adjusted tape, then applies the
official point-in-time Nifty 500 membership gate.  It caches the result to
`outputs/breadth_canonical.parquet`; the old `outputs/breadth.parquet` is a
legacy PIT-CSV cache and is ignored by default.  Use
`python3 breadth.py --legacy-pit-prices` only for historical diagnostics.

## Caveats

- **Cash earns 0%.** The books here hold little cash, so this matters less than
  it did for the previous study, but it is still a small understatement.
- **The pre-2017 equity extension is in-sample.** `assets.py` documents the
  measured size of the bias and `run.py` re-runs the entire study without it.
- Everything underneath inherits `backtest/README.md` §9 — the glitch filter,
  the cost model, the no-delisting-loss caveat.
