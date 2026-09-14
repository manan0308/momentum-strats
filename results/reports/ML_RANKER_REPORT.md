# Stock-level ML: cross-sectional learning-to-rank on the PIT Nifty 500

**Does a gradient-boosted ranker trained on ~328,000 stock-dates beat the
momentum features it was built from?**

**On signal, decisively yes. On money, no.**

The model's information coefficient is **0.057 (t = 5.76)**, positive in all ten
blind years and in 74% of individual months. The best single feature it was
given — plain 12-1 momentum — manages **0.044 (t = 2.96)**, positive in eight
years out of ten. That is a real, stable, statistically strong edge, and it is
the thing the preceding meta-allocator study conspicuously failed to find.

Then the portfolio erases it. Over the identical blind window the learned
ranker earned **21.37% CAGR at Sharpe 1.033**, and a top-20 book built by
sorting on 12-1 momentum alone — same universe, same weights, same costs, same
execution — earned **24.75% at Sharpe 1.053**. The model turns over **9.85×
per year** against the feature's **3.92×**, and hands back 4.8 points of gross
CAGR to friction where the feature hands back 2.2.

Against the walk-forward leaderboard the answer is more favourable: the ranker
beats **Keep-Winners Rotation** (18.48% / 0.969) on both CAGR and Sharpe, and
beats every other family on Sharpe. But it does not beat the simplest thing in
its own feature set, and that is the bar this study set for itself.

Implementation, tests and artefacts: `backtest/studies/ml_ranker/`.
Run contract: `backtest/outputs/wf_ml_ranker/`.
Generated 2026-07-29.

---

## 1. Why the stock level

`results/reports/ML_ALLOCATOR_REPORT.md` asked whether a Momentum Transformer could
allocate between our nine strategy sleeves. It could not, and the diagnosis was
structural rather than architectural: six of the nine sleeves were **0.84
correlated**, so choosing among them was close to a no-op, and there were only
**343 weekly decisions** to learn from. The model collapsed to equal weight and
stopped responding to its inputs — permutation importance showed that
destroying any single feature cost at most 1.5% of its Sharpe.

This study moves the learning down one level, to the place where a cross-section
actually exists:

| | allocator | this study |
|---|---:|---:|
| what is ranked | 9 sleeves | ~460 stocks |
| training samples | 343 decisions | **327,510 stock-dates** |
| samples in the first fold | 91 | **58,386** |
| mean pairwise correlation of the things being ranked | 0.84 | — (a cross-section, not a blend) |
| max single-feature permutation effect | 1.5% of baseline | **24.5% of baseline** |

That last row is the clearest sign the move worked. This model depends on its
inputs. The allocator did not.

---

## 2. What was built

A cross-sectional learning-to-rank pipeline — the quant-industry workhorse, not
a deep net. The allocator study already established that the data at hand will
not feed one.

**Panel.** Point-in-time Nifty 500 prices from
`data/pit/pit_nifty500_package/prices/dhan`, tail-spliced with
`data/equities_csv` after 2026-04-24. 1,023 symbols, 3,108 sessions. This is
the same loader `wf_ram15.py` uses, and it keeps the companies that went to
zero — `data/equities_csv` alone is missing 125 of the 500 members alive in
January 2014, and every one of them is a delisting.

**Universe.** PIT membership AND ≥ ₹1 cr median turnover over a trailing 63
sessions. Median 463 eligible names per day. Identical to every row on the
walk-forward leaderboard.

**Features.** Nineteen trailing-only quantities per stock per date: returns
over 21/63/126/252 sessions, 12-1 momentum, a 5-day reversal, 21- and 63-day
volatility, risk-adjusted momentum at three horizons, distance from the 252-day
high, price relative to the EMA20/50/200, a turnover z-score against the name's
own trailing year, and volatility-normalised MACD at (8,24), (16,48), (32,96).

Each is then converted into **two within-date views** — a cross-sectional
z-score clipped at ±3, and a cross-sectional rank centred on zero — for **38
model inputs**. No statistic is ever computed across time, which is what makes
temporal leakage structurally impossible rather than merely unlikely.

*Deviation from the brief:* it asked for a "21d reversal" alongside `ret_21`.
A negated `ret_21` is perfectly collinear with `ret_21` and would have added a
column of zero information, so the reversal term is the 5-day return instead,
and 12-1 momentum was added as the canonical academic momentum definition.

**Label.** The next-21-session return, converted to a cross-sectional rank.
Ranking the target rather than regressing raw returns stops a handful of +300%
names from owning the loss function; the portfolio only ever acts on the
ordering, so the ordering is what is trained. The forward price uses the same
unlimited forward-fill the engine uses to mark a book, so a name that stops
printing is treated identically in the label and in the backtest.

**Model.** `HistGradientBoostingRegressor` (300 iterations, learning rate 0.05,
31 leaves, minimum 200 samples per leaf, L2 = 1.0), averaged over three seeds.
A ridge reference on identical folds and features is fitted alongside, because
if the booster cannot beat a penalised linear model its extra capacity is not
earning anything.

**Walk-forward.** Expanding window, one retrain each January. Fold 2017 trains
on 152 weekly cross-sections (58,386 rows) through 2016-12-31; fold 2026 trains
on 622 (280,216 rows). Ten folds, 113 blind monthly decisions, 2017-01-02 →
2026-07-24.

Training uses **weekly** cross-sections while trading is monthly. That is four
times the training data at the cost of overlapping labels, which inflates the
effective autocorrelation of the training sample but cannot leak anything
forward.

**Purging — the detail that decides whether this is honest.** A sample dated
2016-12-09 carries a label built from returns running into January 2017.
Training on it and then testing on January 2017 hands the model part of its own
answer. Folds are therefore cut on the **label's end date**, not the sample's
date, silently discarding the last 21 sessions of every training window.

**Portfolio.** Top 20 by predicted score among eligible names, equal weight,
monthly, through `run_portfolio_backtest` with Groww itemised delivery charges
plus 5 bps slippage on ₹10 lakh capital. Decided at a close, executed at the
next close.

---

## 3. The result

Identical blind window for every row: **2017-01-02 → 2026-07-24**. Benchmarks
are interleaved with models deliberately — the benchmark is the bar, not a
footnote.

| strategy | CAGR | gross CAGR | **Sharpe** | Sortino | MaxDD | Calmar | vol | α vs N500 | β | turnover/yr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **12-1 momentum, same pipeline** (control) | **24.75%** | 26.99% | **1.053** | 1.432 | -47.0% | **0.527** | 24.2% | **9.55%** | 1.14 | **3.9×** |
| **HGB ranker** (3-seed ensemble) | **21.37%** | 26.20% | **1.033** | 1.437 | -45.6% | 0.469 | 21.3% | 7.74% | 1.02 | **9.9×** |
| *Naive momentum* (`wf_momentum_pit`) | *21.10%* | — | *0.917* | *1.256* | *-51.6%* | *0.409* | *24.5%* | *7.87%* | *1.05* | — |
| *RAM-15* (`wf_ram15`) | *19.05%* | — | *0.929* | *1.264* | *-38.4%* | *0.496* | *21.6%* | *7.04%* | *0.94* | — |
| 126-day return, same pipeline (control) | 18.62% | 21.37% | 0.823 | 1.099 | -52.1% | 0.358 | 24.9% | 4.78% | 1.13 | 5.3× |
| *Keep-Winners Rotation* (`wf_rotate3`) | *18.48%* | — | *0.969* | *1.341* | *-37.6%* | *0.492* | *19.9%* | *6.89%* | *0.89* | — |
| *NIFTY_MIDCAP150 buy & hold* | *17.70%* | — | *1.026* | *1.367* | *-44.2%* | *0.400* | *17.7%* | *4.13%* | *1.01* | — |
| Ridge reference (3-seed ensemble) | 15.94% | 19.28% | **1.089** | 1.491 | **-31.4%** | 0.508 | 14.8% | 5.40% | 0.77 | 6.8× |
| HGB ranker, quarterly rebalance | 15.24% | 16.94% | 0.804 | 1.116 | -52.6% | 0.290 | 20.6% | 3.04% | 0.97 | 3.7× |
| *NIFTY500 buy & hold* | *13.21%* | — | *0.858* | *1.161* | *-38.3%* | *0.345* | *16.3%* | *0.00%* | *1.00* | — |

Reading it straight:

- **The ranker beats the rotation champion.** 21.37% vs 18.48%, Sharpe 1.033 vs
  0.969. It also beats naive momentum and RAM-15 on Sharpe, and every row on
  the leaderboard except the control.
- **The ranker loses to plain 12-1 momentum.** By 3.4 points of CAGR and 0.02
  of Sharpe, and by a wider margin on Calmar (0.469 vs 0.527) and alpha (7.74%
  vs 9.55%).
- **It does win on risk.** Lower drawdown (-45.6% vs -47.0%), lower volatility
  (21.3% vs 24.2%) and lower beta (1.02 vs 1.14) than the control. Its Sortino
  is marginally higher (1.437 vs 1.432) despite the lower return.
- **The ridge reference has the best Sharpe in the study (1.089)** at barely
  half the market exposure (β 0.77, vol 14.8%, drawdown -31.4%) — but the worst
  return of any model row. It is a different, more defensive animal, and §6
  shows why.

### 3.1 The choice of control was deliberately stacked against the model

`ret_126` is the control the brief specified, and against that control the model
wins comfortably: **21.37% / 1.033 against 18.62% / 0.823**, an 0.21 improvement
in Sharpe. Reporting only that row would have been the flattering thing to do.

Instead the ablation was re-run against **the strongest of the nineteen inputs
measured on the blind window itself** — 12-1 momentum, standalone IC 0.044.
That is a feature chosen with hindsight the model never had, which makes it an
unfairly strong bar. It is also, inconveniently, the canonical
Jegadeesh–Titman momentum definition that any practitioner would have
pre-specified in 2017 without needing hindsight at all. So the handicap is
smaller than it looks, and the defeat counts.

### 3.2 Cost sensitivity

Re-scored at a flat **25 bps per side** with no separate slippage:

| strategy | Sharpe @ Groww+5bps | Sharpe @ 25bps | Δ | cost drag on terminal value |
|---|---:|---:|---:|---:|
| 12-1 momentum control | 1.053 | 1.037 | **-0.016** | 15.6% → 18.5% |
| HGB ranker | 1.033 | 0.984 | **-0.049** | **31.1% → 37.5%** |
| Ridge reference | 1.089 | 1.050 | -0.039 | 23.8% → 27.8% |
| 126-day return control | 0.823 | 0.805 | -0.018 | 19.7% → 23.0% |

The ranker is three times more cost-sensitive than the control it loses to.
Nothing here is fatal — this is not the allocator's -0.27 Sharpe collapse — but
it moves in the wrong direction: at 25 bps the gap to the control widens from
0.02 to 0.05 Sharpe and from 3.4 to 4.2 points of CAGR.

---

## 4. Does the model have signal? Yes, and it is not close

This is where the study earns its keep, and where it diverges sharply from the
allocator.

### 4.1 Information coefficient by year

Spearman correlation between the predicted ordering on each monthly decision
date and the ordering the next 21 sessions delivered.

| year | HGB mean IC | HGB t | 12-1 momentum mean IC | 12-1 t |
|---|---:|---:|---:|---:|
| 2017 | 0.030 | 1.07 | 0.058 | 1.75 |
| 2018 | 0.081 | 3.91 | 0.074 | 1.87 |
| 2019 | 0.073 | 6.30 | 0.106 | 2.08 |
| 2020 | 0.052 | 1.08 | **-0.049** | -0.61 |
| 2021 | 0.039 | 1.11 | 0.086 | 2.26 |
| 2022 | 0.108 | 3.70 | 0.023 | 0.60 |
| 2023 | 0.048 | 1.25 | 0.092 | 2.63 |
| 2024 | 0.043 | 1.41 | **-0.012** | -0.32 |
| 2025 | 0.049 | 1.96 | 0.023 | 0.69 |
| 2026 | 0.039 | 1.01 | 0.024 | 0.42 |
| **ALL** | **0.0571** | **5.76** | **0.0437** | **2.96** |

**The model's IC is positive in every one of the ten blind years.** The feature's
is negative in two of them, including 2020. Across 113 decisions the model is
positive in 74.3% of months against the feature's 62.8%. On the question "does
the learning produce a better ordering of the cross-section", the answer is an
unambiguous yes, and it is more stable year to year than the thing it was
learning from.

The ridge reference reaches almost the same mean IC (0.0563) with far more noise
— t = 3.48 against the booster's 5.76, and a month-to-month standard deviation
of 0.172 against 0.105. The booster's advantage over the linear model is in
**consistency**, not in average signal.

### 4.2 IC decay — the signal is slow, not fast

| forward horizon | 5 sessions | 10 | 21 | 42 | 63 |
|---|---:|---:|---:|---:|---:|
| mean IC | 0.0382 | 0.0506 | **0.0571** | 0.0571 | **0.0616** |
| t-statistic | 4.09 | 5.64 | 5.76 | 5.64 | 6.33 |

The IC does not decay. It *rises* out to three months. The model is not finding
fast alpha; it is finding a slow, persistent characteristic tilt — which sits
badly next to a book that replaces itself ten times a year, and motivates §6.2.

### 4.3 Decile spread

Mean 21-session forward return by predicted decile (%), and for the slice the
portfolio actually trades:

| bucket | HGB | 12-1 momentum | 126-day return | Ridge |
|---|---:|---:|---:|---:|
| D1 (best) | **2.210** | 2.116 | 2.014 | 1.300 |
| D5 | 1.558 | 1.142 | 1.147 | 1.649 |
| D10 (worst) | **0.547** | 0.713 | 1.160 | 0.811 |
| **D1 − D10 spread** | **1.663** | 1.403 | 0.854 | 0.489 |
| **top 20 — the book** | **2.594** | 2.573 | 2.203 | 1.607 |

The model has the widest decile spread and the best top decile. Its actual
top-20 book earns 2.594% per month gross against the control's 2.573% — a dead
heat at the very top, on a ranking that is clearly better everywhere else.

That single row is the whole story of this report: **the model ranks the
cross-section better, and does not rank the top twenty names better.** A top-20
book lives in the extreme 4% of a 460-name cross-section, and a squared-error
loss over the whole cross-section optimises the middle.

---

## 5. Seed stability

The allocator study's most useful methodological lesson was that one run is not
a result. Three seeds, each run as its own standalone book:

| seed | CAGR | Sharpe | MaxDD | Calmar | mean IC |
|---|---:|---:|---:|---:|---:|
| 0 | 20.47% | 0.997 | -51.6% | 0.397 | 0.0554 |
| 1 | 22.70% | 1.073 | -47.4% | 0.479 | 0.0569 |
| 2 | 18.63% | 0.926 | -53.0% | 0.352 | 0.0571 |
| **3-seed ensemble** | **21.37%** | **1.033** | **-45.6%** | **0.469** | **0.0571** |

Sharpe range **0.147**. The ensemble beats two of its three members on Sharpe
and **all three on drawdown** — seed 1 alone would have produced a higher Sharpe
(1.073), which is exactly the kind of pick that is only visible afterwards.

The honest reading of the spread:

- **All three seeds beat the 126-day control** (0.823). The "ML adds something
  over a naive single feature" claim is robust to seeding.
- **No seed beats the 12-1 momentum control on CAGR** (24.75%); the best manages
  22.70%. Only seed 1 beats it on Sharpe. The "ML loses to 12-1 momentum"
  verdict is *also* robust to seeding, which is the more important direction.
- Two of three seeds beat Keep-Winners Rotation on Sharpe; seed 2 (0.926) does
  not. The leaderboard claim in §3 is the one that depends most on the ensemble.

Note also that the IC barely moves across seeds (0.0554–0.0571) while the Sharpe
moves by 0.147. The signal is stable; its translation into twenty names is not.
That is the same finding as §4.3, seen from a different angle.

---

## 6. What the model actually learned

### 6.1 Permutation importance

Each feature shuffled **within its own date** — preserving the cross-sectional
distribution, destroying which name holds which value — then re-predicted.
Baseline IC 0.0571.

| feature | mean IC lost | % of baseline |
|---|---:|---:|
| `vol_63` (rank) | **0.0140** | **24.5%** |
| `rmom_252` (rank) | 0.0073 | 12.7% |
| `rmom_252` (z) | 0.0058 | 10.1% |
| `ema50_rel` (z) | 0.0057 | 10.1% |
| `ema20_rel` (rank) | 0.0043 | 7.5% |
| `macd_32_96` (z) | 0.0040 | 7.0% |
| … | | |
| `ret_252` (z) | **-0.0035** | shuffling *helps* |

**Trailing volatility is the single most important input**, worth a quarter of
the entire signal — more than any momentum term. The features that matter after
it are risk-*adjusted* momentum and the medium-term moving-average relatives,
not raw returns. Raw `ret_252` is redundant enough that scrambling it slightly
improves the model.

Contrast with the allocator, where the largest effect in either direction was
2% of baseline. This model is genuinely a function of its inputs.

### 6.2 What it buys

Mean within-date rank of the names actually held (0 = the median name of that
date, +0.5 = the top of the cross-section):

| characteristic | 12-1 control | 126d control | **HGB** | Ridge |
|---|---:|---:|---:|---:|
| 12-1 momentum | +0.478 | +0.367 | **+0.119** | +0.209 |
| 252-day return | +0.469 | +0.402 | +0.095 | +0.204 |
| 126-day return | +0.343 | +0.479 | +0.083 | +0.193 |
| price vs EMA200 | +0.356 | +0.446 | +0.067 | +0.222 |
| **63-day volatility** | +0.236 | +0.256 | **-0.025** | **-0.342** |
| 5-day reversal | +0.018 | +0.112 | -0.110 | -0.077 |

The two control books are what they say on the tin: the 12-1 screen holds names
at the 98th percentile of 12-1 momentum, and incidentally at the **74th
percentile of volatility** — because in this market the highest-momentum names
are also the most volatile, and a pure momentum screen buys that exposure
whether it wants to or not.

The HGB book is at the 62nd percentile of momentum and the **47th percentile of
volatility**. It has stripped the volatility exposure out of the momentum trade
almost exactly. That is a coherent, sensible thing to have learned, and it is
visible in the outcome: 21.3% portfolio volatility and β 1.02 against the
control's 24.2% and 1.14.

The dispersion matters as much as the mean. The standard deviation of the HGB
book's 12-1 momentum rank is **0.325** — wider than the 0.289 of a uniform
draw. The model is not buying mid-pack names; it is buying from across the
entire momentum spectrum, selecting on interactions no single feature ranks.
Ridge, by contrast, has a dispersion of 0.203 — a tighter, more linear tilt,
which is why it produces a low-beta book with a poor top decile.

### 6.3 A falsified fix

§4.2 showed the IC flat-to-rising out to 63 sessions. The obvious inference is
that most of the 9.9× turnover is being spent re-expressing a view that had not
changed, and that trading the same scores quarterly would keep the edge at a
third of the cost.

It does not. Quarterly rebalancing gives **15.24% / 0.804** against monthly's
21.37% / 1.033 — turnover falls to 3.7× and cost drag from 31.1% to 13.1%, but
gross CAGR collapses from 26.20% to 16.94%. The saving is real and the return
is gone with it.

So the cheap fix fails: the model's edge genuinely requires monthly refresh,
even though its average IC does not decay. Stated as a caveat, holding twenty
names for three months is also a much more concentrated bet in time, so this
falsifies "slow the book down" rather than "the signal is slow".

---

## 7. Why it lost, quantified

Two numbers separate the ranker from the control, and only two things can ever
separate two books: which names they picked, and what they paid.

| | HGB ranker | 12-1 control | gap |
|---|---:|---:|---:|
| **gross** CAGR | 26.20% | 26.99% | **-0.79 pt** |
| cost drag on terminal value | 31.13% | 15.62% | |
| **net** CAGR | 21.37% | 24.75% | **-3.38 pt** |
| one-way name turnover | 9.85×/yr | 3.92×/yr | 2.5× |

**Before costs the two books are a statistical tie** — 0.79 points apart on 26%,
inside the 3-seed spread, and with the model ahead on top-20 arithmetic mean
forward return (2.594% vs 2.573%). **After costs the model is 3.38 points
behind.** Roughly three quarters of the defeat is friction the model chose to
incur by rebuilding its book two and a half times as often.

### The gap is also two years

Geometric mean of calendar-year returns:

| window | HGB | 12-1 control | 126d control | Rotation |
|---|---:|---:|---:|---:|
| all ten years | 20.33% | **23.53%** | 17.72% | 17.59% |
| excluding 2021 | **17.37%** | 16.25% | 12.59% | 15.96% |
| excluding 2017 and 2021 | **15.50%** | 11.65% | 7.10% | 14.04% |

The model beats the control in **6 of 10 years**. The control's win is built
almost entirely on two explosive momentum years — 2017 (+60.5% vs +33.4%) and
2021 (+113.5% vs +50.6%) — in which a concentrated, high-volatility momentum
book collected a right tail the volatility-neutral model had deliberately
stepped away from.

This does not overturn the verdict. Those years happened, compounding is what a
trader earns, and the control earned it. But the shape of the result is
specific: **the model is more consistent, and the feature is more explosive, and
over this particular decade explosive won.**

Per-year detail:

| year | HGB | 12-1 control | 126d control | Rotation | NIFTY500 |
|---|---:|---:|---:|---:|---:|
| 2017 | 33.44 | **60.50** | 67.99 | 32.52 | 35.53 |
| 2018 | **-14.76** | -22.32 | -29.89 | -14.47 | -3.38 |
| 2019 | 3.99 | 4.95 | 7.95 | **13.94** | 7.66 |
| 2020 | 54.31 | 40.35 | 36.56 | **57.37** | 16.67 |
| 2021 | 50.63 | **113.50** | 75.74 | 33.37 | 30.19 |
| 2022 | 13.54 | 7.24 | 1.74 | **13.60** | 3.02 |
| 2023 | **61.82** | 57.40 | 53.62 | 40.87 | 25.76 |
| 2024 | **30.97** | 30.34 | 35.64 | 12.00 | 15.16 |
| 2025 | -7.69 | -8.75 | -24.11 | **0.72** | 6.69 |
| 2026 | 4.23 | **5.13** | 4.10 | 3.33 | -4.01 |

The model's wins cluster in the difficult years — 2018, 2022, 2023, 2025 — which
is the signature of the volatility neutralisation in §6.2.

---

## 8. Straight answers

**Does the learned ranker beat its own best single feature?**
**No.** 21.37% / 1.033 against 12-1 momentum's 24.75% / 1.053. It beats the
pre-specified 126-day-return control (18.62% / 0.823) by a wide margin, and it
loses to the strongest feature in its own input set. Gross of costs the two are
tied (26.20% vs 26.99%); the defeat is three-quarters friction.

**Does it beat the rotation champion?**
**Yes, on return and Sharpe.** 21.37% / 1.033 against 18.48% / 0.969, with 7.74%
alpha against 6.89%. **No, on risk-adjusted-drawdown terms:** -45.6% vs -37.6%
maximum drawdown and Calmar 0.469 vs 0.492. Two of three seeds clear the
rotation's Sharpe; the third does not.

**Is there signal, or is this noise?**
**There is signal, and it is strong.** IC 0.057 with t = 5.76 over 113 blind
decisions, positive in all ten years and 74% of months, against 0.044 / t = 2.96
for the best feature. Decile spread 1.66 points/month against 1.40. Permutation
importance shows a single feature carrying 24.5% of it. This is the opposite of
the allocator's finding.

**Is it stable across seeds?**
**Mostly.** Sharpe range 0.147 across three seeds. Every seed beats the naive
control; no seed beats 12-1 momentum on CAGR. The IC is near-identical across
seeds (0.0554–0.0571), so the instability is in the top-20 translation, not the
model.

**Do costs eat it?**
**They are the main reason it loses**, though they do not destroy it. At 25 bps
the ranker gives up 0.049 Sharpe against the control's 0.016, widening the gap
rather than closing it. Cost drag is 31.1% of terminal value against 15.6%.

**Can the turnover simply be reduced?**
**No — tested and falsified.** Quarterly rebalancing cuts turnover to 3.7× and
cost drag to 13.1%, and takes the return down to 15.24% / 0.804.

**Is anything here worth keeping?**
Three things. The **volatility-neutralised momentum book** in §6.2 is a
genuinely different portfolio from anything on the leaderboard (0.79 correlated
with the 12-1 control, 0.68 with the rotation) with a materially lower beta,
which makes it interesting as a *component* rather than a replacement. The
**ridge reference** is the highest-Sharpe row in the study (1.089) at β 0.77 and
-31.4% drawdown, which is a real defensive profile if the mandate is
drawdown-constrained. And the **IC framework** now exists and is trustworthy:
any future feature can be scored against a 0.057 bar on this panel in minutes.

---

## 9. What would have to change for the answer to flip

Stated so this is falsifiable rather than a dead end. In descending order of
expected value:

1. **Train the loss on the top of the book, not the middle.** This is the
   single highest-value change and §4.3 is the evidence: the model's whole-
   cross-section ranking is clearly better (spread 1.66 vs 1.40) while its
   top-20 is a dead heat (2.594% vs 2.573%). A squared-error loss on ranks
   spends its capacity where the portfolio never trades. A pairwise ranking
   objective (LambdaRank), a classifier on "finishes in the top decile", or
   simple sample weights concentrated in the tails would all attack this
   directly.
2. **Penalise turnover in the objective.** The model pays 9.85× and has no
   incentive to be still. §7 shows three quarters of the defeat is friction.
   A holding buffer — keep a name until it drops out of the top 40 rather than
   the top 20 — is the cheapest version and costs nothing to test.
3. **More names, or a wider universe.** Twenty names out of 460 is the extreme
   4% of the cross-section, precisely where a whole-cross-section IC is least
   informative. A 40- or 50-name book would trade a region the model demonstrably
   ranks well, at lower turnover cost per unit of signal.
4. **Longer history.** The first fold trains on three years. The PIT package
   begins in 2014, so extending it means a different data source, not a
   different loop.

None of these are reasons to disbelieve the current result. They are the
conditions under which it would be worth re-asking the question.

---

## 10. Why the numbers can be trusted

`backtest/studies/ml_ranker/tests.py` — **40/40 passing** — pins the three ways a
cross-sectional ranker can cheat, each of which produces a beautiful curve
rather than an error.

1. **Features are causal.** Every one of the nineteen raw features is rebuilt on
   a panel truncated eighteen months early and compared with the full build over
   the overlap. Maximum difference across all nineteen: **exactly 0.0**, with
   zero values appearing or disappearing. A lookahead of one bar fails this.
2. **Standardisation is within-date only.** Corrupting every other date by
   `×1000 + 7` leaves the target date's 38 model inputs **bit-identical**
   (difference exactly 0.0). No scaler spans time, so no test-period statistic
   can reach a training row.
3. **Folds purge on the label's end date.** Asserted for every fold: no training
   sample's label observes any session inside that fold's test window. The test
   also confirms the purge removed something — an unpurged boundary sample is
   detected and fails.
4. **Predictions are causal end to end.** Every score handed to the portfolio
   carries the last date its training labels could observe, checked with a
   strict inequality on **every weight-function call**, and the score book
   rejects same-day or later provenance (3/3 rejection cases).
5. **One model per calendar year.** Retraining is annual by construction, not by
   convention.
6. **The label matches a slow reference.** 300 random forward returns rebuilt by
   an obvious index loop: max difference **< 1e-12**. Label ranks are centred
   per date to 1.7e-17.
7. **The portfolio does what it says.** Exactly 20 names, equal weight, gross
   ≤ 1, cannot buy an ineligible name, goes to cash on an empty cross-section.
8. **Execution is lagged.** NAV is flat for all 23 sessions before the first
   decision executes; a book set at a close earns nothing until the next.
9. **Contract conformance.** All 42 summary keys present, `equity_curve.csv`
   carries `date,nav,nav_gross`, net NAV never exceeds gross, all four contract
   files written, and cost drag is strictly positive.

Additional grounding: the panel, universe, cost model, capital, cadence and
blind window are identical to the leaderboard rows they are compared against;
the leaderboard numbers are quoted from those runs' own artefacts rather than
recomputed; and the run is deterministic — it was executed three times during
development and reproduced to the fourth decimal each time.

### Caveats

- **The 12-1 control is hindsight-selected.** It was chosen as the highest-IC
  input measured on the blind window. §3.1 argues the handicap is small because
  12-1 momentum is the canonical pre-specified momentum definition, but the
  selection is not itself out of sample.
- **Overlapping training labels.** Weekly cross-sections with 21-session labels
  overlap four-fold. This inflates the effective sample size relative to the
  327,510 raw rows and makes the IC t-statistics optimistic as significance
  tests, though it cannot leak information forward.
- **Delisting is marked, not realised.** The label and the backtest both carry a
  dead name's last price forward, per `backtest/README.md` §9. This is applied
  identically to every row, so the comparison is fair, but the absolute returns
  of every momentum book here — controls and model alike — are flattered by it.
- **One market, one decade.** 2017–2026 in India contained two extraordinary
  momentum years, and §7 shows the control's margin is built on them. A decade
  without a 2021 would likely reverse the headline; that is a statement about
  how narrow the evidence is, not a reason to discount it.
- **`vol_63` carrying 24.5% of the signal** means a meaningful part of what was
  "learned" is the low-volatility anomaly, which is well known and available
  without a gradient booster.

---

## 11. Artefacts

All under `backtest/studies/ml_ranker/outputs/`:

| file | contents |
|---|---|
| `equity_curve.csv` | `date,nav,nav_gross` — run contract, HGB ensemble, loads in `results/app/visualiser/runs.py` |
| `summary.json` | 42 keys — contract metrics plus IC, seed Sharpes, turnover, fold count |
| `config.json` | full config: features, label, folds, seeds, costs, panel coverage |
| `comparison.csv` | **every** model, control, seed, cost regime and benchmark row in §3 |
| `folds.csv` | 10 folds: train window, purged label end, row counts, test window |
| `ic_by_year.csv` / `ic_by_date.csv` | §4.1, all four score sources |
| `ic_decay.csv` | §4.2 |
| `decile_spread.csv` | §4.3 |
| `feature_ic.csv` | standalone IC of all 38 inputs |
| `feature_importance.csv` | §6.1 permutation importance |
| `pick_profile.csv` | §6.2 characteristics of what each book bought, mean and dispersion |
| `seed_stability.csv` | §5 |
| `yearly_returns_compare.csv` | §7 per-year table including benchmarks |
| `holdings.csv` | every decision date's 20 names, ranked — the model's full record |
| `all_curves.csv` | daily NAV for all 12 series, for plotting |
| `run.log` | full console transcript |

The run contract is mirrored into `backtest/outputs/wf_ml_ranker/`
(`equity_curve.csv`, `summary.json`, `config.json`, `trades.csv`,
`yearly_returns.csv`, `monthly_returns.csv`, `exposure.csv`), byte-identical to
the source, and verified to load through `results/app/visualiser/runs.py::load_run`.

Reproduce with:

```bash
cd backtest/studies/ml_ranker
python3 tests.py    # 40 pins, ~11s
python3 run.py      # the study, ~3-8 min CPU
```
