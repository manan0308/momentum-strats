# MASTER TABLE — every strategy this repo has ever cataloged, with a number

> **ARCHIVED SNAPSHOT — NOT A CURRENT LEADERBOARD.** Every ranked figure below is
> the retained legacy-v1 catalog from 2026-08-01. The collector now contains
> finalized strict-v2 runs, but they are deliberately not spliced into this old
> table. Use [`../TOP_STRATEGIES_MATRIX.md`](../TOP_STRATEGIES_MATRIX.md) for the
> current G15 common-window evidence and use this file only to audit research history.

_Generated 2026-08-01. This is the retained **legacy-v1 research snapshot**. Every number below was machine-read from an artefact on
disk by an earlier compatibility mode of [`backtest/collect_all_metrics.py`](../../backtest/collect_all_metrics.py).
The current [`results/all_metrics.json`](../all_metrics.json) deliberately does not
promote these legacy rows. Benchmark rows in this snapshot were not quoted from any report: they were scored
here with the same `engine.performance_metrics` every strategy used, over the same
window. Each row cites the run directory it came from._

It is not a claim that these are corrected engine-v2 results. The later narrow
`_capatch` diagnostics moved `mom_lowvol` from 28.89% to 28.41% and rotation from
18.48% to 19.28%, but did not rebuild the full catalog on stable entity lineage.
Old artifacts are retained for auditability; corrected, entity-aware publications
must use a separately named `*_v2` directory. OMD, added on 2026-08-03, is also
post-snapshot and is indexed separately in `results/README.md`.

The fixed `blend_momlowvol_gold40` row is a **fixed-40 hindsight comparator**, not
a fully nested blind strategy. `wf_champ_blend` chooses the defensive mix inside
each fold (25.68% / 1.63 / -27.0%), while keeping the equity sleeve frozen. A run
that jointly selects the equity parameters and defensive mix inside every fold is
a different, fully nested experiment and was still pending at this snapshot.

This is the single table the repo did not have. [`results/record/provenance/TAXONOMY.md`](provenance/TAXONOMY.md)
catalogs 42 strategy entries but deliberately mixes bias postures;
[`WALKFORWARD_LEADERBOARD.md`](WALKFORWARD_LEADERBOARD.md) has the blind numbers
but only for the families that were run. **Here every catalog row gets a CAGR
line — including the zeros, the negatives, the skips and the archived one — with
its posture stated so the number cannot be quoted past its evidence.**

## How to read this — the posture labels do the work

| Label | What it means |
|---|---|
| **BLIND** | Ten 12-month walk-forward folds, parameters locked by train Sharpe before each window opens. The strongest evidence in this legacy-v1 snapshot, but not an engine-v2 label. |
| **BLIND (mixed)** | A blend or stack whose components carry different postures; the row is labelled per component. |
| **PINNED** | A single parameter set imposed on the blind window, chosen after seeing which one won. Hindsight. |
| **IS** | Full-period in-sample. Useful for ranking rules against each other; **not a forecast**. |
| **OOS-split** | One explicit train/test date split, both numbers published. Weaker than blind. |
| **SKIP** | Deliberately not walk-forwarded, with the reason recorded and the documented number carried. |
| **ARCHIVED** | Source lost; number exists only in notes. |

**The bar, stated once.** Over the blind window 2017-01-02 → 2026-07-24, NIFTY500
buy-and-hold returned **13.21% CAGR / 0.86 Sharpe / −38.3% MaxDD** and
NIFTY_MIDCAP150 returned **17.70% / 1.03 / −44.2%**. A strategy that does not
clear those is not adding anything a cheap index fund does not.

---

# 0. VERIFICATION RECORD — what was audited before it was tabled

Three rows were high enough to move the top of this table, so none was admitted
on the strength of its own summary.json. Each was audited against the house
protocol first.

| Row | Protocol audit | Verdict |
|---|---|---|
| `wf_ml_ranker_v2_lowvol` **33.44%** | `ml_ranker_v2/tests.py` → **94 passed, 0 failed**, including *"walk-forward predictions are causal"* for all four learned objectives and *"the screen does not move when later data is removed"*. Folds are purged: `last_train_label_end` precedes every `test_start` (`outputs/folds.csv`). Costs Groww + 5 bps; **survives the 25 bps stress at 31.57% / 1.380**, so it is not a cost artefact. | **VALID but not an edge.** The construction is blind; the *selection of this book as champion* is argmax over 36 screened books scored on the blind window. The mechanical control in the same pool returns 29.90% / 1.388 / −35.8% at lower turnover. Tabled with that stated. |
| `wf_ml_ranker_v2` **27.12%** | Same suite and folds. Gross 28.36% → net 27.12%, cost drag 8.85% of terminal value at 1.6× name turnover — the cheapest book in the study. | **VALID.** But the "ranker" that won is the plain 12-1 momentum **control** plus a holding buffer, and the buffer length was picked on the blind window. Choosing it blind gives **25.35% / 1.073 / −45.5%**, which is the number to quote if only one is quoted. |
| `wf_dmn_stock` **19.97%** | `dmn_stock/tests.py` → **50 passed, 0 failed**, including *"book provenance is strictly backward-looking"* and *"a model trained through the decision date is rejected"*. Harness check rebuilds `mom_lowvol` top-8 at 29.84% against the published 28.89% (0.95 pp, inside tolerance). 3 seeds reported, Sharpe range 0.137. | **VALID, fully blind.** Quotable as a blind number. Its problem is economic, not methodological: it loses to its own equal-weight control (27.55%) in 10 years out of 10. |

**Nothing in this table is marked UNVERIFIED** — every row either passed an audit
above, inherits a protocol already documented in `WALKFORWARD_LEADERBOARD.md`, or
carries an explicit non-blind posture label.

### How disagreements between sources were resolved

Where a report's prose and an on-disk artefact disagree, **this table takes the
artefact and says so.** Every figure in §1, §2 and §4 was machine-read from
`summary.json` or scored from a price CSV; none was transcribed from a report's
own summary. Two consequences worth stating:

- **Where a strategy has more than one legitimate number, both are shown rather
  than one being picked silently.** Swing method 6 has two blind numbers from two
  different drivers (13.84% portfolio-mode, 11.78% event-replay) and both are in
  §1. MACD has two grids (12.65% original, 15.75% extended) and both are named.
  Anti-Chase has two book sizes (16.73% and 15.06%) and both are given. The
  weighting overlays show the blind row *and* all four pinned schemes, because the
  blind row is worse than every one of them and hiding that would flatter the family.
- **Reports were used for narrative and posture, never for numbers.** Where a
  report's headline and its run directory differ, the run directory wins; the
  verification in §0 exists because two of the highest rows in this table would
  otherwise have rested on a report's own self-description.

Independent corroboration that this is working: the benchmark rows scored here
reproduce the published leaderboard values exactly (NIFTY500 13.21% / 0.858 /
−38.3%; MIDCAP150 17.70% / 1.026 / −44.2%; SMALLCAP250 17.48% / 0.926 / −46.3%),
and `wf_leap_fastrev/blend_static_monthly` reproduces `wf_rotate3` to four decimal
places (18.4843%) — two accidental cross-checks that the collector is reading what
it claims to read.

### Compilation hazards checked and cleared

Four known ways this table could have been silently corrupted. All four were
tested, not assumed:

| Hazard | Check | Result |
|---|---|---|
| **Max-drawdown sign split** — `results/app/visualiser/metrics.py` reports MaxDD **positive**, `engine`/`combine` report it **negative** | `collect_all_metrics.py` reads `summary.json` **only** and never touches a CurveMetrics-derived artefact; all 211 collected rows asserted | **0 rows with positive MaxDD.** Sign is uniformly negative. |
| **Sortino vintage split** — convention changed to Bawa-Lindenberg on the evening of 2026-07-26; older files read ~15-20% low | — | **Not applicable: this table has no Sortino column.** Sortino is deliberately not reported here precisely because the vintages cannot be mixed safely. |
| **`total_cost_pct` basis change** — same night; pre-fix files overstate ~3× | — | **Not applicable: this table has no cost column.** The two cost figures quoted in §0 were read from post-fix files written 2026-07-29 and later. |
| **Code-path smoke tests reading as strategies** — `engine_rundir_gilt` (15.56%), `columbia_pair_smoke` (16.76%) | Collector scans `backtest/outputs/` and the four ML study dirs; it never scans `backtest/combine/outputs/` | **Both absent.** Confirmed by grep: they appear only in exclusion notices, never as rows. |
| **CAGR annualisation split** — the `ml_allocator` family divides by **252 trading days**, everything else by **365.25 calendar days** | Every run carrying an `equity_curve.csv` (124 of them) re-scored with `engine.performance_metrics` and compared to its own summary | **Exactly 3 runs disagreed**, all in the ML-allocator family, by +0.31 to +0.45 pp. All three are re-annualised in §2a with the published figure shown alongside. The collector now does this on read, so it cannot recur silently. |

---

> ## ⚠ TWO-DECADE CAVEAT (added 2026-08-01, after the era study)
>
> Every ranking below is earned on 2017-2026. The era study
> ([`results/reports/ERA_STUDY_1999_2016.md`](../reports/ERA_STUDY_1999_2016.md)) ran the top rows blind on
> 2000-2016 and **the rank order inverts**: 12-1 momentum and `mom_lowvol` show
> little-to-no edge over the index in the older decade (11.9% / 14.2% vs index
> 10.4%, worse-or-equal Sharpe), while **Keep-Winners Rotation is the only rule
> that wins in BOTH decades** (22.5% then, 18.5% now — it earned MORE on unseen
> history). Old-era drawdowns run -70% to -79% for everything; no modern number
> is a sizing guide. Read this table as "what won the last decade", not "what
> wins".

# 1. THE MASTER TABLE — blind rows, sorted by CAGR

All rows on the identical protocol: PIT Nifty-500 with delisted names kept, ≥ ₹1 cr
/ 63-day turnover filter, expanding train from 2014-01-01, ten 12-month blind folds
**2017-01-02 → 2026-07-24**, Groww itemised costs + 5 bps slippage, ₹10 lakh capital.
Benchmarks interleaved in italics.

**Conventions, so the sort means something.** CAGR is annualised on **365.25
calendar days** and MaxDD is **negative**, uniformly, in every block of this
document. Both are enforced on read rather than trusted: `collect_all_metrics.py`
re-scores any run whose summary CAGR disagrees with a 365.25-day recompute of its
own equity curve by more than 0.05 pp (three runs, all in §2a, all flagged there),
and asserts the drawdown sign across all 523 records. Sharpe is unaffected by the
CAGR convention. Sortino and cost columns are deliberately **not** reported
anywhere here — both changed definition on 2026-07-26 and the vintages cannot be
mixed safely across files of different ages.

| # | Strategy | Origin | **CAGR** | **Sharpe** | MaxDD | **Window** | Universe | Posture | Run dir | Verdict |
|---|---|---|---:|---:|---:|---|---|---|---|---|
| 1 | **ML ranker v2, low-vol pool** | ml_ranker_v2 | **33.44%** | **1.45** | -41.4% | 2017-01→2026-07 | PIT N500 | **VERIFIED protocol; champion picked by argmax on the blind window** — see §0 | `wf_ml_ranker_v2_lowvol` | **Do not read this as the best strategy in the repo.** Protocol is clean (94 pins pass, causal screen, survives 25 bps stress at 31.57% / 1.38). But it is the argmax of CAGR over 36 books scored on the blind window, produced by the objective with the **most negative IC in the study** (−0.017), and the *mechanical* control in the same pool (`lowvol_ctl_mom121_n8`, plain 12-1, no model) returns **29.90% / 1.388 / −35.8% at lower turnover**. The learned part is worth ~3.5 pts of CAGR, −0.06 Sharpe and worse drawdown. Read it as low-vol pool + n=8 concentration, not as an edge. |
| 2 | **Calm Momentum (`mom_lowvol`)** | columbia #18 | **28.89%** | **1.44** | **-35.6%** | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_mom_lowvol` | **The best honest equity row in the repo.** 12-1 momentum inside the low-volatility half, top 8. Nothing beats it blind on a Sharpe-and-drawdown basis. |
| 3 | ML ranker v2, full universe | ml_ranker_v2 | 27.12% | 1.12 | -42.1% | 2017-01→2026-07 | PIT N500 | BLIND book, **buffer length picked on the blind window** | `wf_ml_ranker_v2` | The winning "ranker" is the plain 12-1 momentum **control** with a 60-day holding buffer — no learned model at all. Choosing the buffer blind instead gives **25.35% / 1.07 / −45.5%**, which is the fully honest number. Best learned objective: 21.37% / 1.03. |
| 4 | Concentration ladder, mom + Calmar | leap_cagrfirst | 25.73% | 1.06 | -50.8% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_mom_calmar` | Best cagrfirst row. Buys 1.6 points of CAGR over the 12-1 book for 4 points of extra drawdown. |
| 5 | Concentrated momentum, Sharpe-selected | leap_cagrfirst | 25.41% | 1.01 | -49.7% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_momconc_sharpe` | Concentration works on return, not on risk. |
| — | **momlowvol + 40% gold — fixed comparator** | blend | **25.24%** | **1.77** | **-24.6%** | 2017-01→2026-07 | legacy PIT N500 | **FIXED/HINDSIGHT-WEAK** (blind equity NAV, fixed 40% gold chosen outside this run) | `blend_momlowvol_gold40` | **Highest Sharpe and smallest drawdown in this legacy snapshot, but not a nested blind selection.** Not re-costed at daily drift; gold-decade dependent. |
| 6 | Momentum-concentrated + cash guard | leap_cagrfirst | 24.90% | 0.96 | -56.9% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_momconc_cagrguard_cash` | CAGR bought with drawdown. |
| 7 | Momentum-concentrated, Calmar-selected | leap_cagrfirst | 24.86% | 0.93 | -57.6% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_momconc_calmar` | Selecting on Calmar did not deliver Calmar. |
| 8 | Final stack over `mom_lowvol` | classical §5 | 24.21% | 1.35 | -41.8% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_final_stack_lowvol` | Loses 6.6 points to the ungated book. Overlay rejected. |
| 9 | **12-1 momentum, top 20 (pinned book)** | columbia | 24.12% | 1.08 | -47.1% | 2017-01→2026-07 | PIT N500 | BLIND (pure prior, nothing selected) | `wf_leap_cagrfirst_mom121_fixed` | The reference book most overlays in this repo sit on. A pure prior with no fitting at all. |
| 10 | Momentum skip-month, Sharpe | leap_cagrfirst | 24.08% | 0.97 | -50.8% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_momskip_sharpe` | — |
| — | momconc-Calmar + 40% gold | blend | 23.64% | 1.26 | -32.2% | 2017-01→2026-07 | legacy PIT N500 | **FIXED/HINDSIGHT-WEAK** (blind equity NAV, fixed mix) | `wf_leap_cagrfirst_blend_momconc_calmar_gold40` | Gold rescues the drawdown in this fixed-mix comparator. |
| 11 | **Vol-scaled CSMOM** | columbia #19 | 23.20% | 1.12 | -41.7% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_csmom_volscaled` | Beats plain CSMOM on both axes. A genuine, under-quoted row. |
| 12 | Momentum + CAGR guard | leap_cagrfirst | 22.95% | 0.96 | -51.1% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_mom_cagrguard` | — |
| — | 12-1 top-20 + 40% gold | blend | 22.54% | 1.43 | -26.9% | 2017-01→2026-07 | legacy PIT N500 | **FIXED/HINDSIGHT-WEAK** (blind equity NAV, fixed mix) | `wf_leap_cagrfirst_blend_mom121_gold40` | Fixed-mix comparator, not a nested selection. |
| 13 | **Changepoint-lite sleeve** | columbia #22 | 21.69% | 1.02 | -46.6% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_cpd_lite` | Clears the index on both axes. |
| 14 | ML stock ranker v1 | ml_ranker | 21.37% | 1.03 | -45.6% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_ml_ranker` | Learned ranking beat the index and lost to plain momentum. |
| 15 | DMA ladder over `mom_lowvol` | classical §5 | 21.19% | 1.21 | -41.8% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_dma_ladder_lowvol` | Costs 9.6 points against doing nothing. Overlay rejected. |
| 16 | **Momentum Top-15** | engine builtin #1 | 21.10% | 0.92 | -51.6% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_momentum_pit` | The plainest rule in the repo, and it clears the index. |
| 17 | Rotation-concentrated + cash | leap_cagrfirst | 20.99% | 1.03 | -36.7% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_rotconc_cagrguard_cash` | Best drawdown in the cagrfirst family. |
| 18 | **Keep-Winners Rotation 7/3, book 15** | mlive control | 20.36% | 1.08 | -40.0% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_mlive_plain_control_b15` | **The reference every momentum-live embellishment failed to beat.** No search at all. |
| 19 | Rotation-concentrated | leap_cagrfirst | 20.32% | 1.00 | -36.7% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_leap_cagrfirst_rotconc_sharpe` | — |
| — | *Weighting overlay: score_tilt (pinned)* | mlive spec | 20.30% | 1.08 | -40.1% | 2017-01→2026-07 | PIT N500 | PINNED | `wf_weighting_score_tilt` | Statistically indistinguishable from equal weight. |
| — | rotconc book-8 + 40% gold | blend | 20.02% | 1.37 | -24.7% | 2017-01→2026-07 | legacy PIT N500 | **FIXED/HINDSIGHT-WEAK** (blind equity NAV, fixed mix) | `wf_leap_cagrfirst_blend_rotconc_book8_gold40` | Fixed-mix comparator, not a nested selection. |
| 20 | **DMN as a stock-level position sizer** | dmn_stock | 19.97% | 1.18 | -36.0% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_dmn_stock` | LSTM Sharpe-loss net. **Loses to its own equal-weight control (27.55%);** learned sizing adds nothing (sizing IC 0.034). The first fair walk-forward the DMN idea has had here. |
| — | *Weighting overlay: rank_tilt (pinned)* | mlive spec | 19.88% | 1.05 | -39.8% | 2017-01→2026-07 | PIT N500 | PINNED | `wf_weighting_rank_tilt` | Loses to equal weight. |
| 21 | **Breadth-Adaptive Rotation** | mlive spec | 19.57% | 0.99 | -39.0% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected 10/10** | `wf_mlive_breadth` | Bit-identical to never switching: train Sharpe chose the off switch in all ten folds. |
| — | *Weighting overlay: score_inv_vol (pinned)* | mlive spec | 19.35% | 1.05 | -41.4% | 2017-01→2026-07 | PIT N500 | PINNED | `wf_weighting_score_inv_vol` | Loses to equal weight. |
| — | *Weighting overlay: inv_vol (pinned)* | mlive spec | 19.28% | 1.05 | -41.3% | 2017-01→2026-07 | PIT N500 | PINNED | `wf_weighting_inv_vol` | Loses to equal weight. |
| 22 | **Weighting Overlays** ★NEW | mlive spec | **19.19%** | **1.04** | -41.3% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected** | `wf_weighting_overlays` | **The last open catalog row, now closed.** Blind selection chose an overlay in 10/10 folds and landed below *every* pinned scheme and 1.2 points below equal weight. |
| 23 | **Relative-Strength Rotation Top-50 (CSMOM 12-1)** | columbia #17 | 19.18% | 0.97 | -44.7% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_relative_strength` | Clears the index; loses to `mom_lowvol` by ten points. |
| 24 | **FABLE-15 Risk-Adjusted Momentum** | fable15 #5 | 19.05% | 0.93 | -38.4% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_ram15` | Our blind analogue of FABLE-15. Not the same book as fable's own 42.7% full-period figure. |
| 25 | **Core-Satellite Anti-Chase** | mlive spec | 18.83% | 0.99 | -46.9% | 2017-01→2026-07 | PIT N500 | **BLIND — no edge** | `wf_mlive_core_satellite` | −0.5 pp/fold (t = −0.19). The spec's own config was chosen in zero folds. |
| 26 | **Keep-Winners Rotation 7/3** | engine builtin #2 | 18.48% | 0.97 | -37.6% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_rotate3` | **Use this, never the 45.78% that circulates upstream.** |
| 27 | **Winner Trail** | mlive spec | 17.91% | 0.92 | -34.8% | 2017-01→2026-07 | PIT N500 | **BLIND — overfit confirmed** | `wf_mlive_winner_trail` | Chosen 10/10 by train Sharpe and lost anyway. 27.9% hindsight vs 17.9% blind. |
| — | *NIFTY_MIDCAP150 buy & hold* | benchmark | *17.70%* | *1.03* | *-44.2%* | 2017-01→2026-07 | PIT N500 | mechanical | `data/indices/NIFTY_MIDCAP150.csv` | **The bar most rows here do not clear.** |
| 28 | Gold overlay, extended grid | blend | 17.43% | 1.25 | -25.5% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_gold_overlay_ext` | Interior optimum found; caveat closed. |
| 29 | **Regime stack (breadth crash hedge)** | overlay #39 | 17.03% | 0.93 | -39.8% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected** | `wf_regime_stack` | Fired in six years, helped in one. Worse on all three axes than unhedged. |
| 30 | Gold overlay | blend | 16.96% | 1.22 | -25.5% | 2017-01→2026-07 | PIT N500 | BLIND | `wf_gold_overlay` | — |
| 31 | **Fresh Anti-Chase Top 10** | mlive spec | 16.73% | 0.97 | -53.3% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected** | `wf_mlive_anti_chase` | Worst of the family; −5.6 pp/fold. (15.06% / 0.84 at book 10, `_b10`.) |
| 32 | **Hedged Momentum Stack (EQ-STACK)** | fable15 #6 | 16.66% | 1.02 | -29.9% | 2017-01→2026-07 | PIT N500 | **BLIND (mixed)** | `wf_eqstack` | The gold+gilt diversifier earns its place; **the 30% VCP sleeve costs 5.6 points for no Sharpe.** Control without VCP: 22.34% / 1.03. |
| 33 | **DMA ladder** | overlay #36 | 16.61% | 0.95 | -36.7% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected** | `wf_dma_ladder` | Costs 7.5 points and 0.13 Sharpe. Contains a good cell (`both, MA100`, 22.43% / 1.26) blind selection never found. |
| 34 | **Calm-Momentum Top-20 / Fresh-Strength** | columbia #23 | 16.47% | 0.95 | -38.3% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_calm_fresh_rerun3` | Was rank-1 in four consecutive FY holdouts; blind it merely matches the index. **The one PIT row the round-3 rerun moved** (16.4455 → 16.4676 CAGR, 0.9507 → 0.9518 Sharpe; drawdown unchanged) — see [`RERUN_DELTAS.md`](RERUN_DELTAS.md). |
| 35 | **Trend-quality sleeve** | columbia #21 | 16.42% | 0.92 | -37.0% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_trend_quality` | — |
| 36 | **Trend Following, MACD-style** (wide clip) | columbia #14 | 15.75% | 0.94 | -37.7% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_classical_macd_ext` | Clears the index only once the book shrinks to ~52 names. **The clip is a book-width knob wearing a signal's clothes.** (Original grid: 12.65% / 0.81.) |
| 37 | **Donchian breakout, 20-day** (swing method 5) ★NEW | swing_methods #34 | **15.05%** | **0.74** | -54.6% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_breakout_leaderboard` | The only one of the seven swing methods to clear NIFTY500 — by under 2 points, with 16 points more drawdown. Native 0.2%/side column: 15.09%. |
| — | *NIFTY500 buy & hold* | benchmark | *13.21%* | *0.86* | *-38.3%* | 2017-01→2026-07 | PIT N500 | mechanical | `data/indices/NIFTY500.csv` | **The bar.** |
| 38 | **Final stack (sector + regime)** | overlay #39 | 14.01% | 0.80 | -57.3% | 2017-01→2026-07 | PIT N500 | **BLIND — rejected** | `wf_final_stack` | Worst overlay row: costs ten points of CAGR *and* adds ten of drawdown. |
| 39 | **Multi-timeframe trend** (swing method 6) | swing_methods #35 | 13.84% | 0.69 | -56.5% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_mtf_trend` | Portfolio-mode driver. Event-replay driver gives 11.78% (`wf_swingm_mtf_leaderboard`) — two constructions, same verdict. |
| 40 | **Trend Following, 12-month (TSMOM)** | columbia #13 | 11.20% | 0.74 | -45.9% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_classical_tsmom` | **Loses to the index it dilutes.** Holds a median 243 names — a momentum-tilted index fund. |
| 41 | **Intermediate blend** | columbia #15 | 11.20% | 0.74 | -45.8% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_classical_intermediate` | All ten folds chose w=0, which *is* TSMOM. Garg's knob is one that is always turned off. |
| 42 | **52-week-high sleeve** | columbia #20 | 10.77% | 0.68 | -47.7% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_high52w` | Below the index. Do not headline this one. |
| 43 | **Taylor pullback** (swing method 3) ★NEW | swing_methods #32 | 8.55% | 0.52 | -46.9% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_taylor_leaderboard` | **495 trades/yr, 62.9% win rate, +0.23% net per trade** — a real short-horizon edge the 10-slot book cannot express. The external 77.4% claim does not reproduce. |
| 44 | **Swing sleeve — Stage 2** | fable15 #11 | 6.47% | 0.70 | -22.7% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_stage2` | Smallest drawdown of the fable sleeves, and still far below the index. |
| 45 | **MTF + RS + sector** (swing method 7) ★NEW | swing_methods #36 | 6.22% | 0.41 | -43.9% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_mtfrs_leaderboard` | **The largest honesty gap in the repo: 24.35% pinned vs 6.22% blind.** The tuned cell the original study flagged as probable luck is real — and unfindable. |
| 46 | **Bull-Score 9-Point / Hitpicks V6** | engine builtin #3 | 4.61% | 0.36 | -39.9% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_hitpicks` | **Never quote the 32.9% or the 27.2% engine-port figure** — both are non-PIT. Own-stack deploy-honest figure is 16.8%. |
| 47 | **Gann 3-day swing** (swing method 2) ★NEW | swing_methods #31 | 4.51% | 0.32 | -43.5% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_gann_leaderboard` | Published default confirmed by 9/10 folds, and it still returns 4.5%. |
| 48 | **Kaufman %-swing** (swing method 1) ★NEW | swing_methods #30 | 4.10% | 0.30 | **-61.8%** | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_kaufman_leaderboard` | Chose the grid edge (`pct=0.08`) in 10/10 folds — the gradient pointed off the grid the whole way. |
| 49 | **Breadth-Gated Breakout Book (SWING-X)** | fable15 #7 | 3.47% | 0.27 | -46.0% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_swingx` | Published 32.5% full-period is in-sample on a different panel. |
| 50 | **Swing sleeve — VCP** | fable15 #9 | 0.45% | 0.10 | -23.3% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_vcp` | Compounds at nothing. This is the sleeve EQ-STACK allocates 30% to. |
| 51 | **Flag / pennant proxy** (swing method 4) ★NEW | swing_methods #33 | **0.42%** | **0.10** | -43.3% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swingm_flag_leaderboard` | The selector could not tell a 0.15 pole from a 0.20 one. No edge to find. |
| 52 | **Swing sleeve — breakout** | fable15 #8 | **−1.57%** | 0.04 | -54.1% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_breakout` | The only fable sleeve positive on fable's own OOS split (16.4%) — and negative here over nine years. |
| 53 | **Swing sleeve — episodic** | fable15 #12 | **−3.10%** | **−0.36** | -38.5% | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_episodic` | Negative in every window it has ever been run in. |
| 54 | **Swing sleeve — pullback** | fable15 #10 | **−8.76%** | **−0.29** | **-70.5%** | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_pullback` | Fable's biggest IS→OOS collapse (44.7% → −9.5%), confirmed and deepened. |
| 55 | **Fresh Breakout / Donchian-20 above 200** | engine builtin #4 | **−10.69%** | **−0.42** | **−75.7%** | 2017-01→2026-07 | PIT N500 | **BLIND** | `wf_swing_donchian_pit_reference` | Gross positive, eaten entirely by cost on ~1,300 trades. Kept as an honest baseline, not a recommendation. |

★NEW = run for the first time in this session; these are the seven rows the
coverage ledger had listed as open.

---

# 2. ROWS THAT ARE NOT ON THE BLIND WINDOW

These are real numbers on different windows or universes. **They do not belong in
the sort above** and mixing them in is how a research diagnostic becomes a track
record.

## 2a. ML sleeve-allocation studies — blind, but from 2020-01

The allocators consume other strategies' walk-forward OOS curves, so they can only
start once enough of those exist.

**Benchmarks re-scored over this block's own window** (they are *not* the §1
numbers — this window excludes 2017-2019 and starts just before COVID):

| Benchmark | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|
| *NIFTY500* | *13.95%* | *0.84* | *-38.3%* |
| *NIFTY_MIDCAP150* | *21.74%* | *1.15* | *-38.7%* |
| *NIFTY500_MOM50_TRI* | *21.90%* | *1.01* | *-36.8%* |
| *GOLDBEES* | *19.79%* | *1.11* | *-24.4%* |

⚠️ **These three rows were re-annualised.** Their own `summary.json` files divide
by **252 trading days**; every other row in this document divides by **365.25
calendar days** (`engine.performance_metrics`). The published figures are shown in
parentheses. A CAGR-sorted table cannot carry two definitions of its own axis, so
`collect_all_metrics.py` now re-scores any run whose summary disagrees with a
365.25-day recompute of its own equity curve by more than 0.05 pp. **A sweep of
all 124 runs carrying an equity curve found exactly these three**; Sharpe and
MaxDD are unaffected by the convention. The ordering within this block does not
change.

| Strategy | **CAGR** (365.25d) | *(as published, 252d)* | Sharpe | MaxDD | Window | Posture | Run dir | Verdict |
|---|---:|---:|---:|---:|---|---|---|---|
| **ML mix timer** | **23.39%** | *(23.84%)* | **1.48** | -24.6% | 2020-01 → 2026-07 | BLIND (on blind sleeves) | `wf_ml_mix_timer` | Best of the three allocators, and the only one that clears midcap (21.74%) on its own window. |
| ML allocator, no gold | 20.71% | *(21.09%)* | 1.16 | -33.5% | 2020-01 → 2026-07 | BLIND (on blind sleeves) | `wf_ml_allocator_nogold` | Removing gold costs 0.2 Sharpe and 13 points of drawdown. Below midcap on this window. |
| ML allocator (9 sleeves incl. gold/gilt) | 17.20% | *(17.51%)* | 1.36 | **-20.3%** | 2020-01 → 2026-07 | BLIND (on blind sleeves) | `wf_ml_allocator` | **Smallest drawdown anywhere in the repo**, at the cost of six points of CAGR — and it *loses to NIFTY_MIDCAP150 on CAGR over its own window.* |

## 2b. Universe-band studies — blind, but from 2018-01 on the all-market panel

A different universe (top-N by market cap from the all-market panel, not PIT
Nifty-500) and a different start date, because that panel begins later. **Three
separate reports forbid mixing these with the §1 rows**, and this table keeps them
segregated for that reason: a 22.73% here is not comparable to a 22% in §1,
because it is a different universe measured over a shorter and more favourable
window.

> **🔄 RESTATED 2026-08-02 on the round-3 panel.** Every row in this block was
> re-run after the round-2/round-3 corporate-action repair and **every one of them
> moved** — this block reads the all-market parquet, which is exactly the file the
> repair rewrote. The `was` column carries the round-1 number each row replaces.
> Machine-generated deltas: [`RERUN_DELTAS.md`](RERUN_DELTAS.md) (170/170 jobs,
> read from `summary.json` on disk, nothing transcribed).
>
> **§1 is all but untouched.** Every PIT Nifty-500 row in this document re-ran
> **bit-identical except `wf_calm_fresh`, which moved +0.02pp** (16.4455 → 16.4676
> CAGR, 0.9507 → 0.9518 Sharpe) — `wf_mom_lowvol` 28.89% / 1.438, `wf_rotate3`
> 18.48% / 0.971, `blend_momlowvol_gold40` 25.24% / 1.769, all unchanged to four
> decimals. The PIT package is a frozen validated snapshot and the all-market
> repair does not reach it. Where a strategy appears in both blocks, only the
> all-market row moved.

**Benchmarks re-scored over this block's own window:**

| Benchmark | CAGR | Sharpe | MaxDD | Note |
|---|---:|---:|---:|---|
| *NIFTY500* | *10.92%* | *0.71* | *-38.3%* | the bar for this block — **2.3 points lower** than in §1 |
| *NIFTY_MIDCAP150* | *14.16%* | *0.83* | *-44.2%* | |
| *NIFTY_SMALLCAP250* | *17.48%* | *0.93* | *-46.3%* | ⚠ **series starts 2019-01-14** — misses the 2018 crash, flattered |
| *NIFTY500_MOM50_TRI* | *15.44%* | *0.80* | *-38.1%* | |

Sorted by the round-3 CAGR. `was` is the round-1 figure this row replaces.

| Strategy | CAGR | Sharpe | MaxDD | *was (CAGR / Sharpe)* | Run dir |
|---|---:|---:|---:|---:|---|
| Momentum, top 750 | 22.73% | 0.92 | -51.7% | *22.12% / 0.90* | `wf_momentum_top750` |
| **Rotation 7/3, top 500** | **21.98%** | **1.03** | -38.9% | *17.34% / 0.84* | `wf_rotate3_top500` |
| **Rotation 7/3, top 1000** | **21.81%** | **0.98** | -38.7% | *20.40% / 0.93* | `wf_rotate3_top1000` |
| **Rotation 7/3, top 750** | **21.44%** | **0.98** | -39.4% | *16.14% / 0.80* | `wf_rotate3_top750` |
| Rotation 7/3, band 501-750 | 20.36% | 0.95 | -56.0% | *18.92% / 0.91* | `wf_rotate3_band_501_750` |
| Momentum, top 500 | 18.75% | 0.79 | -53.7% | *16.05% / 0.70* | `wf_momentum_top500` |
| CSMOM, top 500 | 16.62% | 0.78 | -58.0% | *13.62% / 0.66* | `wf_csmom_top500` |
| Calm-fresh, top 500 | 16.36% | 0.85 | -39.3% | *15.77% / 0.81* | `wf_calm_fresh_top500` |
| RAM-15, top 500 | 15.72% | 0.74 | -47.9% | *17.03% / 0.78* | `wf_ram15_top500` |
| Calm-fresh, top 750 | 15.05% | 0.79 | -47.8% | *13.32% / 0.72* | `wf_calm_fresh_top750` |
| RAM-15, band 751-1000 | 12.34% | 0.70 | -38.9% | *12.03% / 0.68* | `wf_ram15_band_751_1000` |
| RAM-15, top 1000 | 12.32% | 0.63 | -47.6% | *10.07% / 0.54* | `wf_ram15_top1000` |
| Momentum, band 501-750 | 12.24% | 0.60 | -55.0% | *11.70% / 0.58* | `wf_momentum_band_501_750` |
| RAM-15, band 501-750 | 11.91% | 0.61 | -51.9% | *11.38% / 0.59* | `wf_ram15_band_501_750` |
| RAM-15, top 750 | 11.80% | 0.60 | -51.4% | *12.89% / 0.65* | `wf_ram15_top750` |
| CSMOM, top 750 | 10.91% | 0.55 | -57.7% | *13.99% / 0.67* | `wf_csmom_top750` |
| Momentum, top 1000 | 10.83% | 0.53 | -65.4% | *11.41% / 0.55* | `wf_momentum_top1000` |
| MTF trend, top 500 | 10.71% | 0.54 | -54.1% | *9.62% / 0.50* | `wf_mtf_trend_top500` |
| Momentum, band 751-1000 | 10.31% | 0.58 | -50.1% | *9.99% / 0.56* | `wf_momentum_band_751_1000` |
| MTF trend, top 750 | 9.86% | 0.51 | -57.9% | *8.35% / 0.45* | `wf_mtf_trend_top750` |
| Hitpicks V6, top 750 | 8.17% | 0.57 | -44.1% | *7.04% / 0.50* | `wf_hitpicks_top750` |
| Rotation 7/3, band 751-1000 | 7.76% | 0.42 | **-80.6%** | *8.86% / 0.46* | `wf_rotate3_band_751_1000` |
| Hitpicks V6, top 500 | 3.74% | 0.31 | -48.7% | *2.27% / 0.22* | `wf_hitpicks_top500` |
| Fresh Breakout, top 500 | **−6.73%** | −0.19 | -57.2% | *−9.00% / −0.30* | `wf_donchian_top500` |
| Fresh Breakout, top 750 | **−20.07%** | **−0.82** | **-87.0%** | *−21.41% / −0.89* | `wf_donchian_top750` |

**What the restatement changed, and what it did not.**

**Rotation flattened, and that is the headline.** On the round-1 panel rotation
scored 17.34% / 20.40% / 16.14% at top-500 / 750 / 1000 — a jagged line that
invited a story about which width suits it. On clean data it is **21.98% / 21.81%
/ 21.44%, a spread of 0.54 points across a universe that doubles in size**, at a
Sharpe of 0.98-1.03 throughout. The old jaggedness was corporate-action noise, not
a width effect. Rotation now also beats every other family at every width.

**This sharpens the existing law rather than replacing it.** The finding on record
is [`results/reports/all_market_universes_section.md`](../reports/all_market_universes_section.md)'s —
*"widening the universe is a bet on your filter, not on the names you have
added"* — and [`results/reports/FULL_GRID_500_750.md`](../reports/FULL_GRID_500_750.md)'s *"width is safe for
a ranker and dangerous for a queue."* Both survive and read more cleanly now. A
filter that keeps its incumbents is indifferent to how many names it is offered:
rotation is flat across a 2× universe. Filters that re-rank the whole
cross-section every month are not — momentum still collapses from 22.73% at
top-750 to 10.83% at top-1000, CSMOM still loses 5.7 points from top-500 to
top-750, and RAM-15 still decays. And the event-mode queue is still the one place
width is unambiguously dangerous: Fresh Breakout goes −6.73% → −20.07%.

**The deltas run both ways, which is the evidence the repair is real rather than
flattering.** Rotation gained 4.65, 5.30 and 1.41 points; CSMOM top-750 **lost
3.08** and RAM-15 top-500 **lost 1.31**. A repair that only ever improved results
would be the suspicious outcome.

**The old headline is retired.** It read: *"every family degrades as the universe
widens past ~750 names. Liquidity, not signal, is the binding constraint."* On the
repaired panel that is too strong — rotation does not degrade at all, and RAM-15
is higher at top-1000 (12.32%) than at top-750 (11.80%). The defensible version is
the one above: degradation is a property of the filter, not of the universe.

**The bands are unchanged in character.** The deep 751-1000 band standalone is
still the worst place to fish — rotation earns 7.76% there at an **−80.6%**
drawdown, its worst row anywhere in this document.

## 2c. Leverage and vol-targeting — `wf_leap_voltarget` ***

> **\*** **Not re-run on the round-3 panel** — the only job in the manifest that was
> not ([`RERUN_DELTAS.md`](RERUN_DELTAS.md) §"Not yet rerun"). Its driver writes to a
> fixed output directory, so a rerun would overwrite the original rather than sit
> beside it as a `_rerun3` twin, and the idea it tests was rejected. The figures
> below are therefore **round-1 panel numbers** while every other block in this
> document is round-3. They are kept because the verdict does not turn on the
> decimals: vol targeting loses on return *and* drawdown simultaneously, and no
> plausible data revision reverses a result of that shape.

| Configuration | CAGR | Sharpe | MaxDD | Calmar | Posture |
|---|---:|---:|---:|---:|---|
| **Baseline, unlevered (L=1)** | **22.30%** | **1.52** | **-23.7%** | **0.940** | BLIND |
| Vol-targeted, futures financing, monthly | 19.58% | 1.37 | -26.4% | 0.742 | BLIND |
| Vol-targeted, MTF financing, monthly | 18.47% | 1.30 | -26.5% | 0.697 | BLIND |
| Fixed 1.8x, futures, daily | 26.23% | 1.36 | -25.9% | 1.015 | PINNED |
| Fixed 2.2x, futures, monthly | 30.08% | 1.24 | -41.1% | 0.731 | PINNED |
| Delever-only 1.2x, daily | 19.42% | **1.61** | **-17.0%** | 1.141 | PINNED |

**Verdict: vol targeting does not pay for itself.** The briefed configuration turns
22.30% at −23.7% into 19.58% at −26.4% — worse on return *and* drawdown. This is
the row that adjudicates catalog entry #16 (`long_only` vol-scaled baseline).

## 2d. Fast-reversion leap — `wf_leap_fastrev`

| Variant | CAGR | Sharpe | MaxDD | Run dir |
|---|---:|---:|---:|---|
| Static blend, monthly | 18.48% | 0.97 | -37.6% | `wf_leap_fastrev/blend_static_monthly` |
| Changepoint blend, monthly | 16.94% | 0.96 | -36.2% | `wf_leap_fastrev/blend_cpd_monthly` |
| Rotation, keep-10 | 13.57% | 0.75 | -49.2% | `wf_leap_fastrev/rot_keep10` |
| Changepoint blend, keep-10 | 10.76% | 0.64 | -46.0% | `wf_leap_fastrev/blend_cpd_keep10` |
| Reversal, monthly | 9.11% | 0.57 | -40.5% | `wf_leap_fastrev/rev_monthly` |
| Rotation | 7.51% | 0.47 | -52.4% | `wf_leap_fastrev/rot` |
| Changepoint blend | 5.96% | 0.40 | -48.0% | `wf_leap_fastrev/blend_cpd` |
| Static blend | 5.42% | 0.38 | -48.5% | `wf_leap_fastrev/blend_static` |
| **Reversal alone** | **3.60%** | **0.27** | -43.5% | `wf_leap_fastrev/rev` |

**Verdict: fast reversion adds nothing.** `blend_static_monthly` reproduces
`wf_rotate3` exactly (18.4843% — an implementation check), and every faster variant
is worse. Monthly beats every faster cadence in every pairing.

## 2e. Portfolio-blender rows — IN-SAMPLE ON BOTH LAYERS, never sort these into §1

_Handed over by the owner of `backtest/combine/`, with their posture. These are
the highest CAGRs in this document and **they are not blind results.** The blender
consumes an already-fitted strategy NAV: FABLE-15's curve is itself in-sample
tuned, and the gold weight was chosen by sweeping the same window it is scored on.
Two layers of fitting, stacked._

| Strategy | CAGR | Sharpe | MaxDD | Window | Universe | Posture | Run dir | Verdict |
|---|---:|---:|---:|---|---|---|---|---|
| FABLE15 70 / GOLD 30, monthly, 10 bps | *36.49%* | *1.86* | *-24.43%* | 2020-07 → 2026-07 | blend of FABLE-15 + 1 ETF | **IN-SAMPLE both layers**; weight chosen on the scoring window | `combine/outputs/sweep_fable15_gold` (w030) | **An overlay dial, not an edge.** |
| FABLE15 60 / GOLD 20 / SILVER 20, monthly, 10 bps | *35.52%* | *1.86* | *-21.49%* | 2020-07 → 2026-07 | blend of FABLE-15 + 2 ETFs | **IN-SAMPLE both layers**; silver held in cash until 2022-02-07 | `combine/outputs/fable15_gold_silver` | **A risk-preference demo, not a blind result.** |

**The one honest finding from this slice:** adding gold to FABLE-15 is *monotonic
in CAGR* across 0-50% — it never adds return, it only buys drawdown reduction
(−38.6% → −16.2% at 50%). Sharpe peaks near 45%, Calmar keeps rising to 50%.
That is a dial, and it is measured on a window containing an exceptional metals
run.

**Two run directories under `backtest/combine/outputs/` are deliberately excluded
from this document**, because they read like 15-17% strategies and are not
strategies at all: `engine_rundir_gilt` (15.56% / 1.13 / −18.80%) exists only to
prove the run-directory loader works, and `columbia_pair_smoke` (16.76% / 1.34 /
−23.16%) is a synthetic pair smoke test. Neither is a study; both would be
quotable-looking if listed.

## 2f. The fixed-40 comparator, documented — `blend_momlowvol_gold40`

**25.24% CAGR / 1.769 Sharpe / −24.58% MaxDD**, 2017-01-02 → 2026-07-24
(`backtest/outputs/blend_momlowvol_gold40/`). Highest Sharpe and second-smallest
drawdown of any row in this legacy snapshot. It appears in §1 for comparison,
not because it is a fully nested blind strategy.

**What it is:** 60% `wf_mom_lowvol` (the repo's best blind equity book) + 40%
GOLDBEES, rebalanced monthly at 10 bps, run through `backtest/combine/combine.py`.

**Posture: fixed/hindsight-weak NAV blend of a blind sleeve.** This needs
splitting into three claims, because they carry different weight:

1. **The equity sleeve is genuinely blind.** `wf_mom_lowvol` is ten walk-forward
   folds with parameters locked before each window. Nothing about it was chosen
   with knowledge of the blend.
2. **The gold weight was not chosen inside this strategy's folds.** 40% is carried over from
   `wf_gold_overlay`'s own blind selection, and `wf_gold_overlay_ext` later
   confirmed the grid has a genuine **interior** optimum rather than a grid-edge
   one — which is the check that distinguishes this from the DMA ladder's fitted
   notch. It is still one number carried across studies, not a blind selection
   inside this run.
3. **The blend itself is not re-costed.** A constant 60/40 implies daily drift
   correction that the monthly rebalance does not charge. Every NAV-blend row in
   this document is optimistic by that amount, and they are all optimistic by it
   equally.

**The honest caveat, which is not methodological:** gold returned 17.34% at a
1.10 Sharpe over this specific window. This row is a bet that the last decade's
gold behaviour continues, and no walk-forward can test that — the whole window is
one regime for the diversifying asset. The finding it supports is the weaker,
sturdier one: **a constant weight in an uncorrelated asset improved every equity
book it was applied to, in four independent tests, without predicting anything.**

---

# 3. THE SKIPPED, DECOMPOSED AND ARCHIVED ROWS — with their documented numbers

No catalog row is omitted. These carry the number their own source published, with
the posture that makes it unquotable as a forecast.

## 3a. Justified skips — 5

| # | Strategy | Documented number | Posture | Why not walk-forwarded |
|---|---|---|---|---|
| 16 | **Long-only vol-scaled baseline** (`long_only`) | adjudicated at **22.30% → 19.58%** (see §2c) | BLIND, by proxy | A reference book, not a selection hypothesis. Its one distinguishing feature is vol targeting, and `wf_leap_voltarget` measured that directly. |
| 26 | **AI Momentum (LSTM / DMN)** | **5.6% CAGR / 1.01 Sharpe** net @ 11 bps, ~1% vol | IS / already walk-forwarded upstream | Net-negative after realistic costs. **The famous gross Sharpe 1.83 is an rf=0 artefact — never quote it, and drop the "29% CAGR-equivalent" framing** (columbia AUDIT). The stock-level re-do is row 20 above at 19.97%. |
| 27 | **AI Momentum, cost-aware (DMN v2)** | **0.5% CAGR / 0.52 Sharpe** | walk-forward validated upstream | Honest and near-flat. Retraining cost is in GPU-hours and can only re-select hyperparameters. |
| 28 | **AI Momentum (TFT / Transformer)** | barely beats DMN; **85/15 blend Sharpe *falls* 1.33 → 1.32** | IS | ~0.8 correlated with every plain momentum book, so it cannot diversify one either. |
| 29 | **Cash long-short TSMOM reference** | **3.3% CAGR / 0.91 Sharpe** | IS | Structurally not deployable — Indian cash equity has no practical short leg. A blind number would measure a portfolio nobody can hold. |

## 3b. Covered by decomposition — 2

| # | Strategy | Documented number | Posture | What was tested instead |
|---|---|---|---|---|
| 24 | **Consensus Vote Book** | **29.5% CAGR / 1.44 / −35.0%** | **IS** | Its three lenses are each blind: `wf_calm_fresh` (16.47%), `wf_relative_strength` (19.18%), `wf_mom_lowvol` (28.89%). The ≥2-of-3 vote has never been run; its own spec calls it diagnostic, not production. |
| 25 | **Concentration boost overlay** (`boost`) | best cell **36.5% CAGR / 1.35** | **IS, best-of-ladder** | All four families are blind elsewhere: concentration ladder in `wf_leap_cagrfirst_*`, faster momentum in `wf_leap_fastrev`, sleeve ensembles in the ML allocator reports, and the 200-DMA filter is literally the `fixed_index_ma200` cell (16.11% / 0.92 against the ungated 24.12% / 1.08). The stack of all four at once has never been run. **The AUDIT haircut applies hardest to this row.** |

## 3c. Archived — 1

| # | Strategy | Status |
|---|---|---|
| 37 | **Shaktimaan weekly stage+tag system** | **ARCHIVED — source lost.** Only `.pyc` bytecode and a generated disassembly ever survived, and those were **deleted 2026-08-02** with the rest of `archive/` — git history alone holds them. Not runnable. No number is claimed for it, and none should be. |

## 3d. Published numbers with no blind artefact — carried, and labelled

These circulate. Each is real; none is evidence of forward performance.

| Strategy | Published | Source | Posture | Blind equivalent here |
|---|---:|---|---|---|
| FABLE-15 (locked spec) | 68.3% IS / **12.1% OOS** / 42.7% full | `strategies/fable15/` | OOS-split | `wf_ram15` **19.05%**. Note fable's own OOS **lost to its equal-weight benchmark** (12.1% vs 14.9%). |
| EQ-STACK | 35.0% full / **12.9% OOS** | `fable15/engine/10_stack.py` | OOS-split | `wf_eqstack` **16.66%** |
| SWING-X | 32.5% full | `fable15/engine/09_swingx.py` | IS | `wf_swing_swingx` **3.47%** |
| Hitpicks V6, own stack | **16.8%** CAGR / 0.92 (8-position, PIT + friction) | `strategies/hitpicks/` | walk-forward, 3 windows | `wf_hitpicks` **4.61%** |
| CSMOM 12-1 quarterly EW | 23.6% / 1.09 | columbia MASTER_TABLE | IS | `wf_relative_strength` **19.18%** |
| `mom_lowvol` quarterly EW | 26.6% / 1.43 | columbia MASTER_TABLE | IS | `wf_mom_lowvol` **28.89%** — the one case blind *exceeded* in-sample |
| Fresh top-20 (controlled) | 30.1% / 1.51 | columbia | IS + FY holdouts | `wf_calm_fresh` **16.47%** |
| Swing methods 1-7 | −0.0 / 4.9 / −0.5 / 1.0 / 15.0 / 16.5 / 8.9 | `swing_methods/out/REPORT.md` | IS, full-period PIT | rows 37, 39, 43, 45, 47, 48, 51 above |

### 🚩 RED-FLAG APPENDIX — numbers this repo says to NEVER quote, and what to say instead

Each of these circulates. Each has a replacement that is defensible.

| ❌ Never quote | Where it comes from | Why it is wrong | ✅ Quote instead |
|---|---|---|---|
| **Rotation 7/3 at 45.78%** | `momentum_live/README.md` | Not re-derivable from anything in this repo — its outputs are gitignored upstream. Runs a top-700 proxy universe its own README admits inflates against PIT. An earlier version of that pipeline had a confirmed lookahead bug. | **18.48%** (`wf_rotate3`) |
| **Hitpicks V6 at 32.9%** | hitpicks research notes | Hand-curated universe — a hindsight diagnostic, not a deployable book. | **16.8%** own-stack PIT+friction, or **4.61%** blind (`wf_hitpicks`) |
| **Hitpicks V6 at 27.2% / 1.53** | engine port | Ran on the **full current watchlist**, not PIT — survivorship-biased. | same as above |
| **DMN gross Sharpe 1.83**, and the "29% CAGR-equivalent" framing | columbia DMN | An **rf = 0 artefact**; the book is net-negative after costs. The columbia AUDIT says drop the framing entirely. | **5.6% / 1.01** net @ 11 bps, or the stock-level redo at **19.97%** (`wf_dmn_stock`) |
| **DMA ladder SMA20 at ~1.9–2.1 Sharpe** | `dma_ladder.py` | Best-of-ten-moving-averages fitted to two crashes. The AUDIT calls it the most overfit artefact in the repo. | **16.61% / 0.95** blind (`wf_dma_ladder`) |
| **Taylor pullback at 77.4%** | an external table | Does not reproduce at any realistic cost — ~4-day holds at enormous turnover, and a 0.4% round trip erases it. | **8.55% / 0.52** blind (`wf_swingm_taylor_leaderboard`) |
| **Any swing-method figure on the biased universe** — e.g. Donchian **+42.5%** | `swing_methods/out/REPORT.md` biased columns | The 27.5-point gap against its PIT +15.0% *is* the survivorship bias, measured. | the PIT or blind column — Donchian **15.05%** |
| **FABLE-15 at 42.7% full-period** | `strategies/fable15/` | Full-period in-sample. Its own OOS was **12.1%**, which **lost to its 14.9% equal-weight benchmark**. | **12.1% OOS**, or **19.05%** blind analogue (`wf_ram15`) |
| **EQ-STACK at 35.0%** | `10_stack.py` | Full-period in-sample on a different panel and window. | **16.66%** blind (`wf_eqstack`) |
| **SWING-X at 32.5%** | `09_swingx.py` | Full-period in-sample; no OOS curve was ever exported. | **3.47%** blind (`wf_swing_swingx`) |
| **Consensus Vote Book at 29.5%** and **boost at 36.5%** | columbia | In-sample, and `boost`'s is best-of-ladder. The AUDIT haircut applies hardest here. | no blind number exists — see §3b for the decomposition |
| **The two combine blends, 36.49% / 35.52%** | `backtest/combine/outputs/` | In-sample on **both** layers — fitted NAV, and the gold weight swept on the scored window. | §2e, labelled; the **25.24%** `blend_momlowvol_gold40` row is only a fixed-40 comparator; use `wf_champ_blend` for per-fold defensive-mix selection |
| **`engine_rundir_gilt` 15.56%, `columbia_pair_smoke` 16.76%** | `backtest/combine/outputs/` | **Not strategies at all** — code-path smoke tests. | nothing; they are not results |

---

# 4. BENCHMARKS — scored here, not quoted

Computed by `collect_all_metrics.py` over 2017-01-02 → 2026-07-24 with the same
metric code every strategy used.

| Benchmark | CAGR | Sharpe | MaxDD | First available | Caveat |
|---|---:|---:|---:|---|---|
| **NIFTY500_MOM50_TRI** | **20.16%** | **1.01** | -38.1% | 2010-01-04 | Ends 2026-04-24. The momentum index itself — a real, buyable bar. |
| NIFTY_MIDCAP150 | 17.70% | 1.03 | -44.2% | 2013-01-01 | — |
| NIFTY_SMALLCAP250 | 17.48% | 0.93 | -46.3% | **2019-01-14** | **Flattered — skips the 2018 small-cap crash.** |
| GOLDBEES | 17.34% | 1.10 | -24.4% | 2013-01-01 | One unusually good decade for gold. |
| NIFTY500_TRI | 14.63% | 0.93 | -38.1% | 2010-01-04 | Ends 2026-04-24. Total-return, so above the price index. |
| **NIFTY500** | **13.21%** | **0.86** | **-38.3%** | 2013-01-01 | **The bar used throughout.** |
| NIFTY50 | 11.81% | 0.78 | -38.4% | 2013-01-01 | — |
| GILT5YBEES | 6.29% | 1.42 | -7.7% | **2021-04-08** | Short window. |
| LTGILTBEES | 6.07% | 0.53 | -22.8% | **2019-10-31** | **Absent for the first 2.7 years of the window.** |
| SILVERBEES | 31.73% | 1.01 | -45.0% | **2022-02-07** | **Only 4.5 years — not comparable to the full-window rows.** |

**Note the top row.** NIFTY500_MOM50_TRI, a buyable index fund, returned 20.16% at
1.01 Sharpe. Of the 55 blind strategy rows in §1, **six beat it on both CAGR and
Sharpe**, and two of those six are hindsight-flavoured. That is the honest
competitive context for everything in this repo.

---

# 5. COVERAGE LEDGER — final state

Indexed against `results/record/provenance/TAXONOMY.md` §2 STRATEGIES: 42 unique entries, of which #37
(Shaktimaan) is archived, leaving **41** rows that could carry a blind number.

| Status | Count | Change this session |
|---|---:|---|
| **Blind-tested** | **34** | **+7** |
| Justified skip | 5 | — |
| Covered by decomposition | 2 | — |
| **Open** | **0** | **−7** |
| **Total** | **41** | |

**34 + 5 + 2 + 0 = 41. The open column is now empty.**

The seven rows closed this session:

| Row | Run | Blind CAGR |
|---|---|---:|
| Swing method 1 — Kaufman %-swing | `wf_swingm_kaufman_leaderboard` | 4.10% |
| Swing method 2 — Gann 3-day swing | `wf_swingm_gann_leaderboard` | 4.51% |
| Swing method 3 — Taylor pullback | `wf_swingm_taylor_leaderboard` | 8.55% |
| Swing method 4 — flag / pennant proxy | `wf_swingm_flag_leaderboard` | 0.42% |
| Swing method 5 — 20-day Donchian | `wf_swingm_breakout_leaderboard` | 15.05% |
| Swing method 7 — MTF + RS + sector | `wf_swingm_mtfrs_leaderboard` | 6.22% |
| Weighting Overlays (momentum-live spec) | `wf_weighting_overlays` | 19.19% |

**This is 34/41 blind, not 41/41.** The remaining 7 are 5 justified skips and 2
decompositions, each with a stated reason and a carried number — not a gap, but
not a blind test either.

---

# 6. WHAT THE WHOLE TABLE SAYS

**One legacy equity book wins, and it is not complicated.** `mom_lowvol` — 12-1
momentum inside the low-volatility half — is the best equity row in this 2026-08-01
snapshot at 28.89% / 1.44 / −35.6%. Adding a fixed 40% gold weight produces
25.24% / **1.77** / **−24.6%**, the best risk-adjusted comparator in the snapshot,
but that allocation was not jointly selected inside the equity walk-forward and
must not be described as fully nested blind evidence.

**Every overlay that tries to time exposure has now been tested, and every one has
lost blind.** The DMA ladder, the final stack, the regime stack, the breadth
switch, the winner trail, the anti-chase screens, vol targeting, and now the four
weighting overlays — eleven blind tests, eleven losses. The one overlay that keeps
working is the one with no signal in it: a constant weight in an uncorrelated
asset, which has now been tested four separate ways and won all four.

**Learned models rank slightly better than momentum and size worse than equal
weight.** ML ranker v2's own plain-momentum control beat every learned objective on
the full universe; the DMN's learned sizing has an IC of 0.034 and loses eight
points to equal-weighting the same names. Two independent ML studies, the same
answer: the ranking is where the little edge lives, and the sizing is where it dies.

**The selector is the weakest link, not the strategies.** Three separate studies
made their worst parameter choice in 2020, the one year it mattered most. Method 7
contains a 24.35% cell and blind selection found 6.22%. The DMA ladder contains a
1.26-Sharpe cell and blind selection found 0.95. **The gap between what these grids
contain and what train-Sharpe selection can retrieve is the single largest source
of lost return in this repo** — larger than any difference between the strategies
themselves.

**And the bar is higher than it looks.** A buyable momentum index fund
(NIFTY500_MOM50_TRI) did 20.16% at 1.01 Sharpe over this window. Most of the 55
rows in §1 do not clear it.

---

## Sources

| Artefact | Path |
|---|---|
| **Machine-read metrics behind every row** | [`results/all_metrics.json`](../all_metrics.json) |
| Collector that produced it | [`backtest/collect_all_metrics.py`](../../backtest/collect_all_metrics.py) |
| The catalog this table indexes | [`results/record/provenance/TAXONOMY.md`](provenance/TAXONOMY.md) |
| Prior blind studies | [`WALKFORWARD_LEADERBOARD.md`](WALKFORWARD_LEADERBOARD.md) |
| Swing methods 1-7, blind (★NEW) | [`results/reports/SWING_METHODS_BLIND_REPORT.md`](../reports/SWING_METHODS_BLIND_REPORT.md) |
| ML ranker v2 + DMN stock-level | [`results/reports/ML_RANKER_V2_REPORT.md`](../reports/ML_RANKER_V2_REPORT.md) |
| Classical overlays + previous coverage ledger | [`results/reports/CLASSICAL_OVERLAYS_REPORT.md`](../reports/CLASSICAL_OVERLAYS_REPORT.md) |
| Research leaps | [`results/reports/LEAP_CAGRFIRST_REPORT.md`](../reports/LEAP_CAGRFIRST_REPORT.md), [`results/reports/LEAP_FASTREV_REPORT.md`](../reports/LEAP_FASTREV_REPORT.md), [`results/reports/LEAP_VOLTARGET_REPORT.md`](../reports/LEAP_VOLTARGET_REPORT.md) |
| ML allocators | [`results/reports/ML_ALLOCATOR_REPORT.md`](../reports/ML_ALLOCATOR_REPORT.md), [`results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md`](../reports/ML_ALLOCATOR_NOGOLD_REPORT.md), [`results/reports/ML_MIX_TIMER_REPORT.md`](../reports/ML_MIX_TIMER_REPORT.md) |

## Shared caveats, which apply to every row above

- **Ten annual folds is ten observations.** No Sharpe difference under ~0.15 in
  this table is distinguishable from noise.
- **Each fold's backtest starts flat** — roughly one extra full-book round trip per
  year charged against every blind curve.
- **2014–2026 was a bull market**, and most of this was fitted inside it. The
  columbia AUDIT recommends a **0.2–0.35 Sharpe haircut** for best-of-many-configs
  selection on top of everything reported.
- **NAV-level blends are not re-costed** at the daily rebalance a constant weight
  implies. Every gold-overlay row is optimistic by that amount.
- **`NIFTY500_TRI.csv` ends 2026-04-24**, so index-gated overlays carry a frozen
  state for 45% of the 2026 fold.
- **Universe honesty dominates everything.** The same 20-day breakout earns 42.5%
  on the union of all past and present members and 15.0% point-in-time. Any figure
  not labelled PIT is inflated.
