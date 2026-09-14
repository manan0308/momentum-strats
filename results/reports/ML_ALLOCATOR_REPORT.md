# ML meta-allocation across our own strategies — Momentum Transformer

> **CAGR convention.** This study annualises on **252 trading days**. Every
> other family in `results/` — and `engine.performance_metrics` — uses **365.25
> calendar days**. The figures below are internally consistent and safe to compare
> *within* this report, but its headline **17.51%** becomes **17.20%** on the
> repo-wide convention. [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md)
> carries the re-annualised figure so its sort stays apples-to-apples; the
> difference is arithmetic, not a correction, and Sharpe/MaxDD are unaffected.


**Does machine-learned allocation between our strategies beat a static blend?**

**No.** Not on Sharpe, not on alpha, not on CAGR, at any cost level tested, for
any of the three architectures, under any of the nine random seeds we ran.

The best ML allocator (Momentum Transformer, 3-seed ensemble) earned **17.5%
CAGR at Sharpe 1.36** over the blind 2020–2026 window. A static 60/40 blend of
`rotate3` and gold earned **23.3% at Sharpe 1.46**, and the existing
walk-forward gold-overlay champion earned **22.1% at Sharpe 1.44**. The ML
allocator's alpha against NIFTY500 was **9.9%/yr** against the static blend's
**14.0%/yr**.

That is the headline. The rest of this document is what we built, why we
believe the number, and — more useful than the verdict — *why* it lost, which
turns out to be diagnosable rather than mysterious.

Implementation, tests and artefacts: `backtest/studies/ml_allocator/`.
Generated 2026-07-28.

---

## 1. What was built

The method is Stefan Zohren's *Momentum Transformer* deck
(`StefanZohren_Columbia-Bloomberg.pdf`, 35pp): classical TSMOM → Deep Momentum
Networks → DMN + changepoint detection → decoder-only Temporal Fusion
Transformer, all trained on a direct Sharpe-ratio loss.

We applied it one level up from the paper. In the paper the model allocates
between **50 futures contracts**. Here it allocates between **our own
strategies** — the "assets" are daily return streams produced by nine sleeves:

| sleeve | source | window | ann. return | ann. vol | Sharpe |
|---|---|---|---:|---:|---:|
| `ram15` | `backtest/outputs/wf_ram15` | 2017-01-03 → 2026-07-24 | 20.2% | 21.7% | 0.93 |
| `rotate3` | `backtest/outputs/wf_rotate3` | 2017-01-03 → 2026-07-24 | 19.3% | 19.9% | 0.97 |
| `momentum_pit` | `backtest/outputs/wf_momentum_pit` | 2017-01-03 → 2026-07-24 | 22.6% | 24.6% | 0.92 |
| `relative_strength` | `backtest/outputs/wf_relative_strength` | 2017-01-03 → 2026-07-24 | 20.1% | 20.8% | 0.97 |
| `calm_fresh` | `backtest/outputs/wf_calm_fresh` | 2017-01-03 → 2026-07-24 | 17.2% | 18.1% | 0.95 |
| `mtf_trend` | `backtest/outputs/wf_mtf_trend` | 2017-01-03 → 2026-07-24 | 15.9% | 22.9% | 0.70 |
| `gold` | `ETF_GOLDBEES` | 2017-01-02 → 2026-07-24 | 17.6% | 16.0% | 1.10 |
| `gilt` | `ETF_LTGILTBEES` | **2019-11-01** → 2026-07-24 | 6.8% | 12.8% | 0.53 |
| `cash` | — | full | 0.0% | 0.0% | — |

All six strategy sleeves are **stitched walk-forward OOS curves**, not
full-period backtests. This matters: feeding the allocator in-sample sleeve
returns would let it learn from performance no live allocator could have seen,
and would flatter the ML side of the comparison specifically.

`gilt` genuinely does not exist before 2019-11-01. It is masked unavailable
rather than back-filled, and a masked sleeve receives exactly zero weight.

### Faithful to the paper

- **The twelve features** (deck p.18), per sleeve per day: normalised returns
  `r_{t-t',t} / (σ_t √t')` for `t' ∈ {1,21,63,126,252}`; MACD at `(8,24)`,
  `(16,48)`, `(32,96)` in the volatility-normalised form of Baz et al.;
  changepoint **severity `ν`** and **location `γ`** at lookbacks 21 and 63.
- **The loss** (deck eq. 2): negative annualised Sharpe, `-√252 · E[R]/√Var[R]`.
- **Expanding-window walk-forward** (deck p.19), 90/10 chronological
  train/validation split, early stopping on validation Sharpe.
- **Three architectures in increasing order**: linear reference → LSTM Deep
  Momentum Network (§2) → Momentum Transformer (§4, decoder-only TFT with
  causal self-attention and GLU gating).
- **Multiple seeds** (deck p.28 is explicit that one run is not a result).

### Deliberately adapted

| deck | here | why |
|---|---|---|
| GP changepoint module, Matérn-3/2 changepoint kernel | CPD-lite two-sample break statistic, severity **and** location | A Gaussian process is overkill for nine daily series. Adapted from `strategies/columbia/code/tft.py::_cpd_score`, extended with the location term. |
| `tanh` position in (−1,1) | **capped softmax**, 50%/sleeve | We allocate capital *between our strategies*; we cannot short them. Long-only, sums to 1. |
| retrain every 5 years (30y history) | retrain **yearly** | We have 9 years, not 30. |
| — | switching cost on turnover | Reallocating between sleeves means trading the underlying stocks. Charged 10bps one-way in the loss, re-scored at 50bps. |

Attention code (`CausalSelfAttention`, `GatedLinearUnit`, `CausalAttnBlock`) is
adapted from `strategies/columbia/code/tft.py` — copied and modified rather
than imported, so the two trees stay independent.

### Protocol

| | |
|---|---|
| Blind window | **2020-01-06 → 2026-07-24** (1,621 sessions, 343 weekly decisions) |
| Feature warm-up | features valid from 2018-01-08 (a 252-day lookback on curves starting 2017-01-02) |
| Folds | 7 — train ends Dec 31, test the following calendar year, expanding |
| First fold | train 2018-01-08 → 2019-12-31 (91 decisions), test 2020 |
| Rebalance | weekly; decided at a close, executed at the **next** close, first return the session after |
| Cost | 10bps one-way on sleeve turnover (in the training loss); 50bps stress |
| Seeds | 3 per architecture per fold (63 trainings, ~11 min CPU) |
| Model size | linear 13 params, LSTM 1,937, transformer 4,097 |

---

## 2. The result

Everything below is measured on the identical blind window. Benchmarks are
interleaved with models deliberately — the benchmark is the bar, not a footnote.

| strategy | CAGR | **Sharpe** | Sortino | MaxDD | Calmar | α vs N500 | β | turnover/yr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **static 60/40 `rotate3`+gold** | **23.28%** | **1.462** | 2.046 | -25.99% | 0.896 | **14.03%** | 0.55 | 0.8× |
| **gold-overlay champion** (`wf_gold_overlay_ext`) | 22.09% | **1.436** | 2.019 | -25.52% | 0.866 | 13.25% | 0.53 | — |
| **Momentum Transformer** (3-seed ensemble) | 17.51% | 1.362 | 1.821 | -20.31% | 0.862 | 9.91% | 0.48 | 8.1× |
| equal-weight, all 8 risky sleeves | 22.42% | 1.315 | 1.734 | -29.92% | 0.749 | 11.12% | 0.72 | 0.8× |
| linear allocator (3-seed ensemble) | 16.61% | 1.303 | 1.732 | -22.71% | 0.731 | 9.20% | 0.48 | 8.7× |
| LSTM DMN (3-seed ensemble) | 15.89% | 1.271 | 1.693 | -18.84% | 0.843 | 8.63% | 0.47 | 7.3× |
| equal-weight, 6 strategy sleeves | 24.63% | 1.139 | 1.490 | -37.81% | 0.651 | 10.50% | 0.95 | 0.6× |
| *NIFTY_MIDCAP150 buy & hold* | *21.76%* | *1.132* | *1.485* | *-38.67%* | *0.563* | *7.09%* | *0.99* | — |
| best single sleeve, trailing 2y Sharpe | 18.93% | 1.090 | 1.502 | -20.28% | 0.933 | 13.85% | 0.34 | 10.2× |
| *NIFTY500 buy & hold* | *13.86%* | *0.819* | *1.089* | *-38.30%* | *0.362* | *0.00%* | *1.00* | — |

Reading it straight:

- **The ML allocator does add value over naive allocation.** The transformer
  (1.362) beats equal-weight across the strategy sleeves (1.139), beats the
  honest dynamic single-sleeve pick (1.090), and beats both indices. Learning
  *something* about how to combine sleeves is better than not trying.
- **It loses to both static blends that already contain gold.** 1.362 against
  1.462 and 1.436 — and it loses on CAGR by 5.8 percentage points and on alpha
  by 4.1 points, which is not close.
- **The architecture ladder does not deliver the paper's ordering.** Transformer
  1.362 > linear 1.303 > LSTM 1.271. The transformer is best, but its margin
  over a **13-parameter linear model** is 0.06 Sharpe, well inside seed noise.
  The paper's central claim — that attention beats recurrence beats linear — is
  not reproduced at this scale.

### Seed variance

The deck insists on this, and it matters here.

| architecture | seed Sharpes | mean | range |
|---|---|---:|---:|
| linear | 1.205 / 1.277 / 1.339 | 1.274 | 0.134 |
| LSTM | 1.410 / 1.121 / 1.143 | 1.225 | 0.289 |
| transformer | 1.215 / 1.358 / 1.358 | 1.310 | 0.143 |

**No individual seed of any architecture beat the static 60/40 blend.** The
luckiest run in the entire study (LSTM seed 0, Sharpe 1.410) still falls short
of 1.462. The verdict does not depend on which seed you pick, which is the
usual way a result like this gets talked out of.

Note also that the LSTM's spread (0.289) is twice the transformer's, and that
the LSTM's *best* seed beats the transformer's *best* seed. Choosing an
architecture on this evidence would be choosing noise.

### Cost sensitivity — this is where it gets worse

The ML allocator turns over **8.1× per year** one-way. The static blends turn
over **0.8×**. That tenfold difference is the whole cost story:

| strategy | Sharpe @10bps | Sharpe @50bps | Δ |
|---|---:|---:|---:|
| static 60/40 `rotate3`+gold | 1.462 | **1.439** | **-0.023** |
| equal-weight, all risky | 1.315 | 1.293 | -0.022 |
| Momentum Transformer | 1.362 | **1.092** | **-0.270** |
| linear allocator | 1.303 | 1.009 | -0.294 |
| LSTM DMN | 1.271 | 1.024 | -0.247 |
| best single sleeve, trailing 2y | 1.090 | 0.841 | -0.249 |

At 10bps the ML allocator trails the static blend by 0.10 Sharpe. **At 50bps it
trails by 0.35.** The gap widens by a factor of three. Since sleeves are
portfolios and reallocating between them means trading the underlying stocks,
50bps is not a pessimistic hypothetical — it is arguably the more realistic
number, and it is the one that makes the answer unambiguous.

---

## 3. Why it lost — the diagnosis

This is the useful part. The failure is not "ML is bad"; it is specific and
visible in three independent diagnostics that all say the same thing.

### 3.1 The learned policy collapses toward equal weight

Average allocation by year, Momentum Transformer ensemble (%):

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | **gold** | **gilt** | **cash** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 8.0 | 11.9 | 7.8 | 7.5 | 8.0 | 5.0 | **28.6** | 13.0 | 9.9 |
| 2021 | 6.9 | 8.5 | 7.7 | 6.3 | 6.8 | 8.2 | **19.8** | 19.6 | 16.4 |
| 2022 | 8.4 | 11.4 | 6.6 | 8.6 | 8.1 | 9.3 | 15.8 | 17.1 | 14.7 |
| 2023 | 10.8 | 9.0 | 11.9 | 8.8 | 11.5 | 10.4 | 11.5 | 12.1 | 14.0 |
| 2024 | 10.3 | 10.5 | 10.3 | 9.9 | 10.3 | 10.2 | 11.4 | 12.1 | 15.0 |
| 2025 | 10.7 | 11.0 | 11.1 | 10.7 | 10.7 | 10.0 | **11.6** | 11.1 | 13.0 |
| 2026 | 10.0 | 12.4 | 11.9 | 10.3 | 9.3 | 9.5 | 12.6 | 11.9 | 12.1 |

Equal weight is 11.1%. Measuring conviction as the L1 distance from equal
weight (0 = perfectly flat, ~1.78 = maximally concentrated):

| year | 2020 | 2021 | 2022 | 2023 | 2024 | **2025** | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|
| L1 from equal weight | 0.52 | 0.53 | 0.45 | 0.30 | 0.13 | **0.11** | 0.31 |

**The model's conviction decays steadily from 2021 onward as its training
window grows**, and bottoms out in 2025 — the single year when conviction was
worth the most. This is the signature of a Sharpe objective on an expanding,
heterogeneous sample: the more history it sees, the less any one sleeve looks
reliably dominant, and the optimum flattens toward equal weight.

### 3.2 It did not rotate to gold in 2025 — and that is the whole gap

Sleeve returns by year (%). 2025 is the row that decides the study:

| year | ram15 | rotate3 | mom_pit | rel_str | calm | mtf | **gold** | gilt |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 29.2 | 57.4 | 22.9 | 25.4 | 35.0 | -1.2 | 23.6 | 10.3 |
| 2021 | 97.5 | 33.4 | 67.2 | 57.1 | 54.2 | 64.2 | -5.2 | 1.6 |
| 2022 | -3.8 | 13.6 | 6.7 | 4.9 | 3.3 | 4.5 | 12.8 | 1.1 |
| 2023 | 43.8 | 40.9 | 96.4 | 57.2 | 45.5 | 51.6 | 14.7 | 7.9 |
| 2024 | 13.7 | 12.0 | 2.8 | 8.3 | 13.8 | 16.5 | 19.4 | 9.5 |
| **2025** | **-7.2** | **0.7** | **0.9** | **4.4** | **3.6** | **-4.8** | **+71.8** | 7.1 |
| 2026 | 10.1 | 3.3 | 17.4 | 16.5 | 6.6 | 6.2 | 7.1 | 2.4 |

In 2025 every equity sleeve was flat-to-negative and gold returned **+71.8%**.
Portfolio returns that year:

| | 2025 return |
|---|---:|
| static 60/40 `rotate3`+gold (40% gold) | **+25.4%** |
| gold-overlay champion | **+27.5%** |
| Momentum Transformer (11.6% gold) | **+7.7%** |
| equal-weight, 6 strategy sleeves (0% gold) | -0.2% |

**The model held gold at 11.6% — essentially equal weight — through a 72% gold
year.** The static blend held 40% by construction and collected the move.

And this was not an unforecastable jump. GOLDBEES rose steadily all year: +3%
by January, +18% by April, +43% by September, +65% by December. It was a clean,
persistent trend — precisely the object the twelve momentum features exist to
detect.

The model watched it happen and did not move. Its gold weight at each month-end
of 2025 (%):

| Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 9.5 | 13.1 | 14.5 | 13.6 | 10.4 | 10.7 | 9.2 | 9.4 | 12.3 | 11.8 | 13.6 | 13.3 |

The weight oscillated between 9.2% and 14.5% — around equal weight, with no
trend — while the asset it was tracking rose 65%. Its **maximum** gold weight at
any point in 2025 was 16.0%, against a 50% cap it was free to use. The
allocator had twelve months, a cap four times higher than it used, and a
textbook trend, and it did nothing with any of them.

### 3.3 The transformer's attention learned nothing

Deck §4 (pp.29–31) makes interpretability a selling point: attention should
concentrate on momentum turning points and segment the series into regimes. We
measured the attention the model pays to each of the 63 lags when it sets a
weight:

| lag bucket | 0–4d | 5–20d | 21–41d | 42–62d |
|---|---:|---:|---:|---:|
| attention (fold 2025) | 7.9% | 25.4% | 33.3% | 33.4% |
| attention (fold 2026) | 7.9% | 25.4% | 33.3% | 33.3% |
| **uniform baseline** | **7.9%** | **25.4%** | **33.3%** | **33.3%** |

The attention distribution is **uniform to within 0.3%** (max/min across all 63
lags = 1.003; per-sample dispersion 0.00007 against a mean of 0.0159). Rows sum
to 1.0, so this is a real measurement, not a broken capture. The attention
mechanism — the entire point of the architecture — is doing nothing.

Permutation importance agrees. Shuffling each feature across decision dates and
re-scoring the portfolio's Sharpe (baseline ≈ 0.9):

| feature | mean Sharpe drop |
|---|---:|
| `macd_16_48` | 0.014 |
| `macd_32_96` | 0.009 |
| `ret_252` | 0.009 |
| `cpd_gamma_63` | 0.007 |
| `cpd_nu_21` | 0.007 |
| … | … |
| `cpd_gamma_21` | **-0.022** (shuffling *helps*) |

**Destroying any single feature costs at most 0.014 Sharpe on a baseline of
0.9** — under 2% — and the largest effect in either direction is 0.022. Several
features are negative, meaning the portfolio got *better* when they were
scrambled. The allocation barely depends on its inputs at all.

Sections 3.1, 3.2 and 3.3 are three views of one fact: **the model converged to
a near-static diversified blend and stopped responding to its features.**

### 3.4 The structural reason

The sleeves do not offer enough to allocate between. Correlation over the blind
window:

- mean pairwise correlation among the **six strategy sleeves: 0.84**
- mean correlation of **gold** to those six: **0.07**
- mean correlation of **gilt** to those six: **0.00**

The six equity sleeves are near-substitutes — they are all long Indian equity
momentum, differing in ranking rule and holding count. Choosing among them is
close to a no-op. The only decision with real consequences is
**equity vs gold vs cash**, which is a roughly three-dimensional problem with
343 weekly observations.

That is what the static 60/40 blend encodes directly, at 0.8× annual turnover
and zero estimation error. The ML allocator has to *learn* the same decision
from 91–374 training examples, pays 8.1× turnover discovering it week to week,
and arrives at a flatter answer.

---

## 4. Straight answers

**Does ML meta-allocation improve Sharpe over static blends?**
**No.** 1.362 vs 1.462 (static 60/40) and 1.436 (gold overlay) at 10bps; 1.092
vs 1.439 at 50bps. No seed of any architecture beat the static blend.

**Does it improve alpha?**
**No.** 9.91%/yr against NIFTY500 (β 0.48) versus 14.03% for the static blend
(β 0.55). Against NIFTY_MIDCAP150: 6.20% versus 10.34%.

**Does it beat *naive* allocation?**
**Yes** — 1.362 vs 1.139 equal-weight-across-strategies and 1.090 for the
honest trailing-Sharpe single pick. It also has a much better drawdown
(-20.3% vs -37.8% equal-weight). The learning is not worthless; it is just
worth less than knowing to hold gold.

**Did it rotate to gold in 2025?**
**No.** 11.6% average weight — equal weight — during a +71.8% gold year, for a
+7.7% return against the static blend's +25.4%.

**Does the transformer beat the LSTM and the linear model?**
Nominally yes (1.362 / 1.271 / 1.303), but the margin over a 13-parameter
linear model is inside seed noise, and its attention is provably uniform. There
is no evidence here that the architecture is doing the work.

**Is there anything worth keeping?**
Two things. First, the allocator produces a genuinely **lower-risk** book:
-20.3% max drawdown against -26.0% for the static blend and -37.8% for
equal-weight, at β 0.48. If the mandate were drawdown-constrained rather than
Sharpe-maximising, that profile has some merit — though a static
equity/gold/cash blend tuned for the same volatility would likely match it
without the turnover. Second, and more valuable: the **diagnosis** in §3 is
reusable. Any future meta-allocator on this sleeve set faces the same 0.84
correlation wall.

---

## 5. What would have to change for the answer to flip

Stated so this is falsifiable rather than a dead end:

1. **Genuinely decorrelated sleeves.** The binding constraint is that six of
   nine sleeves are 0.84 correlated. Adding short, market-neutral,
   international or non-equity sleeves would give the allocator a decision
   worth making. This is the single highest-value change.
2. **More decisions.** 343 weekly observations is not a deep-learning dataset.
   Daily decisions would give ~1,600 — at the cost of even more turnover, which
   §2 shows is already the ML side's weakest point.
3. **A turnover penalty in the objective, not just a cost.** The model pays
   10bps but has no explicit incentive to be still. An L1 penalty on
   week-to-week weight change would attack the 8.1× turnover directly.
4. **Longer history.** The first fold trains on 91 decisions. The sleeve curves
   start in 2017 because that is when the walk-forward strategies start; there
   is no way to extend them without re-running those strategies further back.

None of these are reasons to disbelieve the current result. They are the
conditions under which it would be worth re-asking the question.

---

## 6. Why the numbers can be trusted

`backtest/studies/ml_allocator/tests.py` — **12/12 passing** — pins the failure modes
that would silently invalidate a study like this:

1. **The training objective is the reported strategy.** The torch Sharpe loss
   and the numpy evaluator compute the same portfolio to 2.7e-07. A model
   optimising something other than what you measure is the classic way this
   goes wrong.
2. **The fast simulator is correct.** It reproduces a deliberately slow
   day-by-day reference loop to **1.4e-14**, at 0, 10 and 50bps.
3. **Features are causal.** Rebuilding every feature on a panel truncated 18
   months early changes nothing in the overlap — max difference **exactly 0.0**.
4. **No fold leakage.** Corrupting all post-training rows by 100× leaves the
   training-window standardisation bit-identical (difference exactly 0.0).
5. **The execution lag is real.** A weight set on day *t* earns nothing on *t*
   or *t+1* and captures the move on *t+2*.
6. **Constraints hold.** The 50% cap binds, masked sleeves get exactly zero
   weight, weights sum to 1.
7. **Costs bite.** A churning book loses 24.9% of terminal value to 10bps costs
   where a buy-and-hold book loses 0.1%.

Additional grounding: the walk-forward is honest by construction (each test
year's weights come only from a model trained on data ending the previous
December); the blind window is identical for every row in §2; and the sleeve
curves are themselves walk-forward OOS, so no in-sample sleeve performance
enters anywhere.

### Caveats

- **Sleeve-level turnover overstates real switching cost.** Two sleeves may
  hold the same stock, so moving between them does not always mean trading. The
  10bps figure is therefore conservative and the 50bps stress doubly so — but
  the static blends are charged identically, so the *comparison* is fair.
- **Cash earns 0%.** The allocator held 13.7% cash on average, which at any
  realistic short rate understates its return by roughly 0.8–1.0%/yr. This does
  not close a 5.8-point CAGR gap.
- **One market, one regime set.** 2020–2026 in India contained one
  extraordinary gold year, and that year drives much of the margin. The static
  blend's advantage is partly the luck of holding 40% gold into it. The
  conclusion that ML *failed to detect* a five-month trend is not luck-dependent.
- **Everything underneath inherits `backtest/README.md` §9** — the glitch
  filter, the cost model, the no-delisting-loss caveat.

---

## 7. Artefacts

All under `backtest/outputs/wf_ml_allocator/`:

| file | contents |
|---|---|
| `equity_curve.csv` | `date,nav,nav_gross` — run contract, primary model, verified loadable by `results/app/visualiser/runs.py` |
| `summary.json` | 32 keys — contract metrics plus alpha/beta, seed Sharpes, yearly returns |
| `config.json` | full config: sleeves, features, folds, seeds, cost model |
| `folds.csv` | per-fold train/test windows and realised OOS return |
| `comparison.csv` | **every** model, seed, ensemble, benchmark and stress row in §2 |
| `all_curves.csv` | daily NAV for all 17 series, for plotting |
| `weights.csv` | 343 weekly decision weights, 9 sleeves — the allocator's full record |
| `weights_by_year.csv` | the §3.1 heatmap data |
| `attention_by_lag.csv` | §3.3 attention distribution |
| `feature_importance.csv` | §3.3 permutation importance |
| `training_log.csv` | 63 trainings: val Sharpe, epochs, early-stop point, runtime |
| `sleeve_windows.csv` | per-sleeve coverage and standalone stats |
| `run.log` | full console transcript |

The primary model is the **Momentum Transformer 3-seed weight ensemble** —
designated in advance as the deck's headline architecture, *not* selected as
the best performer on the test window.

The run-contract files live in `backtest/outputs/wf_ml_allocator/`, so the run is
visible to the visualiser and combiner; `results/app/visualiser/runs.py` loads it as-is (net
and gross curves both parse, 32 summary keys).

> **Updated 2026-08-01.** This paragraph used to say the files lived in
> `backtest/studies/ml_allocator/outputs/` "rather than `backtest/outputs/`, which this
> workstream does not own", and described copying them across as a hypothetical.
> The copy had in fact already been made, and the two directories were
> byte-identical, so the module-local one was deleted and `run.py`'s default
> `--out` now points at the canonical store. No file and no number changed.

Reproduce with:

```bash
cd backtest/studies/ml_allocator
python3 tests.py          # 12 pins, ~5s
python3 run.py            # ~11 min CPU
python3 interpret_run.py  # ~2 min
```
