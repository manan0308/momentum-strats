# The weekly Bollinger-extreme breakout, run and swept

_Added 2026-08-02. Rule: `strategies/bollinger_extreme_weekly/strategy.py`. Driver:
`backtest/bband_extreme/`. Runs: `backtest/outputs/bband_extreme/`. Tests:
`backtest/tests/test_bband_extreme.py` (11, in the `backtest` suite)._

A user-specified weekly system: buy a stock whose weekly close prints **above
its 55-week moving average plus 3.7 weekly standard deviations** — deliberately
an extreme move rather than an ordinary breakout — fill it at Monday's open,
hold at most 25 names each sized at **4% of the original capital and never
rebalanced**, rank competing signals by 55-week relative strength against
NIFTY500, and exit on a weekly close below either **0.8× the entry price** or the
**34-week moving average**, again at Monday's open. The ambiguous ATR exit leg is
excluded from the base run by instruction and tested separately.

**Protocol, identical to every other family in
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md):** the PIT Nifty-500
price panel with delisted names kept, ≥ ₹1cr / 63-day turnover floor, membership
gating new entries only, ₹10 lakh capital, Groww itemised delivery costs plus 5
bps slippage per side. 1,023 symbols, 760 weekly bars, 2014-01-01 → 2026-07-24.

---

## The verdict in one line

**The rule works — it makes money in ten of thirteen calendar years — and it
still loses to buying the index.** Over the full panel it returns 10.77% a year
against NIFTY500's 13.03% and NIFTY_MIDCAP150's 18.82%. One tuned cell
(`trend70w`) does beat midcap over the five-year window on both CAGR and Sharpe
— but it was found by searching that window, and pinned over the full panel it
gives up 6.9 points and falls back behind. **No cell clears midcap
buy-and-hold in both windows.** The single largest drag is not the entry rule at
all: it is the fixed-rupee sizing, which leaves 60% of capital in idle cash by
construction.

---

## 1. The base spec, window by window (Part A)

Benchmarks interleaved, because the benchmark is the bar. "TIM" is time in
market — the average share of NAV actually invested. "Slots" is the average
share of the 25-name book that was filled; under fixed-rupee sizing these are
**not** the same number, and §2 is about why.

| Window | Period | **CAGR** | **Sharpe** | Sortino | MaxDD | Calmar | TIM | Slots | Trades |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **6m** † | 2026-01-27 → 2026-07-24 | **16.09%** | 2.29 | 3.62 | −2.28% | 7.06 | 19.1% | 18.0% | 0 |
| | *NIFTY500* | *0.85%* | *0.14* | — | *−13.69%* | *0.06* | — | — | — |
| | *NIFTY_MIDCAP150* | *15.81%* | *0.84* | — | *−13.12%* | *1.21* | — | — | — |
| **1y** † | 2025-07-24 → 2026-07-24 | **4.85%** | 0.85 | 1.24 | −4.31% | 1.12 | 14.6% | 13.8% | 4 |
| | *NIFTY500* | *−1.67%* | *−0.05* | — | *−14.82%* | *−0.11* | — | — | — |
| | *NIFTY_MIDCAP150* | *3.80%* | *0.31* | — | *−14.05%* | *0.27* | — | — | — |
| **2y** | 2024-07-24 → 2026-07-24 | **−1.49%** | −0.24 | −0.33 | −11.64% | −0.13 | 20.2% | 18.6% | 20 |
| | *NIFTY500* | *−0.02%* | *0.07* | — | *−18.84%* | *−0.00* | — | — | — |
| | *NIFTY_MIDCAP150* | *3.61%* | *0.29* | — | *−21.09%* | *0.17* | — | — | — |
| **5y** | 2021-07-26 → 2026-07-24 | **10.22%** | 0.72 | 0.99 | −22.05% | 0.46 | 46.3% | 41.4% | 95 |
| | *NIFTY500* | *10.89%* | *0.80* | — | *−18.84%* | *0.58* | — | — | — |
| | *NIFTY_MIDCAP150* | *16.85%* | *1.02* | — | *−21.59%* | *0.78* | — | — | — |
| **full** | 2014-01-01 → 2026-07-24 | **10.77%** | 0.94 | 1.26 | −19.23% | 0.56 | 40.1% | 54.0% | 285 |
| | *NIFTY500* | *13.03%* | *0.86* | — | *−38.30%* | *0.34* | — | — | — |
| | *NIFTY_MIDCAP150* | *18.82%* | *1.09* | — | *−44.23%* | *0.43* | — | — | — |

† **Weather, not climate.** A six-month CAGR is an annualised half-year. The 6m
row closed *zero* trades — its entire 16.09% is twelve open positions marked to
market, and its 2.29 Sharpe and −2.28% drawdown are what 19% average exposure
looks like when the market happens not to fall. The 1y row closed four. Neither
is evidence about the rule; they are included because they were asked for.

The one thing the short windows do say, and it is not nothing: **the strategy's
drawdowns are small because it is mostly in cash**, not because it times
anything. −2.28% against the index's −13.69% over the same six months is an
exposure statistic.

Calendar-year net returns, full panel: **+35.1, +17.1, −10.2, +27.8, −7.7, +4.0,
+25.7, +26.5, +6.0, +7.7, +15.5, −2.6, +1.4** (2014→2026 YTD). Ten positive
years out of thirteen — the losers are 2016, 2018 and 2025 — and a full-panel
Sharpe of 0.94 that beats NIFTY500's
0.86 — the rule is not noise. It is simply outrun by a cheaper alternative.

---

## 2. Time in market: the claimed 63% is not reachable under the spec's own sizing

The source claims roughly 63% time in market. Under the spec as written the
strategy never gets there, and the reason is arithmetic rather than market
conditions.

Twenty-five slots at 4% of the **original** capital is exactly 100% of the
*original* capital — so a fully invested book is fully invested only on day one.
Once NAV has grown, a fully loaded 25-name book is 100% of the starting capital
and therefore a shrinking share of a growing NAV. By 2026 the strategy has
roughly tripled, so 25 full positions would be about 33% of NAV, and everything
else sits in cash earning nothing.

Three defensible readings of "time in market", full panel:

| Reading | Value |
|---|---:|
| Average share of **NAV invested** | **40.1%** |
| Average share of the **25 slots filled** | **54.0%** |
| Sessions holding **at least one** name | **99.1%** |

Neither of the first two is 63%; the third is trivially near 100% and cannot be
what the claim means. The decomposition by year shows both effects moving
independently:

| Year | Invested % of NAV | Slots filled % | Avg names held |
|---|---:|---:|---:|
| 2014 | 61.7 | 58.2 | 14.6 |
| 2015 | 71.6 | 66.5 | 16.6 |
| 2016 | 49.5 | 63.5 | 15.9 |
| 2017 | 66.0 | 84.5 | 21.1 |
| 2018 | 30.4 | 35.5 | 8.9 |
| 2019 | 8.2 | 11.6 | 2.9 |
| 2020 | 39.2 | 46.4 | 11.6 |
| 2021 | 64.4 | 87.2 | 21.8 |
| 2022 | 29.2 | 39.5 | 9.9 |
| 2023 | 30.2 | 68.6 | 17.2 |
| 2024 | 44.7 | 87.7 | 21.9 |
| 2025 | 4.5 | 15.5 | 3.9 |
| 2026 | 6.9 | 23.0 | 5.8 |

2023 is the clearest case: the book was **68.6% full by name count but only 30.2%
invested by capital**. Seventeen positions, and less than a third of the money at
work. 2019 and 2025 are the other failure mode — genuinely few 3.7-sigma
breakouts, so the book was nearly empty on both measures.

**The one number that does land near 63%** is the `size_nav` variant — 4% of
*current* NAV at entry instead of 4% of the original — which runs at **60.2%**
invested over the full panel. If the source's 63% is real, it is describing
NAV-proportional sizing, not the fixed-rupee rule as specified.

That variant is also worth 6.3 points of CAGR (§5), which makes it the single
most consequential clause in the whole spec.

---

## 3. The 20% stop is not a 20% stop

The stop is a test on a **weekly close**, and the fill is the **next session's
open**. By the time a weekly close prints below 0.8× entry the loss is already
at least 20%, and Monday frequently adds to it. Selling at the stop level would
be inventing liquidity that was never offered, so the driver sells at the open
that actually printed.

Realised losses on the 69 initial-stop exits, full panel:

| | |
|---|---:|
| Median | **−22.9%** |
| Mean | **−25.0%** |
| 10th percentile | −34.0% |
| Worst | −51.6% (TECHNO, 2016) |
| Exits worse than −20% | **62 of 69** |

So the rule's "20% risk" is about **25% in practice**, and one trade in eight
that hits the stop loses a third or more. Anyone sizing off a 20% risk unit is
under-reserving by roughly a quarter.

A second structural quirk worth knowing before reading any win-rate column: **the
trend stop is the only mechanism in this design that realises a gain.** The
initial stop only ever books a loss, and winners keep running until the 34-week
average catches them. So in a window where few positions have been caught yet,
the closed-trade win rate collapses toward zero while the NAV is up — the `1y`
row (0% win rate, +4.85% CAGR) and the `trend_off` cell (0% win rate, +20.21%
CAGR, 17 winners still open) are both this artefact, not a broken run.

---

## 4. The research grid (Part B)

Fifteen cells, five-year window 2021-07-26 → 2026-07-24, one variable moved at a
time from the base. Sorted by CAGR.

| Cell | **CAGR** | **Sharpe** | Sortino | MaxDD | Calmar | TIM | Trades | Cost drag |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **trend70w** | **21.22%** | **1.02** | 1.46 | −28.43% | **0.75** | 64.7% | 59 | 0.15 pp/yr |
| trend_off | 20.21% | 0.87 | 1.24 | −35.33% | 0.57 | 82.9% | 30 | 0.08 |
| sd2 | 15.92% | 0.90 | 1.20 | −31.53% | 0.50 | 80.4% | 226 | 0.54 |
| trend45w | 15.11% | 0.91 | 1.28 | −23.69% | 0.64 | 50.7% | 80 | 0.22 |
| atr_chandelier_2.5 | 12.08% | 0.85 | 1.17 | −17.50% | 0.69 | 42.8% | 99 | 0.28 |
| sd3 | 11.90% | 0.72 | 0.95 | −26.59% | 0.45 | 75.3% | 182 | 0.51 |
| stop15 | 11.37% | 0.80 | 1.11 | −20.45% | 0.56 | 43.3% | 94 | 0.28 |
| stop30 | 11.15% | 0.76 | 1.05 | −22.06% | 0.51 | 47.8% | 94 | 0.28 |
| size_nav | 10.31% | 0.74 | 1.03 | −24.27% | 0.42 | 47.0% | 87 | 0.29 |
| **base (the spec)** | **10.22%** | **0.72** | 0.99 | −22.05% | 0.46 | 46.3% | 95 | 0.29 |
| slots40 | 10.22% | 0.72 | 0.99 | −22.05% | 0.46 | 46.3% | 95 | 0.29 |
| slots15 | 9.82% | 0.75 | 1.05 | −20.44% | 0.48 | 41.5% | 79 | 0.25 |
| trim_quarterly | 8.86% | 0.74 | 1.00 | −17.28% | 0.51 | 42.2% | 98 | 0.34 |
| atr_chandelier_1.8 | 8.22% | 0.76 | 0.99 | −14.43% | 0.57 | 35.8% | 120 | 0.38 |
| trend21w | 6.97% | 0.59 | 0.77 | −16.51% | 0.42 | 38.0% | 119 | 0.39 |
| sd4.5 | 4.36% | 0.46 | 0.68 | −18.26% | 0.24 | 16.5% | 33 | 0.12 |
| *NIFTY500 buy & hold* | *10.89%* | *0.80* | — | *−18.84%* | *0.58* | — | — | — |
| *NIFTY_MIDCAP150 buy & hold* | *16.85%* | *1.02* | — | *−21.59%* | *0.78* | — | — | — |

### Sleeve 1 — the ambiguous ATR leg: it helps risk, not return

Adding a Chandelier trail (highest weekly close since entry − k × 14-week ATR)
at k = 1.8 **cuts CAGR from 10.22% to 8.22%** while cutting drawdown from −22.1%
to −14.4%. It fires 96 of the 120 exits, which is the tell: at 1.8× ATR on
weekly bars the trail is tighter than either specified leg and simply becomes
*the* exit rule, ending trends early. Loosening it to 2.5× ATR gives the better
row — 12.08% and a Calmar of 0.69 — but by then it fires only 40 of 99 exits and
is mostly acting as a mild drawdown brake on the original design.

**It was right to keep this out of the base.** The two multipliers disagree about
whether the leg is worth two points of CAGR or costs two, which is exactly what
an underdetermined rule looks like. And it does not survive §5's robustness
check.

### Sleeve 2 — "extreme beats ordinary breakout" is **false** here

| SD multiplier | CAGR | Sharpe | MaxDD | TIM | Trades |
|---|---:|---:|---:|---:|---:|
| 2.0 | **15.92%** | 0.90 | −31.53% | 80.4% | 226 |
| 3.0 | 11.90% | 0.72 | −26.59% | 75.3% | 182 |
| **3.7 (spec)** | 10.22% | 0.72 | −22.05% | 46.3% | 95 |
| 4.5 | 4.36% | 0.46 | −18.26% | 16.5% | 33 |

CAGR falls monotonically as the entry gets more extreme, and it falls hard: the
"ordinary" 2-sigma breakout returns **five and a half points a year more** than
the 3.7-sigma one the spec insists on. The mechanism is visible in the TIM
column — extremity is mostly a way of trading less. At 4.5 sigma the strategy is
invested 16.5% of the time and earns 4.36%.

This is the sleeve that most directly contradicts the source's premise, and it is
the one that holds up best under §5.

### Sleeve 3 — the exit knobs: the trend stop is the expensive one

| Trend exit | CAGR | Sharpe | MaxDD | Trades | | Initial stop | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|---:|---|---|---:|---:|---:|
| 21w | 6.97% | 0.59 | −16.51% | 119 | | 15% | 11.37% | 0.80 | −20.45% |
| **34w (spec)** | 10.22% | 0.72 | −22.05% | 95 | | **20% (spec)** | 10.22% | 0.72 | −22.05% |
| 45w | 15.11% | 0.91 | −23.69% | 80 | | 30% | 11.15% | 0.76 | −22.06% |
| 70w | **21.22%** | **1.02** | −28.43% | 59 | | | | | |
| off | 20.21% | 0.87 | −35.33% | 30 | | | | | |

**The initial-stop width barely matters** — 15%, 20% and 30% land within 1.2
points of each other, because only 69 of 285 full-panel exits ever come from that
leg. The stop is a tail control, not a return driver.

**The trend stop is where the money is, and looser is better all the way out.**
Every loosening step adds CAGR: 21w → 34w → 45w → 70w runs 6.97 → 10.22 → 15.11
→ 21.22. Turning the leg off entirely still returns 20.21%, but Sharpe falls to
0.87 and drawdown blows out to −35.3%, so 70 weeks is the peak rather than the
edge of a cliff. The reading is that a 34-week average on weekly closes is a
*fast* filter for a rule whose winners are held a median of 26 weeks and up to
114 — it keeps cutting trends that had not finished.

An independent construction agrees. The same rule run through the house
event-mode pipeline (`backtest/outputs/dropin_bband_extreme_nifty500/`), which
has no trend exit at all and holds up to 500 sessions, returns **18.72% / 1.26 /
−19.9%** over the same five years. That run differs in sizing and stop
resolution too, so it is corroboration rather than a controlled comparison — but
it points the same way as the ladder.

### Sleeve 4 — let winners run: **confirmed, mildly**

Trimming every position back to 4% of current NAV each quarter costs **1.4 points
of CAGR** (10.22% → 8.86%) and buys 4.8 points of drawdown (−22.05% → −17.28%).
Sharpe is a wash (0.72 → 0.74). So the "key feature" claim is directionally
right — the un-trimmed book does earn more — but it is a return-for-risk trade
rather than free money, and on a risk-adjusted basis the two are
indistinguishable over five years. Over the full panel the gap widens in the
spec's favour (10.77% vs 9.70%) with Sharpe still level (0.94 vs 0.93).

The sizing variant is a much bigger lever than the trimming rule: `size_nav` is
+0.1 points over five years but **+6.3 points over the full panel** (§5), because
the cash drag it removes compounds with NAV growth and five years is not long
enough for it to bite.

### Two knobs that do nothing, reported so they are not re-tested

`slots40` is **bit-for-bit identical to the base** (10.2185% / 0.7176 / −22.05%).
Widening the book past 25 changes nothing because the binding constraint was
never slots — 25 × 4% of original capital already exhausts the cash. Average
occupancy simply restates as 25.9% of 40 instead of 41.4% of 25: the same 10.35
names. Narrowing to 15 slots costs 0.4 points. **Book width is not a live knob
in this design; the sizing rule is.**

---

## 5. The two answers — and why neither is a forecast

### Best CAGR, ignoring drawdown

> **`trend70w`** — the spec with the trend exit moved from a 34-week to a
> 70-week moving average.
>
> | CAGR | Sharpe | Sortino | MaxDD | Calmar | TIM | Slots | Trades | Win rate | Profit factor | Cost drag |
> |---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
> | **21.22%** | 1.02 | 1.46 | −28.43% | 0.75 | 64.7% | 52.6% | 59 | 32.2% | 4.81 | 0.15 pp/yr |
>
> Runner-up: `trend_off` at 20.21% / 0.87 / −35.33%.

### Best risk-adjusted (Sharpe, tiebreak Calmar)

> **`trend70w` again** — Sharpe 1.0235, the highest in the grid, and Calmar 0.75,
> also the highest. Same row as above.
>
> Runner-up: `trend45w` at Sharpe 0.9118 / Calmar 0.6379 / 15.11% CAGR, with a
> materially gentler −23.69% drawdown.

**Both answers are the same cell, and both are in-sample.** The grid saw the
whole 2021–2026 window, every cell was scored on it, and the winner was chosen
after looking. That is not a walk-forward and it is not a forecast.

[`SWING_METHODS_BLIND_REPORT.md`](SWING_METHODS_BLIND_REPORT.md) §2 states the
law this repo has now hit four times — the DMA ladder's `both, MA100` cell, the
momentum-live winner-trail, swing method 7, and now this: **a good cell existing
inside a grid is not the same thing as a protocol being able to find it.** In
that report, method 7's hindsight-best cell returned 24.35% pinned over the blind
span while blind selection got 6.22%, an 18-point gap on a cell the original
authors had already flagged as probably luck.

### What the cheapest available check says (Part C)

Nine cells re-run **pinned over the full 2014–2026 panel**. Still not blind — the
cells were chosen by looking at 2021–2026 — but it is the cheapest test of
whether a grid result is a property of the rule or of one window.

| Cell | 5y CAGR | **full CAGR** | 5y Sharpe | **full Sharpe** | full MaxDD | full TIM | Holds up? |
|---|---:|---:|---:|---:|---:|---:|---|
| base (spec) | 10.22% | 10.77% | 0.72 | 0.94 | −19.23% | 40.1% | — |
| **trend70w** | **21.22%** | **14.36%** | 1.02 | 1.01 | −22.81% | 54.5% | **yes, −6.9 pts** |
| sd2 | 15.92% | 13.40% | 0.90 | 1.10 | −28.19% | 54.2% | yes |
| sd3 | 11.90% | 13.00% | 0.72 | 1.12 | −18.86% | 47.4% | yes, improves |
| trend45w | 15.11% | 12.42% | 0.91 | 1.00 | −19.95% | 45.5% | yes |
| trend_off | 20.21% | 13.79% | 0.87 | **0.76** | **−41.86%** | 96.0% | risk-adjusted: **no** |
| atr_chandelier_2.5 | 12.08% | **8.99%** | 0.85 | 0.80 | −20.73% | 41.2% | **no — inverts** |
| size_nav | 10.31% | **17.09%** | 0.74 | 1.01 | −28.98% | 60.2% | **understated at 5y** |
| trim_quarterly | 8.86% | 9.70% | 0.74 | 0.93 | −18.99% | 37.8% | yes (still worst) |

Three things fall out of this table, and they are the most useful part of the
report:

1. **The winner's 21.22% is a 2021–2026 number.** Pinned over the full panel the
   same parameters return **14.36%** — a **6.9-point honesty gap**, in line with
   every other gap this repo has measured. Its Sharpe holds (1.02 → 1.01), which
   is the more encouraging half.
2. **The ATR sleeve's best cell inverts.** `atr_chandelier_2.5` beat the base by
   1.9 points over five years and *loses* to it by 1.8 points over twelve. This
   is the clearest single warning against reading §4's ordering as a ranking of
   ideas: it is a ranking of cells in one window.
3. **The biggest effect in the study was never in the grid's headline.**
   `size_nav` — a sizing clause, not an entry or exit rule — is worth +0.1 points
   over five years and **+6.3 points over the full panel** (17.09% vs 10.77%),
   and is the only cell that gets time-in-market near the claimed 63%.

**And the bar is still not cleared.** The best full-panel row in the entire
study, `size_nav` at 17.09% / Sharpe 1.01, sits below NIFTY_MIDCAP150 buy-and-hold
at 18.82% / 1.09 over the same window, with a worse drawdown (−28.98% vs
−44.23% — the one place the strategy genuinely wins). Over five years the best
in-sample cell (trend70w, 21.22% / 1.02) does clear midcap's 16.85% / 1.02 on
return at equal Sharpe, but that is the searched number, not the pinned one.

### What the honest version would be

If you want a number to actually trade on, the protocol is the repo's standard
one and it is a different run from this report:

1. Declare the grid **before** looking — the four sleeves above are already a
   reasonable declaration.
2. Expanding train from 2014-01-01, ten 12-month blind test windows from
   2017-01-02, parameters locked by **train** Sharpe before each window opens.
3. Chain-link the out-of-sample pieces; quote that curve only.
4. Report the full-period hindsight-best beside it as the honesty gap.

`backtest/wf_family.py` runs exactly this and the drop-in pipeline exposes it via
`--mode walkforward`. The obstacle is not the protocol, it is that the literal
spec's fixed-rupee sizing does not fit the drop-in contract (§7), so the driver
in `backtest/bband_extreme/` would need a fold loop added. That is a contained
piece of work and it is the right next step if these numbers are going to matter.
Based on every other family in this repo, **expect the blind number to land
several points below 21.22%, and plausibly below the base 10.22%.**

---

## 6. Cost drag: a weekly *cadence*, not weekly *turnover*

The repo's weekly-rebalanced systems pay 5–11 percentage points of CAGR a year
in friction. **This one pays 0.15.**

| Window | Gross CAGR | Net CAGR | **Drag** | Total friction on ₹10 lakh |
|---|---:|---:|---:|---:|
| 5y, base | 10.51% | 10.22% | **0.29 pp/yr** | ₹20,944 |
| full, base | 10.93% | 10.77% | **0.15 pp/yr** | ₹62,010 |
| 5y, sd2 (the busiest cell) | 16.47% | 15.92% | 0.54 pp/yr | ₹48,883 |
| 5y, trend_off (the quietest) | 20.29% | 20.21% | 0.08 pp/yr | ₹7,117 |

The gap with the rest of the repo is entirely holding period. This strategy
*decides* weekly but *trades* rarely: 285 round trips in 12.5 years is 23 entries
a year into a 25-slot book — under one book-turn annually — with a **median hold
of 26.4 weeks** (mean 31, max 114). A weekly-rebalanced momentum book turns
several times a year on the same cadence. Friction scales with turnover, not with
how often you look.

**Costs are therefore not a live consideration for this design**, and the entire
cost range across all 30 cells (0.02 to 0.54 pp/yr) is smaller than the noise
between any two adjacent grid cells. That also means the strategy cannot be
rescued by a gentler cost model — there is nothing there to give back.

---

## 7. What proved underdetermined, beyond the ATR leg

The user flagged the ATR formula. Five other clauses also needed a decision, and
each is called out where it is made in the code:

1. **"55 RS setting"** → read as the stock's 55-week simple return minus
   NIFTY500's over the same span. A 55-period Mansfield RS or a ratio-line slope
   were equally available readings; this one needs no smoothing constant, and
   since it is used only to *rank* candidates the alternatives are often monotone
   transforms of it. **It almost never bites.** Across the 656 execution weeks of
   the full-panel base run, signals fired in 328 and averaged 1.24 a week; only
   **2 weeks produced more than 25 candidates at once**, and the slot ceiling
   turned away just 31 candidates in 12.5 years. Cash ran out more often than
   slots did (65 times), which is §2's problem, not the ranking's. So whichever
   reading of "55 RS" is correct, it is not what decides this strategy's returns
   — a different RS definition would change a few dozen picks out of 297.
2. **Which standard deviation.** Sample (`ddof=1`) over exactly the same 55
   closes as the mean, and no row scored on a partial window. A population SD
   would lower the band by ~1% and fire slightly more often.
3. **Freshness.** The spec has no "first week only" clause, so none was added. It
   turns out not to matter: a name in the book cannot re-enter, and a name that
   has just exited is either below its 34-week average or 20% under water, so it
   cannot simultaneously be 3.7 sigma above its 55-week mean.
4. **Stop reference price.** The 20% stop is measured against the *filled* entry
   price including slippage, not the signal-week close.
5. **What happens when a held name leaves the index.** Membership gates entries
   only; a position is exited by the rule, not by the index committee. This
   matches every other event-replay family in the repo. A delisting force-exits
   at the last printed close (4 of 285 full-panel exits).

**The one clause that most needs the user's confirmation is the sizing**, because
§2 and §5 show it is worth more than any entry or exit knob in the study. "4% of
original capital" was implemented literally, as instructed; if what was meant was
"4% of the book", the correct row is `size_nav` at **17.09% / 1.01 / −28.98%**
over the full panel, not the base's 10.77%.

---

## 8. Honest limits

**The whole of §4 is in-sample.** Quote §1's base row or §5's pinned column;
§4's ordering is a ranking of cells in one window, and cell 2 of §5 shows one of
them inverting outright.

**Benchmarks are price indices, not total-return.** NIFTY500 and
NIFTY_MIDCAP150 as loaded exclude dividends, so the ~1–1.5% yield those indices
carry is missing from the bar the strategy is being held to. The strategy's own
returns are likewise price-only. **This flatters the strategy**, and the gaps in
§1 are if anything understated. NIFTY_MIDCAP150's series is also missing 1 to 3
interior sessions per window (forward-filled by `engine.benchmark_curve`, which
flags it in every `summary.json`); its first covered session equals the window
start in both cases, so the comparison spans are identical and the effect is
immaterial.

**Delisting handling is bounded forward-looking hygiene.** The weekly panel does
not forward-fill a symbol past its last printed bar, which requires knowing when
that bar was. The alternative — carrying a dead price forever — would let a
delisted name be held at a frozen mark indefinitely, which is far worse. It
affects only the final partial week of a delisted symbol's life, and 4 of 285
exits. It is the same class of choice as the repo's documented `--glitch-filter`,
and it is on by necessity rather than by option.

**Unadjusted corporate actions cost the strategy money, they do not make it
any.** 13 of the 285 full-panel trades sit on symbols carrying a >50% one-day
close move somewhere in the window (`data_api.find_scale_glitches`). Their mean
net return is **+13.2%** against **+22.9%** for the other 272 — two of the five
worst trades in the whole run (MASTEK 2015, DISHMAN 2016) are unadjusted
demerger gaps booked as −50% losses. So the headline is mildly *pessimistic* on
this axis, not flattered. Repairing those CAs (task #60) would move these numbers
up, not down.

**One universe only.** Everything here is PIT Nifty-500. The all-market bands
(`top500`/`top750`/`top1000`) start in 2016 and would change both the window and
the width at once; [`all_market_universes_section.md`](all_market_universes_section.md)
already shows universe width has no reliable sign across families, so a rerun
there is a separate question rather than a confirmation.

**No gold, no overlay, no blend.** As specified.

---

## 9. Files

| path | what it is |
|---|---|
| `strategies/bollinger_extreme_weekly/strategy.py` | the rule: weekly resample, band, RS, exit precedence — plus a legal event-mode drop-in |
| `backtest/bband_extreme/strategy.py` | the literal simulator: fixed-rupee sizing, weekly-close exits, next-open fills |
| `backtest/bband_extreme/run.py` | the driver — Parts A, B and C |
| `backtest/tests/test_bband_extreme.py` | 11 pinned tests (band arithmetic to 1e-6, exit precedence, the gap-through fill) |
| `backtest/outputs/bband_extreme/A_<window>_base/` | Part A, one directory per window |
| `backtest/outputs/bband_extreme/B_5y_<cell>/` | Part B, one directory per cell |
| `backtest/outputs/bband_extreme/C_full_<cell>/` | Part C, the pinned full-panel reruns |
| `backtest/outputs/bband_extreme/grid.csv`, `index.json` | every row in this report, machine-readable |
| `backtest/outputs/dropin_bband_extreme_nifty500/` | the pipeline event-mode approximation (§4), in the web app catalog |

Each run directory carries the repo's standard output contract, plus an
`occupancy.csv` this study adds — because under fixed-rupee sizing the invested
fraction of NAV and the fraction of the book that is full are different numbers,
and §2 is unanswerable with only one of them.

```bash
python3 backtest/bband_extreme/run.py            # all 30 cells, ~20s after the panel loads
python3 backtest/bband_extreme/run.py --only A   # just the window table
python3 -m pytest backtest/tests/test_bband_extreme.py -q
```
