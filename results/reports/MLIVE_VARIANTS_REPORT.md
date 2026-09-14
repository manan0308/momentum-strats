# The momentum-live embellishments, tested blind

_Added 2026-07-29. Code: [`backtest/studies/wf_mlive_variants.py`](../../backtest/studies/wf_mlive_variants.py).
Runs: `backtest/outputs/wf_mlive_*/`._

`strategies/momentum_live` ships one production rule — Conviction Rotation 7/3,
already walked forward by `wf_rotate3` — and a shelf of research-only variants
that dress it up. Its own rulebook is unusually honest about where they came
from: "designed after inspecting observed failure modes", "the regime switch was
found after studying the strategy behavior", "directly targets sell-too-early
examples and therefore carries higher overfit risk". Four of them had never been
tested on data that was chosen before the rule was.

This is that test. Four rules, the leaderboard's protocol, no peeking.

| Rule | What it adds to the plain keep-winners book |
|---|---|
| `anti_chase_fresh` | fresh top-N by `anti_chase_score`, screening out names too far above their 20-day EMA or trading at an unusually heavy volume percentile |
| `winner_trail` | a big prior winner may hold a keep slot even after it falls out of the keep rank |
| `core_satellite_anti_chase` | 6 core slots by `controlled_score` (keep 4, rotate 2) plus 4 satellite slots by `anti_chase_score` |
| `breadth_adaptive_rotation` | switch to a fresh `actual_like_score` book when gate breadth is thin or the median 63-day member return is negative |

## Protocol

Identical to every other row on the leaderboard, so these numbers sit in the same
table as the ones they are being judged against: PIT Nifty 500 membership with a
≥ ₹1 cr / 63-session turnover filter, prices from the PIT package tail-spliced
with `data/equities_csv` after 2026-04-24, expanding train from 2014-01-01,
ten 12-month blind folds from 2017-01-01 to 2026-07-24, parameters locked by
train Sharpe before each window opens, Groww itemised delivery charges plus 5 bps
slippage on ₹10 lakh, monthly rebalance.

Monthly is also what the momentum_live reference itself runs (month-end PIT
membership signal, next-close execution), and none of the four specs asks for a
weekly book — so the ~5 pp/yr friction tax that
[`LEAP_FASTREV_REPORT.md`](LEAP_FASTREV_REPORT.md) measured on weekly rebalancing
is not in play here and no weekly arm was run.

`controlled_score` is imported from `wf_rotate3`, not copied, and
`--verify-rotate3` asserts on sampled dates that the cross-section reproduces it
name-for-name. `anti_chase_score` and `actual_like_score` are ported term by term
from `run_pit2014_strict_strategies.py::add_rule_flags`.

### The control point

Every grid contains a point that **switches the embellishment off** and collapses
the rule to the plain keep-winners book: `cap=0` for the trail, `core_slots=10`
for core-satellite, `breadth=0` with the guard off for the breadth switch, and
`max_ext=999, vol_cap=100` for the anti-chase screens. So the walk-forward is not
only asked "which parameters?" but "does the extra machinery get chosen at all
when the chooser cannot see the future?" **A fold that picks the control is a
fold that voted against the idea.**

The plain rule is also run standalone as a one-combo arm — momentum_live's
Conviction 7/3 with no rank cap and *no search whatsoever* — at book 10 and
book 15, so every variant has a matched-book comparator.

## Results

Blind out-of-sample, 2017-01-02 → 2026-07-24:

| Rule | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Control chosen |
|---|---:|---:|---:|---:|---:|---:|
| **Plain keep-winners, book 15 — no search** | **20.36%** | **1.08** | -40.0% | **0.51** | 9/10 | — |
| **Plain keep-winners, book 10 — no search** | 19.57% | **0.99** | -39.0% | 0.50 | 7/10 | — |
| `breadth_adaptive` | 19.57% | **0.99** | -39.0% | 0.50 | 7/10 | **10 of 10** |
| `core_satellite` | 18.83% | **0.99** | -46.9% | 0.40 | 8/10 | 3 of 10 |
| Keep-Winners Rotation (`wf_rotate3`, tuned) | 18.48% | **0.97** | **-37.6%** | 0.49 | 9/10 | — |
| `winner_trail` | 17.91% | **0.92** | **-34.8%** | 0.51 | 9/10 | 0 of 10 |
| `anti_chase_fresh` (book free, picked 15) | 16.73% | **0.97** | -53.3% | 0.31 | 7/10 | 0 of 10 |
| `anti_chase_fresh` (book pinned to 10) | 15.06% | **0.84** | -55.2% | 0.27 | 7/10 | 0 of 10 |
| *pinned 12-1 momentum, top-20 (ml_ranker study)* | *24.75%* | *1.05* | *-47.0%* | *0.53* | — | — |

Paired on the ten blind folds, against the matched-book plain control:

| Rule | mean fold Δ | t | folds won |
|---|---:|---:|---:|
| `breadth_adaptive` | +0.00 pp | — | 0/10 |
| `core_satellite` | -0.52 pp | -0.19 | 3/10 |
| `winner_trail` | -2.64 pp | -0.89 | 5/10 |
| `wf_rotate3` (tuned, for reference) | -2.42 pp | -0.49 | 5/10 |
| `anti_chase_fresh` (book 15 vs plain book 15) | -4.43 pp | -0.99 | 4/10 |
| `anti_chase_fresh` (book 10 vs plain book 10) | -5.57 pp | -1.00 | 4/10 |

## What the table says

**Every embellishment has a negative mean fold difference, and not one of them
clears |t| = 2.** So the strict statistical reading is that all four are noise
around the plain rule. But the *signs* are unanimous in a way that four
independent coin flips would be only one time in sixteen, and two of the four
have a mechanism behind the sign worth stating.

### `breadth_adaptive` was rejected 10 folds out of 10

The stitched curve is not merely close to the plain control's — it is **bit-for-bit
identical**, because train Sharpe preferred the never-switch point in every single
window. The regime switch that was "found after studying the strategy behavior"
has never once been preferred by a chooser that could not see the outcome.

This is not a vacuous rejection. The switch is live: at the spec's own condition
(gate breadth below 48% **or** median 63-day member return below zero) it would
have fired on **66 of 115 blind rebalances — 57% of the time**. Gate breadth over
the study runs from 6.6% to 87.4% with a median of 47.6%, so the 48% threshold
sits almost exactly on the median of the series it is thresholding. The rule was
available, it was frequently triggered, and the walk-forward declined it every
year. That is the cleanest verdict in this file.

### `winner_trail` was chosen 10 folds out of 10 — and lost

The mirror image, and the more instructive failure. Train Sharpe *loved* the
trail: it never once picked `cap=0`, and the trail arms beat the control on
in-sample Sharpe in every window (1.97 vs 1.59 in fold 1, 2.05 vs 1.98 in fold 2,
and so on). Out of sample it cost **-1.66 pp of CAGR and -0.07 of Sharpe**.

That is the textbook overfit signature — an idea that the fitting objective
reaches for every time and that the blind window then charges for — and it is
exactly what the spec predicted about itself when it said the rule "directly
targets sell-too-early examples". The hindsight-best single trail config returns
27.93% CAGR at 1.27 Sharpe over the whole span; walked forward, the same grid
delivers 17.91% at 0.92. **A 10-point CAGR honesty gap is the largest in this
study**, and it is entirely the price of letting a chooser pick the trail.

The one thing the trail does buy is the smallest drawdown of any row here,
-34.8%, better than both the plain control and tuned `wf_rotate3`. Holding a
gainer through a rank slip is genuinely defensive. It is just not defensive
enough to pay for the return it gives up: Calmar 0.51 against the control's 0.50
is a rounding error.

### `core_satellite` is the plain rule with extra steps

The closest of the four to a draw: identical Sharpe (0.99), -0.52 pp of mean fold
difference, t = -0.19. But look at what got chosen. The spec's own configuration —
6 core, 4 satellite, rotate 2 — was **never selected in any fold**. Nor was
`core_slots=4`. The walk-forward picked `core_slots=8` (a two-name satellite
sleeve) in six folds and `core_slots=10` (no satellite sleeve at all) in three.
Given the freedom to size the satellite sleeve, the chooser shrank it toward zero
and still ended up 0.5 pp behind having no sleeve at all — while adding 7.9 points
of drawdown (-46.9% against -39.0%).

### `anti_chase_fresh` is the one that is actively bad

The only variant whose loss is large enough to see without a t-test, and the
result survives the obvious confound. Left free, the rule picked a 15-name book
in all ten folds, so its 16.73% had to be compared with a 15-name plain control
(20.36%) rather than the 10-name one; pinned to book 10 it returns **15.06% at
0.84 Sharpe with a -55.2% drawdown**, the worst row in this file on all three.
The screens were chosen every fold — `max_ext` was 10 or 15 in every window, never
the off switch, and `vol_cap=70` in eight of ten — and cost 4.4 to 5.6 pp of CAGR
at matched book size either way.

The mechanism is not mysterious. Refusing to buy a name more than 10-15% above
its 20-day EMA is a rule against buying strength, imposed on a strategy whose
entire hypothesis is that strength persists. It also makes the book fully fresh
every month, which throws away the turnover saving that is the keep rule's main
documented benefit. The rulebook already called it "high-turnover and post-hoc";
blind testing agrees on both counts.

Worth noting for balance: the anti-chase book has the best post-2020 sub-slice
Sharpe of any variant here (1.59, against the plain control's 1.36). It is not a
bad *bull-market* book. Its full-period number is destroyed by 2018-2020, and a
strategy that only works after the drawdown is not a strategy.

## The finding underneath all four

**The plain rule, with no search at all, beat every embellishment and beat the
searched version of itself.**

Momentum_live's Conviction 7/3 pinned at book 15 returns 20.36% CAGR at 1.08
Sharpe blind. `wf_rotate3`, which searches `keep_rank × max_keep × book` over
twelve combos each year, returns 18.48% at 0.97. The gap is +1.88 pp of CAGR for
doing nothing, though at t = +0.26 on the paired folds it is noise and should be
read as "searching bought nothing", not "searching cost something".

That is the third independent time this repo has landed on the same result. The
[`LEAP_CAGRFIRST` study](LEAP_CAGRFIRST_REPORT.md) found the pinned 12-1 top-20
config — 24.75% / 1.05 / -47.0% in the ML-ranker study's control, 24.12% / 1.08 /
-47.1% reproduced in the LEAP harness — to be the best momentum book it tested,
and found that handing that same config to a walk-forward search made it worse in
every objective. Here a different family reaches the same conclusion from the
other direction: the searchable knobs did not help, and the four hand-designed
structural additions all cost money.

The honest ranking, then, is that **none of these four rules should be promoted,
and the production baseline should stay exactly where the rulebook already puts
it** — with one caveat: the plain rule at book 15 rather than book 10 is the best
blind row in this family (+0.79 pp CAGR, +0.09 Sharpe, 9/10 folds positive), and
that difference is also within noise (t = +0.26, 7 of 10 folds). Treat it as a
tie and prefer the wider book on the general principle that it is the less
concentrated bet, not because this study proved it better.

And all of it still sits below the pinned 12-1 book's 24.75% / 1.05, which is
five points of CAGR ahead of the best row here for a rule with no gate, no calm
screen and no keep logic at all.

## Fold concentration

| Rule | Best single fold | Share of blind log return |
|---|---:|---:|
| `core_satellite` | +75.1% (2021) | 34.0% |
| Plain control / `breadth_adaptive` | +75.1% (2021) | 32.8% |
| `anti_chase_fresh` | +52.7% (2021) | 28.6% |
| `wf_rotate3` | +57.4% (2020) | 28.0% |
| `winner_trail` | +52.3% (2023) | 26.7% |

Everything in this family leans on 2021 the way every long-only Indian equity
book in this repo does; the trail's flatter profile is the one mild exception and
is consistent with its smaller drawdown. No row here is a one-fold artefact.

## Reproducing

```bash
cd backtest
python3 studies/wf_mlive_variants.py --rule anti_chase_fresh   --out outputs/wf_mlive_anti_chase
python3 studies/wf_mlive_variants.py --rule winner_trail       --out outputs/wf_mlive_winner_trail
python3 studies/wf_mlive_variants.py --rule core_satellite     --out outputs/wf_mlive_core_satellite
python3 studies/wf_mlive_variants.py --rule breadth_adaptive   --out outputs/wf_mlive_breadth

# the no-search controls. The book-10 control is expressed through the trail
# rule with cap=0; the book-15 one through the breadth rule with breadth=0. The
# two formulations are the same book rule, and the run confirms it — the
# breadth family's own 10/10 choice produces a curve bit-identical to the first
# command's.
python3 studies/wf_mlive_variants.py --rule winner_trail \
    --grid "gain_pct=40;cap=0;keep_rank=999;max_keep=7;book=10" --out outputs/wf_mlive_plain_control
python3 studies/wf_mlive_variants.py --rule breadth_adaptive \
    --grid "breadth=0;ret63_guard=false;rotate_n=3;book=15" --out outputs/wf_mlive_plain_control_b15
python3 studies/wf_mlive_variants.py --rule anti_chase_fresh \
    --grid "vol_cap=70,100;max_ext=10,15,20,999;book=10"    --out outputs/wf_mlive_anti_chase_b10
```

Each writes the standard contract: `summary.json`, `equity_curve.csv`,
`folds.csv`, `config.json`, `full_period_reference_curve.csv`.
