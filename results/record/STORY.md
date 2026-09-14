# The Story

How this repo came to exist, what was tried, what fell over, and what is left standing.

This is the narrative version. Every claim below names the report it comes from, and every
number is quoted from a `results/*.md` or a `summary.json` on disk. If a number here and a
number in a report disagree, the report wins and this file is stale — say so.

> **Evidence boundary.** This narrative primarily describes retained legacy-v1
> artifacts. `_capatch` runs are narrow corporate-action diagnostics, not a complete
> stable-entity rebuild. The fixed 40% gold blend is a hindsight comparator; per-fold
> defensive-mix selection and fully nested equity-plus-mix selection are distinct
> experiments. Corrected publications are separately named `*_v2` outputs.

The two documents this narrative sits on top of are
[`results/record/MASTER_TABLE_ALL_STRATEGIES.md`](MASTER_TABLE_ALL_STRATEGIES.md) (every
strategy, one number each, with its posture) and
[`results/record/WALKFORWARD_LEADERBOARD.md`](WALKFORWARD_LEADERBOARD.md) (the blind program
and its running commentary). For an index of everything else, see
[`results/README.md`](../README.md).

---

## 1. Before: eight scattered projects

By mid-2026 the momentum work existed as separate piles on one laptop, each with its own data,
its own engine, its own cost assumptions and its own headline number.
[`results/record/provenance/SOURCES.md`](provenance/SOURCES.md) records nine rows, which are **seven distinct projects**
(the columbia tree contributes three rows — the project, its lost `shaktimaan` subfolder, and
its data stores) plus a fresh Dhan pull:

- **`~/Desktop/momentum scanners`** — the canonical OHLCV parquet and the scanner registry docs.
- **`~/Documents/Codex/…/momentum-continuation-scanner`** — 42 scanner, backtest and pipeline
  modules; the pattern-scanner engine.
- **`~/Desktop/Fable Does Momentum`** — FABLE-15, the five swing sleeves, SWING-X, EQ-STACK.
- **`~/Desktop/previous 2 years momentum/nifty500-screener`** — a full-stack FastAPI+React EOD
  screener with a PIT replay harness.
- **`~/columbia momentum`** — the Zohren DMN/TSMOM replication and the classical momentum
  stack, the most rigorous work of the set; plus `shaktimaan` (source lost, `.pyc` only) and the
  data stores.
- **github.com/manan0308/momentum-live** — the production rotation stack.
- **`~/Desktop/Hitpicks Strat`** — the V6 nine-point bull-score system.

Plus a fresh Dhan pull for eight index histories. Everything was **copied, never moved**, on
2026-07-26.

The problem was not that any one project was wrong. It was that they could not be compared.
Each had picked its own universe (some point-in-time, some today's watchlist), its own cost
model (some none at all), its own window, and its own definition of out-of-sample. Four
different headline CAGRs were in circulation — 45.8%, 42.7%, 32.9%, 35.0% — and none of them
could be checked against another.

Two families were deleted rather than archived, and the reasoning is in
[`results/record/provenance/DELETIONS.md`](provenance/DELETIONS.md): everything **futures/F&O** (the data was
roll-adjusted but not split-adjusted, every variant was out-of-sample negative, and the
strategy never got past paper) and the **fundamental/earnings-feed scanners** (15 rows that ran
against header-only stub CSVs and had never produced a single real signal). Both still exist
outside this repo; the paths are in that file.

The de-duplicated catalog in [`results/record/provenance/TAXONOMY.md`](provenance/TAXONOMY.md) came out at **184 unique
entries — 74 scanners, 42 strategies, 68 exit rules and overlays** (151 runnable, 32 spec-only,
1 archived). Older notes claim 230; that was the same material counted once per file that
mentioned it.

---

## 2. Fixing the ground first: the data validation program

Before any strategy was re-scored, the data underneath was audited. This turned out to matter
more than any strategy choice.

**The PIT Nifty-500 package, checked against raw NSE bhavcopies.**
[`results/record/provenance/pit_validation/REPORT.md`](provenance/pit_validation/REPORT.md) (2026-07-27) validated the
point-in-time membership ledger and its price layer against **26 raw bhavcopies** and 10
independent constituent snapshots. Membership came back **VALIDATED** — 100% trading-existence
match on 23 of 26 dates, 99.6-99.8% on the other three, Jaccard overlap 99.2-100% against the
snapshots, and the famous delistings land exactly where they should. Prices came back
**VALIDATED WITH CAVEATS**: back-adjustment is confirmed and the exact-match rate rises from
~66% in 2014 to 100% by 2026, but a spike scan found **37 one-day drops steeper than −45%, of
which 25 matched clean split or bonus ratios** — missed corporate actions, not returns.

**The repair, and the surprise inside it.**
[`results/record/provenance/pit_validation/PATCH_REPORT.md`](provenance/pit_validation/PATCH_REPORT.md) applied **49 of 50
candidate factors across 27 symbols** as a new non-mutating layer
(`nifty500_pit_patched.parquet`), removing **33 fake crash days and introducing none**. One
candidate (TATASTEEL) was refused after cross-checking the raw bhavcopy showed the apparent step
was a defect in the *reference* series, not in the PIT one.

The prediction going in was that repairing corporate actions would flatter momentum, because a
missed split prints as a huge fake crash. Half of that was right. `wf_rotate3` improved
(18.48% → **19.28%** CAGR, Sharpe 0.97 → 1.01) — but `wf_mom_lowvol`, the champion, got
slightly **worse** (28.89% → **28.41%**, Sharpe 1.44 → 1.42). The reason is that a missed
action does two opposite things at once: it injects a fake crash *and* it fabricates trailing
momentum that ranks the name into the book. Which effect dominates depends on the selector. The
repair was adopted because it is correct, not because it helped.

**Building a survivorship-free all-market panel.** The PIT package covers the Nifty 500 from
2014. [`results/record/provenance/all_market_pit/REPORT.md`](provenance/all_market_pit/REPORT.md) built a full-market
unadjusted point-in-time database from raw bhavcopies: **5,308,737 rows, 4,389 symbols, 2,610
sessions, 2016-01-01 → 2026-07-24**. The survivorship hole it closes is measurable — **566 of
1,890 symbols from 2016-2019 exist in it and have no file at all in `equities_csv`.**

[`results/record/provenance/all_market_adjusted/REPORT.md`](provenance/all_market_adjusted/REPORT.md) then produced the
back-adjusted companion: **707 corporate actions applied across 612 symbols, changing 579,776
rows.** Its honesty note is the important part — of 878 credible >40% one-day moves, 707 were
repaired and **171 remain unrepaired**, and *sub-40% actions such as a 1:2 bonus are entirely
invisible to the detector*. Its stated verdict: safe for cross-sectional momentum ranking, **not
safe for a price-level study of a single name.**

**Extending back to the beginning of the market.**
[`results/record/provenance/all_market_pit/EXTENSION_REPORT.md`](provenance/all_market_pit/EXTENSION_REPORT.md) pushed the
panel back to **1994-11-03**, NSE's equity-market opening — 11,014,580 rows over 7,842 sessions,
with **1,334 further corporate actions** applied for 1994-2015. It verified that the 2016+ rows
were preserved byte-identical, that 12 of 12 spot-checked closes match a freshly re-downloaded
independent NSE archive, and that the 2003-2015 overlap against `equities_csv` agrees to a
median **99.97% unadjusted / 100.00% adjusted**.

It also measured what the old era actually looks like: **57.7% of the 1995-2010 tradable
universe — 1,636 of 2,836 symbols — never appears in 2016+ data at all.** Any backtest of that
era on a modern symbol list is not slightly optimistic; it is measuring a different market.

(The raw bhavcopies are an input, not an artefact. They are archived as
`data/bhavcopies_1994_2026.tar.zst` — 5,238 daily files; unpack before a from-scratch rebuild.)

**One more layer**, for completeness:
[`results/record/provenance/amfi_mcap/REPORT.md`](provenance/amfi_mcap/REPORT.md) joined AMFI's official semi-annual
large/mid/small-cap classification (18 half-year periods, 2017H2-2026H1) to the price database
with a no-lookahead effective-date convention. AMFI's own stated band agrees with the
rank-derived band on **100% of 91,681 rows**.

**Everything in this chapter checked the panel against itself.** None of it could tell whether
the corporate-action *factors* were right, because nothing had compared them to the ratios the
exchange actually published. That audit came later and is §10 — read it before trusting any
repair claim made here.

---

## 3. The blind walk-forward program

With the data trusted, the central question could finally be asked in one form for every
strategy: **what does this rule earn when nobody is allowed to know how the window ends?**

The protocol, identical for every row on the leaderboard:

```
train                    test        train                    test
[2014 ............ 2016][2017]       [2014 ............ 2017][2018]     …
 expanding                12m         expanding                12m
```

Point-in-time Nifty-500 membership with delisted names kept, a ≥ ₹1 cr / 63-day turnover floor,
an expanding train window from 2014-01-01, **ten 12-month blind folds from 2017-01-02 to
2026-07-24**, parameters locked by the best *train* Sharpe before each window opens, Groww
itemised delivery costs plus 5 bps slippage, ₹10 lakh of capital.

**And the bar, stated once.** Over that window NIFTY500 buy-and-hold returned **13.21% CAGR /
0.86 Sharpe / −38.3% MaxDD**, NIFTY_MIDCAP150 **17.70% / 1.03**, and — the number that matters
most — the buyable momentum index fund **NIFTY500_MOM50_TRI 20.16% / 1.01**. Of the 55 blind
rows in the master table, **six beat that last one on both CAGR and Sharpe, and two of the six
are hindsight-flavoured.** That is the honest competitive context for everything here.

The leaderboard's original verdict was blunt: *"No strategy in this repo beat mid-cap beta on a
risk-adjusted basis."* That was later overturned — but, revealingly, **not by a stock-selection
idea.** More on that below.

---

## 4. What fell

> ### ✅ Rerun closed — 2026-08-02
>
> **The full rerun on the round-3 repaired panel is done: 170 of 171 manifest jobs compared,
> 0 unreadable, every figure machine-read from `summary.json` rather than transcribed
> ([`results/record/RERUN_DELTAS.md`](RERUN_DELTAS.md)).** What it found:
>
> **The canon held.** Every PIT Nifty-500 row re-ran **bit-identical** — `mom_lowvol` 28.89%
> / 1.438, `wf_rotate3` 18.48% / 0.971, `wf_gold_overlay` 16.96% / 1.221,
> `blend_momlowvol_gold40` 25.24% / 1.769. The repair rewrote the all-market panel; the PIT
> package is a frozen validated snapshot and it does not reach it. **Everything in this
> chapter and §5 through §9 stands as written.**
>
> **The all-market rows all moved, and rotation moved most.** Rotation on the all-market
> bands gained **+4.65, +5.30 and +1.41 points** at top-500 / 750 / 1000, landing at
> **21.98% / 21.44% / 21.81%** — flat across a universe that doubles. That sharpens the
> width-is-not-a-lever finding rather than overturning it (§8, law 8), and it is restated in
> the master table §2b and the leaderboard's widening section.
>
> **The deltas run both ways**, which is the evidence the repair is a correction rather than
> a flattering one: CSMOM top-750 **lost 3.08 points** and RAM-15 top-500 **lost 1.31**.
>
> **Two caveats survive.** The era study (§7) was **not in the rerun's scope** and its
> 2000-2016 figures are still pre-round-3 — it reads the deep history where the repair is
> thinnest, so treat it as the least settled chapter here. And `wf_leap_voltarget` is the
> single job not re-run (fixed output directory; the idea it tests was rejected anyway).

Running every published headline through one protocol did most of its damage in a single pass.
These are the individual before/after contrasts, each stated in its own report; the master
table's red-flag appendix is the canonical list of what must never be quoted again.

| Strategy | Published | Blind | Why the published number was wrong |
|---|---:|---:|---|
| Keep-Winners Rotation 7/3 | 45.78% | **18.48%** | Top-700 proxy universe, artefacts gitignored upstream, an earlier confirmed lookahead bug |
| Bull-Score / Hitpicks V6 | 32.9% / 27.2% | **4.61%** | Hand-curated universe; the 27.2% engine port ran the current watchlist, not PIT |
| FABLE-15 | 42.7% full period | **19.05%** | Full-period in-sample; its own OOS was 12.1%, which *lost* to its 14.9% benchmark |
| EQ-STACK | 35.0% | **16.66%** | In-sample on a different panel and window |
| SWING-X | 32.5% | **3.47%** | Full-period in-sample; no OOS curve was ever exported |
| FABLE breakout sleeve | +16.4% (own OOS) | **−1.57%** | One favourable 2.5-year window |
| FABLE VCP sleeve | 11.8% full period (TAXONOMY); 26.8% IS / −8.4% on fable's own split | **0.45%** | This is the sleeve EQ-STACK allocates 30% to |
| DMN (LSTM) | gross Sharpe 1.83 | net-negative | An **rf = 0 artefact**; the columbia AUDIT says drop the framing entirely |
| DMA ladder | ~1.9-2.1 Sharpe | **0.95** | Best-of-ten moving averages fitted to two crashes |
| Taylor pullback | 77.4% (external) | **8.55%** | Does not reproduce at any realistic cost |
| Regime crash hedge | 26.66% / 1.33 | **17.03% / 0.93** | Full-period single best combo |
| Winner Trail | 27.93% / 1.27 | **17.91% / 0.92** | Chosen 10/10 folds by train Sharpe and lost anyway |

Not everything moved down. Two numbers were revised *upward* once the protocol was fixed: naive
momentum had been recorded at 5.22% CAGR, which turned out to be a truncated 2022-2026 window
rather than a verdict — on the correct protocol it is **21.10%**. And FABLE's stage2 sleeve,
the worst of six on its own OOS split at −4.2%, is the only one of the six that behaves like a
real effect blind, at **+6.47% / 0.70** — it even beats its own hindsight reference.

The single largest driver of all of this is not strategy design. **The same 20-day breakout
earns 42.5% on the union of past and present index members and 15.0% point-in-time.** That
27.5-point gap *is* survivorship bias, measured.

---

## 5. The ML campaign: eight experiments, no robust win

> **2026-08-12 clean G15 addendum:** a constrained anchored-residual challenger tested ridge,
> logistic and histogram gradient boosting around a 60/40 Top-1,000 low-volatility
> momentum/gold anchor. The designated ridge primary lost to static allocation on
> Sharpe, while the inspected logistic variant did not beat a simple 12-month
> equity-versus-gold momentum rule. The ML verdict remains rejection. See
> [`../reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](../reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md).
> On the clean G15 Top-1,000 sleeve, the simple rule returned **23.3946% / 1.57943 /
> −22.7918%**, logistic **23.5933% / 1.57911 / −28.1403%**, static 60/40
> **21.9178% / 1.57499 / −25.4716%**, and designated ridge **23.0101% /
> 1.56036 / −28.1403%**. Logistic lost to static at the 50-bps stress. This is
> research-selected 2017-2026 evidence, never an untouched holdout.
>
> All ML families were re-executed through 2026-07-24 and their focused suites passed.
> Only the anchored challenger publishes a strict-v2 artifact; the other refreshed output
> mirrors retain legacy-shaped contracts and remain rerun evidence rather than finalized-v2
> strategy publications. The rerun did not change the rejection verdict.

The original seven learned-model studies each had their own test suite, fold discipline and
— crucially — **mechanical control** reported alongside it. Every one lost to that control.
The eighth constrained challenger did the same: its designated primary lost to static, and
the best inspected ML variant did not beat the simple timing rule. The interesting part is
that they failed in different ways.

**1. The stock ranker, v1** ([`results/reports/ML_RANKER_REPORT.md`](../reports/ML_RANKER_REPORT.md)) — a
gradient-boosted cross-sectional ranker on ~328k stock-dates. Its verdict line is *"On signal,
decisively yes. On money, no."* The model's information coefficient was genuinely better than
the feature it was built from — **IC 0.0571 (t = 5.76), positive in 10 of 10 years**, against
12-1 momentum's 0.0437 (t = 2.96). It still lost: **21.37%** against the control's **24.75%**.
Gross of costs the two were nearly tied (26.20% vs 26.99%); the gap is **turnover**, 9.85×/yr
against 3.92×/yr. The model ranked the cross-section better and did not rank the top twenty
names better.

**2. The ranker, v2** ([`results/reports/ML_RANKER_V2_REPORT.md`](../reports/ML_RANKER_V2_REPORT.md)) — the
repair attempt. Loss functions were rewritten to target the top of the book, which is where a
20-name portfolio actually lives. They backfired spectacularly: LambdaRank@20 returned **6.66%
CAGR at −83.0% drawdown with a negative IC**, and the top-decile classifier **8.59% at −80.4%**.
*"Training the loss on the top of the book made the top of the book worse."* A holding buffer
was added to cut turnover, and it worked — for the control. The winning "ranker" in that study
is the plain 12-1 momentum control plus a 60-day buffer, with no learned model in it at all.
*"The repair written for the model was collected by the feature."*

**3. The low-vol champion that is not an edge.** The highest CAGR row in the entire repo,
`wf_ml_ranker_v2_lowvol` at **33.44% / 1.45**, comes out of this family — and the master table
tables it with a warning rather than a crown. Its protocol is clean (94 test pins pass, the
screen is causal, it survives a 25 bps stress at 31.57%), but it is the **argmax over 36 books
scored on the blind window**, produced by the objective with the *most negative IC in the study*
(−0.017), and the **mechanical control in the same pool returns 29.90% / 1.388 at lower
turnover.** Read it as "low-vol pool plus eight-name concentration", not as an edge.

**4. The DMN as a position sizer**
([`results/reports/DMN_STOCK_REPORT.md`](../reports/DMN_STOCK_REPORT.md)) — an LSTM trained end-to-end on
a Sharpe-ratio loss, deciding how much of each name in a fixed 30-name book to hold. This is
the one partial win: it beats its own equal-weight control on the identical names, **19.97% vs
17.81%, in 9 of 10 years** — the first mechanical-control win any model here has scored. Then it
loses to something trivial. Mechanically concentrating the same book from 30 names to 8, with no
model at all, returns **27.55%**, and the DMN loses to that **in 10 years out of 10**. Its sizing
IC is 0.034 (t = 1.84), not a signal you would act on. The diagnosis is unusually specific: in
exactly the five folds where early stopping fired at epoch 0, the network was still at its
untrained uniform initialisation. *"Five folds out of ten, it is uniform weighting with extra
steps."*

**5. The sleeve allocator** ([`results/reports/ML_ALLOCATOR_REPORT.md`](../reports/ML_ALLOCATOR_REPORT.md))
— a Momentum Transformer allocating across nine of our own strategy sleeves. It lost to a static
60/40 blend on Sharpe, alpha and CAGR, at every cost level, for every architecture, under every
seed: **17.20% / 1.362** against the static blend's **23.28% / 1.462**. The interpretability work
is what makes this conclusive rather than merely negative: attention was **uniform to within
0.3% across 63 lags**, and no feature moved Sharpe by more than 1.5%. And it missed the one
decision in the window that mattered — through a **+71.8% year for gold in 2025**, the model
held gold at an 11.6% average weight, essentially equal weight. *"The model watched it happen
and did not move."*

**6. The allocator without gold**
([`results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md`](../reports/ML_ALLOCATOR_NOGOLD_REPORT.md)) — the same
machinery on six correlated equity sleeves, to see whether the structure was there and gold was
just drowning it out. It was not. Every architecture fell below equal weight at 50 bps, and the
decomposition is damning: the Spearman correlation between allocated share and realised sleeve
Sharpe is **−0.83, −0.94 and −0.60** — all three architectures systematically overweighted the
worst sleeve and underweighted the best. Whatever marginal edge existed was a cash-timing
artefact reproducible by a constant 84% exposure. The architecture ladder also ran backwards:
linear (13 parameters) beat the LSTM (1,937) beat the transformer (4,097). *"It learned one
thing: sometimes hold less. It learned nothing about which to hold."*

**7. The mix timer** ([`results/reports/ML_MIX_TIMER_REPORT.md`](../reports/ML_MIX_TIMER_REPORT.md)) — the
best-performing of the three allocators at **23.39% / 1.48**, and the only one that clears
midcap on its own window. It still fails its own test. Three independent diagnostics agree: a
**frozen-tilt control — the model's average tilt held constant, with no timing at all — beat the
live model 6 times out of 6**; shuffling the tilt ordering put the real sequence at the 22nd to
59th percentile of 200 random reorderings; and the two linear models never once hit their ±15pp
clip in 80 months. *"That is not a story about model capacity; it is evidence that the
mix-timing decision, at monthly frequency on this asset set, is a constant."*

**The common thread.** Every ML study here was beaten by a simpler, mechanical, hindsight-free
control running through the identical engine, cost model and blind window — and in every case
the report built that control itself rather than letting the model's number stand alone. The
summary in the master table is fair: **learned models rank slightly better than momentum and
size worse than equal weight.** The ranking is where the little edge lives; the sizing is where
it dies.

---

## 6. The research leaps

Six studies that were not incremental — each took a specific idea from the literature or the
rulebook and tested it to destruction.

**CAGR-first selection** ([`results/reports/LEAP_CAGRFIRST_REPORT.md`](../reports/LEAP_CAGRFIRST_REPORT.md)).
The house protocol selects on train Sharpe. What if it selected on CAGR, with wider grids, a
concentration axis, a skip-month axis and a cash-yield fix? Answer: *"Every single thing this
study did to give the walk-forward more freedom made the blind result worse. The best portfolio
in it has no free parameters at all."* CAGR-first selection returned 20.61% / 0.80 against plain
Sharpe selection's 24.12% / 1.08 on the identical grid. The best row in the whole study is the
**pinned** 12-1 top-20 book plus 40% gold, at 22.54% / 1.43 / −26.9%.

**Fast reversion** ([`results/reports/LEAP_FASTREV_REPORT.md`](../reports/LEAP_FASTREV_REPORT.md)). The
Zohren thesis that slow trend and fast reversal coexist and can be blended, tested literally at
the stock level. Given the freedom to allocate nothing to the fast sleeve, the walk-forward
allocated nothing **in all ten blind folds** — the blend reproduces the rotation baseline bit
for bit (18.4843%, max relative difference 0.0e+00). The arithmetic underneath is the lesson:
being genuinely faster is worth **1.27 points of gross CAGR and costs 6.78 points of friction.**
*"The speed premium is real and is roughly one fifth of its price."*

**Vol targeting** ([`results/reports/LEAP_VOLTARGET_REPORT.md`](../reports/LEAP_VOLTARGET_REPORT.md)).
Unpinning total exposure via vol-targeted leverage on the champion blend, exactly as briefed.
It loses on every axis at once: **22.30% / 1.52 / −23.7% unlevered becomes 19.58% / 1.37 /
−26.4%** — worse return *and* worse drawdown. The COVID trace explains why: exposure went into
the crash at **1.61×**, stayed above 1.0 through both worst weeks, and hit its 0.50 floor on
2020-04-03, eleven days *after* the bottom. *"Leverage arrived exactly when it should not have…
That is sell-low-buy-high implemented as a rule."*

**The classical overlays**
([`results/reports/CLASSICAL_OVERLAYS_REPORT.md`](../reports/CLASSICAL_OVERLAYS_REPORT.md)). TSMOM, the
intermediate blend, MACD, the DMA ladder, the sector+regime final stack and EQ-STACK, all blind,
on two different base books. *"Six blind tests, six losses."* TSMOM at **11.20%** loses to the
index it dilutes, holding a median 243 names — a momentum-tilted index fund. MACD only clears
the index once its book shrinks to ~52 names, which makes the clip *"a book-width knob wearing a
signal's clothes."* The final stack is the worst row anywhere: **14.01% / 0.80 / −57.3%**, ten
points of CAGR *and* ten points of drawdown worse than doing nothing. The one component that
survived was the gold+gilt diversifier — *"the one overlay that keeps working is the one with no
signal in it."*

**The changepoint throttle**
([`results/reports/CPD_THROTTLE_REPORT.md`](../reports/CPD_THROTTLE_REPORT.md)). The changepoint detector
carries real information — it fired on 2020-03-06 through 2020-03-25, catching COVID to the
week. So: turn it into an exposure throttle, with hysteresis and a minimum dwell time to fix the
whipsaw. The cure worked (switches fell from 255 to 46; the naive version's 6.49% / −53.8%
became 19.46% / −29.1%). The throttle still does not beat a constant-exposure sizing control on
either book, under either selection metric, signed or unsigned: **not one of the eight blind
rows in the study beats its own control by as much as one standard error.** The overlay friction
alone is **48 bps/yr** — 46 switches at 0.5 units of exposure and 20 bps per unit moved — which
is more than half the margin by which the throttled book trails the unthrottled one. And the
deeper defect is not fixable by tuning: *"the sign is exactly as lagged as the severity,"* so
the detector reports the move that already happened, which at turning points is the opposite of
the one coming. *"Conditional means are not a strategy. No further variants of this idea are
worth running."*

**Allocation vs. signal** ([`results/reports/EVENT_ALLOC_REPORT.md`](../reports/EVENT_ALLOC_REPORT.md)).
The previous report had accused FABLE's allocation rule — rank the day's setups by 126-day
momentum, take the top 10 — of sinking its swing sleeves. This study froze each sleeve's signal
and walked the *book construction* forward instead. The accusation was wrong in an instructive
way. For the breakout sleeve the culprit is **slot count, not ranking**: the sleeve generates
34,731 plans at a profit factor of 1.241 and would need ~387 concurrent positions to express
them; at 10 slots it captures **2.6%**. Momentum-ranking actually beats first-in-first-out and
random controls in 6 of 6 matched cells. *"There is no book here to evaluate."* For stage2 the
ranking rule genuinely is adverse (worth ~1.5pp), but the sleeve was never broken — it is
already right-sized at ~11 concurrent positions, and honest blind allocation search improves it
from 6.47% to **7.73%**.

**Upgrading the champion**
([`results/reports/CHAMPION_UPGRADES_REPORT.md`](../reports/CHAMPION_UPGRADES_REPORT.md)). Two upgrades to
`mom_lowvol`, both walked forward blind. A **holding buffer** to cut turnover: blind selection
chose the no-buffer point in **8 of 10 folds**, and the two folds that did take one lost money
both times (mean −0.86 pp, t = −1.18). Turnover fell 36% and CAGR fell with it — what the buffer
saves in cost it more than loses in stale holdings. A **four-asset blend** adding silver and
gilts to gold: blind selection funded them in exactly **1 of 10 folds**, and it cost money
there. Gold-only beats the four-asset menu. *"Adaptivity bought variance, not edge."*

The same study supplied useful support for gold as a defensive sleeve: with the
equity book frozen, per-fold train Sharpe converged on 40% gold in six consecutive
folds. That does **not** retroactively make the published fixed-40 blend blind, and
it does not answer the fully nested question where equity parameters and the
defensive mix are selected jointly inside every fold.

**The G16 joint test now answers that question—and rejects the fixed-40 story.** On the
final canonical Top-500 panel, the continuously executed nested book returned **20.4612%
CAGR / 1.1512 Sharpe / −42.9537% MaxDD** from 2012-01-02 through 2026-07-24.
Fourteen of 15 folds selected 0% gold; only the partial 2026 fold selected 20%.
The 2020-07-01 onward subslice was stronger at **31.1449% / 1.5269 / −25.9248%**,
but that inspected subslice is descriptive. The full result is fold-causal and
research-selected, not untouched. See
[`results/reports/CHAMPION_NESTED_G16_REPORT.md`](../reports/CHAMPION_NESTED_G16_REPORT.md).

---

## 7. The era study, and the inversion

Every blind number above is earned on 2017-2026 — one regime, one crash, one recovery. With the
all-market panel now extended back to 1994, the obvious question became answerable: **do these
rules work in a decade nobody fitted them on?**

[`results/reports/ERA_STUDY_1999_2016.md`](../reports/ERA_STUDY_1999_2016.md) ran the validated champions
over **2000-01-01 → 2016-12-31** — the dot-com bust, the 2004 election crash, 2008, the 2013
taper — with **every parameter pinned at the value its own published walk-forward had already
selected**. Nothing was tuned.

> ⚠ **This chapter is still pre-round-3.** The era study was outside the rerun's scope, so
> every figure below predates the round-2/3 corporate-action repair. It is also the chapter
> where that matters most: the repair is thinnest in exactly this window — 74.0% of credible
> >40% moves in the 2000s are unrepaired against 14.0% in the 2010s — and the study's own
> residual-move sensitivity is the only evidence that the gap does not bite. Read the
> direction of the finding, not the decimals.

**The rank order inverts.**

| Strategy | 2000-2016 | 2017-2026 | Δ CAGR |
|---|---:|---:|---:|
| Keep-Winners Rotation 40/5/10 | **22.46% / 0.97** | 18.48% / 0.97 | **+4.0** |
| Rotation + 40% gold | 19.53% / 0.99 | 16.96% / 1.22 | +2.6 |
| `mom_lowvol`, top 8 | 14.23% / 0.67 | 28.89% / 1.44 | −14.7 |
| 12-1 momentum, top 20 | 11.88% / 0.53 | 24.12% / 1.08 | −12.2 |
| *NIFTY 500 buy & hold* | *10.44% / 0.54* | *13.21% / 0.86* | — |

The two strategies this repo ranked highest are the two that fail. 12-1 momentum beat the index
by a point and a half of CAGR **for a slightly worse Sharpe**. `mom_lowvol` retains less than
half of what makes it the best modern row. And **Keep-Winners Rotation — the rule sold as mere
risk control — is the only one that wins in both decades, having earned *more* on unseen history
(22.46%) than on the window it was built in (18.48%).** That is the opposite of what a
curve-fitted rule does when it meets new data.

Two caveats keep this honest, both from the report itself. **The ranking is not robust to the
liquidity gate**: loosen the floor from ₹1.0 cr to ₹0.25 cr and 12-1 momentum and `mom_lowvol`
swap places. What survives both floors is that **rotation finishes first at both** and that both
momentum sleeves land far below their modern numbers either way. And **every drawdown number in
this repo is too small**: the worst across the three equity strategies is **−77.5% here against
−47.1% over 2017-2026**, and rotation's celebrated −37.6% becomes **−69.6%** when it meets a real
bear market. 2017-2026 simply does not contain a drawdown large enough to size these strategies
against.

The report also does the work of not letting itself off the hook on data quality. The
corporate-action repair is far thinner in exactly this era — **74.0% of credible >40% moves in
the 2000s are unrepaired, against 14.0% in the 2010s.** So the study re-ran everything standing
aside for 21 sessions after *every* residual >40% move, 3,982 events, whatever the cause. **No
strategy moved by more than 0.14 points of CAGR.** The reason is not that the moves are rare —
they are dense — but that only **77 of the 3,982 (1.93%) happened while the name was actually
eligible to be bought.** The liquidity floor screens out the other 98.1% before any book can see
them.

---

## 8. The recurring laws

Nine patterns showed up in study after study, in families that had nothing else in common.

**1. Searching buys nothing, and often costs.** The plain rule with no search beat every
embellishment and beat the searched version of itself (`WALKFORWARD_LEADERBOARD`, momentum-live
addendum). Handing the pinned 12-1 config to a walk-forward search made it worse in every
objective (`LEAP_CAGRFIRST`). The best portfolio in the CAGR-first study has zero free
parameters. Six of the top rows in the master table are pinned priors.

**2. A good cell in a grid is not the same thing as a protocol that can find it.** Named
explicitly in `SWING_METHODS_BLIND_REPORT` as the third independent occurrence of one pattern.
Swing method 7 contains a 24.35% cell and blind selection retrieves **6.22%**. The DMA ladder
contains a 1.26-Sharpe cell (`both, MA100`) and blind selection finds 0.95. The winner-trail
contains 27.93% and blind selection finds 17.91%. The master table's own summary is that this
gap **"is the single largest source of lost return in this repo — larger than any difference
between the strategies themselves."**

**3. The friction wall.** Turnover has a price, and it is usually higher than the signal that
bought it. Fast reversion: 51.2× annual turnover, 10.5%/yr of friction, a 1.27-point gross
premium. The ML ranker: a better IC than its feature, erased by 9.85× against 3.92× turnover.
Fresh Breakout: gross-positive and **−10.69% net** over ~1,300 trades. The wall is real — but it
is not a universal excuse, and one report checked: for the seven swing methods, Groww+5bps and a
flat 0.2%/side differ by at most **0.32 points of CAGR**. *"Whatever is wrong with these
methods, friction is not it."*

**4. Capture ratio.** Defined in `EVENT_ALLOC_REPORT`: *"It is the capture ratio, not the profit
factor gap, that says whether the book is a fair reading of the signals."* A signal with a 1.241
profit factor over 34,731 plans is worthless in a 10-slot book that can only express 2.6% of
them. Signal quality and book results are different measurements, and 91-97% of the FABLE
breakout, pullback and SWING-X candidates never got a slot at all.

**5. Regime-timing lag.** Every overlay that decides *when* to be invested has now failed blind,
and they failed the same way: *"train-Sharpe selection over an expanding window systematically
buys market-timing insurance that does not pay — the premium is diluted across many quiet
training years while the rare payoff is fully counted."* The mechanism is lag. The changepoint
detector's sign is exactly as lagged as its severity, so it reports the move that already
happened. Vol targeting levered into COVID at 1.61× and de-levered eleven days after the bottom.
The regime stack fired in six years and helped in one. *"Covid is caught late and left late."*

**6. Diversification, not alpha — and the distinction is the whole story.** The one thing that
kept working has no signal in it: a **constant** weight in an uncorrelated asset, tested four
independent ways and winning all four. It never adds return — adding gold to FABLE-15 is
monotonically *negative* in CAGR across 0-50% — it buys drawdown reduction. The honest claim is
not "we found an edge" but *"over 2017-2026, Indian gold was an equity-grade asset uncorrelated
with Indian equities, and any book that ignored it was leaving free risk reduction on the
table."* No walk-forward can test whether that continues; the whole window is one regime for the
diversifying asset.

**7. The ranking signal barely matters.** Naive momentum, CSMOM, RAM-15 and rotation land
between **0.92 and 0.97 blind Sharpe and 18.5-21.1% CAGR despite completely different scores.**
What separates strategies is drawdown control, not cleverness in the score. *"The complicated
momentum score is not what earns the return."*

**8. Width is safe for a ranker and dangerous for a queue.** Widening the universe has no
reliable sign across ranked books — on the repaired panel it helps naive momentum at top-750
(+3.98) and destroys it at top-1000 (−7.92), costs CSMOM 5.71 points and RAM-15 3.92, and gains
Bull-Score 4.43. The one clean effect is on the *event-mode* Donchian queue, which goes from
−6.73% to −20.07%. *"Widening the universe is a bet on your filter, not on the names you have
added."*

**The round-3 rerun sharpened this law rather than disturbing it.** Rotation — the rule that
keeps its incumbents rather than re-ranking the whole cross-section — now reads **21.98% /
21.44% / 21.81%** at top-500 / 750 / 1000: half a point of spread across a universe that
doubles, at a Sharpe of 0.98-1.03 throughout. Its round-1 jaggedness (17.34 / 16.14 / 20.40)
was corporate-action noise. And the band-alone test, which had one exception on dirty data, is
now unanimous: **no added band, traded on its own, beats its own family's top-500 control.** A
filter that declines names is indifferent to how many it is offered; a queue that cannot
decline anything is not.

**9. Universe honesty dominates everything else.** Stated last because it outranks all of them.
The same rule earns 42.5% on the biased universe and 15.0% point-in-time. Any figure not
labelled PIT is inflated, and several used to be on the front page of this repo.

---

## 9. Where it landed

**The one-decade champion.** `mom_lowvol` — 12-1 momentum inside the low-volatility half, top
8 — is the best honest equity book in the repo at **28.89% CAGR / 1.44 Sharpe / −35.6% MaxDD**
blind (**28.41% / 1.42** on the corporate-action-repaired panel, which is the correct current
figure). It is also the one case in the whole program where the blind number *exceeded* the
in-sample one. Adding a fixed 40% gold weight gives **25.24% / 1.77 / −24.6%**
(`blend_momlowvol_gold40`) — the highest Sharpe and smallest drawdown comparator
in the legacy table, but a hindsight-weak fixed mix rather than fully nested blind evidence.

**The two-decade survivor.** Keep-Winners Rotation 7/3 at **18.48% / 0.97** blind (**19.28% /
1.01** CA-repaired) is not the best modern row. It is the only rule that won in **both** decades,
and it earned more in the one it was not built on. Over 2000-2016 it returned **22.46% / 0.97**
against the index's 10.44% / 0.54. If you have to pick one rule to carry into a decade that has
not happened yet, the evidence points here and not at the top of the modern table.

**Coverage.** Of the 42 catalog strategies, one is archived (Shaktimaan — source lost, and no
number is claimed for it), leaving 41 that could carry a blind number. **34 are blind-tested, 5
are justified skips and 2 are covered by decomposition. Zero are open.**

**All of the above survived the round-3 rerun unchanged** — see the banner at the head of §4.
Every PIT row is bit-identical after two further rounds of corporate-action repair, which is
the strongest statement available that this canon is about the strategies and not about the
data vintage. The all-market rows did move, and rotation moved up; the record is
[`results/record/RERUN_DELTAS.md`](RERUN_DELTAS.md).

**What is still true after all of it.** Every overlay that tries to *time* exposure has been
tested and lost — the DMA ladder, the final stack, the regime stack, the breadth switch, the
winner trail, the anti-chase screens, vol targeting, the changepoint throttle and the four
weighting overlays. Eleven blind tests, eleven losses. The one overlay that keeps working is the
one with no signal in it. Learned models rank slightly better than momentum and size worse than
equal weight. And a buyable momentum index fund did 20.16% at 1.01 Sharpe over the same window,
which most of this does not clear.

---

## 10. The audit against the exchange's own records

Everything in §2 checked the panel against *itself* and against raw bhavcopies — internal
consistency, byte-identical preservation, spot-checks against a fresh archive download. What it
could not do was ask an outside authority whether the repairs were **right**. The corporate-action
repair inferred its factors from the size of the price move; nothing had ever compared those
inferences to the ratios the exchange actually published.

That comparison is [`data/94-26 backtest data/qc/QC_REPORT.md`](../../data/94-26%20backtest%20data/qc/QC_REPORT.md),
and it is the most consequential piece of work in the repo since the blind program itself.

### The discovery that made it possible

NSE publishes its entire corporate-actions history through one API call. The pull returned
**43,044 records** covering ex-dates **1995-01-04 → 2026-08-31** — dividends, bonuses, splits,
rights, buybacks, mergers, AGMs. Of these, **1,399 Bonus + Split/Face-Value rows** are the
directly relevant truth set, of which **1,389 parsed** into a price divisor.

The catch, and it governs every number below: **the bonus/split feed is empty before 2006 and
still partial through 2006.** It carries **8** Bonus + Split rows for the whole of 1995-2005,
against 50-130 per year from 2007 onward — while the panel's own repairs place **811** in that
same window. The old feed is not thin, it is *absent*. A 1998 repair scoring "no official
counterpart" tells you nothing about the repair. Every precision figure is therefore reported
twice: full period, and restricted to the **corroborable window (ex-date ≥ 2007-01-01)**, which
is the only one that supports a conclusion.

### Were the repairs right?

Of the **1,160** repairs NSE's feed is capable of judging, **77.0% match an official bonus or
split exactly on date and factor, and 81.0% are corroborated by some official action.** Across
the full period the exact-match rate is 46.1% — and the gap is the pre-2007 blackout, not bad
repairs. Restricted to mainboard non-ETF instruments the two usable eras agree almost exactly:
88.7% exact for 2007-2015, 88.0% for 2016-2026.

**1,004 repairs have no official counterpart**, and nearly all of them have an explanation:
805 fall in the pre-2006 blackout, 84 are SME-platform series and 65 are ETF unit splits —
neither of which NSE's mainboard equity feed covers — and 23 land in the 2006 ramp-up year.
**That leaves 27 repairs (1.3% of 2,041) uncorroborated with no coverage-gap explanation.**
Those are the genuine false-repair candidates, and the report enumerates all 27 by name.

Spot-checking them showed both outcomes are present. TIPSINDLTD's factor-10 repair matches a
real 10:1 face-value split and GUJGASLTD's factor-5 a real ₹10 → ₹2 split — NSE's feed simply
has no row for either. **JETAIRWAYS is the opposite case, and it is the one confirmed phantom.**
On 2019-06-20 the airline — in insolvency proceedings — printed **+89.9%**, and the pipeline
read that upward move as a *reverse* split, applying a factor of 0.5 and multiplying every
earlier price in its history. It is the only repair in the whole set with a factor below 1.

### What was missed, and the mechanism behind it

Recall is the harder question, and it produced the finding that drove the round-2 repair.

Of **1,332** official actions inside the panel's coverage, **908 were repaired at the official
factor — 68.2%.** Restricted to the >40% moves the detector was actually built to see: **82.1%.**
The report is blunt that this is not a pass: *"That is below 95%, so it is a finding, not a
pass"* — and enumerates every miss.

One methodological note is load-bearing rather than decorative: **110 of those actions are
reachable only by ISIN**, because NSE's feed reports the issuer's *current* ticker. Infosys's
2006 bonus arrives tagged INFY while the panel of that era holds INFOSYSTCH. Keying on ticker
alone would have dropped them from the denominator and flattered recall.

The misses decompose into **80 true pipeline defects** (the panel printed a move of the exact
size the exchange published, and no repair was applied), 39 repaired at the wrong factor, 60
composite events no single clean ratio describes, and 19 where there was nothing to repair.

Then the report finds the mechanism, and it is elegant. The pipeline only ever emits one of
**17 whitelisted factors**, and the largest deviation it ever tolerated between a raw price
ratio and the factor it snapped to is **8.6%**. Eleven of the 80 defects have an official ratio
that is not on the whitelist at all — bonus 3:4, bonus 5:2, bonus 4:5. The other 69 have a
whitelisted ratio but an ex-date close more than 8.6% away from theoretical, and *"a striking
number land near exactly 10%: ASTRAZEN, KEI, GEMINI and IVC all print a ratio of ~4.545, which
is 5 / 1.1."*

**That is the signature of a stock closing at its upper price band on a heavily-bid split
ex-date** — not of a different corporate action. A 5:1 split on a stock bid to its +10% circuit
prints as a 4.55 divisor, misses the snap tolerance, and the repair silently never happens.

The report also refuses to let its own headline sound more precise than it is. The defect count
moves sharply with the comparison tolerance: **80 at ±10%, 10 at ±5%, 5 at ±3%.** Its stated
reading is the mechanism, not the number: *"the pipeline infers the factor from the price move
alone, so it fails precisely when the ex-date close is bid away from the theoretical price."*

### Round 2: stop inferring, start reading

The fix follows directly. Seed the factor from the exchange's published ratio and use the price
move only to confirm it — *"the official feed carries the correct ratio for every one of these."*

Round 2 applied **125 fixes**: 80 actions round 1 missed outright, 44 repaired at the wrong
factor, and **1 spurious repair removed — the JETAIRWAYS phantom.** Three official actions were
*refused* because the panel's move disagrees with the published ratio by more than 25%: where
the tape and the feed tell different stories, neither is assumed right. Residual suspect days
above 45% in the 2016+ era fell from 171 to 123.

Both rounds compose into **2,120 applied repairs**, and — as with the round-1 repair in §2 — the
justification is correctness, not improvement. It does happen to improve things: the one row
re-run so far, rotation on the all-market top-500 band, moved from 17.34% / 0.844 to 19.31% /
0.923. That is a single non-canon row, and it is the clearest evidence available that the full
rerun will move numbers.

### The dividend check, and the two false repairs it found

A share-count adjustment cannot remove cash, so **every dividend in the history survives in both
panels as an uncompensated one-day drop.** The obvious risk: has a big enough dividend ever been
mistaken for a split?

**25,123 dividend events** were parsed, **22,315** joined to a panel close. Cross-referencing all
2,120 repairs against every ex-date yielding more than 10% gives **2 collisions, and both are
false repairs**:

- **SWELECTES, 2012-07-17** — ₹123 per share after selling its UPS business to Legrand, a 43.5%
  yield, a −48.0% ex-date move, repaired at factor 2.
- **STAR, 2013-12-19** — ₹500 per share out of the Agila Specialties sale to Mylan, a 56.7%
  yield, −57.6%, repaired at factor 2.5.

In each case the entire drop is cash leaving the company, so dividing all prior prices corrupts
the pre-event history rather than repairing it. Both were already sitting in the repo's own
standing review list; this section supplies the verdict. **The negative result matters as much:
across 2,120 repairs and 112 large-dividend ex-dates these are the only two. The detector has
not been systematically fooled by dividends.**

The same pass caught a feed typo. **GENESYS, 2019-09-18** is filed as "Dividend - Rs.0125 Per
Share" — ₹125 on an ₹81.95 share, a 152.5% yield — while the stock moved −2.4% that day. The
leading zero is NSE's; the real dividend was ₹1.25.

What cannot be fixed: **112 single-day dividend gaps exceed 10% of price and none are adjusted
anywhere in the DB**, 14 above 20% and 6 above 40%. Unlike the sub-40% bonus floor this is not a
threshold that can be lowered — dividends are out of scope for a share-count adjustment by
construction. The only clean fix is a total-return series, which the DB does not carry.

### The sub-40% blind spot, finally measured

`db/README.md` had estimated from a 60-symbol sample that about 40% of corporate actions fall
below the detector's floor. Measured against every official bonus/split inside coverage, the
figure is **17.0% (226 of 1,332)** — the estimate overstated it roughly twofold for this action
class. And the design claim checks out exactly: **0 of the 226 sub-40% actions were repaired.**
The floor behaves as documented, missing all of them and nothing else.

### Rename lineage: 67 companies that look like two

A ticker rename the lineage fails to stitch turns one company into two — the old symbol looks
delisted, the new one looks like a fresh IPO. That is precisely the survivorship artefact the
ISIN layer exists to prevent, so it was tested against NSE's own symbol-change master (**1,053**
ticker changes, 1999-2026).

Of **799 testable renames, 67 are genuine identity breaks — 8.4%.** These are not ambiguous:
**59 of the 67 show a clean handoff**, the old symbol's last session and the new symbol's first
within five days of each other. One company continuing under a new ticker, recorded as two.

The causes split into one expected and one that matters more. Fifty-three are pre-2011 rows with
no ISIN in the older bhavcopy — a synthetic `SYM:<ticker>` key, nothing to stitch on, unfixable
from inside the panel. But **14 are renames where the ISIN itself changed**, which no ISIN-based
stitch can ever catch, and for which NSE's `symbolchange.csv` is the only cure.

In the other direction the mechanical stitch holds up well: only **17 of our 688 ISIN-stitched
pairs (2.5%)** have no official counterpart, and 6 of those have a clean sub-five-day handoff on
a shared ISIN — stitches the official file misses, not stitches we invented.

Two by-products are worth carrying forward. The rename check **found a defect in the QC's own
earlier section**: the `issuer` key degrades to the first *five characters of the ticker* for
ISIN-less rows, folding ASIANHOTEL, ASIANCONSO, ASIANCABLE and four others into one "entity".
223 vanished symbols had been credited to rename lineage on that basis alone, so the
delisting-corroboration rate falls from **67.6% to 61.5%** — and the report corrects its own
headline rather than leaving it standing. And **2026's survivorship work now has a date to
treat as one event**: on **2015-01-29, 36 symbols stop quoting** against at most 5 on any
neighbouring day, and 8 resume months later under new tickers on the same ISIN. A bulk
suspension, not 36 deaths.

### Session completeness: one lost day in fifteen years

A missing session is invisible and expensive — every cross-sectional rebalance on that date
silently uses stale prices. Against NSE's authoritative holiday master for 2011-2026, from
**3,836 expected sessions**:

**One is missing: 2013-11-21.** It appears in no segment of the holiday master and in no
circular, and the sessions either side carry ~1,390 symbols each. One lost bhavcopy in 3,836
sessions is a **0.0261%** defect rate.

Six sessions are in the panel that a business-day calendar says should not be, and **none is an
error**. Four are Diwali muhurat sessions — NSE closes for normal trading and runs a ceremonial
hour that produces a full bhavcopy. The other two, 2024-01-20 and 2024-05-18, are NSE's special
Saturday live sessions on its disaster-recovery site: real trading, real bhavcopy, invisible to
any weekday calendar.

The muhurat check cuts both ways, though. Of the 7 muhurat days in the window the panel holds 4
and **is missing 3** — 2013-11-03, 2016-10-30 and 2023-11-12, all Sundays. Real sessions with
published prices, absent from the archive. Low impact for one ceremonial hour, but a
Diwali-dated rebalance would differ.

All four gaps — the lost bhavcopy and the three muhurat Sundays — **have since been recovered
from NSE's archives**; inserting them into the panel is queued for round 3.

### The honest unobtainables

Three things were looked for properly and not found, and the report says so rather than padding:

- **The pre-2006 corporate-action record does not exist.** NSE publishes no bonus/split history
  before 2006. The 811 repairs in that window are not poorly corroborated, they are
  *uncorroborable* — *"No amount of reprocessing will validate them from this source."*
- **Pre-2002 delistings are unobtainable.** Every lead was exhausted: MCA's vanishing-company
  PDFs return HTTP 403 to non-browser clients, SEBI's delisting orders exist only case by case,
  NSE's delisting-committee table loads client-side from an undocumented API, BSE's delisted
  list has no date field at all, and watchoutinvestors is an interactive registry with no bulk
  export. 511 of the panel's uncorroborated vanishings last traded before the first date any
  official list covers.
- **1994-2002 session completeness is unverifiable.** NSE publishes no holiday circular before
  November 1996, and the 1996-2002 ones are legacy Microsoft Write binaries that could not be
  parsed. The only available check is the shape of the yearly session counts, which look normal
  — 10 to 19 implied holidays a year against a modern norm of 13 to 18. That is a weak test and
  it is the strongest one there is.

### And a survey of what else could be wrong

Separately, [`KNOWN_TRAPS_SURVEY.md`](../../data/94-26%20backtest%20data/qc/KNOWN_TRAPS_SURVEY.md)
catalogues **8 documented NSE data traps** from circulars, brokers, data-library maintainers and
the financial press — deliberately excluding the ones this pipeline already handles. Three were
verified against the panel the same day and all three passed: the 2021-02-24 full-day NSE halt
(session present, normal row count, closing auction ran), the 2012-10-05 Nifty flash crash
(intraday only — 87 of 1,557 symbols moved >5% close-to-close, none of them large-caps, so
closes are uncontaminated), and the 2024 UDiFF format overhaul (structurally bypassed, because
the pipeline reads `sec_bhavdata_full` by header name rather than column position).

It is equally careful about what it could *not* confirm, and flags one popular claim — that NSE
folded F&O pre-open data into the standard bhavcopy in November 2025 — as conflated, since that
circular is derivatives-only and explicitly states the cash bhavcopy format does not change.
Three items remain open: era-aware ex-date tolerance (settlement moved T+5 → T+1 across this
history, so a flat ±5-session matching window is probably wrong at both ends), the
dissemination-board migration check, and the price-band history — the last of which has since
been built: **13,490 band revisions and 53,432 point-in-time snapshots** parsed from 204
surveillance circulars, an official changelog rather than a reconstruction.

### What this chapter changes

Nothing about the strategies, yet — that is what the rerun is for. What it changes is the
standing of the data layer. Before this program the panel was internally consistent and
externally unchecked. It is now checked against the exchange's own records on five axes, with
the failures enumerated by name, the mechanism behind the largest failure class identified and
fixed, and the parts that cannot be checked at all labelled as such rather than assumed clean.

The most transferable lesson is the 4.55 signature. A repair pipeline that infers corporate
actions from the size of a price move will fail systematically — not randomly — on exactly the
days when the market was most enthusiastic about the action. **Reading the exchange's published
ratio instead of guessing it from the tape is not a refinement; it is the difference between an
82% recall and a fixable one.**

---

## 11. What to distrust in this document

- **Ten annual folds is ten observations.** No Sharpe difference under ~0.15 anywhere in this
  repo is distinguishable from noise.
- **2014-2026 was a bull market**, and most of this was fitted inside it. The columbia AUDIT
  recommends a **0.2-0.35 Sharpe haircut** for best-of-many-configs selection on top of
  everything reported.
- **Each fold's backtest starts flat**, charging roughly one extra full-book round trip per year
  against every blind curve.
- **NAV-level blends are not re-costed** at the daily rebalance a constant weight implies. Every
  gold-overlay row is optimistic by that amount, and all of them equally.
- **The era study's costs are anachronistic and too kind** — today's Groww charges applied to a
  market where retail brokerage ran 0.3-0.5% per side and STT did not exist before 2004.
- **The era study's pinned parameters were chosen on 2014-2026 data.** That window is disjoint
  from the *test* period of the choice, but not from the universe of knowledge that produced it.
- **`mom_lowvol`'s 28.89% and rotation's 18.48%** come from the PIT panel, and the round-3
  rerun reproduced both bit-identically. The separate `_capatch` layer — the PIT prices with
  the 49 missed corporate actions repaired — gives 28.41% and 19.28%. Both are correct about
  their own input; say which one you mean.
- **The era study (§7) is pre-round-3**, and `wf_leap_voltarget` (§6) was not re-run. Every
  other number in this document is on the current panel.
- **Sub-slice tables, fold-by-fold returns and chosen parameters in the leaderboard's
  all-market sections were not restated** — `RERUN_DELTAS.md` carries full-window CAGR,
  Sharpe and MaxDD only. They are flagged in place. Since the full-window rows moved by up to
  5.30 points, the selector's per-fold choices have probably moved too.
