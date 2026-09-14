# Scanner & Exit-Rule Deduplication Report

Scope: `scanners/engine/` and `scanners/registry/`. Date: 2026-07-27.

Three jobs were done here: fundamental/earnings-feed scanner code was deleted, the duplicated
exit-rule family was collapsed into one implementation, and the scanner catalog was deduplicated
so that every remaining row is unique.

---

## 1. Deleted files

All deletions are in `scanners/engine/`. **This repo is a consolidated copy. The original source
folders still hold their own copies of every file below, so these deletions stay recoverable until
the user deletes those sources.** See `results/record/provenance/DELETIONS.md`.

| Deleted | Why |
|---|---|
| `fundamental_feed_scanners.py` | The entire feed-dependent overlay module: 11 tier-2 fundamental scanners plus `own_earnings_cycle_resilience`. Every one required a point-in-time external feed that this repo does not have. |
| `data/scanner_feeds/` (7 CSVs) | `annual_fundamentals`, `quarterly_fundamentals`, `analyst_estimates`, `earnings_calendar`, `events_news`, `peers`, `shareholding`. All header-only stubs with no rows, so the overlays above scored nothing but `data_missing`. |
| `analyze_earnings_result_patterns.py` | Quarterly-results analyzer behind `broad_acceleration`, `result_quality_score`, `quality_plus_setup`. Needs point-in-time quarterly results. |
| `backtest_weekly_exit_rules.py` | Redundant second implementation of the exit-rule family. See section 3. |

Engine module count: **43 → 39** Python files.

## 2. Edited files

| File | Change |
|---|---|
| `run_batch2_overlay_scan.py` | Removed the `fundamental_feed_scanners` import and every usage path: the feed load, the `run_fundamental_overlays` call, the `--feed-dir` and `--write-feed-templates` flags, and the six fundamental/`data_missing` output frames. `scan_asof()` now returns `(rows, market_state)` instead of also returning `feeds.sources`. Price and volume behaviour is untouched. |
| `batch2_overlay_scanners.py` | Removed 12 feed-dependent rows from `SCANNER_CATALOG` (44 → 32). Corrected the `data` field on the two price-only proxies (see section 5). No scanner function was changed. |
| `backtest_exit_rule_matrix.py` | Absorbed the three unique rules from the deleted weekly file. See section 3. |
| `build_desktop_scanner_catalog.py` | The registry generator. Removed deleted rows, collapsed variants, corrected the header counts, and made the feed-status rule explicit instead of a string heuristic. Also fixed two broken paths: it wrote to `~/Desktop/momentum scanners/` and read `STRATEGY_REGISTRY.md` from the engine directory, where that file does not exist in this repo. Both now point at `scanners/registry/`, which is what makes the registry regenerable here. |
| `scanners/registry/ALL_MOMENTUM_SCANNERS.md` | Regenerated. |
| `scanners/registry/all_momentum_scanners.py` | Regenerated. |
| `scanners/registry/STRATEGY_REGISTRY.md` | Dropped the 11-row fundamentals section and `own_earnings_cycle_resilience`; corrected the section counts and the 57 → 45 formal count; relabelled the two price-only proxies. |
| `scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` | Updated the exit-research table for the single surviving runner. |

`evaluate_ema40_exits.py` needed no change: it imports only `argparse`, `pathlib`, `numpy`, and
`pandas`, not either exit-rule module.

## 3. Exit-rule consolidation

`backtest_exit_rule_matrix.py` and `backtest_weekly_exit_rules.py` shared an identical entry
definition (weekly Stage 2 + 13-week breakout + not-extended + volume) but implemented overlapping
exits twice.

The matrix was kept as canonical: it carried 15 rules to the weekly file's 6, and it simulates
exits on **daily** bars rather than weekly ones, so fills are more precise. Of the weekly file's 6
rules, 3 were already covered — `ema10w_close`, `ema20w_close`, and `ema40w_close` are the same
policies as the matrix's `w_close_below_10ema`, `w_close_below_20ema`, and `w_close_below_40ema`.

The 3 genuinely unique rules were ported into the matrix:

- `prev_week_low_stop` — trails the prior week's low, bounded by the hard stop.
- `hybrid_10w_then_20w` — prior-week-low trail plus a 10EMA close breach, both widening to a
  20-week EMA breach once MFE clears `--profit-switch-pct` (default 20%).
- `hybrid_close_10w_to_20w` — the same 10→20 week EMA switch with no trailing stop.

These are path-dependent: the exit level depends on MFE so far, so they cannot be precomputed into
the matrix's existing `date -> reason` schedule. They run through a separate branch in
`simulate_rule()`; the 15 static rules keep their original code path untouched.

**Result: 18 exit policies, one file, one runner.**

### Port validation

Both implementations were run over the same 56 symbols before the old file was deleted:

| Rule | Trades (old → new) | Avg return (old → new) | Median MAE (old → new) |
|---|---|---|---|
| `prev_week_low_stop` | 453 → 453 | 0.77% → 0.75% | -5.20% → -4.45% |
| `hybrid_10w_then_20w` | 388 → 393 | 3.46% → 3.06% | -5.20% → -4.49% |
| `hybrid_close_10w_to_20w` | 277 → 277 | 8.08% → 8.04% | -7.65% → -7.75% |

Entry signals were identical (682 in both), and every matched trade had an identical entry price.

**These numbers are close but not identical, and that is expected.** The old file checked stops
against a whole week's low; the matrix checks them against each daily low. Daily-precision stops
fill slightly earlier, which tightens MAE and lets the next entry signal be taken sooner — that is
why `hybrid_10w_then_20w` gains 5 trades. Anyone comparing against previously published weekly-bar
exit results should expect this small shift.

## 4. Scanner deduplication

**154 catalog entries → 131, every row unique.**

| Action | Rows | Detail |
|---|---|---|
| Deleted, feed-dependent | 12 | The 11 tier-2 fundamental overlays plus `own_earnings_cycle_resilience`. |
| Deleted, feed-dependent | 3 | `broad_acceleration`, `result_quality_score`, `quality_plus_setup`. |
| Collapsed, parameter variants | 4 | `post_earnings_absorption_10pct` / `_20pct` / `_30pct` / `_threshold_sweep_5_to_70` are one callable at different minimum-impulse thresholds. Now a variants note on `post_earnings_absorption`. |
| Collapsed, parameter variants | 2 | `vcpswing_daily_flag_strict` / `_adaptive` are threshold configurations of one setup. Now a variants note on `vcpswing_daily_flag`. |
| Collapsed, proxy/exact pairs | 2 | `early_day_reversal_intraday` folded into `early_day_reversal_daily_proxy`, and `earnings_gap_down_30min_exact` into `earnings_gap_down_30min_rule_proxy`. Each pair was the same rule at two data granularities, with the "exact" half an unimplemented specification. Both are now aliases on the implemented row, and each canonical row's note records what the intraday-exact form would need. |

**35 alias names** are now folded into canonical rows and resolve through `by_id()`. Alias groups
that were already collapsed before this pass were left as they were — for example
`short_reversal_3_5d` (2 aliases), `five_star_cheat` (2), the 7 Minervini `minervini_*` names, and
the 11 Zohren `z_*_top10` names.

### What was deliberately NOT collapsed

Conceptual similarity was not treated as duplication. Rows were only merged when they resolved to
the same code path, or to the same callable under different parameters. So these stay separate:

- `zanger_bull_flag` vs Minervini `flag_breakout` vs `method_4_flag_pennant_proxy` — three
  different implementations of a flag pattern, in three different files.
- `stage2_ema_pullback_cheat` vs `low_cheat` — the registry flags the overlap, but one is a weekly
  40-week EMA campaign entry and the other a daily VCP internal-level reclaim. Overlap is noted in
  the row rather than merged away.
- `high_tight_flag` — the registry says "covered partly by power_play/daily_flag". Partial coverage
  is not duplication.
- `hybrid_10w_then_20w` vs `hybrid_close_10w_to_20w` — they differ by the trailing-stop component,
  and the validation table above shows materially different trade counts and returns.
- `squat_reversal_recovery` vs `squat_failure` — inverse setups, not duplicates.

### Final counts

- **131** catalog entries, all unique.
- **125** canonical scanners / models / policies.
- **45** formal registry scanners (was 57): 4 core, 1 five-star, 1 daily flag, 7 Minervini, 32 batch-2.
- **6** analyzers, retained but not counted as strategies.
- **0** rows with `feed_dependent` status.

The old header claimed the formal set was "30 exact Python callables, 13 aliases to differently
named callables, and 14 branches". That breakdown was re-derived against this repo's actual code
rather than carried forward. The 45 formal rows are **18 exact callables, 8 callables under a
differently spelled name** (the 7 Minervini `*_setup` functions plus `inside_days_3_weeks_tight`,
whose function is `inside_days_three_weeks_tight`), **and 19 branches or metrics computed inside
`build_market_state()`, `sell_trigger_overlays()`, and the combined-scan runners.**

## 5. Judgment call: two "earnings" scanners were kept

`power_earnings_gap_proxy` was on the delete list, but **it was kept**, and so was
`earnings_gap_down_30min_rule_proxy`. Reading the code, both consume nothing but OHLCV:

- `power_earnings_gap_proxy` (`batch2_overlay_scanners.py:534`) reads only open/close/high/low,
  volume, `vol20`, and `close_location`. It is a live member of `TIER1_FUNCTIONS` and fires today.
- `earnings_gap_down_30min_rule_proxy` is a branch in `sell_trigger_overlays()` that compares the
  open against the previous close on daily bars.

They were labelled `feed_dependent` by a **string heuristic** in the registry generator, which
matched the token `earnings_calendar` in their `data` field, not by any real dependency. Deleting
them would have removed two working price-only scanners, which contradicts both the instruction to
keep price-only earnings proxies and the instruction not to change surviving price/volume behaviour.

What changed instead: their `data` field is now `daily_ohlcv`, they are marked `implemented`, and
an explicit `PRICE_ONLY_PROXIES` exemption in the generator documents why the heuristic must not
downgrade them. Each row's note still records the caveat — an earnings calendar would only confirm
that earnings caused the gap, and the exact 30-minute rule would still need intraday bars.

**If the intent was to remove these two regardless of their inputs, say so and they can be deleted
in a follow-up — it is a two-line change plus removal from `TIER1_FUNCTIONS`.**

## 6. Verification

All checks were run after every deletion.

- **Imports.** All 42 engine modules imported cleanly before the work started, so the bar was a
  clean sweep. All **39** surviving modules import cleanly now, from `scanners/engine/`.
- **CLI.** `python3 backtest_momentum_entry_scanners.py --help` works. `run_batch2_overlay_scan.py
  --help` works and no longer advertises the removed feed flags.
- **Lead's explicit import check** passes: `run_tier1_overlays`, `SCANNER_CATALOG`,
  `run_minervini_setups`, and `backtest_momentum_entry_scanners` all import together.
- **Plug-in recipe** from `backtest/README.md` §5.2 executed on repo data (`data/ohlcv/daily_ohlcv.parquet`,
  1,614,661 rows / 1,239 tickers) across the 30 highest-volume symbols, 26 with sufficient history:
  16 produced overlay signals and 8 distinct overlays fired (`base_on_base`,
  `early_day_reversal_daily_proxy`, `failed_breakout`, `inside_days_3_weeks_tight`,
  `stair_step_continuation`, `trendline_21day_break`, `zanger_bull_flag`, `zanger_flat_channel`).
  No deleted fundamental overlay fired.
- **Exit matrix end-to-end** on a 12-symbol / 13,324-row subset: all **18/18** rules produced
  trades, including the three ported ones.
- **Registry**: `summary()` and `by_id()` run. Zero duplicate ids, zero duplicate aliases, zero
  alias/id collisions. The merged names (`early_day_reversal_intraday`,
  `earnings_gap_down_30min_rule_exact`) resolve to their canonical rows. None of the 15 deleted
  fundamental rows survive as ids or aliases.
- `SCANNER_CATALOG` now contains **no row** requiring a non-OHLCV feed.

## 7. Open items for other owners

These are outside `scanners/engine/` and `scanners/registry/` and were **not** edited. They now
reference deleted files and need updating by whoever owns them:

| File | Stale reference |
|---|---|
| `by_momentum_style/verify_taxonomy.py:32` | Asserts `scanners/engine/data/scanner_feeds` exists. **This verifier will now fail.** Highest priority. |
| `by_momentum_style/event_earnings/README.md` | Lines 9, 49, 58, 75 — run commands for `analyze_earnings_result_patterns.py` and `fundamental_feed_scanners.py`. The whole sleeve is now unbacked by code. |
| `by_momentum_style/exit_policies/README.md` | Lines 62, 65 — run command for `backtest_weekly_exit_rules.py`. Should point at `backtest_exit_rule_matrix.py`, and its `prev_week_low_stop` / hybrid results should carry the daily-precision caveat from section 3. |
| `by_momentum_style/_infrastructure/README.md:122` | Describes the `scanner_feeds` stubs. |
| `results/record/provenance/TAXONOMY.md:325-327` | `prev_week_low_stop`, `hybrid_10w_then_20w`, `hybrid_close_10w_to_20w` all point at `backtest_weekly_exit_rules.py`; they now live in `backtest_exit_rule_matrix.py`. The 12 deleted fundamental scanner rows should also be dropped. |
| `results/record/provenance/SOURCES.md:39` | Describes the `scanner_feeds` CSVs as header-only stubs. |
| `scanners/README.md:24` | Describes `data/scanner_feeds/*.csv` as schema contracts. |

## 8. For the taxonomy rewrite

Counts requested by the taxonomy owner, recorded here so they do not have to be re-derived.

### Counts

131 unique registry rows, split **80 implemented / 21 research / 30 spec-only**. Formal registry
scanners: **45** (was 57 before this pass — anything still quoting 57 is pre-dedup).

Grouped by role, as a cross-check for the scanner/strategy/exit split — the bucket boundary belongs
to the taxonomy, not to this registry:

| Bucket | Rows | Implemented | Research or spec |
|---|---|---|---|
| Scanner-like | 63 | 43 | 20 |
| Exit rule / overlay | 34 | 26 | 8 |
| Strategy / portfolio model | 33 | 18 | 15 |
| Standalone analyzer (`ema40w_breach_event_study`) | 1 | 1 | 0 |

This registry has **no rows** for `fable15`, `hitpicks`, `columbia`, or `momentum_live`, so its
total is not meant to reconcile against a repo-wide entry count.

### Bias posture per family

Derived by reading the split logic in each module, not by running a bias audit. "Full-period only"
below means **no train/test split exists in the code**, not that overfitting was measured.

| Posture | Families |
|---|---|
| Walk-forward validated | `meta_intelligence` (1) — genuine expanding-window `walk_forward_predict()` with a min-train guard. |
| OOS split documented | `adaptive_momentum` (7) — `adaptive_momentum_scanner.py:237` splits train_2025 / oos_2026 and selects the winner on train only. `ssr_reverse_engineering` (6) — `ssr_hidden_factor_search.py:4`: "trained and selected only on 2025". |
| Full-period only — treat as in-sample | `batch2` (32), `core` (4), `five_star` (1), `daily_flag` (1), `minervini` (7), `3_6_7` (1), `earnings_absorption` (1). `backtest_momentum_entry_scanners.py` line 7 states this itself: "not a claim that the latest period is an untouched research holdout." Also `exit_policy_research` (19) — the matrix runs a single 2020-01 → 2026-07 pass with no split, confirmed by running it. Also `intraday_confirmation` (1), `sector_rotation` (1), `earnings_event` (4) at best. |
| Spec only, never backtested | All 30 spec rows: `breakout_health`, `sell_diagnostics`, `micro_setup`, `meta_ranking`, `portfolio_operations`, `leadership_context`, `accumulation`, `ipo_leadership`, `market_context`, `market_structure`, `base_quality`, `trade_health`, `minervini_composite`, `stage2_campaign`, `high_tight_flag`, `unresolved_chat_reference`. |
| Not ruled on here | `zohren` (11) is `artifact_only` — imported rankings with no runner in this repo, so nothing can be verified from here. `swing_methods` (7) is strategy-side. `GUIDE.md` holds better evidence for both; defer to it. |

### Merges, old name to canonical

| Old | Canonical |
|---|---|
| `post_earnings_absorption_10pct`, `_20pct`, `_30pct`, `_threshold_sweep_5_to_70` | `post_earnings_absorption` |
| `vcpswing_daily_flag_strict`, `vcpswing_daily_flag_adaptive` | `vcpswing_daily_flag` |
| `early_day_reversal_intraday`, `early-day-reversal exact` | `early_day_reversal_daily_proxy` |
| `earnings_gap_down_30min_exact`, `earnings_gap_down_30min_rule_exact` | `earnings_gap_down_30min_rule_proxy` |
| `result_quality_acceleration`, `broad_earnings_acceleration_score` | deleted with their parent `result_quality_score` |

Also note `ema10w_close`, `ema20w_close`, and `ema40w_close` from the deleted weekly exit file are
the same policies as `w_close_below_10ema`, `w_close_below_20ema`, and `w_close_below_40ema`. They
were never separate registry rows and should be listed as aliases, not as extra rules.

### Two "earnings" scanners that survived

Any statement that all earnings scanners were removed is wrong. `power_earnings_gap_proxy` and
`earnings_gap_down_30min_rule_proxy` remain, as price-only proxies — see section 5.

Also worth a decision, though nothing was deleted for it: four `earnings_event` rows remain in the
registry — `earnings_urgency`, `pre_result_tape`, `e2e_gandhar_similarity`, and
`post_result_vwap_acceptance`. All are `chat_specification` or `prototype` with **no code in this
repo**, so the "delete fundamental scanner code" instruction did not reach them. They are
descriptions of feed-dependent ideas. Keep them as documentation or drop them — either is
defensible, but they are the last feed-dependent concepts left in the catalog.
