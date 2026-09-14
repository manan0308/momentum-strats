# The changepoint detector as an exposure throttle

**`LEAP_FASTREV_REPORT.md` §5 left one loose end: the changepoint score carries
real information — the rotation book earns **+17.7% annualised** when the gate is
quiet and **-5.1%** after it fires — but trading it naively produced **6.49% CAGR
at -53.8%**, because 255 exposure switches in 9.5 years is whipsaw. That report's
prescription was to keep the score and change how it is used: size it as an
exposure throttle with hysteresis and a minimum dwell. This is that study, run
blind on both equity books.**

**The hysteresis works exactly as advertised and the result is still a rejection.**
Switches fall from 255 to **46** (rotation) and **48** (mom_lowvol), and the
catastrophic curve becomes a respectable one — 6.49% → **19.46%** on rotation.
But once the throttle is compared against the control that actually matters —
*the same average exposure held constantly*, which strips the timing out and
leaves only the sizing — the timing adds **+0.91 pp of CAGR on rotation**
(t = +0.71, noise) and **subtracts 2.26 pp on mom_lowvol** (t = -0.68, noise).
Nothing in this study clears |t| = 2 against any bar.

**The drawdown reduction is real but it is not robust.** Selecting by Sharpe, the
throttle takes rotation from -39.4% to **-29.1%**; selecting by **Calmar** — a
one-word change, and arguably the more natural objective for a de-risking overlay
— the 2020 fold picks a slower trigger, never fires during Covid at all, and the
entire benefit evaporates back to **-39.4%**. The same overlay on `mom_lowvol`
does hold its drawdown gain under both metrics (-35.6% → -24.3%), but pays 6-7
points of CAGR for it.

**The mechanism behind the shortfall is structural, not a tuning failure.** The
statistic is `tanh(|mean_recent - mean_older| / pooled_std)` — an *absolute* mean
shift. It cannot tell a crash from a melt-up, and in the blind window it fired
into a **rising** NIFTY 500 in **14 of its 23 episodes**. Its single largest
reading of the whole window is December 2023, a midcap surge.

**That defect has now been fixed and the verdict survives it (§8).** A **signed**
severity that arms only on downward shifts repairs the `mom_lowvol` spread
inversion, repairs Covid (+7.26 pp on the 2020 fold, from -5.01 pp), halves the
switching again to 24 and removes the selection-metric fragility entirely. It
does **not** repair 2022 — that year gets worse, because the sign is exactly as
lagged as the severity and at turning points reports the move that already
happened. Rotation signed finishes dead level with its constant-exposure control
(19.04% / 1.03 against 19.12% / 1.03). **Across all eight blind rows in this
study — both books, both selection metrics, signed and unsigned — not one beats
its own sizing control by as much as one standard error.** The regime-timing
question is closed for this detector family.

Implementation: [`backtest/studies/wf_cpd_throttle.py`](../../backtest/studies/wf_cpd_throttle.py).
Runs: `backtest/outputs/wf_cpd_throttle/{rotation,mom_lowvol}[_signed][_calmar]/` (8).
Generated 2026-08-01.

---

## 1. What was run

House blind protocol, unchanged: PIT Nifty 500 prices (the panel that keeps the
delisted names), ≥₹1cr/63d turnover, expanding train from 2014-01-01, ten
12-month blind folds over **2017-01-01 → 2026-07-24** (2,369 sessions),
selection by train Sharpe, Groww itemised costs plus 5 bps slippage.

**The state machine.** One pass over the calendar, `FULL` (exposure 1.0) versus
`THROTTLED` (exposure `e_low`):

```
   severity_t = tanh(|mean(recent half) - mean(older half)| / pooled_std)     [63-session window on NIFTY500]

   FULL      --> THROTTLED   after d_on  consecutive sessions with severity > trailing q_on  quantile
   THROTTLED --> FULL        after d_off consecutive sessions with severity < trailing q_off quantile

   q_off = q_on - 0.15   <- the hysteresis: a severity oscillating in the band changes nothing
   d_off = 10            <- frozen; both counters reset on transition, so each state has a minimum life
```

Both thresholds are **trailing** quantiles of the score's own history, not fixed
numbers — the tanh statistic's scale moves with the volatility regime, so a
constant cut chosen on 2014-2016 would fire on a different fraction of 2021 by
construction. During warm-up there is no threshold and the machine stays `FULL`.

**Searched per fold, on training data only:** `q_on ∈ {0.85, 0.92}`,
`e_low ∈ {0.5, 0.0}`, `d_on ∈ {3, 5}` — **plus a no-throttle cell** (exposure
pinned at 1.0), placed first in the grid so a tie resolves toward not trading. A
fold that prefers the unthrottled book is allowed to say so.

**Frozen, not searched:** the 63-session CPD lookback, `d_off = 10`, the 0.15
hysteresis gap, both books (rotation at `keep_rank=40, max_keep=5, book=10`;
mom_lowvol at `top_n=8, vol_split=median`), and 6.5%/yr on the freed cash. The
one-session execution lag between reading the state at `t` and applying the
exposure to `t+1`'s return is enforced in a single function.

**Two baselines are quoted and they are not the leaderboard rows.** The book here
is one continuous simulation with only the overlay walked forward, because the
book carries no fold-dependent parameters. So the unthrottled bar is **20.29%**
for rotation, not the leaderboard's 18.48% (which re-selects among twelve combos
a year and pays a restart round trip per fold), and **31.73%** for mom_lowvol,
not 28.89%. Both are *higher* than their leaderboard counterparts, so the
throttle is being measured against a harder bar than the headline numbers, not an
easier one. The comparison this study makes — throttled against unthrottled on
the same book over the same sessions — is unaffected.

---

## 2. The whipsaw is fixed

This was the specific thing the design was supposed to do, and it did it.

| | switches | throttled sessions | avg exposure |
|---|---:|---:|---:|
| naive gate, `LEAP_FASTREV` §5 (6.49% CAGR / -53.8%) | **255** | — | — |
| raw undwelt gate at q0.85, this calendar | 190 | 363 | — |
| raw undwelt gate at q0.92, this calendar | 108 | 197 | — |
| **throttle, blind, rotation** | **46** | 604 / 2,369 | 0.873 |
| **throttle, blind, mom_lowvol** | **48** | 602 / 2,369 | 0.853 |

A 4-5× reduction against the raw gate at the same threshold, and the resulting
23 episodes are long enough to be real positions — median 22 sessions, longest 94.
46 switches in 9.5 years is under 5 a year; at 0.5 units of exposure per switch
and 20 bps per unit moved that is **48 bps/yr** of overlay friction. Small, but
not nothing — it is more than half of the 0.83 pp by which the throttled rotation
book trails the unthrottled one, so the overlay's own trading costs remain a
material share of its shortfall even after the whipsaw is gone.

**And the information survived the filtering on rotation.** Measured tradably on
the throttle's own dwell-filtered state, the rotation book earns **10.39%**
annualised after the gate is high against **24.39%** after it is low — a 14-point
spread, against 8.4% / 23.0% for the raw undwelt gate. The dwell did not eat the
signal; under Calmar selection the spread is sharper still, **5.56% against
24.81%**. Section 3 is the demonstration that a 19-point forward spread and a
tradable edge are not the same thing.

**On mom_lowvol the information did not survive — the sign flips.** The raw gate
has a spread there too (21.2% high / 34.5% low), but on the dwell-filtered chosen
state mom_lowvol earns **35.96% after the gate is high against 31.12% after it is
low**. The sessions the throttle sat out were, for that book, *better* than
average. That single line is the whole -6.0 pp CAGR gap below.

---

## 3. Results

Blind, stitched, 2017-01-01 → 2026-07-24. **The constant-exposure control is the
row that matters**: it holds the throttle's own realised average exposure every
single session with the balance in cash, so it has the throttle's sizing and none
of its timing. It is deliberately given hindsight — nobody knew in 2017 that the
average would land at 0.873 — which makes it a harder bar than the throttle has
to clear. That is the point of a control.

### Rotation book (frozen 40/5/10, monthly)

| | CAGR | Sharpe | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| *`wf_rotate3` leaderboard row (re-selected, restarts)* | *18.48%* | *0.97* | *-37.6%* | *0.49* |
| unthrottled, continuous frozen book | 20.29% | 1.00 | -39.4% | 0.52 |
| **constant E = 0.873 (the control)** | **18.72%** | **1.04** | **-35.2%** | **0.53** |
| **CPD throttle, BLIND, select by Sharpe** | **19.46%** | **1.08** | **-29.1%** | **0.67** |
| **CPD throttle, BLIND, select by Calmar** | **19.98%** | **1.04** | **-39.4%** | **0.51** |

| paired fold test (Sharpe selection) | mean | t |
|---|---:|---:|
| throttled − unthrottled | -1.31 pp | **-0.90** |
| throttled − constant-exposure control | +0.91 pp | **+0.71** |

### `mom_lowvol` book (pinned top-8 / median vol split, monthly)

| | CAGR | Sharpe | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| *`wf_mom_lowvol` leaderboard row (blind selection, restarts)* | *28.89%* | *1.44* | *-35.6%* | *0.81* |
| unthrottled, continuous pinned book | 31.73% | 1.46 | -35.6% | 0.89 |
| **constant E = 0.853 (the control)** | **27.99%** | **1.51** | **-31.1%** | **0.90** |
| **CPD throttle, BLIND, select by Sharpe** | 25.77% | **1.40** | **-24.3%** | **1.06** |
| **CPD throttle, BLIND, select by Calmar** | 24.25% | **1.34** | **-24.3%** | **1.00** |

| paired fold test (Sharpe selection) | mean | t |
|---|---:|---:|
| throttled − unthrottled | -6.74 pp | **-1.61** |
| throttled − constant-exposure control | -2.26 pp | **-0.68** |

**Reading the two tables together.** On rotation the Sharpe-selected throttle is
the best row on Sharpe, MaxDD and Calmar and beats its own sizing control on all
three — but by +0.91 pp of CAGR at t = +0.71, which the house convention reads as
noise, not as a small effect. On mom_lowvol the control *beats the throttle on
both CAGR and Sharpe*: simply holding 85% of that book and 15% cash every day
would have done better than timing it.

**Where the drawdown reduction comes from, and why it is fragile.** Rotation's
-39.4% baseline drawdown was Covid (peak 2020-01-29, trough 2020-03-23). Under
Sharpe selection the throttled book's deepest remaining drawdown is **-29.1% and
it moves to 2018** (peak 2018-01-23, trough 2018-10-25) — the midcap unwind, in a
fold where blind selection had chosen *no throttle*. The overlay removed its own
worst episode and what is left is a year it was switched off for.

Under **Calmar** selection that does not happen. Fold 4 — the 2020 fold — picks
`q0.92 / e_low 0.5 / d_on 5`, the strictest and slowest cell in the grid, instead
of `q0.85 / 0.5 / 3`. That cell never triggers during the Covid crash: the 2020
throttled-versus-book difference is **exactly 0.00 pp**, the year is traded at
full exposure throughout, and MaxDD returns to the unthrottled **-39.4%**. Every
other fold chooses similarly to the Sharpe run and the two curves finish within
half a point of each other on CAGR. **So the headline 10-point drawdown
improvement rests on a single fold's cell choice, made by a selection metric that
was not chosen for this purpose, and the alternative metric gets none of it.**

On `mom_lowvol` the drawdown gain is robust to the metric (-24.3% under both) but
the cost is not — Calmar selection puts folds 5 *and* 6 at `e_low = 0`, which
turns 2022 from -12.93 pp into **-24.73 pp** and drops the curve to 24.25% / 1.34,
further below the constant control on every measure except drawdown.

Sub-slice 2020-07-01 → 2026-07-24 (rotation: 21.44% / 1.15 / -28.2% throttled vs
22.31% / 1.07 / -32.7% unthrottled; mom_lowvol: 27.99% / 1.48 / -19.3% vs
37.97% / 1.68 / -24.3%) tells the same story with the same signs.

---

## 4. Why it does not earn: the detector cannot tell up from down

The statistic is an absolute mean shift. It is high whenever the last ~31
sessions differ from the ~31 before them by enough pooled standard deviations —
and a violent rally satisfies that as well as a crash does.

**Of the 23 blind throttled episodes, 14 fired into a *rising* NIFTY 500.** The
largest severity readings in the entire blind window are **11-18 December 2023**
(0.71-0.76), the midcap melt-up, not any crash. High-severity sessions do carry
information about the index — the next-day NIFTY 500 move averages +1.9 bps
against +6.2 bps elsewhere — but the 21-session move *into* a high-severity
session is positive 54% of the time. The detector is a volatility-of-drift
detector, and drift changes sign.

The five worst episodes are all this failure mode:

| episode | sessions | NIFTY 500 | cost to rotation | cost to mom_lowvol |
|---|---:|---:|---:|---:|
| 2022-07-29 → 2022-12-15 | 94 | **+7.62%** | -6.14 pp | **-10.41 pp** |
| 2020-05-15 → 2020-06-16 | 22 | **+8.64%** | -5.88 pp | -5.04 pp |
| 2023-12-12 → 2024-03-13 | 65 | **+5.13%** | +0.47 pp | -6.08 pp |
| 2023-05-04 → 2023-06-22 | 36 | **+4.77%** | -5.38 pp | -5.00 pp |
| 2021-06-09 → 2021-07-01 | 17 | **+0.43%** | -0.81 pp | **-9.35 pp** (at E=0) |

This is why the two books diverge. Rotation's residual risk after a break is
genuinely market risk, so cutting exposure helps it on balance. `mom_lowvol` has
already screened for low volatility, and the regimes that light up the detector
are precisely the ones where a concentrated low-vol momentum book runs hardest —
so throttling it is selling the best days.

**And this is what makes the forward spread misleading.** The Calmar-selected
rotation run has the widest spread in the study — 5.56% annualised after the gate
is high against 24.81% after it is low, nearly 20 points — and returns
19.98% / 1.04 / -39.4% against a constant control at 19.05% / 1.03 / -36.1%,
t = +0.81. The spread is real and it is not tradable, because the high-severity
population is a mix of crashes and melt-ups whose *average* is poor and whose
*variance* is enormous. Conditional means are not a strategy.

---

## 5. Regime behaviour: Covid, 2022, 2025

**Covid is a wash, and it is instructive.** The gate caught the crash almost to
the week — **2020-03-12 → 2020-04-24**, 28 sessions at half weight, saving
**+4.23 pp** on rotation and **+6.36 pp** on mom_lowvol. Then it re-armed on the
rebound: **2020-05-15 → 2020-06-16**, 22 sessions, giving back **-5.88 pp** and
**-5.04 pp**. Net across the crash and the recovery: approximately zero on
rotation, and slightly positive on mom_lowvol. The detector found the event; the
throttle could not monetise it, because the rebound is a mean shift too. The 2020
fold nets **-5.01 pp** on rotation and **-0.56 pp** on mom_lowvol — and under
Calmar selection, **0.00 pp**, because that fold's cell never fires at all.

**2022 is the worst year and the gate was simply wrong.** 117 of 248 sessions
throttled (47.2%) — the most of any year — dominated by a 94-session episode from
late July to mid-December during which the index rose 7.6%. 2022 cost **-3.03 pp**
on rotation and **-12.93 pp** on mom_lowvol (-24.73 pp under Calmar selection).
The 11-session episode in late April that caught the actual May selloff saved
+5.34 / +4.86 pp, and was swamped.

**2025 is the one clean win.** The book had a bad year (-13.37% rotation, +3.92%
mom_lowvol) and the throttle was on for three separate stretches — early January,
late January to early March, and late April to May — all three into a falling
index, all three profitable. 2025 finishes **+6.02 pp** better on rotation
(-13.37% → -7.35%) and **+5.59 pp** better on mom_lowvol, under both selection
metrics. This is the year the design was drawn for, and it is one year in ten.

**2021 is the counter-example, and it is the single largest number in the
study.** Fold 5 was the only fold on either book under Sharpe selection to choose
`e_low = 0.0` — full cash rather than half weight — and 2021 was mom_lowvol's
best year at **+87.89%**. Four episodes at zero exposure cut it to **+48.12%**, a
**-39.77 pp** miss that by itself drives the book's entire -6.74 pp mean fold
difference. It is also the clearest argument in the study for capping `e_low` at
0.5: going to cash converts a sizing decision into a binary bet, and one bad year
is unrecoverable.

Full year-by-year in `outputs/wf_cpd_throttle/*/yearly.csv`, all 23 episodes in
`episodes.csv`.

---

## 6. What blind selection chose

| fold | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| rotation, Sharpe | **none** | **none** | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 |
| rotation, Calmar | **none** | **none** | **.92/.5/5** | **.92/.5/5** | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 |
| mom_lowvol, Sharpe | **none** | **none** | .85/.5/3 | .85/.5/3 | **.85/0/3** | .85/.5/3 | .85/.5/3 | .85/.5/5 | .85/.5/3 | .85/.5/3 |
| mom_lowvol, Calmar | **none** | **none** | .85/.5/3 | .85/.5/3 | **.85/0/3** | **.85/0/3** | .85/.5/3 | .85/.5/3 | .85/.5/3 | .85/.5/3 |

(cells are `q_on`/`e_low`/`d_on`; `q_off = q_on - 0.15` and `d_off = 10` throughout)

**No-throttle was chosen in 2 of 10 folds on both books under both selection
metrics** — 2017 and 2018, the two folds with the least training history, and
both books declined identically. From 2019 onward every fold on every run wanted
the throttle on, so this is not a case where the search quietly switched the
feature off; it is a case where it switched it on and the feature did not pay.

**Under Sharpe selection, `q_on = 0.85` was chosen in all 8 throttled folds on
both books — the stricter 0.92 was never selected once**, and `d_on = 3` in 15 of
16. Training Sharpe consistently preferred the *more* sensitive, *faster*
trigger, which is the opposite of what the out-of-sample record rewards; training
Calmar is the only thing in the study that ever picked the slow cell, and it did
so in exactly the two folds (2019, 2020) where it mattered most. Only 2 distinct
cells were ever chosen on rotation and 4 on mom_lowvol, so the parameter surface
is flat and the choice is stable — the throttle is not being whipsawed by its own
search either.

---

## 7. Verdict

**The hysteresis fix works and the throttle should still not be funded.** Four
claims, in order of confidence:

1. **The whipsaw diagnosis was right and the cure is complete.** 255 switches →
   46. The 6.49% / -53.8% disaster becomes 19.46% / -29.1%. Anyone reusing this
   detector should use the dwell-and-hysteresis wrapper rather than the raw gate;
   that part is settled.

2. **It is not an alpha tool.** Against a constant-exposure control it adds
   +0.91 pp on rotation (t = 0.71) and loses 2.26 pp on mom_lowvol (t = -0.68).
   Neither is distinguishable from noise at ten folds, under either selection
   metric.

3. **It is a drawdown tool only conditionally.** On `mom_lowvol` the 11-point
   drawdown reduction holds under both selection metrics, at a cost of 6-7 points
   of CAGR. On rotation the 10-point reduction **exists under Sharpe selection
   and vanishes completely under Calmar selection**, because one fold picks a
   slower cell and sits out Covid at full weight. A defensive overlay whose
   defence depends on which metric picked its parameters has not been shown to
   defend anything.

4. **The remaining defect is the statistic, not the wrapper.** A direction-
   agnostic mean-shift score fires into rallies 14 times out of 23, and the widest
   forward spread in the study (5.56% vs 24.81%) still converts to t = +0.81.
   Fixing that means a **signed** severity — throttle only when the shift is
   *down* — which is a different hypothesis and should be tested as one rather
   than bolted on here. That is the single highest-value follow-up this study
   points to, and it is cheap: the same harness with `mean_recent - mean_older`
   unwrapped from its absolute value.

**Practical recommendation.** Do not add the throttle to either production book on
these numbers. `e_low = 0.0` should be dropped from any future grid regardless: it
was selected in three fold-runs across the study and produced its worst numbers
every time, including cutting an +87.89% year to +48.12%.

---

## 8. Addendum: the signed severity, and the definitive close

§7 named one follow-up — replace the absolute mean shift with a **signed** one so
the gate arms only on *downward* breaks — and it has now been run. The severity,
its trailing thresholds and the whole grid are left exactly as they were; the
only change is that the arming condition additionally requires
`mean_recent - mean_older < 0`. That makes the signed run's throttled sessions a
**strict subset** of the unsigned run's (verified), so episode counts are
directly comparable. The disarming rule is untouched. `cpd_shift` was checked to
reconstruct `cpd_score` exactly, so the sign attaches to the same statistic; the
unsigned path is bit-identical to the committed run.

**The sign filter repairs three of the four things that were wrong, and the
overlay still does not clear its control.**

| | CAGR | Sharpe | MaxDD | Calmar | switches | vs constant control |
|---|---:|---:|---:|---:|---:|---:|
| rotation, unsigned (Sharpe) | 19.46% | 1.08 | -29.1% | 0.67 | 46 | +0.91 pp (t = +0.71) |
| rotation, unsigned (Calmar) | 19.98% | 1.04 | -39.4% | 0.51 | 38 | +1.10 pp (t = +0.81) |
| **rotation, SIGNED (Sharpe)** | 19.04% | 1.03 | **-32.2%** | 0.59 | **24** | +0.75 pp (t = +0.35) |
| **rotation, SIGNED (Calmar)** | **19.98%** | **1.06** | **-32.0%** | **0.63** | **24** | +0.95 pp (t = +0.66) |
| mom_lowvol, unsigned (Sharpe) | 25.77% | 1.40 | -24.3% | 1.06 | 48 | -2.26 pp (t = -0.68) |
| mom_lowvol, unsigned (Calmar) | 24.25% | 1.34 | -24.3% | 1.00 | 47 | -2.70 pp (t = -0.71) |
| **mom_lowvol, SIGNED (both metrics)** | 28.58% | 1.44 | -32.0% | 0.89 | **24** | -0.58 pp (t = -0.22) |

**What the sign filter fixed.**

1. **The `mom_lowvol` spread inversion is repaired.** Unsigned, that book earned
   *more* after the gate fired than after it was quiet (35.96% against 31.12%) —
   the detector was pointing the wrong way. Signed, the order is correct:
   **22.85% after high against 33.67% after low.** The statistic now measures
   what it was supposed to measure on both books.
2. **Covid is repaired, and by exactly the intended mechanism.** The crash
   episode (2020-03-12 → 04-24) arms on a shift of -31 to -86 bp and survives;
   the rebound episode (2020-05-15 → 06-16) arms on **+120 to +207 bp** and is
   correctly dropped. The 2020 fold flips from **-5.01 pp to +7.26 pp** on
   rotation and **-0.56 pp to +9.81 pp** on mom_lowvol.
3. **The selection-metric fragility of §3 is gone.** Unsigned rotation's drawdown
   was -29.1% under Sharpe selection and -39.4% under Calmar. Signed it is
   **-32.2% and -32.0%** — the same answer either way. On mom_lowvol the two
   metrics now choose identically and the curves are the same to the decimal.
   Switches halve again, 46/48 → **24**.

**What it did not fix: 2022 got worse, not better.** This was the specific test
and the answer is unambiguous. Rotation's 2022 goes from -3.03 pp to
**-12.94 pp**, mom_lowvol's from -12.93 pp to **-18.13 pp**. The rising-market
disaster does not disappear:

- the 94-session July-December episode **survives** (shortened to 56 sessions,
  2022-09-26 → 12-15, and its cost grows from -6.14 pp to -6.63 pp), because when
  it armed the 31-session trailing mean was still **negative** — -25 to -57 bp,
  the hangover of the June low — while the index was already rallying 7.6%;
- the 11-session episode that caught the actual May selloff is **dropped**,
  because when it armed on 2022-04-26 the trailing shift was **+46 bp**. It had
  saved +5.34 pp.

**The reason is that the sign is exactly as lagged as the severity it qualifies.**
Both are computed from the same two 31-session windows. The sign therefore
reports the direction of the shift that has *already happened*, not the one about
to happen, and at turning points those are opposite. So the filter discards
crash-catches that arm off a positive trailing mean and retains rally-sits that
arm off a negative one. Of the 23 unsigned episodes, **12 survive** (282 of 604
throttled sessions); the 11 dropped outright were collectively worth -2.53 pp, so
the filter removes slightly more harm than help — a modest net gain, not a
transformation.

**The economics still do not clear the control.** Rotation signed lands at
19.04% / 1.03 against a constant-exposure control at 19.12% / 1.03 — dead even,
t = +0.35, *weaker* evidence than the unsigned run's t = +0.71. `mom_lowvol`
improves markedly, from -2.26 pp to -0.58 pp, and is still negative. **Not one of
the eight blind rows in this study beats its own sizing control by as much as one
standard error.**

The most attractive single row in the whole study is **signed rotation under
Calmar selection: 19.98% / 1.06 / -32.0%**, which gives up **0.09 pp of CAGR**
against the unthrottled book (t = -0.08) for **7.4 points less drawdown**, stably
across both selection metrics. That is a genuinely reasonable risk trade and it
is still not alpha: its own constant-exposure control returns 19.57% / 1.02, so
almost all of it is available by simply holding 94% of the book and 6% cash.

One incidental finding: the signed gate made training *more* willing to go to
full cash — `e_low = 0.0` was chosen in 5 of 8 throttled rotation folds, against
0 unsigned. It did not help; the signed Calmar run, which picked `e_low = 0.5` in
all eight, is the better curve on every measure.

**Close.** The regime-timing question is settled for this detector family. The
information is real, it survives being filtered, and after fixing the direction
defect the *only* thing the overlay reliably buys is drawdown that
constant-exposure sizing buys nearly as cheaply. Both books, both selection
metrics, signed and unsigned: no configuration is distinguishable from its
sizing control. **No further variants of this idea are worth running.**

---

## 9. Reproduce

```bash
cd backtest
python3 studies/wf_cpd_throttle.py --book rotation   --out outputs/wf_cpd_throttle/rotation
python3 studies/wf_cpd_throttle.py --book mom_lowvol --out outputs/wf_cpd_throttle/mom_lowvol

# selection-metric sensitivity
python3 studies/wf_cpd_throttle.py --book rotation   --select-by calmar --out outputs/wf_cpd_throttle/rotation_calmar
python3 studies/wf_cpd_throttle.py --book mom_lowvol --select-by calmar --out outputs/wf_cpd_throttle/mom_lowvol_calmar

# §8: signed severity — arm only on downward shifts
python3 studies/wf_cpd_throttle.py --book rotation   --signed --out outputs/wf_cpd_throttle/rotation_signed
python3 studies/wf_cpd_throttle.py --book mom_lowvol --signed --out outputs/wf_cpd_throttle/mom_lowvol_signed
python3 studies/wf_cpd_throttle.py --book rotation   --signed --select-by calmar --out outputs/wf_cpd_throttle/rotation_signed_calmar
python3 studies/wf_cpd_throttle.py --book mom_lowvol --signed --select-by calmar --out outputs/wf_cpd_throttle/mom_lowvol_signed_calmar
```

Each run takes under 20 seconds and writes `summary.json`, `folds.csv`,
`yearly.csv`, `episodes.csv`, `exposure_trace.csv` (date / exposure / severity,
so the state machine can be re-derived independently) and both equity curves. The
two Sharpe-selected runs were each executed twice from independent sessions and
agree to four decimal places on every reported metric.

The two second-order effects deliberately left out both flatter the throttle, so
these numbers are if anything generous to it: Groww's flat per-order components
(₹20 brokerage cap, ₹20 DP) are a larger share of a smaller order, worth roughly
20 bps/yr of extra drag at `e_low = 0.5`; and the switch cost is charged at a
flat 20 bps per unit of exposure moved rather than through the itemised model.
