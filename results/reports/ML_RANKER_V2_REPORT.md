# Two ML studies: a top-of-book ranker with a turnover buffer, and a Deep Momentum Network as a position sizer

**Study A — `ml_ranker_v2`: does fixing the loss function and the turnover fix the
model? No. The plain 12-1 momentum control beat every learned ranker on the full
universe, and the repair the control benefited from most was the one written for
the model.**

**Study B — `dmn_stock`: can an LSTM trained on the Sharpe loss decide how much of
each name to hold? Slightly, and it does not matter. Learned sizing beats equal
weight over the identical thirty names by 2.2 points of CAGR in 9 of 10 years —
and loses to simply cutting the same book to eight names by 7.6 points, in 10
years out of 10.**

`results/reports/ML_RANKER_REPORT.md` ended with a numbered list of things that would
have to change for its verdict to flip. Study A implements the top three:
a top-of-book training objective, a holding buffer, and the low-volatility
synthesis. Five objectives, sixty books, one blind window. The headline is that
**the control won again, and won by more than it did in v1** — 27.12% / 1.116
against the best learned row's 21.37% / 1.033 — and that the reason is the
opposite of what v1 predicted. Study B is the first time the Deep Momentum
Network idea has been given a fair walk-forward test at the stock level on this
panel; the columbia DMN rows were net-negative and were never re-run.

**Protocol, identical for both studies and identical to every row in
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md):** point-in-time
Nifty-500 price panel with the delisted names kept, ≥ ₹1 cr / 63-day median
turnover filter, expanding train from 2014-01-01, ten 12-month blind folds
2017-01-02 → 2026-07-24, purge on the **label's end date**, Groww itemised
delivery costs + 5 bps slippage, ₹10 lakh capital, monthly rebalance, decided at
a close and executed at the next.

**The bar, quoted from its own artefact** (`backtest/outputs/wf_mom_lowvol/summary.json`):
`mom_lowvol` — 12-1 momentum inside the calm half of the universe — at
**28.8876% CAGR / 1.4376 Sharpe / −35.6375% MaxDD**, 9/10 folds positive.

Code: `backtest/studies/ml_ranker_v2/`, `backtest/studies/dmn_stock/`.
Run contracts: `backtest/outputs/wf_ml_ranker_v2/`,
`backtest/outputs/wf_ml_ranker_v2_lowvol/`, `backtest/outputs/wf_dmn_stock/`.
Generated 2026-07-31.

---

## The headline table

Blind out-of-sample, 2017-01-02 → 2026-07-24, every row. Benchmarks interleaved,
because the benchmark is the bar. Every model row is the best variant of its
objective on the full universe; the complete 60-book grid is in
`backtest/studies/ml_ranker_v2/outputs/comparison.csv` and §2.2 below.

| Study | Book | CAGR | **Sharpe** | MaxDD | Calmar | turn/yr | posture |
|---|---|---:|---:|---:|---:|---:|---|
| — | *`mom_lowvol` (`wf_mom_lowvol`) — **the bar*** | *28.89%* | ***1.435*** | *−35.6%* | *0.811* | — | blind |
| A | **`lowvol_v2_rank_n8` — low-vol champion** | **33.44%** | **1.446** | −41.4% | 0.807 | 9.1× | **hindsight-picked, see §4** |
| A | `lowvol_v2_reg_w_n8_buf16` — best low-vol Sharpe | 32.92% | **1.633** | **−33.3%** | **0.987** | 9.7× | hindsight-picked |
| A | `lowvol_ctl_mom121_n8` — 12-1 control in the same pool | 29.90% | 1.388 | −35.8% | 0.835 | 7.0× | mechanical |
| B | `check_mom_lowvol8` — the bar rebuilt inside Study B | 29.84% | 1.390 | −35.7% | 0.835 | 6.9× | harness check |
| B | `ctrl_ew_top8` — equal weight, top 8 of the DMN pool | 27.55% | 1.325 | −35.6% | 0.773 | 7.0× | mechanical control |
| A | **`ctl_mom121_buf60` — full-universe champion (control)** | **27.12%** | **1.116** | −42.1% | 0.644 | **1.6×** | buffer picked on the blind window |
| B | `dmn_rank_top8_ew` — DMN weights used only to rank | 27.04% | 1.346 | −39.2% | 0.690 | 7.9× | blind |
| A | `ctl_mom121_bufwf` — same control, buffer chosen **blind** | 25.35% | 1.073 | −45.5% | 0.557 | 2.0× | **fully blind** |
| A | `ctl_mom121` — no buffer (v1's control) | 24.75% | 1.053 | −47.0% | 0.527 | 3.9× | pure prior |
| — | *pinned 12-1 top-20 (`wf_leap_cagrfirst_mom121_fixed`)* | *24.12%* | *1.074* | *−47.1%* | *0.512* | — | blind |
| A | **`v1_reg` — best learned ranker, full universe** | **21.37%** | **1.033** | −45.6% | 0.469 | 9.9× | blind |
| — | *`wf_csmom_volscaled`* | *23.20%* | *1.122* | *−41.7%* | *0.556* | — | blind |
| B | **`dmn_ensemble` — the DMN, 3 seeds, sizing 30 names** | **19.97%** | **1.178** | **−36.0%** | 0.555 | 5.4× | blind |
| — | *RAM-15 (`wf_ram15`)* | *19.05%* | *0.929* | *−38.4%* | *0.496* | — | blind |
| — | *Keep-Winners Rotation (`wf_rotate3`)* | *18.48%* | *0.969* | *−37.6%* | *0.492* | — | blind |
| B | `ctrl_ew_top30` — equal weight, all 30 candidates | 17.81% | 1.090 | −37.7% | 0.472 | 5.4× | mechanical control |
| — | *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.026* | *−44.2%* | *0.400* | — | — |
| B | `ctrl_ivol_top30` — inverse-vol, all 30 candidates | 17.35% | 1.077 | −38.3% | 0.453 | 5.4× | mechanical control |
| A | `v2_clf_tb` — top-vs-bottom classifier | 17.17% | 0.949 | −40.7% | 0.422 | 10.1× | blind |
| A | `v2_reg_w_buf60` — tail-weighted regression | 16.66% | 0.834 | −51.9% | 0.321 | 7.7× | blind |
| — | *NIFTY500 buy & hold* | *13.21%* | *0.858* | *−38.3%* | *0.345* | — | — |
| A | `v2_clf_buf60` — top-decile classifier | 8.59% | 0.445 | **−80.4%** | 0.107 | 4.7× | blind |
| A | `v2_rank_buf60` — LambdaRank NDCG@20 | 6.66% | 0.376 | **−83.0%** | 0.080 | 4.0× | blind |

`turn/yr` is one-way **name** turnover measured from the book's own decisions
(`comparison.csv::name_turnover_per_yr`), not the engine's value turnover.

### The verdicts, one line each

| Question | Verdict |
|---|---|
| **A1 — do top-of-book objectives beat v1's whole-cross-section loss?** | **No, and two of them fail catastrophically.** LambdaRank@20 returns **6.66% / 0.376 / −83.0%** and the top-decile classifier **8.59% / 0.445 / −80.4%**, both with *negative* out-of-sample IC. The objective that most literally matches the portfolio is the worst book in the study. v1's §9 recommendation #1 is **falsified**. |
| **A2 — does a holding buffer close the gap?** | **It works, and it helps the control most.** The buffer takes the 12-1 control from 24.75% / 1.053 at 3.9× turnover to 27.12% / 1.116 at **1.6×**; it takes the best learned model from 21.37% to **19.79%**. The repair written for the model was collected by the feature. |
| **A3 — does the learned ranker beat plain 12-1 momentum on the full universe?** | **No. Not one of the five objectives comes close.** Best learned row 21.37% / 1.033 against the control's 27.12% / 1.116 — a **5.75-point** gap, wider than v1's 3.38. The gap survives the fully-blind buffer (25.35% / 1.073), all three seeds, and a 25 bps cost stress. |
| **A4 — does the low-vol champion beat the 28.89% bar?** | **On CAGR yes; on everything else it is a coin-flip bought with turnover and hindsight.** 33.44% vs 28.89% CAGR, but **1.446 vs 1.435** Sharpe, **−41.4% vs −35.6%** drawdown, **0.807 vs 0.811** Calmar, at 9.1× name turnover and 25.9% of terminal value in costs. It is the argmax of CAGR over 36 screened books scored on the blind window, produced by the objective with the **most negative IC in the study**. §4 labels it and says what it does not license. |
| **B1 — can an LSTM on the Sharpe loss size a book?** | **Marginally, and only when it bothers.** Against equal weight over the **identical** 30 names: 19.97% / 1.178 / −36.0% vs 17.81% / 1.090 / −37.7%, ahead in **9 of 10 years**. Sizing IC **0.034 (t = 1.84)** over 113 decisions — not significant. |
| **B2 — is that worth having?** | **No.** The same 30 candidates cut to the top 8 by plain 12-1 momentum and equal-weighted returns **27.55% / 1.325 / −35.6%**, and `dmn_ensemble` loses to it in **10 years out of 10**. The network won the argument it was given and the argument was worth 2 points where concentration was worth 10. |
| **B3 — did it learn *what* to hold, as opposed to how much?** | **Slightly.** Its own weights used purely as a ranking, cut to 8, equal-weighted: **27.04% / 1.346 / −39.2%** — a statistical tie with 12-1's 27.55% / 1.325 / −35.6%, winning 0.02 Sharpe and giving back 3.5 points of drawdown. |

---

# STUDY A — `ml_ranker_v2`

## 1. What v2 changed, and what it deliberately did not

v1's finding was precise: the gradient booster had **real signal** (IC 0.0571,
t = 5.76, positive in all ten blind years) and **lost the money anyway** —
21.37% / 1.033 against plain 12-1 momentum's 24.75% / 1.053, because it turned
over 9.85× a year against 3.92× and handed 31.1% of terminal value to friction
against 15.6%. Gross of costs the two were a tie (26.20% vs 26.99%). So the
defeat was diagnosed as a *spending* failure rather than a *ranking* failure, and
three repairs were named. All three are implemented here.

**Everything else is imported, not copied.** `backtest/studies/ml_ranker_v2/objective.py`
and `book.py` pull `data.py`, `features.py`, `model.py`, `diagnostics.py` and
`portfolio.py` straight out of `backtest/studies/ml_ranker/`, so the panel (1,023
symbols, 3,108 sessions), the universe (median 463 eligible names/day), the
nineteen raw features in their thirty-eight within-date views, the weekly-train /
monthly-trade cadence, the annual expanding retrain and the purge cannot drift.
The fold table is byte-for-byte v1's: 152 train dates / 58,386 rows in 2017
through a label end of 2016-12-26, out to 622 dates / 280,216 rows in 2026
(`outputs/folds.csv`).

**Repair 1 — the loss.** v1's `HistGradientBoostingRegressor` minimises squared
error on the cross-sectional rank, which spends its capacity in the middle of a
460-name cross-section while the book lives in the extreme 4%. Four replacements
were fitted on identical folds, features, seeds and model capacity (300
iterations, lr 0.05, 31 leaves, 200 samples/leaf, L2 1.0, 70% of features per
split — mapped onto LightGBM's names for the ranker, so if v2 wins it is the loss
that won):

| key | objective | training rows, fold 2026 |
|---|---|---:|
| `v1_reg` | v1's squared error on the centred rank, **refitted inside this run** | 280,216 |
| `v2_clf` | `HistGradientBoostingClassifier` on "finishes in the top decile", ranked by P(top) | 280,216 (10.0% positive) |
| `v2_rank` | `lightgbm 4.7.0` `LGBMRanker`, LambdaRank, one query group per date, NDCG@20, truncation 30, grades (0.95→4, 0.90→3, 0.80→2, 0.60→1) | 280,216 |
| `v2_clf_tb` | the same classifier trained **only on the top and bottom 20%** of each cross-section, middle discarded as NaN | 112,077 (50.0% positive) |
| `v2_reg_w` | v1's loss with **tail-concentrated sample weights** `1 + 4·(2·\|rank\|)²` — 5× at either extreme, 1× at the median | 280,216 |

`v1_reg` being refitted rather than quoted matters: every v2-vs-v1 number below
is a same-run comparison, not a cross-run one. It reproduces v1's published row
to four decimals (21.3732% / 1.033 / −45.5582%), which is the implementation
check that nothing drifted.

**Repair 2 — the buffer.** Enter on the top 20; sell a name only when it falls
out of a wider top `exit_rank`. Grid {30, 40, 60}, applied identically to every
score source **including the control**, plus a walk-forward-selected schedule
(`bufwf`) that picks each year's rank from the fixed-rule record that existed
before that year began, with a pre-specified default of 40 for the first year.

**Repair 3 — the low-volatility synthesis.** v1's permutation importance found
`vol_63` was the model's single most important input; `wf_mom_lowvol` applies the
same idea mechanically and is the repo's best blind row. So both the model and
the control were re-run restricted to the calm half of each date's eligible
cross-section (`vol_63 ≤ the within-date median`, median pool **241 names/date**
over 115 decision dates), at widths 8 and 20.

**One thing was deliberately not changed:** capacity. Every objective gets the
same hyperparameters. This is the difference between testing a loss function and
testing a bigger model.

---

## 2. The full universe: the control won, and won by more than in v1

### 2.1 The top-of-book objectives failed, and failed in the way their own code predicted

| objective | best full-universe variant | CAGR | **Sharpe** | MaxDD | gross CAGR | cost drag | **mean IC** | IC t | turn/yr |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ctl_mom121` | `ctl_mom121_buf60` | **27.12%** | **1.116** | −42.1% | 28.36% | **8.9%** | +0.0437 | 2.96 | **1.6×** |
| `v1_reg` | `v1_reg` (no buffer) | 21.37% | 1.033 | −45.6% | 26.20% | 31.1% | **+0.0571** | **5.76** | 9.9× |
| `v2_clf_tb` | `v2_clf_tb` (no buffer) | 17.17% | 0.949 | −40.7% | 21.98% | 31.9% | +0.0551 | **6.10** | 10.1× |
| `v2_reg_w` | `v2_reg_w_buf60` | 16.66% | 0.834 | −51.9% | 20.50% | 26.6% | +0.0570 | 5.99 | 7.7× |
| `v2_clf` | `v2_clf_buf60` | 8.59% | 0.445 | **−80.4%** | 11.53% | 22.5% | **−0.0103** | −0.86 | 4.7× |
| `v2_rank` | `v2_rank_buf60` | 6.66% | 0.376 | **−83.0%** | 9.33% | 21.0% | **−0.0171** | −1.37 | 4.0× |

**The two objectives written specifically to fix v1's problem produced the two
worst books in the repo.** `v2_rank` — LambdaRank with NDCG truncated at 20,
the objective that most literally matches a 20-name portfolio — returns 6.66% at
a **−83.0% drawdown**. `v2_clf` returns 8.59% at −80.4%. Both have negative
out-of-sample information coefficients, and both are negative at *every* horizon
tested: `v2_rank` runs −0.0003 / −0.0109 / −0.0171 / −0.0203 / **−0.0327
(t = −2.42)** at 5 / 10 / 21 / 42 / 63 sessions (`ic_decay.csv`). That is not
noise around zero. Those two models learned something reliably wrong.

**The mechanism is written down in `objective.py` before any result was seen, and
`pick_profile.csv` confirms it exactly.** P(top decile) is not E[return]: the
names most likely to finish in the top decile of a cross-section are the most
volatile ones, and they are equally likely to finish in the bottom decile, which
neither objective is told about. Mean within-date rank of the names each book
actually held (0 = the median name of that date, +0.5 = the top):

| characteristic | `ctl_mom121` | `v1_reg` | `v2_reg_w` | `v2_clf_tb` | **`v2_clf`** | **`v2_rank`** |
|---|---:|---:|---:|---:|---:|---:|
| **63-day volatility** | +0.236 | −0.025 | −0.033 | **−0.146** | **+0.326** | **+0.348** |
| 21-day volatility | +0.184 | −0.037 | −0.044 | −0.146 | +0.264 | +0.291 |
| 12-1 momentum | **+0.478** | +0.119 | +0.119 | +0.074 | +0.059 | +0.058 |
| 252-day return | +0.469 | +0.095 | +0.097 | +0.048 | +0.060 | +0.059 |
| distance from 252-day high | +0.145 | +0.050 | +0.066 | +0.080 | **−0.084** | **−0.080** |

`v2_clf` and `v2_rank` sit at the **85th percentile of 63-day volatility** with
essentially no momentum tilt (+0.058 against the control's +0.478) and a
*negative* tilt on distance-from-high. They are not momentum books at all. They
are variance books, and buying variance is the cheapest way to raise a right-tail
hit rate when nothing in the loss punishes the left tail. The −83% drawdown is
that decision, realised.

**Both repairs to that defect worked on the signal and neither worked on the
money.** `clf_tb` (train only on the extremes, so volatile names populate both
classes and variance stops separating them) lands at **−0.146** volatility rank
— the most volatility-averse book in the study — and recovers a healthy IC of
+0.0551 with the **highest 21-session t-statistic of any score source in the
study, 6.10**, positive in 73.5% of months. `reg_w` (symmetric, continuous, tail-weighted) recovers
+0.0570 / t = 5.99 / 75.2% of months, statistically indistinguishable from
`v1_reg`. Both then return 17.17% and 16.66% against `v1_reg`'s 21.37%. **The
tail-focused losses reproduced v1's signal and monetised less of it.**

### 2.2 The buffer works — for the feature

Every score source got the identical grid, which is the point of running it that
way. CAGR / Sharpe / one-way name turnover:

| source | no buffer | buf 30 | buf 40 | buf 60 | **`bufwf` (blind)** |
|---|---|---|---|---|---|
| **`ctl_mom121`** | 24.75 / 1.053 / 3.9× | 25.00 / 1.063 / 2.7× | 26.83 / **1.125** / 2.1× | **27.12** / 1.116 / **1.6×** | 25.35 / 1.073 / 2.0× |
| `v1_reg` | **21.37** / **1.033** / 9.9× | 20.32 / 0.989 / 9.1× | 19.17 / 0.943 / 8.5× | 19.79 / 0.959 / 7.6× | 19.60 / 0.958 / 8.9× |
| `v2_clf_tb` | **17.17** / **0.949** / 10.1× | 16.40 / 0.916 / 9.4× | 17.11 / 0.947 / 8.8× | 14.54 / 0.822 / 7.7× | 15.55 / 0.874 / 8.9× |
| `v2_reg_w` | 14.82 / 0.761 / 9.9× | 15.86 / 0.806 / 9.2× | 15.86 / 0.806 / 8.7× | **16.66** / **0.834** / 7.7× | 16.07 / 0.814 / 8.6× |
| `v2_clf` | 6.38 / 0.370 / 8.2× | 6.03 / 0.356 / 6.9× | 3.71 / 0.273 / 6.0× | **8.59** / **0.445** / 4.7× | 7.51 / 0.409 / 4.8× |
| `v2_rank` | 3.50 / 0.265 / 7.9× | 3.94 / 0.281 / 6.5× | 5.51 / 0.337 / 5.4× | **6.66** / **0.376** / 4.0× | 4.74 / 0.310 / 4.4× |

**The buffer is worth +2.37 points of CAGR and +0.06 Sharpe to the 12-1 feature,
and −1.58 points to the best learned model.** It also cuts the control's
turnover by 59% (3.92× → 1.60×) and its cost drag from 15.6% to **8.9% of
terminal value**, the lowest of any book in the study. On the models it cuts
turnover by only 23% (9.85× → 7.55×) and takes return with it.

That asymmetry has a clean reading. A buffer is a bet that this month's ranking
is mostly last month's ranking plus noise, so refusing to act on small changes
saves cost and loses nothing. 12-1 momentum is a slow, persistent characteristic
and the bet pays. The booster's score is not: it is a function of 38 inputs
including a volatility term that moves fast, so freezing a stale score costs real
information. **v1's §9 diagnosed the model's 9.85× turnover as waste. It was not
waste; it was the price of the signal, and the same instrument applied to the
feature is nearly free.**

**The 27.12% is the argmax of a four-cell grid scored on the blind window, and
must be labelled.** `ctl_mom121_bufwf` is the honest version — each year's exit
rank chosen from the record that existed before it opened, with a pre-specified
default of 40 for 2017 (the schedule ran 40, 40, 40, 60, 60, 40, 40, 40, 40, 40;
`buffer_schedule.csv`). Blind, it returns **25.35% / 1.073 / −45.5% at 2.0×
turnover**. That is the number that belongs on a leaderboard. It still beats
every learned objective by at least 4 points of CAGR, and it still loses to the
28.89% bar.

### 2.3 Cost stress at 25 bps flat, no separate slippage

Run on the six best main-group rows and the four best screened rows only, because
re-running sixty books to restate the same conclusion doubles the runtime.

| book | Sharpe @ Groww+5bps | Sharpe @ 25 bps | Δ | CAGR Δ | cost drag |
|---|---:|---:|---:|---:|---|
| `ctl_mom121_buf60` | 1.1157 | 1.1121 | **−0.004** | −0.11 pt | 8.9% → 9.6% |
| `ctl_mom121_buf40` | 1.1247 | 1.1185 | −0.006 | −0.19 pt | 10.3% → 11.5% |
| `ctl_mom121_bufwf` | 1.0731 | 1.0677 | −0.005 | −0.16 pt | 10.1% → 11.2% |
| `ctl_mom121` (no buffer) | 1.0525 | 1.0372 | −0.015 | −0.45 pt | 15.6% → 18.5% |
| `v1_reg` | 1.0330 | 0.9842 | **−0.049** | −1.23 pt | **31.1% → 37.5%** |
| `lowvol_v2_rank_n8` | 1.4459 | 1.3804 | **−0.066** | −1.87 pt | **25.9% → 35.2%** |
| `lowvol_v2_reg_w_n8_buf16` | 1.6327 | 1.5495 | −0.083 | −2.02 pt | 27.2% → 37.1% |

**The buffered control is the most cost-insensitive book in the repo**: at a cost
regime 2.5× harsher it gives up 0.004 of Sharpe. The learned ranker gives up
0.049 and the low-vol champion 0.066. Nothing here is fatal, but every gap in
this report widens under stress rather than closing.

### 2.4 Seed stability

Three seeds, each run as its own standalone book, on `v1_reg` — the best learned
objective by full-universe CAGR, chosen from the results rather than
pre-declared (`seed_stability.csv`):

| seed | CAGR (no buffer) | Sharpe | CAGR (buf 40) | Sharpe | mean IC |
|---|---:|---:|---:|---:|---:|
| 0 | 20.47% | 0.997 | 21.08% | 1.022 | 0.0554 |
| 1 | 22.70% | 1.073 | 23.29% | 1.095 | 0.0569 |
| 2 | 18.63% | 0.926 | 19.71% | 0.963 | 0.0571 |
| **3-seed ensemble** | **21.37%** | **1.033** | 19.17% | 0.943 | **0.0571** |

Sharpe range **0.147**, identical to v1's. The IC barely moves across seeds
(0.0554–0.0571) while the Sharpe moves by 0.147 — the same v1 finding, that the
signal is stable and its translation into twenty names is not. **No seed at
either buffer setting comes within 3.8 points of CAGR of the control's 27.12%,
and none beats even the un-buffered control's 24.75%.** The verdict is robust to
seeding in the direction that matters.

Note one oddity, reported rather than smoothed: at buf 40 every individual seed
beats the 3-seed ensemble (21.08 / 23.29 / 19.71 against 19.17). Averaging raw
scores across seeds and then applying a rank-threshold buffer is not the same
operation as averaging three buffered books, and the interaction costs the
ensemble here. It is not load-bearing for any conclusion.

---

## 3. Signal: the ranking is still better than the feature's, and it still does not pay

### 3.1 Information coefficient by year

Spearman correlation between the predicted ordering on each of 113 blind monthly
decision dates and the ordering the next 21 sessions delivered
(`ic_by_year.csv`).

| year | `v1_reg` | `v2_clf_tb` | `v2_reg_w` | `v2_clf` | `v2_rank` | `ctl_mom121` |
|---|---:|---:|---:|---:|---:|---:|
| 2017 | 0.030 | 0.034 | 0.037 | −0.027 | −0.024 | 0.058 |
| 2018 | 0.081 | 0.074 | 0.083 | **−0.087** | **−0.092** | 0.074 |
| 2019 | 0.073 | 0.063 | 0.071 | −0.042 | −0.048 | 0.106 |
| 2020 | 0.052 | 0.062 | 0.058 | −0.001 | −0.009 | **−0.049** |
| 2021 | 0.039 | 0.031 | 0.037 | 0.017 | 0.006 | 0.086 |
| 2022 | 0.108 | 0.106 | 0.102 | −0.023 | −0.040 | 0.023 |
| 2023 | 0.048 | 0.040 | 0.050 | 0.078 | 0.070 | 0.092 |
| 2024 | 0.043 | 0.047 | 0.043 | −0.031 | −0.038 | **−0.012** |
| 2025 | 0.049 | 0.049 | 0.041 | −0.037 | −0.036 | 0.023 |
| 2026 | 0.039 | 0.027 | 0.037 | 0.134 | 0.117 | 0.024 |
| **ALL (113)** | **0.0571** | **0.0551** | **0.0570** | **−0.0103** | **−0.0171** | **0.0437** |
| **t** | **5.76** | **6.10** | **5.99** | −0.86 | −1.37 | 2.96 |
| **% months +** | 74.3 | 73.5 | 75.2 | 45.1 | 43.4 | 62.8 |

Three of the five objectives beat the feature's IC decisively and consistently.
`v2_clf_tb` has the highest t-statistic in the study. **And none of them beats
the feature on money.** This is v1's finding, reproduced across three
independent loss functions rather than one.

### 3.2 IC decay

| horizon | 5 | 10 | 21 | 42 | 63 |
|---|---:|---:|---:|---:|---:|
| `v1_reg` | 0.0382 | 0.0506 | 0.0571 | 0.0571 | **0.0616** |
| `v2_reg_w` | 0.0382 | 0.0495 | 0.0570 | 0.0569 | **0.0613** |
| `v2_clf_tb` | 0.0363 | 0.0486 | 0.0551 | 0.0523 | **0.0585** |
| `ctl_mom121` | 0.0140 | 0.0309 | 0.0437 | 0.0603 | **0.0696** |
| `v2_clf` | 0.0040 | −0.0024 | −0.0103 | −0.0122 | **−0.0233** |
| `v2_rank` | −0.0003 | −0.0109 | −0.0171 | −0.0203 | **−0.0327** |

None of the working signals decays; all of them rise out to three months. **The
control's IC rises fastest** — 0.0140 at five sessions to 0.0696 at sixty-three,
overtaking every model past 42 sessions. That is the same fact §2.2's buffer
result reports from the other side: 12-1 momentum is the slowest signal in the
set, which is exactly why holding its names longer is free and holding the
model's names longer is not.

### 3.3 Decile spread — and the row that explains the whole study

Mean 21-session forward return by predicted decile (%), plus the two book widths
the study trades (`decile_spread.csv`, 113 dates):

| bucket | `v1_reg` | `v2_reg_w` | `v2_clf_tb` | `ctl_mom121` | `v2_clf` | `v2_rank` |
|---|---:|---:|---:|---:|---:|---:|
| D1 (best) | **2.210** | 2.098 | 2.028 | 2.116 | 1.608 | 1.743 |
| D10 (worst) | 0.547 | **0.473** | 0.543 | 0.713 | 1.064 | 1.051 |
| **D1 − D10** | **1.663** | 1.625 | 1.485 | 1.403 | 0.544 | 0.692 |
| **top 20 — the book** | 2.594 | 2.019 | 2.002 | **2.573** | 1.748 | 1.447 |
| **top 8 — the narrow book** | 3.036 | 2.662 | 2.203 | **2.791** | 1.729 | 1.499 |

**The three tail-focused objectives all produce a *worse* top-20 bucket than the
whole-cross-section loss they were built to replace** — 2.019 and 2.002 against
`v1_reg`'s 2.594 — while `v1_reg` and the control remain a dead heat at the top
(2.594 vs 2.573) exactly as v1 found. Training the loss on the top of the book
made the top of the book worse. That is the cleanest falsification in the report,
and it is measured on the same 113 dates, the same universe, and the same seeds.

Note `v2_clf` and `v2_rank`'s D10 buckets: **1.064 and 1.051**, higher than
*every* other model's D9 *and* D10 (`v1_reg` 0.830 / 0.547, `v2_clf_tb` 0.722 /
0.543, `v2_reg_w` 0.868 / 0.473, `ctl_mom121` 0.968 / 0.713). The names those two
objectives ranked worst outperformed the names everyone else ranked worst by two
to three times. That is what a pure volatility sort looks like from the bottom —
the least likely names to finish in the top decile are the calmest names, and the
calmest names do not crash.

### 3.4 Permutation importance

Each feature shuffled within its own date on `v1_reg`, the best learned objective
(`feature_importance.csv`). Against a blind-window mean IC of 0.0571:

| feature | mean IC lost | ≈ % of the 0.0571 IC |
|---|---:|---:|
| `vol_63` (rank) | **0.01252** | **22%** |
| `rmom_252` (z) | 0.01048 | 18% |
| `rmom_252` (rank) | 0.00725 | 13% |
| `rmom_63` (z) | 0.00514 | 9% |
| `ema20_rel` (rank) | 0.00473 | 8% |
| … | | |
| `mom_12_1` (z) | **−0.00499** | shuffling *helps* |
| `ret_252` (z) | −0.00389 | shuffling *helps* |
| `dist_252h` (rank) | −0.00273 | shuffling *helps* |

**Trailing volatility is again the single most important input**, and **ten of
the thirty-eight inputs have negative importance** — scrambling them improves the
model. Those ten include **both** views of 12-1 momentum and **both** views of
the 252-day return. The booster's edge over plain
momentum is a volatility-and-risk-adjusted-momentum edge, not a momentum edge —
and §2 has already shown that on a top-20 book, over this decade, that trade
loses to the raw one.

---

## 4. The low-volatility pool: the only row that beats the bar, and what it actually is

Both the models and the control were re-run restricted to the calm half of each
date's eligible cross-section. The screen itself is mechanical and causal —
`vol_63 ≤ the within-date median of that date's eligible names`, recomputed from
scratch every decision date, median pool **241 names**, the same construction
`wf_csmom_variants.py::mom_lowvol_weights` uses. The screen carries the identical
leakage guarantee as every feature in the study.

Every screened book, all 36 of them, at both widths (`comparison.csv`):

| book | CAGR | **Sharpe** | MaxDD | Calmar | vol | α vs N500 | β | turn/yr | cost drag |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`lowvol_v2_rank_n8`** | **33.44%** | **1.446** | −41.4% | 0.807 | 22.0% | 18.41% | 0.958 | 9.1× | 25.9% |
| `lowvol_v2_rank_n8_buf16` | 33.23% | 1.456 | −40.2% | 0.826 | 21.7% | 18.04% | 0.969 | 7.7× | 22.6% |
| **`lowvol_v2_reg_w_n8_buf16`** | 32.92% | **1.633** | **−33.3%** | **0.987** | 18.8% | 18.74% | 0.859 | 9.7× | 27.2% |
| `lowvol_v2_reg_w_n8_buf24` | 31.88% | 1.583 | **−31.9%** | **1.000** | 18.9% | 17.87% | 0.866 | 9.2× | 25.9% |
| `lowvol_v2_clf_n8` | 30.47% | 1.336 | −45.7% | 0.666 | 22.1% | 15.83% | 0.980 | 9.8× | 27.9% |
| **`lowvol_ctl_mom121_n8`** | **29.90%** | **1.388** | **−35.8%** | 0.835 | 20.7% | 15.73% | 0.935 | **7.0×** | **20.9%** |
| `lowvol_v1_reg_n8_buf16` | 29.68% | 1.490 | −36.2% | 0.820 | 19.0% | 16.29% | 0.857 | 9.6× | 27.0% |
| `lowvol_v2_reg_w_n8` | 29.23% | 1.476 | −34.0% | 0.860 | 18.9% | 15.98% | 0.853 | 10.7× | 29.3% |
| `lowvol_v1_reg_n8` | 28.98% | 1.461 | −36.2% | 0.801 | 19.0% | 15.84% | 0.850 | 10.4× | 28.6% |
| `lowvol_ctl_mom121_n8_buf16` | 28.98% | 1.352 | −45.0% | 0.643 | 20.8% | 14.60% | 0.965 | 5.1× | 16.3% |
| `lowvol_v1_reg_n8_buf24` | 28.69% | 1.456 | −35.4% | 0.810 | 18.8% | 15.52% | 0.855 | 8.8× | 25.3% |
| `lowvol_ctl_mom121_n8_buf24` | 28.71% | 1.352 | −39.9% | 0.720 | 20.6% | 14.30% | 0.968 | **4.3×** | **14.1%** |
| `lowvol_v2_clf_n8_buf16` | 29.58% | 1.301 | −43.1% | 0.686 | 22.2% | 14.83% | 1.003 | 8.9× | 25.8% |
| `lowvol_v2_clf_n8_buf24` | 29.28% | 1.279 | −42.9% | 0.683 | 22.4% | 14.47% | 1.016 | 8.2× | 24.1% |
| `lowvol_v2_rank_n8_buf24` | 27.81% | 1.259 | −40.2% | 0.691 | 21.7% | 13.90% | 0.963 | 7.0× | 21.1% |
| `lowvol_v2_rank_n20_buf40` | 27.70% | 1.440 | −37.5% | 0.738 | 18.5% | 13.61% | 0.930 | 6.5× | 22.1% |
| `lowvol_v2_rank_n20_buf60` | 26.48% | 1.381 | −40.4% | 0.655 | 18.6% | 12.48% | 0.943 | 5.7× | 20.0% |
| `lowvol_v2_rank_n20` | 25.73% | 1.341 | −41.2% | 0.625 | 18.7% | 11.86% | 0.946 | 8.2× | 26.7% |
| `lowvol_ctl_mom121_n20_buf60` | 25.32% | 1.394 | −37.8% | 0.670 | 17.6% | 11.71% | 0.918 | **3.2×** | **12.6%** |
| `lowvol_v2_clf_n20_buf40` | 23.90% | 1.255 | −40.7% | 0.587 | 18.8% | 10.27% | 0.954 | 7.4× | 24.9% |
| `lowvol_ctl_mom121_n20_buf40` | 23.70% | 1.308 | −37.4% | 0.635 | 17.8% | 10.43% | 0.917 | 3.8× | 14.7% |
| `lowvol_v1_reg_n20_buf60` | 22.89% | 1.366 | −36.8% | 0.623 | 16.3% | 10.43% | 0.851 | 6.8× | 23.0% |
| `lowvol_v2_clf_n20_buf60` | 22.39% | 1.188 | −40.3% | 0.556 | 18.8% | 8.93% | 0.961 | 6.4× | 22.4% |
| `lowvol_v1_reg_n20_buf40` | 22.31% | 1.324 | −38.1% | 0.585 | 16.5% | 9.89% | 0.858 | 8.1× | 26.4% |
| `lowvol_v2_clf_n20` | 22.29% | 1.180 | −47.0% | 0.475 | 18.9% | 8.96% | 0.953 | 9.2× | 29.6% |
| `lowvol_v1_reg_n20` | 21.64% | 1.288 | −39.2% | 0.552 | 16.6% | 9.33% | 0.859 | 9.8× | 30.5% |
| `lowvol_v2_clf_tb_n8` | 21.51% | 1.172 | −38.4% | 0.560 | 18.4% | 9.73% | 0.845 | 10.9× | 30.3% |
| `lowvol_ctl_mom121_n20` | 21.48% | 1.183 | −40.1% | 0.536 | 18.1% | 8.44% | 0.933 | 5.7× | 20.2% |
| `lowvol_v2_reg_w_n20` | 21.13% | 1.261 | −37.2% | 0.568 | 16.6% | 8.90% | 0.858 | 9.7× | 30.3% |
| `lowvol_v2_reg_w_n20_buf40` | 20.51% | 1.241 | −36.1% | 0.567 | 16.4% | 8.45% | 0.852 | 8.1× | 26.7% |
| `lowvol_v2_reg_w_n20_buf60` | 19.91% | 1.209 | −37.7% | 0.529 | 16.4% | 7.89% | 0.856 | 6.8× | 23.3% |
| `lowvol_v2_clf_tb_n8_buf16` | 19.72% | 1.084 | −39.1% | 0.504 | 18.5% | 8.18% | 0.850 | 9.9× | 28.2% |
| `lowvol_v2_clf_tb_n20_buf60` | 19.08% | 1.183 | −39.0% | 0.489 | 16.1% | 7.19% | 0.853 | 7.1× | 24.1% |
| `lowvol_v2_clf_tb_n8_buf24` | 18.75% | 1.050 | −40.5% | 0.464 | 18.2% | 7.37% | 0.845 | 9.1× | 26.6% |
| `lowvol_v2_clf_tb_n20_buf40` | 18.27% | 1.140 | −38.7% | 0.472 | 16.1% | 6.54% | 0.849 | 8.4× | 27.4% |
| `lowvol_v2_clf_tb_n20` | 17.75% | 1.111 | −38.1% | 0.466 | 16.2% | 6.18% | 0.843 | 9.8× | 30.9% |
| — | *the bar: `mom_lowvol`* | *28.89%* | *1.435* | *−35.6%* | *0.811* | *19.3%* | *15.69%* | *0.860* | — | — |

### The bias posture of the champion row, stated before the argument

**`lowvol_v2_rank_n8` is the argmax of CAGR over these 36 books, taken on the
blind window itself, by `run.py::best_of("lowvol")`.** It is not a blind result
and the row is labelled as such everywhere it appears. Specifically, four
choices in it were made after seeing the outcome:

1. **The pool.** Restricting to the calm half was chosen because
   `wf_mom_lowvol` was already the leaderboard's best row. The *rule* is
   mechanical and causal; the *decision to apply it* is informed by prior
   results on the same window.
2. **The width.** `n = 8` comes from `wf_mom_lowvol`'s own walk-forward, which
   chose `top_n = 8` in 8 of its 10 folds and 25 in the other two, and whose
   in-sample hindsight reference also picks 8 — a fact only visible afterwards.
   `run.py` describes 8 and 20 as "both widths the low-vol study used".
3. **The objective.** `v2_rank` was not selected in advance; it is the row that
   happened to top the CAGR sort.
4. **No buffer.** `exit_rank = none` likewise topped the sort.

**`wf_mom_lowvol`'s 28.89% is a genuinely blind number** — its parameters were
re-selected inside each fold. The 33.44% is not. They are not the same kind of
object and the 4.6-point gap between them should not be read as if they were.

### The adjudication: is it a real win?

**On the numbers, it beats the bar on exactly one axis and ties or loses on the
rest.**

| | `lowvol_v2_rank_n8` | `mom_lowvol` (the bar) | verdict |
|---|---:|---:|---|
| CAGR | **33.44%** | 28.89% | +4.56 pt |
| **Sharpe** | 1.4459 | 1.4349 | **+0.011 — a tie** |
| MaxDD | −41.42% | **−35.64%** | **5.8 pt worse** |
| Calmar | 0.807 | **0.811** | **worse** |
| ann. vol | 22.0% | **19.3%** | worse |
| β vs N500 | 0.958 | **0.860** | more market exposure |
| α vs N500 | **18.41%** | 15.69% | +2.7 pt |
| name turnover | 9.1× | — (not on disk) | — |
| engine turnover | 18.14×/yr | — | — |
| cost drag | 25.88% of terminal value | — | — |
| trades | 680 | — | — |

The Sharpe difference is **0.011**. Ten annual folds is ten observations, and
this report's own shared caveats say no Sharpe difference under ~0.15 is
distinguishable from noise at that sample size. **On risk-adjusted terms this is
not a win; it is a higher-beta, higher-turnover book that earned more return for
proportionally more risk.**

**The in-study control settles it.** `lowvol_ctl_mom121_n8` is plain 12-1
momentum, inside the identical pool, at the identical width, through the
identical code path, with no model at all: **29.90% / 1.388 / −35.8% at 7.0×
turnover and 20.9% cost drag.** So the learned book's entire contribution over
the mechanical one is +3.54 points of CAGR and +0.058 Sharpe, bought with 2.1×
more name turnover, 5 points more cost drag, and 5.6 points more drawdown. That
is a much smaller and much less flattering claim than "33.44% beats 28.89%".

**And the objective that produced it is the worst-ranking objective in the
study.** `v2_rank`'s blind IC over the full cross-section is **−0.0171
(t = −1.37)**, negative at every horizon; its full-universe top-20 book returns
**3.50% at a −82.0% drawdown**; its top-8 bucket earns **1.499% per month**
against 12-1's **2.791%** (`decile_spread.csv`). The same scores, restricted to
the calm half, produce the highest-CAGR book in the repo.

That combination is not mysterious and it is not a discovery. §2.1 established
what `v2_rank` does: it sorts on volatility (`vol_63` pick-rank **+0.348**, the
85th percentile). On the full universe that means buying the most explosive names
in the Nifty 500 and eating an 82% drawdown. Inside a pool that has *already*
removed the top half of the volatility distribution, the same behaviour becomes
"buy the most volatile names of the calm half" — which is a bounded, sensible
beta tilt. **The screen is not being complemented by the model; it is
containing the model.** The pool did the work of preventing the failure, and what
is left is a volatility-barbell inside a de-risked universe, which over a decade
containing 2020 and 2021 paid well.

**Two facts cut the other way and are reported at the same weight.** First,
concentration: `fold_concentration.csv` gives the champion a geometric mean of
**31.74%** across ten years, **26.54%** excluding its best year and **23.02%**
excluding its two best, against the bar's **27.44 / 21.79 / 18.95**. It is *less*
dependent on its best years than the bar is, and it is positive in 9 of 10.
Second, its 2018 return is **−1.96%** against the bar's −8.39%. So this is not a
book that only exists because of one explosive fold.

**The better row is the one the CAGR sort did not pick.**
`lowvol_v2_reg_w_n8_buf16` returns **32.92% / 1.633 / −33.3% / Calmar 0.987**,
positive in **10 of 10 years** with a worst year of **+0.27%**, geometric mean
31.25 / ex-best 27.15 / ex-two-best 24.10. It beats the champion on Sharpe by
0.187, on drawdown by 8.1 points and on Calmar by 0.180, and it beats the bar on
every axis at once. It also comes from an objective with a **positive, strongly
significant IC (+0.0570, t = 5.99)** and a **negative** volatility tilt (−0.033),
so its win is not a variance trade. **If any row in this study is worth a
prospective test, it is that one — and it is exactly as hindsight-picked as the
champion, so it is a hypothesis, not a result.** The study's own selection rule
(maximise CAGR) chose the worse book, which is a small object lesson about
selection rules.

### What this does not license

Neither `lowvol_v2_rank_n8` nor `lowvol_v2_reg_w_n8_buf16` may be quoted as
beating `mom_lowvol` blind. Both are cells of a 36-cell grid scored on the
window they are being judged over, inside a pool chosen because it already won,
at a width chosen because a prior walk-forward converged on it. The blind claim
this study supports is narrower and less exciting: **inside a mechanically
screened calm-half pool, learned scores and plain 12-1 momentum produce books in
the same neighbourhood (33.44 / 29.90 at n = 8), and the learned ones pay
substantially more in turnover to get there.**

---

## 5. Per-year, and where the control's win comes from

Calendar-year net returns (%), the rows the report leans on
(`yearly_returns_compare.csv`):

| year | `ctl_mom121_buf60` | `ctl_mom121_bufwf` | `v1_reg` | `v2_clf_tb` | `v2_rank` | `lowvol_v2_rank_n8` | `lowvol_ctl_mom121_n8` | `mom_lowvol` | NIFTY500 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2017 | 61.07 | 64.38 | 33.44 | 34.13 | 25.07 | 41.20 | 55.44 | 44.39 | 35.53 |
| 2018 | −25.35 | −24.80 | −14.76 | **−13.19** | −36.44 | **−1.96** | 3.52 | −8.39 | −3.38 |
| 2019 | 19.46 | 12.04 | 3.99 | 13.03 | −46.35 | 29.50 | 9.78 | 7.58 | 7.66 |
| 2020 | 44.21 | 44.45 | 54.31 | 29.12 | 20.60 | **89.32** | 38.25 | 35.96 | 16.67 |
| 2021 | 93.48 | 85.16 | 50.63 | 45.98 | 56.57 | 58.61 | 91.14 | **91.75** | 30.19 |
| 2022 | −2.78 | 2.72 | 13.54 | 6.81 | −8.96 | 13.84 | 17.56 | 16.57 | 3.02 |
| 2023 | 58.67 | 60.35 | 61.82 | 39.51 | 65.68 | 50.44 | 49.73 | 47.00 | 25.76 |
| 2024 | 43.86 | 31.18 | 30.97 | 21.94 | 20.11 | 33.97 | 47.80 | 41.48 | 15.16 |
| 2025 | 4.38 | 5.40 | −7.69 | 1.07 | −19.49 | 25.98 | 3.67 | 15.54 | 6.69 |
| 2026 YTD | 6.67 | 2.70 | 4.23 | −0.25 | 18.28 | 1.21 | −3.26 | 8.74 | −4.01 |

Concentration of each headline row (`fold_concentration.csv`), geometric mean of
calendar-year returns:

| book | all ten | ex best year | ex two best | best | worst | years + |
|---|---:|---:|---:|---:|---:|---:|
| `ctl_mom121_buf60` | **25.77%** | 19.89% | 15.55% | 93.48 | −25.35 | 8 |
| `ctl_mom121_bufwf` | 24.10% | 18.70% | 13.97% | 85.16 | −24.80 | 9 |
| `ctl_mom121` (no buffer) | 23.53% | 16.25% | 11.65% | 113.50 | −22.32 | 8 |
| `v1_reg` | 20.33% | 16.44% | 12.41% | 61.82 | −14.76 | 8 |
| `v2_clf_tb` | 16.34% | 13.45% | 10.55% | 45.98 | −13.19 | 8 |
| `v2_rank` | 3.34% | −1.94% | **−7.51%** | 65.68 | −46.35 | 6 |
| `lowvol_v2_rank_n8` | **31.74%** | 26.54% | 23.02% | 89.32 | −1.96 | 9 |
| `lowvol_v2_reg_w_n8_buf16` | 31.25% | 27.15% | **24.10%** | 74.62 | **+0.27** | **10** |
| `lowvol_ctl_mom121_n8` | 28.40% | 22.85% | 19.29% | 91.14 | −3.26 | 9 |
| *`mom_lowvol` (the bar)* | *27.44%* | *21.79%* | *18.95%* | *91.75* | *−8.39* | *9* |
| *NIFTY500* | *12.59%* | *10.29%* | *8.03%* | *35.53* | *−4.01* | *8* |

The buffered control's advantage over the models is not built on one year: it
survives removing its two best years better than every learned row (15.55%
against `v1_reg`'s 12.41% and `v2_clf_tb`'s 10.55%). And `v2_rank`'s
ex-two-best geometric mean is **−7.51%** — remove 2023 (+65.68) and 2021
(+56.57) and it compounds negatively, which is the arithmetic behind the −83%
drawdown.

---

# STUDY B — `dmn_stock`: the Deep Momentum Network as a position sizer

> **This study also exists as a standalone file:**
> [`DMN_STOCK_REPORT.md`](DMN_STOCK_REPORT.md), which is what
> `backtest/studies/dmn_stock/README.md` points at. The two are identical in substance;
> edit both or neither.

_Code: `backtest/studies/dmn_stock/`. Run contract: `backtest/outputs/wf_dmn_stock/`.
Working artefacts: `backtest/studies/dmn_stock/outputs/`. (`dmn_stock/README.md` points
at `results/reports/DMN_STOCK_REPORT.md`, which does not exist; this section is that
report.)_

## B.1 What was built, and why it is a different question

Four studies in this repo have now asked a model to **choose** something — which
sleeve to hold (`ML_ALLOCATOR_REPORT.md`), which stock to buy
(`ML_RANKER_REPORT.md`, and Study A above) — and all four came back with some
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

## B.2 Results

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

## B.3 The verdict on Study B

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

## Reproduce

```bash
cd backtest/studies/ml_ranker_v2
python3 tests.py     # 13 pins: buffer semantics, label construction,
                     # LambdaRank groups, low-vol pool, causality  (~2 min)
python3 run.py       # the study: 5 objectives x 3 seeds x 10 folds,
                     # 60 books + the walk-forward buffer + stress   (626 s)
python3 run.py --quick             # two folds, one seed; wiring check only
python3 run.py --no-importance     # skip permutation importance (the slow one)

cd ../dmn_stock
python3 tests.py     # 11 pins: channel causality, pool causality, CPD bounds,
                     # fold purge, softmax book, Sharpe loss, provenance
python3 run.py       # the study: 10 folds x 3 seeds LSTM, CPU              (616 s)
python3 run.py --quick             # two folds, one seed
python3 run.py --channels no_cpd   # the changepoint ablation (NOT run for this report)
```

Both `run.py` scripts write their working artefacts to `outputs/` and mirror the
standard run contract into `backtest/outputs/wf_*`.

## Artefacts

| Path | Contents |
|---|---|
| `backtest/studies/ml_ranker_v2/outputs/comparison.csv` | **every** one of the 60 books plus stress rows and 6 benchmarks — the source of every Study A number |
| `backtest/studies/ml_ranker_v2/outputs/ic_by_year.csv` / `ic_by_date.csv` | §3.1, all six score sources |
| `backtest/studies/ml_ranker_v2/outputs/ic_decay.csv` | §3.2, five horizons × six sources |
| `backtest/studies/ml_ranker_v2/outputs/decile_spread.csv` | §3.3, both book widths |
| `backtest/studies/ml_ranker_v2/outputs/feature_importance.csv` | §3.4, all 38 inputs |
| `backtest/studies/ml_ranker_v2/outputs/pick_profile.csv` | §2.1, mean and dispersion of what each book bought |
| `backtest/studies/ml_ranker_v2/outputs/buffer_schedule.csv` | §2.2, the blind per-year exit-rank choices |
| `backtest/studies/ml_ranker_v2/outputs/seed_stability.csv` | §2.4 |
| `backtest/studies/ml_ranker_v2/outputs/fold_concentration.csv` | §5, geometric means ex-best-years for all 72 series |
| `backtest/studies/ml_ranker_v2/outputs/yearly_returns_compare.csv` | §5 |
| `backtest/studies/ml_ranker_v2/outputs/folds.csv` / `config.json` / `holdings.csv` / `all_curves.csv` / `run.log` | fold table, full config, the champion's every pick, 72 daily NAV series, console transcript |
| `backtest/studies/ml_ranker_v2/outputs/ctl_mom121_buf60/` | full-universe champion: contract files + `trades_detail.csv`, `open_positions.csv` |
| `backtest/studies/ml_ranker_v2/outputs/lowvol_v2_rank_n8/` | low-vol champion, same |
| `backtest/outputs/wf_ml_ranker_v2/` | run contract, full-universe champion — 27.1197% / 1.1157 / −42.119%, 304 trades |
| `backtest/outputs/wf_ml_ranker_v2_lowvol/` | run contract, low-vol champion — 33.4445% / 1.4459 / −41.4213%, 680 trades |
| `backtest/studies/dmn_stock/outputs/comparison.csv` | all 9 books × 2 cost regimes + 5 benchmarks |
| `backtest/studies/dmn_stock/outputs/sizing_ic.csv` | §B.2 Finding 2 |
| `backtest/studies/dmn_stock/outputs/concentration_by_year.csv` + `concentration_<book>.csv` | §B.2 Finding 3, per-date and per-year |
| `backtest/studies/dmn_stock/outputs/weight_vs_momentum.csv` | §B.2 Finding 4, per-date Spearman |
| `backtest/studies/dmn_stock/outputs/folds.csv` / `training_history.csv` | best epoch and validation Sharpe by fold and seed |
| `backtest/studies/dmn_stock/outputs/config.json` | channels, model, loss, walk-forward, costs, **the harness check** |
| `backtest/outputs/wf_dmn_stock/` | run contract — 19.9683% / 1.1778 / −35.9973%, 1,517 trades |

## Shared caveats

- **Every caveat from the main leaderboard still applies**, in particular that
  each fold's backtest starts flat — roughly one extra full-book round trip per
  year charged against every curve here — and that **ten annual folds is ten
  observations**. No Sharpe difference under ~0.15 in this report is
  distinguishable from noise at that sample size. That explicitly includes the
  low-vol champion's 0.011 Sharpe edge over the bar and the DMN's 0.088 edge over
  `ctrl_ew_top30`.
- **The champion rows in Study A are grid argmaxes taken on the blind window.**
  `ctl_mom121_buf60`'s exit rank was picked from {none, 30, 40, 60} after seeing
  the result; the blind version is `ctl_mom121_bufwf` at **25.35% / 1.073**.
  `lowvol_v2_rank_n8` is the argmax of CAGR over 36 screened books, inside a pool
  and at a width both informed by a prior study's outcome. §4 states this in
  full. The un-selected `ctl_mom121` at **24.75% / 1.053** is the only Study A
  row with no parameter chosen at all.
- **The 12-1 control is itself hindsight-selected**, inherited from v1: it was
  the highest-IC input measured on the blind window. v1's §3.1 argues the
  handicap is small because 12-1 momentum is the canonical pre-specified
  Jegadeesh–Titman definition, and that argument carries over unchanged.
- **Overlapping training labels, both studies.** Study A trains on weekly
  cross-sections with 21-session labels (four-fold overlap); Study B samples every
  second session with a 21-session horizon (roughly ten-fold overlap). This
  inflates the effective sample size relative to the 327,510 and 1,232 raw counts
  and makes every t-statistic in this report optimistic as a significance test. It
  cannot leak information forward.
- **Delisting is marked, not realised.** Labels and backtests both carry a dead
  name's last price forward, per `backtest/README.md` §9. Applied identically to
  every row, so the comparisons are fair, but the absolute returns of every book
  here — controls, models and benchmarks alike — are flattered by it.
- **One market, one decade.** 2017–2026 in India contained 2020 and 2021. §5's
  ex-two-best-years column is the honest test of how much of each row survives
  removing them, and it is reported for every headline book.
- **Study A's `v2_clf` and `v2_rank` results are objective failures, not
  implementation failures, as far as the tests can establish.**
  `tests.py::test_lambdarank_groups` pins the query-group array and
  `_group_sizes` raises rather than proceeding if the sample table is not blocked
  by date — a silently mis-aligned group array trains a ranker on nonsense that
  still produces a plausible curve. `test_rank_grades`, `test_top_decile_label`
  and `test_top_vs_bottom_label` pin the three new labels. No test can prove the
  objective was *specified* correctly, only that it was implemented as specified.
- **Study B's early-stopping hypothesis (§B.2 Finding 3) is a reading of two
  artefacts, not a measurement.** The alignment between epoch-0 folds and
  near-uniform weights is exact on disk; the causal claim that noisy validation
  Sharpes caused the collapse is not separately tested, and the ablation that
  would test it (`--channels no_cpd`, or a patience/validation-length sweep) was
  not run.
- **Study B's harness check passes on drawdown to 0.08 pp and on CAGR to 0.95 pp**,
  the latter because the published `mom_lowvol` row walks `top_n` and this
  rebuild does not. Every Study B comparison is internally consistent; the
  cross-study comparison to the published 28.89% carries that 0.95-point caveat.
- **No number in this report was recomputed by hand.** Every figure is read from
  a CSV or JSON under `backtest/studies/ml_ranker_v2/outputs/`,
  `backtest/studies/dmn_stock/outputs/` or `backtest/outputs/wf_*/`, and the run
  directory is named wherever a row appears. Where a quantity was not measured —
  `mom_lowvol`'s own turnover, a correlation matrix between the champion and the
  bar, Study B's changepoint ablation — it is omitted rather than estimated.


---

## Verification record

_Added 2026-08-01, before these numbers were admitted to
[`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md). Two rows here
would move the top of that table, so neither was tabled on the strength of its own
`summary.json`._

| Check | Result |
|---|---|
| Causality / leakage pins (`ml_ranker_v2/tests.py`) | **94 passed, 0 failed** (40 inherited from v1). Includes *"walk-forward predictions are causal"* for all four learned objectives, *"the screen is computed within date"*, and *"the screen does not move when later data is removed"*. |
| Fold purge | `outputs/folds.csv`: `last_train_label_end` precedes every `test_start` in all ten folds — e.g. fold 2017 trains on labels ending 2016-12-26 and tests from 2017-01-31. |
| Costs | Groww itemised + 5 bps, and a 25 bps flat stress on every book. |
| **Cost-fragility of the 33.44% row** | `lowvol_v2_rank_n8` pays **25.88%** of terminal value in costs at **9.1×** name turnover. Under the 25 bps stress it still returns **31.57% / 1.380**, so the row is *not* a cost artefact. |
| Cost-fragility of the 27.12% row | `ctl_mom121_buf60` pays 8.85% at 1.6× turnover — the cheapest book in the study. Stress: 27.01% / 1.112, essentially unmoved. |

### What the verification changed about the write-up

Nothing in the numbers, and one thing in the framing. The protocol is clean, so
**33.44% is a real net-of-cost figure**. But the audit sharpens *why* §4's caveat
matters: the row is the argmax over 36 books scored on the blind window, produced
by the objective with the study's **most negative IC** (−0.017), and the purely
mechanical control in the same pool — `lowvol_ctl_mom121_n8`, plain 12-1 momentum,
no model — returns **29.90% / 1.388 / −35.8% at 7.0× turnover**.

So the learned ranker's marginal contribution over a no-model control in the same
pool is **+3.5 points of CAGR, −0.06 Sharpe, 5.6 points of extra drawdown and 30%
more turnover.** That is a concentration-and-selection profile, not a signal
profile, and it is how the master table labels it.
