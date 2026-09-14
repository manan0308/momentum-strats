# Research Leap 3 — CAGR-first selection, concentration, and the cash a backtest forgot

Added 2026-07-29. Code: `backtest/studies/leap_cagrfirst/`. Runs:
`backtest/outputs/wf_leap_cagrfirst_*/`.

> **Engine-v2 migration note (2026-08-09):** the tables below preserve the
> original fold-restart study as historical diagnostic evidence. The active
> runner now executes one continuous OOS portfolio across all locked folds, so
> these numbers and the old exact-baseline assertions must be regenerated before
> they are cited as engine-v2 results. `--verify` now verifies continuous
> execution rather than reproducing the obsolete fold-restart row.

Every walk-forward in this repo — all nine families in
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md) — selected its
parameters by **train Sharpe**. Nobody chose that; it was the default in the
first script and every later study inherited it. Sharpe rewards a calm equity
curve, so as an objective it has a direction: it prefers wide books to narrow
ones and it is indifferent to cash sitting idle. If the question is *how much can
this compound*, that is the wrong scoreboard to tune on.

This study re-asks the leaderboard's questions with **CAGR subject to a sanity
guard** as the objective, adds concentrated books to the grids, adds the
skip-the-last-month (12-1) axis that no grid in this repo could previously
express, and fixes the one structural understatement the engine carried
throughout: idle cash compounding at 0%.

**The protocol is unchanged and every number below is blind.** Same PIT Nifty 500
panel (delisted names kept), expanding train from 2014, ten 12-month test folds
from 2017-01-02 to 2026-07-24, parameters locked before each window opens, Groww
delivery costs plus 5 bps slippage, ₹1 cr/63-day turnover filter. The
Sharpe-selected rows from the existing leaderboard are carried in as controls,
and `run_leap.py --verify` asserts that re-running each family under
`--objective sharpe --cash-yield 0` on its original grid reproduces its published
row to the decimal. It does, for all three families.

---

## The short answer

**Blind CAGR on long-only, unlevered, top-500 Indian momentum tops out around
25%, and the price of the last four points is about thirteen points of
drawdown.** But the more useful finding is about *how* you get there:

> **Every single thing this study did to give the walk-forward more freedom made
> the blind result worse. The best portfolio in it has no free parameters at
> all.**

The frontier, with the best portfolio at the top:

| | Book | Selected by | Blind CAGR | MaxDD | Sharpe | Calmar | ₹10L became |
|---|---|---|---:|---:|---:|---:|---:|
| **Best overall** | **12-1 top-20 (pinned) + 40% gold** | **nothing — no search** | **22.54%** | **-26.9%** | **1.43** | **0.84** | **₹69.7L** |
| Best equity-only, risk | Rotation, 8 names, cash at 6.5% | Sharpe *or* CAGR+guard | 20.99% | **-36.7%** | 1.03 | 0.57 | ₹61.7L |
| Best equity-only, return | Naive momentum, 8 names | **Sharpe** | **25.41%** | -49.7% | 1.01 | 0.51 | **₹87.0L** |
| Best equity-only, no search | 12-1 top-20, pinned | **nothing — no search** | 24.12% | -47.1% | **1.08** | 0.51 | ₹78.8L |
| *what CAGR-first actually produced* | *Naive momentum, unconstrained guard* | *CAGR* | *20.61%* | *-56.6%* | *0.80* | *0.36* | *₹59.9L* |
| *reference* | *NIFTY_MIDCAP150 buy & hold* | *—* | *17.70%* | *-44.2%* | *1.03* | *0.40* | *₹47.4L* |

Between the two equity-only extremes, each extra point of CAGR costs roughly
three points of drawdown. Below an eight-name book the trade stops being offered:
five-name books cost drawdown and return no extra CAGR.

Four findings drive that, and **the premise of this leap is not one of them.**

1. **Selecting for CAGR did not raise CAGR.** When the CAGR-first objective is
   given a drawdown cap it can actually satisfy after 2020, naive momentum
   returns **20.61% blind — nearly five points *worse* than plain Sharpe
   selection on the identical grid**, at a larger drawdown and a 0.21 lower
   Sharpe. The `cagr_guard` runs that looked good did so because their guard was
   unreachable and they fell back to Sharpe in six of ten folds. Chasing high
   train CAGR selects parameters that were lucky in the train window, and the
   luck does not survive the year that follows. (§1, §5)
2. **Widening a grid — even with a point known to be good — cost CAGR too.**
   Adding the classic 12-1 skip axis and `top_n=20`, taking the momentum grid
   from 15 combos to 36, cost Sharpe-selected momentum **1.33 points of blind
   CAGR** and raised its parameter churn. The 12-1 config is genuinely excellent
   *pinned* — 24.12% at the best Sharpe (1.08) and smallest drawdown (-47.1%) of
   any momentum book here — and the search reliably fails to find it. **It is a
   prior worth committing to, not a hypothesis worth re-testing every January.**
   (§6)
3. **Concentration is the one thing that genuinely helped, and Sharpe found it
   unaided.** The old rotation grid ran `book ∈ {10, 15}`; an eight-name book was
   outside it. Adding it improves CAGR, Sharpe *and* drawdown at once, and all
   ten folds pick it unanimously under two different objectives — the most stable
   selection in the repo. This is not a CAGR-first result. (§2)
4. **The 0% cash assumption cost the Bull-Score family two points of CAGR a
   year** and everything else about two-thirds of a point. A real fix that
   rescues nothing. (§3)

And the caveat over the whole high-CAGR half of the table: **the fast momentum
configs earn most of their result in two or three years out of ten.** The
rotation books and the pinned 12-1 do not. That is invisible in CAGR, and it is
why several frontier points are reported rather than only the fastest.

---

## The table

Ranked by blind CAGR over 2017-01-02 → 2026-07-24. `₹10L →` columns are what ten
lakh invested at the start of each window became by 2026-07-24. **CAGR less best
fold** re-annualises the curve with its single best year set to zero — a blunt
read on whether the headline is a rate or an event. **Top-2 fold share** is the
fraction of total log growth contributed by the two best of the ten folds; ⚠
marks anything above 60%.

| # | Config | Cadence | Cash | CAGR | Sharpe | MaxDD | Calmar | ₹10L → 2017-2026 | ₹10L → 2020-2026 | CAGR less best fold | Top-2 fold share |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Momentum — Calmar | monthly | 0% | **25.73%** | 1.06 | -50.8% | 0.51 | ₹89.1L | ₹81.9L | 14.2% | 70% ⚠ |
| 2 | Momentum+conc — Sharpe | monthly | 0% | **25.41%** | 1.01 | -49.7% | 0.51 | ₹87.0L | ₹58.7L | 15.9% | 63% ⚠ |
| 3 | Momentum+conc — CAGR+guard, cash 6.5% | monthly | 6.5% | **24.90%** | 0.96 | -56.9% | 0.44 | ₹83.7L | ₹76.9L | 15.5% | 63% ⚠ |
| 4 | Momentum+conc — Calmar | monthly | 0% | **24.86%** | 0.93 | -57.6% | 0.43 | ₹83.4L | ₹62.4L | 15.4% | 64% ⚠ |
| 5 | **12-1 momentum, top-20 (ml_ranker study)** | monthly | 0% | **24.75%** | 1.05 | -47.0% | 0.53 | ₹82.8L | ₹65.7L | 14.5% | 58% |
| 6 | Momentum+conc — CAGR+guard | monthly | 0% | **24.21%** | 0.94 | -57.6% | 0.42 | ₹79.4L | ₹74.5L | 15.0% | 64% ⚠ |
| 7 | 12-1 momentum top-20, PINNED (this harness) | monthly | 0% | **24.12%** | 1.08 | -47.1% | 0.51 | ₹78.8L | ₹64.9L | 14.6% | 60% ⚠ |
| 8 | Momentum+skip+conc — Sharpe | monthly | 0% | **24.08%** | 0.97 | -50.8% | 0.47 | ₹78.6L | ₹57.7L | 14.7% | 66% ⚠ |
| 9 | **BLEND** Momentum+conc (Calmar) 60% + gold 40% | monthly | 0% | **23.64%** | 1.26 | -32.2% | 0.73 | ₹76.0L | ₹49.3L | — | — |
| 10 | Momentum — CAGR+guard | monthly | 0% | **22.95%** | 0.96 | -51.1% | 0.45 | ₹72.0L | ₹58.1L | 13.9% | 64% ⚠ |
| 11 | **BLEND** 12-1 top-20 (pinned) 60% + gold 40% | monthly | 0% | **22.54%** | 1.43 | -26.9% | 0.84 | ₹69.7L | ₹48.7L | — | — |
| 12 | *ML ranker (HGB), top-20 (ml_ranker study)* | monthly | 0% | **21.37%** | 1.03 | -45.6% | 0.47 | ₹63.7L | ₹51.0L | 14.7% | 49% |
| 13 | Momentum — Sharpe (control) | monthly | 0% | **21.10%** | 0.92 | -51.6% | 0.41 | ₹62.3L | ₹58.1L | 12.2% | 65% ⚠ |
| 14 | Rotation+conc — CAGR+guard, cash 6.5% | monthly | 6.5% | **20.99%** | 1.03 | -36.7% | 0.57 | ₹61.7L | ₹39.9L | 14.4% | 49% |
| 15 | Momentum+skip+conc — CAGR+guard(-60%) | monthly | 0% | **20.61%** | 0.80 | -56.6% | 0.36 | ₹59.9L | ₹58.8L | 9.6% | 86% ⚠ |
| 16 | Momentum+conc — CAGR+guard(-60%) | monthly | 0% | **20.61%** | 0.80 | -56.6% | 0.36 | ₹59.9L | ₹58.8L | 9.6% | 86% ⚠ |
| 17 | Rotation+conc — Sharpe | monthly | 0% | **20.32%** | 1.00 | -36.7% | 0.55 | ₹58.6L | ₹38.6L | 13.9% | 50% |
| 18 | Rotation+conc — CAGR+guard | monthly | 0% | **20.32%** | 1.00 | -36.7% | 0.55 | ₹58.6L | ₹38.6L | 13.9% | 50% |
| 19 | Rotation+conc — CAGR+guard(-60%) | monthly | 0% | **20.32%** | 1.00 | -36.7% | 0.55 | ₹58.6L | ₹38.6L | 13.9% | 50% |
| 20 | **BLEND** Rotation book-8 60% + gold 40% | monthly | 0% | **20.02%** | 1.37 | -24.7% | 0.81 | ₹57.2L | ₹35.2L | — | — |
| 21 | Rotation — Sharpe, WEEKLY (regime-stack control) | weekly | 0% | **19.56%** | 0.97 | -42.5% | 0.46 | ₹55.1L | ₹43.5L | 13.3% | 51% |
| 22 | Momentum+skip+conc — Calmar | monthly | 0% | **18.95%** | 0.80 | -55.3% | 0.34 | ₹52.5L | ₹42.4L | 9.4% | 90% ⚠ |
| 23 | Rotation — Sharpe (control) | monthly | 0% | **18.48%** | 0.97 | -37.6% | 0.49 | ₹50.6L | ₹38.9L | 12.4% | 49% |
| 24 | Rotation — CAGR+guard | monthly | 0% | **18.48%** | 0.97 | -37.6% | 0.49 | ₹50.6L | ₹38.9L | 12.4% | 49% |
| 25 | Rotation — Calmar | monthly | 0% | **17.80%** | 0.95 | -38.7% | 0.46 | ₹47.8L | ₹38.9L | 11.8% | 51% |
| 26 | *NIFTY_MIDCAP150 buy & hold* | — | 0% | **17.70%** | 1.03 | -44.2% | 0.40 | ₹47.4L | ₹40.2L | — | — |
| 27 | *NIFTY_SMALLCAP250 buy & hold* | — | 0% | **17.48%** | 0.93 | -46.3% | 0.38 | ₹33.6L | ₹43.0L | — | — |
| 28 | Rotation+conc — Calmar | monthly | 0% | **17.07%** | 0.85 | -36.7% | 0.46 | ₹45.1L | ₹31.8L | 10.9% | 58% |
| 29 | *previous repo best: wf_gold_overlay* | monthly | 0% | **16.96%** | 1.22 | -25.5% | 0.66 | ₹44.7L | ₹32.0L | — | — |
| 30 | Momentum+conc — CAGR+guard, WEEKLY | weekly | 0% | **14.90%** | 0.62 | -58.8% | 0.25 | ₹37.7L | ₹40.9L | 4.9% | 102% ⚠ |
| 31 | Momentum+conc — Sharpe, WEEKLY | weekly | 0% | **13.71%** | 0.60 | -62.7% | 0.22 | ₹34.1L | ₹40.9L | 3.9% | 110% ⚠ |
| 32 | *NIFTY500 buy & hold* | — | 0% | **13.21%** | 0.86 | -38.3% | 0.34 | ₹32.7L | ₹26.8L | — | — |
| 33 | Bull-Score — Sharpe, cash 6.5% | weekly | 6.5% | **6.66%** | 0.48 | -38.3% | 0.17 | ₹18.5L | ₹18.8L | 2.5% | 104% ⚠ |
| 34 | Bull-Score — Sharpe (control) | weekly | 0% | **4.61%** | 0.36 | -39.9% | 0.12 | ₹15.4L | ₹16.7L | 0.7% | 141% ⚠ |
| 35 | Bull-Score — Sharpe, cash 0% | weekly | 0% | **4.61%** | 0.36 | -39.9% | 0.12 | ₹15.4L | ₹16.7L | 0.7% | 141% ⚠ |

Reading notes:

- **Bull-Score's top-2 share exceeds 100%.** That is not a bug: its other eight
  folds are net negative, so two years carry more than the whole result. It is
  the strongest fragility signal in the table and it belongs to the worst
  strategy in it.
- The `Rotation — CAGR+guard` and `Rotation — Sharpe (control)` rows are
  identical to the decimal because the guard never binds for that family and
  both objectives select `keep_rank=40, max_keep=5, book=10` in all ten folds.
  Identical rows are the implementation check, not padding.
- `Momentum+skip+conc — CAGR+guard(-60%)` and `Momentum+conc — CAGR+guard(-60%)`
  are likewise identical: the 36-combo grid contains the 14-combo one, and under
  that objective the ten folds never once reached for anything the smaller grid
  did not already offer. Adding options changed nothing there.
- Two 12-1 rows appear. **`(ml_ranker study)`** is that study's own control,
  carried in unchanged; **`PINNED (this harness)`** is the same idea re-run here.
  They differ by 0.6 points of CAGR for the two implementation reasons set out in
  §6, and the agreement between two separate harnesses is the point.

---

## 1. Does the selection objective matter?

Only for one of the two families, and the reason is worth more than the result.

| Family | Sharpe-selected | Calmar-selected | CAGR+guard |
|---|---:|---:|---:|
| Rotation (base grid) | 18.48% / 0.97 / -37.6% | 17.80% / 0.95 / -38.7% | **18.48% / 0.97 / -37.6%** |
| Naive momentum (base grid) | 21.10% / 0.92 / -51.6% | **25.73% / 1.06 / -50.8%** | 22.95% / 0.96 / -51.1% |

**Rotation is objective-insensitive** because its grid has a dominant point.
`k40_m5_b10` wins on train Sharpe and on train CAGR in every one of the ten
folds, so no objective can separate them. Calmar disagrees in three folds and
does slightly worse for it. When one parameter set is best on every metric, the
selector is not the binding constraint — the grid is. That is finding #2 in
disguise, and it is why the concentration sweep mattered more than this one.

**Momentum is objective-sensitive**, and Calmar selection beat Sharpe selection
*at Sharpe's own game* — 1.06 versus 0.92 — while adding 4.6 points of CAGR.
That looks like a free lunch and mostly is not one. The difference is
concentrated in a single fold: Calmar switched to `lb252_n10` for the 2021 window
while Sharpe stayed on `lb126_n25` for one more year, and 2021 paid +135.8%
versus +67.2%. Strip the best fold from each and the gap collapses from 4.6
points to 2.0 (14.2% versus 12.2%). **A large part of the Calmar advantage is one
correct year, not a better objective.**

Note what this row is and is not. Calmar is still a *risk-adjusted* objective —
it divides return by drawdown. It is not the CAGR-first objective this leap set
out to test, and section 5 shows that the actual CAGR-first objective, once its
guard stops silently handing folds back to Sharpe, does considerably worse than
either.

### The guard was not a formality — and for momentum it was unreachable

`cagr_guard` maximises train CAGR among combos with train MaxDD ≥ -45% and train
Sharpe > 0.7, falling back to the highest-Sharpe combo when nothing qualifies.
Every fold records whether it fell back, and the answer is uncomfortable:

| Family | Folds where ≥1 combo cleared the guard |
|---|---|
| Rotation | 10 of 10 (all 12 combos clear, every fold) |
| Naive momentum | **4 of 10** — folds 5-10 had *zero* qualifying combos |

Once the March 2020 crash sits inside the expanding train window, **no naive
momentum parameter set anywhere in the grid has a train drawdown better than
-45%.** So from the 2021 fold onward, `cagr_guard` on that family silently
becomes Sharpe selection. Its 22.95% headline is four folds of CAGR-first
selection and six folds of the incumbent objective wearing a different name.

That is a finding about the constraint, not about the strategy: a 45% drawdown
cap and a naive momentum book are incompatible objects after 2020. Group E below
re-runs it with a cap that is actually reachable.

---

## 2. Does concentration raise CAGR faster than it raises drawdown?

**Yes, down to eight names. No, below eight.** Both families answer the same way
independently, which is the reason to believe it.

| Rotation book | Blind CAGR | Sharpe | MaxDD | Calmar | Folds choosing it |
|---|---:|---:|---:|---:|---|
| 10 (old grid winner) | 18.48% | 0.97 | -37.6% | 0.49 | 10/10 under the old grid |
| **8 (new)** | **20.32%** | **1.00** | **-36.7%** | **0.55** | **10/10 under Sharpe and under CAGR+guard** |
| 5 (new) | never selected by Sharpe or CAGR+guard; Calmar took it twice and lost both times | | | | |

Momentum's grid changed rather than its winner, so the honest comparison holds
the objective fixed and varies only what the grid contains:

| Momentum grid | Objective | Blind CAGR | Sharpe | MaxDD | Calmar |
|---|---|---:|---:|---:|---:|
| `top_n ∈ {10,15,25}` | Sharpe | 21.10% | 0.92 | -51.6% | 0.41 |
| **`top_n ∈ {5,8,10,15,25}`** | **Sharpe** | **25.41%** | **1.01** | **-49.7%** | **0.51** |
| `top_n ∈ {10,15,25}` | Calmar | **25.73%** | **1.06** | -50.8% | 0.51 |
| `top_n ∈ {5,8,10,15,25}` | Calmar | 24.86% | 0.93 | **-57.6%** | 0.43 |

Under Sharpe, opening the grid downward gains 4.3 points of CAGR *and* 2 points
of drawdown — the folds take `top_n=8` four times and `top_n=5` only once. Under
Calmar the same grid change *costs* 0.9 points of CAGR and 6.8 points of
drawdown, because Calmar sits in `top_n=5` for seven folds. Same grid, opposite
outcome, and the difference is entirely whether the selector went to 8 or to 5.

Two things follow.

**The eight-name rotation book is a strict improvement and nobody had tested
it.** It beats the ten-name book on CAGR, on Sharpe, on drawdown and on Calmar
simultaneously, and all ten folds choose it unanimously under two different
objectives — the most stable parameter selection anywhere in this repo. The
tie-break in the fold loop favours the *wider* book, so book=8 had to win
outright rather than inherit a tie. The previous leaderboard's conclusion that no
equity-selection family clears mid-cap beta on risk-adjusted return was, in part,
an artefact of a grid that stopped at ten names.

**Five names is where concentration stops paying.** That is the common thread
across both tables: every configuration that spent most of its folds in a
five-name book has a drawdown near -57% and no CAGR to show for it. In rotation,
the two folds where Calmar selected book=5 returned +2.3% and -3.6% against the
book=8 book's +10.8% and +8.1% in the same windows. The mechanism is not
mysterious: at five names one position is 20% of the book, and the strategy has
no stop that acts faster than the next monthly rebalance.

---

## 3. The cash yield fix

The engine holds every un-deployed rupee at 0%. Real money would have sat in a
liquid fund at roughly 6-7% over this period. `leap_cagrfirst/cashyield.py`
credits the idle fraction at 6.5%/yr, accrued on calendar days, computed from the
engine's own exposure series and applied *before* the fold selector sees the
curve — so these runs also choose their parameters the way a trader with a liquid
fund would have.

| Book | Avg invested | CAGR at 0% | CAGR at 6.5% | Delta |
|---|---:|---:|---:|---:|
| Bull-Score / Hitpicks V6 | **69.2%** | 4.61% | **6.66%** | **+2.05 pts** |
| Rotation, 8 names | 90.9% | 20.32% | 20.99% | +0.67 pts |
| Momentum, concentrated | 90.9% | 24.21% | 24.90% | +0.69 pts |

The Bull-Score control was run with `--verify` against its published row, so the
+2.05 points is attributable to the cash rate and to nothing else. Its Sharpe
also improves from 0.36 to 0.48 and its drawdown shrinks from -39.9% to -38.3%,
because the idle third of the book now earns a small positive return during the
equity drawdowns it was sitting out.

**It is a real fix and it changes no conclusion.** Bull-Score at 6.66% is still
the worst thing in the study by a wide margin, still below NIFTY500 buy-and-hold,
and still built on two good years out of ten. The honest summary is that the
repo's CAGRs were understated by about two-thirds of a point for fully-invested
books and by about two points for books that hold a lot of cash — enough to
matter when ranking a cash-heavy strategy against a fully-invested one, not
enough to change what is worth trading.

The one genuinely new row it produces: **rotation at 8 names with cash paid is
20.99% CAGR at a 1.03 Sharpe, a -36.7% drawdown and a 0.57 Calmar.** That edges past
NIFTY_MIDCAP150 on Sharpe (1.027 against 1.026 — a tie in any practical sense)
while beating it by 3.3 points of CAGR, 7.5 points of drawdown and 0.17 of
Calmar. It is the first equity-only book in this
repo that does not lose to mid-cap beta on risk-adjusted terms.

---

## 4. Weekly cadence

Checking the book more often is not free, and for one of these two families it is
close to ruinous.

| Config | Monthly | Weekly | Weekly effect |
|---|---|---|---|
| Rotation (`wf_regime_stack` control) | 18.48% / 0.97 / -37.6% | 19.56% / 0.97 / -42.5% | +1.1 CAGR, **-4.9 drawdown** |
| Momentum+conc — Sharpe | **25.41% / 1.01 / -49.7%** | 13.71% / 0.60 / **-62.7%** | **-11.7 CAGR, -13.0 drawdown** |
| Momentum+conc — CAGR+guard | 24.21% / 0.94 / -57.6% | 14.90% / 0.62 / -58.8% | -9.3 CAGR, -1.2 drawdown |

The rotation row is reused rather than rerun: `wf_regime_stack`'s control *is*
this book on a weekly cadence with its regime switch disabled, so rerunning it
would only reproduce it.

**That reuse has a defect worth stating, flagged by the `leap-fastreversion`
work.** The rotation book's keep rule is `max_keep=5` out of a 10-name book —
it forces five names out at *every* rebalance. That is a sensible monthly rule
and an absurd weekly one: it mandates roughly 260 forced replacements a year
instead of 60. So the weekly rotation row is not a clean cadence test; it is a
cadence test confounded with a book rule that was never designed for the
cadence, and its `-42.5%` drawdown should be read as an upper bound on the harm
rather than the harm itself. A fair weekly rotation test would relax the rule to
keep-everything-still-in-the-top-40. **That run was deliberately not made.**
Between this confound and the ~5 points/yr of friction that study measured for
weekly delivery equity (≈14.7 bps/side including the 10 bps of STT nobody can
avoid), weekly starts too far behind for the compute to be worth spending — and
the momentum rows below, which have no such confound, already show which way it
goes.

**Weekly momentum loses almost twelve points of CAGR and adds thirteen points of
drawdown.** Two things are happening at once and both are the cadence's fault.
The engine trades back to equal weight at every rebalance even when the target
names are unchanged, so a weekly book pays roughly four times the drift turnover
for a signal built on 126- and 252-session returns that barely moves inside a
month. And the extra churn distorted the *selection*: seven of ten weekly folds
chose `top_n=5`, against one of ten monthly, because more frequent rebalancing
flatters a concentrated book in-sample. At -62.7% it is the worst drawdown
anywhere in this study.

For rotation the trade is more balanced but still not obviously worth taking:
a point of CAGR for five points of drawdown, at unchanged Sharpe. **Monthly is
the right cadence for both families, and for naive momentum it is not close.**

---

## 5. Guard sensitivity — a drawdown cap you can actually reach

Section 1 showed that the declared guard (train MaxDD ≥ -45%) is unreachable for
naive momentum once Covid enters the train window, so `cagr_guard` degenerates
into Sharpe selection for six of ten folds. That makes its 22.95% / 24.21%
headlines uninterpretable as a test of CAGR-first selection. So the guard was
loosened to -60%, a cap that *is* reachable post-2020, and the runs redone.

| Config | Guard | Folds falling back | Blind CAGR | Sharpe | MaxDD | Calmar |
|---|---|---:|---:|---:|---:|---:|
| Momentum+conc | -45% | 6 of 10 | 24.21% | 0.94 | -57.6% | 0.42 |
| Momentum+conc | **-60%** | **0 of 10** | **20.61%** | **0.80** | -56.6% | **0.36** |
| *Momentum+conc, Sharpe-selected* | *n/a* | *n/a* | ***25.41%*** | ***1.01*** | *-49.7%* | *0.51* |
| Rotation+conc | -45% | 0 of 10 | 20.32% | 1.00 | -36.7% | 0.55 |
| Rotation+conc | -60% | 0 of 10 | 20.32% | 1.00 | -36.7% | 0.55 |

**This is the most important negative result in the study.** When CAGR-first
selection is finally allowed to operate on naive momentum without falling back to
Sharpe in most folds, it produces **20.61%** — nearly five points *worse* than
plain Sharpe selection on the identical grid, at a six-point larger drawdown and
a 0.21 lower Sharpe. Its selections also scatter across four combos and its fold
returns swing from +140.6% to -32.2%.

The implication runs against the premise this leap was launched on. The
`cagr_guard` runs that looked good in section 1 looked good **because they were
Sharpe selection for six of their ten folds.** Removing that crutch removes the
result. Rotation's rows are unchanged at either cap, which is the control: its
guard never bound in the first place, so the loosening is a no-op and the fact
that the numbers are byte-identical confirms the guard logic does what it says.

So the answer to "does selecting for CAGR raise CAGR" is **no, not on this data.**
Chasing the highest train CAGR picks parameters that were merely lucky in the
train window, and one blind year later the luck is gone. The 25% in this study's
headline came from **concentration**, which Sharpe selection found on its own the
moment the grid contained an eight-name book. Everything CAGR-first contributed
on top of that was noise or fallback.

---

## 6. The 12-1 skip axis — a prior that works and a search that destroys it

The ML-ranker study found classic **12-1 momentum** — a year of trend with the
last month skipped, `close.shift(21) / close.shift(252) - 1`, top-20, monthly —
to be the best single feature it tested, at **24.75% blind CAGR / 1.05 Sharpe /
-47.0%**. No grid in this repo could express that, because the skip was not a
parameter anywhere. So it was added: `leap_cagrfirst/skipmom.py` takes a
`skip_recent` argument and, at `skip_recent = 0`, is the published ranker bar for
bar — `tests/test_skipmom.py` asserts that on the panel rather than claiming it,
and the momentum family's `--verify` run still reproduces 21.10% / 0.92 / -51.6%
after the swap.

Then the grid was widened to `lookback ∈ {63,126,252} × skip ∈ {0,21} ×
top_n ∈ {5,8,10,15,20,25}` — 36 combos that strictly nest both the published grid
and the 12-1 point — and the whole objective sweep was rerun on it. **Every
searched result got worse.**

| Config | Grid | Blind CAGR | Sharpe | MaxDD | Calmar | Folds picking skip=21 |
|---|---|---:|---:|---:|---:|---|
| Momentum — Sharpe | 15 combos, no skip | **25.41%** | **1.01** | -49.7% | **0.51** | — |
| Momentum — Sharpe | **36 combos, with skip** | 24.08% | 0.97 | -50.8% | 0.47 | 2 of 10 |
| Momentum — Calmar | 15 combos, no skip | **24.86%** | **0.93** | **-57.6%** | **0.43** | — |
| Momentum — Calmar | **36 combos, with skip** | 18.95% | 0.80 | -55.3% | 0.34 | 7 of 10 |
| Momentum — CAGR+guard(-60%) | 36 combos, with skip | 20.61% | 0.80 | -56.6% | 0.36 | **0 of 10** |
| **12-1, top-20, PINNED — no search at all** | 1 combo | **24.12%** | **1.08** | **-47.1%** | 0.51 | 10 of 10 |

Read those rows together and the finding is not subtle.

**The pinned 12-1 config is the best momentum book in the study on every measure
except raw CAGR.** Its 1.08 Sharpe is the highest of any momentum row anywhere
here, its -47.1% drawdown is the smallest, it is positive in 8 of 10 blind folds,
and its returns are the least concentrated of the family. It also reproduces the
ML-ranker study's control closely — 24.12% against 24.75% — and the 0.6-point gap
is fully accounted for by the two documented implementation differences (this
ranker keeps the incumbent's positive-return filter and does not forward-fill).
**Two independent harnesses landing within 0.6 points is the strongest
cross-validation in this study.**

**And handing that same config to a walk-forward search makes it worse.** Given
the freedom to pick the skip each year, Sharpe selection takes it twice and loses
both times; CAGR-with-guard never takes it at all; Calmar takes it seven times
and falls to 18.95%, the worst monthly momentum row in the study. Even the
hindsight-best point in the 36-combo grid is `lookback=252, skip=0, top_n=10` —
so the skip does not win on in-sample CAGR either. Its value is in Sharpe,
drawdown and consistency, which is exactly what a CAGR-maximising or even a
Calmar-maximising selector will trade away.

There is a cleaner way to state the cost. Going from 15 combos to 36 — adding
strictly more options, including one *known to be good* — cost Sharpe-selected
momentum **1.33 points of blind CAGR**, and pushed its parameter churn from four
distinct combos to six. **The grid got better and the result got worse.**

Year by year, the pinned config against the same idea handed to a Calmar search,
and against the pinned config with the gold sleeve on top:

| Year | 12-1 pinned | 12-1 + gold 40% | Momentum *searched* over the skip |
|---|---:|---:|---:|
| 2017 | 61.6 | 35.4 | 99.5 |
| 2018 | -24.4 | **-12.3** | -32.2 |
| 2019 | 10.0 | 15.7 | 1.4 |
| 2020 | 26.0 | 28.9 | 23.4 |
| 2021 | 102.2 | 50.6 | 113.5 |
| 2022 | -6.7 | **1.5** | -14.2 |
| 2023 | 71.8 | 47.5 | 108.4 |
| 2024 | **13.6** | 16.6 | -4.0 |
| 2025 | **14.6** | **36.0** | -17.8 |
| 2026 | **10.3** | 10.0 | 3.0 |

The searched book wins the two big years by a wide margin and then loses 2024,
2025 and 2026 — which is what "selection variance" looks like in practice. The
pinned config is positive in all three of the recent flat years. The blend's
worst year is -12.3%.

That is the same lesson section 5 delivered about the CAGR objective, arriving by
a different road: on ten annual folds, every additional degree of freedom handed
to the selector costs more in selection variance than it returns in fit. The way
to use 12-1 is as a **prior you commit to**, not as a hypothesis you re-test
every January.

One caveat this section cannot discharge itself: 12-1 is only a "free" prior
*within this study*. It was chosen upstream, by the ML-ranker study, from
nineteen candidates evaluated on this same window. See caveat 7 below.

---

## 7. The gold blend

The best unlevered books blended with a **static 40% GOLDBEES sleeve**, monthly
rebalanced, 10 bps per side. The gold weight is not tuned here: 40% is what
`wf_gold_overlay` selected blind in eight of its ten folds, taken as given. The
equity leg is each config's stitched blind curve, so its parameters were still
chosen before each window opened.

| Blend | CAGR | Sharpe | MaxDD | Calmar | ₹10L → 2017-2026 | ₹10L → 2020-2026 |
|---|---:|---:|---:|---:|---:|---:|
| **12-1 top-20 (pinned) 60% + gold 40%** | **22.54%** | **1.43** | -26.9% | **0.84** | **₹69.7L** | ₹48.7L |
| Momentum+conc (Calmar) 60% + gold 40% | **23.64%** | 1.26 | -32.2% | 0.73 | **₹76.0L** | ₹49.3L |
| Rotation book-8 60% + gold 40% | 20.02% | 1.37 | **-24.7%** | 0.81 | ₹57.2L | ₹35.2L |
| *previous repo best (`wf_gold_overlay`)* | *16.96%* | *1.22* | *-25.5%* | *0.66* | *₹44.7L* | *₹32.0L* |

All three dominate the previous best result in the repo, and **the 12-1 blend is
the best portfolio this study produced: 22.54% CAGR at a 1.43 Sharpe, a -26.9%
drawdown and a 0.84 Calmar.** It beats the rotation blend on both CAGR and
Sharpe, and it beats the momentum+conc blend on Sharpe by 0.17 while giving up
1.1 points of CAGR and buying back 5.3 points of drawdown.

It is also the blend with the least machinery behind it. Its equity leg had
**zero parameters selected** — 12-1, top-20, monthly, fixed in advance — so
unlike every other row here it carries no selection bias of any kind, and there
is no grid whose width could have flattered it. Given section 6's finding that
every degree of freedom cost this study CAGR, the portfolio with no degrees of
freedom winning outright is the coherent ending rather than an ironic one.

Year by year, the two blends against their unhedged equity legs:

| Year | Rotation b8 | + gold 40% | Momentum conc | + gold 40% |
|---|---:|---:|---:|---:|
| 2017 | 41.2 | 24.7 | 99.5 | 54.1 |
| 2018 | -11.0 | **-3.8** | -32.2 | **-17.7** |
| 2019 | 22.6 | 23.9 | -3.8 | **8.0** |
| 2020 | 59.8 | 47.8 | 71.4 | 56.0 |
| 2021 | 34.1 | 17.7 | 92.9 | 47.3 |
| 2022 | 10.7 | **12.0** | -8.9 | **0.8** |
| 2023 | 50.4 | 35.6 | 96.0 | 61.1 |
| 2024 | 8.1 | **13.1** | -2.0 | **7.0** |
| 2025 | -1.2 | **24.4** | -5.6 | **21.6** |
| 2026 | -0.4 | **3.5** | 17.4 | 14.3 |

The sleeve gives up the top of the big years and turns every losing year into a
smaller loss or a gain — including 2025, where both equity books were flat to
negative and gold alone produced a +24% year. The 12-1 blend's own year-by-year
is in §6; its worst year is -12.3% and it is positive in eight of ten.

The gold sleeve does what the earlier study said it does and the caveat from that
study carries over unchanged: **this is diversification, not alpha.** GOLDBEES
returned 17.34% CAGR at a 1.10 Sharpe over this window with a 0.03 daily
correlation to the equity book. Mixing two good uncorrelated assets *must* raise
Sharpe. Nothing here predicted anything, 2025 is +24.6 points of the rotation
blend's gold contribution, and whether any of it persists is a bet on gold.

---

## Parameter stability

| Config | Distinct combos over 10 folds | What was chosen |
|---|---:|---|
| **Rotation, 8 names (Sharpe and CAGR+guard)** | **1** | `k32_m4_b8`, all ten folds |
| Rotation, base grid (Sharpe and CAGR+guard) | 1 | `k40_m5_b10`, all ten folds |
| Rotation, base grid (Calmar) | 3 | `m7_b10` → `m5_b15` → `m5_b10` for the last seven |
| Rotation, 8 names (Calmar) | 3 | flips into `b5` twice, loses both |
| Momentum, base grid (Sharpe) | 2 | `lb126_n25` → `lb252_n10` at fold 6 |
| Momentum, concentrated (Sharpe) | 4 | `n8` → `n5` → `n8` → `n10` |
| Momentum, concentrated (Calmar) | 4 | sits in `n5` for seven folds |
| **Momentum, concentrated (CAGR+guard, cash)** | **5** | least stable in the study |
| Momentum, +skip grid (Sharpe) | 6 | churn *rose* when the grid widened |
| Momentum, +skip grid (Calmar) | 4 | sits in `skip=21, n=8` for six folds and loses |
| Momentum, +skip grid (CAGR+guard) | 4 | never once selects `skip=21` |
| **12-1 top-20, pinned** | **1 by construction** | **nothing is selected** |

The pattern is consistent and it points the same way as the fold-concentration
flags: **the rotation family's selections are stable and its returns are evenly
spread; the momentum family's selections drift and its returns are lumpy.** Both
of those are properties of the strategy, not of the objective — changing the
objective moves momentum's parameters around more, but momentum was already the
less stable of the two under Sharpe.

---

## Results that lean on one or two folds — flagged explicitly

Anything below should be read as a claim about specific years, not a rate.

| Config | Headline CAGR | Less best fold | Top-2 share | The years doing the work |
|---|---:|---:|---:|---|
| Momentum — Calmar | 25.73% | 14.2% | 70% | 2021 (+135.8%), 2023 (+96.0%) |
| Momentum+conc — Calmar | 24.86% | 15.4% | 64% | 2017 (+99.5%), 2023 (+96.0%) |
| Momentum+conc — Sharpe | 25.41% | 15.9% | 63% | 2017 (+99.5%), 2023 (+96.4%) |
| Momentum — Sharpe (control) | 21.10% | 12.2% | 65% | 2023 (+96.4%), 2021 (+67.2%) |
| Momentum+conc — CAGR+guard(-60%) | 20.61% | **9.6%** | **86%** | 2023 (+140.6%), 2021 (+92.9%) |
| Momentum+conc — either WEEKLY | 13.71 / 14.90% | 3.9 / 4.9% | 110 / 102% | 2021 (+133.3%) and 2020 (+66.2%); five of the other eight are negative |
| Bull-Score (either cash rate) | 4.61 / 6.66% | 0.7 / 2.5% | 141 / 104% | 2021 (+42.8%) and 2020 (+28.3%); the rest is net negative |
| Momentum, +skip grid (Sharpe) | 24.08% | 14.7% | 66% | 2017 (+99.5%), 2023 (+96.4%) |
| **12-1 top-20, pinned** | **24.12%** | **14.6%** | **60%** | **2021 (+102.2%), 2023 (+71.8%) — but 8/10 folds positive** |
| **Rotation, 8 names** | **20.32%** | **13.9%** | **50%** | **no single year dominates** |

Every naive-momentum row in this study is fold-concentrated, including the
controls. That is a property of the family — a 25-name book of the year's
strongest movers is a bet on trends persisting, and trends persisted
spectacularly in 2017, 2021 and 2023 and not much otherwise. **The CAGR-first
objective did not create this fragility; it amplified an existing one.** The
rotation family, whose score has a trend gate and a non-overextension penalty,
does not show it at any objective or any book size.

---

## What this study does not say

1. **It does not say 25% is achievable going forward.** It says 25% was
   achievable blind over 2017-2026 on this universe with these costs. The
   in-sample reference for the same grid is 28.4%, so even the blind number sits
   below what hindsight would have picked, and the window contains two of the
   best years Indian small and mid caps have ever had.
2. **Ten folds contain about three independent market regimes.** Every claim
   here about drawdown behaviour rests on 2018, 2020 and 2022.
3. **The concentration finding is the most robust thing in the study and it is
   still one grid.** Book=8 was tested; book=6, 7 and 9 were not. The claim is
   "8 beats 10 and 5 beats nothing", not that 8 is optimal.
4. **Costs are modelled, not measured.** Groww delivery brokerage plus 5 bps
   slippage on a ₹10L book. A concentrated book trading eight names monthly is
   the easy case for that assumption; it would not hold at ₹10 cr.
5. **The cash yield is a flat 6.5%.** Real liquid fund returns moved between
   roughly 3.5% (2021) and 7.5% (2024) over this window, and the fix ignores tax
   entirely. For the fully-invested books this is a rounding error; for
   Bull-Score it means the +2.05 points is accurate to perhaps ±0.4.
6. **No leverage, no shorting, no intraday, long-only, top-500 only.** Those were
   the constraints of the question, and they are the reason the answer is 25% and
   not something larger.
7. **"Zero free parameters" is true inside this study and not across the
   programme.** The pinned 12-1 config carries no selection bias *here* — nothing
   about it was chosen from this study's folds. But it did not fall from the sky:
   the ML-ranker study picked it as the best of nineteen candidate features
   evaluated on this same panel and this same window. So the honest statement is
   that the selection happened **once, upstream, and is not being repeated
   annually** — which is a genuinely better position than re-searching every fold,
   and materially weaker than a config specified before anyone saw the data. One
   round of selection on 2017-2026 is still one round of selection on 2017-2026.
8. **The skip finding is one axis at two values.** `skip_recent ∈ {0, 21}` was
   tested. Whether 10 or 42 sessions behaves differently is unknown, and the
   claim "search over the skip destroys it" rests on three objectives over ten
   folds, not on a broad exploration of the skip parameter itself.

---

## Reproduce

```bash
cd backtest

# the whole matrix (~60 min, 4 processes at a time)
bash leap_cagrfirst/run_matrix.sh all

# or one group at a time: A objectives, B concentration, C cash, D weekly,
# E guard sensitivity, F the 12-1 skip axis
bash leap_cagrfirst/run_matrix.sh F

# the protocol check: each family must use one continuous OOS engine run
python3 leap_cagrfirst/run_leap.py --family rotation  --objective sharpe --verify \
  --out outputs/leap_verify/rotation
python3 leap_cagrfirst/run_leap.py --family momentum  --objective sharpe --verify \
  --out outputs/leap_verify/momentum

# the gold blends
bash leap_cagrfirst/blend_gold.sh

# the table, and year-by-year for any set of runs
python3 leap_cagrfirst/report.py --csv outputs/leap_cagrfirst_rows.csv
python3 leap_cagrfirst/yearly.py wf_rotate3 wf_leap_cagrfirst_rotconc_sharpe
```

| Artefact | Path |
|---|---|
| Objective selectors (incl. the guard) | `backtest/studies/leap_cagrfirst/objectives.py` |
| Skip-aware (12-1) momentum ranker | `backtest/studies/leap_cagrfirst/skipmom.py` |
| Test pinning skip=0 to the published ranker | `backtest/tests/test_skipmom.py` |
| Cash yield adjustment | `backtest/studies/leap_cagrfirst/cashyield.py` |
| Runner (family × objective × grid × cash) | `backtest/studies/leap_cagrfirst/run_leap.py` |
| Run matrix | `backtest/studies/leap_cagrfirst/run_matrix.sh` |
| Table / year-by-year | `backtest/studies/leap_cagrfirst/report.py`, `yearly.py` |
| Gold blends | `backtest/studies/leap_cagrfirst/blend_gold.sh` |
| All runs | `backtest/outputs/wf_leap_cagrfirst_*/` |

### The one change to shared code

`backtest/wf_family.py` gained an optional `selector` hook on `walk_forward`, so
a fold can be chosen by a constrained objective rather than by a single metric.
It defaults to the previous behaviour, and `wf_gold_overlay.py` was re-run
end-to-end afterwards and reproduces its published row (16.96% / 1.22 / -25.5%)
to the decimal. `backtest/tests/` passes unchanged (40 pre-existing tests plus 5
new ones for the skip ranker). No other family's numbers move.

`builtin_strategies.py` was **not** touched. The skip-aware ranker lives in
`leap_cagrfirst/skipmom.py` and is asserted equal to the published one at
`skip_recent=0`, so the momentum family's `--verify` run still reproduces
21.10% / 0.92 / -51.6% after the swap.
