# FABLE's six event-driven swing sleeves, tested blind for the first time

_Added 2026-07-29. Code: `backtest/wf_fable_swings.py`. Runs:
`backtest/outputs/wf_swing_{breakout,vcp,episodic,pullback,stage2,swingx}/` plus the
control `backtest/outputs/wf_swing_donchian_pit_reference/`._

`strategies/fable15/engine/sw.py` carries five swing setup generators — breakout,
VCP, episodic, pullback and Stage 2 — and `09_swingx.py` carries a sixth, SWING-X,
a breadth-gated breakout book. All six are rows 3-8 of the repo's strategy table
and **none of them had ever been run on this engine**. Each was measured only by
FABLE's own backtester, on FABLE's own price panel, over one fixed in-sample /
out-of-sample split, with a parameter set that was never re-chosen.

This study is the blind version: the same signal logic, on the point-in-time
Nifty 500, with parameters re-selected before each of ten 12-month test windows
using only data that ended before the window opened.

---

## What FABLE's own study found

`strategies/README.md` and `results/record/provenance/TAXONOMY.md` record the original numbers. The
split was IS 2020-07 → 2023-12, OOS 2024-01 → 2026-07, and **four of the five
`sw.py` sleeves went negative out of sample**:

| Sleeve | FABLE IS CAGR | FABLE OOS CAGR |
|---|---:|---:|
| breakout | 35.3% | **+16.4%** |
| VCP | 26.8% | −8.4% |
| pullback | 44.7% | −9.5% |
| stage2 | 14.2% | −4.2% |
| episodic | −1.9% | −11.0% |
| SWING-X | 32.5% full period | *no OOS curve was ever exported* |

That is one 2.5-year window, on one panel, with one parameter set. This study is
**nine and a half years of blind folds on a survivorship-free panel with the
parameters re-chosen ten times**, so it can answer the question the original could
not: did the sleeves ever work, or was 2020-2023 the whole story?

---

## Protocol

Identical to every other row on the walk-forward leaderboard, so these sleeves
compare against the rest of the repo rather than only against each other.

| | |
|---|---|
| Price panel | `data/pit/pit_nifty500_package/prices/dhan`, tail-spliced with `data/equities_csv` after 2026-04-24 |
| Universe | point-in-time Nifty 500 membership, ≥ ₹1 cr median turnover over 63 sessions |
| Mode | **event-driven replay**, not a rebalanced book: entries at t+1 open, 10 concurrent slots |
| Sizing | risk-sized, each sleeve's own `SwParams` (1% risk / 10% cap; SWING-X 1.5% / 15%) |
| Train | expanding window from 2014-01-01 |
| Test | 12-month blind folds, 2017-01-02 → 2026-07-24 (10 folds) |
| Selection | highest **train Sharpe** |
| Costs | Groww itemised delivery charges + 5 bps slippage, ₹10 lakh capital |

**Selection is by train Sharpe, not Calmar.** Every other family on this
leaderboard selects by train Sharpe, and the entire value of this study is that
its rows are comparable with those. Choosing Calmar here would have made the six
sleeves incomparable with the rotation and momentum rows they are being judged
against, which is the only judgement anyone actually wants.

### The signal code is copied, not reimplemented

Every expression in `wf_fable_swings.py`'s `sig_*` functions is transcribed from
`sw.py` / `09_swingx.py`, and the derived panels (ATR20, the moving averages, the
63-day median turnover, the `liquid` mask) are `SwData`'s definitions verbatim.
This was verified rather than asserted: `sw.py`'s own `sig_*` functions were
imported and run against this module's panel object, which is duck-type
compatible with `SwData`. At each sleeve's published default the two agree on
**every cell of a 3,100 × 1,023 boolean panel**:

```
breakout   mine   13831  sw.py   13831  disagree 0
vcp        mine     778  sw.py     778  disagree 0
episodic   mine     291  sw.py     291  disagree 0
pullback   mine   30240  sw.py   30240  disagree 0
stage2     mine     361  sw.py     361  disagree 0
swingx     mine    5697  sw.py    5697  disagree 0
```

The untuned literals stay where `sw.py` put them — the 0.95 near-high band, the
0.75 volume dry-up, the 0.30 freshness cap, SWING-X's 0.67 RS percentile and ₹3 cr
turnover floor. Two thresholds per sleeve are tuned, plus the profit target:

| Sleeve | Tuned axes (sw.py default in bold) |
|---|---|
| breakout | high window 40 / **60**, volume multiple 1.5 / **2.0** |
| VCP | contraction ratio 0.55 / **0.65**, volume expansion **1.5** / 2.0 |
| episodic | gap 4% / **5%**, volume surge 2.5 / **3.0** |
| pullback | EMA20 touch window **3** / 5, EMA50 slope **10** / 20 |
| stage2 | RS window **63** / 126, volume expansion 1.2 / **1.3** |
| SWING-X | breakout window **60** / 100, breadth gate 0.35 / 0.40 |

Every sleeve also searches `target_r` ∈ {2, 3}. Eight combos each.

### How `sw.py`'s exits map onto the engine — read before comparing NAVs

This is the load-bearing caveat of the whole study. `sw.py`'s `EXITS` policy is
richer than the engine's event mode, and the gap is not cosmetic:

| `sw.py` rule | Engine equivalent |
|---|---|
| `stop_atr` × ATR20 below entry | the `stop` column of the signal row ✅ |
| episodic's `gap_low_stop` floor | folded into that same `stop` ✅ |
| `time_stop` (pullback, 40 sessions) | `max_hold_days` ✅ |
| chandelier trail from highest close | **not representable** ❌ |
| MA exit (EMA50 / SMA150 break) | **not representable** ❌ |

The two that do not survive are both *exits that let a winner run and then give
some back*. In their place the engine offers a fixed profit target and a hard hold
cap, so `max_hold_days` is set from the length of the moving average each sleeve
would have exited on — 60 sessions for the four EMA50/chandelier sleeves, 40 for
pullback because that is its own stated time stop, 120 for stage2 because a
150-day SMA break is a position-trade horizon. `target_r` is on every grid
precisely because it is the knob standing in for the trail, so fold selection
chooses how hard each sleeve takes profits rather than this study asserting it.
`max_stop_pct` is raised from the engine default of 0.08 to 0.25, because at 0.08
a 2.5-ATR stop on a volatile mid-cap is floored to 8% and `stop_atr` silently
stops doing anything on exactly the names where it matters.

**Consequence: the NAV columns are the engine's version of each sleeve, not
FABLE's.** What transfers cleanly is the candidate-level signal quality, which is
measured under a policy identical across all six sleeves and identical to the one
the Donchian reference was measured under. Both are reported below, and where
they disagree, that disagreement is the finding.

SWING-X's breadth kill-switch **is** implemented: breadth is rebuilt exactly as
`03_features.py` builds it — the share of eligible names above their 200-day EMA —
over this study's own PIT eligibility panel, and signals on gated days are
dropped, which is what `run_swing`'s `entry_gate` does. Its second breadth rule,
the PANIC tightening of every trail to 1.5 ATR below 0.30 breadth, has no engine
equivalent for the same reason the chandelier does not.

---

## The result

### Blind out-of-sample, 2017-01-02 → 2026-07-24

Ranked by Sharpe. Signal-level columns cover **every plan the sleeve generated
inside a blind test window, taken or skipped for want of a slot.**

| Sleeve | CAGR | **Sharpe** | MaxDD | Calmar | Fold hits | Signal PF | Win % | Avg net / signal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| *Keep-Winners Rotation (`wf_rotate3`) — the bar* | *18.48%* | ***0.97*** | *−37.6%* | *0.49* | *9/10* | — | — | — |
| *NIFTY500 buy & hold* | *13.21%* | *0.86* | *−38.3%* | *0.34* | — | — | — | — |
| **stage2** | **6.47%** | **0.70** | **−22.7%** | **0.29** | 6/10 | **1.56** | **48.0%** | **+3.27%** |
| SWING-X | 3.47% | 0.27 | −46.0% | 0.08 | 5/10 | 1.18 | 37.9% | +1.02% |
| VCP | 0.45% | 0.10 | −23.3% | 0.02 | 3/10 | 1.22 | 38.0% | +0.84% |
| breakout | −1.57% | 0.04 | −54.1% | −0.03 | 5/10 | 1.23 | 38.8% | +1.19% |
| episodic | −3.10% | −0.36 | −38.5% | −0.08 | 5/10 | 0.87 | 31.7% | −0.58% |
| pullback | −8.76% | −0.29 | −70.5% | −0.12 | 4/10 | 1.09 | 33.9% | +0.34% |
| *Donchian breakout, **same PIT protocol** (control)* | *−10.69%* | *−0.42* | *−75.7%* | *−0.14* | *4/10* | — | — | — |
| *Donchian breakout, all-market top500, 2018-2026* | *−9.00%* | *−0.30* | *−60.6%* | *−0.15* | *3/9* | — | — | — |

The Donchian control was run for this study specifically: the leaderboard's
existing Donchian row is on a different panel *and* a different window, so
comparing the sleeves to it would confound three changes at once. Run under the
identical PIT protocol, the engine's own reference breakout returns **−10.69% /
−0.42** — worse than the all-market row, and the worst line in the table.

### Sub-slice, 2020-07-01 → 2026-07-24

The window FABLE's own study was tuned on.

| Sleeve | CAGR | **Sharpe** | MaxDD |
|---|---:|---:|---:|
| SWING-X | 9.37% | **0.50** | −31.6% |
| stage2 | 2.95% | **0.37** | −22.7% |
| VCP | 1.45% | **0.26** | −16.7% |
| episodic | 1.16% | **0.19** | −13.6% |
| breakout | −0.08% | **0.11** | −54.1% |
| pullback | −3.60% | **−0.03** | −64.8% |
| *Donchian PIT control* | *−8.23%* | *−0.25* | *−64.8%* |

### Blind annual returns (%)

| Year | breakout | VCP | episodic | pullback | stage2 | SWING-X | *rotate3* |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2017 | 42.7 | 11.1 | −6.4 | 12.0 | 21.5 | 41.2 | *32.5* |
| 2018 | −39.0 | −16.6 | −19.2 | −40.9 | −3.9 | −28.3 | *−14.5* |
| 2019 | 8.4 | −4.0 | −13.9 | −9.9 | 21.1 | −11.6 | *13.9* |
| 2020 | −1.9 | 25.0 | 11.8 | 17.3 | 18.8 | 12.8 | *57.4* |
| 2021 | 47.2 | −0.2 | −11.2 | 21.7 | −1.9 | 17.0 | *33.4* |
| 2022 | −23.9 | −13.6 | 1.6 | −35.7 | 0.9 | −1.1 | *13.6* |
| 2023 | 37.5 | 11.6 | 10.2 | 35.1 | 11.5 | 23.0 | *40.9* |
| 2024 | 5.1 | −0.0 | −5.3 | −6.7 | 8.9 | 18.5 | *12.0* |
| 2025 | −30.0 | −1.3 | 4.7 | −30.5 | −8.2 | −17.0 | *0.7* |
| 2026 (to Jul) | −18.1 | −1.2 | 3.2 | −13.2 | −1.8 | −2.0 | *3.3* |

---

## What the table says

### 1. Not one of the six clears the bar. Only stage2 clears zero.

The best sleeve returns 6.47% at 0.70 Sharpe, against 18.48% / 0.97 for
keep-winners rotation and 13.21% / 0.86 for simply holding the Nifty 500. **No
FABLE swing sleeve is a fundable standalone strategy on this universe.** Three of
the six lose money over the blind window and a fourth makes 0.45%.

### 2. FABLE's own ranking of the sleeves does not survive.

FABLE's study found breakout the *only* sleeve still positive out of sample
(+16.4%) and stage2 negative (−4.2%). Over nine and a half blind years the order
is close to reversed:

| Sleeve | FABLE OOS rank | This study's rank |
|---|---:|---:|
| breakout | **1st** (+16.4%) | 4th (−1.57%) |
| stage2 | 4th (−4.2%) | **1st** (+6.47%) |
| VCP | 2nd (−8.4%) | 3rd (+0.45%) |
| pullback | 3rd (−9.5%) | 6th (−8.76%) |
| episodic | 5th (−11.0%) | 5th (−3.10%) |

This is the study's most transferable lesson and it is about method, not about
swing trading: **a single 2.5-year out-of-sample window ranked five strategies
and got the top one and the bottom-of-the-middle one backwards.** Breakout's
+16.4% was 2024-2026 being kind to breakouts; 2025 cost the same sleeve −30.0%
here. Whatever conclusions rest on that one OOS split should be re-derived.

### 3. The signal quality is real. The 10-slot book is where it dies.

Five of the six sleeves have a **profit factor above 1.0 at the candidate level**
— including breakout (1.23) and pullback (1.09), both of which lose money as
books. The reconciliation is slot pressure:

| Sleeve | Candidate plans | Trades taken | Taken / yr | **Skipped for want of a slot** |
|---|---:|---:|---:|---:|
| breakout | 32,304 | 1,047 | 110 | **96.8%** |
| pullback | 56,815 | 2,054 | 215 | **96.4%** |
| SWING-X | 9,444 | 764 | 80 | **91.9%** |
| stage2 | 658 | 345 | 36 | 47.6% |
| VCP | 556 | 353 | 37 | 36.5% |
| episodic | 502 | 488 | 51 | 2.8% |

Breakout generates 3,400 setups a year on the Nifty 500 and can hold ten. Pullback
generates 5,900. **The NAV of those two rows is not a measurement of the signal;
it is a measurement of what happens when you rank 3,400 marginal edges by 126-day
momentum and take the top 110.** The ranking is adverse: the sleeves keep a
positive-expectancy signal population and select from it a subset that loses
money. That is the single most useful thing this study found, and it applies to
the engine's Donchian reference too, which skips a comparable share and posts the
worst NAV of all.

Ranking the sleeves by signal quality gives a materially different order than
ranking them by NAV:

| By NAV Sharpe | By signal profit factor |
|---|---|
| stage2 0.70 | stage2 1.56 |
| SWING-X 0.27 | **breakout 1.23** |
| VCP 0.10 | VCP 1.22 |
| **breakout 0.04** | SWING-X 1.18 |
| pullback −0.29 | pullback 1.09 |
| episodic −0.36 | episodic 0.87 |

Breakout has the second-best entry in the family and the fourth-worst book.

### 4. episodic is the one sleeve with no edge at any level.

It is the only sleeve with a profit factor **below 1.0** (0.87), a negative
average net return per signal (−0.58%) and a negative average net R (−0.12). It is
also the only sleeve that is *not* slot-constrained — 97.2% of its plans were
actually taken — so its −3.10% NAV is a fair reflection of its signals rather than
an artefact of the book. FABLE's own study already had it negative in **both**
windows. Three independent measurements now agree. `sig_episodic` should be
retired, not re-tuned.

### 5. stage2 is the only sleeve that behaves like a real effect.

Three things separate it from the rest:

- **Parameter stability is total.** `rs_lookback=63, vol_x=1.3, target_r=2` was
  chosen in **10 folds out of 10** — the only sleeve here that never once changed
  its mind. The next most stable are breakout and pullback at 8 of 10, and both of
  those lose money, so stability alone is not the point; stability *plus* a
  positive blind curve is.
- **The walk-forward beat its own hindsight reference.** Blind: 6.47% / 0.70.
  Best single parameter set chosen with full knowledge of the whole span: 5.14% /
  0.56. A *negative* honesty gap is the signature of an effect that is not fitted
  — nearly every other row in this repo pays several points for being honest.
- **It is the only sleeve that survived the bad years.** Its worst blind year is
  −8.2%; breakout, pullback and SWING-X each lost 28-41% in 2018 and 17-30% in
  2025.

The caveats are equally real: 6.47% still loses to holding the index, the sleeve
trades only 36 times a year, its worst-case exit approximation is the largest of
the six (a 150-day SMA break compressed into a 120-session cap, with 19.6% of
candidates exiting at a fold boundary rather than on a rule), and its monthly
returns correlate **0.62 with rotation** — so it is not obviously diversifying
either.

### 6. SWING-X's breadth kill-switch is load-bearing.

The stricter gate, **0.40, was chosen in 10 folds out of 10**; the search never
once preferred 0.35. SWING-X is also the best sub-slice row in the family (9.37% /
0.50) and the second-best full-window row. But it still lost 28.3% in 2018 and
17.0% in 2025 with a −46.0% maximum drawdown, and 91.9% of its signals never got a
slot. The gate is doing something; it is not doing enough. Note also that the
original SWING-X number quoted in `TAXONOMY.md` — 32.5% CAGR, Sharpe 1.29 — is a
**full-period in-sample** figure with no OOS curve ever exported. The honest
number for it is 3.47% / 0.27.

### 7. The breakout-shaped sleeves are all the same trade.

Monthly return correlations over the blind window:

| | breakout | pullback | SWING-X | Donchian PIT | stage2 | VCP | episodic |
|---|---:|---:|---:|---:|---:|---:|---:|
| breakout | 1.00 | **0.80** | **0.76** | **0.77** | 0.59 | 0.33 | 0.31 |
| pullback | 0.80 | 1.00 | 0.69 | 0.77 | 0.58 | 0.30 | 0.25 |
| SWING-X | 0.76 | 0.69 | 1.00 | 0.69 | 0.40 | 0.28 | 0.23 |
| VCP | 0.33 | 0.30 | 0.28 | 0.34 | 0.22 | 1.00 | 0.23 |

Breakout, pullback, SWING-X and the engine's Donchian reference run at 0.69-0.80
to each other. Holding several of them is not diversification. VCP and episodic
are the only genuinely decorrelated sleeves (0.22-0.34 against everything), and
both of those return approximately nothing.

---

## Does VCP's signal quality justify its EQ-STACK sleeve role?

**No.** EQ-STACK (`10_stack.py`) allocates **30% of the book** to the VCP sleeve.
The blind evidence does not support that allocation:

- **The book returns 0.45% CAGR at 0.10 Sharpe over 9.5 blind years.** Even the
  hindsight-best parameter set — chosen with full knowledge of the whole period —
  returns only 3.52% / 0.65. There is no parameter choice, honest or dishonest,
  that makes VCP a 30% sleeve.
- **The excuse does not apply here.** For breakout and pullback one can argue the
  NAV understates the signal because 96% of setups never got a slot. VCP skips
  only 36.5%, so its book *is* a fair reading of its signals. The engine's missing
  chandelier trail remains a genuine caveat — VCP is a tight-stop, high-payoff
  setup and "let the winner run" matters more to it than to most — but that caveat
  has to carry the entire 3-point gap to a 3.5% strategy, and then some.
- **The edge is real but tiny and rare.** Profit factor 1.22, 38.0% win rate,
  +0.84% average net per signal, 14.3-session holds, **37 trades a year**. A
  positive expectancy that thin cannot carry 30% of a book.
- **`TAXONOMY.md` already flagged it** — "the VCP sleeve is the drag: 11.8%
  full-period on its own". This study says the drag is worse than recorded: 11.8%
  was a full-period in-sample figure over the post-COVID window; blind over 2017-2026
  it is 0.45%.

The one honest argument in VCP's favour is **decorrelation**: at 0.22-0.34 against
every other sleeve and 0.29 against rotation, it is the least correlated thing in
this study. A 30% allocation to an uncorrelated 0.45% sleeve is still a 30%
allocation to nothing, but if EQ-STACK's designer wanted a diversifier rather than
a return source, the sleeve at least does that job. It should be re-argued on
those terms and sized accordingly — which is far below 30%.

---

## Verdicts

| Sleeve | Verdict |
|---|---|
| **stage2** | **The only survivor.** Real, stable, blind-positive, beats its own hindsight reference. Still loses to the index and correlates 0.62 with rotation, so it is evidence of an effect rather than a strategy to fund. Worth one more study: run it with a genuine SMA150-break exit rather than a 120-session cap. |
| **SWING-X** | **Partial.** Best sub-slice row in the family and its breadth gate is genuinely load-bearing (0.40 chosen 10/10). But 3.47% / 0.27 blind with −46% drawdown is not fundable, and the 32.5% / 1.29 figure in circulation is in-sample. |
| **VCP** | **Does not survive as a return source.** 0.45% / 0.10 blind. Its 30% EQ-STACK weight is not supported. Keep only as a small decorrelated sleeve, if at all. |
| **breakout** | **Does not survive as a book, but the entry is not the problem.** Signal PF 1.23 — second best of the six — against a −1.57% NAV. The failure is 96.8% slot rejection plus adverse momentum-ranked selection. FABLE's +16.4% OOS was one lucky window. |
| **pullback** | **Does not survive.** −8.76% / −0.29 with a −70.5% drawdown, the worst book of the five `sw.py` sleeves. Signal PF 1.09 is barely above break-even and 96.4% of setups never trade. |
| **episodic** | **Retire it.** The only sleeve with a profit factor below 1.0, and the only one whose book is not slot-constrained, so there is no excuse available. Negative in FABLE's IS, FABLE's OOS, and here. |

**The structural finding, which outranks all six:** an event strategy that
generates thousands of setups a year and holds ten positions is not being measured
by its NAV. Five of six sleeves carry a positive-expectancy signal population and
four of six lose money as books. Before any of these sleeves is judged again, the
allocation rule — rank by 126-day momentum, take the top ten — needs its own test,
because on this evidence it is subtracting more than the signals add.

---

## Honesty notes

1. **The NAVs are the engine's version of these sleeves, not FABLE's.** The
   chandelier trail and the MA-break exit are not representable in event mode and
   are replaced by `target_r` and `max_hold_days`. Sleeves whose edge depends on
   letting a winner run — VCP and stage2 most of all — are understated by an
   unknown amount. The candidate-level columns do not have this problem relative
   to each other, because every sleeve and the Donchian control are measured under
   the same substitute policy.
2. **SWING-X's PANIC trail is absent**, and it runs at 10 slots here rather than
   its native 8, for comparability with every other row.
3. **stage2's 120-session hold cap interacts with 12-month folds**: 19.6% of its
   candidates exit at a fold boundary (`period_end`) rather than on a rule. Its
   metrics are the most sensitive of the six to that approximation.
4. **`max_stop_pct` is 0.25 here, not the engine default of 0.08.** Without that
   change the ATR stops would be floored on volatile names and `stop_atr` would be
   inert — but it does mean these rows are not directly comparable with event-mode
   runs elsewhere in the repo that use the default.
5. **Fold hit rates are low across the board** (3-6 of 10). Even stage2 lost money
   in 4 of its 10 blind years.
6. **The signal-quality columns cost every plan at the nominal slot order size**
   (`weight_cap × capital`), so taken and untaken trades are comparable — but an
   untaken trade's costs are hypothetical.

---

## Reproduce

```bash
cd backtest
for s in breakout vcp episodic pullback stage2 swingx; do
  python3 -u wf_fable_swings.py --sleeve $s --out outputs/wf_swing_$s
done
cd .. && for r in backtest/outputs/wf_swing_*/; do
  python3 results/app/visualiser/plot_report.py "$r" \
    --benchmarks NIFTY500,NIFTY_MIDCAP150,NIFTY_SMALLCAP250
done
```

Each run writes the standard contract — `summary.json`, `equity_curve.csv`,
`folds.csv`, `config.json`, `full_period_reference_curve.csv` — plus two files
specific to this study: `candidates.csv` (every plan generated inside a blind test
window, with its fold and the parameters that fold chose) and
`signal_quality.json` (pooled and per-fold win rate, average net, profit factor,
exit-reason mix and slot pressure).

The Donchian PIT control reuses `wf_donchian`'s parameter object, signal cache and
runner unchanged, driven through `wf_family.build_context` with this study's
arguments. Its output and its driver both live in
`backtest/outputs/wf_swing_donchian_pit_reference/`:

```bash
cd backtest && python3 -u outputs/wf_swing_donchian_pit_reference/wf_donchian_pit.py \
  --out outputs/wf_swing_donchian_pit_reference
```

The transcription check that produced the zero-disagreement table above is
`backtest/outputs/verify_sw_port.py`. It imports `sw.py`'s own `sig_*` functions
and runs them against this module's panel object, so it fails loudly if the ports
and `sw.py` ever drift apart.
