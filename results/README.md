# results/

> **CURRENT PUBLICATION STATUS (2026-08-12): G15 clean matrix complete.**
> All 18 strategy/universe cells in [`TOP_STRATEGIES_MATRIX.md`](TOP_STRATEGIES_MATRIX.md)
> are complete on the final integrated generation and pass strict-v2 artifact validation.
> Fifteen cells are canonical fold-causal, research-selected estimates. The three MTF-RS
> cells remain explicitly `noncausal-research` because static sector fallback is used
> outside official PIT coverage. The final literal-SMA Weinstein three-way result and the
> rejected G15 ML challenger are also published separately. G14 remains a reproducible,
> superseded audit baseline; fixed 60/40 rows remain comparators, not nested evidence.
> The G16 Top-500 joint nested study is also complete and independently strict-v2 valid;
> it selected 0% gold in 14 of 15 folds and therefore does not validate the fixed-40 story.
>
> **Engine/data freeze readiness:** calendar, per-strategy minimum-history and schedule
> validation are integrated on generation `20260812T115652.406683Z-cc4c723088b1`; 116
> focused/shared checks including a real RAM-15 walk-forward E2E passed. Existing G14
> metrics still require rerun because those repairs changed eligibility/session alignment.
> Portfolio capacity stress is also integrated and code-frozen: causal trailing-ADV caps,
> carried partial orders and square-root impact. It is off by default; event strategies
> fail closed on unsupported capacity flags. Focused validation passed 9/9 capacity,
> 42/42 engine and 26/26 settings tests.
> The final CA/calendar integration passed 21 focused checks. Over 2007-2026 the canonical
> calendar has 4,814 sessions: 13 zero-tape Saturdays were removed and seven genuine weekend
> sessions retained. Known CA-risk events quarantine entries and force held positions out on
> the next executable session with explicit `ca_risk_exit` accounting; missing bars remain
> pending rather than inventing a fill.

Every finding this repo has produced, one file per question asked, plus the curated legacy
results in `prior_research/`.

**Layout.** This folder holds five things and nothing else:

| | |
|---|---|
| `README.md` | this index |
| `TOP_STRATEGIES_MATRIX.md` | the one-screen picker |
| `all_metrics.json` | the machine-read metric dump |
| `reports/` | every study report — one file per question asked |
| `record/`, `app/`, `prior_research/` | the canon and provenance, the web app and visualiser, the legacy findings |

Every `###` heading below links to the report it names, so nothing here needs the path typed out.

> **✅ 2026-08-02 — the round-3 rerun is closed. 170/170 jobs compared, 0 unreadable**
> ([`results/record/RERUN_DELTAS.md`](record/RERUN_DELTAS.md)).
>
> **The legacy-v1 PIT rows were bit-identical** — `mom_lowvol` 28.89% / 1.438,
> `wf_rotate3` 18.48% / 0.971, `blend_momlowvol_gold40` 25.24% / 1.769. This closes
> reproducibility of that historical package; it does not promote those artifacts to
> corrected engine-v2 evidence. Narrow `_capatch` diagnostics later moved the first two
> equity rows to 28.41% and 19.28%, but did not rebuild the full catalog on stable entity
> lineage. Corrected publications use separately named `*_v2` directories.
>
> **All-market rows moved and have been restated in place** in
> [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](record/MASTER_TABLE_ALL_STRATEGIES.md) §2b and
> [`results/record/WALKFORWARD_LEADERBOARD.md`](record/WALKFORWARD_LEADERBOARD.md)'s widening and full-grid
> sections, each carrying the round-1 figure it replaces. The two standalone universe reports
> below have **not** been regenerated — read their restated versions in those two documents.
>
> Two exceptions: the **era study is pre-round-3** (outside the rerun's scope) and
> **`wf_leap_voltarget` was not re-run** (fixed output directory, rejected idea). Both are
> flagged where they appear.

**Start with the matrix for the current clean comparable baseline.** Everything else is the
working history behind it.

Reading order if you are new: [`record/STORY.md`](record/STORY.md) for the narrative →
[`TOP_STRATEGIES_MATRIX.md`](TOP_STRATEGIES_MATRIX.md) for the common-window baseline →
`MASTER_TABLE_ALL_STRATEGIES.md` for the legacy catalog → whichever study below you doubt.

---

## Start here — current baseline and historical tables

### `TOP_STRATEGIES_MATRIX.md` — *the clean G15 common-window matrix* (2026-08-12)

**Asks:** how did the selected strategy set compare across Top 500, 750 and 1,000 on
one identical 2012-2026 OOS window, code snapshot and data generation?

**Status:** 18/18 matrix artifacts resolve and pass strict-v2 validation on the final
generation with the explicit minimum-history gate, prefix-invariant canonical calendar and
CA-risk quarantine. Fifteen are causal, research-selected estimates; the three MTF-RS cells
retain their noncausal sector-fallback posture. The matrix is current but not untouched.
The literal-SMA Weinstein repair has since completed its final-generation three-way
rerun: Top 500 **3.7411% / 0.3341 / −41.2737%**, Top 750 **2.7481% / 0.2572 /
−50.6464%**, and Top 1,000 **4.6958% / 0.3772 / −48.8651%**. All three are
continuous-live OOS from 2012-01-02 through 2026-07-24 and pass strict-v2 artifact
validation. They are shown separately because the exit specification differs from the
18-cell batch. The failed pre-calendar wider attempts produced no published metrics.

### `MASTER_TABLE_ALL_STRATEGIES.md` — *the retained legacy-v1 research table* (2026-08-01)
**Asks:** what does *every* cataloged strategy return, on one protocol, with its evidential
posture stated so the number cannot be quoted past its evidence?
**Verdict in that snapshot:** `mom_lowvol` is **28.89% / 1.44 / −35.6%**. A fixed
40% gold comparator gives **25.24% / 1.77 / −24.6%**, but is hindsight-weak rather
than a fully nested blind allocation. `wf_champ_blend` selects the defensive mix per
fold (25.68% / 1.63 / −27.0%) while freezing the equity sleeve; joint nested selection
of equity parameters and gold mix is a separately labelled v2 experiment. Every catalog row gets a CAGR line including the zeros, the
negatives, the skips and the archived one. All 41 rows are closed: 34 blind, 5 justified skips,
2 decompositions, 0 open. Machine-read from `all_metrics.json` by
[`../backtest/collect_all_metrics.py`](../backtest/collect_all_metrics.py) — 513 run records
and 10 benchmark records in the original snapshot, never transcribed from a report's own prose.
**Read §0 for the audit of the three highest rows, and the 🚩 red-flag appendix for the
numbers this repo says to never quote.**

### `WALKFORWARD_LEADERBOARD.md` — *the blind program and its commentary* (2026-07-27, addenda through 2026-08-01)
**Asks:** what does each strategy family earn when parameters are locked before each test window
opens?
**Verdict:** its original headline — *"no strategy in this repo beat mid-cap beta on a
risk-adjusted basis"* — was later overturned, and revealingly not by a stock-selection idea but
by a constant gold weight. Defines the protocol every other report inherits: PIT Nifty-500,
₹1 cr / 63-day turnover floor, expanding train from 2014, ten 12-month blind folds 2017-01-02 →
2026-07-24, selection by train Sharpe, Groww costs + 5 bps, ₹10 lakh capital. Seventeen sections
accumulated over a week; the addenda at the end are the newest work.

### `all_metrics.json`
Not a report: the fail-closed publication registry. It excludes hidden/staging paths,
invalid or incomplete contracts, and every unmanifested legacy run. The tracked JSON was
generated before G15 and contains **4 finalized run records, 28 non-metric study inventories,
10 benchmarks and 467 explicitly excluded sources**. A read-only post-G15 collector scan
resolves **25 finalized runs, 30 study inventories, 10 benchmarks and 467 exclusions**;
the G15 matrix and G16 nested report read the independently validated strict summaries.
The historical G14 report selects exactly the 24 frozen rows declared by
`backtest/batch/g14_common_window.json` and validates them against their own old-generation
manifests; it does not republish them into the current collector.
To inspect complete old metrics
without making them publishable, run
`python3 backtest/collect_all_metrics.py --include-legacy`; they remain isolated under
`legacy_runs`.

### [`ENGINE_V2_MIGRATION.md`](record/ENGINE_V2_MIGRATION.md) — *the corrected-publication gate* (2026-08-09)
Maps every one of the 36 audit items to landed code/tests or an honest
partial/pending status. It also defines the naming, manifest and prospective-holdout
conditions a new `*_v2` result must satisfy. It does not relabel old curves as fixed.

The full Top-500 nested equity-plus-gold replacement is now published. Modal app
`ap-rwkRqkhjTf4ouY270loIIt` was cancelled when its non-detached client hit the three-hour
session cap; atomic publication correctly left no artifact. Exact detached retry
`ap-ng6wU6cQoilJRfcoq6pRnw` completed, and its local artifact independently passed strict-v2
validation with zero errors and zero warnings. See
[`CHAMPION_NESTED_G16_REPORT.md`](reports/CHAMPION_NESTED_G16_REPORT.md).

### Importing finalized Modal artifacts
Modal is not a second results database. After downloading a Volume snapshot with
the Modal CLI, audit it locally first:

```bash
python3 backtest/import_run_artifacts.py --source /path/to/download
python3 backtest/import_run_artifacts.py --source /path/to/download --commit
```

The first command is read-only. The second copies only manifest-verified v2 runs,
refuses overwrites, publishes each directory atomically, and records hashes in
`results/modal_import_registry.json`. See `MODAL_STATUS.md` before launching jobs.

---

## Strategy studies

### [`CHAMPION_NESTED_G16_REPORT.md`](reports/CHAMPION_NESTED_G16_REPORT.md) (2026-08-12)
**Asks:** when each fold jointly selects Momentum Low-Volatility parameters and gold weight
using training data only, does the fixed 40% gold result survive?
**Verdict:** no. The continuous-live Top-500 book returned **20.4612% / 1.1512 /
−42.9537%** over 2012-2026. Fourteen of 15 folds selected zero gold; only the
partial 2026 fold selected 20%. This is valid fold-causal, research-selected evidence, not
an untouched holdout.

### [`SWING_METHODS_BLIND_REPORT.md`](reports/SWING_METHODS_BLIND_REPORT.md) (2026-07-31)
**Asks:** do the seven podcast-derived swing methods survive blind walk-forward, and was the
earlier cost model responsible for the earlier verdict?
**Verdict:** the original study's headline survives and gets stronger — six of seven lose to
NIFTY500 buy-and-hold, and only Donchian clears it at **15.05% / 0.74** with sixteen points more
drawdown. The cost question is closed: Groww+5bps and a flat 0.2%/side differ by at most **0.32
points of CAGR**, so *"friction is not it."* Also contains the repo's largest honesty gap —
method 7 at **24.35% pinned vs 6.22% blind**.

### [`FABLE_SWING_SLEEVES_REPORT.md`](reports/FABLE_SWING_SLEEVES_REPORT.md) (2026-07-29)
**Asks:** do FABLE's six event-driven swing sleeves survive ten blind folds, having previously
been scored on one fixed 2.5-year split?
**Verdict:** none is a fundable standalone strategy, and FABLE's own sleeve ranking nearly
inverts. Only **stage2** (6.47% / 0.70) behaves like a real effect — it beats its own hindsight
reference. The breakout sleeve goes from +16.4% on FABLE's OOS to **−1.57%** blind; VCP, which
EQ-STACK allocates 30% to, compounds at **0.45%**. Signal quality is real for five of six at the
candidate level; the ten-slot book destroys it, with 91-97% of candidates never getting a slot.

### [`MLIVE_VARIANTS_REPORT.md`](reports/MLIVE_VARIANTS_REPORT.md) (2026-07-29)
**Asks:** do the four hand-designed embellishments to the production rotation strategy
(anti-chase, winner-trail, core-satellite, breadth-adaptive) add anything over the plain rule?
**Verdict:** no — the plain keep-winners rule at **20.36% / 1.08** beat every embellishment
*and* beat the searched version of itself. Breadth-adaptive was rejected 10/10 folds;
winner-trail was chosen 10/10 and lost anyway (27.93% hindsight vs **17.91%** blind).

### [`CLASSICAL_OVERLAYS_REPORT.md`](reports/CLASSICAL_OVERLAYS_REPORT.md) (2026-07-29)
**Asks:** do the classical trend signals (TSMOM, intermediate, MACD), the DMA ladder, the
sector+regime final stack and EQ-STACK survive blind testing, on two different base books?
**Verdict:** *"Six blind tests, six losses."* TSMOM at **11.20%** loses to the index it dilutes;
MACD only clears the index by shrinking its book to ~52 names; the final stack is the worst row
in the repo at **14.01% / 0.80 / −57.3%**. The one component that survived is the gold+gilt
diversifier. Its §5 also shows the attribution *flips* between base books — an index filter is
destructive on the 12-1 book and Sharpe-accretive on `mom_lowvol`.

### [`all_market_universes_section.md`](reports/all_market_universes_section.md) (2026-07-28) — ⚠ superseded numbers
**Asks:** on the survivorship-free all-market panel, does widening from top-500 → 750 → 1000
help three momentum families?
**Verdict:** *"There is no consistent direction… Widening the universe is a bet on your filter,
not on the names you have added."* **The verdict stands; the numbers in this file do not.**
Every row was re-run on the round-3 panel and moved — most of all rotation, now **21.98% /
21.44% / 21.81%** across the three widths against the 17.34% / 16.14% / 20.40% recorded here.
Read the restated version in [`results/record/WALKFORWARD_LEADERBOARD.md`](record/WALKFORWARD_LEADERBOARD.md)'s
widening section and [`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](record/MASTER_TABLE_ALL_STRATEGIES.md) §2b.
⚠ Different panel, different window (2018-2026) — never sort these rows into the master
table's §1.

### [`FULL_GRID_500_750.md`](reports/FULL_GRID_500_750.md) (2026-07-29) — ⚠ superseded numbers
**Asks:** does that conclusion survive being run on all eight engine-runnable families?
**Verdict:** *"It does not survive in the form it was stated."* The rebalanced books scatter in
both directions and filter quality does not sort them; the one clean effect is on the event-mode
Donchian queue, which the repair made **larger** (−6.73% → −20.07%, a 13.34-point cost against
12.4 before). *"Width is safe for a ranker and dangerous for a queue."* **Restated in
[`results/record/WALKFORWARD_LEADERBOARD.md`](record/WALKFORWARD_LEADERBOARD.md)'s full-grid section** — note that the
t-statistics there are still round-1 and were not recomputed, because `RERUN_DELTAS.md` does not
carry per-fold returns.

### [`ALPHA_SLEEVES_REPORT.md`](reports/ALPHA_SLEEVES_REPORT.md) (2026-08-02)
**Asks:** do the genuinely unexplored levers in the academic momentum literature reach an honest
33-35% pure-equity book?
**Verdict:** no. Six sleeves, four from named papers, all blind on the house protocol; the best
lands at **24.55%**, five points short of the `mom_lowvol` bar, and **not one beats that bar on
CAGR**. The largest improvement anywhere in the study came from *removing* the parameter search:
the pinned `mom_lowvol` book returns **30.83%** blind against the searched 28.89% — a strategy
with no free parameters is the closest this repo comes to the target, and still 2.2 points short.

### [`BBAND_EXTREME_REPORT.md`](reports/BBAND_EXTREME_REPORT.md) (2026-08-02)
**Asks:** does a user-specified weekly Bollinger-extreme breakout (55-week MA + 3.7σ, 25 names at
fixed 4% sizing) beat the index?
**Verdict:** **the rule works and still loses to buying the index** — 10.77%/yr against NIFTY500's
13.03% and midcap's 18.82%, despite making money in ten of thirteen calendar years. No cell clears
midcap buy-and-hold in both windows. The largest drag is not the entry rule but the fixed-rupee
sizing, which leaves **60% of capital in idle cash by construction**.

### [`FINAL_PUSH_REPORT.md`](reports/FINAL_PUSH_REPORT.md) (2026-08-02)
**Asks:** can the last three levers — constant leverage, a blind convergence pin, and a top-5 book
— hold more of the proven edge rather than find a new one?
**Verdict:** *"33-35% is reachable, but only by borrowing."* Constant 1.25× at 12% MTF funding
returns **32.31%** and 1.40× returns **34.19%** — the target range, reached honestly, at a
**−52.8%** drawdown. The convergence pin captures nothing (it only fires after the search stops
thrashing); top-5 is rejected in all ten blind folds. *"The missing 4-6 points of CAGR were
sitting in the financing decision the whole time."*

---

## The ML campaign

Eight studies, eight failures to establish a robust edge over a mechanical control. Each
report builds and publishes that control itself. `../results/record/STORY.md` §5 tells the
campaign as one arc; the current constrained G15 challenger is indexed first below.

### [`ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md) (2026-08-12)
**Asks:** can a constrained monthly ridge/logistic/HistGB residual model improve the clean
G15 Top-1,000 Momentum Low-Volatility/gold anchor after costs?
**Verdict:** reject ML. The simple 12-month relative-momentum rule returned **23.3946% /
1.57943 / −22.7918%**. Logistic reached **23.5933% / 1.57911 / −28.1403%**,
static 60/40 **21.9178% / 1.57499 / −25.4716%**, and designated ridge **23.0101% /
1.56036 / −28.1403%**. Logistic's tiny 10-bps edge over static reversed at 50 bps
(**1.56353** versus **1.56389** Sharpe), while its drawdown was worse. The simple rule is
only the research winner, not an untouched or deployment-approved result.

### [`ML_ANCHORED_RESIDUAL_G14_REPORT.md`](reports/ML_ANCHORED_RESIDUAL_G14_REPORT.md) (2026-08-12)
**Asks:** can a tightly constrained, monthly ridge/logistic/HistGB residual model improve a
60/40 Top-1,000 Momentum Low-Volatility/gold anchor after costs?
**Verdict:** no. The designated ridge primary returned **22.77% / 1.552 / −28.14%** against
the static control's **21.79% / 1.570 / −25.47%**. Logistic reached 23.43% / 1.575 but had a
worse drawdown and did not beat the simple 12-month relative-momentum rule at **23.29% /
1.577 / −22.79%**. The models are rejected; the simple rule is only a research-selected
candidate for a newly preregistered future test. This 2017-2026 study uses the old-generation,
pre-min-history G14 equity sleeve and predates the canonical equity-session calendar,
CA-risk quarantine and immutable index loader. It is never untouched and is not a current
clean-engine result; the linked G15 report above replaces it.

**Rerun status:** all eight ML families were re-executed through 2026-07-24 and their
focused suites passed (ranker 94, DMN 50, allocator 12, mix timer 21, anchored challenger
6). A stale-import defect in the DMN rerun was fixed. Only the anchored challenger above is
a strict-v2 artifact; the other refreshed ML outputs retain legacy-shaped contracts and are
rerun evidence, not finalized-v2 publications.

### [`ML_RANKER_REPORT.md`](reports/ML_RANKER_REPORT.md) (2026-07-29)
**Asks:** does a gradient-boosted cross-sectional ranker beat the best single momentum feature
it was built from?
**Verdict:** *"On signal, decisively yes. On money, no."* IC **0.0571 (t = 5.76)**, positive in
10 of 10 years, against 12-1 momentum's 0.0437 — and it still returns **21.37%** against the
control's **24.75%**. Gross of costs they nearly tie; the gap is turnover, 9.85×/yr vs 3.92×/yr.

### [`ML_RANKER_V2_REPORT.md`](reports/ML_RANKER_V2_REPORT.md) (2026-07-31)
**Asks:** does fixing the loss function and adding a turnover buffer flip v1's verdict?
**Verdict:** no — the control won by more than in v1, and the two objectives written
specifically to fix the problem produced the two worst books in the repo (**6.66% at −83.0%**,
**8.59% at −80.4%**, both with negative IC). *"Training the loss on the top of the book made the
top of the book worse."* The winning "ranker" is plain 12-1 momentum plus a holding buffer, with
no model in it. Also the source of the repo's highest CAGR row, **33.44% / 1.45** — tabled with
a warning, because its in-pool mechanical control returns 29.90% / 1.388 at lower turnover.

### [`DMN_STOCK_REPORT.md`](reports/DMN_STOCK_REPORT.md) (2026-08-01)
**Asks:** given a fixed 30-name book that already works, can an LSTM trained on Sharpe loss
decide how much of each name to hold?
**Verdict:** the one partial win — it beats its own equal-weight control on identical names
(**19.97% vs 17.81%**, 9 of 10 years), the first mechanical-control win any model here has
scored. Then it loses to mechanically concentrating the same book to 8 names (**27.55%**) in
**10 years out of 10**. Sizing IC 0.034 (t = 1.84). *"Five folds out of ten, it is uniform
weighting with extra steps"* — early stopping fired at epoch 0 in exactly those five.

### [`ML_ALLOCATOR_REPORT.md`](reports/ML_ALLOCATOR_REPORT.md) (2026-07-28)
**Asks:** can a Momentum Transformer allocate across nine of our own sleeves better than a
static blend?
**Verdict:** no, on Sharpe, alpha or CAGR, at any cost level, for any architecture, under any
seed — **17.20% / 1.362** against the static blend's **23.28% / 1.462**. Attention was uniform
to within **0.3% across 63 lags** and no feature moved Sharpe by more than 1.5%. Through a
**+71.8%** year for gold it held gold at 11.6%. *"The model watched it happen and did not move."*

### [`ML_ALLOCATOR_NOGOLD_REPORT.md`](reports/ML_ALLOCATOR_NOGOLD_REPORT.md) (2026-07-29)
**Asks:** with gold removed, is there exploitable structure among six correlated equity sleeves?
**Verdict:** no. All three architectures fall below equal weight at 50 bps, and the Spearman
correlation between allocated share and realised sleeve Sharpe is **−0.83 / −0.94 / −0.60** —
every architecture overweighted the worst sleeve. The marginal edge was a cash-timing artefact
reproducible by a constant 84% exposure. The architecture ladder ran backwards: linear (13
parameters) > LSTM (1,937) > transformer (4,097).

### [`ML_MIX_TIMER_REPORT.md`](reports/ML_MIX_TIMER_REPORT.md) (2026-07-29)
**Asks:** can an anchored model time monthly equity/gold/gilt/cash allocation better than the
static anchor?
**Verdict:** no — the best of the three allocators at **23.39% / 1.48** and the only one to
clear midcap on its own window, and it still fails. A **frozen-tilt control beat the live model
6 times out of 6**; shuffling the tilt ordering put the real sequence at the 22nd-59th percentile
of 200 random reorderings; the linear models never once hit their ±15pp clip in 80 months.

---

## The research leaps

### [`LEAP_CAGRFIRST_REPORT.md`](reports/LEAP_CAGRFIRST_REPORT.md) (2026-07-29)
**Asks:** does selecting on CAGR instead of train Sharpe, with wider grids and more axes, raise
blind CAGR?
**Verdict:** *"Every single thing this study did to give the walk-forward more freedom made the
blind result worse. The best portfolio in it has no free parameters at all."* CAGR-first
selection returned **20.61% / 0.80** against Sharpe selection's **24.12% / 1.08** on the same
grid. Best row in the study is the pinned 12-1 top-20 book plus 40% gold, **22.54% / 1.43 /
−26.9%**.

### [`LEAP_FASTREV_REPORT.md`](reports/LEAP_FASTREV_REPORT.md) (2026-07-29)
**Asks:** does a fast mean-reversion sleeve, re-weighted against slow trend by a changepoint
detector, earn its place?
**Verdict:** given the freedom to allocate nothing to it, the walk-forward allocated nothing in
**all ten folds** — the blend reproduces the rotation baseline bit for bit (18.4843%, max
relative difference 0.0e+00). *"Being genuinely faster is worth 1.27 points of gross CAGR…
Being faster costs 6.78 points of friction."* Also: *"Good detector, wrong prescription."*

### [`LEAP_VOLTARGET_REPORT.md`](reports/LEAP_VOLTARGET_REPORT.md) (2026-08-01)
**Asks:** does vol-targeted leverage on the champion blend improve it, as briefed?
**Verdict:** it loses on every axis at once — **22.30% / 1.52 / −23.7%** unlevered becomes
**19.58% / 1.37 / −26.4%**. The COVID trace explains it: exposure entered the crash at
**1.61×**, stayed above 1.0 through both worst weeks, and hit its floor eleven days *after* the
bottom. *"Leverage arrived exactly when it should not have… That is sell-low-buy-high
implemented as a rule."*

---

## The era study

### [`ERA_STUDY_1999_2016.md`](reports/ERA_STUDY_1999_2016.md) (2026-08-01)
**Asks:** do the validated champions work in a decade nobody fitted them on — 2000-2016, the
dot-com bust, 2008, the taper — with every parameter pinned at its published winner?
**Verdict:** **the rank order inverts.** `mom_lowvol` falls from 28.89% / 1.44 to **14.23% /
0.67**; 12-1 momentum from 24.12% / 1.08 to **11.88% / 0.53**, beating the index by a point and
a half of CAGR *for a worse Sharpe*. **Keep-Winners Rotation is the only rule that wins in both
decades — 22.46% / 0.97, having earned more on unseen history than on the window it was built
in.** Two things keep it honest: the ranking is not robust to the liquidity gate (rotation
finishes first at both floors, but the two momentum sleeves swap), and **every drawdown number
in this repo is too small** — worst here is **−77.5%** against −47.1% modern, and rotation's
−37.6% becomes −69.6%. The corporate-action worry is retired by the residual-move run (no
strategy moves more than 0.14 points of CAGR, because only 1.93% of residual >40% moves happened
while the name was eligible to buy).

**This is the report that reframes the master table.** Read that table as "what won the last
decade", not "what wins".

---

## Event, allocation and exit studies

### [`EVENT_ALLOC_REPORT.md`](reports/EVENT_ALLOC_REPORT.md) (2026-08-01)
**Asks:** is FABLE's allocation rule — rank the day's setups by 126-day momentum, take top 10 —
what sinks its swing sleeves, as the previous report accused?
**Verdict:** the accusation was wrong in an instructive way. For breakout the culprit is **slot
count, not ranking**: 34,731 plans at profit factor 1.241 would need ~387 concurrent positions,
and at 10 slots the book captures **2.6%**. *"There is no book here to evaluate."* Momentum
ranking actually beats FIFO and random in 6 of 6 matched cells. For stage2 the ranking rule
genuinely is adverse (~1.5pp) but the sleeve was never broken, and honest blind allocation search
improves it from 6.47% to **7.73%**. Defines the **capture ratio**: *"It is the capture ratio,
not the profit factor gap, that says whether the book is a fair reading of the signals."*

### [`CPD_THROTTLE_REPORT.md`](reports/CPD_THROTTLE_REPORT.md) (2026-08-01)
**Asks:** can the changepoint detector — which does carry real information, firing on COVID to
the week — become a usable exposure throttle once hysteresis and dwell time fix the whipsaw?
**Verdict:** the cure works (switches 255 → 46; the naive version's 6.49% / −53.8% becomes
19.46% / −29.1%) and the throttle still loses. **Not one of the eight blind rows beats its own
constant-exposure control by as much as one standard error.** Overlay friction alone is **48
bps/yr**. The unfixable defect is lag — *"the sign is exactly as lagged as the severity"* — so
it reports the move that already happened. *"Conditional means are not a strategy. No further
variants of this idea are worth running."*

### [`CHAMPION_UPGRADES_REPORT.md`](reports/CHAMPION_UPGRADES_REPORT.md) (2026-08-01)
**Asks:** do a holding buffer and a four-asset defensive blend improve the champion book?
**Verdict:** both rejected blind, and in the folds where selection took one it lost money every
time. The buffer: no-buffer chosen in **8 of 10 folds**, the two that took one lost both (mean
−0.86 pp, t = −1.18) — what it saves in cost it more than loses in stale holdings. The
four-asset blend: silver and gilts funded in **1 of 10 folds** and it cost money there.
*"Adaptivity bought variance, not edge."* Its most reassuring side-finding: **gold's 40% weight
was not luck** — train Sharpe converged on it in six consecutive folds unaided.

### [`scanner_yearwise_2021_2026/REPORT.md`](reports/scanner_yearwise_2021_2026/REPORT.md) (run 2026-07-26/27)
**Asks:** of ~26 price/volume entry scanners, which work and in which years, on both a
survivorship-biased and an honest point-in-time universe?
**Verdict:** *"Regime dominates scanner choice."* Across **333,628 executed trades**, the class
made money in exactly two of six years (2021, 2023 — both smallcap bull runs) and lost in chop;
**no scanner was positive in 2025**. Survivorship measured live: PIT is worse than watchlist in
nearly every cell. Names the handful that held up across regimes and the ones documented as not
working. ⚠ Its conclusion that a regime gate is the most valuable overlay is **contradicted by
the portfolio-level blind program**, which rejected every regime overlay. The reconciliation
was in `scanners/README.md`, which went with the rest of the `scanners/` tree on 2026-08-02 —
read it at `git show b1c3601:scanners/README.md`. The short version: a scanner-level regime
gate and a portfolio-level one are not the same instrument, and only the second was ever
walked forward.

---

## `prior_research/` — curated legacy results

Findings carried over from the source projects, kept because they are not reproducible from this
repo's code alone. No blind protocol applies to any of them.

| Folder | What it holds |
|---|---|
| `exit_rules/` | The 18 exit policies head-to-head on identical trades. **The clearest verdict in the repo:** slower exits earn far more per trade — `w_20ema_cross_40ema` averages **+44.2% over 3,989 trades** at a 28.0% win rate — while the tightest, most intuitive trail (prior week's low) averages **+0.86% over 9,745 trades**. |
| `ssr_maverick/` | Behavioural-clone reconstruction of a third-party product from its disclosed holdings — best observed rule, evidence contract, and a deep reconstruction write-up. |
| `adaptive_momentum/` | Weekly adaptive scanner selection. Verdict: *"No validated upgrade yet"* — the model selected on 2025 did not beat the 252-day Sharpe baseline in untouched 2026. |
| `meta_intelligence/` | Walk-forward meta-model over pole-base/prebreak trade plans, each test quarter scored using only prior trades. |
| `portfolio_sims/` | Seven multi-engine daily portfolio simulations (Dhan ₹1500cr and Yahoo top-50 universes), including the 2026 OOS run at −9.20%. |
| `swing_methods/`, `universes/` | Raw artefacts: the swing-method cache output and the universe/inventory CSVs the studies drew on. |

---

## Findings that live outside this folder

Two programs produced results that are not strategy studies and so are filed with the data they
concern. Both bear directly on how much any number above is worth.

### The QC program — `../data/94-26 backtest data/qc/`

**`QC_REPORT.md`** audits the panel's corporate-action repairs against NSE's own published
records — the first time the repairs were checked by an outside authority rather than for
internal consistency. Of the repairs the official feed can judge, **77.0% match exactly on date
and factor and 81.0% are corroborated**, with only **27 of 2,041 (1.3%)** unexplained. Recall on
the actions the detector should catch is **82.1%**, which the report calls *"a finding, not a
pass"*. It identifies the mechanism behind the largest miss class — the pipeline inferred factors
from the price move, so it failed on split ex-dates where the stock closed bid at its +10% band,
printing 5/1.1 = 4.55 instead of 5 — and that diagnosis drove a round-2 repair of **125 fixes**,
including withdrawal of the one confirmed phantom (JETAIRWAYS 2019). It also found **2 false
repairs where a mega special dividend was read as a split** (SWELECTES 2012, STAR 2013), **67
official ticker renames the lineage does not stitch**, and **one lost trading session in fifteen
years** (2013-11-21). It corrects its own earlier delisting figure from 67.6% to **61.5%**.

**`KNOWN_TRAPS_SURVEY.md`** catalogues 8 documented NSE data traps from outside sources; 3 were
verified against the panel the same day and all passed. **`SOURCES.md`** carries provenance for
every QC dataset and, in §5 and §9, an honest record of what could not be obtained at all —
pre-2006 corporate actions and pre-2002 delistings do not exist in any retrievable form.

Full index in [`record/provenance/README.md`](record/provenance/README.md); the narrative is `../results/record/STORY.md` §10.

### `RERUN_DELTAS.md` — the rerun record

Machine-generated by [`../backtest/rerun/report_deltas.py`](../backtest/rerun/report_deltas.py)
from 171 manifest jobs: **170 compared, 1 not yet rerun, 0 unreadable.** Every figure is read
from a `summary.json` on disk — the original run directory and its `_rerun3` twin — so nothing
in it is transcribed from a report. Sorted by |ΔCAGR|, with a per-row Sharpe-rank move and a
closing canon check.

Its own framing is worth keeping: *"This file does not amend
`MASTER_TABLE_ALL_STRATEGIES.md` or `WALKFORWARD_LEADERBOARD.md`; whether a delta is big enough
to restate the canon is a human call."* Those restatements have now been made, in place, in
both documents.

One note on reading its canon check. It marks Canon 1 (`mom_lowvol` is the best honest equity
row) **BROKEN** on a mechanical test — 12 rerun rows show a higher Sharpe. That test compares
against rows the master table already excludes from that claim: hindsight-pinned DMA cells
(`fixed_both_ma100`), and gold-blend rows, which are not equity books. `mom_lowvol` remains the
best *blind, unblended equity* row, unchanged at 28.89% / 1.438. The flag is the script being
literal, not a finding.

### `../backtest/RERUN_MANIFEST.md`

The work order the rerun executed: **~180 walk-forward jobs across 15 families**, each
reconstructed from the recorded `argv` of 197 run configs rather than from prose, and
cross-checked against every Reproduce block above. ML and torch studies are excluded as closed
verdicts.

---

## Conventions every report here obeys

- **CAGR is annualised on 365.25 calendar days; MaxDD is negative.** Both are enforced on read
  by `collect_all_metrics.py`, not trusted — three runs in the ML-allocator family used a
  252-day convention and are re-annualised with the published figure shown alongside.
- **Sortino and cost columns are deliberately absent from the master table.** Both changed
  definition on 2026-07-26 and the vintages cannot be mixed safely across files of different
  ages.
- **Blocks on different windows or universes are segregated**, not merged. A 22% on the
  all-market 2018-2026 panel is not comparable to a 22% on PIT 2017-2026.
- **Where a report's prose and an on-disk artefact disagree, the artefact wins** and the master
  table says so.
