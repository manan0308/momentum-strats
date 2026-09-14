# Anchored asset-mix timer — can ML time equity vs gold vs gilt vs cash?

> **CAGR convention.** This study annualises on **252 trading days**. Every
> other family in `results/` — and `engine.performance_metrics` — uses **365.25
> calendar days**. The figures below are internally consistent and safe to compare
> *within* this report, but its headline **23.84%** becomes **23.39%** on the
> repo-wide convention. [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../record/MASTER_TABLE_ALL_STRATEGIES.md)
> carries the re-annualised figure so its sort stays apples-to-apples; the
> difference is arithmetic, not a correction, and Sharpe/MaxDD are unaffected.


**No.** Not at monthly frequency, not with these features, not with any of the
three models, at either anchor, under any seed, at either cost level.

The blind-window verdict, 2020-01-02 → 2026-07-24:

| | CAGR | **Sharpe** |
|---|---:|---:|
| **static anchor** (55% equity / 40% gold / 5% cash) | 22.34% | **1.497** |
| best ML tilt on that anchor (HistGB, 3-seed) | 23.56% | **1.481** |
| primary model (regularized logistic) | 23.84% | **1.478** |
| **static 60/40 anchor** | 23.61% | **1.483** |
| best ML tilt on *that* anchor | 23.90% | **1.463** |

The models beat the static anchor on CAGR and on alpha. They lose on Sharpe.
And the reason they win on CAGR turns out not to be timing at all: **freezing
each model's own average tilt and holding it constant for six and a half years
scores better than the model does** — 1.492 against 1.478 — and it does so for
all six model/anchor combinations tested. Dealing the model's monthly tilts out
to the *wrong months* leaves performance unchanged. There is no month-to-month
information here.

That is the headline. The rest of this document is what was built, what the
number means, and — the part worth keeping — the three independent diagnostics
that make "no timing signal" a measurement rather than an opinion.

Implementation, tests and artefacts: `backtest/studies/ml_mix_timer/`.
Generated 2026-07-29.

---

## 1. Why this was built the way it was

The predecessor study (`ML_ALLOCATOR_REPORT.md`) trained three architectures up
to a Momentum Transformer to allocate between nine sleeves, and lost to a static
blend by 0.10 Sharpe at 10bps and 0.35 at 50bps. Its diagnosis had two parts,
and this study is the direct consequence of both.

**One: allocating between our strategies is a no-op.** The six equity sleeves
were 0.84 correlated on the blind window. Only the asset-class decision matters.
Confirmed again here on the same window:

| | equity | gold | gilt |
|---|---:|---:|---:|
| equity | 1.000 | 0.064 | -0.002 |
| gold | 0.064 | 1.000 | 0.008 |
| gilt | -0.002 | 0.008 | 1.000 |

So this study drops the sleeve-selection dimension entirely. Four assets:
`equity` (the `wf_rotate3` walk-forward OOS curve), `gold` (GOLDBEES), `gilt`
(LTGILTBEES, genuinely absent before 2019-11 and masked, never back-filled),
`cash` at 0%.

**Two: an unanchored model collapses to equal weight.** Its conviction decayed
every year as the training window grew and bottomed out in 2025 — the one year
conviction was worth anything — leaving it holding 11.6% gold through a +70%
gold year against a 50% cap it was free to use.

So the model here never chooses a portfolio. It chooses a **bounded deviation**
from one. Each month it may move at most **±15 percentage points per asset**
away from the anchor, hard-clipped, and the clip is enforced by an exact
Euclidean projection onto `{sum(tilt) = 0, |tilt| ≤ 15pp, weight ≥ 0}`. With no
edge the tilts are noise inside the clip and the book degrades towards the
*champion*, not towards equal weight. The downside is bounded by construction,
which is what converts "does ML beat the champion" from an open bet into a
measurable increment.

### The anchor

`wf_gold_overlay_ext` walk-forwards one knob — the static gold weight — and its
blind folds chose 0.4 for 2020 through 2024 and 0.5 for 2025 and 2026. An
investor standing at the end of 2019 would have taken the fold-4 choice, 40%
gold. Two anchors are run and both are reported, so the verdict cannot rest on
the choice:

- **`primary`** — 55% equity / 40% gold / 5% cash. The five points of cash give
  the model a liquidity bucket it can tilt out of as well as into.
- **`sixty_forty`** — 60/40, the undiluted champion mix, and the blend the
  previous report published at Sharpe 1.462.

### Features and models

Fifteen features per `(month, asset)` row, all strictly causal. **Per asset (9):**
trailing 1/3/6/12-month return, 3-month annualised vol, three
volatility-normalised MACD z-scores at (8,24), (16,48), (32,96), and drawdown
from the trailing 252-day high. **Cross-asset (6):** PIT Nifty 500 breadth (share
of members above their 200DMA), NIFTY500 drawdown from its 252-day high,
gold-minus-equity 3-month relative strength, changepoint severity on the equity
curve at 21 and 63 days (adapted from
`strategies/columbia/code/tft.py::_cpd_score`), and the gilt ETF's trailing
3-month return as an India 10-year yield proxy.

Rows are **pooled** with no asset identifier among the features, which triples
the sample and — more importantly — stops the model learning "gold is the good
one" from the level of gold's training-window returns. It can only learn
relationships between an asset's *state* and its *relative* next-month outcome.

Three models, covering both variants of the brief:

| model | target | mapping to tilt |
|---|---|---|
| regularized logistic (`C=0.05`) | beats the cross-asset average next month? | 25pp probability edge saturates the clip |
| HistGB (depth 3, `max_features=0.7`, 3 seeds) | same | same |
| ridge (`alpha=10`) | signed excess over that average | 3% predicted monthly edge saturates the clip |

Both gains are fixed a priori and never tuned. The **logistic** was designated
primary in advance as the simplest regularized member of variant (a) — not
picked after seeing the table.

### Protocol

| | |
|---|---|
| Blind window | **2020-01-02 → 2026-07-24** (1,623 sessions, 80 monthly decisions) |
| Decisions | monthly; executed at the **next** close, first return the session after |
| Retrain | yearly, expanding. The model trading year *Y* sees only rows whose **label window closed** on or before 31 Dec *Y-1* — December's row would otherwise peek into January |
| Training rows | 177 for the 2020 fold, growing to 454 for 2026 |
| Cost | 10bps one-way on tilt turnover; re-scored at 50bps |
| Seeds | 3 for HistGB, the only stochastic estimator |

**The pre-2017 training extension.** `wf_rotate3`'s OOS curve starts 2017-01-02,
which would leave the first fold ~36 monthly observations. For **training rows
only** the equity series is extended back to 2014 using the full-period
reference curve, which is in-sample. The bias is one-directional and it is
measured: over the shared 2017+ window the in-sample curve returns 20.71% at
Sharpe 0.982 against the honest curve's 19.31% at 0.971, correlation 0.933. So
the extension makes equity look about 1.4 points a year better than it was, in
the training window only. Two guards: a test asserts no in-sample session
reaches 2017, let alone the blind window; and the entire study is re-run with
the extension switched off (§6). The verdict is the same either way.

---

## 2. The result

Every row is the identical blind window, the identical monthly cadence, the
identical execution lag and the identical 10bps cost. Benchmarks are interleaved
with models because the benchmark is the bar, not a footnote.

| strategy | CAGR | **Sharpe** | Sortino | MaxDD | Calmar | α vs N500 | β | turnover/yr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| equal-weight risky (equity/gold/gilt) | 17.57% | **1.569** | 2.219 | -15.99% | 1.099 | 12.33% | 0.30 | 0.5× |
| equal-weight all four | 13.00% | 1.568 | 2.213 | -12.10% | 1.075 | 9.24% | 0.23 | 0.5× |
| **static anchor `primary`** | **22.34%** | **1.497** | 2.100 | -23.75% | 0.940 | **13.86%** | 0.50 | 0.5× |
| **static anchor `sixty_forty`** | **23.61%** | **1.483** | 2.076 | -25.50% | 0.926 | **14.39%** | 0.54 | 0.5× |
| mix timer, HistGB, `primary` | 23.56% | 1.481 | 2.084 | -22.49% | 1.048 | 14.66% | 0.52 | 1.8× |
| **mix timer, logistic, `primary`** (primary model) | **23.84%** | **1.478** | 2.071 | -24.60% | 0.969 | **14.72%** | 0.53 | 0.7× |
| mix timer, ridge, `primary` | 23.13% | 1.469 | 2.056 | -24.36% | 0.949 | 14.29% | 0.52 | 0.8× |
| mix timer, HistGB, `sixty_forty` | 23.78% | 1.466 | 2.057 | -23.76% | 1.001 | 14.52% | 0.55 | 1.8× |
| mix timer, ridge, `sixty_forty` | 23.71% | 1.465 | 2.047 | -25.74% | 0.921 | 14.40% | 0.55 | 0.7× |
| mix timer, logistic, `sixty_forty` | 23.90% | 1.463 | 2.045 | -25.34% | 0.943 | 14.50% | 0.56 | 0.7× |
| gold-overlay champion (`wf_gold_overlay_ext`) | 22.06% | 1.435 | 2.018 | -25.52% | 0.864 | 13.19% | 0.53 | — |
| *NIFTY_MIDCAP150 buy & hold* | *21.94%* | *1.140* | *1.496* | *-38.67%* | *0.568* | *7.15%* | *0.99* | — |
| equity book alone (`wf_rotate3`) | 23.60% | 1.099 | 1.504 | -37.57% | 0.628 | 10.59% | 0.88 | — |
| *NIFTY500 buy & hold* | *13.97%* | *0.824* | *1.096* | *-38.30%* | *0.365* | *0.00%* | *1.00* | — |

Reading it straight:

- **Every model loses to its own anchor on Sharpe.** 1.478 / 1.481 / 1.469
  against 1.497 on `primary`; 1.463 / 1.466 / 1.465 against 1.483 on
  `sixty_forty`. Six comparisons, six losses.
- **Every model beats its anchor on CAGR and alpha.** +1.5 points of CAGR and
  +0.9 points of alpha for the primary model. §3 shows this is not timing.
- **The anchoring worked as engineering.** The worst model trails its anchor by
  0.02 Sharpe. The unanchored allocator trailed by 0.10 at 10bps and 0.35 at
  50bps. Turnover is 0.7×/yr against that study's 8.1×. The bound held.
- **Everything here beats the gold-overlay champion and both indices**, but so
  does the anchor, and the anchor is what the models had to beat.

### A caveat about equal weight

Equal-weight across the three risky assets posts the highest Sharpe in the table
(1.569) on 17.57% CAGR. It is not the same kind of book: 10.69% vol and beta
0.30 against the anchor's 14.14% and 0.50, because a third of it sits in a
low-volatility bond ETF. On a Sharpe-only mandate it wins outright; on CAGR and
alpha it trails the anchor by 4.8 and 1.5 points. Levering it to the anchor's
volatility would close much of the CAGR gap, and cash here earns 0%, so this
comparison should not be pushed further than it goes. It is stated because it
is true, not because it changes the ML verdict — the models lose to the anchor
and to equal weight alike.

### Seed spread

| model / anchor | seed Sharpes | range |
|---|---|---:|
| HistGB, `primary` | 1.479 / 1.476 / 1.486 | 0.010 |
| HistGB, `sixty_forty` | 1.469 / 1.455 / 1.473 | 0.018 |

**No seed of any model at any anchor beat that anchor's Sharpe.** The best run in
the whole study (HistGB seed 2 on `primary`, 1.486) still trails 1.497. The
verdict does not depend on seed choice, which is the usual way a result like
this gets talked out of. Logistic and ridge are deterministic and have no seed
dimension; `max_features=0.7` was set on HistGB specifically so its three seeds
would fit genuinely different models rather than report a vacuous zero spread.

### Cost sensitivity

| strategy | Sharpe @10bps | Sharpe @50bps | Δ |
|---|---:|---:|---:|
| static anchor `primary` | 1.497 | **1.483** | -0.014 |
| static anchor `sixty_forty` | 1.483 | 1.470 | -0.013 |
| mix timer, logistic, `primary` | 1.478 | 1.458 | -0.020 |
| mix timer, ridge, `primary` | 1.469 | 1.448 | -0.021 |
| mix timer, HistGB, `primary` | 1.481 | **1.433** | -0.048 |

Costs are not the story this time. The gap widens from 0.019 to 0.025 Sharpe for
the primary model — nothing like the threefold widening that decided the
previous study, because the anchor holds turnover to 0.7×/yr. HistGB, the only
model that trades much (1.8×), is the only one that suffers, and it moves from
best model to worst.

---

## 3. Why it lost — three diagnostics that all say "no timing"

### 3.1 Freezing the tilt beats using it

The decisive control. Take each model's **average** tilt over the whole blind
window, hold it constant at every rebalance, and re-simulate. That is the
model's static opinion with all the timing removed — a book that could have been
written down in January 2020 and never touched.

| model (anchor `primary`) | real Sharpe | **frozen-tilt Sharpe** | real CAGR | frozen CAGR |
|---|---:|---:|---:|---:|
| logistic | 1.478 | **1.492** | 23.84% | 23.58% |
| HistGB | 1.481 | **1.491** | 23.56% | 23.37% |
| ridge | 1.469 | **1.494** | 23.13% | 23.23% |

| model (anchor `sixty_forty`) | real Sharpe | **frozen-tilt Sharpe** |
|---|---:|---:|
| logistic | 1.463 | **1.475** |
| HistGB | 1.466 | **1.472** |
| ridge | 1.465 | **1.478** |

**Six out of six: the frozen version scores higher than the live model.** All of
the CAGR advantage over the anchor, and more than all of the Sharpe, comes from
*being at a different constant mix* — not from moving. The month-to-month
variation is a small net negative.

And the constant it discovered is unremarkable. The primary model's average
tilt is equity **+3.6pp**, gold **+1.3pp**, gilt 0, cash **−4.9pp**: it empties
the 5% cash bucket into equity. On the `sixty_forty` anchor, which has no cash
bucket to empty, the average tilt collapses to equity +1.1pp / gold −1.1pp — and
the model still loses, 1.463 against 1.483. Strip out "hold less cash" and there
is essentially nothing left.

### 3.2 The tilts work as well on the wrong months

Take the model's own 80 monthly tilt vectors and deal them out in random order —
same tilts, same magnitudes, same distribution, no correspondence to the state
of the market. Repeat 200 times.

| model (anchor `primary`) | real | shuffled mean | shuffled 5th–95th | **real's percentile** |
|---|---:|---:|---:|---:|
| logistic | 1.478 | 1.486 | 1.429 – 1.543 | **41st** |
| HistGB | 1.481 | 1.471 | 1.390 – 1.562 | **59th** |
| ridge | 1.469 | 1.489 | 1.446 – 1.527 | **22nd** |

The real ordering sits at the 41st percentile of its own random reorderings for
the primary model, the 22nd for ridge, the 59th for HistGB. Two of three are
below the median. If the model knew *when* to tilt, its own ordering would sit
in the tail of that distribution; instead it lands in the middle. The
`sixty_forty` anchor gives the same picture (42nd, 60th, 31st).

### 3.3 It did not tilt to gold in 2025, or to equity in 2023

This is where the previous study failed most visibly, so it is worth being
precise about what changed and what did not.

2025 was the test case: the equity book returned **+0.7%** and gold returned
**+70.4%**. The primary model's gold weight at each month-end of 2025 (%),
against an anchor of 40% and a ceiling of 55%:

| Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 39.6 | 39.8 | 39.9 | 38.0 | 41.3 | 40.8 | 42.2 | 42.2 | 39.8 | 45.7 | 47.9 | 46.6 |

Gold's cumulative 2025 gain at those same month-ends: +7%, +10%, +15%, +22%,
+23%, +24%, +27%, +32%, +48%, +55%, +62%, +70%.

This is better than the predecessor, which never left the neighbourhood of equal
weight. The weight does rise, and it ends the year above the anchor. But it
rises **in October, after gold had already gained 48%**, it peaks at 47.9%
against a 55% ceiling, and in September — with gold up 48% for the year — it was
*below* the anchor at 39.8%. It is a lagging trend-follower on a signal it had
twelve months to read.

2023 is the mirror test: the equity book's best blind year, +40.9%. Average
equity weights by year for the primary model:

| year | equity | gold | gilt | cash | mean tilt L1 |
|---|---:|---:|---:|---:|---:|
| 2020 | 57.8 | 41.9 | 0.0 | 0.3 | 0.107 |
| 2021 | 61.5 | 38.5 | 0.0 | 0.0 | 0.138 |
| 2022 | 60.5 | 39.5 | 0.0 | 0.0 | 0.124 |
| **2023** | **59.0** | **40.9** | 0.0 | 0.1 | 0.106 |
| 2024 | 61.3 | 38.7 | 0.0 | 0.0 | 0.138 |
| **2025** | **58.0** | **42.0** | 0.0 | 0.0 | 0.113 |
| 2026 | 48.9 | 51.1 | 0.0 | 0.0 | 0.222 |

**No.** 2023's average equity weight (59.0%) is *lower* than 2021's (61.5%) and
2024's (61.3%), neither of which was a standout equity year. The spread across
the first six years is under three percentage points on either asset. The only
year that looks decisive is 2026 — a partial year, eight decisions — where the
model finally goes 51% gold.

Gilt never received a single percentage point in any month of any year.

### 3.4 It has no conviction, and the clip is not what is stopping it

The brief's diagnostic: always clipped means the model wants to be unanchored;
never clipped means it has nothing to say.

| model / anchor | months | months at the ±15pp clip | clip rate | mean tilt L1 | max abs tilt |
|---|---:|---:|---:|---:|---:|
| logistic, `primary` | 80 | **0** | 0.0% | 0.131 | 10.7pp |
| ridge, `primary` | 80 | **0** | 0.0% | 0.092 | 8.7pp |
| HistGB, `primary` | 240 | 14 | 5.8% | 0.160 | 15.0pp |
| logistic, `sixty_forty` | 80 | **0** | 0.0% | 0.073 | 12.4pp |
| ridge, `sixty_forty` | 80 | **0** | 0.0% | 0.046 | 9.8pp |
| HistGB, `sixty_forty` | 240 | 9 | 3.8% | 0.109 | 15.0pp |

The two linear models **never once** reached the clip in 80 months. The primary
model's largest single tilt all window was 10.7pp of an available 15pp, and
about 10pp of its 0.131 mean L1 is the constant cash drain, leaving roughly
3pp of genuine month-to-month movement. The ±15pp bound is not the binding
constraint — the model's own lack of conviction is. Loosening the clip would
not have helped; the tests confirm the clip binds hard when a tilt actually
demands it (391 of 400 deliberately extreme draws land exactly on it).

### 3.5 What it did learn is sensible, and does not pay

Coefficients of the primary model, fitted on every admissible row as a
diagnostic (this fit is never traded):

| feature | coef | | feature | coef |
|---|---:|---|---|---:|
| `dd_252` | **-0.279** | | `ret_21` | +0.076 |
| `ret_252` | **+0.223** | | `n500_dd_252` | +0.072 |
| `vol_63` | +0.191 | | `macd_16_48` | -0.068 |
| `breadth_200dma` | -0.132 | | `gilt_ret_63` | +0.050 |
| `macd_8_24` | -0.131 | | `ret_126` | +0.018 |
| `ret_63` | +0.112 | | `cpd_nu_63` | -0.009 |
| `macd_32_96` | +0.086 | | `cpd_nu_21` | -0.001 |
| `gold_equity_rs_63` | -0.083 | | | |

The two largest are exactly what a cross-asset momentum model should learn: an
asset deep in its own 252-day drawdown is *less* likely to outperform next
month, and one with strong 12-month momentum is *more* likely. That is
time-series momentum, correctly signed, discovered without supervision.

It just does not pay. The largest coefficient is 0.28 on a standardised feature,
which moves a probability by a few points, which the gain maps to a tilt of two
or three percentage points, which across four assets with 0.06 correlation moves
the book almost not at all. Both changepoint-severity features are effectively
zero — the same finding as the previous study, where the CPD block also
contributed nothing.

---

## 4. Straight answers

**Does the anchored ML mix timer beat the static anchor?**
**No.** Not on Sharpe: 1.478 vs 1.497 on `primary`, 1.463 vs 1.483 on
`sixty_forty`, and the same sign for all three models on both anchors. It does
beat it on CAGR (23.84% vs 22.34%) and alpha (14.72% vs 13.86%) — but §3.1 shows
that entire margin is a constant re-anchoring, reproducible by a book with no
model in it at all.

**Does it beat the gold-overlay champion?**
**Yes**, 1.478 vs 1.435 — but so does the static anchor (1.497), so the ML adds
nothing to that comparison.

**Does it beat equal weight?**
**On CAGR and alpha, yes** (23.84% vs 17.57% and 14.72% vs 12.33%). **On Sharpe,
no** — 1.478 against 1.569, on a book carrying 32% more volatility. So does the
anchor. See the caveat in §2.

**Did it tilt toward gold in 2025?**
**Late and partially.** From 39.6% in January to 47.9% in November, against a
55% ceiling — but the move came in October, after gold had already gained 48%,
and in September it was below the anchor. Better than the predecessor's flat
11.6%, and still not the decision the year called for.

**Did it tilt toward equity in 2023?**
**No.** 59.0% average equity, lower than 2021 and 2024.

**How often did it hit the ±15pp clip?**
The two linear models: **never**, in 80 months. HistGB: 5.8% of months. Under
the brief's own reading, that is the "no conviction" end of the scale, not the
"wants to be unanchored" end.

**Does the anchoring itself work?**
**Yes, and this is the one clear success.** The worst model trails its anchor by
0.02 Sharpe where the unanchored allocator trailed by 0.10–0.35, and turnover is
0.7×/yr against 8.1×. The design goal — bounded downside — was met exactly. It
is the scientific goal that failed.

**Is there monthly timing information in these features?**
**Not that any of these three models can extract.** Three independent
diagnostics agree: the frozen tilt beats the live one (6/6), the shuffled
ordering is as good as the real one (2 of 3 models below the median of their own
shuffles), and the yearly weights barely move across six years.

---

## 5. Where the year-by-year money actually went

| year | logistic | HistGB | ridge | anchor `primary` | anchor 60/40 | gold overlay | equity alone | EW risky | NIFTY500 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2020 | 46.6 | 48.3 | 43.2 | 44.0 | 47.2 | 43.7 | 57.4 | 32.6 | 15.4 |
| 2021 | 16.8 | 15.6 | 17.1 | 15.6 | 17.3 | 18.5 | 33.4 | 9.5 | 30.2 |
| 2022 | 13.4 | 11.9 | 14.0 | 13.1 | 13.8 | 13.4 | 13.6 | 9.4 | 3.0 |
| 2023 | 31.0 | 30.8 | 29.5 | 28.2 | 30.4 | 27.2 | 40.9 | 20.8 | 25.8 |
| 2024 | 15.6 | 16.3 | 15.1 | 14.7 | 15.4 | 15.2 | 12.0 | 14.0 | 15.2 |
| 2025 | 27.4 | 25.7 | 26.6 | 25.8 | 25.8 | 27.5 | **0.7** | 23.8 | 6.7 |
| 2026 | 5.9 | 6.6 | 6.1 | 5.3 | 5.5 | 0.1 | 3.3 | 4.9 | -4.0 |

The primary model beats the `primary` anchor in every single year — by 0.3 to
2.8 points — which looks like consistent skill until §3.1 explains it: it is
simply carrying 5 points less cash, every year, in a window where every asset
except cash made money. The 60/40 anchor, which also carries no cash, beats it
in 2020, 2021 and 2022 with no model involved. The other two models are not even
consistent: HistGB trails the anchor by 1.2 points in 2022 and ridge trails it
by 0.8 in 2020.

2025 is the year that separates the whole family from the equity book: gold
carried +25.8% while the equity sleeve delivered +0.7%. The anchor collected
that by construction. The model added 1.6 points on top of the anchor, of which
the frozen-tilt control attributes essentially all to holding less cash.

---

## 6. Robustness

**Without the pre-2017 in-sample training extension** — training starts 2018, the
first fold sees 36 months instead of 60:

| strategy | CAGR | Sharpe |
|---|---:|---:|
| static anchor `primary` | 22.34% | **1.497** |
| static anchor `sixty_forty` | 23.61% | **1.483** |
| mix timer, HistGB, `primary` | 22.73% | 1.481 |
| mix timer, logistic, `primary` | 23.14% | 1.465 |
| mix timer, ridge, `primary` | 21.97% | 1.442 |

Every model is the same or worse, and none beats either anchor. The verdict does
not depend on the extension.

**Both anchors** are reported throughout, and the sign of the result is identical
on both. **Three seeds** on the one stochastic model, none of which beats its
anchor. **Two cost levels**, both of which preserve the ordering.

---

## 7. Why the numbers can be trusted

`backtest/studies/ml_mix_timer/tests.py` — **22/22 passing** — pins the specific ways a
walk-forward allocation study produces a wrong answer that still looks
plausible.

1. **Features are causal.** Rebuilding every feature on a panel truncated 18
   months early changes nothing in the overlap — max difference **exactly 0.0**,
   including the NaN pattern.
2. **Breadth is causal.** Rebuilding the PIT breadth series from prices
   truncated in mid-2023 reproduces 2,316 overlapping days at **exactly 0.0**.
   This test failed twice before it passed, and both failures were real bugs —
   see below.
3. **No fold leakage.** Corrupting every post-cutoff row by 100× leaves the
   training-window standardisation bit-identical (difference exactly 0.0), and a
   separate assertion confirms no training row's *label window* reaches into its
   test year.
4. **The in-sample curve stops dead.** The last session sourced from the
   full-period reference curve is 2016-12-30, before the OOS curve starts and
   three years before the blind window.
5. **The execution lag is real.** A weight set on day *t* earns nothing on *t* or
   *t+1* and captures a spike on *t+2*.
6. **The fast simulator is correct.** It reproduces a deliberately slow
   day-by-day reference loop to **2.8e-14** at 0, 10 and 50bps.
7. **The clip binds and the projection is exact.** 391 of 400 deliberately
   absurd tilt draws land exactly on the ±15pp boundary, never past it; weights
   always sum to 1, are never negative, and are never assigned to an unavailable
   asset. The projection is verified to be the true Euclidean projection, not a
   rescale, against 100,000 competing feasible points.
8. **A zero tilt is exactly the anchor.** A model with no opinion reproduces the
   static anchor's NAV to 0.0 — which is what makes "the model degrades to the
   champion" a fact rather than an intention.
9. **Costs bite.** A churning book loses 12.5% of terminal value to 10bps where a
   buy-and-hold book loses 0.1%.
10. **The artefacts load** through `results/app/visualiser/runs.py` — 1,623 sessions, 36
    summary keys, net and gross curves both parse.

### Two causality bugs the breadth test caught

Worth recording, because both were invisible in the output and both would have
survived any amount of eyeballing.

**The first:** the breadth panel forward-filled prices inside each symbol's
first-to-*last*-valid-session span. Masking by a symbol's last session is not
causal — on date *t* you cannot know a name will never print again. Replaced by
a fill that starts at the first print and expires after 10 sessions.

**The second, subtler:** breadth was originally built on
`wf_ram15.load_pit_price_store`, which backs the PIT package with
`data/equities_csv`. For a *universe* that is the right call. For a *feature* it
is not causal in two separate ways. A name with no PIT rows yet falls back to the
long `equities_csv` history and starts counting years before the PIT source would
allow it. And `_splice_tail` covers everything after the PIT frame's last bar, so
whether a 2022 gap in a name's prices gets filled depends on whether that name
printed a PIT bar in *2023*. Truncating the build at mid-2023 moved 175 days of
breadth by up to 0.9 percentage points. Fixed by dropping the fallback entirely:
breadth is now PIT prices only.

That fix costs coverage. The PIT package ends 2026-04-24, so the last three
monthly decisions of the blind window carry a three-month-old breadth reading
forward — stale, but knowable at the time, and the honest trade for exact
causality.

### Caveats

- **Cash earns 0%.** The books here hold at most 5% cash and the models spend it,
  so this understates returns by well under 0.1%/yr — far less than it did for
  the previous study.
- **One market, one regime set.** 2020–2026 in India contained one
  extraordinary gold year, and the anchor's advantage over the equity book is
  substantially that year. The finding that the *models* added no timing on top
  of the anchor is not year-dependent — it holds in all six full years.
- **80 monthly decisions and 177–454 training rows** is a small study by
  construction. That is not a defect to be fixed by more data from this market;
  it is what monthly asset-mix timing over a nine-year history *is*. A model
  that needed more rows than the problem contains would not be a usable model.
- **The equity sleeve is one strategy.** Substituting a different equity book
  would change the levels; whether it would change the timing verdict is
  untested, though the 0.84 sleeve correlation from the previous study argues
  strongly that it would not.
- **Everything underneath inherits `backtest/README.md` §9** — the glitch filter,
  the cost model, the no-delisting-loss caveat.

---

## 8. What this rules in and rules out

The previous report ended with four conditions under which its answer might
flip. This study tested the first and most important of them — *give the
allocator a decision worth making, between genuinely decorrelated assets* — and
the answer did not flip. The assets here are decorrelated (0.06, 0.01, -0.00),
the decision is the one that demonstrably matters, the model is anchored so it
cannot collapse to equal weight, turnover is 0.7×/yr so costs cannot be blamed,
and the clip is not binding so the constraint cannot be blamed.

What remains, stated so it is falsifiable rather than a dead end:

1. **The frequency may be wrong.** Monthly decisions over 2020–2026 give 80
   observations. Gold's 2025 move took five months to develop; a monthly model
   trading a lagging feature captured the tail of it. Weekly decisions would
   quadruple the sample at four times the turnover — and this study, unlike the
   last one, has turnover headroom to spend.
2. **The features may be the wrong ones.** Every feature here is a price
   transformation of the four assets plus equity breadth. Nothing macro: no real
   rates, no INR, no inflation print, no cross-market gold. Gold's 2025 move had
   causes that no trailing return of GOLDBEES encodes.
3. **The anchor may already be near the ceiling.** The static 40% gold weight is
   itself the output of a walk-forward search, and it beat every model here. It
   is possible that for this asset set, at this frequency, the best available
   answer *is* a constant — in which case the correct conclusion is not "ML
   failed" but "the decision has already been made correctly".

Reading (3) alongside §3.1 is the most useful thing in this document. The frozen
tilt beat the live model six times out of six. That is not a story about model
capacity; it is evidence that the mix-timing decision, at monthly frequency on
this asset set, is a constant.

---

## 9. Artefacts

All under `backtest/studies/ml_mix_timer/outputs/`, with the run contract mirrored to
`backtest/outputs/wf_ml_mix_timer/`:

| file | contents |
|---|---|
| `equity_curve.csv` | `date,nav,nav_gross` — run contract, primary model |
| `summary.json` | 36 keys — contract metrics, alpha/beta, anchor, clip rate, control results |
| `config.json` | assets, features, anchors, clip, folds, seeds, costs, extension bias |
| `folds.csv` | per-fold train end, training rows, OOS return, mean weights, clip rate |
| `comparison.csv` | every model, anchor and benchmark row in §2 |
| `comparison_oos_only_training.csv` | the §6 robustness table |
| `timing_controls.csv` | **the §3.1/§3.2 frozen-tilt and shuffle controls** |
| `weights.csv` | all 800 decision records (80 months × 5 model-seeds × 2 anchors) — weights, tilts, clip flags, training-row counts |
| `weights_by_year.csv` | the §3.3 yearly weight table |
| `clip_stats.csv` | §3.4 clip usage |
| `logistic_coefficients.csv` | §3.5 |
| `cost_sensitivity.csv`, `seed_spread.csv`, `yearly_returns.csv` | §2 and §5 |
| `all_curves.csv` | daily NAV for all 14 series, for plotting |
| `breadth.parquet` | the cached PIT breadth series |
| `run.log` | full console transcript |

Reproduce:

```bash
cd backtest/studies/ml_mix_timer
python3 tests.py --slow   # 22 pins, ~3 min (the breadth rebuild dominates)
python3 run.py            # ~3 min CPU
```
