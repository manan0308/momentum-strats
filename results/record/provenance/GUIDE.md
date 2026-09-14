# Plain-English Guide — What's In This Repo

Three kinds of things live here. Don't mix them up:

| Kind | Question it answers | Example |
|---|---|---|
| **SCANNER** | "Which stocks look interesting *today*?" | "bull flag forming on TATAPOWER" |
| **STRATEGY** | "What portfolio do I hold, and when do I trade?" | "hold top 15 momentum names, rebalance weekly" |
| **EXIT RULE / OVERLAY** | "When do I get out / when do I stand aside?" | "sell on weekly close below 20-week average" |

A scanner finds candidates. A strategy manages money. Styles (breakout, pullback,
trend…) are just browsing categories in `results/record/provenance/BY_MOMENTUM_STYLE.md`.

**How many things are there?** 184 unique entries: 74 scanners, 42 strategies, 68
exit rules, overlays and execution plumbing. Every one is listed exactly once in
`results/record/provenance/TAXONOMY.md`, with its bias posture and its best honest result. If you have seen
the number 230 in older notes, that was the same material counted once per file that
mentioned it.

Two families were **deleted**, not archived: everything futures/F&O (the data was
unusable and the strategy never got past paper) and the fundamental/earnings-feed
scanners (they ran against header-only stub files and had never produced a single
real signal). Inventory, and where each still exists on this machine:
`results/record/provenance/DELETIONS.md`.

---

## The strategies, in plain English

Old jargon names appear in (parentheses) — file names keep them, so you'll see both.

### Ready to run on the unified engine — `cd backtest && python3 run_backtest.py --signals <id>`

All four ran 2020-06 → 2026-07, net of real Groww delivery costs. **The "Full-period
result" column below is in-sample** — those parameters were picked knowing how the window
ended, so read the "Honest?" column first.

**All four have since been walk-forward tested**, over ten 12-month blind folds on the PIT
universe, 2017-2026. Those numbers are lower and they are the ones to quote: Momentum
Top-15 **21.10%**, Keep-Winners Rotation **18.48%**, Fresh Breakout **−10.69%**, Bull-Score
**4.61%**. The gap between each pair is what hindsight was worth. Full table:
[`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../MASTER_TABLE_ALL_STRATEGIES.md).

| Plain name | id | What it actually does | Full-period result | Honest? |
|---|---|---|---|---|
| **Momentum Top-15** (mom126_top15) | `mom126_top15` | Buy the 15 strongest stocks by 6-month return, equal weight, rebalance monthly | 24.8% CAGR, Sharpe 0.98, -42% worst fall | PIT universe ✓. Full-period only — treat as in-sample |
| **Keep-Winners Rotation 7/3** (Conviction Rotation, rotate3_score) | `rotate3_conviction` | Score stocks on trend + calmness (not overextended); each month keep up to 7 current holdings still in the top 25, replace the rest with the 3 best fresh names. Low churn. | 22.3% CAGR, Sharpe 1.09, -30% worst fall | PIT universe ✓. Full-period only. ⚠️ The 45.8% CAGR quoted in `strategies/momentum_live/README.md` **cannot be re-derived from anything in this repo** and runs a top-700 proxy universe. That same stack's own PIT numbers are 28.4% observed-calendar, 23.3% monthly, and **−4.1% for 2024-26** — our independent 22.3% corroborates that lineage. An earlier version of that pipeline had a confirmed lookahead bug, since fixed. **Use 22.3%, never 45.8%** |
| **Bull-Score 9-Point System** (Hitpicks V6) | `hitpicks_v6` | Score every stock 0-9 on trend/momentum/structure/RSI; buy only 7+, only in the 10 strongest sectors; keep 20-55% cash depending on how healthy the NIFTY is; weekly stop-loss checks | 27.2% CAGR, Sharpe 1.53, -24.6% worst fall (only 63% invested on average) | ⚠️ **Ran on the current watchlist, NOT the PIT universe** — survivorship-biased, do not quote. Its own stack, on PIT with friction, gets **16.8% CAGR** (Sharpe 0.92 at the production 8-position book, 1.02 at 15 positions) — `strategies/hitpicks/results/EXPERIMENT_SUMMARIES.md`. That is the number to use. A 32.9% figure also circulates: that is the hand-curated universe and is a hindsight diagnostic, not deployable. It was the first strategy here to be genuinely walk-forward tested on its own stack, and that test is itself a warning — config ranks across the three windows correlate 0.18 / −0.25 / 0.52. Under the repo's shared blind protocol it returns **4.61%** |
| **Fresh Breakout** (donchian20_above200) | `donchian20_above200` | Buy 20-day-high breakouts above the 200-day average (demo/reference) | **-3.2% CAGR** net (+4.9% gross — costs ate all of it over 1,300 trades) | PIT universe ✓. Kept as an honest baseline, not a recommendation |

### Run via their own project folders (results plug into the combiner)

| Plain name | Old name | Where | What it does, and what the evidence actually is |
|---|---|---|---|
| **Risk-Adjusted Momentum Top-15, weekly** | FABLE-15 | `strategies/fable15/` | 15 names by risk-adjusted 3m+6m momentum + volume + sector rotation bonus; weekly; crash filter. Clean in-sample/out-of-sample split: **68.3% in-sample, 12.1% out-of-sample, 42.7% full period.** The equal-weight benchmark did 14.9% over that same out-of-sample window, so **out-of-sample it lost to just holding everything.** Read all three numbers. |
| **Hedged Momentum Stack** | EQ-STACK | `strategies/fable15/` | 70% of the above + 30% breakout sleeve, plus gold/gilt diversifiers and a tactical index short in bad markets. 35.0% full period, 12.9% out-of-sample (same 14.9% benchmark). The hedges bought a shallower fall, not more return |
| **Breadth-Gated Breakout Book** | SWING-X | `strategies/fable15/` | Concentrated breakout book that stops taking new trades when market breadth dies. 32.5% CAGR / 1.29 Sharpe — full period only, no out-of-sample curve was exported |
| **Trend Following, 12-month** | TSMOM | `strategies/columbia/` | Long what went up over the last year, sized down when volatile. The classic academic momentum. 19.3% CAGR fully invested, PIT 2014-26 |
| **Trend Following, MACD-style** | MACD (Baz) | `strategies/columbia/` | Same idea, using smoothed moving-average crossovers at three speeds. 21.2% CAGR |
| **Relative-Strength Rotation Top-50** | CSMOM 12-1 | `strategies/columbia/` | Rank all stocks by 12-month return (skip last month), hold the top 50. This is the columbia live book. 23.6% CAGR / 1.09 Sharpe, and it survives the adversarial audit at face value |
| **Calm-Momentum Top-100** | mom_lowvol | `strategies/columbia/` | Momentum names filtered to the low-volatility half — the best base sleeve in the repo. 26.6% CAGR / 1.43 |
| **Calm-Momentum Top-20** | controlled_momentum, controlled fresh_top20 | `strategies/columbia/` | Momentum names filtered to NOT-overextended ones (this is the score behind Keep-Winners Rotation). 30.1% CAGR / 1.51, and it was the top selection-frozen pick in four consecutive fiscal-year holdouts |
| **AI Momentum (LSTM)** | DMN / Deep Momentum Network | `strategies/columbia/` | A neural net trained to size momentum bets directly for best Sharpe. Genuinely walk-forward tested, and the honest answer is that it does not pay: the famous gross Sharpe 1.83 is an artefact of assuming zero interest on cash, and it is net-negative after costs. No allocation |
| **AI Momentum (Transformer)** | TFT / Momentum Transformer | `strategies/columbia/` | Attention-based variant. Works, barely beats the simpler model, and correlates ~0.8 with every plain momentum book — so blending it dilutes rather than diversifies. No allocation |
| **7 Podcast Swing Methods** | sandeep_swing_strats | `strategies/swing_methods/` | Kaufman %-swing, Gann 3-day, Taylor pullback, flag, Donchian, multi-timeframe trend, MTF+RS. On the honest point-in-time universe **all seven lose to equal-weight buy-and-hold (19.0%)**. One tuned variant of method 7 beats it in-sample and out-of-sample (~21% both windows) — but it is 4 survivors out of 648 configurations, which is about what luck produces |
| **Rotation Family (5 specs)** | momentum-live | `strategies/momentum_live/` | Anti-chase, core-satellite, breadth-adaptive, winner-trail, weighting overlays. **Specifications only — never backtested in this repo** (the upstream project gitignores its results). The promoted one is ported and runnable: `rotate3_conviction` above. Its fresh-strength and consensus variants are the same builders as the Columbia sleeves and are catalogued there |

### Blending any of them together

```bash
cd backtest/combine
python3 combine.py --component "ROTATION:../outputs/rotate3_conviction_full:0.5" \
                   --component "BULLSCORE:../outputs/hitpicks_v6_full:0.3" \
                   --component "GOLD:../../data/overlays/GOLDBEES.csv:0.2" \
                   --rebalance monthly --out ../outputs/my_blend
```
Or the web app (`cd webapp && python3 serve.py`) — dropdowns and sliders, no CLI.

### Testing whether parameters are curve-fit

```bash
cd backtest && python3 walkforward.py --help
```
Walk-forward harness: tunes parameters on a training window, locks them, trades the
next window out-of-sample, rolls forward, stitches the honest OOS curve. If the
walk-forward curve is much worse than the full-period backtest, the parameters were
curve-fit.

**This has now been done, for almost everything.** `walkforward.py` itself is still wired
only to the plain momentum-rank family, but every strategy family has its own driver
following the identical protocol — see [`backtest/README.md`](../../../backtest/README.md) §6.1 for
the 24 of them. **34 of the 41 catalog strategies carry a blind number; the remaining 7 are
5 justified skips and 2 decompositions, each with its reason recorded. Nothing is open.**

The verdict from doing it is in [`results/record/STORY.md`](../STORY.md), and it is not gentle: most published
headlines in this repo fell, several by twenty points or more, and the single largest source
of lost return turned out to be the selector rather than the strategies — grids here contain
cells worth 24% that blind selection retrieves at 6%.

Two stacks did do it properly, on their own, before the shared program existed: Columbia's
`run_holdout.py` freezes
config selection at each fiscal-year boundary across nine cutoffs and scores the year
that follows, and Hitpicks scores three independent windows (2020-21, 2022-23,
2024-26). Hitpicks' result is a useful warning — the ranking of its own
configurations barely survives between windows (0.18 / -0.25 / 0.52).

Columbia is the most rigorously evidenced work here, and the honest read of it is
sobering: after the audit's selection haircut, its equal-weight books forward-project
to roughly **20-23% CAGR at Sharpe 1.0-1.1**, below every headline in the table above.

---

## The scanners, by style (60 implemented, 14 written-but-never-coded)

Browse `results/record/provenance/BY_MOMENTUM_STYLE.md` — one section per style, explaining every entry.
Plain-English cheat sheet of the families:

| Family (folder) | In plain English |
|---|---|
| `breakout_patterns` | Stock punching through a ceiling: flags, channels, 20d/52w highs (Zanger, pole-base, Livermore) |
| `pullback_continuation` | Strong stock resting 2-5 days, then resuming (short reversal, Taylor, daily flag) |
| `volatility_contraction_vcp` | Price coiling tighter and quieter before a move (Minervini family, inside days, dry-up) |
| `stage_analysis_weinstein` | Is the stock in its uptrend phase at all (Stage 2)? |
| `cross_sectional_ranking` | Whole-market strength ranking (this is where the strategies also live) |
| `time_series_trend` | Each stock vs its own history (trend following, AI models) |
| `mean_reversion_reclaim` | Panic dip that snaps back (shakeout, oversold-in-uptrend, tennis ball) |
| `event_earnings` | Result-day reaction read from price alone: supply absorbed, gap held. Only the price-based half survives — see below |
| `regime_overlays_hedges` | Market-health gates: breadth, distribution days, 200-DMA, sector rotation, hedges |
| `exit_policies` | Ways to get out, tested head-to-head on identical trades. The verdict is unusually clear: slower exits earn far more per trade (+7.7% to +44.2%) and win less often, and the tightest, most intuitive trail — trailing the prior week's low — earns essentially nothing over 9,745 trades |
| `accumulation_volume` | Quiet institutional buying footprints (volume dry-up, ants, up/down volume) |
| `confluence_composite_scoring` | Combining several signals into one score (3-6-7, five-star, SEPA) |
| `execution_portfolio_ops` | Sizing, order generation, journaling — plumbing, not signals |

**Deleted, not archived:** the fundamental/earnings-feed scanners (they ran against
header-only stub files and had never produced a real signal) and everything
futures/F&O (data was roll-adjusted but not split-adjusted, and the strategy was
negative out-of-sample). What went, and where each still exists on this machine:
`results/record/provenance/DELETIONS.md`.

**One thing to carry away from all of this.** The single biggest driver of every
number on this page is not which strategy you picked — it is whether the backtest
was allowed to buy stocks that had not yet joined the index. The same 20-day breakout
earns 42.5% on the survivorship-biased universe and 15.0% on the honest one. Any
figure not labelled PIT is inflated, including several that used to be on this page.
