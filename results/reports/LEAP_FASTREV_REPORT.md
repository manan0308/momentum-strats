# Fast reversion inside slow trend, with a changepoint switch

**The Zohren deck says a Deep Momentum Network beats TSMOM because it blends
slow momentum with fast reversion and re-weights the two when a changepoint
detector fires (p9, p11-18, p22). Built literally, at the stock level, on the
PIT Nifty 500: does the fast sleeve earn its place?**

**No. Given the freedom to allocate nothing to it, a walk-forward allocated
nothing, in all ten blind folds.**

The monthly blend whose grid included `w_rev = 0` chose exactly that in every
fold, and its stitched blind curve is **bit-for-bit identical to the existing
rotation baseline** — 18.48% CAGR / 0.971 Sharpe / -37.57% MaxDD, max relative
difference 0.0e+00 across all 2,360 sessions. That is simultaneously the verdict
and a proof that this harness reproduces the repo's existing result from an
independent code path.

The fast signal is not noise. Standalone it earns **14.1% gross CAGR** and a
profit factor of **1.106** over 1,505 blind trades. It is simply not worth what
it costs to hold: the holding period it needs generates **51.2× annual turnover
and a 10.5%/yr friction bill**, which is larger than the entire gross edge above
cash. Slowing it down to monthly cuts the friction to 3.8%/yr but only costs
1.2 points of gross — and the net still lands at 9.1%, half the rotation
baseline.

The changepoint detector is the one piece worth keeping. At a 63-day lookback it
fired on **2020-03-06 → 2020-03-25** (Covid, to the week), repeatedly through
2018, and twice in H2 2022. But what it switches *into* is wrong: in the fired
regime, measured tradably, the slow book alone loses **-5.1%** annualised while
the reversion-tilted blends lose **-12.0%** and **-15.2%**. Good detector,
wrong prescription.

Implementation, tests and artefacts: `backtest/studies/leap_fastrev/`.
Run contracts: `backtest/outputs/wf_leap_fastrev/` (11 runs).
Generated 2026-07-29.

---

## 1. What was built

Three sleeves, one combined weight vector, the house walk-forward protocol
(train from 2014-01-01, blind 2017-01-02 → 2026-07-24, expanding train, 12-month
folds, selection by Calmar, PIT Nifty 500 + ≥1cr/63d turnover, Groww costs,
5bps slippage).

**FAST** (`sleeves.compute_rev_cross_section`) — among names passing the slow
trend gate (`close > EMA200` AND 126-session return > 0), rank by vol-normalised
5- and 10-session weakness, most negative first; hold until the 10-session
return turns positive, the gate breaks, or `max_hold` sessions pass. Buy dips,
but only inside uptrends.

**SLOW** — the frozen rotation score (`wf_rotate3.rotate3_score`) with the
keep-winners book rule.

**BLEND** — `w_rev` on FAST and `1 - w_rev` on SLOW, netted into a *single*
weight vector before the engine costs it. Blending two separately-simulated NAVs
would charge a round trip on every name both sleeves hold, which is exactly the
population where a "buy dips in uptrends" sleeve overlaps a momentum book;
netting first is what a trader with one account would actually do, and it is the
only version in which the turnover claim is honest.

**CPD** — `tanh(|mean_recent - mean_older| / pooled_std)` over a trailing window
on the NIFTY 500, adapted from `strategies/columbia/code/tft.py::_cpd_score`.
The threshold is a *trailing* quantile of the score's own history rather than a
fixed number: the statistic's scale depends on the volatility regime, so a fixed
cut-off fitted on 2014-2016 would fire on a different fraction of 2021 by
construction.

---

## 2. The confound that had to be fixed first

The brief specified weekly rebalancing with the rotation book frozen at
40/5/10. Run that way, the slow book alone collapses:

| rotation book, same data and protocol | CAGR | Sharpe | turnover | cost drag |
|---|---:|---:|---:|---:|
| **monthly**, frozen 40/5/10 (repo baseline) | **18.48%** | 0.971 | — | — |
| **weekly**, frozen 40/5/10 | 7.51% | 0.466 | 51.9×/yr | 12.00%/yr |
| **weekly**, keep-all 40/**10**/10 | 13.57% | 0.746 | 34.4×/yr | 8.47%/yr |

Two separate effects, and they matter to anything else in the program that
rebalances weekly:

**The `max_keep = 5` rule is cadence-dependent and should not have been carried
across.** It forces at least 5 of 10 names out at *every* rebalance regardless
of signal, so its turnover scales with how often you rebalance rather than with
how fast the signal decays — ~12 forced replacements/yr at monthly, 52 at
weekly. Relaxing `max_keep` to 10 (keep every incumbent still inside the top 40)
recovers 6 points of CAGR for nothing.

**Even with a cadence-appropriate rule, weekly still costs ~5 points.** That is
pure friction: ~14.7bps/side Groww delivery of which 10bps is STT no broker
choice avoids, plus 5bps slippage.

So the fast sleeve was being asked to clear a bar the cadence itself had raised.
Every blend below is therefore reported against **both** slow books, and at
monthly cadence as well.

---

## 3. Results

Stitched blind OOS, 2017-01-02 → 2026-07-24. "Gross" is the same decisions with
friction switched off; the gap is the cost drag.

| | CAGR | Sharpe | MaxDD | Calmar | gross CAGR | cost drag | turnover | fold hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| *rotation, monthly (baseline)* | *18.48%* | *0.971* | *-37.6%* | *0.492* | — | — | — | *90%* |
| *naive momentum, monthly (baseline)* | *21.10%* | *0.919* | *-51.6%* | *0.409* | — | — | — | *90%* |
| **(a) reversion alone, weekly** | 3.60% | 0.275 | -43.5% | 0.083 | 14.14% | 10.54% | 51.2× | 50% |
| **(a) reversion alone, monthly** | 9.11% | 0.568 | -40.5% | 0.225 | 12.87% | 3.76% | 17.1× | 70% |
| slow alone, weekly frozen | 7.51% | 0.466 | -52.4% | 0.143 | 19.52% | 12.00% | 51.9× | 60% |
| slow alone, weekly keep-all | 13.57% | 0.746 | -49.2% | 0.276 | 22.04% | 8.47% | 34.4× | 80% |
| **(b) static blend w∈{.2,.4}, weekly frozen** | 5.42% | 0.376 | -48.5% | 0.112 | 18.03% | 12.61% | 49.9× | 60% |
| **(b) static blend w∈{0,.2,.4}, weekly frozen** | 5.42% | 0.376 | -48.5% | 0.112 | 18.03% | 12.61% | 49.9× | 60% |
| **(b) static blend w∈{0,.2,.4}, weekly keep-all** | 9.14% | 0.562 | -46.6% | 0.196 | 19.43% | 10.30% | 39.2× | 60% |
| **(b) static blend w∈{0,.2,.4}, MONTHLY** | **18.48%** | **0.971** | **-37.6%** | **0.492** | 21.84% | 3.35% | 14.2× | 90% |
| **(c) CPD-gated blend, weekly frozen** | 5.96% | 0.401 | -48.0% | 0.124 | 19.50% | 13.54% | 53.7× | 60% |
| **(c) CPD-gated blend, weekly keep-all** | 10.76% | 0.635 | -46.0% | 0.234 | 21.84% | 11.08% | 41.6× | 60% |
| **(c) CPD-gated blend, MONTHLY** | 16.94% | 0.957 | **-36.2%** | 0.468 | 20.95% | 4.02% | 15.1× | 80% |

Reading down the table: **no configuration of the blend beats the slow book it
was added to.** Not at either weekly book rule, not at monthly. The closest is
the monthly CPD blend at 16.94% versus 18.48%, and it gets there by holding as
little reversion as its gate permits.

### The decisive fold table

The monthly static blend was allowed `w_rev = 0`. It chose it every time:

| fold | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|
| chosen `w_rev` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Ten independent training windows, each ending before its test year, each free to
buy up to 40% reversion, each declining. The resulting curve is the rotation
baseline to machine precision.

The weekly runs are the instructive counter-case. There the walk-forward *did*
buy reversion — `w_rev = 0.2` in folds 1-2 and `0.4` in folds 3-10, never 0 —
and was wrong every time: 9.14% against the 13.57% it would have had by
declining. Weekly training Calmar actively preferred a sleeve that lost 4.4
points out of sample. The selection metric is not a safeguard when the whole
cadence is friction-dominated.

---

## 4. Trade-level diagnosis: why it fails

Per-lot statistics over the blind window, from the standalone sleeve runs where
every lot is a reversion trade:

| | trades | win rate | avg win | avg loss | win/loss | profit factor | avg hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| reversion, weekly | 1,505 | 52.6% | +5.39% | -5.41% | 0.995 | 1.106 | 9.5 sessions |
| reversion, monthly | 761 | 54.0% | +8.93% | -7.89% | 1.132 | 1.330 | 24.8 sessions |
| slow book, weekly keep-all | 1,526 | 55.8% | +7.55% | -7.17% | 1.053 | 1.331 | 14.4 sessions |
| slow book, monthly | 614 | 54.9% | +12.69% | -9.68% | 1.310 | 1.594 | 30.7 sessions |

The weekly reversion sleeve's average winner and average loser are **the same
size** (ratio 0.995). Its entire profit factor of 1.106 comes from a 2.6
percentage-point tilt in the win rate, and nothing from the shape of the payoff.
That is the thinnest possible edge to run at 51× turnover.

The comparison across the two cadences is the sharpest number in the study:

| reversion sleeve | gross CAGR | friction | net CAGR |
|---|---:|---:|---:|
| weekly (fast) | 14.14% | -10.54% | 3.60% |
| monthly (slow) | 12.87% | -3.76% | 9.11% |

Being genuinely faster is worth **1.27 points of gross CAGR** — the signal does
decay, exactly as the paper implies. Being faster costs **6.78 points of
friction**. The speed premium is real and is roughly one fifth of its price.
This is not a tuning failure; it is an arithmetic one, and no parameter inside
the grid can reach around it.

---

## 5. The changepoint gate: right detector, wrong prescription

The gate's *detection* is the most encouraging result here. At a 63-day
lookback and 0.85 trailing quantile, firing episodes of ≥8 sessions:

```
2017-01-25 -> 2017-02-13 (13)   2020-03-06 -> 2020-03-25 (13)  <- Covid, to the week
2018-02-27 -> 2018-03-20 (15)   2021-11-24 -> 2021-12-06  (9)  <- the late-2021 top
2018-04-20 -> 2018-05-15 (17)   2022-07-26 -> 2022-08-08 (10)  <- 2022 bear
2018-09-24 -> 2018-10-29 (24)   2022-09-21 -> 2022-10-04 (10)
2018-11-21 -> 2018-12-18 (19)   2023-04-28 -> 2023-05-23 (17)
2019-03-28 -> 2019-04-18 (15)   2023-12-07 -> 2023-12-29 (16)
                                2024-11-01 -> 2024-11-14 (10)
```

2018 (the midcap unwind, 38.8% of the year in the high state), Covid, and 2022
are all caught without being told to look for them. 2025 is the miss: only short
1-4 session bursts, 7.3% of the year, no sustained episode — the 2025 drawdown
was a grind rather than a break, and a two-sample mean-shift test is the wrong
shape of detector for that. The 21-day lookback is too twitchy to be useful:
only two episodes of ≥8 sessions in the whole blind window.

**Does the fired state predict anything?** Both alignments, because the
difference is the trap:

| | sessions | CPD blend | static blend | slow book alone |
|---|---:|---:|---:|---:|
| *contemporaneous (gate_t vs return_t) — **not tradable*** | 361 | *-35.4%* | *-37.7%* | *-32.6%* |
| **tradable (gate_t vs return_t+1)** | 361 | **-12.0%** | **-15.2%** | **-5.1%** |
| tradable, gate low | 1,998 | +15.8% | +14.5% | +17.7% |

The contemporaneous row is mostly mechanical — a bad day is what *makes* the
gate fire, and then that same day gets credited to the gate having fired. It
overstates the effect by roughly three times. The tradable row is the real one,
and it still shows a genuine forward spread for the slow book: **-5.1%
annualised after the gate fires versus +17.7% when it has not.**

But inside that fired regime the reversion tilt makes things *worse*, not
better: -12.0% and -15.2% against the slow book's -5.1%. The deck's prescription
— break detected, therefore lean into reversion — is refuted on this data. The
gate is finding real regime breaks and then being pointed at the wrong response.

**The obvious next move does not work either, and I tested it rather than
speculating.** A walk-forward CPD risk-off overlay on the monthly rotation
baseline (each fold using only the gate its own training chose, state at `t`
applied at `t+1`, 20bps per switch) produced **6.49% CAGR at a -53.8%
drawdown** against the baseline's 18.48% / -37.6%. It made both worse. 255
exposure switches over 9.5 years is whipsaw, and the gate stays high into the
rebound, so it sells the bottom and buys back higher. A usable risk overlay
would need hysteresis or a minimum dwell time, which is a study rather than a
footnote.

---

## 6. What is honest about this

**No-lookahead.** 24 tests in `backtest/studies/leap_fastrev/tests/test_fastrev.py`, all
passing. The strongest is `test_extending_the_window_does_not_change_the_past_on_real_data`:
the same configuration is run twice on the real PIT panel, once ending
2016-06-30 and once ending 2016-12-31, with **fresh caches** so the second run
cannot simply be handed the first one's numbers. The NAV paths agree over the
~370 shared sessions to a maximum relative difference below 1e-9. Alongside
it: the changepoint score and its trailing threshold are checked to be identical
whether or not the future exists; both feature caches refuse to serve a date
whose eligible set has changed; and the sleeve book rules are pinned against
scripted cross-sections.

**Both parameter caches are params-independent by construction** and assert it
at runtime, so the 24-combo × 10-fold sweeps are one feature pass rather than
240.

**Every fold restarts flat**, so a live trader's carried book is not assumed;
that costs one extra full-book round trip per fold and makes this a conservative
read, matching `wf_ram15` and `wf_rotate3`.

**Deliberate deviation from the brief, flagged:** the brief froze the rotation
book at 40/5/10 and specified weekly rebalancing. I ran that as asked, but §2
shows the combination is confounded, so I additionally ran the cadence-
appropriate `max_keep = 10` variant and the monthly variant. The verdict is the
same in all three; if it had differed I would have led with that.

**What I would not claim.** The fast score itself is one frozen specification —
vol-normalised 5- and 10-session weakness, equal weight. A different fast signal
(intraday reversal, gap fade, residual reversion against a factor model) might
have a fatter payoff and survive the friction. What this study establishes is
narrower and firmer: *this* fast signal, at *these* costs, cannot pay for the
turnover it requires, and the shortfall is large enough (6.8 points of friction
against 1.3 points of speed premium) that a modest improvement in the signal
would not close it.

---

## 7. What to take forward

1. **Drop the fast-reversion sleeve.** Ten out of ten blind folds declined it
   when allowed to. There is no configuration in the grid where it adds money.
2. **Audit any weekly sleeve in the program that reuses the 40/5/10 book rule.**
   `max_keep` is a cadence-dependent parameter masquerading as a strategy
   constant; at weekly it silently costs 6 points of CAGR.
3. **Weekly stock rotation in India needs a gross edge above ~8.5%/yr just to
   break even** against monthly. That is the number any future weekly proposal
   should be made to clear before it is built.
4. **Keep the changepoint score, repoint it.** It found Covid, 2018 and 2022
   unsupervised, and the tradable forward spread on the slow book is -5.1%
   versus +17.7%. The naive daily on/off overlay fails on whipsaw; a version
   with hysteresis or a minimum dwell time, sized as an exposure throttle rather
   than a reversion trigger, is the study worth running next.
