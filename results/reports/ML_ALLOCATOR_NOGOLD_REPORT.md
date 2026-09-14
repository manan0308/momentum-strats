# ML meta-allocation with gold removed — can the model tell our strategies apart?

> **CAGR convention.** This study annualises on **252 trading days**. Every
> other family in `results/` — and `engine.performance_metrics` — uses **365.25
> calendar days**. The figures below are internally consistent and safe to compare
> *within* this report, but its headline **21.09%** becomes **20.71%** on the
> repo-wide convention. [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md)
> carries the re-annualised figure so its sort stays apples-to-apples; the
> difference is arithmetic, not a correction, and Sharpe/MaxDD are unaffected.


**The parent study concluded that the only allocation decision that mattered was
gold. This run deletes gold and gilt from the universe so the model must choose
purely between six equity strategy sleeves and cash. Does the paper's machinery
find anything exploitable among the sleeves themselves?**

**No.** Net of realistic costs, no architecture beats holding all six strategies
equally weighted, and none beats simply holding `calm_fresh` — the single best
sleeve — for the whole window.

At the training cost of 10bps the three models score Sharpe **1.203 / 1.168 /
1.157** (linear / LSTM / transformer) against **1.139** for equal-weight-six and
**1.200** for the best single sleeve in hindsight. At 50bps every model falls
**below** equal weight: 1.103 / 1.109 / 1.085 against 1.127. On CAGR the models
lose at every cost level, by 3.5 to 4.6 percentage points.

More useful than the verdict is what the weights show, and this run makes it
unusually legible. Decomposing each model's book into an exposure call and a
selection call:

- the **cash call is the entire edge** — replacing the model's sleeve picks with
  equal weight while keeping its exposure timing *improves* Sharpe for two of
  three architectures;
- the **selection call is value-destroying** — the model's tilts, fully
  invested, score 1.115 / 1.143 / 1.121, all below equal weight's 1.139;
- the tilts are **anti-correlated with what actually worked**. Spearman rho
  between average allocated share and realised sleeve Sharpe is **−0.83, −0.94,
  −0.60**;
- it does **not** de-allocate `mtf_trend`, the known lemon. `mtf_trend` has the
  worst Sharpe (0.838), worst CAGR and worst drawdown of the six, and all three
  architectures hold **more** than neutral in it (17.2% / 17.1% / 16.8% of the
  risky book against 16.67% neutral) while holding **less** than neutral in
  `calm_fresh`, the best sleeve.

Implementation, tests and artefacts: `backtest/studies/ml_allocator_nogold/`.
Run contract copy: `backtest/outputs/wf_ml_allocator_nogold/`.
Generated 2026-07-29. Parent study: `results/reports/ML_ALLOCATOR_REPORT.md`.

---

## 1. What changed, and what did not

This is the parent run with two sleeves deleted. Everything else is byte-for-byte
the same code path.

| | parent (`ml_allocator`) | here (`ml_allocator_nogold`) |
|---|---|---|
| sleeves | 6 strategies + **gold** + **gilt** + cash (9) | 6 strategies + cash (**7**) |
| features | 12 DMN inputs per sleeve | identical |
| architectures | linear / LSTM-DMN / Momentum Transformer | identical |
| loss | negative annualised Sharpe of the net-of-cost book | identical |
| walk-forward | train from 2018, retrain yearly, blind 2020–2026 | identical |
| seeds | 3 per arch per fold | identical |
| cadence | weekly decision, 2-session execution lag | identical |
| cost | 10bps one-way in the loss, 50bps stress | identical |
| cap | 50% per sleeve | identical |
| blind window | 2020-01-06 → 2026-07-24, 1,621 sessions, 343 decisions | identical |

`backtest/studies/ml_allocator_nogold/tests.py` — the same 12 correctness pins — passes
**12/12** on the 7-sleeve universe, including that the torch training objective
computes the same portfolio the evaluator reports (max difference 2.8e-07) and
that the vectorised simulator matches a day-by-day reference loop to 1.6e-14.

### The universe the model had to work with

Blind-window statistics, each sleeve standalone and cost-free:

| sleeve | CAGR | vol | **Sharpe** | MaxDD |
|---|---:|---:|---:|---:|
| `calm_fresh` | 23.72% | 19.31% | **1.201** | -37.89% |
| `relative_strength` | 25.38% | 22.30% | 1.128 | -38.41% |
| `rotate3` | 23.64% | 21.41% | 1.100 | -37.57% |
| `momentum_pit` | **29.39%** | 26.74% | 1.099 | -38.60% |
| `ram15` | 24.54% | 23.84% | 1.041 | -34.48% |
| `mtf_trend` | 18.80% | 24.09% | **0.838** | **-42.63%** |

Mean pairwise correlation among the six: **0.841** (range 0.740 to 0.927). This
is the wall the parent report identified, now with nothing on the other side of
it. `rotate3` and `calm_fresh` correlate at 0.914; `relative_strength` and
`mtf_trend` at 0.927.

Sleeve returns by calendar year (%) — the raw material for any timing decision:

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf |
|---|---:|---:|---:|---:|---:|---:|
| 2020 | 29.2 | **57.4** | 22.9 | 25.4 | 35.0 | -1.2 |
| 2021 | **97.5** | 33.4 | 67.2 | 57.1 | 54.2 | 64.2 |
| 2022 | -3.8 | **13.6** | 6.7 | 4.9 | 3.3 | 4.5 |
| 2023 | 43.8 | 40.9 | **96.4** | 57.2 | 45.5 | 51.6 |
| 2024 | 13.7 | 12.0 | 2.8 | 8.3 | 13.8 | **16.5** |
| 2025 | -7.2 | 0.7 | 0.9 | **4.4** | 3.6 | -4.8 |
| 2026 | 10.1 | 3.3 | **17.4** | 16.5 | 6.6 | 6.2 |

The best sleeve changes every single year and never repeats. That is the honest
difficulty of the problem: there *are* large dispersions to capture (57.4% vs
-1.2% in 2020; 96.4% vs 2.8% in 2023), but nothing about the identity of the
winner persists.

---

## 2. The result

All rows on the identical blind window, all through the same simulator.

| strategy | CAGR | **Sharpe** | Sortino | MaxDD | Calmar | α vs N500 | β | turnover/yr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **linear allocator** (3-seed ens.) | 20.03% | **1.203** | 1.587 | -32.00% | 0.626 | 9.00% | 0.73 | 4.0× |
| *best single sleeve in hindsight (`calm_fresh`)* | *23.70%* | *1.200* | *1.594* | *-37.89%* | *0.626* | *10.65%* | *0.86* | *0.2×* |
| **LSTM DMN** (3-seed ens.) | 21.16% | 1.168 | 1.531 | -32.67% | 0.648 | 9.30% | 0.79 | 2.5× |
| **Momentum Transformer** (3-seed ens.) | 21.09% | 1.157 | 1.515 | -33.45% | 0.631 | 9.16% | 0.80 | 3.1× |
| **equal-weight, six strategies** | **24.63%** | **1.139** | 1.490 | -37.81% | 0.651 | 10.50% | 0.95 | 0.6× |
| *NIFTY_MIDCAP150 buy & hold* | *21.76%* | *1.132* | *1.485* | *-38.67%* | *0.563* | *7.09%* | *0.99* | — |
| 100% `rotate3` | 23.62% | 1.099 | 1.504 | -37.57% | 0.629 | 10.67% | 0.88 | 0.2× |
| best single sleeve, trailing 2y Sharpe | 18.29% | 0.902 | 1.219 | -31.53% | 0.580 | 8.70% | 0.71 | 15.7× |
| *NIFTY500 buy & hold* | *13.86%* | *0.819* | *1.089* | *-38.30%* | *0.362* | *0.00%* | *1.00* | — |

Reading it straight:

- **The models edge out equal weight on Sharpe, and it is within noise.** The
  best model (linear, 1.203) beats equal-weight-six (1.139) by 0.064. Two of the
  transformer's three seeds — 1.138 and 1.136 — land *below* 1.139. A result
  that flips on the random seed is not a result.
- **None of them beats holding one sleeve.** Buying `calm_fresh` in January 2020
  and never trading again returns 23.70% at Sharpe 1.200 — better CAGR than any
  model and a statistically indistinguishable Sharpe, at 0.2× turnover instead
  of 2.5–4.0×. That bar is unfair (it needs hindsight), which is the point: the
  models cannot beat a decision made with perfect foresight *among six choices*,
  and the trailing-Sharpe version of the same rule that a live allocator could
  have run collapses to 0.902.
- **They lose on CAGR to everything.** 20.0–21.2% against 24.63% equal weight,
  23.7% `calm_fresh`, 23.6% `rotate3`. The Sharpe edge is bought entirely by
  running at lower exposure (β 0.73–0.80 vs 0.95), not by picking better.
- **The architecture ladder is inverted.** linear (13 params) 1.203 > LSTM
  (1,937) 1.168 > transformer (4,097) 1.157. The paper's claim that attention
  beats recurrence beats linear is not merely unreproduced here — the ordering
  is exactly backwards, which is what you expect when the extra capacity has
  nothing to fit.

### Seed dispersion

| architecture | seed Sharpes | mean | range |
|---|---|---:|---:|
| linear | 1.154 / 1.179 / 1.237 | 1.190 | 0.083 |
| LSTM | 1.161 / 1.151 / 1.174 | 1.162 | 0.023 |
| transformer | 1.163 / 1.138 / **1.136** | 1.146 | 0.027 |

Nine runs. Seven beat equal-weight-six at 10bps; two do not. Every one of the
nine loses to equal weight on CAGR, and every one loses to `calm_fresh`.

Note how much *tighter* the seed spread is than in the parent run (0.023–0.083
here against 0.134–0.289 with gold). That is not stability in a good sense — it
is nine models converging on the same near-equal-weight answer.

### Cost sensitivity — the answer flips here

| strategy | Sharpe @10bps | Sharpe @50bps | Δ |
|---|---:|---:|---:|
| best single sleeve in hindsight (`calm_fresh`) | 1.200 | **1.197** | -0.003 |
| 100% `rotate3` | 1.099 | 1.096 | -0.003 |
| **equal-weight, six strategies** | 1.139 | **1.127** | **-0.012** |
| LSTM DMN | 1.168 | 1.109 | -0.059 |
| linear allocator | 1.203 | 1.103 | -0.100 |
| Momentum Transformer | 1.157 | 1.085 | -0.072 |
| best single sleeve, trailing 2y Sharpe | 0.902 | 0.593 | -0.309 |

**At 50bps all three architectures rank below equal weight.** The models pay
4–7× the turnover of the static bars to arrive at a book that is 0.99 correlated
with equal weight. The parent report's cost conclusion survives the removal of
gold intact, and here it is decisive rather than merely aggravating: at 10bps the
verdict is "marginal and seed-dependent", at 50bps it is simply no.

---

## 3. What the models are actually doing

This is the part the run was built to answer. Every number below comes from
`outputs/weights_*.csv` and `outputs/conviction.csv`.

### 3.1 They allocate almost exactly equal weight

Mean weight by year, **Momentum Transformer** ensemble (%). Equal weight across
seven sleeves is **14.29%**:

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | **cash** |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 14.0 | 13.5 | 14.2 | 14.7 | 14.0 | 15.4 | 13.8 |
| 2021 | 14.1 | 13.6 | 14.0 | 14.4 | 14.7 | 14.5 | 14.8 |
| 2022 | 14.7 | 14.0 | 13.8 | 14.1 | 13.8 | 14.1 | 15.3 |
| 2023 | 13.7 | 14.0 | 14.7 | 14.6 | 14.1 | 13.8 | 15.0 |
| 2024 | 14.4 | 14.1 | 14.5 | 13.8 | 14.2 | 13.7 | 15.3 |
| 2025 | 14.0 | 14.1 | 14.6 | 13.7 | 13.7 | 12.9 | 16.9 |
| 2026 | 13.0 | 14.4 | 13.8 | 11.9 | **8.8** | 14.7 | **23.3** |

**LSTM** ensemble (%):

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | **cash** |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 13.9 | 14.0 | 14.1 | 14.0 | 14.0 | 14.1 | 15.5 |
| 2021 | 14.0 | 13.6 | 14.2 | 14.1 | 13.7 | 14.2 | 16.1 |
| 2022 | 14.1 | 14.2 | 14.0 | 14.2 | 14.1 | 14.1 | 15.3 |
| 2023 | 14.1 | 14.3 | 14.0 | 13.9 | 14.2 | 14.0 | 15.5 |
| 2024 | 14.1 | 14.3 | 13.9 | 13.9 | 14.1 | 14.1 | 15.6 |
| 2025 | 15.0 | 12.8 | 16.3 | 13.4 | 12.0 | 14.7 | 15.8 |
| 2026 | 12.7 | 14.8 | 12.4 | 12.2 | **9.0** | 15.3 | **23.5** |

**linear** ensemble (%) — the one model that moves, and it moves in cash:

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | **cash** |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 13.4 | 13.1 | 13.9 | 14.0 | 13.4 | 14.7 | 17.1 |
| 2021 | 14.0 | 12.6 | 14.5 | 13.7 | 11.7 | 14.4 | 19.0 |
| 2022 | 13.7 | 14.4 | 13.9 | 13.9 | 13.8 | 13.9 | 16.4 |
| 2023 | 14.3 | 14.6 | 13.5 | 13.1 | 13.3 | 14.0 | 17.1 |
| 2024 | 10.4 | 9.5 | 10.7 | 10.1 | 10.0 | 10.0 | **39.4** |
| 2025 | 13.5 | 11.8 | 13.6 | 11.5 | 11.1 | 11.7 | 26.8 |
| 2026 | 12.0 | 12.5 | 11.9 | 10.1 | 9.6 | 13.8 | 30.1 |

Look at the LSTM rows for 2020–2024: every equity sleeve between 13.6% and
14.3% against a 14.29% neutral, for five consecutive years. That is not an
allocation, it is a rounding error.

Conviction, measured as L1 distance from the 1/7 neutral book (0 = exactly equal
weight; 2.0 = a completely disjoint book):

| arch | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|
| linear | 0.077 | 0.117 | 0.060 | 0.082 | **0.524** | 0.266 | 0.360 |
| LSTM | 0.029 | 0.043 | 0.029 | 0.033 | 0.031 | 0.252 | 0.374 |
| transformer | 0.059 | 0.050 | 0.113 | 0.062 | 0.050 | 0.085 | **0.415** |

For scale: with seven sleeves and a 50% cap the largest attainable L1 is
**1.429**. The LSTM's 2020–2024 average conviction is **0.033** — 2.3% of the
available range. The transformer never exceeded 0.113 before 2026.

And the resulting curve is, unsurprisingly, the equal-weight curve:

| arch | correlation to equal-weight daily returns | tracking error |
|---|---:|---:|
| linear | 0.9875 | 5.87%/yr |
| LSTM | 0.9976 | 3.81%/yr |
| transformer | 0.9973 | 3.70%/yr |

Almost all of that tracking error is the cash drag, not the tilts.

### 3.2 The whole edge is a cash call, and the sleeve picking subtracts

The clean way to test this is to split each model's weight vector `w` into an
exposure `e = 1 − w_cash` and a renormalised risky book `v`, then price the two
halves separately through the same simulator:

- **cash call only** — hold `e` of the *equal-weight six*, rest cash. The
  model's exposure timing with none of its sleeve picking.
- **selection call only** — hold `v` fully invested. The model's sleeve picking
  with none of its exposure timing.

| book | CAGR | **Sharpe** | MaxDD | β |
|---|---:|---:|---:|---:|
| linear actual | 20.03% | 1.203 | -32.00% | 0.73 |
| linear **cash call only** | 20.38% | **1.224** | -31.99% | 0.73 |
| linear **selection only** | 24.06% | **1.115** | -37.83% | 0.95 |
| LSTM actual | 21.16% | 1.168 | -32.67% | 0.79 |
| LSTM **cash call only** | 21.01% | 1.163 | -32.65% | 0.79 |
| LSTM **selection only** | 24.78% | **1.143** | -37.84% | 0.95 |
| transformer actual | 21.09% | 1.157 | -33.45% | 0.80 |
| transformer **cash call only** | 21.37% | **1.171** | -33.42% | 0.80 |
| transformer **selection only** | 24.20% | **1.121** | -37.84% | 0.95 |
| *equal weight, six sleeves* | *24.63%* | *1.139* | *-37.81%* | *0.95* |

Two readings, both damning:

1. **Throwing away the sleeve picks makes two of three models better.** The
   linear model's Sharpe rises from 1.203 to 1.224 and the transformer's from
   1.157 to 1.171 when their tilts are replaced by equal weight and only their
   exposure timing is kept.
2. **The selection call is below equal weight for all three** — 1.115, 1.143,
   1.121 against 1.139. Only the LSTM's tilts are (barely) not harmful.

The paper's machinery, applied to six correlated equity strategies, learned one
thing: sometimes hold less. It learned nothing about *which* to hold.

### 3.3 It does not de-allocate the lemon — it overweights it

`mtf_trend` is the worst sleeve on every measure: lowest Sharpe (0.838), lowest
CAGR (18.80%), deepest drawdown (-42.63%), and it lost money in two of the seven
years (2020, 2025). If the model can identify anything, this is what it should
identify.

Average share of the **risky** book (neutral = 16.67%):

| arch | `mtf_trend` (worst) | `calm_fresh` (best) | spread, top to bottom sleeve | Spearman rho vs realised Sharpe |
|---|---:|---:|---:|---:|
| linear | **17.16%** | 15.69% | 1.56pp | **−0.829** (p=0.04) |
| LSTM | **17.14%** | 15.83% | 1.31pp | **−0.943** (p=0.00) |
| transformer | **16.81%** | 16.15% | 0.86pp | −0.600 (p=0.21) |

All three **overweight the worst sleeve and underweight the best one**, and for
the linear and LSTM models the rank correlation between allocated share and
realised Sharpe is significantly negative at n=6. The transformer's rho is not
significant, but only because its tilts are too small to have a sign worth
testing — 0.86pp of spread across the entire six-sleeve book.

The magnitudes matter as much as the signs. Even the most opinionated
architecture separates its favourite from its least favourite sleeve by 1.56
percentage points. There is no version of this that is a decision.

### 3.4 Cash usage, including 2025

2025 is the year to look at: every equity sleeve was flat-to-negative (`ram15`
-7.2%, `mtf_trend` -4.8%, the rest between +0.7% and +4.4%) and there was no
gold to escape into. Cash was the only defensive asset available, and the models
had a 50% cap on it.

| arch | mean cash 2025 | max cash 2025 | mean cash 2024 | 2025 return |
|---|---:|---:|---:|---:|
| linear | **26.7%** | 35.8% | 39.4% | **+1.13%** |
| LSTM | 15.8% | 20.0% | 15.6% | +0.95% |
| transformer | 17.0% | 21.0% | 15.3% | +0.31% |
| *equal weight, six* | *0%* | *0%* | *0%* | *-0.24%* |
| *best hindsight (`calm_fresh`)* | *0%* | *0%* | *0%* | *+3.55%* |

The LSTM and transformer barely moved: 15.8% and 17.0% cash, against 15.6% and
15.3% the year before — a 0.2 to 1.7 point shift into a flat year. They earned
+0.95% and +0.31% for it, against equal weight's -0.24%. A one-point gain, and
the best single sleeve did three times better by doing nothing.

The linear model is the only one that made a visible defensive call, but its
timing is poor: its **largest** cash position of the whole study was 2024
(39.4% average, 49.8% in February), a year in which every sleeve made money and
the equal-weight book returned +11.7%. Linear returned +9.2% that year. It sat
in cash through the good year and was only moderately defensive in the flat one.

Across 343 weekly decisions, the LSTM and transformer exceeded 30% cash in **8
weeks each**; the linear model in 63.

### 3.5 2026 is the one fold where anything happens — and it is a fragment

Every conviction series jumps in 2026 (L1 0.360 / 0.374 / 0.415, two to eleven
times each architecture's own 2020–2024 average). The transformer's monthly book
that year (%):

| month | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | cash |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2026-01 | 17.1 | 14.0 | 18.0 | 10.0 | 8.7 | 18.0 | 14.2 |
| 2026-02 | 14.8 | 8.0 | **22.8** | 7.5 | 4.6 | 17.6 | 24.8 |
| 2026-03 | 8.1 | 6.9 | 14.8 | 8.9 | 6.0 | 12.3 | **43.0** |
| 2026-04 | 13.8 | 16.9 | 14.0 | 12.7 | 15.7 | 14.0 | 13.0 |
| 2026-05 | 16.9 | **24.2** | 5.9 | 8.4 | 9.9 | 17.8 | 17.0 |
| 2026-06 | 6.9 | 15.6 | 9.8 | 18.0 | 7.0 | 8.5 | 34.3 |
| 2026-07 | 13.7 | 16.2 | 11.1 | 17.9 | 10.4 | 15.3 | 15.4 |

This is a real allocation — 24.2% in one sleeve, 43.0% cash at the March peak,
the 50% cap touched once. It is also **seven months of a partial year**, the
fold with the most training history (eight years) and the fewest test
observations (29 decisions). The transformer returned +10.3% in 2026 against
equal weight's +10.0%: 0.3 points for all that activity.

Two honest readings and no way to distinguish them on this data: either the
model finally has enough history to form a view, or a longer training window
produced a noisier one. 29 decisions cannot tell you which.

### 3.6 Attention is uniform; features barely register

Same measurement as the parent report, on the same architecture, with a
different universe — and the same answer.

| lag bucket | 0–4d | 5–20d | 21–41d | 42–62d |
|---|---:|---:|---:|---:|
| attention (fold 2025) | 7.9% | 25.4% | 33.3% | 33.4% |
| attention (fold 2026) | 7.9% | 25.4% | 33.3% | 33.4% |
| **uniform baseline** | **7.9%** | **25.4%** | **33.3%** | **33.3%** |

The attention distribution is uniform to within 0.1 percentage points across all
63 lags, in both folds. Whatever the transformer is doing, self-attention is not
part of it.

Permutation importance — Sharpe drop when each feature is shuffled across
decision dates:

| feature | fold 2025 | fold 2026 | mean |
|---|---:|---:|---:|
| `cpd_nu_63` | 0.006 | **0.233** | 0.119 |
| `ret_21` | -0.005 | 0.139 | 0.067 |
| `macd_8_24` | 0.001 | 0.111 | 0.056 |
| `macd_32_96` | 0.010 | 0.074 | 0.042 |
| `ret_126` | -0.001 | 0.064 | 0.031 |
| `macd_16_48` | 0.005 | 0.048 | 0.026 |
| `ret_1` | 0.010 | 0.012 | 0.011 |
| `cpd_nu_21` | -0.000 | 0.007 | 0.003 |
| `cpd_gamma_21` | 0.003 | -0.021 | -0.009 |
| `ret_252` | 0.004 | -0.036 | -0.016 |
| `cpd_gamma_63` | -0.002 | -0.069 | -0.035 |
| `ret_63` | -0.000 | **-0.130** | -0.065 |

*(baseline Sharpe: 0.443 in fold 2025, 1.425 in fold 2026)*

The 2025 column is the informative one and it is empty: the largest effect of
destroying any single input, in either direction, is **0.010 Sharpe on a
baseline of 0.443**. The allocation does not depend on its features.

The 2026 column looks alive — `cpd_nu_63` is worth 0.233 — and it is the same
29-decision fold from §3.5, where shuffling `ret_63` *improves* Sharpe by 0.130.
A feature-importance table with effects that large in both directions on a
sample that small is describing noise, not structure.

Sections 3.1 through 3.6 are six views of one fact: **with gold removed, the
model has nothing to allocate on, and it correctly declines to try — except that
the small residual tilts it does make point the wrong way.**

---

## 4. Straight answers

**Does any architecture beat equal-weight-six net of costs?**
At 10bps, marginally and unreliably: 1.203 / 1.168 / 1.157 against 1.139, with
two of nine seeds below the bar. **At 50bps, no** — 1.103 / 1.109 / 1.085
against 1.127. On CAGR, no, at any cost level, by 3.5 to 4.6 points.

**Does any beat the best single sleeve?**
No. Hindsight `calm_fresh` returns 23.70% at Sharpe 1.200 with 0.2× turnover.
The best model matches its Sharpe (1.203) with 3.7 points less CAGR and 20×
the trading. The live-executable version of that rule, best-trailing-2y-Sharpe,
is the *worst* thing in the study at 0.902 — picking one sleeve dynamically is a
much worse idea than not picking at all.

**Does it de-allocate `mtf_trend`, the known lemon?**
**No — it overweights it.** 17.16% / 17.14% / 16.81% of the risky book against
16.67% neutral, for the sleeve with the worst Sharpe, worst CAGR and worst
drawdown of the six. Rank correlation between allocated share and realised
Sharpe is negative for all three architectures.

**Where does the small Sharpe edge come from?**
Cash, entirely. Replacing the sleeve picks with equal weight while keeping the
exposure timing raises Sharpe for the linear (1.203 → 1.224) and transformer
(1.157 → 1.171) models. The selection call on its own scores below equal weight
for all three.

**How much cash did it use in 2025?**
LSTM 15.8% and transformer 17.0% on average — a 0.2 to 1.7 point shift from
2024, in a year when every equity sleeve was flat-to-negative and cash was the
only defence available. Maximum 20.0% and 21.0% against a 50% cap. The linear
model used 26.7%, but its largest cash position of the entire study was in 2024,
a year when every sleeve made money.

**Does the transformer beat the LSTM and the linear model?**
No — the ordering is inverted (1.157 < 1.168 < 1.203), its attention is uniform
to 0.1pp, and it has the least conviction of the three through 2020–2025. The
13-parameter linear model is the best of the ladder.

**Alpha?**
9.00% / 9.30% / 9.16% against NIFTY500 at β 0.73–0.80, versus 10.50% for
equal-weight-six at β 0.95 and 10.65% for `calm_fresh`. Against NIFTY_MIDCAP150:
3.83% / 3.57% / 3.40% versus 3.60% equal weight and 4.77% `calm_fresh`. The
models do not add alpha; they subtract beta.

**So is the answer from the parent study confirmed?**
Yes, and sharpened. The parent said the only decision that mattered was gold.
Remove gold and the model has one remaining decision — how much cash — which it
makes weakly and mistimes, and one it cannot make at all, which is which
strategy to hold. **There is no exploitable structure among these six sleeves
that this method can find.**

---

## 5. Is there anything worth keeping?

Three things, stated narrowly.

1. **The models produce a genuinely lower-risk book** — -32.0% to -33.5% max
   drawdown against -37.8% for equal weight, at β 0.73–0.80 versus 0.95 — but a
   constant does the same job. Equal weight held at a *fixed* exposure, no model
   involved:

   | book | CAGR | Sharpe | MaxDD | β |
   |---|---:|---:|---:|---:|
   | equal weight @ 100% | 24.63% | 1.139 | -37.81% | 0.949 |
   | equal weight @ 90% | 22.23% | 1.142 | -34.57% | 0.853 |
   | equal weight @ 85% | 21.02% | 1.144 | -32.90% | 0.805 |
   | **equal weight @ 84%** | **20.77%** | **1.144** | **-32.57%** | **0.796** |
   | equal weight @ 80% | 19.80% | 1.145 | -31.21% | 0.757 |
   | *Momentum Transformer, for comparison* | *21.09%* | *1.157* | *-33.45%* | ***0.796*** |

   A fixed 84% exposure reproduces the transformer's beta **to three decimals**,
   its CAGR to 0.3 points and its drawdown to 0.9 points, at 0.6× turnover
   instead of 3.1× and with nothing to fit. The transformer's average exposure
   over the window was 84.1%. Its "risk management" is a number, and the number
   is 0.84.
2. **The negative result is now clean.** The parent study left open whether the
   allocator's failure was specific to the gold decision. It was not. The method
   fails on the sleeve-selection problem in isolation, which means adding a
   better gold-timing rule would not have rescued it and the sleeve set itself
   is the binding constraint.
3. **`mtf_trend` should be re-examined on its own merits.** It is the worst
   sleeve by every blind-window measure, it lost money in two of seven years,
   and no model in this study noticed. That is a case for removing it by hand,
   not for a better allocator.

## 6. What would have to change

1. **Decorrelated sleeves.** Mean pairwise correlation 0.841 with a maximum of
   0.927. Short, market-neutral, international or non-equity sleeves would
   restore a decision worth making. This run is the direct evidence that nothing
   else matters as much: with the two decorrelated sleeves removed, three
   architectures and nine seeds all converged on equal weight.
2. **Sleeve dispersion that persists.** The §1 table shows the annual winner
   never repeats. Any allocator needs the ranking to be autocorrelated at the
   horizon it trades; here it is not.
3. **A turnover penalty in the objective.** The models pay 2.5–4.0× turnover for
   a book 0.99 correlated with equal weight. An L1 penalty on week-to-week
   weight change would remove most of the cost with no loss of information —
   though it would also make the models formally equal weight, which is the
   result anyway.
4. **More decisions than 343.** The first fold trains on 91 weekly decisions and
   the 2026 fold tests on 29. §3.5 and §3.6 both hit the limits of what a sample
   this size can distinguish.

---

## 7. Why the numbers can be trusted

`backtest/studies/ml_allocator_nogold/tests.py` — **12/12 passing** on the 7-sleeve
universe:

1. **The training objective is the reported strategy.** The torch Sharpe loss
   and the numpy evaluator compute the same portfolio to 2.8e-07, at 0, 10 and
   50bps.
2. **The fast simulator is correct** — reproduces a day-by-day reference loop to
   1.6e-14.
3. **Features are causal.** Rebuilding every feature on a panel truncated 18
   months early changes nothing in the overlap — max difference exactly 0.0.
4. **No fold leakage.** Corrupting all post-training rows leaves the
   training-window standardisation bit-identical.
5. **The execution lag is real.** A weight set on day *t* earns nothing on *t*
   or *t+1* and captures the move on *t+2*.
6. **Constraints hold.** The 50% cap binds, weights sum to 1, masked sleeves get
   exactly zero.
7. **Costs bite.** A churning book loses 24.6% of terminal value to 10bps costs
   where a buy-and-hold book loses 0.1%.

The six sleeve curves are themselves stitched **walk-forward OOS** curves, so no
in-sample sleeve performance enters anywhere. Each test year's weights come only
from a model trained on data ending the previous December. The blind window is
identical for every row in §2, and the benchmarks run through the same
simulator, cadence, lag and cost as the models.

### Caveats

- **`best_single_hindsight_calm_fresh` requires hindsight** and is labelled as
  such. It is a ceiling, not a strategy. Its live-executable cousin
  (`best_single_trailing_2y`) is in the table too, and it is far worse.
- **Sleeve-level turnover overstates real switching cost** — two sleeves may
  hold the same stock. The 10bps figure is conservative; the static bars are
  charged identically, so the comparison is fair. Note this cuts *against* the
  models: their advantage would improve if switching were cheaper than charged.
- **Cash earns 0%.** The models held 15.9–23.3% cash on average, so at a
  realistic short rate their returns are understated by roughly 0.9–1.4%/yr.
  That would close part of the CAGR gap to equal weight but not the Sharpe
  ranking at 50bps, and it does not touch §3.2 or §3.3 at all, which are the
  substantive findings.
- **One market, one seven-year window, 343 decisions.** A negative result on a
  sample this size is evidence that the method does not work *here*, not proof
  it cannot work.
- **Everything underneath inherits `backtest/README.md` §9** — the glitch
  filter, the cost model, the no-delisting-loss caveat.

---

## 8. Artefacts

Under `backtest/outputs/wf_ml_allocator_nogold/` (until 2026-08-01 a byte-identical
copy also sat in `backtest/studies/ml_allocator_nogold/outputs/`; the copy was deleted and
`run.py` now writes here by default):

| file | contents |
|---|---|
| `equity_curve.csv` | `date,nav,nav_gross` — run contract, primary model (transformer ensemble) |
| `summary.json` | contract metrics plus alpha/beta, seed Sharpes, yearly returns |
| `config.json` | full config incl. `variant` and `hindsight_best_sleeve` |
| `comparison.csv` | every model, seed, ensemble, benchmark, per-sleeve and stress row in §2 |
| `decomposition.csv` | §3.2 cash-call vs selection-call split |
| `conviction.csv` | §3.1 L1-from-neutral, cash usage and top/bottom sleeve, per arch per year |
| `weights_{arch}.csv` | 343 weekly decision weights per architecture ensemble |
| `weights_{arch}_seed{n}.csv` | the same, per seed — 9 files |
| `weights_monthly_{arch}.csv` | §3.5 monthly heatmap data, per architecture |
| `weights_by_year_{arch}.csv` | §3.1 yearly heatmap data, per architecture |
| `attention_by_lag.csv` | §3.6 attention distribution |
| `feature_importance.csv` | §3.6 permutation importance |
| `all_curves.csv` | daily NAV for all 16 series (4 benchmarks + 3 archs × 3 seeds + 3 ensembles) |
| `folds.csv`, `training_log.csv`, `sleeve_windows.csv` | fold windows, 63 trainings, sleeve coverage |
| `run.log`, `interpret.log` | full console transcripts |

Reproduce (total ~14 min CPU):

```bash
cd backtest/studies/ml_allocator_nogold
python3 tests.py          # 12 pins, ~5s
python3 run.py            # 3 archs x 3 seeds x 7 folds, 735s
python3 interpret_run.py  # attention + feature importance
python3 analyse.py        # every number quoted in §1-§3
python3 decompose.py      # §3.2 cash vs selection split, §3.3 tilt direction
```
