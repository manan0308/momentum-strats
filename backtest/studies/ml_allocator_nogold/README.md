# ML meta-allocator, no-gold variant — can the model tell our strategies apart?

The parent study (`backtest/studies/ml_allocator/`) concluded that the only allocation
decision that mattered was gold. This is the same study with **gold and gilt
deleted from the universe**, so the model must allocate purely between six
equity strategy sleeves and cash. It isolates whether the paper's logic
(DMN / Momentum Transformer, Sharpe loss) finds *any* exploitable difference
among the sleeves themselves.

The question it answers: **does ML meta-allocation beat equal weight across our
six strategies?** Short answer: **no** — marginally and seed-dependently at
10bps, clearly not at 50bps, and never on CAGR. See
`REPO/results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md`.

```
sleeves.py       the 7 return streams (6 wf-OOS curves + cash) + masks + benchmark indices
features.py      the paper's 12 DMN inputs (returns, MACD, changepoint nu/gamma)
portfolio.py     weekly-rebalanced drift-aware simulator (+ a slow reference)
models.py        linear / LSTM-DMN / Momentum-Transformer encoders, capped softmax
train.py         expanding-window walk-forward, Sharpe loss, early stopping
benchmarks.py    the four equity-only bars to clear
metrics.py       CAGR/Sharpe/Sortino/MaxDD/Calmar + alpha-beta regressions
interpret.py     attention-by-lag and permutation importance (deck §4)
run.py           orchestrator -> outputs/ (incl. the weights-over-time pack)
interpret_run.py interpretability pass -> outputs/
analyse.py       every number the report quotes, sourced from outputs/
decompose.py     splits the book into a cash call and a selection call
tests.py         12 correctness pins; run this first
outputs/         artefacts (run contract + comparison + weights + diagnostics)
```

```bash
cd backtest/studies/ml_allocator_nogold
python3 tests.py          # 12 pins, ~5s
python3 run.py            # 3 archs x 3 seeds x 7 folds, ~12 min on CPU
python3 interpret_run.py  # attention + feature importance
python3 analyse.py        # descriptive tables
python3 decompose.py      # cash-call vs selection-call split
```

## The diff from the parent

Only two files differ in substance:

- `sleeves.py` — `ETF_SLEEVES` is now empty, so the universe is the six
  strategy curves plus cash. Nothing else changed; the availability mask is
  retained (uniformly true after warm-up) so the simulator, training loss and
  test pins stay bit-identical.
- `benchmarks.py` — the two gold-dependent bars are gone. `equal_weight_all` is
  dropped as well because with the ETFs removed it *is*
  `equal_weight_strategies`. Added: `rotation_100` (100% `rotate3`) and
  `best_single_hindsight_<sleeve>`, which holds whichever sleeve turned out best
  over the blind window. The hindsight bar is not achievable live and is
  labelled as such; it is the ceiling on single-sleeve picking.

`run.py` additionally writes the weights-over-time pack (`weights_{arch}.csv`,
per-seed weights, monthly and yearly heatmaps, `conviction.csv`) because the
point of this variant is to see what the model does, not only what it scores.
`analyse.py` and `decompose.py` are new and purely descriptive — they re-fit
nothing.

Features, architectures, loss, folds, seeds, cadence, execution lag, cost model
and the 50% cap are unchanged.

## What the run found

- All three architectures land within noise of equal weight at 10bps (1.203 /
  1.168 / 1.157 vs 1.139) and **below** it at 50bps (1.103 / 1.109 / 1.085 vs
  1.127). None beats holding `calm_fresh`, the best single sleeve (1.200).
- The entire edge is a **cash call**. Replacing the sleeve picks with equal
  weight while keeping the exposure timing *raises* Sharpe for two of three
  architectures; the selection call alone is below equal weight for all three.
- The tilts point the **wrong way** — Spearman rho between allocated share and
  realised sleeve Sharpe is −0.83 / −0.94 / −0.60. All three overweight
  `mtf_trend`, the worst sleeve, and underweight `calm_fresh`, the best.
- Transformer attention is uniform across all 63 lags to within 0.1pp, as in
  the parent run.

## Caveats

- **Seven sleeves, 343 weekly decisions**, six of which correlate at 0.841 on
  average. This is a small-data problem with little to allocate on by
  construction — that is the finding, not a defect of the run.
- **Cash earns 0%**, and the models held 15.9–23.3% of it. At a realistic short
  rate their returns are understated by roughly 0.9–1.4%/yr.
- The hindsight single-sleeve bar uses information no live allocator had. Its
  executable cousin, `best_single_trailing_2y`, is in the same table and is the
  worst line in the study.
- **Sleeve curves inherit their own caveats** — costs, the glitch filter and the
  survivorship notes in `backtest/README.md` §9 all still apply underneath.
- **Sleeve-level turnover overstates real switching cost** (two sleeves may hold
  the same stock). The static bars are charged identically, so the comparison is
  fair, but note this cuts against the models rather than for them.
