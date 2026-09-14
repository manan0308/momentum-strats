# Research Leap 1 — Vol-Targeted Leverage on the Champion Mix

**Question.** Zohren's deck (p5, eq. 1) sizes every position as
`σ_target / σ_ex-ante`. Our engine has never been able to express that: it is
long-only and fully invested, so total exposure is pinned at 1.0. Unpin it on the
champion 55/40/5 blend and see whether the CAGR program gets its leap.

**Answer: no, not as specified — and the reason is worth more than the number.**
Run exactly as briefed (grid 12/15/18/22%, blind annual walk-forward from 2020,
selected by Calmar, monthly cadence, NIFTY-futures financing), vol-targeted
leverage turns **22.30% CAGR at −23.73% drawdown into 19.58% at −26.40%**. It
gives up 2.7 points of return *and* takes 2.7 points more drawdown. Calmar falls
from 0.940 to 0.742. ₹10L becomes **₹32.2L instead of ₹37.4L**. Under MTF funding
at 12% it is worse still: 18.47% and ₹30.3L.

There is one configuration that does buy CAGR, and one that does buy safety.
Neither is the briefed one, and both are documented below.

---

## 1. What was built

The blend is the `primary` anchor from `results/reports/ML_MIX_TIMER_REPORT.md`:
**55% equity / 40% gold / 5% cash**, monthly rebalance with drift, 10bps per
side. Equity is `backtest/outputs/wf_rotate3` — the Keep-Winners Rotation blind
walk-forward OOS curve, already net of costs. Gold is `ETF_GOLDBEES`. Cash earns
**6.5%/yr** (liquid fund), because a leverage study that assumes idle rupees earn
nothing is rigged in leverage's favour before it starts.

**Reconciliation against the published anchor.** With cash set to 0% to match the
prior study exactly, this build reproduces the `primary` anchor's blind-window
volatility (14.14% vs 14.14%) and max drawdown (−23.75% vs −23.75%) to the
second decimal. CAGR comes out 21.92% against the published 22.34% — a 0.42-point
residual I could not source to a specific line, most likely a calendar or
decision-date detail between two independently written simulators. Every
conclusion here rests on differences of 3 to 10 points, so it does not move
anything; I flag it rather than round it away.

**The mechanism.** `σ_hat` is an EWM (span=60) standard deviation of the *blend's*
daily returns, annualised, and **lagged one session**. Exposure is
`L_t = clip(σ_target / σ_hat_t, 0.5, 2.0)`. Two cadences are run: **monthly**
(exposure reset at the existing rebalance, decided at the month-end close,
executed the next close, first earning the session after) and **daily** (the
paper's own cadence).

**Financing, both worlds, charged only on the borrowed slice `max(L−1, 0)`:**

| model | rate | resize cost | roll |
|---|---|---|---|
| `futures` — NIFTY overlay, near-month rolled at the basis | 5.5%/yr | 2bps | 2bps/month on levered notional |
| `mtf` — broker margin funding | 12.0%/yr | 15bps (real stock: 10 cost + 5 slippage) | — |

Below 1.0 the un-deployed slice earns 6.5%. **Walk-forward:** train from
2017-02-01 expanding to each December, apply to the following calendar year,
blind window 2020-01-02 → 2026-07-24 (1,623 sessions, 6.56 years).

---

## 2. The verdict

Blind window throughout, 2020-01-02 → 2026-07-24.

| variant | CAGR | Sharpe | MaxDD | Calmar | vol | mean L | ₹10L becomes |
|---|---:|---:|---:|---:|---:|---:|---:|
| **baseline, L=1** | **22.30%** | **1.522** | **−23.73%** | **0.940** | 14.14% | 1.00 | **₹37.4L** |
| walk-forward, futures, monthly *(as briefed)* | 19.58% | 1.371 | −26.40% | 0.742 | 14.01% | 1.01 | ₹32.2L |
| walk-forward, MTF, monthly | 18.47% | 1.304 | −26.52% | 0.697 | 14.01% | 1.01 | ₹30.3L |
| walk-forward, futures, daily | 22.69% | 1.277 | −30.19% | 0.752 | 17.53% | 1.25 | ₹38.1L |
| walk-forward, MTF, daily | 18.86% | 1.446 | −17.91% | 1.053 | 12.74% | 1.01 | ₹31.0L |

The briefed configuration loses on every axis at once. The daily/futures variant
is the only walk-forward run that beats the baseline's rupees, by 1.0% of
terminal wealth, while carrying 6.5 more points of drawdown — nobody would take
that trade knowingly.

Full-period (2017-02-01 →, includes the 2017–2019 training years) the unlevered
blend runs **18.31% CAGR, Sharpe 1.403, −23.73% MaxDD, Calmar 0.772**.

### Per calendar year, net %

| year | baseline | fut/monthly | fut/daily | mtf/monthly | mtf/daily |
|---|---:|---:|---:|---:|---:|
| 2020 | **44.23** | 25.78 | 48.63 | 24.68 | 33.69 |
| 2021 | 15.96 | 14.25 | 14.46 | 13.65 | 13.54 |
| 2022 | 13.45 | 12.17 | 13.03 | 11.26 | 11.72 |
| 2023 | 28.58 | 33.13 | 32.49 | 30.20 | 28.85 |
| 2024 | 15.08 | 14.88 | 9.40 | 14.16 | 6.86 |
| 2025 | 26.21 | 23.15 | 23.99 | 21.94 | 22.46 |
| 2026 (to Jul) | 5.51 | 6.20 | 10.32 | 6.13 | 8.30 |

**2020 is the whole story.** The briefed variant turned a +44.23% year into
+25.78% — an 18.45-point haircut in a single year, and more than the entire
six-and-a-half-year shortfall. Every other year is within about 3 points either
way.

---

## 3. Why: leverage arrived exactly when it should not have

The lead asked whether leverage hits hardest precisely in crashes. It does, and
the mechanism is specific enough to state as arithmetic.

**Going into COVID, the blend's measured volatility was 7.07%.** Over
2019-11-01 → 2020-02-14 the equity sleeve ran 9.57% annualised vol, gold ran
12.76%, and their correlation was **−0.089**. Two moderately volatile assets that
move independently produce a book whose measured vol is lower than either of
them. `σ_hat` reported 7.07%, so even the *lowest* target on the grid, 12%,
implied `12 / 7.07 = 1.70×`.

Then the correlation broke. Peak to trough, 2020-02-25 → 2020-03-23, equity fell
**−36.17%** and gold fell **−9.23%** together; their correlation over that window
was **+0.313**. The diversification that justified the leverage is the same
diversification that stopped existing.

Week by week, exposure carried in against damage done:

| week ending | σ_hat | L (monthly) | L (daily) | blend return |
|---|---:|---:|---:|---:|
| 2020-02-14 | 7.1% | 1.61 | 2.00 | −0.69% |
| 2020-02-21 | 9.5% | 1.61 | 2.00 | +2.77% |
| 2020-02-28 | 10.3% | **1.61** | **2.00** | **−3.78%** |
| 2020-03-06 | 11.8% | 1.02 | 1.87 | +2.80% |
| 2020-03-13 | 18.3% | **1.02** | 1.20 | **−8.89%** |
| 2020-03-20 | 21.3% | **1.02** | 1.04 | **−7.49%** |
| 2020-03-27 | 33.8% | 1.02 | 0.65 | +1.46% |
| 2020-04-03 | 32.5% | **0.50** | 0.68 | +0.79% |
| **2020-04-10** | 34.4% | **0.50** | **0.64** | **+9.01%** |
| 2020-04-17 | 32.9% | 0.50 | 0.67 | +0.92% |
| 2020-04-24 | 30.6% | 0.50 | 0.72 | +1.73% |
| 2020-05-01 | 28.9% | 0.50 | 0.76 | +1.58% |

Read the bold: the book went in at **1.61×**, was still above 1.0 through both
of the worst weeks, and reached its **0.50 floor on 2020-04-03 — eleven days
after the bottom**, in time to hold half a position through a **+9.01%** week. It
took 64 sessions from the start of the window to reach minimum exposure. That is
sell-low-buy-high implemented as a rule.

The damage, side by side over Jan–Jun 2020: the unlevered book returned
**+10.56%**, the levered one **+2.07%**, with drawdowns of −23.73% and −26.40%.

**2025 repeats it in miniature.** Over the year the baseline's worst drawdown was
−6.99%; the levered book's was −10.98%. Exposure peaked at 1.57× and bottomed at
0.72×. Leverage manufactured a top-five drawdown (2025-02-10 → 2025-03-03,
−10.98%) that does not appear anywhere in the baseline's five worst — the
baseline's fifth-worst is −7.39%.

Across the five worst episodes the pattern is uniform: every drawdown gets
deeper, and every recovery gets longer. COVID goes −23.73% → −26.40% and 79 days
to recover → 136. 2022 goes −12.91% → −13.45%, 67 days → 144.

---

## 4. The selector cannot express the objective

The brief said: select by Calmar, not Sharpe, because the objective is CAGR
subject to drawdown sanity. Calmar does not say that, and the folds prove it.

**The Calmar rule chose the lowest target on the grid, 12%, in all seven folds,
under both financing models, at monthly cadence.** Widen the grid to include 8%
and 10% and it walks straight to the new lower edge and pins there — 8% in all
seven folds, mean exposure 0.69, CAGR 15.84%. The optimiser is not choosing a
leverage level. It is trying to leave.

That is what maximising a *ratio* does. CAGR ÷ drawdown prices return and risk
symmetrically, so shrinking exposure is always available as a way to improve the
score, all the way down to holding cash. A ratio has no bound in it, so it cannot
encode "as much CAGR as possible **subject to** a drawdown limit."

So a second selector was written, fixed before it was run, and is reported
whatever it says: **`cagr_capped`** — maximise training CAGR among the targets
whose training max drawdown is no worse than **the unlevered book's own max
drawdown over the same training window**. The bound is not a tuned number; it is
the risk the investor is already accepting.

| selector | grid | chosen by year | CAGR | Sharpe | MaxDD | Calmar |
|---|---|---|---:|---:|---:|---:|
| calmar | 12–22 | 12% ×7 | 19.58% | 1.371 | −26.40% | 0.742 |
| cagr_capped | 12–22 | 12% ×7 | 19.58% | 1.371 | −26.40% | 0.742 |
| calmar | 8–35 | 8% ×7 | 15.84% | 1.607 | −18.20% | 0.870 |
| cagr_capped | 8–35 | 8%, then 10% ×6 | 17.54% | 1.514 | −18.20% | 0.964 |

At monthly cadence the two selectors agree on the briefed grid, because *no*
target on that grid keeps training drawdown inside the unlevered book's budget —
the constraint binds on all four, so `cagr_capped` falls back to the shallowest,
which is also what Calmar picked. `folds.csv` shows it plainly: from fold 2
onward the unlevered budget is −23.73% and even the 12% target's training
drawdown is −26.40%. Leverage is over the line before the grid begins. The selectors only separate at daily cadence
(§5) and on the wider grid. **The honest reading is that the briefed grid is
mis-centred**: the blend's median `σ_hat` is 10.98%, below every value on it, so
the grid can only ever add leverage, and the selection wanted less.

---

## 5. What actually works

Two findings survive, in opposite directions.

**(a) Cadence matters far more than target.** Fixed target, futures financing,
no selection at all:

| σ_target | monthly CAGR | monthly MaxDD | monthly Calmar | daily CAGR | daily MaxDD | daily Calmar |
|---|---:|---:|---:|---:|---:|---:|
| 12% | 19.58% | −26.40% | 0.742 | 20.33% | −17.81% | **1.142** |
| 15% | 22.50% | −32.05% | 0.702 | 23.23% | −21.92% | 1.060 |
| 18% | 25.94% | −36.06% | 0.719 | 26.23% | −25.85% | 1.015 |
| 22% | 30.08% | −41.14% | 0.731 | 29.77% | −30.19% | 0.986 |

Same rule, same targets, same costs — moving the reset from monthly to daily is
worth **8 to 11 points of drawdown** at every target and costs nothing in CAGR.
Monthly vol targeting is strictly bad: every entry has a Calmar below the
baseline's 0.940. Daily vol targeting at 12% or 15% beats the baseline's Calmar.
The reason is visible in the COVID table above: the monthly path sat at 1.02
through the two worst weeks because its next reset had not arrived.

**(b) All of the risk-adjusted benefit comes from de-levering, none from
borrowing.** Pin the cap at 1.0 so the rule can only reduce exposure:

| variant | CAGR | Sharpe | MaxDD | Calmar | mean L |
|---|---:|---:|---:|---:|---:|
| baseline L=1 | 22.30% | 1.522 | −23.73% | 0.940 | 1.00 |
| de-lever only, 12%, daily | 19.42% | **1.612** | **−17.02%** | 1.141 | 0.90 |
| full rule, 12%, daily | 20.33% | 1.544 | −17.81% | **1.142** | 1.01 |

Identical Calmar to three decimals. The borrowing side of the rule adds 0.9
points of CAGR and 0.8 points of drawdown — a wash. **What the mechanism is
actually good for is the thing the brief was not asking about: it is a risk
overlay, not a return engine.** That matches what the Shaktimaan work already
found on a different system.

**The one way to buy CAGR.** If more return is genuinely wanted, the way to get
it is not the walk-forward — it is a *fixed high target run daily*:
**22% target, daily, futures financing → 29.77% CAGR, −30.19% MaxDD, Calmar
0.986, ₹10L → ₹55.1L.** That is +7.5 points of CAGR for +6.5 points of drawdown,
with Calmar roughly intact. It is an honest trade and it is available. But note
what it is: leverage averaging **1.71×**, held near-permanently, chosen with full
hindsight over the blind window. No blind selection rule in this study picked it,
and the same setting at monthly cadence gives −41.14%.

---

## 6. ₹10 lakh, 2020-01-02 → 2026-07-24

| | terminal value | vs baseline |
|---|---:|---:|
| fixed 22%, futures, monthly | ₹55,93,626 | +₹18.5L |
| **fixed 22%, futures, daily** | **₹55,06,017** | **+₹17.7L** |
| fixed 18%, futures, daily | ₹45,93,649 | +₹8.5L |
| walk-forward, futures, daily | ₹38,12,456 | +₹0.4L |
| **baseline, L=1** | **₹37,39,145** | **—** |
| walk-forward, futures, daily, cagr_capped | ₹33,58,856 | −₹3.8L |
| **walk-forward, futures, monthly (as briefed)** | **₹32,24,605** | **−₹5.1L** |
| walk-forward, MTF, daily | ₹30,96,355 | −₹6.4L |
| walk-forward, MTF, monthly | ₹30,32,584 | −₹7.1L |
| walk-forward, futures + real NIFTY overlay | ₹28,31,137 | −₹9.1L |

The two rows that would have been chosen blind, under the briefed rules, are the
two near the bottom.

---

## 7. Financing arithmetic, hand-checked

Cumulative over the 6.56-year blind window, as a fraction of NAV, for the briefed
variant (futures, monthly, mean L 1.012):

- financing paid **4.00%**, overlay trading **0.60%**, cash earned **4.23%**.

Check it: cash earned 4.23% ÷ (6.557 yr × 6.5%) = 0.099 mean idle weight.
Financing 4.00% ÷ (6.557 × 5.5%) = 0.111 mean borrowed weight. Mean exposure
should then be 1 + 0.111 − 0.099 = **1.012**, which is what the simulator
reports. The same check on MTF/daily: 8.38% ÷ (6.557 × 12%) = 0.1065 borrowed,
4.31% ÷ (6.557 × 6.5%) = 0.1011 idle, implied mean L 1.0054 against a reported
1.005.

Note the **12% vs 5.5% funding gap is worth about 1.1 points of CAGR** even at
mean exposure of 1.01 (19.58% vs 18.47%), because the rule spends half its
sessions borrowing even when it averages out flat. MTF is penalised twice: the
rate, and the 15bps of real stock trading every resize instead of 2bps of
futures. At daily cadence MTF pays **4.53%** of NAV in resize costs alone.

---

## 8. What this does not prove

- **The futures overlay is idealised in the headline numbers.** They scale the
  *blend's own return*, as if a levered rupee earned what the book earns. A real
  NIFTY futures overlay adds NIFTY beta, and this book is a concentrated momentum
  sleeve plus 40% gold. The variant where the borrowed slice literally earns
  NIFTY500 lands at **17.16% CAGR, −27.65% MaxDD, Calmar 0.621, ₹28.3L** — the
  worst result in the study. Levering this book with the index is value
  destruction, because the index is what the book is trying to beat. Realistic
  implementation sits between the two, closer to the pessimistic end.
- **One blind window, one crash.** 2020 dominates every conclusion, and the blind
  window opens eight weeks before it, with `σ_hat` at a multi-year low. A
  different start date would tell a different story about magnitudes — though not,
  I think, about direction: the monthly-vs-daily cadence gap holds in 2022, 2024
  and 2026 too.
- **`σ_hat` span=60 was not tuned.** It is the study's one unswept knob. A faster
  estimator would have de-levered sooner and is the obvious next thing to try if
  anyone wants to rescue the monthly cadence.
- **The 5% cash sleeve gets levered along with the rest**, which technically
  borrows at 5.5% to earn 6.5%. At mean exposure 1.01 this is worth under 1bp/yr.
- **Costs are charged on exposure changes, not on the book's own turnover**, which
  is already inside `wf_rotate3`.

**Where the rule stands today (2026-07-24):** `σ_hat` = 17.17% against a 12%
target. The monthly path says hold **0.667×**; the daily path says 1.281×. The
briefed rule is currently telling you to be a third out of the market.

---

## 9. Files

Code — `backtest/studies/leap_voltarget/`:

| file | what |
|---|---|
| `blend.py` | the 55/40/5 book, monthly rebalance, drift, 10bps |
| `voltarget.py` | `ex_ante_vol`, `leverage_path`, `lever` (both financing models) |
| `walkforward.py` | expanding-window σ_target selection, both selectors |
| `run.py` | the whole study — `python3 backtest/studies/leap_voltarget/run.py` |
| `tests.py` | 32 checks — `python3 backtest/studies/leap_voltarget/tests.py` |

Outputs — `backtest/outputs/wf_leap_voltarget/` (until 2026-08-01 `run.py` wrote a
module-local `backtest/studies/leap_voltarget/outputs/` first and mirrored nine files across;
the two were byte-identical, so the local copy and the mirror step were both
removed): `equity_curve.csv`, `all_curves.csv`
(28 variants daily), `leverage_path.csv` (σ_hat, σ_target, every exposure path,
financing, per session), `folds.csv`, `yearly_returns.csv`, `drawdowns.csv`,
`covid_leverage_walk.csv`, `summary.json`, `config.json`.

**Tests, all passing.** Causality: perturbing a single session's return by +15%
moves no leverage on or before that session (max diff 0.00e+00) at either
cadence, and the walk-forward's 2020 and 2021 choices are unchanged when all
returns from 2022 onward are replaced with noise. Clip: exposure stays inside
[0.5, 2.0] against a volatility path swinging 1% → 200%, binds at both edges,
holds at 1.0 through the warm-up, and `lever()` refuses an out-of-clip series.
Financing: nine hand-worked cases including a flat book held at L=2 for 252
sessions under MTF, where the closed form `(1 − 0.12/252 − 0.0015) × (1 −
0.12/252)^251 = 0.88556411` matches the simulator to 1e-12.

---

## 10. Recommendation

Do not ship the briefed mechanism. Three things to take forward:

1. **Vol targeting on this book is a risk overlay, not a CAGR lever.** Daily
   cadence, 12% target, cap pinned at 1.0: 19.42% CAGR, **−17.02%** drawdown,
   Sharpe **1.612**. It costs 2.9 points of CAGR and buys 6.7 points of drawdown.
   Worth having as an option; it is not this program's objective.
2. **If leverage stays on the table, the estimator is the bug, not the idea.**
   Every failure traced back to `σ_hat` being 7.07% in February 2020 because
   equity and gold were uncorrelated right up until they weren't. A vol estimate
   that cannot see correlation breaks will always lever into them. Next attempt
   should size on something that reacts to *joint* drawdown — a
   correlation-aware or drawdown-aware exposure rule — before adding another
   volatility span to the grid.
3. **Never reset exposure monthly.** Whatever the sizing rule, the reset cadence
   was worth 8–11 points of drawdown here, for free.
