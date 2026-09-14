# Six alpha sleeves from the literature, blind — and none of them reaches 33%

_Added 2026-08-02. Script: [`backtest/studies/wf_alpha_sleeves.py`](../../backtest/studies/wf_alpha_sleeves.py).
Tests: [`backtest/tests/test_wf_alpha_sleeves.py`](../../backtest/tests/test_wf_alpha_sleeves.py).
Runs: `backtest/outputs/wf_alpha_*`._

The brief was to test the genuinely unexplored levers in the academic momentum
literature under the house blind protocol, and to find out whether any honest
path to a 33-35% pure-equity book exists in this data.

**It does not.** Six sleeves, four of them from named papers, all run blind on
the same panel and the same protocol as everything on
[`results/record/WALKFORWARD_LEADERBOARD.md`](../record/WALKFORWARD_LEADERBOARD.md). The best of them
lands at **24.55%**, five points short of the `wf_mom_lowvol` bar of 28.89%, and
**not one sleeve beats that bar on CAGR**. The single largest improvement found
anywhere in this study came from *removing* the parameter search rather than
adding a signal: the pinned `mom_lowvol` book returns **30.83%** blind against
the searched 28.89%, and that — a strategy with no free parameters at all — is
the closest this repo has come to the target. It is still 2.2 points short.

---

## Protocol, and the proof the harness is honest

Identical to every row on the leaderboard: point-in-time Nifty 500 prices from
`data/pit/pit_nifty500_package/prices/dhan` (the panel that keeps the delisted
names) tail-spliced with `data/equities_csv` after 2026-04-24, a ≥ ₹1 cr / 63-day
turnover floor, an expanding training window from 2014-01-01, ten 12-month blind
folds from 2017-01-01 to 2026-07-24, parameters locked by **train Sharpe**
before each window opens, Groww itemised delivery costs plus 5 bps slippage on
₹10 lakh, monthly rebalance.

`wf_alpha_sleeves.py --family lowvol` re-runs `mom_lowvol` through this file's
own driver and returns **28.89% / 1.44 / -35.6%**, with all ten fold returns
(+44.39, -8.39, +7.58, +35.96, +91.75, +16.57, +47.00, +41.48, +15.54, +8.74)
and the hindsight reference (31.4976% / 1.466) matching
`outputs/wf_mom_lowvol/summary.json` to the last decimal. The harness is the
published one; every difference below is the sleeve.

Every scorer also carries hand-computed pinned rows and a causality test in
which all prices after the decision date are multiplied by 3.7 and every feature
must come back unchanged. Fourteen tests, all passing.

---

## The table

Blind out-of-sample, ten 12-month folds, 2017-01-02 → 2026-07-24. The
"hindsight" column is the best single parameter cell over the whole span chosen
by the same objective — the honesty gap.

| Rank | Sleeve | Paper | CAGR | **Sharpe** | MaxDD | Calmar | Folds up | Hindsight CAGR | Gap |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| — | *`wf_mom_lowvol` — **the bar*** | — | *28.89%* | ***1.44*** | *-35.6%* | *0.81* | *9/10* | *31.50%* | *2.61* |
| 1 | `lowvol_volscaled` | — | 28.70% | **1.44** | -35.6% | 0.81 | 9/10 | 30.98% | 2.28 |
| 2 | `echo` | Novy-Marx (2012) | 24.55% | **1.35** | -38.1% | 0.65 | 9/10 | 24.92% | 0.36 |
| 3 | `allmarket top750` † | — | 23.90% | **1.22** | -46.8% | 0.51 | 7/9 | 25.64% | 1.74 |
| 4 | `residual_mom` | Blitz, Huij & Martens (2011) | 23.26% | **1.29** | -47.5% | 0.49 | 9/10 | 29.98% | 6.72 |
| 5 | `allmarket top500` † | — | 22.59% | **1.16** | -42.1% | 0.54 | 7/9 | 23.04% | 0.44 |
| 6 | `fip` | Da, Gurun & Warachka (2014) | 21.99% | **1.20** | -35.2% | 0.63 | 9/10 | 23.97% | 1.98 |
| 7 | `tom` | Ariel (1987), Lakonishok & Smidt (1988) | 19.46% | **1.46** | **-23.4%** | **0.83** | 9/10 | 26.13% | 6.67 |
| — | *`fip`, discrete side — diagnostic* | — | *19.08%* | *1.04* | *-44.9%* | *0.43* | *8/10* | *25.55%* | *6.47* |

† The all-market rows cover **2018-01-01 → 2026-07-24**, because that database
starts in 2016 and cannot train from 2014. They are not comparable with the rows
above. Over their own window the PIT `mom_lowvol` curve returns **27.18% / 1.33**,
which is the number they lose to.

Sub-slice 2020-07-01 → 2026-07-24, for comparison with the repo's older
full-period backtests: `lowvol_volscaled` 40.81% / 1.87; `allmarket top750`
40.88% / 1.93; `echo` 37.32% / **2.00**; `allmarket top500` 36.31% / 1.72;
`residual_mom` 33.91% / 1.80; `fip` 31.04% / 1.63; `tom` 28.52% / 1.92. The bar
is 41.28% / 1.88.

### Are the differences real?

Paired fold-return differences against the bar's own ten folds:

| Sleeve | Mean difference | t | Folds beaten |
|---|---:|---:|---:|
| `lowvol_volscaled` | -0.26 pp | -0.75 | 4/10 |
| `echo` | -3.67 pp | -1.65 | 4/10 |
| `residual_mom` | -5.72 pp | **-2.02** | 2/10 |
| `fip` | -7.27 pp | **-2.29** | 2/10 |
| `tom` | -9.93 pp | **-3.06** | 2/10 |
| `allmarket top750` | -1.96 pp | -0.69 | 3/9 |
| `allmarket top500` | -4.51 pp | -1.05 | 3/9 |

Three sleeves are worse than the bar at conventional significance. The other
four are negative but inside the noise of ten observations. **Nothing in this
study is positive on any axis that matters.**

---

## Sleeve by sleeve

### 1. Residual momentum — Blitz, Huij & Martens (2011)

_"Residual Momentum", Journal of Empirical Finance 18(3). The claim: ranking on
the 12-1 momentum of the residual from a rolling 36-month factor regression earns
the same premium as conventional momentum at roughly half the volatility — close
to double the Sharpe — with much smaller crash exposure._

**Blind: 23.26% / 1.29 / -47.5%.** Against the bar that is 5.6 points of CAGR
and 0.15 of Sharpe worse, and the drawdown is 12 points *deeper* — the exact
opposite of the paper's headline. All ten folds chose the same cell
(`top_n=8, scaling=tstat, vol_split=median`), so this is not parameter thrash;
the signal simply ranks worse than the total return it was meant to purify.

The honesty gap is the widest of the six at 6.7 points, and the disagreement
inside it is instructive: the hindsight winner is the **unscaled** residual sum
(29.98% / 1.41), while all ten blind folds picked the volatility-scaled t-stat
version that the paper specifies. Part of that 6.7-point gap is period — the
reference curve runs from 2014 and the blind curve from 2017, as everywhere on
this leaderboard — but the two answers disagree about the one thing the paper is
most specific about, which is worth knowing before anyone treats the scaling as
settled.

**Two deviations that matter, stated plainly.** First, this is a *single-factor*
residual — the regression is on NIFTY 500 alone, because this repo has no Indian
SMB/HML series with which to build the three-factor residual the paper actually
specifies. What is tested here is the market-beta-stripped version of the idea,
not a replication. Second, the score needs 36
months of history, which costs breadth: across 151 rebalance dates a median of
424 names get a regression, 91.8% of the eligible set, with a worst date of
62.6%. The breadth cost is real but small, and it is not what sank the sleeve.

### 2. Frog in the pan — Da, Gurun & Warachka (2014)

_"Frog in the Pan: Continuous Information and Momentum", Review of Financial
Studies 27(7). The claim: momentum built on gradual, continuous information —
low information discreteness, ID = sign(PRET) × (%neg − %pos) — is far stronger
and does not reverse, while jump-driven momentum is weak._

**Blind: 21.99% / 1.20 / -35.2%,** applied as a filter over `mom_lowvol`'s own
pool. It is 6.9 points of CAGR below the unfiltered book at a t of -2.29, and
it wins only 2 of 10 folds. The one thing it preserves is the drawdown (-35.2%
vs -35.6%), so the filter is not destroying risk control — it is destroying
return.

**The paper's direction is nevertheless correct, and that is the interesting
part.** The mirror-image run that keeps the *jumpiest* names instead of the
smoothest returns **19.08% / 1.04 / -44.9%** — worse than the continuous side on
every axis, by 2.9 points of CAGR, 0.16 of Sharpe and 9.7 points of drawdown.
So continuous information really does beat discrete information on this
universe, exactly as Da-Gurun-Warachka predict. It is just that **both sides of
their sort lose to not sorting at all.** The ID statistic is picking a real
distinction; it is throwing away more momentum than the distinction is worth.

### 3. The echo — Novy-Marx (2012)

_"Is momentum really momentum?", Journal of Financial Economics 103(3). The
claim: the momentum premium comes from the intermediate horizon (t-12 to t-7)
and the recent past (t-6 to t-2) has little predictive power of its own._

**Blind: 24.55% / 1.35 / -38.1%** — the best of the four paper sleeves and still
4.3 points behind the bar, though at t = -1.65 that gap is inside the noise. It
carries the narrowest honesty gap in the study (0.36 points), and its sub-slice
Sharpe of **2.00** is the highest number of any row here.

**The walk-forward rejected the paper's own hypothesis.** Nine of ten folds chose
`echo_recent` — the double sort that puts the recent 6-2 leg back in — rather
than the pure echo Novy-Marx argues for. Pinning the pure echo and running it
with no tuning at all gives **24.06% / 1.19 / -47.9%**, against **30.83% /
1.48 / -38.5%** for the pinned standard 12-1 low-vol book on the identical
protocol. On Indian equities over this decade the intermediate horizon alone is
6.8 points of CAGR and 10 points of drawdown worse than the ordinary 12-1 score.
The echo is not what carries momentum here.

### 4. Vol-scaled × low-vol — the untested cross

`csmom_volscaled` proved inverse-vol sizing was worth ~4 points of CAGR on a
wide 12-1 book; `mom_lowvol` proved the low-vol screen. The cross had never been
run.

**Blind: 28.70% / 1.44 / -35.6% — a no-op.** It is the bar to within a rounding
error (-0.26 pp per fold, t = -0.75), and the reason is arithmetic. At the
champion's width of eight names a 15% weight cap leaves the feasible spread
around the 12.5% equal weight at ±2.5 points, so "inverse-vol weighting" and
"equal weighting" are nearly the same book. That is why the cap was made a
searchable axis rather than inherited: `cap=1` is the cell that lets the tilt
actually tilt.

**Blind selection rejected the uncapped cell in all ten folds**, and it was
right to. Pinned and untuned over the whole blind span, uncapped inverse-vol at
`n=8, median` returns **30.49% / 1.48 / -39.0%** against the identically pinned
equal-weight book's **30.83% / 1.48 / -38.5%**. Like-for-like, the tilt is worth
-0.34 points of CAGR, zero Sharpe and half a point of extra drawdown. Inverse-vol
sizing earns its keep on a 25-50 name book because that book contains genuinely
different volatilities; inside the calm half of the cross-section at eight names,
there is nothing left to equalise.

### 5. Turn of month — Ariel (1987), Lakonishok & Smidt (1988)

_"A monthly effect in stock returns", JFE 18(1); "Are seasonal anomalies real?",
RFS 1(4). The claim: essentially all of the market's cumulative return accrues in
the days around the turn of the month._

**Blind: 19.46% / 1.46 / -23.4%.** The highest Sharpe and the smallest drawdown
in this study, and 9.4 points of CAGR below the bar at t = **-3.06**, the most
significant negative result here.

This is not really a failure of the seasonal effect — it is a demonstration of
what a de-risking overlay does to a compounding book. The schedule was never
required to be defensive: `mid=1.0` is a control cell that switches the overlay
off entirely and reproduces the frozen book exactly, and the walk-forward could
have chosen it in any fold. It chose `mid=0.5` in six folds and `mid=0.0` in
four, i.e. it always wanted to sit out mid-month, because train Sharpe prefers
lower volatility and mid-month exposure is where the volatility is. This is the
same mechanism the leaderboard's regime-stack addendum identifies: an
expanding-window Sharpe selector systematically buys insurance.

**And this number is flattered on purpose.** The exposure schedule scales the
frozen book's daily return; the commission and slippage of moving in and out of
half the book twice a month are not charged. The blind curve's chosen schedules
imply **17.1 book-units of exposure turnover per year**, which at 10-20 bps per
unit is 1.7% to 3.4% of capital annually. Charged honestly, 19.46% becomes
roughly **16-18%**. A cost-free version of the idea already loses by 9.4 points;
the real one loses by 11 to 13.

### 6. `mom_lowvol` on the wider honest universe

The champion selection rule, unchanged, on the survivorship-free CA-repaired
all-market panel — the first time it has met a universe wider than the Nifty 500.

**top500: 22.59% / 1.16 / -42.1%. top750: 23.90% / 1.22 / -46.8%.** Both over
2018-2026, against the PIT champion's **27.18% / 1.33** over the identical
window. Widening the universe costs 3.3 points of CAGR and 0.11 of Sharpe at
top750, and 4.6 points and 0.17 at top500 — and adds 8 to 11 points of drawdown.
Neither difference clears significance (t = -0.69 and -1.05 on nine paired
folds), so the honest summary is "no better, probably worse, and definitely
riskier".

Note the direction *within* the all-market panel: top750 beats top500. Adding
the 501-750 microcap band helps relative to the liquid 500 on the same panel,
which is consistent with the repo's earlier finding that universe width has no
reliable sign. The loss is against the Nifty-500 PIT panel, not against depth
as such. Both all-market runs also drifted off the champion's `top_n=8`: seven
of nine folds chose `top_n=15`, so the rule the wider universe wanted is a
different rule.

---

## The finding that was not a sleeve

Two of the three pinned diagnostics run here came out ahead of the searched
version of the same book, and the larger instance is the champion itself:

| Book | Selection | CAGR | Sharpe | MaxDD |
|---|---|---:|---:|---:|
| `mom_lowvol`, grid searched by train Sharpe | blind | 28.89% | 1.44 | -35.6% |
| `mom_lowvol` pinned at `top_n=8, median`, no search | pinned | **30.83%** | **1.48** | -38.5% |
| …uncapped inverse-vol sizing on the same pinned book | pinned | 30.49% | 1.48 | -39.0% |
| pure Novy-Marx echo, same pinned width and screen | pinned | 24.06% | 1.19 | -47.9% |

**Not searching is worth +1.94 points of CAGR and +0.04 Sharpe**, at 2.9 points
of extra drawdown. Every fold's search was legitimate and blind, and it still
gave away nearly two points relative to simply holding the cell the folds kept
converging on. (The third pinned diagnostic, the pure echo, is *below* its own
searched family at 24.06% against 24.55% — but that pair is not like-for-like,
since the searched family was free to pick the `echo_recent` double sort and did
so in nine folds. The clean pinned-versus-searched pairs are the two `mom_lowvol`
rows.) This is the eleventh independent occurrence of the pattern
`results/record/STORY.md` §8 law 2 names — "a good cell in a grid is not the same thing as a
protocol that can find it" — and it is the only lever in this entire study that
moves the number in the right direction.

The caveat is unavoidable and must be stated: `top_n=8, vol_split=median` is
known to be the right cell *because the folds converged on it and it is also the
hindsight winner*. Pinning it is a decision taken with knowledge of the answer.
The 30.83% is therefore not a blind number and does not belong on the
leaderboard as one. What it does establish is a ceiling: **even with the
parameter search removed by hindsight, this book returns 30.83%, not 33%.**

---

## Does an honest path to 33-35% pure equity exist in this data?

**No — and the binding constraint is none of the three candidates.**

The evidence, assembled:

- The blind ceiling is unmoved at **28.89%**. Six new sleeves, four from named
  papers, produced a best of 24.55%. Nothing came within four points.
- With the parameter search removed by hindsight, the ceiling is **30.83%**.
  With full hindsight over each sleeve's own grid, the best cell anywhere in
  this study is `mom_lowvol`'s own 31.50%. Even cheating twice does not reach 33.
- No blend helps *the return*. Every 50/50 daily-rebalanced blend of a sleeve
  with the bar lands below the bar's CAGR; the best is `echo` at 26.84% / 1.44.
  Two blends do nudge the Sharpe up — `tom` to 1.51 and `residual_mom` to 1.46 —
  by giving away 4.6 and 2.6 points of CAGR respectively, which is the wrong
  trade for this mission. Correlations to the bar run 0.76 to 1.00, and the one
  genuinely lower-correlated sleeve (`residual_mom` at 0.76 daily) is also the
  one with a 47.5% drawdown.

**It is not breadth.** Widening to the survivorship-free top-500 and top-750
made the champion worse on both axes over a matched window. The literature's own
answer to "where is more momentum premium" — more names — is measurably wrong
here.

**It is not friction.** Nothing in this study was killed by costs. The sleeves
trade at the same monthly cadence and the same width as the bar and pay the same
bill; `fip` and `residual_mom` lose on *selection*, holding different names, not
on turnover. Friction only became decisive in the one sleeve that added trading
(`tom`), and that sleeve was already losing by 9.4 points before its bill was
charged.

**It is not crash risk.** The drawdown-reducing sleeve works: `tom` delivers
-23.4% against the bar's -35.6% and the best Sharpe in the study. It converts
risk into return at a ruinous exchange rate — 12 points of drawdown bought for
9.4 points of CAGR — and every other de-risking device in this repo has done the
same.

**The binding constraint is the return distribution of the underlying
cross-section.** The bar's 28.89% is built out of one year: 2021 returned
+91.75%, and dropping that single fold takes the remaining nine years to
**23.04%**. Every sleeve here has the same shape — `echo` made +94.6% in 2021,
`residual_mom` +87.7%, the all-market top750 book +99.6%. The strategies are not
different bets; they are the same bet on the same small-cap melt-up, re-scored
seven ways. A 33-35% blind CAGR over 2017-2026 requires either a second 2021 or
a way of earning 30%+ in the ordinary years, and no ranking signal tested in this
repo — a dozen momentum families, seven ML studies, and now four papers — has
produced one. The 41.28% sub-slice number is what 33-35% looks like when the
window is chosen to contain the melt-up and exclude 2018 and 2019.

If the 33-35% target is to be pursued further, the only levers this study leaves
standing are **outside the pure-equity constraint** — leverage on a book whose
Sharpe is already 1.44-1.48, or the gold sleeve that produced this repo's only
genuine risk-adjusted win. Inside pure equity, on this panel, the honest number
is 28.89% blind and 30.83% pinned, and the remaining gap to 33% is not a signal
that has yet to be found. It is the market.

---

## Reproduce

```bash
cd backtest
python3 -m pytest tests/test_wf_alpha_sleeves.py -q          # 14 pinned + causality tests

python3 studies/wf_alpha_sleeves.py --family lowvol           --out outputs/wf_alpha_lowvol_control      # the 28.89% control
python3 studies/wf_alpha_sleeves.py --family residual_mom     --out outputs/wf_alpha_residual_mom        # ~55s
python3 studies/wf_alpha_sleeves.py --family fip              --out outputs/wf_alpha_fip                 # ~32s
python3 studies/wf_alpha_sleeves.py --family echo             --out outputs/wf_alpha_echo                # ~58s
python3 studies/wf_alpha_sleeves.py --family lowvol_volscaled --out outputs/wf_alpha_lowvol_volscaled    # ~60s
python3 studies/wf_alpha_sleeves.py --family tom              --out outputs/wf_alpha_tom                 # ~8s
python3 studies/wf_alpha_sleeves.py --family lowvol --panel allmarket --universe top500 --out outputs/wf_alpha_lowvol_am500
python3 studies/wf_alpha_sleeves.py --family lowvol --panel allmarket --universe top750 --out outputs/wf_alpha_lowvol_am750

# diagnostics and pinned controls, each labelled as such in the report
python3 studies/wf_alpha_sleeves.py --family fip --fip-side discrete --out outputs/wf_alpha_fip/diagnostic_discrete
python3 studies/wf_alpha_sleeves.py --family lowvol           --grid "top_n=8;vol_split=median"          --no-full-reference --out outputs/wf_alpha_lowvol_control/fixed_n8_median
python3 studies/wf_alpha_sleeves.py --family lowvol_volscaled --grid "top_n=8;vol_split=median;cap=1"    --no-full-reference --out outputs/wf_alpha_lowvol_volscaled/fixed_uncapped_n8
python3 studies/wf_alpha_sleeves.py --family echo             --grid "mode=echo;top_n=8;vol_split=median" --no-full-reference --out outputs/wf_alpha_echo/fixed_pure_echo_n8
```

Every run directory holds `summary.json`, `equity_curve.csv`, `folds.csv`,
`config.json` and `full_period_reference_curve.csv` on the standard contract.

## Honesty notes

- **Ten folds is ten observations.** Only three of the seven paired comparisons
  clear |t| = 2, and none of them clears it in the strategy's favour. Treat the
  ordering of rows 1-6 as provisional; treat the direction — all negative — as
  the finding.
- **`residual_mom` is a single-factor residual, not the paper's three-factor
  one.** No Indian SMB/HML series exists in this repo. The sleeve tests the idea,
  not the specification.
- **`tom`'s number is generous by 1.7 to 3.4 points of CAGR**, by construction
  and by disclosure, and it still finishes last but one.
- **The all-market rows cover a different window (2018-2026) and a different
  panel** than the Nifty-500 rows and are compared only against the matched-window
  PIT curve, never against the 28.89% headline.
- **The pinned 30.83% is not blind.** The cell was chosen knowing the folds
  converged on it. It is reported as a ceiling, not as a strategy.
- **`np.linalg.lstsq`'s BLAS path raises spurious divide/overflow status flags**
  inside the residual regression. Checked against an explicit
  `coef[0] + x * coef[1]` on every rebalance date the flag fires: the two agree
  to 2.2e-16 with no non-finite fitted values, so the flag is noise. It is
  suppressed with that note in the code rather than silently.
