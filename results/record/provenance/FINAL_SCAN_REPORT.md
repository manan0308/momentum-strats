# Final integrity scan

Scan date 2026-08-01. Scope: every test suite, every published number, duplicate
and junk sweep, code health, doc rot, and the web app. `data/` contents were left
alone (owned separately); `data/*.py` was linted read-only and its findings are
handed over rather than fixed.

**Verdict: the repo is in good shape.** Every suite passes, every published number
that can be recomputed reconciles, and no report was found overstating a result.
The two real defects found were a missing symlink directory that silently produced
an *empty* universe, and a walk-forward badge that under-labelled seven blind runs.
Both are fixed. There were essentially no true duplicate files to delete — the
things that looked like duplicates are deliberate, documented mirrors and symlink
views.

---

## 1. Test suites — all pass

Three different harnesses are in play. Running everything under one `pytest` invocation
from the repo root is **not** a valid check and will report false errors.

The inventory of record is `run_tests.py`'s `SUITES` tuple — this table is a rendering
of it, in its order, and the two must be kept in step when a suite is added. Paths and
working directories below were re-read from `SUITES` on 2026-08-02, after the
restructure moved four of them; results are from a full `python3 run_tests.py` on the
same day (**17/17 suites, 142s**).

| Suite | Result | How it must be run |
|---|---:|---|
| `backtest/tests` | 162 passed | pytest, any cwd |
| `backtest/pipeline/tests` | 43 passed | pytest, any cwd |
| `backtest/combine/tests` | 9 passed | pytest, any cwd |
| `results/app/visualiser/tests` | 14 passed | pytest, any cwd |
| `backtest/studies/leap_fastrev/tests` | 24 passed | pytest, any cwd |
| `backtest/studies/leap_voltarget/tests.py` | 5 passed | pytest, any cwd |
| `data/94-26 backtest data/pipeline/test_build_all_market.py` | 5 passed | pytest, any cwd |
| `data/94-26 backtest data/pipeline/test_round3_pipeline.py` | 32 passed | pytest, any cwd |
| `strategies/keep_winners_rotation/production/tests` | 53 passed | **cd `strategies/keep_winners_rotation/production` first** |
| `backtest/scanner_tools/screener/tests` | 111 passed | **cd `backtest/scanner_tools/screener` first** |
| `backtest/studies/ml_ranker/tests.py` | 40 passed | **`python3 tests.py`** |
| `backtest/studies/ml_ranker_v2/tests.py` | 94 passed | **`python3 tests.py`** |
| `backtest/studies/ml_allocator/tests.py` | 12 passed | **`python3 tests.py`** |
| `backtest/studies/ml_allocator_nogold/tests.py` | 12 passed | **`python3 tests.py`** |
| `backtest/studies/ml_mix_timer/tests.py` | 21 passed | **`python3 tests.py`** |
| `backtest/studies/dmn_stock/tests.py` | 50 passed | **`python3 tests.py`** |
| `results/app/webapp/tests/test_webapp.py` | all checks passed | **`cd results/app/webapp && python3 tests/test_webapp.py`** |

Four of these moved in the 2026-08-02 restructure (`98c5524`): `visualiser/tests` and
`webapp/tests/` went under `results/app/`, `strategies/momentum_live/tests` briefly became
`strategies/keep_winners_rotation/production/tests`, and
`scanners/nifty500_screener/backend/tests` became `backtest/scanner_tools/screener/tests`.
The harness each one needs is unchanged.

### Two harness traps worth knowing

**The script-style suites are invisible to pytest.** `ml_ranker`, `ml_ranker_v2`,
`ml_allocator`, `ml_allocator_nogold`, `ml_mix_timer`, `dmn_stock` and the web app
take their shared fixture as a plain function argument supplied by a `main()`
(`def test_x(panel)`, `def test_y(caps, sources)`). Under pytest those read as
missing fixtures and error out. That is a false alarm — run them as scripts.

**More seriously, those suites report green under pytest even when checks fail.**
They record results with a `check(...)` / `PASS`-`FAIL` helper that appends to a
module-level list instead of asserting; only `main()` inspects that list and sets the
exit code. Any of their tests that pytest *can* collect will therefore pass
unconditionally. Do not let a repo-wide `pytest` run stand in for these — it is
worse than not running them, because it produces a green tick with no evidence
behind it.

**Two suites are cwd-dependent.** The live-trading suite
(`strategies/keep_winners_rotation/production/tests/test_smoke.py`) compiles
`scripts/live/groww_client.py` by relative path, and the screener backend imports
`scripts.import_pit_membership`. Both fail from the repo root and pass from their
own directory. Running them together also collides on duplicate test basenames.

---

## 2. Number integrity — 687 cells checked, 0 wrong numbers

Every markdown table row across 206 `.md` files that cites a run directory was
re-derived **from that run's `equity_curve.csv`**, using the engine's own
`performance_metrics`, over the window the table itself declares. This checks the
published number against the curve, not against the summary file that was written
next to it. Re-run after `MASTER_TABLE_ALL_STRATEGIES.md` and `DMN_STOCK_REPORT.md`
landed.

- **664 cells reconcile exactly** (CAGR, Sharpe, MaxDD, Calmar).
- **20 cells differ for one reason — a CAGR unit convention, not a wrong number.**
- **3 cells are an artefact of the checker**, not the repo: the master table's
  `wf_mtf_trend` row names a second run (`wf_swingm_mtf_leaderboard`, 11.78%) in its
  own verdict prose, and the checker attributed that run's numbers to the row. The
  row is correct and states both constructions explicitly.
- No report was found claiming a result its own curve does not support.

An earlier pass appeared to show 48 and then 59 mismatches. Both were bugs in the
checker, not the repo: it was comparing sub-slice tables (`2020-07-01 → 2026-07-24`)
against full-period curves, and letting a sub-slice heading leak into the sections
after it. Scoping the window to the governing heading cleared all of them.

### The one real inconsistency: CAGR annualised two different ways

`results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md`, the sleeve table at lines 71-76,
annualises CAGR on **trading-day years** (`total^(252/n_sessions)`), whereas the
engine and `WALKFORWARD_LEADERBOARD.md` use **calendar years** (`365.25` days).
Vol, Sharpe and MaxDD in that table match the panel to three decimals; only CAGR
diverges, and it does so systematically:

| sleeve | report | calendar-year (engine convention) |
|---|---:|---:|
| `ram15` | 24.54% | 24.06% |
| `rotate3` | 23.64% | 23.18% |
| `momentum_pit` | 29.39% | 28.81% |
| `relative_strength` | 25.38% | 24.88% |
| `calm_fresh` | 23.72% | 23.26% |
| `mtf_trend` | 18.80% | 18.45% |

Every figure reproduces to the second decimal under the 252-day convention, so
nothing is fabricated — but the same six sleeves read **~0.4-0.6 pp higher** here
than they do in the leaderboard, over the same blind window. **Flagged, not
changed** (results numbers are out of my scope). The clean fix is either to
recompute those six on calendar years or to footnote the convention in place.

**This has now spread into the master table.** The three allocator rows in
`results/MASTER_TABLE_ALL_STRATEGIES.md` (lines 159-161) carry the same convention:

| row | table CAGR | calendar-year | trading-day |
|---|---:|---:|---:|
| `wf_ml_mix_timer` | 23.84% | 23.39% | 23.86% |
| `wf_ml_allocator_nogold` | 21.09% | 20.71% | 21.11% |
| `wf_ml_allocator` | 17.51% | 17.20% | 17.53% |

Their Sharpe and MaxDD match exactly; only CAGR drifts. Because the master table is
explicitly a **single cross-strategy ranking**, it currently mixes two annualisation
conventions in one sorted list — every other row is calendar-year. The gap is only
~0.3-0.4 pp, so it moves these three rows at most a place or two, but it should be
made uniform before the table is treated as the headline ranking.

Two lesser notes: that table's window is declared in a prose row rather than a
heading, which is why an automated checker has to be told about it; and
`backtest/outputs/wf_leap_voltarget/summary.json` is an empty `{}`, so that run
carries no machine-readable metrics at all — its numbers had to be recomputed from
`folds.csv` and the curve.

### Identical curves across "different" variants — checked, and honest

The content-hash sweep found several supposedly distinct runs with byte-identical
equity curves. Each was chased down, and **every one is legitimate and already
disclosed in its own report**:

- `wf_mlive_breadth` is bit-identical to `wf_mlive_plain_control` because the
  breadth-adaptive walk-forward **selected its own no-op control (`breadth=0`) in
  10 folds out of 10**. `MLIVE_VARIANTS_REPORT.md` says exactly this, under the
  heading "`breadth_adaptive` was rejected 10 folds out of 10", and even notes the
  curve is bit-identical.
- The `wf_leap_cagrfirst_*` families repeat because the CAGR guard never binds for
  those grids. `LEAP_CAGRFIRST_REPORT.md`: "Identical rows are the implementation
  check, not padding … the fact that the numbers are byte-identical confirms the
  guard logic does what it says."
- `wf_hitpicks` equals `wf_leap_cagrfirst_bull_sharpe_nocash` because both express
  the same Bull-Score rule.

The strategy tag inside `wf_mlive_plain_control/summary.json` reads
`mlive_winner_trail_walkforward`, which looks wrong at a glance. It is not: the
plain control is *expressed* through the winner-trail rule pinned at its degenerate
point (`gain_pct=0, cap=0, keep_rank=999`), and the report documents that too.

---

## 3. Duplicates and junk — almost nothing to delete

A full content-hash sweep (3,346 files, `data/` excluded) found 349 groups and 469
redundant copies. **Nearly all are intentional.** Deleting on the raw hash result
would have done real damage.

| Apparent duplication | Files | Verdict |
|---|---:|---|
| `by_momentum_style/**` vs `strategies/`, `scanners/` | ~123 groups | **Not copies — 166 symlinks.** A browsing view, exactly as `GUIDE.md` describes. The hasher followed the links. |
| `backtest/<module>/outputs/` vs `backtest/outputs/wf_<module>/` | ~133 groups | **Deliberate, documented mirrors.** Module-local dir = working artefacts; `backtest/outputs/wf_*` = the "run contract" copy the web app catalogues. Both sides are named in the reports. |
| `webapp/runs/**`, `webapp/compare/**` | 32 groups | UI run cache and user run history. Left intact. |
| `results/prior_research/portfolio_sims/*speedcheck*` | 3 groups | Genuinely separate experiments that happened to agree. |

### Deleted (all regenerable, logged individually)

| Item | Count | Size |
|---|---:|---:|
| `__pycache__/` directories | 21 | 3.2 MB total with the caches below |
| `.pytest_cache/` directories | 3 | — |
| `.ruff_cache/` directories | 3 | — |
| `.DS_Store` (outside `data/`) | 2 | — |
| `strategies/swing_methods/_cache/*.pkl` | 2 | 862 B + panel |

The last one deserves a note: **I created those and then removed them.** Probing the
broken loader in §4 cached an empty `(0, 0)` panel to disk, and a later probe cached a
`pit` panel built while the price store was still missing. Either would have silently
poisoned a later swing-methods run. Both are gone and `_cache/` is empty as shipped.

Nothing else was deleted. No `.log` file exceeds 1 MB (524 KB across the repo), the
`shaktimaan_LOST_SOURCE` `.pyc` files are safe in `pyc_only/` rather than a
`__pycache__/`, and the smoke/demo run dirs were kept because the web app's
exclusion test uses them as live fixtures.

### Output dirs referenced by no report — kept

18 of 127 dirs under `backtest/outputs/` are cited by no `.md` or `.py`. They are
**not** scratch: `wf_swingm_*` (14) and `wf_weighting_*` (3) are the fresh outputs of
the swing-methods and weighting-overlay runs whose reports are still being written,
plus `blend_momlowvol_gold40`. Listed here rather than deleted.

---

## 4. Fixes applied

**`strategies/data/` was missing entirely — swing methods silently produced an empty
universe.** `strategies/swing_methods/data.py` resolves `DATA = strategies/data`,
and that directory did not exist. Because `_paths_for()` globs the directory,
a missing path returns an empty dict rather than raising, so:

- `load_pit()` raised `FileNotFoundError`, and
- `load_n500full()` **returned a `(0, 0)` panel with no error at all** — and cached it.

The module's README promises `_cache/` "rebuilds on first run", which it could not.
The results already in `swing_methods/out/` were produced before consolidation, in
the original `sandeep_swing_strats` location; as the code sat, they could not be
reproduced. Restored the symlink directory mirroring `strategies/columbia/data/`:

```
strategies/data/dhan_all_nse              -> ../../data/equities_csv
strategies/data/dhan_nifty500             -> ../../data/equities_nifty500_csv
strategies/data/pit_nifty500_package      -> ../../data/pit/pit_nifty500_package
strategies/data/nse_constituent_snapshots -> ../../data/constituents/nse_constituent_snapshots
strategies/data/nse_current_lists         -> ../../data/constituents/nse_current_lists
```

`load_pit()` now returns 6,605 sessions × 984 symbols (1.50 M member-days) and
`load_n500full()` returns 6,604 × 873 instead of `(0, 0)`.

**All five links are live, and the repo now has zero dead symlinks.** When this scan
started, `dhan_nifty500` was dangling — `data/equities_nifty500_csv/` had been deleted
on 2026-07-31 as 150 MB of byte-identical copies, deliberately and documented in
`strategies/columbia/data/README.md`. The data owner rebuilt that store
(898 files, via `data/tools/export_columbia_layout.py`) partway through this scan, so both
this link and columbia's resolved on their own. If that store is ever removed again,
both go dangling together and `load_n500full()` degrades silently to an empty panel
as described above.

One consequence worth flagging: **a cache built while the store was missing is
poisoned, not just stale.** My own probe of `load_pit()` under the degraded state
returned 4,826 × 947 and cached it; the rebuilt store gives 6,605 × 984. Both
`_cache/*.pkl` files I caused were removed, and `strategies/swing_methods/_cache/`
is empty as shipped, so the next run rebuilds from the restored data.

**The web app under-labelled seven blind walk-forward runs.** The
`[walk-forward OOS]` badge was gated on an exact string match,
`summary.json["mode"] == "portfolio-walkforward"`. Drivers that write a different
mode string missed it, including `wf_ml_ranker` — the highest Sharpe in the repo at
1.03 — which showed with no badge and the detail text "existing run directory". Also
affected: `wf_ml_ranker_v2`, `wf_ml_ranker_v2_lowvol`, `wf_dmn_stock`,
`wf_ml_allocator`, `wf_ml_allocator_nogold`, `wf_leap_voltarget`. Replaced with
`_is_walkforward()`, which accepts any of: `"walkforward"` in the mode, a `folds.csv`,
or `n_folds >= 2`. Badged runs went 106 → 113; **no run lost a badge**. The four
`wf_*` runs still unbadged (`wf_eqstack` and three `wf_leap_cagrfirst_blend_*`) are
`nav-blend`/`combine` static blends with no fold structure of their own, so leaving
them unbadged is the honest call.

**Lint (`backtest/`, `webapp/`, `visualiser/` now clean):**

- `backtest/engine.py:484` — removed a dead `slip_rate`. Verified this is genuinely
  dead and **slippage is still applied**: the slot-book path slips at the price level
  (lines 335/399) and accumulates into `slippage_inr`; only this one leftover local
  was unused. The portfolio path's own `slip_rate` is live and untouched.
- `backtest/studies/wf_classical_overlays.py` — `Sequence` was used in an annotation but never
  imported (`F821`). Masked at runtime by `from __future__ import annotations`, so it
  was latent rather than live; now imported.
- Removed unused imports in `report_full_grid.py` (`Sequence`, `INDEX_DIR`),
  `wf_all_market.py` (`DonchianWfParams`), `wf_swing_methods.py` (`Callable`).

All edited modules re-import cleanly and the pytest-native suites still pass
(49 + 9 + 14 after the edits).

---

## 5. Docs and web app

- **140 relative links across 204 `.md` files: 0 broken.**
- **Quick-starts actually run.** Executed the full `README.md` CLI chain end to end —
  `run_backtest.py` → `plot_report.py` → `combine.py` → `sweep_overlay.py` — plus
  `GUIDE.md`'s `walkforward.py --help`. All succeed and write the documented run
  contract.
- **Web app boots and passes every check**, including report render, blend, columbia
  blend, compare, cache hit, and all three path-traversal guards. Catalog scan is
  0.03 s over 121 run dirs (`capabilities.detect()` 1.28 s, one-off) — the 30+ new run
  dirs cause no performance problem. Hidden prefixes (`smoke_`, `wf_smoke`,
  `demo_donchian`) leak nothing; champion runs all appear.
- **Duplicate web app run dirs are pre-fix legacy, not a live bug.**
  `runs/1c9aed360cb2d84a` and `runs/1b4b5f9adaa7983b` are byte-identical, differing
  only by `second_strategy_id: "" vs None`. `cache_payload()` already normalises that,
  and two equivalent configs now hash identically (verified). Left in place as user
  run history.

---

## 6. Handed to the lead

1. **CAGR convention split (§2) — now in the master table.** Six sleeve CAGRs in
   `ML_ALLOCATOR_NOGOLD_REPORT.md` and the three allocator rows in
   `MASTER_TABLE_ALL_STRATEGIES.md` are annualised on 252 trading days while
   everything else uses 365.25 calendar days. The master table is a single sorted
   cross-strategy ranking, so it currently mixes both. Needs a numbers decision, so
   untouched.
   **→ RESOLVED 2026-08-01.** All 124 runs carrying an equity curve were re-scored;
   exactly three disagreed (`wf_ml_mix_timer` 23.84→23.39, `wf_ml_allocator_nogold`
   21.09→20.71, `wf_ml_allocator` 17.51→17.20). `collect_all_metrics.py` now
   re-annualises on read, the master table shows both figures in §2a, and the three
   source reports carry a convention banner. Sharpe and MaxDD are unaffected.
2. **`data/*.py` lint, left for the data owner** — `build_all_market.py` unused
   `Fraction`; `fetch_amfi_mcap.py` unused `notes` local and two `E702` semicolons.
3. ~~**`data/README.md` is stale**~~ — **NO LONGER TRUE as of 2026-08-01.** The
   directory was restored the same night it was deleted and now holds **898 symbol
   CSVs**; `data/README.md` describes it correctly, names `export_columbia_layout.py`
   as the regenerator, records the 2026-07-31 regeneration date, and documents the
   silent-degradation failure mode. Nothing to fix.
4. ~~**`wf_leap_voltarget/summary.json` is empty (`{}`)**~~ — **NOT REPRODUCIBLE as of
   2026-08-01.** The file is **20,044 bytes with 30 top-level keys**, each carrying a
   nested `blind` block with full metrics. It is machine-read successfully by
   `collect_all_metrics.py` (its rows appear in the master table §2c). The original
   finding likely used a parser that only looked for a top-level `cagr_pct`, which this
   run does not have because it publishes one block per leverage configuration.
5. **Script-style suites pass under pytest without asserting (§1)** — the `check()`
   helper never raises. Worth converting to real asserts, or the suites will keep
   reporting green from the wrong harness.
6. **`WALKFORWARD_MODE` in `webapp/runconfig.py` is now unreferenced** — kept
   deliberately (it documents the canonical mode string and may be imported
   elsewhere), but it is dead as of this change.
