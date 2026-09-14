# PIT Nifty-500 Corporate-Action Repair — What Changed and What It Did

Follow-up to [`REPORT.md`](REPORT.md), which validated the PIT membership ledger
and flagged ~25 missed corporate actions in the price layer. This document
records the repair, its verification, and the effect on the two champion
walk-forwards.

**Headline:** the repair is real and removes 33 fake crash days, but it does not
uniformly improve momentum results. `wf_rotate3` improved (CAGR 18.48% → 19.28%,
Sharpe 0.97 → 1.01); `wf_mom_lowvol` got slightly *worse* (CAGR 28.89% → 28.41%,
Sharpe 1.44 → 1.42). The prediction that CA repairs would flatter momentum was
half right, and the half that failed is reported here rather than buried.

## What was repaired

`data/pit_patches/ca_fixes.csv` holds 50 candidate factors; **49 across 27
symbols are applied**, ex-dates from 2010-03-08 to 2025-10-14. Seventeen were
flagged by the check12 return scan; the rest were found only by sweeping the PIT
series against `data/equities_csv` for level steps, so they never produced a
return large enough to trip a spike scan but still corrupted every lookback that
crossed them. The 50th (TATASTEEL, below) is refused in code.

`data/tools/apply_pit_patches.py` applies them to `data/db/nifty500_pit.parquet` and
writes `data/db/nifty500_pit_patched.parquet`. A factor-`f` action with ex-date
`D` divides every bar strictly before `D` by `f` and multiplies its volume by
`f`; the volume half matters because the universe filter thresholds median
`close × volume` at Rs 1 cr, and a split does not change the rupees that traded.
Factors compose. The frozen snapshot `data/pit/pit_nifty500_package` is never
mutated — this is a new layer beside it, as the validation report asked.

## Verification

1. **Unaffected rows are byte-identical.** `build()` asserts
   `assert_frame_equal(..., check_exact=True)` between the original and the
   patched frame on every untouched row. 56,669 of 2,700,011 rows changed.
2. **Every patched symbol reconciles with the reference.** `validate()` re-runs
   `find_steps` — the same detector that proposed the factors — on the patched
   series. No patched ex-date may still show a step; that is the correctness
   condition and it fails the build. All 27 symbols come back clean end to end,
   including the three checked through renamed counterparts (MINDAIND→UNOMINDA,
   SRTRANSFIN→SHRIRAMFIN, TATAMOTORS→TMPV). Reusing the detector rather than
   re-implementing a flatness test keeps the check from drifting away from the
   sweep.
3. **The harness is neutral.** `backtest/wf_capatch.py --no-patch` reproduces
   *both* published baselines exactly — `wf_mom_lowvol` at 28.89% / 1.44 /
   −35.6% and `wf_rotate3` at 18.48% / 0.97 / −37.6%, every fold and every
   chosen parameter set identical. Any delta below is therefore the data, not
   the plumbing.

### Data-level effect

One-day drops steeper than −45%, counted over all 1,038 PIT price files across
their full history:

| | baseline | repaired |
|---|---|---|
| drops < −45% | 68 | 35 |

**33 removed, 0 introduced** (counted per symbol as set differences, so the two
directions are measured separately rather than inferred from the net). The
removed ones are exactly the split and bonus ex-dates in the patch table —
AXISBANK 2014-07-28 (−80.1%), BAJAJFINSV 2022-09-13 (−89.6%), CANBK 2024-05-15
(−79.0%), AUROPHARMA 2011-02-10 (−79.2%) and 29 others. The 35 that remain are
real crashes.

## Two findings about the reference, not the PIT layer

The sweep compares PIT against `equities_csv`. Twice the disagreement turned out
to be the reference's fault, and following it would have corrupted a good series.

**TATASTEEL — proposed patch refused.** The sweep proposed a 1.04962 factor at
ex-date 2018-01-31. But the PIT/eq ratio also steps at 2011-01-03, in the
opposite direction, by 1.04949 — the same magnitude to four decimals, which
makes two unrelated corporate actions implausible. The raw NSE bhavcopy settles
it: on 2011-01-03 TATASTEEL traded 680.40 → 704.05, a genuine **+3.48%** with
`PREV_CLOSE` unchanged from the prior close, so NSE flagged no action that day.
PIT tracks that move (+3.47%); `equities_csv` reports **−1.41%**. The reference
carries a spurious adjustment whose two edges cancel, and PIT is correct
throughout.

Deleting the row from `ca_fixes.csv` does not stick — that file is regenerated
by `build_ca_fixes.py`, which put the row back. The adjudication therefore lives
in code, as the `REFUTED` table in `apply_pit_patches.py`, keyed by
`(symbol, ex-date)` and carrying the evidence. `load_patches()` prints the
refusal on every run, so a skipped patch is visible rather than silent.

**TCI — patch kept, reference defect reported.** `equities_csv` carries ~97
stray *unadjusted* bars scattered through 2012-13 in windows of a few sessions
each (e.g. 2012-08-30 shows +85.6% in the reference against +0.87% in PIT, then
−46.5% a few days later). A 7-session median read these as an 84% "step" in a
PIT series that is clean across the whole stretch. The real TCI Express demerger
factor at 2016-09-12 (1.839984) is genuine and is applied, and the patched
series comes back clean.

The general rule both cases establish: a step that survives at a *patched
ex-date* means the patch table is wrong and fails the build; a step surviving
elsewhere is someone else's defect and is reported, not chased.

Twenty-two further check12 candidates are **UNREACHABLE** — delisted or merged
names (DHFL, GRUH, MINDTREE, JETAIRWAYS, IDFC, PEL, …) with no `equities_csv`
counterpart. They cannot be verified or patched from data on hand, so they were
left alone rather than guessed at. Twenty more were **REFUTED** outright.

## Backtest effect

Re-run via `backtest/wf_capatch.py`, which wraps `wf_ram15.load_pit_price_store`
and rebinds it on every module holding a copy. No driver was edited. This
mattered more than expected: **no backtest reads the parquet.** Every family
loads per-symbol CSVs from `data/pit/pit_nifty500_package/prices/dhan` spliced
with `data/equities_csv`, so patching the parquet alone would have changed
nothing. The shim applies the same factor table to the store the drivers see —
48,916 bars across all 27 patched symbols present in the panel.

### wf_mom_lowvol — `outputs/wf_mom_lowvol_capatch/`

| metric | baseline | repaired | delta |
|---|---|---|---|
| CAGR % | 28.89 | 28.41 | **−0.47** |
| Sharpe | 1.438 | 1.418 | −0.020 |
| Sortino | 2.041 | 2.006 | −0.035 |
| Max DD % | −35.64 | −35.64 | 0.00 |
| Calmar | 0.811 | 0.797 | −0.013 |
| sub-slice CAGR % (2020-07→) | 41.28 | 40.50 | −0.79 |

| fold | window | base OOS % | new OOS % | delta |
|---|---|---|---|---|
| 1 | 2017 | 44.39 | 44.39 | 0.00 |
| 2 | 2018 | −8.39 | −8.32 | +0.07 |
| 3 | 2019 | 7.58 | 7.35 | −0.23 |
| 4 | 2020 | 35.96 | 35.96 | 0.00 |
| 5 | 2021 | 91.75 | 92.99 | **+1.24** |
| 6 | 2022 | 16.57 | 16.57 | 0.00 |
| 7 | 2023 | 47.00 | 47.00 | 0.00 |
| 8 | 2024 | 41.48 | 38.65 | **−2.83** |
| 9 | 2025 | 15.54 | 15.54 | 0.00 |
| 10 | 2026 YTD | 8.74 | 6.58 | **−2.16** |

**0 of 10 folds changed their chosen parameter set.** Five folds are bit-identical.

### wf_rotate3 — `outputs/wf_rotate3_capatch/`

| metric | baseline | repaired | delta |
|---|---|---|---|
| CAGR % | 18.48 | 19.28 | **+0.79** |
| Sharpe | 0.971 | 1.012 | +0.041 |
| Sortino | 1.343 | 1.401 | +0.058 |
| Max DD % | −37.57 | −37.57 | 0.00 |
| Calmar | 0.492 | 0.513 | +0.021 |
| sub-slice CAGR % (2020-07→) | 25.10 | 26.72 | +1.62 |

| fold | window | base OOS % | new OOS % | delta | note |
|---|---|---|---|---|---|
| 1 | 2017 | 32.52 | 32.45 | −0.07 | |
| 2 | 2018 | −14.47 | −14.47 | 0.00 | |
| 3 | 2019 | 13.94 | 14.50 | +0.56 | |
| 4 | 2020 | 57.37 | 54.48 | **−2.89** | |
| 5 | 2021 | 33.37 | 40.47 | **+7.10** | |
| 6 | 2022 | 13.60 | 13.74 | +0.14 | |
| 7 | 2023 | 40.87 | 39.79 | −1.08 | |
| 8 | 2024 | 12.00 | 12.00 | 0.00 | |
| 9 | 2025 | 0.72 | 4.79 | **+4.07** | book 10 → 15 |
| 10 | 2026 YTD | 3.33 | 2.61 | −0.72 | book 10 → 15 |

**2 of 10 folds changed their chosen parameter set** — the repair changed the
selector's *decision*, not just the arithmetic, moving the 2025 and 2026 folds
from a 10-name to a 15-name book.

## Reading the result honestly

`REPORT.md` predicted the missed actions biased momentum results *pessimistically*
("fake crashes trigger fake exits") and that repair would produce "slightly
better, not worse, numbers". That held for `wf_rotate3` and failed for
`wf_mom_lowvol`.

The prediction's *mechanism* is right and its *sign* is not, for a reason worth
stating precisely.

A missed back-adjustment leaves the pre-ex-date history too high by the factor.
A return measured across the ex-date is therefore divided by that factor, so the
defect **suppresses** measured momentum rather than inflating it, for as long as
the lookback window still spans the ex-date. It also drags the price under its
own EMA200 and so trips the trend gate. Both effects push the name *out* of a
long-momentum book. Measured on the three largest patched names:

| symbol / year | mean 126-day momentum | days above EMA200 |
|---|---|---|
| CANBK 2024 — baseline | −20.0% | 91 / 249 |
| CANBK 2024 — repaired | **+25.0%** | **194 / 249** |
| BAJAJFINSV 2022 — baseline | −31.7% | 99 / 248 |
| BAJAJFINSV 2022 — repaired | **+1.4%** | **168 / 248** |
| AXISBANK 2014 — baseline | −9.1% | 113 / 244 |
| AXISBANK 2014 — repaired | **+40.2%** | **215 / 244** |

So the repair is one-directional: it *admits* names that the defect had wrongly
excluded. What it cannot be is systematically favourable, because whether
admitting a name helps depends entirely on what that name did next. Fold 8 is
the clean example: repairing CANBK makes it eligible from mid-2024, and Canara
Bank then fell 21.9% between June and December 2024, which is most of that
fold's −2.83pp. The 2021 folds run the other way, and `wf_rotate3` gains 7.10pp
there. "Fake crashes trigger fake exits" was the right description of the defect;
the inference that removing it must therefore help was an extra step, and it is
the step that did not hold.

Both moves are small: 0.5pp of CAGR against a 28.9% number, and 0.8pp against
18.5%. Neither drawdown moved at all — the −35.6% and −37.6% maximums are the
March 2020 crash, not data artifacts. **The repair should be adopted because it
is correct, not because it improves the numbers; on the flagship it does not.**

## Known residuals

- 22 UNREACHABLE delisted/merged candidates, unverifiable from data on hand.
- `equities_csv` has stray unadjusted bars (TCI ~97, AJANTPHARM 5, HATSUN 2) and
  at least one spurious adjustment (TATASTEEL 2011-01-03). It is a cross-check,
  not ground truth.
- Bhavcopy coverage currently ends 2015-06, so post-2015 candidates cannot be
  adjudicated against primary NSE data the way TATASTEEL was.

## Files

| path | what |
|---|---|
| `data/pit_patches/ca_fixes.csv` | the 50 swept candidates (49 applied) |
| `data/pit_patches/ca_candidates_audit.csv` | all 76 candidates with verdicts |
| `data/pit_patches/build_ca_fixes.py` | the sweep that built the table |
| `data/tools/apply_pit_patches.py` | applies the table, asserts, validates |
| `data/db/nifty500_pit_patched.parquet` | the repaired layer |
| `backtest/wf_capatch.py` | loader shim + re-run driver |
| `backtest/compare_capatch.py` | per-fold delta report |
| `backtest/outputs/wf_mom_lowvol_capatch/` | repaired mom_lowvol run |
| `backtest/outputs/wf_rotate3_capatch/` | repaired rotate3 run |
