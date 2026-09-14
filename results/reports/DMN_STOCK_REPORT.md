<!-- Standalone extraction of ML_RANKER_V2_REPORT.md's Study B, 2026-08-01. -->

# `dmn_stock` — the Deep Momentum Network as a position sizer

_Code: `backtest/studies/dmn_stock/`. Run contract: `backtest/outputs/wf_dmn_stock/`.
Working artefacts: `backtest/studies/dmn_stock/outputs/`. This is the report
`dmn_stock/README.md` points at._

_Companion study, sharing the same protocol and written at the same time:_
[`ML_RANKER_V2_REPORT.md`](ML_RANKER_V2_REPORT.md) _(gradient-boosted rankers).
That report carries this study as its Study B; this file is the standalone
version, and the two are identical in substance._

## 1. What was built, and why it is a different question

Four studies in this repo have now asked a model to **choose** something — which
sleeve to hold (`ML_ALLOCATOR_REPORT.md`), which stock to buy
(`ML_RANKER_REPORT.md`, and the gradient-boosted ranker study) — and all four came back with some
version of "it collapsed to equal weight" or "it had signal and paid it to the
tape". The columbia DMN rows were net-negative and were explicitly classified as
a justified skip in `CLASSICAL_OVERLAYS_REPORT.md`'s coverage ledger. This study
asks the one thing the paper's mechanism is actually for: **given a book that
already works, can an LSTM trained end-to-end on the Sharpe-ratio loss decide how
much of each name to hold?**

**The candidate set is fixed and is not a free parameter.** From
`outputs/config.json`:

    pool(t)  = PIT Nifty 500 member
               AND >= 1 cr median turnover / 63 sessions
               AND close > EMA200
               AND 126-day return > 0
               AND 63-day volatility <= the cross-sectional median
    cand(t)  = the top 30 of pool(t) by 12-1 momentum

The volatility median is taken over the engine-eligible cross-section *before*
the two trend gates, matching `wf_csmom_variants.py::mom_lowvol_weights` — taking
it after would make "the calm half" mean something different in 2020 than in
2021. The gated pool runs min 5 / median **105** / max 221 names per day; 115
monthly decision dates, 2017-01-31 → 2026-07-24.

**The network.** A 1-layer LSTM, 16 hidden units, dropout 0.1, sequence length 63
sessions, over the paper's twelve input channels (`nret` at 1/21/63/126/252,
volatility-normalised MACD at (8,24)/(16,48)/(32,96), and changepoint severity
and location at 21 and 63 sessions). Panel tensor (3358, 1023, 12), 165 MB.
Three departures from the paper, each documented in `model.py` as an answer to a
prior failure in this repo:

1. **Softmax instead of tanh.** The paper trades 50 futures long/short and
   squashes each position into (−1, 1) independently. This book is long-only,
   fully invested and cross-sectional, so the thirty candidates compete for one
   rupee through a softmax, capped at **15%** and renormalised differentiably.
2. **Costs inside the loss.** The objective is
   `−√252 · E[R]/√Var[R]` on returns **net of a differentiable 20 bps/|Δw|
   turnover charge** against the same network's weights one rebalance earlier.
   The model is penalised for churn at training time rather than audited for it
   afterwards.
3. **Monthly-horizon returns sampled daily, stride 2.** A sample is "the weights
   at t, the return they earn t+1 → t+22, and the turnover against the weights at
   t−21" — the exact object the backtest realises.

Ten expanding folds, three seeds, purge on the label's end date, validation as
the purged tail of the training window used only for early stopping (max 40
epochs, patience 8). Fold 2017 trains on 285 samples / 52 validation; fold 2026
on 1,232 / 219.

**The harness check, run before anything else is reported.** `mom_lowvol` at
fixed top-8 was rebuilt from scratch inside this study's own plumbing:

| | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| published (`wf_mom_lowvol`) | 28.89% | 1.4376 | −35.64% |
| rebuilt (`check_mom_lowvol8`) | **29.84%** | 1.3895 | **−35.72%** |
| gap | **0.95 pp** (tol 1.5) | — | **0.08 pp** (tol 1.0) |

**PASSED.** The CAGR gap is expected and its source is named in `run.py`: the
published row walks `top_n ∈ {8, 15, 25}` and chose 25 for folds 2017-2018; this
rebuild is fixed top-8 throughout. The drawdown — the tight part of the check,
since it is the same book on the same panel — agrees to 0.08 points. **A
comparison against a number this study cannot regenerate would not be a
comparison, and this one can.**

## 2. Results

Every row through the identical engine, cadence, costs and execution
(`outputs/comparison.csv`):

| book | what it is | CAGR | **Sharpe** | MaxDD | Calmar | vol | α | β | name turn | eng. turn | cost drag |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `check_mom_lowvol8` | harness check | 29.84% | 1.390 | −35.7% | 0.835 | 20.7% | 15.69 | 0.934 | 6.9× | 14.1× | 20.9% |
| **`ctrl_ew_top8`** | **EW, top 8 of the same 30** | **27.55%** | **1.325** | **−35.6%** | **0.773** | 20.2% | 14.09 | 0.912 | 7.0× | 14.2× | 21.1% |
| `dmn_rank_top8_ew` | DMN weights → rank → top 8, EW | 27.04% | **1.346** | −39.2% | 0.690 | 19.5% | 13.97 | 0.881 | 7.9× | 16.0× | 23.3% |
| `dmn_seed0` | one seed, 30 names | 21.49% | 1.235 | −34.0% | 0.632 | 17.2% | 9.44 | 0.850 | 5.4× | 13.1× | 23.7% |
| **`dmn_ensemble`** | **the DMN, 3 seeds, 30 names** | **19.97%** | **1.178** | **−36.0%** | 0.555 | 17.0% | 7.86 | 0.868 | 5.4× | 12.4× | 23.0% |
| `dmn_seed1` | one seed, 30 names | 19.89% | 1.150 | −37.2% | 0.534 | 17.4% | 7.63 | 0.884 | 5.4× | 12.7× | 23.2% |
| `dmn_seed2` | one seed, 30 names | 18.35% | 1.099 | −37.3% | 0.491 | 16.9% | 6.43 | 0.871 | 5.4× | 12.1× | 22.7% |
| `ctrl_ew_top30` | **EW, all 30** — the like-for-like | 17.81% | 1.090 | −37.7% | 0.472 | 16.6% | 6.02 | 0.862 | 5.4× | 11.0× | 21.6% |
| `ctrl_ivol_top30` | inverse-vol, all 30 | 17.35% | 1.077 | −38.3% | 0.453 | 16.4% | 5.73 | 0.853 | 5.4× | 11.1× | 21.8% |
| *`mom_lowvol`* | *the bar* | *28.89%* | *1.435* | *−35.6%* | *0.811* | *19.3%* | *15.69* | *0.860* | — | — | — |
| *`wf_csmom_volscaled`* | | *23.20%* | *1.122* | *−41.7%* | *0.556* | *20.9%* | *9.23* | *1.018* | — | — | — |
| *RAM-15 (`wf_ram15`)* | | *19.05%* | *0.929* | *−38.4%* | *0.496* | *21.6%* | *7.04* | *0.936* | — | — | — |

Seed Sharpes **1.235 / 1.150 / 1.098**, range **0.137**, CAGR range 3.14 points.
The ensemble sits at 1.178 — between its members, beating two of three.

### Finding 1 — the learned sizing does beat equal weight, on the identical names

`ctrl_ew_top30` holds exactly the same thirty names on exactly the same dates and
differs from `dmn_ensemble` in the weight vector and nothing else. **The network
wins by 2.16 points of CAGR, 0.088 Sharpe and 1.7 points of drawdown, and it wins
in 9 of 10 calendar years** (`yearly_returns_compare.csv`):

| year | `dmn_ensemble` | `ctrl_ew_top30` | Δ | `ctrl_ew_top8` | Δ vs top-8 |
|---|---:|---:|---:|---:|---:|
| 2017 | 38.40 | 38.30 | +0.10 | 51.29 | **−12.89** |
| 2018 | −10.53 | −10.76 | +0.23 | −9.06 | −1.47 |
| 2019 | 13.88 | 7.57 | **+6.31** | 16.19 | −2.31 |
| 2020 | 19.00 | 11.74 | **+7.26** | 32.82 | **−13.82** |
| 2021 | 76.49 | 73.84 | +2.65 | 77.47 | −0.98 |
| 2022 | 11.10 | 9.93 | +1.17 | 27.10 | **−16.00** |
| 2023 | 48.31 | 47.97 | +0.34 | 53.24 | −4.93 |
| 2024 | 34.06 | 30.63 | +3.43 | 42.51 | −8.45 |
| 2025 | −7.80 | −7.07 | **−0.73** | 3.38 | −11.18 |
| 2026 YTD | −5.59 | −6.00 | +0.41 | −5.40 | −0.19 |

Against inverse-volatility sizing on the same names — a real, non-trivial rule —
it wins by 2.62 points of CAGR and 0.10 Sharpe. **This is the first time a model
in this repo has beaten its own mechanical control on the exact object it was
asked to produce.** It is worth saying plainly, because the four preceding
studies could not.

### Finding 2 — and the sizing IC says it is not significant

Spearman correlation between the weight the network assigned and the return the
name delivered, within each decision date (`sizing_ic.csv`, 113 decisions):

| year | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | **ALL** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mean IC | 0.011 | −0.007 | 0.089 | 0.124 | 0.021 | −0.035 | 0.030 | 0.051 | −0.006 | 0.101 | **0.0340** |
| t | 0.20 | −0.11 | 2.24 | 1.82 | 0.39 | −0.50 | 0.68 | 1.11 | −0.07 | 2.07 | **1.84** |
| hit rate % | 58.3 | 41.7 | 66.7 | 66.7 | 66.7 | 41.7 | 50.0 | 50.0 | 41.7 | 80.0 | **54.9** |

**0.034 with t = 1.84 and a 54.9% hit rate is not a signal you would act on.**
It is positive in 6 of 10 years and reaches significance in two. Compare Study
A's stock-selection IC of 0.0571 at t = 5.76 — the sizing signal is roughly half
the magnitude with a third of the t-statistic.

The tension between Finding 1 and Finding 2 resolves through the concentration
diagnostic, and the resolution is the most interesting thing in this study.

### Finding 3 — the network collapsed to equal weight in exactly the folds where early stopping fired at epoch 0

Concentration of the ensemble's weight vector by year — L1 distance from uniform,
effective N out of 30, and the fold's mean best validation epoch across the three
seeds (`concentration_by_year.csv` × `folds.csv`):

| year | L1 from uniform | **effective N** | max weight | top-5 share | best epoch by seed | mean best val Sharpe |
|---|---:|---:|---:|---:|---|---:|
| 2017 | 0.022 | **29.98** | 0.035 | 17.3% | **0, 0, 0** | 0.085 |
| 2018 | 0.061 | **29.84** | 0.038 | 18.5% | **0, 4, 0** | 3.901 |
| 2019 | 0.879 | **13.64** | 0.135 | 52.3% | 7, 21, 20 | 0.146 |
| 2020 | 0.502 | 20.87 | 0.091 | 37.2% | 15, 8, 0 | 0.780 |
| 2021 | 0.530 | 21.50 | 0.084 | 34.3% | 13, 7, 2 | 0.835 |
| 2022 | 0.076 | **29.76** | 0.039 | 18.8% | **0, 1, 0** | 4.173 |
| 2023 | 0.057 | **29.86** | 0.038 | 18.4% | **0, 0, 0** | 1.060 |
| 2024 | 0.190 | **28.38** | 0.053 | 23.1% | **0, 2, 3** | 2.571 |
| 2025 | 0.470 | 21.12 | 0.086 | 38.0% | 12, 2, 2 | 2.607 |
| 2026 | 0.764 | 15.94 | 0.113 | 45.8% | 8, 15, 7 | 0.502 |
| **mean** | **0.337** | **24.44 of 30** | **0.069** | | | |

**The split is exact.** Rank the ten folds by mean best validation epoch across
the three seeds: the five lowest are 2017 (0.00), 2023 (0.00), 2022 (0.33), 2018
(1.33) and 2024 (1.67), and those are **precisely** the five folds with effective
N ≥ 28.4. The five highest are 2025 (5.33), 2021 (7.33), 2020 (7.67), 2026
(10.00) and 2019 (16.00), and those are **precisely** the five with effective N ≤
21.5. There is no overlap in either direction. In the first group early stopping
retained the first checkpoint, so the model that traded is essentially the
initialisation — and an untrained softmax over thirty logits is uniform. In the
second the network trained for 5-16 epochs and produced genuinely concentrated
books (effective N 13.6 to 21.5, top-5 share 34-52%).

And the payoff tracks it: the three largest wins over `ctrl_ew_top30` are **2019
(+6.31), 2020 (+7.26) and 2021 (+2.65)** — three of the five folds where the
network actually deviated. The other two deviating folds gave −0.73 (2025) and
+0.41 (2026). So the honest reading of Finding 1 is: **the network adds about
two points a year on average, and essentially all of it comes from three of the
five folds in which it did not collapse to equal weight.** Five folds out of ten,
it is uniform weighting with extra steps.

The validation Sharpes make this worse rather than better. `folds.csv` records
mean best validation Sharpes of **3.90 (2018)**, **4.17 (2022)** and **2.61
(2025)**. An annualised Sharpe above 3 on a long-only equity book is not a real
number; it is what a short, purged validation tail produces when it happens to
cover a straight-line rally. **Early stopping was selecting on noise in precisely
the folds where it fired immediately**, which is a plausible mechanism for the
collapse and is stated as a hypothesis, not a measurement — the study does not
contain an ablation that isolates it.

### Finding 4 — it learned a little about *what* to hold, and it does not matter

`weight_vs_momentum.csv` gives the per-date Spearman correlation between the
network's weights and the candidates' 12-1 momentum rank: mean **+0.158** over
113 dates, ranging from −0.487 (2019-02) to +0.618 (2024-06). So it is not
re-deriving the momentum sort it was handed — it is doing something loosely
correlated with it, and the correlation itself drifts across regimes (broadly
negative through 2019, broadly positive through 2024).

Used purely as a ranking — take the top 8 by learned weight, equal-weight them —
it returns **27.04% / 1.346 / −39.2%** against taking the top 8 by plain 12-1
momentum at **27.55% / 1.325 / −35.6%**. That is a tie on return, +0.02 on
Sharpe, and 3.5 points worse on drawdown. **The net learned what to hold about as
well as 12-1 momentum already knew, and it learned how to size at an IC of
0.034.**

### Finding 5 — the turnover penalty in the loss did work

This is the one place where a design decision demonstrably paid. At the 25 bps
flat stress regime:

| book | Sharpe @ Groww+5bps | Sharpe @ 25 bps | Δ | CAGR Δ | cost drag |
|---|---:|---:|---:|---:|---|
| **`dmn_ensemble`** | 1.1778 | 1.1563 | **−0.022** | **−0.43 pt** | 23.0% → 25.6% |
| `ctrl_ew_top30` | 1.0896 | 1.0766 | −0.013 | −0.25 pt | 21.6% → 23.1% |
| `ctrl_ivol_top30` | 1.0771 | 1.0644 | −0.013 | −0.24 pt | 21.8% → 23.4% |
| `ctrl_ew_top8` | 1.3255 | 1.2718 | −0.054 | −1.35 pt | 21.1% → 28.8% |
| `dmn_rank_top8_ew` | 1.3463 | 1.2821 | −0.064 | −1.53 pt | 23.3% → 31.7% |
| `check_mom_lowvol8` | 1.3895 | 1.3364 | −0.053 | −1.38 pt | 20.9% → 28.6% |

The DMN's engine turnover is 12.36×/yr but its **name** turnover is only 5.44×,
because the churn is spread across thirty names in small weight increments rather
than concentrated in whole-position round trips. Under a flat per-side regime it
gives up 0.022 of Sharpe where the top-8 books give up 0.053-0.064. **Putting the
cost term inside the objective produced a genuinely cost-robust book.** It just
produced a cost-robust book at a width that costs 10 points of CAGR to occupy.

## 3. The verdict

**`dmn_ensemble` (19.97% / 1.178 / −36.0%) loses to its own equal-weight
control `ctrl_ew_top8` (27.55% / 1.325 / −35.6%) in 10 years out of 10, and the
learned sizing adds almost nothing on its own terms (sizing IC 0.034, t = 1.84).**
It beats equal weight over the identical thirty names by 2.16 points and 0.09
Sharpe in 9 of 10 years, which is real and is the first mechanical-control win
any model in this repo has scored — but the study was framed at a book width
where two points of sizing was competing against ten points of concentration, and
concentration won without a model. The net learned *what* to hold about as well
as 12-1 momentum already did (`dmn_rank_top8_ew` 27.04% / 1.346 against 27.55% /
1.325), and it learned *how much* at an information coefficient indistinguishable
from zero.

The mechanism behind that is now measured rather than asserted: **the network
collapsed to near-perfect equal weight in five of ten folds, and those five are
exactly the folds where early stopping retained the first checkpoint.** The
allocator study's finding — "it collapsed to equal weight" — has recurred here in
a sharper, dated, per-fold form.

**What this licenses:** the Sharpe-loss-with-turnover-penalty construction is
sound and produces the most cost-insensitive learned book in the repo. **What it
does not license:** running it at thirty names. If the idea is retried, the
candidate width is the parameter to attack, and the honest control it must beat
is `ctrl_ew_top8` at 27.55% / 1.325 / −35.6%.

---

---

## Verification record

_Added 2026-08-01, before these numbers were admitted to
[`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md)._

| Check | Result |
|---|---|
| Causality / leakage pins (`backtest/studies/dmn_stock/tests.py`) | **50 passed, 0 failed** — including *"book provenance is strictly backward-looking"* and *"a model trained through the decision date is rejected"* |
| Fold layout | 10 expanding folds, train from 2013, purged: each fold trains through the prior 31 December and tests the following calendar year |
| Costs | Groww itemised + 5 bps slippage; a 25 bps flat stress is run alongside and reported per book |
| Harness check | `mom_lowvol` top-8 rebuilt inside this study returns **29.84%** against the published **28.89%** — a 0.95 pp gap inside the 1.5 pp tolerance, so the engine agrees with `wf_mom_lowvol` |
| Seed stability | 3 seeds, Sharpe 1.235 / 1.150 / 1.098, range **0.137** — reported, not averaged away |

**Posture: BLIND.** The book, the folds and the costs are all clean. The
headline `dmn_ensemble` row is a fully blind number and can be quoted as one.
The caveat on it is not a validity caveat but an economic one: it loses to its
own mechanical control, which is stated in §3 above.
