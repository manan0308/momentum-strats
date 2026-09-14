# The classical trend books, the DMA ladder, the final stack, and EQ-STACK — blind

_Added 2026-07-29. Code: `backtest/studies/wf_classical_overlays.py`. Runs:
`backtest/outputs/wf_classical_*`, `wf_dma_ladder{,_lowvol}/`,
`wf_final_stack{,_lowvol}/`, `wf_eqstack/`._

Four studies that close the last gaps in the repo's blind-test coverage — the
three classical trend signals the leaderboard had explicitly declined to run, the
two columbia overlays that had never been tested out-of-sample, and the EQ-STACK
construction rebuilt on our own sleeves — plus **§5, a robustness re-run of both
overlay studies over a second base book, which overturns one of §2's
conclusions.**

**Protocol, identical to every other family in
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md):** PIT Nifty-500 price
panel with the delisted names kept, ≥ ₹1 cr / 63-day median turnover filter,
expanding train from 2014-01-01, ten 12-month blind folds 2017-01-02 →
2026-07-24, parameters locked by train Sharpe before each window opens, Groww
itemised delivery costs + 5 bps slippage, ₹10 lakh capital, monthly rebalance.
Studies 2 and 3 sit on a **pinned** equity book that is not retuned. Study 4 is a
NAV-level blend rather than a fold-based run, and is labelled per component.

---

## The headline table

Blind out-of-sample, 2017-01-02 → 2026-07-24. Benchmarks interleaved, because the
benchmark is the bar.

| Study | Book | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits |
|---|---|---:|---:|---:|---:|---:|
| — | **12-1 top-20, pinned — the base book these overlays sit on** | **24.12%** | **1.08** | -47.1% | 0.51 | 9/10 |
| 2 | DMA ladder over that book (`wf_dma_ladder`) | 16.61% | **0.95** | -36.7% | 0.45 | 6/10 |
| 3 | Final stack: sector + regime over that book (`wf_final_stack`) | 14.01% | **0.80** | **-57.3%** | 0.24 | 6/10 |
| — | *NIFTY_MIDCAP150 buy & hold* | *17.70%* | *1.03* | *-44.2%* | *0.40* | — |
| — | *NIFTY_SMALLCAP250 buy & hold* † | *17.48%* | *0.93* | *-46.3%* | *0.38* | — |
| 1 | Classical MACD, wide clip grid (`wf_classical_macd_ext`) | 15.75% | **0.94** | -37.7% | 0.42 | 9/10 |
| — | *NIFTY500 buy & hold* | *13.21%* | *0.86* | *-38.3%* | *0.34* | — |
| 1 | Classical MACD, original clip grid (`wf_classical_macd`) | 12.65% | **0.81** | -41.7% | 0.30 | 9/10 |
| 1 | Classical Intermediate (`wf_classical_intermediate`) | 11.20% | **0.74** | -45.8% | 0.24 | 8/10 |
| 1 | Classical TSMOM (`wf_classical_tsmom`) | 11.20% | **0.74** | -45.9% | 0.24 | 8/10 |
| 4 | EQ-STACK 70/30, both sleeves blind (`wf_eqstack`) | 16.71% | **1.02** | -29.9% | 0.56 | — |
| 4 | …same stack with the VCP sleeve removed — **the control** | **22.34%** | **1.03** | -36.4% | 0.61 | — |

† The small-cap index series begins 2019-01-14, so its row skips the 2018
small-cap crash and is flattered, exactly as the main leaderboard notes.

### Sub-slice, 2020-07-01 → 2026-07-24

| Book | CAGR | **Sharpe** | MaxDD | Calmar |
|---|---:|---:|---:|---:|
| 12-1 top-20, pinned | 36.16% | **1.47** | -33.1% | 1.09 |
| DMA ladder (blind) | 25.66% | **1.27** | -26.3% | 0.98 |
| Final stack (blind) | 25.21% | **1.34** | -26.2% | 0.96 |
| *NIFTY_MIDCAP150 buy & hold* | *25.81%* | *1.46* | *-21.6%* | *1.20* |
| Classical MACD, wide clip | 23.37% | **1.33** | -24.8% | 0.94 |
| Classical MACD, original clip | 21.18% | **1.28** | -23.7% | 0.89 |
| Classical TSMOM / Intermediate | 19.76% | **1.23** | -24.1% | 0.82 |
| *NIFTY500 buy & hold* | *17.65%* | *1.20* | *-18.8%* | *0.94* |

### The four verdicts in one line each

| Study | Verdict |
|---|---|
| 1 — classical TSMOM / Intermediate / MACD | **Fail as specified.** TSMOM and Intermediate lose to NIFTY500 buy-and-hold on both CAGR and Sharpe. MACD clears the index only once the book is allowed to shrink to ~50 names, and what improves it is concentration, not the signal. |
| 2 — DMA ladder | **Fails blind, and fails informatively.** 16.61% / 0.95 against the ungated 24.12% / 1.08. The ladder does contain a genuinely good cell, and blind selection did not find it — the surface is a spike, not a slope. The audit's "most overfit" label is confirmed. |
| 3 — final stack | **Fails, worst row in the study.** 14.01% / 0.80 / **-57.3%** — it costs ten points of CAGR *and* adds ten points of drawdown. The sector allow-mask is the destructive half, and it fails despite a survivorship-flavoured advantage. |
| 4 — EQ-STACK | **The diversifier earns its place; the VCP sleeve does not.** Gold+gilt at 0.25x each adds +3.1 points of CAGR and +0.09 Sharpe. The 30% VCP allocation costs 5.6 points of CAGR for no Sharpe — and the same verdict holds when the VCP sleeve is replaced by fable's own in-sample export. |
| 5 — both overlays on `mom_lowvol` | **Both headline verdicts survive; §2's attribution does not.** Blind, the ladder loses 9.6 points of CAGR and the final stack 6.6 on the new book too. But the index filter's *sign flips*: destructive on the 12-1 book (1.08 → 0.92), Sharpe-accretive on `mom_lowvol` (1.48 → 1.50, drawdown halved). "The 200-DMA filter is destructive" is a property of the book, not the filter. |

---

## 1. The classical trend books — `backtest/outputs/wf_classical_{tsmom,intermediate,macd,macd_ext}/`

### What was run, and the two things stated up front

The formulas are copied verbatim from
`strategies/columbia/code/strategies.py`, which implements the three baselines of
Zohren et al.'s "Trading with the Momentum Transformer":

    TSMOM         sign(r_252)                            (Moskowitz et al.)
    Intermediate  (1-w)·sign(r_252) + w·sign(r_21)       (Garg et al.)
    MACD          Baz et al. three-scale MACD, clipped   (Baz et al.)

Each is traded as an equal-weight long-only book over the eligible PIT names
whose signal exceeds a `clip` threshold — the diluted columbia style. Monthly.

**These books are breadth-diluted by construction, and that is not a defect being
reported as a result.** At `clip = 0` TSMOM holds a median of **243 names** out
of a ~463-name eligible universe. That is a momentum-tilted equal-weight index
fund, not a stock-selection strategy, and it should be read as one.

**The vol-targeting gap is real and is cited rather than re-derived.** The
leaderboard's "Families deliberately NOT walk-forwarded" section is right that
these signals were specified for an engine that scales gross exposure by
`σ_target / σ_ex-ante`, and that this engine cannot express it. That question has
since been answered on its own terms:
[`LEAP_VOLTARGET_REPORT.md`](LEAP_VOLTARGET_REPORT.md) unpins exposure on the
champion mix and finds the briefed vol-targeted configuration turns **22.30% CAGR
at −23.73% drawdown into 19.58% at −26.40%** — worse on return *and* drawdown,
with Calmar falling 0.940 → 0.742. Whatever these books are missing, the missing
piece has been measured and it does not pay for itself.

So: run for the record, reported as diluted, with the counterfactual sourced.

### Results

| Family | Grid | CAGR | **Sharpe** | MaxDD | Fold hits | Median names held |
|---|---|---:|---:|---:|---:|---:|
| TSMOM | none — one book | 11.20% | **0.74** | -45.9% | 8/10 | 243 |
| Intermediate | `w ∈ {0, 0.5, 1}` | 11.20% | **0.74** | -45.8% | 8/10 | 243 |
| MACD | `clip ∈ {0, 0.25, 0.5}` | 12.65% | **0.81** | -41.7% | 9/10 | 124 |
| MACD, wide | `clip ∈ {0, 0.25, 0.5, 0.65, 0.8}` | 15.75% | **0.94** | -37.7% | 9/10 | 52 |
| *NIFTY500 buy & hold* | — | *13.21%* | *0.86* | *-38.3%* | — | — |

Hindsight references (best single setting over the whole span, in-sample):
TSMOM 14.48% / 0.89 / -46.7%; MACD 16.11% / 0.95 / -42.8%; MACD-wide 19.20% /
1.06 / -36.5%.

Fold-by-fold blind returns (%):

| Family | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| TSMOM | +30.9 | -20.7 | +4.5 | +9.7 | +37.3 | -3.3 | +43.1 | +9.6 | +3.1 | +7.8 |
| MACD | +32.1 | -14.8 | +5.1 | +9.7 | +35.5 | +3.5 | +40.9 | +12.5 | +0.9 | +7.2 |
| MACD, wide | +31.3 | -12.1 | +9.8 | +25.1 | +36.8 | +8.8 | +37.0 | +13.7 | +3.7 | +6.1 |

### Three findings

**TSMOM and Intermediate lose to the index they are diluted towards.** 11.20% at
a 0.74 Sharpe against NIFTY500's 13.21% / 0.86. This is a stronger negative than
it looks: the book is 243 equal-weighted names out of the Nifty 500, and
equal-weighting alone is normally worth a couple of points a year over the
cap-weighted index in this market. The momentum filter plus monthly turnover
gives that back and more.

**The Intermediate blend rejected its own fast leg, unanimously.** All ten folds
chose `w = 0`, which is TSMOM exactly — and the two runs land at 11.204% and
11.201% CAGR, which is the implementation check that the collapse is real. The
residual 0.003 points is not noise and is worth naming: at `w = 0` the blend
evaluates `1·sign(r_252) + 0·sign(r_21)`, and `0 × NaN` is NaN, so a name with a
full year of history but fewer than 21 sessions of it is silently dropped from
the Intermediate book and kept in the TSMOM one. Counted directly, that is **967
of 1,288,145 positive-signal name-days (0.075%)** — small enough to leave the
verdict alone, and worth recording rather than rounding away. The Garg blend adds a
one-month reversal term to a twelve-month trend term; on this panel, blind
selection wanted none of it in any window, including the windows trained only on
2014-2016. Garg's parameter is not a knob here, it is a knob that is always
turned off.

**MACD improves monotonically as the book shrinks, which is the actual result.**
The clip axis is nominally a signal-strength threshold. What it does in practice
is set the book width:

| `clip` | Median names held | CAGR | Sharpe | MaxDD |
|---:|---:|---:|---:|---:|
| 0.00 | 216 | — | — | — |
| 0.25 | 178 | — | — | — |
| 0.50 | 124 | 12.65% | 0.81 | -41.7% |
| 0.65 | 93 | — | — | — |
| 0.80 | 52 | 15.75% | 0.94 | -37.7% |

(The middle rows have no stitched curve of their own because no fold selected
them; they are shown for the width, which is the point.) The original grid chose
`clip = 0.5` in all ten folds — the tightest available. Extending to 0.8 moved
the choice to `0.8` in eight of ten folds and `0.65` in two, **and 0.8 is again
the grid edge**. Unlike the gold-overlay study, where extending the grid found an
interior optimum and closed the caveat, extending this one just moved the edge.

That is worth saying plainly rather than chasing further: the thing improving
these numbers is not the Baz signal, it is un-diluting the book. Follow the
gradient and it converges on a concentrated momentum book — which is the pinned
12-1 top-20 sitting at the top of this report at **24.12% / 1.08**, well past
anything the MACD ladder reaches. The classical signal is not adding a view; the
clip is a book-width knob wearing a signal's clothes.

**The clip axis is not a real degree of freedom on the sign-based signals**, and
the run records this rather than banking the extra grid points. `sign(r)` is ±1
except on a return of exactly zero, so at `w = 0.5` the Intermediate blend takes
values in {−1, 0, +1} in practice and every clip in [0, 1) selects the identical
book. `classical_grid` de-duplicates them, so the intermediate grid is 3 distinct
books rather than the 6 the grid string names, and the summary reports the
de-duplicated count.

---

## 2. The DMA ladder — `backtest/outputs/wf_dma_ladder/`

### Setup

`strategies/columbia/code/dma_ladder.py` builds two independent overlays, ported
here unchanged:

- **INDEX filter** — hold the whole book only while the NIFTY500 TRI closes above
  its own MA(L); otherwise sit in cash. Applied at the weight level so the switch
  to and from cash is charged.
- **STOCK gate** — at each rebalance drop held names trading below their own
  SMA(L); their weight redistributes equally across the passers.

The book underneath is **pinned and never retuned**: 12-1 cross-sectional
momentum (`lookback=252, skip_recent=21`), top 20, equal weight, monthly. Grid:
`mode ∈ {none, index, stock, both} × ma_len ∈ {50, 100, 200}`, with `none`
collapsed to a single ungated combo — 10 combos. `none` being in the grid means
the walk-forward was free to reject the ladder outright.

**Implementation check.** The `mode=none` control reproduces the published pinned
book *exactly* — 24.1155% CAGR, 1.0762 Sharpe, −47.118% MaxDD, and all ten fold
returns identical to `backtest/outputs/wf_leap_cagrfirst_mom121_fixed`. So the
book is provably the same book and every difference below is the overlay.

### Blind result

**16.61% CAGR / 0.95 Sharpe / −36.7% MaxDD**, 6/10 folds positive, against the
ungated book's **24.12% / 1.08 / −47.1%** at 9/10.

The overlay costs **7.5 points of CAGR and 0.13 Sharpe**, and buys back **10.4
points of drawdown**. Blind selection chose `both` — index *and* stock gate — in
all ten folds, `ma_len = 200` in seven and `100` in three. **It never once
declined the ladder.**

Year by year:

| Year | ungated book | DMA ladder (blind) | overlay effect |
|---|---:|---:|---:|
| 2017 | 61.6 | 60.1 | -1.5 |
| 2018 | -24.4 | -31.7 | **-7.4** |
| 2019 | 10.0 | -0.0 | **-10.1** |
| 2020 | 26.0 | 31.4 | **+5.4** |
| 2021 | 102.2 | 94.4 | -7.8 |
| 2022 | -6.7 | -16.8 | **-10.1** |
| 2023 | 71.8 | 49.6 | **-22.2** |
| 2024 | 13.6 | 13.3 | -0.3 |
| 2025 | 14.6 | 10.4 | -4.2 |
| 2026 YTD | 10.3 | 0.0 | **-10.3** ‡ |

**It helped in exactly one year out of ten, and 2018 — the textbook case for a
trend filter — is one of the years it made worse.** That is the same shape
`wf_regime_stack` found for the breadth-triggered crash hedge, on the same panel,
reached by a different mechanism. Two independent overlays, two identical
failures, one lesson: an expanding train window systematically prices insurance
too cheaply, because the premium is diluted across many quiet years while the
rare payoff is fully counted.

‡ **2026 is not a clean observation and the ladder is not fully to blame for it.**
`NIFTY500_TRI.csv` ends 2026-04-24 while the price panel runs to 2026-07-24, so
**62 of the 2026 fold's 138 sessions (45%) carry a frozen index state** rather
than a live one. The last real state was risk-OFF, so the book sat in cash for
the entire carried-forward tail and returned exactly 0.00%. Cutting the curves at
2025-12-31 removes the problem and changes nothing: ladder **17.74% / 0.98 /
−36.7%** against the book's **24.44% / 1.09 / −47.1%**. The verdict is not a
data-tail artefact.

### The instructive part: the ladder contains a good cell and blind selection missed it

Every cell of the ladder, **pinned** over the blind window (so these are what a
trader who had guessed the right setting in 2017 would have earned — chosen with
hindsight, and labelled as such):

| Cell | CAGR | **Sharpe** | MaxDD |
|---|---:|---:|---:|
| none (control) | **24.12%** | **1.08** | -47.1% |
| index, MA50 | 15.38% | 0.91 | -36.2% |
| index, **MA100** | 21.20% | **1.23** | -31.0% |
| index, MA200 | 16.11% | 0.92 | -38.2% |
| stock, MA50 | 20.39% | 0.87 | **-65.9%** |
| stock, MA100 | 22.22% | 0.98 | -52.2% |
| stock, MA200 | 24.21% | 1.08 | -45.0% |
| both, MA50 | 15.70% | 0.89 | -39.5% |
| both, **MA100** | 22.43% | **1.26** | **-29.4%** |
| both, MA200 | 16.44% | 0.95 | -36.7% |
| **what blind selection actually got** | **16.61%** | **0.95** | **-36.7%** |

Three things fall out of that table.

**The surface is a spike, not a slope.** Along the index filter, MA50 gives 0.91,
MA100 gives 1.23, MA200 gives 0.92. Along `both`, 0.89 → 1.26 → 0.95. A
parameter whose good value sits in a narrow interior notch with worse values on
both sides is the canonical signature of a fitted knob — and it is exactly the
opposite of the gold-overlay grid, whose selection surface the leaderboard
verified was cleanly concave with a genuine interior turn. This is what the
columbia audit meant by calling the ladder the most-overfit artefact in that
study, and it is now measured rather than asserted.

**The two gates are not the same object.** The stock gate is roughly free —
`stock, MA200` returns 24.21% / 1.08 / −45.0% against the ungated 24.12% / 1.08 /
−47.1%, i.e. identical return and Sharpe with 2 points less drawdown. The index
filter is where the damage is: at MA200 it alone takes the book to 16.11% / 0.92.
Reporting "the DMA ladder fails" without that split would be true but useless;
the actionable version **on this book** is that the stock-level gate is harmless
and the index-level market-timing filter is what costs eight points a year.

> **That last sentence is book-conditional, and §5 below shows the condition
> matters.** Re-run over `mom_lowvol` instead, the index filter's sign flips: it
> *raises* Sharpe and halves drawdown. The claim "the 200-DMA index filter is
> destructive" is true of the 12-1 top-20 book and false of `mom_lowvol`, and it
> should not be quoted as a general property of the filter.

**A real cell existed and the protocol could not find it.** `both, MA100` beats
the ungated book on Sharpe (1.26 vs 1.08) and on drawdown (−29.4% vs −47.1%) for
1.7 points of CAGR — a trade many people would take. Blind selection got 0.95.
The hindsight reference over the whole span also picks `both, MA100`, so the
information was there in-sample; train Sharpe over the 2014-2016 window simply
pointed at MA200 and stayed there. **The honest headline for this family is the
16.61%, not the 22.43%** — but the gap between them is a selection failure, not
an absence of signal, and the two facts belong together.

---

## 3. The final stack — `backtest/outputs/wf_final_stack/`

### Setup

`strategies/columbia/code/final_stack.py` stacks a sector-top-k allow mask
(`sector_overlay.top_k_allow` on 126-day sector-benchmark momentum), an index MA
regime filter, and a momentum book. Here the third is our pinned 12-1 top-20, so
only the two overlays are measured. Grid: `sector_k ∈ {0, 3, 5} × regime_ma ∈
{0, 20, 200}`, with 0 meaning "off" on each axis — 9 combos, and the do-nothing
corner is reachable. The GICS→benchmark crosswalk is ported from
`sector_overlay.py` unchanged, lossiness and all.

**Implementation check.** `sector_k=0, regime_ma=0` reproduces the pinned book
exactly (24.12% / 1.08 / −47.1%).

### The coverage problem, stated before the result

`top_k_allow` **drops** names it cannot classify — an OTHER-bucket symbol is never
admitted by a sector filter, because it has no benchmark to rank. That is the
opposite of `wf_hitpicks`, where unclassified names *bypass* the gate
specifically so the delisted companies are not quietly deleted again.

Measured against `wf_sectors.MIN_CLASSIFIED_PCT`, the classified share of the
**eligible universe** by year is:

| 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 58.4 | 61.2 | 63.1 | 64.7 | 67.8 | 76.5 | 82.3 | 87.2 | 88.5 | 91.2 | 92.1 | 92.6 | 94.0 |

Worst year **58.4%**, below the 60% bar — so by the repo's own rule the sector
gate is **not cleanly measurable** on this panel, and the run says so in its
summary rather than quietly proceeding.

**The direction of that bias matters and it runs in the gate's favour.** The
unclassified tail is dominated by delisted companies. A gate that deletes them is
being handed a survivorship-flavoured advantage over the ungated control, which
holds them all the way down. So the result below is measured under conditions
that flatter the overlay — and the overlay still loses. That makes the negative
verdict robust to the coverage problem even though a positive one would not have
been.

### Blind result

**14.01% CAGR / 0.80 Sharpe / −57.3% MaxDD**, 6/10 folds positive — the worst
drawdown anywhere in this report, ten points *worse* than the book it is supposed
to protect.

Blind selection chose `sector_k = 3` in all ten folds and `regime_ma = 200` in
nine, dropping the regime filter in exactly one: fold 4, **2020**.

Attribution, each cell pinned over the blind window (hindsight, labelled):

| Cell | CAGR | **Sharpe** | MaxDD |
|---|---:|---:|---:|
| neither overlay (control) | **24.12%** | **1.08** | -47.1% |
| sector top-5 only | 22.17% | 1.03 | -44.6% |
| sector top-3 only | 18.25% | 0.90 | **-52.3%** |
| regime MA200 only | 16.11% | 0.92 | -38.2% |
| sector top-3 + regime MA200 | 15.05% | 0.94 | **-30.1%** |
| **what blind selection actually got** | **14.01%** | **0.80** | **-57.3%** |

**The sector allow-mask is destructive on every axis at once.** Top-3 costs 5.9
points of CAGR, 0.18 Sharpe **and** 5 points of extra drawdown — it is not buying
safety with return, it is simply a worse book. Top-5 is milder but still
negative. A momentum book that already ranks the whole cross-section does not
need to be told which sectors are strong; the ranker has already expressed that,
and forcing it into three benchmark buckets mostly removes diversification.

**The blind curve is worse than any single cell in the grid, and one fold
explains it.** Pinning `sector_k=3, regime_ma=200` gives −30.1% drawdown; the
walk-forward's own stitched curve gives −57.3%. The difference is fold 4: 2020 is
the one window where train Sharpe preferred `regime_ma = 0`, so the book entered
the COVID crash with the regime filter switched off and ate all of it. This is
the same failure mode `wf_regime_stack` documented in its own fold 4, where the
Covid fold was the single fold to choose the aggressive `mr_dd = 20` and it cost
19 points. **Two separate studies, and in both of them the selector made its
worst choice in the one year the choice mattered most.**

Excluding 2026 (which inherits the same frozen-TRI tail described in §2) changes
nothing: 14.95% / 0.82 / −57.3%.

---

## 4. EQ-STACK, rebuilt on our sleeves — `backtest/outputs/wf_eqstack/`

### What was and was not replicated

`strategies/fable15/engine/10_stack.py`'s LOCKED spec is: 70% momentum sleeve +
30% VCP swing sleeve as the cash book; an always-on +0.25x GOLDBEES and +0.25x
LTGILTBEES diversifier, each charged financing at 6.5%/yr on notional; and a
tactical short-Nifty leg at 0.5x while a fast breadth signal is off.

The 70/30 blend, the two 0.25x sleeves, the 6.5% financing rate and the
excess-return accounting are reproduced exactly.

**The tactical short leg is deliberately excluded, and that is adjudicated rather
than skipped.** `wf_regime_stack` already walk-forwarded a breadth-triggered
defensive switch on this panel: it activated in six years and helped in exactly
one, finishing 17.03% / 0.93 / −39.8% against the unhedged book's 18.48% / 0.97 /
−37.6% — worse on all three axes, including the drawdown a hedge exists to buy.
§2 of this report just reproduced the identical failure with a different trigger.
Re-testing the same idea a third time with a different notional would re-answer a
question that has been answered twice.

**Bias posture, per component** — this row is not one blind number and is not
presented as one:

| Sleeve | Source | Posture |
|---|---|---|
| MOM (70%) | `backtest/outputs/wf_ram15/equity_curve.csv` | **BLIND** — ten 12-month walk-forward folds, net of costs |
| VCP (30%), primary | `backtest/outputs/wf_swing_vcp/equity_curve.csv` | **BLIND** — ten 12-month walk-forward folds on our engine (from the parallel `wf_fable_swings` study). Exit-policy caveat below. |
| VCP (30%), alternate | `strategies/fable15/results/nav_stack_vcp_full.csv` | **NOT BLIND** — fable15 in-sample export; exits and slot count were tuned on the window it covers |
| Gold / gilt | `data/overlays/{GOLDBEES,LTGILTBEES}.csv` | mechanical, no parameters |

Both VCP sources are reported. The blind one is the honest sleeve; the fable
export is the one the *published* EQ-STACK headline rests on, so carrying both
lets them be compared rather than silently swapped.

### The caveat on the blind VCP sleeve, which cuts in the sleeve's favour

`wf_fable_swings` verified that its `sig_vcp` transcription agrees with `sw.py`'s
own function on every cell of a 3,100 × 1,023 boolean panel — the *entry* signal
is exact. The **exits are not.** `sw.py` uses a 2.0×ATR initial stop, a chandelier
3.0×ATR trail and an EMA50-break exit with no time stop; the event-mode engine
reproduces the initial stop faithfully but has no equivalent for the trail or the
EMA50 exit, and substitutes a searched profit target plus a 60-session hold cap
(`wf_swing_vcp/summary.json`, `exit_policy.not_represented_by_engine`).

**A trailing stop is exactly the machinery that lets a volatility-contraction
winner run**, so this sleeve's 0.45% CAGR understates the sleeve fable specified
by an unknown amount. The conclusion below is therefore stated on two sleeves
rather than one: the blind sleeve carries this caveat, and fable's own in-sample
export carries no exit approximation at all — and they agree.

### Results

Each 70/30 row is paired with a MOM-only control **over its own exact window**,
because the fable VCP curve only exists from 2020-07 and comparing across
different windows would credit the sleeve with the bull run it happens to cover.

| Variant | Window | Book CAGR | Book Sharpe | Book MaxDD | Stack CAGR | **Stack Sharpe** | Stack MaxDD |
|---|---|---:|---:|---:|---:|---:|---:|
| **70/30, blind VCP** | 2017-02 → 2026-07 | 13.76% | 0.91 | -32.1% | 16.71% | **1.02** | **-29.9%** |
| …VCP removed — the control | 2017-02 → 2026-07 | 19.26% | 0.94 | -38.4% | **22.34%** | **1.03** | -36.4% |
| 70/30, fable in-sample VCP | 2020-07 → 2026-07 | 24.93% | 1.32 | -25.0% | 28.13% | **1.39** | -26.2% |
| …VCP removed — the control | 2020-07 → 2026-07 | 30.17% | 1.28 | -32.4% | **33.46%** | **1.34** | -33.5% |

"Book" is the 70/30 (or 100/0) equity mix alone; "stack" adds the always-on
gold + gilt diversifier. Benchmarks over 2017-02 → 2026-07: NIFTY500 12.49% /
0.82 / −38.3%, NIFTY_MIDCAP150 16.92% / 0.99 / −44.2%.

### Two findings, and they point in opposite directions

**The always-on diversifier earns its place, again.** On the fully blind
2017-2026 window it takes the MOM sleeve from 19.26% / 0.94 / −38.4% to **22.34%
/ 1.03 / −36.4%** — three points of CAGR and 0.09 Sharpe, for free, from two ETFs
held at a constant weight with no timing whatsoever. That is the same result
`wf_gold_overlay` reached from a different direction, and the same caveat
applies: this is a bet on gold's realised behaviour over one unusually good
decade for it, not a signal anyone discovered. Note also that here it *adds*
CAGR rather than costing it, because the sleeves are financed at 6.5% and held as
an overlay on a fully-invested book rather than funded by selling equity.

**The 30% VCP allocation is a drag, and both sleeves agree.** Blind VCP: 16.71%
vs 22.34% — **5.6 points of CAGR surrendered for 6.5 points of drawdown and
0.01 Sharpe.** Fable's own in-sample VCP: 28.13% vs 33.46% — **5.3 points
surrendered for 7.3 points of drawdown and +0.05 Sharpe.** The second of those is
the important one: it is the VCP sleeve at its most flattering, tuned on the very
window it is being scored over, and it *still* cannot pay for its allocation out
of return. Our blind VCP sleeve compounds at 0.45% CAGR / 0.10 Sharpe over
2017-2026, so 30% of the book sitting in it is 30% of the book earning nothing.

This corroborates rather than contradicts the fable study's own note that "the
VCP sleeve is the drag: 11.8% full-period on its own" — measured here on a
different engine, a different universe and a blind protocol, and the effect is
larger, not smaller.

**The decorrelation defence is real and still does not rescue the sleeve.** VCP
is genuinely the least correlated thing available: measured against this study's
own MOM sleeve over the blend window it runs **0.30 daily / 0.26 monthly**, and
`wf_fable_swings` reports 0.22-0.34 against every other sleeve it tested. But
decorrelation only buys Sharpe when the added asset has a Sharpe of its own, and
VCP's is **0.10**. What the 30% leg actually does is scale the book down:

| VCP weight | Book ann. vol | Book ann. return |
|---:|---:|---:|
| 0% | 21.77% | 19.67% |
| 30% | 15.96% | 14.04% |

Volatility falls 27% and return falls 29% — almost exactly proportionally, which
is why the stack's Sharpe is unchanged (1.03 → 1.02). **The sleeve is a
de-risking lever, not a diversifier.** Anyone wanting that much less risk can
hold 73% of the momentum book and 27% cash and be slightly better off, without
paying VCP's 37 trades a year. Note this argument is independent of the exit
caveat above: better exits would raise VCP's return, but the sleeve would have to
reach a Sharpe near the momentum book's before a 30% allocation stopped costing
Sharpe.

**What EQ-STACK is, stated plainly.** Strip out the short leg (adjudicated
negative) and the VCP sleeve (negative on two independent constructions) and what
remains is: a momentum book plus a constant, unmanaged allocation to gold and
gilts. That residual is the part that works — 22.34% / 1.03 / −36.4% blind — and
it is the same finding the gold-overlay study already reported. The dual-hedge
machinery is not what produced EQ-STACK's numbers.

### Caveats specific to this study

- The sleeves are blended at the NAV level, so the daily rebalance implied by a
  constant 70/30 is **not re-costed**. `10_stack.py` has the same property, so the
  comparison is like-for-like, but both are optimistic by that amount.
- Cash earns 0% inside the equity sleeves; the diversifier is charged 6.5%/yr
  financing on notional, per the fable spec.
- LTGILTBEES did not trade before **2019-10-31**, so the gilt half of the
  diversifier is simply absent for the first ~2.7 years of the wide window rather
  than back-filled with zeros pretending to be a held position.
- **The two VCP curves are never spliced.** The blind sleeve spans 2017-01-02 →
  2026-07-24 and fable's export 2020-07-01 → 2026-07-10; each is run as its own
  variant against a MOM-only control over its own exact window, so no row mixes
  the two.
- The MOM sleeve here is our RAM-15 walk-forward, not fable's FABLE-15. It is the
  closest blind analogue on this engine; it is not the same book, and the numbers
  are not comparable to `10_stack.py`'s published 35.0% / 1.66 / −28.3%, which is
  a different sleeve on a different universe over a different window.

---

## 5. Robustness: do §2 and §3 hold on a different base book?

_Added after `wf_mom_lowvol` landed as the repo's best blind equity row. Runs:
`backtest/outputs/wf_{dma_ladder,final_stack}_lowvol/`. Reproduce by adding
`--book mom_lowvol` to any command in §Reproduce._

§2 and §3 gate "the best equity book", and while they were being run the answer
to what that is changed: `wf_mom_lowvol` (12-1 momentum inside the low-volatility
half, top 8) is now the leaderboard's best blind row at 28.89% / **1.44** /
−35.6%. An overlay verdict that only holds on the book it was measured against is
not a verdict about the overlay, so both studies were re-run on it.

**The base book is pinned at `top_n=8, vol_split=median`,** which is
`wf_mom_lowvol`'s own winner in 8 of 10 folds and its hindsight winner over the
whole span. Pinned that way over the blind window it returns **30.83% / 1.48 /
−38.5%**, which differs from the published 28.89% / 1.44 / −35.6% because that
run chose `top_n=25` in folds 1-2. **That control is therefore hindsight-pinned,
unlike the 12-1 book, which is a pure prior with nothing selected at all** — the
overlay comparison below is still internally valid, because the same book sits on
both sides of it, but the control's own number is not a blind one.

`mom_lowvol_picks` is asserted at runtime to reproduce
`wf_csmom_variants.mom_lowvol_weights` exactly before the first fold runs, so the
sleeve cannot drift from the one it claims to replicate.

| Cell | on 12-1 top-20 | on `mom_lowvol` top-8 |
|---|---|---|
| ungated control | 24.12% / 1.08 / -47.1% | **30.83% / 1.48 / -38.5%** |
| index MA100, pinned | 21.20% / 1.23 / -31.0% | 24.29% / **1.54** / **-17.7%** |
| index MA200, pinned | **16.11% / 0.92** / -38.2% | 24.67% / **1.50** / -24.0% |
| stock MA200, pinned | 24.21% / 1.08 / -45.0% | 30.20% / 1.47 / -37.7% |
| both MA100, pinned | 22.43% / 1.26 / -29.4% | 25.86% / **1.57** / **-16.6%** |
| **DMA ladder, BLIND** | **16.61% / 0.95 / -36.7%** | **21.19% / 1.21 / -41.8%** |
| sector top-3, pinned | 18.25% / 0.90 / -52.3% | 21.18% / 1.06 / -52.9% |
| sector top-5, pinned | 22.17% / 1.03 / -44.6% | 21.62% / 1.09 / -43.9% |
| **final stack, BLIND** | **14.01% / 0.80 / -57.3%** | **24.21% / 1.35 / -41.8%** |

### Three conclusions survive, one does not

**Both headline verdicts hold, and the DMA one holds more strongly.** Blind, the
ladder returns 21.19% / 1.21 / −41.8% against the ungated 30.83% / 1.48 / −38.5%
— it now costs 9.6 points of CAGR, 0.27 Sharpe *and* 3 points of extra drawdown,
where on the 12-1 book it at least bought drawdown back. The final stack loses
6.6 points of CAGR and 0.13 Sharpe. Neither overlay earns its place on either
book.

**The sector allow-mask is destructive on both books, and here the walk-forward
said so itself.** Top-3 costs 9.7 points of CAGR and 14 points of drawdown on
`mom_lowvol`. More tellingly, blind selection chose `nosec` — the mask switched
off — in **all ten folds**, having chosen `sec3` in all ten on the 12-1 book. The
one time the selector was given a book good enough that the mask could not help
it, it declined the mask unprompted.

**The 2020 fold failed the same way a third time.** On `mom_lowvol` the final
stack's blind drawdown is −41.8% against the pinned `nosec_ma200` cell's −24.0%,
and the entire difference is fold 4 choosing `regime_ma = 0` and entering COVID
unhedged. That is now three independent occurrences — `wf_regime_stack`'s fold 4,
§3's fold 4, and this one — of the selector making its worst choice in the one
year the choice mattered most.

**What does not survive is §2's attribution.** On the 12-1 book the index filter
is the destructive half (1.08 → 0.92 at MA200) and the stock gate is inert. On
`mom_lowvol` the sign flips: the index filter *raises* Sharpe (1.48 → 1.50 at
MA200, 1.54 at MA100) and roughly halves drawdown (−38.5% → −24.0% / −17.7%),
paying about six points of CAGR for it, while the stock gate stays inert (1.47 vs
1.48). **"The 200-DMA index filter is destructive" is a property of the book it
was measured on, not of the filter.**

The mechanism is not mysterious. A market-timing filter can only add
risk-adjusted value if it removes variance the book does not need. The 12-1
top-20 book's drawdown comes largely from single-name blowups the index filter
cannot see; `mom_lowvol` has already screened those out with its volatility
filter, so what remains of its −38.5% is market beta, which is exactly what an
index filter *can* remove. **Overlays that gate market exposure help books whose
residual risk is market risk, and hurt books whose residual risk is idiosyncratic
— and the only way to know which you have is to test both.**

**And the ladder's surface stops being a spike.** On the 12-1 book the `both`
Sharpe ran 0.89 → 1.26 → 0.95 across MA 50/100/200 — the notch that made it
overfit-shaped. On `mom_lowvol` MA100 and MA200 both work (1.54 and 1.50 on the
index gate). The narrow interior optimum was a feature of the pairing, which is
the sharper reading of the columbia audit's complaint: the *ladder* was not
necessarily overfit, the ladder-plus-that-book was.

### What this does not license

The best cell in the table — `both, MA100` on `mom_lowvol` at 25.86% / **1.57** /
**−16.6%** — is the highest Sharpe and the smallest drawdown anywhere in this
report, and it is **hindsight twice over**: the base book's `top_n` was pinned
after seeing which value won, and the MA length was picked after seeing this
table. Blind selection on this book got 1.21. It is a hypothesis worth a
prospective test, not a result.

---

## What these four studies add up to

**Every overlay tested here failed blind, on both base books.** The DMA ladder
and the final stack lose to doing nothing whether they gate the 12-1 top-20 book
or `mom_lowvol`, and `wf_regime_stack` reached the same verdict on the rotation
book. Six blind tests, six losses. **Train-Sharpe selection over an expanding
window buys market-timing insurance nearly every fold, and the insurance does not
pay for itself.**

But §5 is the more useful qualification: **the reason it fails is not that
market-timing filters are worthless.** On `mom_lowvol` a pinned 200-DMA index
filter raises Sharpe from 1.48 to 1.50 and halves the drawdown; on the 12-1 book
the identical filter takes Sharpe from 1.08 to 0.92. The overlay's sign depends
on whether the book's residual risk is market risk or idiosyncratic risk. What
fails reliably is the *selector* — it cannot tell those two cases apart from
train Sharpe, and in three separate studies it made its worst call in the one
year (2020) the call mattered most.

**The one overlay that keeps working is the one with no signal in it.** A
constant weight in an uncorrelated asset improves the gold-overlay book, improves
the EQ-STACK residual, and requires nothing to be predicted. Everything in this
repo that tries to *time* exposure has now been tested and has lost; the thing
that just *holds* a second asset class has been tested twice and won twice.

**And the classical signals lose to the concentrated book they dilute.** TSMOM at
243 names returns 11.20%; the same panel ranked 12-1 and cut to 20 names returns
24.12%. The MACD clip axis walks the book from 216 names to 52 and the return
improves monotonically the whole way. The signal is not doing the work — the
book width is.

---

---

## Coverage ledger — where the repo's strategy table now stands

_Snapshot at 2026-07-29, taken after these four studies landed. Indexed against
`results/record/provenance/TAXONOMY.md` §2 STRATEGIES: 42 unique entries, of which #37 (Shaktimaan) is
**archived — source lost**, leaving **41** rows that could in principle carry a
blind number. Rows below are matched by name, not by number, in case the table is
renumbered. Every "blind-tested" claim was checked against an artefact on disk,
not against a report's own summary._

**Headline: 27 of 41 are blind-tested, 7 are genuinely open, and the remaining 7
are justified skips or covered by decomposition.** This report contributes 4 of
the 27 (the three classical books and EQ-STACK) and re-tests 2 more (the two
overlays). Updated 2026-07-29 after `wf_fable_swings` completed all six of its
sleeves, which closed the last in-flight bucket.

### Blind-tested — 27

| Row | Run |
|---|---|
| Momentum Top-15 | `wf_momentum_pit` |
| Keep-Winners Rotation 7/3 | `wf_rotate3` |
| Bull-Score 9-Point / Hitpicks V6 | `wf_hitpicks` |
| Fresh Breakout / Donchian | `wf_donchian_top500`, `wf_donchian_top750` |
| FABLE-15 Risk-Adjusted Momentum | `wf_ram15` |
| **Hedged Momentum Stack / EQ-STACK** | **`wf_eqstack` (§4 — mixed posture, labelled per sleeve)** |
| Swing sleeve — VCP | `wf_swing_vcp` |
| Swing sleeve — breakout | `wf_swing_breakout` |
| Swing sleeve — pullback | `wf_swing_pullback` |
| Swing sleeve — Stage 2 | `wf_swing_stage2` |
| Swing sleeve — episodic | `wf_swing_episodic` |
| Breadth-Gated Breakout Book (SWING-X) | `wf_swing_swingx` |
| **Trend Following, 12-month (TSMOM)** | **`wf_classical_tsmom` (§1)** |
| **Trend Following, MACD-style** | **`wf_classical_macd`, `wf_classical_macd_ext` (§1)** |
| **Intermediate blend** | **`wf_classical_intermediate` (§1)** |
| Relative-Strength Rotation Top-50 (CSMOM 12-1) | `wf_relative_strength` |
| Calm-Momentum Top-100 (`mom_lowvol`) | `wf_mom_lowvol` |
| Vol-scaled CSMOM | `wf_csmom_volscaled` |
| 52-week-high sleeve | `wf_high52w` |
| Trend-quality sleeve | `wf_trend_quality` |
| Changepoint-lite sleeve | `wf_cpd_lite` |
| Calm-Momentum Top-20 / Fresh-Strength | `wf_calm_fresh` |
| Swing method 6 — multi-timeframe trend | `wf_mtf_trend` |
| Fresh Anti-Chase Top 10 *(spec)* | `wf_mlive_anti_chase` |
| Core-Satellite Anti-Chase *(spec)* | `wf_mlive_core_satellite` |
| Breadth-Adaptive Rotation *(spec)* | `wf_mlive_breadth` |
| Winner Trail *(spec)* | `wf_mlive_winner_trail` |

### Justified skip — 5

| Row | Reason |
|---|---|
| Long-only vol-scaled baseline (`long_only`) | A reference book — "hold everything, inverse-vol sized" — not a selection hypothesis. Its one distinguishing feature is vol targeting, and that is adjudicated in [`LEAP_VOLTARGET_REPORT.md`](LEAP_VOLTARGET_REPORT.md): 22.30%/−23.73% → 19.58%/−26.40%. |
| AI Momentum (LSTM / DMN) | Already trained walk-forward; net-negative after costs. The failure is a turnover-versus-signal problem downstream of hyperparameters, and a walk-forward can only re-select hyperparameters. Retraining cost is in GPU-hours. |
| AI Momentum, cost-aware (DMN v2) | Same, and it already reports 0.5% CAGR / 0.52 Sharpe. |
| AI Momentum (TFT / Transformer) | Same, plus ~0.8 correlation with every plain momentum book, so it cannot diversify one either. |
| Cash long-short TSMOM reference | Structurally not deployable: Indian cash equity has no practical short leg. A blind number would measure a portfolio nobody can hold. |

### Covered by decomposition, never run as one combined artefact — 2

| Row | What was tested instead |
|---|---|
| Concentration boost overlay (`boost.py`) | Its four experiment families are each blind elsewhere: the **concentration ladder** in [`LEAP_CAGRFIRST_REPORT.md`](LEAP_CAGRFIRST_REPORT.md) §2, **faster momentum** in [`LEAP_FASTREV_REPORT.md`](LEAP_FASTREV_REPORT.md), **sleeve ensembles** in the ML allocator/mix-timer reports, and the **200-DMA regime filter** in §2/§3 of this report — `boost`'s family-3 filter is literally the `index_ma200` cell measured above (16.11% / 0.92 against the ungated 24.12% / 1.08). What has never been run is the specific stack of all four at once. |
| Consensus Vote Book | Its three lenses — the controlled score, CSMOM top-50 and `mom_lowvol` — are each blind-tested individually (`wf_calm_fresh`, `wf_relative_strength`, `wf_mom_lowvol`). The ≥2-of-3 vote itself has not been run; its own written spec calls it diagnostic rather than production. |

### Open — 0 _(was 7; closed 2026-08-01)_

**All seven remaining rows have now been run blind.** The six swing methods
needed an event-replay harness with entry *and* exit signal panels, which is a
different piece of machinery from the portfolio-mode driver every run in this
report uses; that driver now exists as `backtest/wf_swing_methods.py`, and it
imports the original `strat_*.py` `build()` functions rather than transcribing
them. Its simulator is a port of `strategies/swing_methods/sim.py` that
reproduces the original bit-for-bit (max NAV gap `0.0`) at the original's own
0.2%/side cost, so both cost conventions could be reported side by side.

| Row | Run | Blind CAGR / Sharpe / MaxDD |
|---|---|---|
| Swing method 1 — Kaufman %-swing | `wf_swingm_kaufman_leaderboard` | 4.10% / 0.30 / -61.8% |
| Swing method 2 — Gann 3-day swing | `wf_swingm_gann_leaderboard` | 4.51% / 0.32 / -43.5% |
| Swing method 3 — Taylor pullback | `wf_swingm_taylor_leaderboard` | 8.55% / 0.52 / -46.9% |
| Swing method 4 — flag / pennant proxy | `wf_swingm_flag_leaderboard` | 0.42% / 0.10 / -43.3% |
| Swing method 5 — 20-day Donchian | `wf_swingm_breakout_leaderboard` | 15.05% / 0.74 / -54.6% |
| Swing method 7 — MTF + RS + sector | `wf_swingm_mtfrs_leaderboard` | 6.22% / 0.41 / -43.9% |
| **Weighting Overlays** (momentum-live spec) | `wf_weighting_overlays` | 19.19% / 1.04 / -41.3% |

Full studies: [`SWING_METHODS_BLIND_REPORT.md`](SWING_METHODS_BLIND_REPORT.md).
Both close the same way every other overlay family in this report closed — the
weighting overlays lost to plain equal weight blind, and blind selection chose an
overlay in all ten folds anyway.

34 + 5 + 2 + 0 = 41.

**Do not quote this as 41/41 blind.** Coverage is **34/41 blind**; the remaining
7 are 5 justified skips and 2 decompositions, each carrying its documented number
and its reason. Nothing is open, but not everything was walked forward.

The single index over all 41 rows, with the skips and in-sample numbers carried
alongside the blind ones, is
[`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md).

## Reproduce

```bash
cd backtest

# study 1 — the classical books
python3 studies/wf_classical_overlays.py --study classical --family tsmom        --out outputs/wf_classical_tsmom          # ~20s
python3 studies/wf_classical_overlays.py --study classical --family intermediate --out outputs/wf_classical_intermediate   # ~50s
python3 studies/wf_classical_overlays.py --study classical --family macd         --out outputs/wf_classical_macd           # ~30s
python3 studies/wf_classical_overlays.py --study classical --family macd \
  --grid "w=0;clip=0.0,0.25,0.5,0.65,0.8" --out outputs/wf_classical_macd_ext                                      # ~35s

# study 2 — the DMA ladder, plus the ungated control and every pinned cell
python3 studies/wf_classical_overlays.py --study dma --out outputs/wf_dma_ladder                                           # ~85s
python3 studies/wf_classical_overlays.py --study dma --grid "mode=none;ma_len=200" \
  --no-full-reference --out outputs/wf_dma_ladder/control_nogate
for m in index stock both; do for L in 50 100 200; do
  python3 studies/wf_classical_overlays.py --study dma --grid "mode=$m;ma_len=$L" \
    --no-full-reference --out "outputs/wf_dma_ladder/fixed_${m}_ma${L}"
done; done

# study 3 — the final stack, plus the overlay ablations
python3 studies/wf_classical_overlays.py --study finalstack --out outputs/wf_final_stack                                   # ~50s
for g in "sector_k=0;regime_ma=0" "sector_k=3;regime_ma=0" "sector_k=5;regime_ma=0" \
         "sector_k=0;regime_ma=200" "sector_k=3;regime_ma=200"; do
  python3 studies/wf_classical_overlays.py --study finalstack --grid "$g" --no-full-reference \
    --out "outputs/wf_final_stack/fixed_$(echo "$g" | sed 's/sector_k=/sec/;s/;regime_ma=/_ma/')"
done

# study 4 — EQ-STACK (reads whichever VCP curves exist)
python3 studies/wf_classical_overlays.py --study eqstack --out outputs/wf_eqstack                                          # ~5s

# study 5 — the same two overlay studies over the mom_lowvol base book
python3 studies/wf_classical_overlays.py --study dma        --book mom_lowvol --out outputs/wf_dma_ladder_lowvol
python3 studies/wf_classical_overlays.py --study finalstack --book mom_lowvol --out outputs/wf_final_stack_lowvol
python3 studies/wf_classical_overlays.py --study dma --book mom_lowvol --grid "mode=none;ma_len=200" \
  --no-full-reference --out outputs/wf_dma_ladder_lowvol/control_nogate
```

`--book` accepts `mom121` (default, the pinned 12-1 top-20) or `mom_lowvol`
(pinned at `top_n=8, vol_split=median`). It applies to the `dma` and
`finalstack` studies.

| Artefact | Path |
|---|---|
| Script (all four studies) | `backtest/studies/wf_classical_overlays.py` |
| Classical books | `backtest/outputs/wf_classical_{tsmom,intermediate,macd,macd_ext}/` |
| DMA ladder + control + 9 pinned cells | `backtest/outputs/wf_dma_ladder/` |
| Final stack + 5 ablations | `backtest/outputs/wf_final_stack/` |
| EQ-STACK, 5 variants | `backtest/outputs/wf_eqstack/` |
| Same overlays over `mom_lowvol` (§5) | `backtest/outputs/wf_{dma_ladder,final_stack}_lowvol/` |

Each walk-forward directory carries the standard contract — `summary.json`,
`equity_curve.csv`, `folds.csv`, `config.json`,
`full_period_reference_curve.csv`. `wf_eqstack/` carries `summary.json`,
`config.json` and one `equity_curve_<variant>.csv` per variant.

## Shared caveats

- **Every caveat from the main leaderboard still applies**, in particular that
  each fold's backtest starts flat — roughly one extra full-book round trip per
  year charged against every curve here — and that ten annual folds is ten
  observations. None of the Sharpe differences under ~0.15 in this report are
  distinguishable from noise at that sample size.
- **The pinned cells in §2 and §3 are hindsight**, and are labelled as such
  everywhere they appear. They are single-combo reruns of grid points, shown as
  complete tables so that no cell is cherry-picked; the blind row is the one that
  belongs on the leaderboard.
- **Selection is by train Sharpe throughout**, which §2 and §3 both give reasons
  to distrust for overlay questions specifically. `--select-by calmar` and
  `--select-by cagr_pct` are supported on all four studies if someone wants to
  test how load-bearing that is; this report does not, because re-running a
  failed overlay under a second objective until it passes is the thing the
  protocol exists to prevent.
- **The sector gate in §3 is below the repo's own coverage bar** (58.4% worst
  year against 60%). Its negative verdict survives because the bias runs in the
  gate's favour; a positive verdict at this coverage would not have been
  reportable.
- **§5's `mom_lowvol` control is hindsight-pinned**, at the `top_n` its own
  walk-forward selected. The overlay comparison is internally valid because the
  same book sits on both sides, but that control's 30.83% is not a blind number
  the way the 12-1 book's 24.12% is.
- **`NIFTY500_TRI.csv` ends 2026-04-24**, so 45% of the 2026 fold's index-gate
  state in §2 and §3 is carried forward rather than live. Both sections report
  the through-2025 figures alongside, and neither verdict depends on 2026.
