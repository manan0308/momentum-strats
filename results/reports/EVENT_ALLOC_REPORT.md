# Does the allocation rule sink FABLE's swing sleeves?

_Generated 2026-08-01. Code: `backtest/studies/wf_event_alloc.py`. Runs:
`backtest/outputs/wf_event_alloc_breakout/`, `backtest/outputs/wf_event_alloc_stage2/`.
Predecessor: [`results/reports/FABLE_SWING_SLEEVES_REPORT.md`](FABLE_SWING_SLEEVES_REPORT.md)._

`FABLE_SWING_SLEEVES_REPORT.md` ended on an accusation it could not test:

> Five of six sleeves have a candidate-level profit factor above 1.0 — including
> breakout (1.23, second best of the six) — and both lose money as books. **On
> this evidence the allocation rule — rank the day's setups by 126-day momentum,
> take the top ten — is subtracting more than the signals add**, and it needs its
> own test before any of these sleeves is judged again.

This is that test. The signal is frozen and the **allocation rule** is
walk-forwarded instead: 3 slot counts × 3 ranking rules × 2 sizing rules = 18
cells per sleeve, plus 18 no-skill control cells, on the two sleeves with the
cleanest verdicts — breakout (signal PF 1.23, a **-1.57%** book) and stage2
(PF 1.56, **+6.47%**, the only survivor).

## The three answers, up front

**1. Does any allocation rule turn breakout's positive per-signal edge into a
positive book?** In hindsight yes — 13 of 18 cells are positive, the best at
**+5.22% / Sharpe 0.38**. Chosen blind, no. The house protocol lands at
**-1.04% / 0.07**, barely better than the published -1.57% / 0.04 and still far
below NIFTY500 buy-and-hold (13.21% / 0.86). The allocation rule was worth about
half a percentage point, not the twelve that were missing.

**2. Is momentum-ranking the harmful component?** **No for breakout, yes for
stage2, and the report's accusation was aimed at the wrong axis in both cases.**
On breakout, momentum126 beat the no-ranking `fifo` control in **6 of 6** matched
cells and beat the mean of three random draws in **6 of 6** — it is the most
valuable single ingredient in breakout's allocation rule, not the poison. On
stage2, momentum126 lost to `fifo` in 5 of 6 and fell **below the worst of three
random draws** in both 10-slot cells, which is real evidence of an adverse
ranking — but it is worth about 1.5pp of CAGR, not the difference between a
working and a broken strategy.

**3. What is actually subtracting?** The **slot count**, and only on breakout.
Breakout's signal population needs roughly **387 concurrent positions** to be
traded in full; at 10 slots the book holds 2.6% of it. Every 10-slot cell,
including the no-skill ones, converts a 1.241 population profit factor into a
**0.97–1.08** taken profit factor. Widening slots is the only axis that recovers
it, monotonically, toward the population. Stage2's population needs ~11 slots, so
its 10-slot book is already the right size, its slot constraint barely binds, and
the ranking is what shows up instead.

The clean statement of the finding: **the slot constraint's damage scales with the
share of the population it refuses, and the ranking's damage only becomes visible
once the slot constraint stops binding.** These two sleeves sit at opposite ends
of that trade-off, which is why one general lesson explains both.

## What was frozen, what was searched, and how it was checked

Frozen: each sleeve's signal thresholds and profit target, pinned at the set
`wf_fable_swings`' own walk-forward chose in the majority of its ten blind folds.
Signal generation is `wf_fable_swings.build_signals` imported and called, not
re-implemented.

| Sleeve | Frozen signal | Chosen in published run |
|---|---|---:|
| breakout | `hh_lookback=40, vol_mult=1.5, target_r=3` | 8 of 10 folds |
| stage2 | `rs_lookback=63, vol_x=1.3, target_r=2` | 10 of 10 folds |

Searched: the three axes that decide which of the day's setups get money.

| Axis | Values |
|---|---|
| slots | 10 / 20 / 40 |
| ranking | `momentum126` (the status quo) / `signal_score` / `fifo` (no ranking) |
| sizing | `equal` (1/slots of NAV) / `risk` (`sw.py`'s ATR sizing) |

`fifo` is the instrument that matters: candidates are taken in arrival order —
earlier signal date first, alphabetical within a date — which is arbitrary with
respect to return. If momentum-ranking is adverse, `fifo` beats it. Because
alphabetical order is one particular arbitrary draw rather than the average of
all of them, the surface also carries **18 `random` control cells** (three seeded
shuffles at each slots × sizing), so `fifo` can be read against the spread of
no-skill draws rather than taken on faith.

`signal_score` is **this module's construction, not `sw.py`'s** — `sw.py` has no
scoring function, its setups are boolean, and `run_swing` ranks surplus signals by
`mom126`, which is the status quo being tested. The score is each sleeve's own
defining variable: `volume/vol20` for breakout, the `rs` margin for stage2.

Two properties make the surface readable. Every cell replays the **same candidate
population**, so any difference between cells is pure selection. And the plans are
built once per window with the engine's own `_plan_entry` / `_resolve_exit` and
fed to the engine's own `_simulate_slot_portfolio`, so nothing is reimplemented —
**36 cells cost 21 plan builds**. That shortcut is load-bearing, so it is verified
rather than asserted: the baseline cell is run through both this module and
`run_event_backtest` on fold 1 and the run aborts unless the NAVs agree to 1e-12.
Both sleeves agreed to **0.0e+00** — bit-for-bit identical.

The reconciliation confirms it end to end. stage2's baseline cell reproduces the
published row **exactly** — 6.47% / 0.698 / -22.7% against 6.4707% / 0.6978 /
-22.6958% — because stage2 chose the same signal set in all ten published folds.
Breakout's baseline lands at +0.88% against the published -1.57%, the expected gap
from the two folds where the published run chose a different signal set.

Everything else is the house protocol: PIT Nifty 500, expanding train from 2014,
ten 12-month blind folds 2017-01-01 → 2026-07-24, cell locked by train Sharpe
before each window opens, blind pieces chain-linked. Each surface cell is measured
the same way — ten blind windows chain-linked, not one continuous run — so its
CAGR sits on the same axis as the -1.57% and +6.47% it is trying to beat.

## breakout: 34,731 plans, ten slots, and a book that samples 2.6% of its own edge

Population: 34,731 candidate plans in the blind windows, PF **1.241**, win rate
39.0%, +1.231% average net return per signal. Roughly 3,630 plans a year held
26.2 sessions each — **~387 concurrent positions** to trade the population in
full.

Blind 10-fold stitch, all 18 grid cells:

| Cell | CAGR | Sharpe | MaxDD | Taken % | Trades/yr | Taken PF | Friction |
|---|---:|---:|---:|---:|---:|---:|---:|
| **s40_momentum126_equal** | **5.22%** | **0.380** | -39.6% | 10.5% | 381 | **1.184** | 6.10pp |
| s40_fifo_equal | 4.51% | 0.361 | -38.9% | 10.4% | 378 | 1.177 | 6.03pp |
| s20_momentum126_equal | 3.00% | 0.251 | -43.5% | 5.7% | 207 | 1.105 | 4.94pp |
| s20_fifo_equal | 2.44% | 0.228 | -40.5% | 5.6% | 204 | 1.118 | 4.97pp |
| s40_signal_score_equal | 2.33% | 0.226 | -43.3% | 10.5% | 382 | 1.128 | 6.05pp |
| s20_momentum126_risk | 1.77% | 0.195 | -53.0% | 4.3% | 156 | 1.149 | 4.72pp |
| s40_momentum126_risk | 1.73% | 0.193 | -53.0% | 4.3% | 156 | 1.147 | 4.72pp |
| s10_momentum126_equal | 1.67% | 0.191 | -55.4% | 3.0% | 110 | 1.079 | 4.37pp |
| s10_fifo_equal | 1.10% | 0.158 | -42.2% | 2.9% | 106 | 1.063 | 4.19pp |
| *s10_momentum126_risk (published config)* | *0.88%* | *0.151* | *-54.1%* | *3.0%* | *110* | *1.079* | *4.17pp* |
| s20_fifo_risk | 0.67% | 0.134 | -44.7% | 4.0% | 147 | 1.064 | 4.40pp |
| s40_fifo_risk | 0.58% | 0.129 | -44.7% | 4.1% | 147 | 1.064 | 4.39pp |
| s10_fifo_risk | 0.55% | 0.127 | -44.8% | 2.9% | 106 | 1.063 | 4.13pp |
| s20_signal_score_equal | -0.53% | 0.063 | -41.7% | 5.7% | 205 | 1.046 | 4.80pp |
| s40_signal_score_risk | -1.98% | 0.003 | -44.3% | 4.1% | 147 | 1.038 | 4.39pp |
| s20_signal_score_risk | -1.98% | 0.003 | -44.3% | 4.1% | 147 | 1.038 | 4.39pp |
| s10_signal_score_risk | -3.19% | -0.065 | -43.0% | 2.9% | 106 | 0.972 | 3.97pp |
| s10_signal_score_equal | -3.54% | -0.070 | -44.0% | 2.9% | 106 | 0.972 | 4.01pp |

**Every single cell has a taken profit factor below the population's 1.241.** The
allocation rule is indeed destroying edge, exactly as the predecessor report
alleged. But the ranking is not the mechanism — the no-skill controls destroy it
too:

| Slots / sizing | `momentum126` | `signal_score` | `fifo` | random min / mean / max | mom − fifo | mom − rand mean |
|---|---:|---:|---:|---:|---:|---:|
| 10 equal | **1.67%** | -3.54% | 1.10% | -4.87 / -3.12 / -1.15 | +0.57 | **+4.79** |
| 10 risk | **0.88%** | -3.19% | 0.55% | -4.47 / -2.91 / -0.93 | +0.33 | **+3.79** |
| 20 equal | **3.00%** | -0.53% | 2.44% | -1.97 / 0.89 / 3.68 | +0.56 | +2.11 |
| 20 risk | **1.77%** | -1.98% | 0.67% | -0.24 / 1.14 / 2.02 | +1.10 | +0.63 |
| 40 equal | **5.22%** | 2.33% | 4.51% | 2.42 / 3.22 / 3.66 | +0.71 | +2.00 |
| 40 risk | **1.73%** | -1.98% | 0.58% | -0.26 / 1.41 / 2.46 | +1.15 | +0.32 |

**momentum126 wins all six matched pairs against `fifo` and all six against the
random mean**, and at 10 slots it beats the *best* of three random draws by 2.8pp.
The accusation is refuted for breakout: ranking by 126-day momentum is the part of
the allocation rule that is *adding*.

Three further things the controls make visible:

**The no-skill spread is larger than any ranking effect.** At 10 slots the three
random seeds span -4.87% to -1.15% — a 3.7pp range from nothing but a different
shuffle, against a 0.57pp gap between momentum and fifo. When a book takes 3% of
its candidate population, *which* 3% is mostly luck. Any 10-slot result on this
sleeve, including the published -1.57%, carries several points of CAGR of pure
draw noise. That is the single most important caveat in the predecessor report's
breakout row and it was not previously quantified.

**`signal_score` is actively harmful.** Ranking by volume surge lands below the
random mean in all six cells and is the only rule whose taken PF drops below 1.0
(0.972 at 10 slots) — it selects a *losing* subset from a winning population. "More
of what the filter already asks for" is not a quality axis here; the size of the
volume spike is, if anything, a contrarian indicator of the plan's outcome.

**Costs eat more than the strategy makes.** Friction drag runs 4.0–6.1pp. The best
cell earns 5.22% net on 11.3% gross at 381 trades a year — **more than half the
gross return goes to costs and slippage.** Widening slots improves selection and
worsens friction at the same time, and the two nearly cancel.

### Why the slot constraint is adverse even with no ranking at all

At 10 slots the no-skill cells post a taken PF of 0.982 against a population of
1.241. A rule that chooses at random still selects a losing subset, which means
the loss is in *when a slot is free*, not in *which candidate is picked*. Breakout
signals arrive in clusters — hundreds fire in a strong tape — and a full book
cannot take them. A slot frees up when a position exits, and 53.9% of exits are
stops. So the book systematically buys the setups that arrive after a wave of
stops and systematically refuses the ones that arrive during a cluster, which is
where the fat right tail lives. Ranking cannot repair that; only capacity can,
which is precisely what the slots column shows.

## stage2: eleven slots' worth of signals, ten slots, and a ranking that hurts

Population: 658 candidate plans, PF **1.564**, win rate 48.0%, +3.268% average net
per signal. About 69 plans a year held 38.7 sessions — **~11 concurrent
positions** to trade the population in full. The published 10-slot book is
therefore already the right size.

| Cell | CAGR | Sharpe | MaxDD | Fold hits | Taken % | Trades/yr | Taken PF |
|---|---:|---:|---:|---:|---:|---:|---:|
| **s10_fifo_equal** | **12.95%** | **1.018** | -20.7% | 8/10 | 51.8% | 36 | **1.708** |
| s10_signal_score_equal | 12.18% | 0.961 | -21.3% | 8/10 | 51.4% | 35 | 1.681 |
| s10_momentum126_equal | 11.22% | 0.891 | -23.6% | 6/10 | 52.4% | 36 | 1.589 |
| s20_fifo_risk / s40_fifo_risk | 8.69% | 0.820 | -23.2% | 7/10 | 60.9% | 42 | 1.671 |
| s20/s40_signal_score_risk | 8.38% | 0.795 | -23.2% | 5/10 | 61.9% | 43 | 1.659 |
| s10_fifo_risk | 8.03% | 0.849 | -20.6% | 6/10 | 51.8% | 36 | 1.708 |
| s20/s40_momentum126_risk | 7.82% | 0.744 | -23.7% | 6/10 | 61.7% | 42 | 1.645 |
| s10_signal_score_risk | 7.29% | 0.778 | -21.0% | 6/10 | 51.4% | 35 | 1.681 |
| s20_fifo_equal | 6.68% | 0.762 | -19.8% | 6/10 | 74.5% | 51 | 1.489 |
| *s10_momentum126_risk (published config)* | *6.47%* | *0.698* | *-22.7%* | *6/10* | *52.4%* | *36* | *1.589* |
| s20_momentum126_equal | 6.36% | 0.723 | -19.3% | 6/10 | 74.8% | 51 | 1.474 |
| s20_signal_score_equal | 6.36% | 0.722 | -19.9% | 6/10 | 74.8% | 51 | 1.484 |
| s40_{momentum126, signal_score, fifo}_equal | 3.27% | 0.689 | -12.1% | 8/10 | 79.9% | 55 | 1.452 |

**All 18 cells are positive** — stage2's edge survives every allocation rule
tested, which is itself the strongest evidence yet that it is a real effect rather
than a fitted one.

Here the ranking comparison inverts:

| Slots / sizing | `momentum126` | `signal_score` | `fifo` | random min / mean / max | mom − fifo |
|---|---:|---:|---:|---:|---:|
| 10 equal | 11.22% | 12.18% | **12.95%** | 11.93 / 12.37 / 13.16 | **-1.73** |
| 10 risk | 6.47% | 7.29% | **8.03%** | 7.32 / 7.66 / 8.20 | **-1.56** |
| 20 equal | 6.36% | 6.36% | **6.68%** | 6.46 / 6.56 / 6.71 | -0.32 |
| 20 risk | 7.82% | 8.38% | **8.69%** | 8.01 / 8.35 / 8.66 | -0.87 |
| 40 equal | 3.27% | 3.27% | 3.27% | 3.27 / 3.27 / 3.27 | 0.00 |
| 40 risk | 7.82% | 8.38% | **8.69%** | 8.01 / 8.35 / 8.66 | -0.87 |

`momentum126` loses to `fifo` in five of six and ties in the sixth, and in both
10-slot cells it falls **below the worst of the three random draws** — 11.22%
against a random minimum of 11.93%, and 6.47% against 7.32%. That is not draw
noise; the no-skill spread at 10 slots is only 1.2pp wide and momentum sits
outside it on the wrong side. Taken PF tells the same story: 1.589 for momentum
against 1.676 for the random mean and 1.708 for fifo.

**So momentum-ranking is genuinely adverse on stage2** — worth about -1.5pp of
CAGR and -0.12 of taken PF. The reason is visible in the sleeve's definition:
stage2 fires when a stock crosses back above its 150-day SMA, i.e. on names
*emerging* from a base. Ranking those by trailing 126-day momentum systematically
prefers the ones that have already run, which is the opposite of the sleeve's own
thesis, and the `rs` margin (`signal_score`) does better precisely because it is
the condition the setup actually tests.

**But note the sign of the selection effect.** At 10 slots every stage2 rule —
including momentum — has a taken PF *above* the 1.564 population. Refusing
candidates **helps** here. The predecessor report's framing, that the book is
destroying a good signal population, is simply false for stage2; it was true only
for breakout.

The 40-slot row is a clean instrument check: at 40 slots under equal sizing all
three rankings return **identically** 3.27% / 0.689 / -12.1%, because the book
funds 79.9% of a sparse population and the order of a queue that never gets
rejected cannot matter. The remaining 20% is refused by the engine's
one-position-per-symbol rule, not by slot pressure.

## The two sizing traps, which cost more than the ranking on both sleeves

**`s20_*_risk` and `s40_*_risk` are numerically identical in every case, on both
sleeves.** Risk sizing puts 1% of equity over the distance to the stop, capped at
10% — a floor of roughly 4% per position that does not move when slots widen. So a
risk-sized book runs out of **cash** at ~15 concurrent positions and never reaches
its 20th slot, let alone its 40th. Breakout's `s40_momentum126_risk` shows 40 slots
and an average of 14.84 open positions. **Slots beyond ~20 are inert under risk
sizing**, which means half the surface's right-hand column is measuring nothing.

**Equal sizing on a sparse sleeve is a cash allocation, not a diversification
choice.** Slots set the position size, so widening stage2 to 40 slots under equal
sizing puts 2.5% in each of ~8.6 average positions — a book that is ~78% in cash.
Its drawdown duly improves to the best in the study (-12.1%) and its CAGR collapses
to the worst (3.27%). This is why the slots axis runs in **opposite directions** on
the two sleeves: for breakout, more slots means more of a large population (1.67%
→ 5.22%); for stage2, more slots just means smaller positions in the same small
population (11.22% → 3.27%).

## The blind result, against the published rows

The surface above is chosen with knowledge of the windows it trades. The honest
row picks the allocation cell fold by fold on train Sharpe only:

| | Published (`wf_fable_swings`) | Blind allocation walk-forward | Best surface cell (hindsight) |
|---|---:|---:|---:|
| **breakout** CAGR | -1.57% | **-1.04%** | +5.22% |
| Sharpe | 0.036 | **0.070** | 0.380 |
| MaxDD | -54.1% | -55.4% | -39.6% |
| Fold hits | 5/10 | 6/10 | 6/10 |
| **stage2** CAGR | +6.47% | **+7.73%** | +12.95% |
| Sharpe | 0.698 | **0.785** | 1.018 |
| MaxDD | -22.7% | -21.1% | -20.7% |
| Fold hits | 6/10 | 7/10 | 8/10 |

**stage2 improves honestly**: +1.27pp of CAGR and +0.09 of Sharpe, blind, from
searching the allocation rule alone. Small but real, and it lands mid-table on its
own surface rather than at the top, which is what an unfitted selection should
look like.

**breakout does not.** It gains half a point and stays negative. Worse, the
selection mechanism visibly misfires: the walk-forward chose
`s10_momentum126_equal` in **9 of 10 folds** — a cell that stitches to +1.67% — and
deviated once, in fold 5, to `s40_fifo_risk`. That single deviation turned a
**+60.5%** fold into **+24.1%** and dragged the whole curve from +1.67% to -1.04%.
The blind protocol underperformed its own modal choice by 2.7pp of CAGR because of
one fold. Train Sharpe systematically prefers the narrow book (concentration
flatters in-sample Sharpe) and it does not find the 40-slot cells that the surface
says are better.

## The general lesson

**A slot-limited event book is two different machines depending on how much of its
own signal population it can hold, and "the allocation rule is destroying the
edge" is only ever true for one of them.**

Compute one number before blaming anything: *plans per year × average hold ÷
sessions per year* — the concurrent positions the population requires.

- **Population ≫ slots** (breakout: 387 needed, 10 available, 2.6% capture). The
  book is a small quasi-random sample of its signals. Per-signal statistics are
  **not** a claim about the book — they describe a population the book can never
  trade. The slot constraint is adverse on its own, with no ranking involved, and
  the no-skill draw spread (3.7pp of CAGR here) can exceed every ranking effect on
  the surface. **Fix capacity, or stop quoting the population PF.**
- **Population ≈ slots** (stage2: 11 needed, 10 available, 52% capture). The slot
  constraint barely binds, selection is mildly *favourable*, and the ranking is the
  live variable — which is exactly where an adverse ranking becomes measurable.

This also disciplines how a "positive signal PF, negative book" diagnosis should
be read anywhere in the leaderboard. It is the **capture ratio**, not the profit
factor gap, that says whether the book is a fair reading of the signals. The
predecessor report noted that episodic was the only sleeve *not* slot-constrained
(97.2% taken) and correctly concluded it had no book-construction excuse; the same
test applied to breakout (3.2% taken) should have been read not as "the allocation
rule is subtracting" but as "there is no book here to evaluate."

And the methodological point: **`fifo` alone would have given the wrong answer on
both sleeves.** On breakout, momentum beats fifo — but that only means something
once the random controls show momentum also beating three independent shuffles. On
stage2, fifo beats momentum by 1.7pp — but the finding only survives because the
random draws bracket fifo and momentum still falls outside them. A single arbitrary
ordering is one draw, not a control; three seeds cost nothing here because the
plans are cached and they changed the reading of both sleeves.

## Limits

- **Two sleeves, not six.** VCP, episodic, pullback and SWING-X were not run. On
  capture ratio, pullback (3.6% taken) is the sleeve most likely to behave like
  breakout, and episodic (97.2%) like nothing at all.
- **Three random seeds** is a thin control for a spread this wide. The breakout
  10-slot draw range would be better characterised with 20+.
- **The signal is frozen at one parameter set per sleeve.** For stage2 that is
  exactly the published choice (10/10 folds); for breakout it is 8 of 10, which is
  why its baseline cell reads +0.88% against a published -1.57%. Comparisons of
  breakout's blind row to the published one carry that gap.
- **`signal_score` is this module's construction**, not `sw.py`'s. Its poor
  showing on breakout is evidence against ranking by volume surge, not against any
  scoring rule FABLE actually shipped.
- **The engine is not `sw.py`.** The chandelier trail and MA-break exits have no
  engine equivalent; `target_r` and a hold cap stand in for them. This study's
  conclusions are about allocation *given* that exit policy, and a trailing exit
  would change the hold distribution and therefore the capacity arithmetic.
- **Slots above ~20 are inert under risk sizing** (cash binds first), so the
  40-slot risk cells add no information beyond the 20-slot ones.

## Reproduce

```bash
cd backtest
python3 studies/wf_event_alloc.py --sleeve breakout --out outputs/wf_event_alloc_breakout
python3 studies/wf_event_alloc.py --sleeve stage2   --out outputs/wf_event_alloc_stage2
```

Runtime 211s and 36s. Each run verifies its baseline cell against
`run_event_backtest` before doing anything else and aborts on disagreement above
1e-12; both agreed to 0.0e+00. Outputs follow the house contract
(`summary.json`, `equity_curve.csv`, `folds.csv`, `config.json`,
`full_period_reference_curve.csv`) plus `alloc_surface.csv` / `.json` (all 36
cells) and `candidates.csv` (every plan, with a `taken_<cell>` boolean column per
grid cell — the raw material for any further selection analysis).
