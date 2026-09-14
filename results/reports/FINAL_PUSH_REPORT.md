# The last three levers: 33-35% is reachable, but only by borrowing

_Added 2026-08-02. Scripts: [`backtest/studies/wf_leverage_ladder.py`](../../backtest/studies/wf_leverage_ladder.py),
[`backtest/studies/wf_convergence_pin.py`](../../backtest/studies/wf_convergence_pin.py).
Tests: [`backtest/tests/test_wf_leverage_ladder.py`](../../backtest/tests/test_wf_leverage_ladder.py).
Runs: `backtest/outputs/wf_leverage_ladder`, `backtest/outputs/wf_convergence_pin`._

The brief was to hold more of the proven edge rather than to find a new one:
constant leverage, a convergence-pin protocol that is blind rather than
hindsight-pinned, and a top-5 book. The three answers, in one line each:

- **Leverage works, and it is the only one that does.** Constant 1.25x on the
  blind book at 12% MTF funding returns **32.31%** and at 1.40x returns
  **34.19%** — the target range, reached honestly, at a **-52.8%** drawdown.
- **The convergence pin captures nothing.** At k=3 and k=4 the declared protocol
  reproduces the searched book *to the last decimal* — 28.89% — because the
  search stops thrashing after fold 3 and the pin only fires after it stops. At
  k=2 it fires early, locks the wrong cell and loses 8.3 points. The
  hindsight-pinned 30.83% is not recoverable by any rule that reads only the past.
- **Top-5 was never in the grid, and the blind search rejects it in all ten
  folds** once it is added. Pinned by hindsight it returns 32.61%, the highest
  unlevered number in this repo — and it is 10.4 points *worse* than top-8 over
  the three years the blind window does not cover, which is what that 32.61% is
  actually made of.

The headline is therefore not a strategy discovery. It is that the equity book
was already good enough, and the missing 4-6 points of CAGR were sitting in the
financing decision the whole time. What it costs is stated in §5 and it is not
small.

---

## 1. Protocol and provenance

Every equity curve here is one of the four below, all on the published protocol:
PIT Nifty 500, expanding train from 2014-01-01, ten 12-month blind folds
2017-01-02 → 2026-07-24, Groww itemised costs plus 5 bps slippage, monthly
rebalance.

| curve | selection | CAGR | Sharpe | MaxDD | source |
|---|---|---:|---:|---:|---|
| `blind_searched` | blind, house grid | 28.89% | 1.438 | -35.64% | `outputs/wf_mom_lowvol` |
| `declared_pin3` | blind, convergence pin k=3 | 28.89% | 1.438 | -35.64% | this study, §3 |
| `pinned_n8_median` | hindsight cell, no search | 30.83% | 1.480 | -38.52% | `ALPHA_SLEEVES_REPORT.md` |
| `pinned_n5_median` | hindsight cell, no search | 32.61% | 1.421 | -43.21% | this study, §4 |

`wf_convergence_pin.py` recomputes the searched book from scratch through its own
fold loop and returns **28.8876% / 1.4376 / -35.6375%** with fold returns
`+44.39, -8.39, +7.58, +35.96, +91.75, +16.57, +47.00, +41.48, +15.54, +8.74`,
matching `outputs/wf_mom_lowvol/summary.json` exactly. The harness is the
published one.

---

## 2. Study A — the constant-leverage ladder

### 2.1 What is being modelled

A levered stock book is a rupee amount of stock financed by a **fixed rupee
loan**. The loan does not shrink when the book falls, so between resets:

```
assets_t = assets_{t-1} x (1 + r_t)          # the book's own net return
debt_t   = debt_{t-1}   x (1 + f / 252)      # interest accrues on the loan
NAV_t    = assets_t - debt_t
L_eff,t  = assets_t / NAV_t                  # RISES as the book falls
cushion  = NAV_t / assets_t                  # what a broker looks at
```

At each reset the book is traded back to `assets = L x NAV` and the loan
re-struck at `(L-1) x NAV`, paying **15 bps** on the turnover (10 cost + 5
slippage — real stock, the same bill the engine charges everywhere, and the same
convention `leap_voltarget` used for its `mtf` model). Financing is charged
**only on the borrowed slice**. Two rates are run: **9.5%** (the best MTF quote
available to a retail account) and **12%** (typical, and what the voltarget study
used).

The book's own trading costs are already inside `r_t` and scale correctly when
the asset base is multiplied — a book twice the size pays twice the commission
and earns twice the return, which is what `assets x (1 + r)` does. Nothing is
double-charged and nothing is free.

**Reset cadence is reported both ways and neither is selected.** *Monthly* resets
one session after each month-end close, alongside the book's own rebalance; it
lets `L_eff` drift up in a drawdown, which is the dangerous direction, and pays
almost nothing to trade. *Daily* pins `L_eff` at `L` exactly, so the NAV return
is `L x r - (L-1) x f/252` — identical to `leap_voltarget.voltarget.lever` at
constant exposure, which the tests assert to 1e-12 against that separately
published implementation.

### 2.2 The ladder on the blind book (28.89%)

Every cell reported. No selection.

| L | rate | cadence | CAGR | Sharpe | MaxDD | Calmar | worst yr (2018) | financing drag | resize cost | ₹1 → |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.00 | — | — | 28.89% | 1.438 | -35.64% | 0.811 | -8.39% | — | — | 11.3x |
| 1.15 | 9.5% | monthly | 31.46% | 1.364 | -41.66% | 0.755 | -11.15% | 1.82 pp/yr | 0.14% | 13.6x |
| 1.15 | 9.5% | daily | 31.54% | 1.371 | -40.85% | 0.772 | -11.05% | 1.85 pp/yr | 0.51% | 13.7x |
| 1.15 | 12% | monthly | 30.98% | 1.347 | -42.00% | 0.738 | -11.48% | 2.29 pp/yr | 0.14% | 13.2x |
| 1.15 | 12% | daily | 31.06% | 1.354 | -41.19% | 0.754 | -11.37% | 2.33 pp/yr | 0.51% | 13.3x |
| 1.25 | 9.5% | monthly | 33.11% | 1.323 | -45.89% | 0.721 | -13.00% | 3.08 pp/yr | 0.25% | 15.4x |
| 1.25 | 9.5% | daily | 33.26% | 1.335 | -44.48% | 0.748 | -12.81% | 3.13 pp/yr | 0.92% | 15.6x |
| **1.25** | **12%** | **monthly** | **32.31%** | **1.297** | **-46.42%** | **0.696** | **-13.53%** | **3.88 pp/yr** | **0.25%** | **14.5x** |
| 1.25 | 12% | daily | 32.45% | 1.309 | -45.01% | 0.721 | -13.34% | 3.95 pp/yr | 0.92% | 14.7x |
| 1.40 | 9.5% | monthly | 35.49% | 1.271 | -51.99% | 0.683 | -15.76% | 5.04 pp/yr | 0.45% | 18.2x |
| 1.40 | 9.5% | daily | 35.78% | 1.291 | -49.60% | 0.721 | -15.43% | 5.14 pp/yr | 1.65% | 18.6x |
| **1.40** | **12%** | **monthly** | **34.19%** | **1.234** | **-52.75%** | **0.648** | **-16.59%** | **6.34 pp/yr** | **0.45%** | **16.6x** |
| 1.40 | 12% | daily | 34.46% | 1.254 | -50.36% | 0.684 | -16.24% | 6.47 pp/yr | 1.65% | 16.9x |

"Financing drag" is the CAGR of the identical path at a zero funding rate minus
the CAGR at the stated rate, so it prices the loan and nothing else. Resize cost
is cumulative over the 9.6 years as a fraction of contemporaneous NAV.

### 2.3 The ladder on the pinned books

Same mechanics, the two hindsight-pinned curves. Abridged to the 12% rows;
`outputs/wf_leverage_ladder/ladder.csv` holds all 52 cells.

| curve | L | cadence | CAGR | Sharpe | MaxDD | Calmar | worst yr | ₹1 → |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| `pinned_n8` 30.83% | 1.00 | — | 30.83% | 1.480 | -38.52% | 0.800 | -0.97% | 13.0x |
| | 1.15 | monthly | 33.24% | 1.392 | -45.58% | 0.729 | -3.23% | 15.5x |
| | 1.25 | monthly | 34.78% | 1.344 | -50.04% | 0.695 | -4.77% | 17.3x |
| | 1.40 | monthly | 36.99% | 1.283 | -56.35% | 0.656 | -7.12% | 20.2x |
| `pinned_n5` 32.61% | 1.00 | — | 32.61% | 1.421 | -43.21% | 0.755 | -13.60% | 14.8x |
| | 1.15 | monthly | 35.20% | 1.342 | -50.59% | 0.696 | -17.53% | 17.9x |
| | 1.25 | monthly | 36.85% | 1.299 | -55.30% | 0.666 | -20.14% | 20.0x |
| | 1.40 | monthly | 39.18% | 1.244 | -61.99% | 0.632 | -24.04% | 23.5x |

### 2.4 What the ladder actually does to the shape of the book

Sharpe falls monotonically with L in every column — 1.438 → 1.234 at 12% funding
— which is the whole content of the exercise. Leverage buys CAGR at a fixed
exchange rate and sells risk-adjusted quality to pay for it. **Calmar falls from
0.811 to 0.648.** Nobody should read a levered row as an improvement; it is a
different point on a line the investor is choosing where to stand.

Per calendar year, blind book, monthly reset, 12% funding:

| year | L=1.00 | L=1.15 | L=1.25 | L=1.40 |
|---|---:|---:|---:|---:|
| 2017 | 44.39 | 49.74 | 53.38 | 58.98 |
| 2018 | **-8.39** | **-11.48** | **-13.53** | **-16.59** |
| 2019 | 7.58 | 6.49 | 5.71 | 4.44 |
| 2020 | 35.96 | 38.23 | 39.48 | 40.95 |
| 2021 | 91.75 | 106.66 | 117.08 | 133.48 |
| 2022 | 16.57 | 16.52 | 16.38 | 16.04 |
| 2023 | 47.00 | 52.64 | 56.46 | 62.29 |
| 2024 | 41.48 | 46.06 | 49.13 | 53.79 |
| 2025 | 15.54 | 15.78 | 15.90 | 16.04 |
| 2026 (to Jul) | 8.74 | 8.76 | 8.73 | 8.62 |

Note 2019, 2022, 2025 and 2026: in a year that returns roughly the funding rate,
leverage adds nothing or costs a little. **The gain is concentrated in exactly
the years the unlevered book already won**, and 2021 alone goes from +91.75% to
+133.48%. This is the same concentration `ALPHA_SLEEVES_REPORT.md` identified in
the underlying book, amplified: dropping 2021 takes the unlevered nine-year CAGR
to 23.04%, and leverage magnifies that dependence rather than diluting it.

### 2.5 Monthly versus daily reset

`LEAP_VOLTARGET_REPORT.md` closed with "never reset exposure monthly", worth
8-11 points of drawdown there. **That finding does not transfer to constant
leverage, and the reason is that it was never about the calendar.** The dynamic
rule's monthly cadence was bad because it froze a *stale volatility estimate*
through the two worst weeks of COVID. A constant ladder has no estimate to go
stale, so the cadence gap here is much smaller and runs the other way in cost:

| L | monthly CAGR | monthly MaxDD | daily CAGR | daily MaxDD | daily resize bill |
|---:|---:|---:|---:|---:|---:|
| 1.15 | 30.98% | -42.00% | 31.06% | -41.19% | 0.51% |
| 1.25 | 32.31% | -46.42% | 32.45% | -45.01% | 0.92% |
| 1.40 | 34.19% | -52.75% | 34.46% | -50.36% | 1.65% |

Daily is slightly better on **both** axes: +0.27 pp of CAGR and 2.4 points less
drawdown at L=1.40, after paying 3.7x the resize bill. The mechanism is
arithmetic — daily reset turnover is `L(L-1)|r|` per session, which is small, and
pinning `L_eff` removes the drift that compounds a monthly-reset book deeper into
a crash. Monthly's advantage is only that it is 1.2 points cheaper in cumulative
resize cost over 9.6 years, which the drift more than gives back. **Neither is
selected here**; the difference is inside a tenth of a point of CAGR and both are
reported so an implementer can pick on operational grounds.

---

## 3. Study B — the convergence-pin protocol

### 3.1 The rule, stated before the run

Written into the docstring of `wf_convergence_pin.py` before the first
execution, and unmodified since:

> Walk forward exactly as the house protocol does. Track the sequence of cells
> the search has chosen. Once the search has chosen the **same cell in k
> consecutive folds**, lock that cell for every remaining fold and stop
> searching. Run k at 2, 3 and 4; report all three; select none.

This is a legitimately blind rule. The pin fires on fold `j+1` using only the
choices from folds `j-k+1 .. j`, and each of those was made on training data that
closed before its own fold opened. No out-of-sample return enters the decision.

### 3.2 Results

| protocol | CAGR | Sharpe | MaxDD | Calmar | cells held | folds up | mean fold diff vs searched | t |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| searched (the bar) | 28.89% | 1.438 | -35.64% | 0.811 | 2 | 9/10 | — | — |
| **pin k=2** | **20.57%** | **1.208** | **-38.14%** | **0.539** | 1 | 8/10 | **-7.96 pp** | **-2.88** |
| **pin k=3** | **28.89%** | **1.438** | **-35.64%** | **0.811** | 2 | 9/10 | **0.00 pp** | — |
| **pin k=4** | **28.89%** | **1.438** | **-35.64%** | **0.811** | 2 | 9/10 | **0.00 pp** | — |
| hindsight pin `n8, median` | 30.83% | 1.480 | -38.52% | 0.800 | 1 | 9/10 | +1.71 pp | 1.48 |

### 3.3 Why it captures nothing, and why that was predictable

The search's actual verdicts are:

```
fold    1     2     3    4    5    6    7    8    9   10
cell   n25   n25   n8   n8   n8   n8   n8   n8   n8   n8
```

At **k=3** the first three-in-a-row completes at fold 5, so the pin locks `n8`
from fold 6 — which is what the search was going to choose anyway. At **k=4** it
locks from fold 7, same answer. The protocol therefore holds an identical book in
all ten folds and the curves are byte-identical, not merely close.

At **k=2** the first two-in-a-row completes at fold 2, on `n25_median`, and the
rule locks the *wrong* cell for eight straight folds. It costs 8.3 points of
CAGR at t = -2.88, the only statistically significant result in this section.

**The structural point is worth more than the numbers.** The searched book's
entire loss against the hindsight pin lives in folds 1 and 2 — 44.39 vs 54.11 and
-8.39 vs -0.97, together the whole 1.94-point gap. Those are precisely the folds
in which no convergence rule can have any history to read. A pin that fires early
enough to fix them is a pin that fires on two observations, and that is `k=2`,
which is worse than not pinning at all. **The 30.83% is not a number a
declared protocol can reach. It is available only to someone who already knows
how the folds came out.**

This is the twelfth instance of `results/record/STORY.md` §8 law 2 and the first one that shows
the law's teeth from the other side: it is not just that a good cell in a grid is
not a protocol that can find it — it is that for some good cells, *no* blind
protocol exists.

---

## 4. Study C — top-5 concentration

### 4.1 It was never in the grid

`wf_csmom_variants.FAMILIES['mom_lowvol'].default_grid` is
`top_n=8,15,25;vol_split=median,tercile`. **`top_n=5` has never been offered to
the search in any run on the leaderboard.** The champion's own width was the
narrowest cell the selector was ever allowed to consider, so "the search prefers
narrow books" had never been tested against anything narrower than eight names.

### 4.2 Added and run blind: rejected in all ten folds

The grid was extended to `top_n=5,8,15,25` and re-walked. Train Sharpe by fold,
`vol_split=median` cells only:

| fold | n5 | n8 | n15 | n25 | chosen |
|---:|---:|---:|---:|---:|---|
| 1 | 0.987 | 1.494 | 1.539 | **1.605** | n25 |
| 2 | 1.412 | 1.957 | 2.011 | **2.065** | n25 |
| 3 | 1.033 | **1.586** | 1.434 | 1.492 | n8 |
| 4 | 1.118 | **1.468** | 1.351 | 1.399 | n8 |
| 5 | 1.057 | **1.398** | 1.287 | 1.200 | n8 |
| 6 | 1.294 | **1.612** | 1.485 | 1.482 | n8 |
| 7 | 1.243 | **1.532** | 1.356 | 1.331 | n8 |
| 8 | 1.310 | **1.617** | 1.492 | 1.471 | n8 |
| 9 | 1.440 | **1.656** | 1.549 | 1.473 | n8 |
| 10 | 1.381 | **1.548** | 1.416 | 1.347 | n8 |

`n5_median` is the **lowest-scoring median cell in nine of the ten folds** (in
fold 10 it edges past `n25`), and it never comes within **0.167 of Sharpe** of
the cell the search actually chose — the gap runs from 0.167 in fold 10 to 0.653
in fold 2. The extended-grid blind walk-forward is
therefore identical to the published one: **28.89% / 1.438 / -35.64%.** Adding
top-5 to the grid changes nothing a blind protocol does.

### 4.3 Pinned by hindsight: 32.61%, and why it should not be believed

| book | selection | CAGR | Sharpe | MaxDD | Calmar | 2018 |
|---|---|---:|---:|---:|---:|---:|
| `n5_median` pinned | hindsight | **32.61%** | 1.421 | **-43.21%** | 0.755 | -13.60% |
| `n8_median` pinned | hindsight | 30.83% | **1.480** | -38.52% | **0.800** | -0.97% |
| searched | blind | 28.89% | 1.438 | -35.64% | 0.811 | -8.39% |

32.61% is the highest unlevered CAGR any pure-equity book in this repository has
produced on the blind window. Three reasons it is a worse number than it looks:

1. **It is not significant.** Paired against the searched book's own ten folds
   the mean difference is +3.95 pp at **t = 1.00**. Ten observations, one of
   which (2024: +74.56% against +41.48%) supplies most of the mean.
2. **It loses badly outside the blind window.** Over 2014-2016 — the three years
   the blind window never sees, and the only genuinely independent evidence
   available — `n5_median` returns **20.49% at Sharpe 0.99**, against
   `n8_median`'s **30.84% at Sharpe 1.49**. Over the full 2014-2026 span
   `n5_median` returns 30.93% and `n8_median` 31.50%. **The top-5 book wins only
   inside the window that was used to notice it.**
3. **Its pin is weaker than top-8's.** The `n8` pin is at least the cell ten
   folds converged on and the hindsight winner. The `n5` pin is a cell the search
   rejected unanimously, picked purely because its out-of-sample curve came out
   high. That is not a thinner form of the same sin; it is a different and larger
   one.

It is reported because the brief asked for it and because suppressing it would be
worse. It should not go on the leaderboard, and it is carried through §5 only as
a labelled upper bound.

---

## 5. The combination, and the honest ceiling

The brief asked for Study A's mechanics on Study B's **best declared-protocol
curve**. That curve is `pin3` — and `pin3` is the searched book, so the
combination row is the §2.2 table. Stating it plainly rather than dressing it up:
**the declared protocol contributed zero, so the headline candidate is leverage
on the ordinary blind book.**

### The three ceilings

| rules | best CAGR | Sharpe | MaxDD | margin-call exposure |
|---|---:|---:|---:|---|
| **(a) fully blind** | **28.89%** | 1.438 | -35.64% | none — no borrowing |
| **(b) declared protocol** (convergence pin, k=3 or 4) | **28.89%** | 1.438 | -35.64% | none — the pin adds nothing |
| **(c) blind book + constant leverage, 12% MTF** | **32.31%** at L=1.25 | 1.297 | -46.42% | never breached; 0 days within 10 pp of either line |
| | **34.19%** at L=1.40 | 1.234 | **-52.75%** | never breached; **3 days** within 10 pp of the 50% line |
| *(c') at 9.5% best-case funding* | *33.11%* at L=1.25 | *1.323* | *-45.89%* | *as above* |
| | *35.49%* at L=1.40 | *1.271* | *-51.99%* | *as above* |
| *(d) hindsight-pinned books + leverage — **not blind***| *36.99%* (`n8`, L=1.40, 12%) | *1.283* | *-56.35%* | *3 days within 10 pp of the 50% line* |
| | *39.18%* (`n5`, L=1.40, 12%) | *1.244* | *-61.99%* | *5 days within 10 pp of the 50% line* |

**The 33-35% target is reachable under (c) and only under (c).** At typical MTF
funding it needs L between 1.25 and 1.40 and it costs a drawdown between -46% and
-53%. At best-case 9.5% funding, L=1.25 already clears 33%.

---

## 6. Failure modes, quantified

### 6.1 The drawdown is the price, and it is paid in full

The unlevered book's -35.64% becomes **-46.42% at L=1.25 and -52.75% at L=1.40**.
All three trough on the same day, **2020-03-23**. An investor holding the L=1.40
book through COVID watched more than half the account disappear, and the year
still finished +40.95% — which is exactly the psychological trap, because
surviving it required doing nothing at the moment doing nothing felt insane.

2018 is the cleaner warning: a -8.39% year becomes **-16.59%**, and 2019 then
returns +4.44% instead of +7.58%. Two consecutive years of the levered book
underperforming a fixed deposit, back to back, with the loan still accruing.

### 6.2 Margin calls: not breached, and closer than the drawdown suggests

The assumption stated up front: **forced deleveraging when the equity cushion
(NAV ÷ gross assets) falls below 25%**. A second and much more binding line is
reported alongside — **50%**, SEBI's minimum margin for Group-I securities under
the MTF framework, which is where a broker actually calls rather than where the
position is unrecoverable.

Because the loan is fixed only *between* resets, what governs a call is the book's
loss **since the last reset**, not its peak-to-trough drawdown:

| L | book loss to reach 50% cushion | to reach 25% cushion | worst observed intra-reset loss (monthly) | min cushion reached | days within 10 pp of 50% | days within 10 pp of 25% |
|---:|---:|---:|---:|---:|---:|---:|
| 1.15 | -73.9% | -82.6% | -31.4% | 80.9% | 0 | 0 |
| 1.25 | -60.0% | -73.3% | -31.4% | 70.7% | 0 | 0 |
| 1.40 | **-42.9%** | -61.9% | **-31.4%** | **58.1%** | **3** | 0 |

**Neither line is ever breached at any rung of this ladder.** The 25% assumption
turns out to be nearly vacuous at L ≤ 1.40: it would require the book to lose
62% inside a single month. Reporting only that line would have made the study
look safer than it is, which is why the 50% line is here.

Two things make this less comforting than the zeros suggest:

- **The monthly reset is itself the safety mechanism, and it works by selling at
  the bottom.** Each reset re-strikes the loan at `(L-1) x NAV` on the *reduced*
  NAV, so a multi-month collapse is deleveraged in monthly steps and the cushion
  keeps recovering. That is why a -52.75% peak-to-trough coexists with a 58.1%
  minimum cushion. The account is protected from the broker precisely by
  realising losses into weakness — the mechanism `LEAP_VOLTARGET_REPORT.md`
  condemned when a volatility rule did it deliberately. Here it is not a choice;
  it is what monthly resetting *is*.
- **There is very little headroom above the top rung.** Solving the cushion
  identity against the worst intra-reset loss actually observed (-31.4%, the
  window containing 2020-03-23): a broker call at the 50% line arrives at
  **L = 1.52**, and forced deleveraging at the 25% line at **L = 2.06**. The
  ladder's top rung is 1.40. **One crash of the size this decade already
  produced, at a leverage 8.7% above the top rung tested, triggers a margin
  call.** At L=1.40 the book spent 182 sessions below a 70% cushion.

At daily reset the exposure is much lower — worst intra-reset loss is only
-13.07%, and the call leverage rises to 1.77 — because the loan is re-struck
every session. Another reason not to run this monthly if it is run at all.

### 6.3 What is not modelled

- **Forced liquidation is modelled as a flag, not as an event.** No cell breached,
  so nothing had to be simulated. If a future path did breach, the reported CAGR
  would be meaningless: the account would be liquidated at the bottom and the
  compounding would stop. The ladder is only valid *because* it never breaches.
- **MTF eligibility is assumed, not checked.** Brokers publish per-scrip MTF
  lists with per-scrip haircuts, and a 5-to-8-name book of small and mid caps is
  exactly the kind of book that finds names ineligible or haircut punitively. A
  flat 9.5%/12% on 100% of the book is optimistic. This is the single largest
  un-modelled cost in the study.
- **The funding rate is constant.** MTF rates move with the policy rate; the
  window contains a repo cycle from 6.5% to 4.0% and back to 6.5%. A constant
  rate is a mid-cycle approximation in both directions.
- **One crash, one window.** Every margin conclusion rests on March 2020 being
  the worst intra-month loss in the sample. It is a nine-and-a-half-year sample
  with one crash in it.
- **`worst_year` is a calendar-year figure**, so a drawdown straddling a New Year
  is under-reported by it. The MaxDD column is the one to read for that.

---

## 7. Verdict

**Under fully blind rules the number is 28.89% and none of the three levers
moved it.** The convergence pin reproduces it exactly at k=3 and k=4 and damages
it at k=2. Adding top-5 to the grid changes nothing because the blind search
rejects it unanimously. That is now the fourth consecutive study — six alpha
sleeves, ML allocation, universe widening, and these three — in which the blind
ceiling has not moved.

**Under declared-protocol rules the number is also 28.89%**, and the finding is
that the 30.83% hindsight pin is *structurally* unreachable: the searched book's
entire deficit sits in the two folds before any convergence rule can have
history.

**With leverage the target range is reached, and the trade is legible.** L=1.25
at 12% funding gives 32.31% for a -46.4% drawdown; L=1.40 gives 34.19% for
-52.75%. At 9.5% funding both improve by roughly 0.8 to 1.3 points. Sharpe falls
from 1.44 to between 1.23 and 1.30 across the range, Calmar from 0.81 to 0.65.
Nothing is created — the ladder is a straight line and the investor chooses a
point on it.

**The recommendation is L=1.25 or nothing.** It clears 32-33%, keeps the
drawdown under 47%, never comes within 10 points of a margin line even in COVID,
and sits **0.27 of leverage** below the 1.52 at which a repeat of March 2020
would trigger a broker call. L=1.40 buys 1.9 more points of CAGR for 6.3 more
points of drawdown and cuts that gap to **0.12**, which is not a margin of safety on a
book whose worst month was -22.5%. And all of it is conditional on a levered
holder actually sitting through a -46% account, which is the assumption the
arithmetic cannot check.

---

## 8. Reproduce

```bash
cd backtest
python3 -m pytest tests/test_wf_leverage_ladder.py -q     # 16 pinned financing tests

python3 studies/wf_convergence_pin.py --out outputs/wf_convergence_pin        # ~50s
python3 studies/wf_leverage_ladder.py --out outputs/wf_leverage_ladder \
  --curve "declared_pin3_28.89=outputs/wf_convergence_pin/narrow_pin3/equity_curve.csv" \
  --curve "hindsight_n5_median_32.61=outputs/wf_convergence_pin/pinned_n5_median/equity_curve.csv"
```

`outputs/wf_convergence_pin/` holds one directory per protocol with its
`equity_curve.csv` and `summary.json`, plus `protocols.json` (every cell's train
Sharpe in every fold, full-period and 2014-2016 metrics) and
`full_period_curves/`. `outputs/wf_leverage_ladder/` holds `ladder.csv` (all 52
cells) and `ladder.json` (adds per-cell calendar-year returns).

### Tests

Sixteen, all passing. The financing arithmetic is pinned against closed forms
written before the loop was allowed to answer: three sessions of drift at L=1.25
under 12% funding against `L·P·∏(1+r) − (L−1)·P·(1+f/252)³`; the same three with
a month-end reset landing on the third, where the resize is charged to NAV before
the loan is re-struck; a flat book held a year against `(1 − (L−1)f/252)²⁵²`.
Two structural checks carry the rest: at L=1.0 the ladder returns the input curve
to within 1e-14 with zero financing and zero resize, and at daily cadence it
agrees with the separately published `leap_voltarget.voltarget.lever` to 1e-12.
The wipe-out guard raises rather than compounding a negative NAV.
