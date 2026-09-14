# By momentum style — browse every scanner and strategy by *how* it makes money

> ## ⚠️ HISTORICAL DOCUMENT — read the paths as history, not as a map
>
> **As of 2026-08-02 the citations below reference the pre-restructure tree.** Paths that no
> longer resolve were deleted in commits `b1c3601` (the scanner tree) and `98c5524` (the
> four-folder restructure); resolve them via git history — `git show b1c3601:<path>` — rather
> than by searching the current tree. They have deliberately **not** been rewritten: this file
> is the record of what the repo contained when the count was taken, and rewriting it would
> destroy the thing it exists to preserve. For the tree as it stands now, see
> [`../FILE_TREE.md`](../FILE_TREE.md).
>
> `tools/verify_taxonomy.py` therefore reports this file's missing citations as a warning count
> and does not fail on them.

The repo is organised by *where code came from* (`strategies/fable15/`,
`strategies/columbia/`, `scanners/engine/`, …). That is the right layout for running
things and the wrong layout for answering "what do I own that trades pullbacks?" This
file answers that question.

**This is a reading index, not a home.** Every entry below names the **repo-relative path
of the real file**, which lives in `scanners/` or `strategies/`. Nothing here is a copy.

> **Restructured 2026-08-01.** This used to be 14 sub-directories holding 166 symlinks,
> one per entry, each with its own README. The symlinks duplicated no data but cost 14
> directories of clutter, and the per-style READMEs — which held all the actual content —
> are now sections of this one file. Nothing was lost: every README is here verbatim,
> and the cross-references between them became in-page links. Use the real paths to run
> things; that is what the symlinks resolved to anyway.

The single master index — every distinct thing counted exactly once, with its bias posture
and its best honest result — is [`TAXONOMY.md`](TAXONOMY.md). **Counts live
there, not here.** This file is for browsing; that one is for counting, and keeping the
numbers in one place is why they can be trusted.

## The styles

| Style | The bet it makes |
|---|---|
| [`breakout_patterns`](#breakout_patterns) | Price escapes a defined level (channel, flag, pivot, N-day or 52w high) and keeps going |
| [`pullback_continuation`](#pullback_continuation) | An established uptrend pauses shallowly; buy the pause, not the breakout |
| [`volatility_contraction_vcp`](#volatility_contraction_vcp) | Range and volume contract into a pivot (Minervini VCP family) before expansion |
| [`stage_analysis_weinstein`](#stage_analysis_weinstein) | Only advancing Stage-2 stocks are eligible; stage transition is the signal |
| [`cross_sectional_ranking`](#cross_sectional_ranking) | Rank the whole universe on momentum quality each period, hold the top N |
| [`time_series_trend`](#time_series_trend) | Each stock's own trend sign/strength sets its position, no cross-sectional race |
| [`mean_reversion_reclaim`](#mean_reversion_reclaim) | Undercut, flush or oversold reading inside an intact uptrend; buy the reclaim |
| [`event_earnings`](#event_earnings) | The catalyst is a result print — now only the price-based half; the feed-dependent scanners were removed |
| [`regime_overlays_hedges`](#regime_overlays_hedges) | Not stock selection — decides *whether* and *how much* to be invested |
| [`exit_policies`](#exit_policies) | Nothing about entry; only when to leave |
| [`accumulation_volume`](#accumulation_volume) | Volume footprint is the signal: dry-up, overhead supply, up/down volume |
| [`confluence_composite_scoring`](#confluence_composite_scoring) | Combines several independent styles into one score or rank |
| [`execution_portfolio_ops`](#execution_portfolio_ops) | Sizing, intraday confirmation, order generation, realised-ledger forensics |
| [`_infrastructure`](#_infrastructure) | Not a style: backtest engines, data pipeline, universe builders, registries |

The catalog totals **184 unique entries** — 74 scanners, 42 strategies, 68 exit rules,
overlays and execution plumbing — of which 151 are runnable from the code and data here,
32 are specification only, and 1 is archived with its source lost. That is down from a
previously claimed 230, almost entirely because the same strategy is no longer counted once
per file that mentions it. The genuine removals — all futures code and data, the
feed-dependent scanners that ran on empty stub files, and two duplicate modules — are logged
in [`DELETIONS.md`](DELETIONS.md).

## How to read an entry

Each section below lists, per entry: what it is, the **repo-relative path of the real
file**, how to run or backtest it, and its documented track record. Where no track record
exists, the section says so rather than implying one.

## Running things

`cd` to the real directory. `scanners/engine/` in particular is a flat module workspace
with plain sibling imports and must be run from inside itself:

```bash
cd scanners/engine           && python3 run_minervini_scan.py
cd strategies/fable15/engine && python3 07_scan.py
cd strategies/columbia/code  && python3 run_sleeves.py
cd strategies/swing_methods  && python3 run_bench.py pit
```

## Two standing caveats that apply to every number below

1. **Universe honesty dominates strategy choice.** The same 20-day breakout earns 42.5%
   CAGR on the union of all past/present Nifty-500 members and 15.0% on a true
   point-in-time universe (`strategies/swing_methods/out/REPORT.md`). Columbia measured the
   same effect independently at +9.5 CAGR points and +0.48 Sharpe
   (`strategies/columbia/docs/FINAL_REPORT.md`, §7). Any figure not labelled PIT is inflated.
2. **In-sample and full-period figures are not forecasts.** FABLE-15 prints 68.2% CAGR
   in-sample and 12.1% out-of-sample against an equal-weight benchmark that did 14.9% over
   the same OOS window. Both numbers are real; only the second one is evidence.

## Keeping this file honest

If you add a scanner, add a row to the relevant section by hand — citing the real
repo-relative path in backticks — then re-run:

```bash
python3 results/record/provenance/tools/verify_taxonomy.py
```

Three checks, all of which must pass before you call the catalog correct:

1. every repo-relative path cited in backticks, in this file or in `results/record/provenance/TAXONOMY.md`,
   actually exists — this is what catches a catalog row pointing at deleted code;
2. `results/record/provenance/TAXONOMY.md` numbers its entries contiguously from 1 inside each section, and the
   highest number matches its declared counts, so the totals cannot silently drift;
3. nothing anywhere still references futures code or data.

---

## breakout_patterns

**The bet:** price is held below a level that everyone can see — a channel top, a flag high,
a pivotal price, an N-day or 52-week high — and when it clears that level with participation,
it keeps going. Entry is *at or after* the escape, not before it.

Contrast with [`../pullback_continuation/`](#pullback_continuation) (buys the pause instead
of the escape) and [`../volatility_contraction_vcp/`](#volatility_contraction_vcp) (requires
a measured contraction sequence first; a VCP pivot breakout is a breakout, but the
qualification is the contraction).

Every symlink in this folder points at the real file listed in its row.

**Bias posture:** the scanners here are **full-period only — treat as in-sample**, and they run on the survivorship-biased current watchlist. The one entry with a real out-of-sample number is FABLE-15's `sig_breakout` sleeve, which is also the only one of that system's five sleeves still positive out-of-sample (16.4% OOS vs 35.3% in-sample). The 20-day Donchian in `strategies/swing_methods/` is the cleanest illustration of why the universe matters more than the rule: 42.5% CAGR biased, 15.0% point-in-time.

### Zanger chart patterns (6 scanners)

All six live in one module: `scanners/engine/batch2_overlay_scanners.py`, driven by
`scanners/engine/run_batch2_overlay_scan.py`.

| Scanner | What it looks for |
|---|---|
| `zanger_bull_flag` | Steep impulse, then a short orderly downward or sideways flag |
| `zanger_flat_channel` | Tight horizontal channel near highs with a clean upper boundary |
| `zanger_descending_channel` | Controlled descending channel after strength, ready to break its upper trendline |
| `zanger_inverted_head_shoulders` | Rounded reversal, higher right-side support, price near the neckline |
| `zanger_wedge_key_reversal` | Contracting wedge or key reversal suggesting supply exhaustion |
| `zanger_all_time_high_volume_surge` | New all-time high on exceptional volume |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py` (add `--no-refresh` to use
cached candles, `--asof YYYY-MM-DD` to force a scan date, `--top N` for row count).

**Track record:** none published. These are pattern *detectors* with no committed
portfolio simulation. To get one, replay them through
`scanners/engine/backtest_momentum_entry_scanners.py`, which is the frozen-rule
no-lookahead replay harness for the whole registry.

### Core thrust and pivot breakouts (3 scanners)

| Scanner | Real file | What it is |
|---|---|---|
| `pole_base` | `scanners/engine/eod_combined_scan.py` | Fast high-range high-volume thrust (the pole), then a shallow contracting low-volume base sitting near its pivot |
| `high_priority_prebreakout` | `scanners/engine/eod_combined_scan.py` | Recent impulse or absorption, 2–4 controlled pause sessions, structure intact, price within 0–6% of the trigger — the watch state just before a breakout |
| `livermore_pivot_system` | `scanners/engine/batch2_overlay_scanners.py` | Downtrend break, constructive reactions, then a decisive move through the pivotal price |

Run: `cd scanners/engine && python3 eod_combined_scan.py` (four core engines;
`--include-five-star` adds the five-star cheat setup, catalogued under
[`../confluence_composite_scoring/`](#confluence_composite_scoring)).

**Track record:** none published per scanner.

### N-day and 52-week-high breakout systems (4 backtested systems)

| System | Real file | What it is | Track record |
|---|---|---|---|
| Swing method 5 — 20-day Donchian breakout | `strategies/swing_methods/strat_breakout.py` | Close above the prior 20-day high, above the 200DMA, minimum liquidity | **The best of the seven swing methods tested**, and the biggest surprise of that study: 15.0% CAGR on the honest PIT universe vs 42.5% on the inclusion-biased union universe — and it still *loses* to equal-weight buy-and-hold at 19.0%. An external table had claimed −14.4% for this method. Source: `strategies/swing_methods/out/REPORT.md` |
| `method_5_nday_breakout` | `scanners/engine/backtest_swing_transcript_methods.py` | The same rule inside the Codex scanner workspace's own 7-method simulator | Diagnostic only; that harness runs on a current-universe panel with market-cap group proxies, so its CAGRs are not deployable (`scanners/registry/RESEARCH_SLEEVE_REGISTRY.md`, §5) |
| `sig_breakout` (FABLE-15 swing family) | `strategies/fable15/engine/sw.py` | N-day high break with a volume expansion filter, ATR stop and chandelier trail | IS 2020-07→2023-12: **35.3% CAGR, −38.8% MaxDD**. OOS 2024-01→2026-07: **16.4% CAGR, −27.7% MaxDD**. The only FABLE-15 swing sleeve that stayed positive out-of-sample. Computed from `strategies/fable15/results/swing_eq_breakout_{IS,OOS,full}.csv` |
| SWING-X — breadth-gated breakout | `strategies/fable15/engine/09_swingx.py` | Same breakout core plus: volume ≥ 2× 20d average, close > MA200, 6m momentum in the top tercile, ≥ ₹3 cr median 63d turnover, and a hard gate — no new entries unless the share of eligible stocks above their 200EMA clears the gate level. Breadth < 0.30 tightens every trail to 1.5× ATR. Max 8 positions, 1.5% risk each | Full period 2020-07→2026-07: **32.5% CAGR, −34.5% MaxDD, Sharpe 1.29**, from `strategies/fable15/results/swingx_eq_full.csv`. That is roughly the equal-weight benchmark's 32.9% over the same window (`bench_full.csv`) at a worse drawdown — the breadth gate did not pay for itself here |

Run: `cd strategies/swing_methods && python3 run_bench.py pit` (7 methods × universes;
`python3 run_sweep.py pit s7` for the 648-cell tuning sweep).
`cd strategies/fable15/engine && python3 08_swing.py` for all five FABLE-15 swing sleeves,
`python3 09_swingx.py` for SWING-X. Both need `features.parquet`, so run
`python3 01_clean.py && python3 03_features.py` first after any data refresh.

### Fresh-breakout screener templates (3 templates)

Real file for all three: `scanners/nifty500_screener/backend/app/signals/setups.py`.
Pattern primitives they lean on: `scanners/nifty500_screener/backend/app/indicators/patterns.py`
(bull/bear flag, tight consolidation, new-high cluster).

| Template | Trigger | Track record |
|---|---|---|
| `fresh_breakout_with_volume` | Today's high prints a 20-day Donchian high on > 1.5× average volume, RSI < 80, multi-timeframe aligned | **+3.23 pp mean 21-day alpha** in the PIT template head-to-head replay — the only clear keep of the nine templates, and the reason it is on the live watchlist. `scanners/nifty500_screener/README.md` |
| `52w_high_breakout` | Today's high prints a fresh 52-week high on > 1.3× volume, RSI < 85 | Did not survive the head-to-head; **not** on the live watchlist |
| `tight_coiled_spring` | Tight 10-day range, Bollinger width < 20th percentile, near 52w high, then a fresh breakout | Did not survive; catalogued primarily under [`../volatility_contraction_vcp/`](#volatility_contraction_vcp) |

Run: from `scanners/nifty500_screener/backend/`, `python3 -m app.jobs.backfill --all --workers 1`
then `uvicorn app.main:app --port 8000`. Validation harness:
`python3 -m scripts.template_head_to_head`.

Caveat carried from that project's README: six indicator columns
(`weinstein_stage`, `mtf_alignment_score`, `rs_vs_nifty_21d/63d`,
`momentum_acceleration`, `hurst_exponent`, `volume_trend`) are written only on each ticker's
latest bar and are NULL across all historical bars. The replay harness works around it by
recomputing from truncated OHLCV; ad-hoc historical queries cannot.

### Specified but not implemented (4)

Defined in `scanners/registry/ALL_MOMENTUM_SCANNERS.md`, no runnable code:

| ID | What it would do | Status |
|---|---|---|
| `high_tight_flag` | Exceptional prior advance, then a shallow short flag and breakout | `specification_proxy` — partly covered by `power_play` and `vcpswing_daily_flag` |
| `handle_pivot` | Short handle near a prior high, trigger on the handle high | `chat_specification` |
| `double_bottom_cheat` | Low-risk entry on a constructive second bottom before the neckline breakout | `chat_specification` |
| `ipo_young_leader_primary_base` | Young listed leader forming its first sound IPO base with improving RS and liquidity | `chat_specification`; needs IPO metadata |

Breakout *health* checks (`breakout_follow_through_quality`, `no_follow_through_warning`,
`breakout_20dma_violation`, `failed_breakout`) are catalogued under
[`../exit_policies/`](#exit_policies), since they judge a breakout after the fact.

---

## pullback_continuation

**The bet:** the trend is already established and the money is made by buying the *pause*
rather than the escape. A shallow, orderly, low-volume retracement into a rising average or a
prior structure is a discount on a stock that has already proven itself. Risk is tight because
the invalidation level is close.

Contrast with [`../breakout_patterns/`](#breakout_patterns) (buys the escape) and
[`../mean_reversion_reclaim/`](#mean_reversion_reclaim) (needs an actual violation and
recovery, not a controlled dip).

**Bias posture:** **full-period only — treat as in-sample** throughout. FABLE-15's `sig_pullback` sleeve carries the one documented split and it is the worst collapse in the repo — 44.7% in-sample, **−9.5% out-of-sample**. Taylor pullback on the honest point-in-time universe earns −0.5%, against an external claim of 77.4% that does not reproduce under realistic fills.

### Short pause / reversal continuation (3 scanners)

| Scanner | Real file | What it is |
|---|---|---|
| `short_reversal_3_5d` | `scanners/engine/eod_combined_scan.py` | Uptrending stock with a 3–5 session pause or pullback, closing in the upper part of its candle, breaking or nearly breaking the recent high. Aliases: `short_reversal`, `3-5d-reversal` |
| `absorption_memory_watch` | `scanners/engine/eod_combined_scan.py` | Remembers a recent demand/absorption bar, then accepts a later quiet pause or reclaim near that pivot |
| `stair_step_continuation` | `scanners/engine/batch2_overlay_scanners.py` | Repeated advance–pause–advance steps with higher lows and controlled pullbacks |

Run: `cd scanners/engine && python3 eod_combined_scan.py`, and
`python3 run_batch2_overlay_scan.py` for the stair-step scanner.

**Track record:** none published per scanner. Replay via
`scanners/engine/backtest_momentum_entry_scanners.py`.

### Daily flag / VCPSwing family (3 entries)

| Entry | Real file | What it is |
|---|---|---|
| `vcpswing_daily_flag` | `scanners/engine/daily_flag_screener.py` | Strong prior advance, then a shallow flag riding the 10/20 EMA, contraction near the averages, then expansion or pivot readiness. Aliases: `daily-flag-breakout`, `daily-flag-momentum-entry`, `daily-flag-watch` |
| `vcpswing_daily_flag_strict` | `scanners/engine/daily_flag_screener.py` | Stricter thresholds, higher precision. Configuration variant of the above |
| `vcpswing_daily_flag_adaptive` | `scanners/engine/backtest_daily_flags.py` | Adaptive variant used in the Jan–June backtest |

Run: `cd scanners/engine && python3 daily_flag_screener.py`; backtest with
`python3 backtest_daily_flags.py`.

**Track record:** a Jan–June backtest was run (that is what the adaptive variant was tuned
on) but no summary table survived into this repo. Treat the adaptive variant as tuned and
therefore optimistic until re-run.

### Taylor pullback and flag/pennant swing methods (4 entries)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| Swing method 3 — Taylor pullback | `strategies/swing_methods/strat_taylor.py` | Taylor 3-day-cycle proxy: buy two consecutive lower closes inside a rising 50/200DMA trend | **The headline debunk of the whole swing study.** An external table claimed 77.4% CAGR. Independently replicated: **+3.5% on the biased universe, −0.5% on PIT**, with a fine 54% hit rate destroyed by ~2,000 trades in 3 years at 0.2%/side. Removing costs alone lifts it to +35.7%, which locates the entire external claim in cost-free or optimistic fills. `strategies/swing_methods/out/REPORT.md` §1 |
| Swing method 4 — flag/pennant proxy | `strategies/swing_methods/strat_flag.py` | ≥12% impulse, then a 5-day range under 8%, pullback under 10%, support near the 20DMA | +10.8% biased / **+1.0% PIT**, against a 19.0% equal-weight benchmark. Same source |
| `method_3_taylor_pullback`, `method_4_flag_pennant_proxy` | `scanners/engine/backtest_swing_transcript_methods.py` | The same two rules inside the Codex 7-method simulator | Research diagnostic only — current-universe panel with market-cap group proxies (`scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` §5) |
| `sig_pullback` (FABLE-15 swing family) | `strategies/fable15/engine/sw.py` | Pullback into the rising short EMA inside a Stage-2 trend, ATR stop and chandelier trail | IS 2020-07→2023-12: **44.6% CAGR** — the best in-sample of the five FABLE-15 swing sleeves. OOS 2024-01→2026-07: **−9.5% CAGR, −51.2% MaxDD**. A textbook in-sample/out-of-sample collapse; do not deploy. From `strategies/fable15/results/swing_eq_pullback_{IS,OOS}.csv` |

Run: `cd strategies/swing_methods && python3 run_bench.py pit`;
`cd strategies/fable15/engine && python3 08_swing.py` (needs `01_clean.py` → `03_features.py`
first).

### Screener pullback templates (2 entries)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `pullback_to_support_in_uptrend` | `scanners/nifty500_screener/backend/app/signals/setups.py` | Stage-2 leader pulling back to EMA21/EMA50 with RSI 35–55 and non-decelerating momentum | On the live watchlist. It survived selection but was not a clear winner in the head-to-head; the honest verdict in `scanners/nifty500_screener/README.md` is that the active-template union still trailed a naive trailing-63d momentum baseline by −2.07 pp mean 21-day alpha across the four replay dates |
| 5-bar fractal pullback profiler | `scanners/nifty500_screener/backend/app/signals/pullback.py` | Not a signal — builds each stock's own drawdown-from-rolling-peak distribution, so "how deep is a normal pullback for *this* stock" is answered per name (509 profiles in the DuckDB `pullback_profile` table) | This per-stock base-rate layer is the screener's genuine differentiator, per its README |

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1`, then
`python3 -m scripts.template_head_to_head` for the validation replay.

### Cross-references

- `three_six_seven_composite` (`scanners/engine/strategy_3_6_7_signals.py`) counts the Taylor
  pullback as one of its three votes; its primary style is
  [`../time_series_trend/`](#time_series_trend).
- `low_cheat` and `stage2_ema_pullback_cheat` are pullback entries by construction but are
  qualified by contraction and stage respectively — see
  [`../volatility_contraction_vcp/`](#volatility_contraction_vcp) and
  [`../stage_analysis_weinstein/`](#stage_analysis_weinstein).
- `pullback_to_ema21_in_uptrend` is a *base-rate event*, not a template — see
  [`../confluence_composite_scoring/`](#confluence_composite_scoring).

### Specified but not implemented (1)

| ID | What it would do | Status |
|---|---|---|
| `gap_up_pullback_cheat` | Buy the first controlled pullback after a supported gap-up while the gap and VWAP hold | `chat_specification`; needs intraday data. `scanners/registry/ALL_MOMENTUM_SCANNERS.md` |

---

## volatility_contraction_vcp

**The bet:** before a real move, supply dries up in a measurable way — each pullback inside the
base is shallower than the last, the range tightens, and volume contracts into the pivot. The
contraction *sequence* is the qualification; the breakout is just the trigger. This is
Minervini's VCP and its relatives.

Contrast with [`../breakout_patterns/`](#breakout_patterns), which fires on the escape
without requiring a measured contraction, and with
[`../accumulation_volume/`](#accumulation_volume), which reads the volume footprint
standalone rather than as part of a base.

**Bias posture:** **full-period only — treat as in-sample** for every scanner here. FABLE-15's `sig_vcp` sleeve has the documented split: 26.8% in-sample, **−8.4% out-of-sample**. The VCP sleeve is also the drag inside EQ-STACK (11.8% full-period on its own). Contraction is a real phenomenon; it did not survive the 2024-26 window here.

### The Minervini family (7 scanners)

Implementation: `scanners/engine/minervini_scanners.py` (45 KB, the logic) driven by
`scanners/engine/run_minervini_scan.py`.
Specs: `scanners/registry/MINERVINI_SCANNER_DEEP_SPEC.md` and
`scanners/registry/MINERVINI_SCANNER_BLUEPRINT.md` (both linked here).

| Scanner | Role | What it looks for |
|---|---|---|
| `stage2_trend_template` | universe gate | Price/moving-average alignment of an advancing Stage-2 stock plus relative strength. Used as internal context; the live runner does not normally emit it standalone. Catalogued under [`../stage_analysis_weinstein/`](#stage_analysis_weinstein) |
| `vcp_footprint` | universe gate | Multiple contractions with shrinking volatility and constructive structure. Also internal context |
| `dryup_at_pivot` | entry | Volume dry-up while price tightens immediately below a valid pivot |
| `vcp_pivot_breakout` | entry | Actual price breakout through a VCP pivot with participation |
| `low_cheat` | entry | Early lower-risk entry *before* the formal pivot, as price reclaims a tight internal level |
| `power_play` | entry | Exceptional short-term thrust followed by a very shallow, very tight pause |
| `flag_breakout` | entry | Strong impulse, orderly flag, then breakout or reclaim through flag resistance |

Run: `cd scanners/engine && python3 run_minervini_scan.py`.

**Track record:** none published. The deep spec and blueprint document the *intended*
behaviour in detail, but no portfolio simulation of the Minervini stack survives in this repo.
The available honest path is `scanners/engine/backtest_momentum_entry_scanners.py`, a
frozen-rule no-lookahead replay of the registry.

### Contraction and tightness overlays (3 scanners)

All in `scanners/engine/batch2_overlay_scanners.py`, driven by
`scanners/engine/run_batch2_overlay_scan.py`.

| Scanner | Role | What it looks for |
|---|---|---|
| `inside_days_3_weeks_tight` | entry | Inside-day compression, or three unusually tight weekly closes |
| `base_on_base` | entry | A second compact base forming above or immediately after an earlier one |
| `time_compression_rejection` | quality filter | Rejects loose V-shaped recoveries; rewards time spent tightening constructively |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`.

**Track record:** none published.

### The VCP swing sleeve, backtested (2 entries)

This is the one place in the repo where a VCP-style rule has a committed equity curve.

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `sig_vcp` | `strategies/fable15/engine/sw.py` (run via `08_swing.py`) | Contraction-into-pivot signal on the FABLE-15 panel, traded with an ATR hard stop and chandelier trail, 25 slots | IS 2020-07→2023-12: **26.8% CAGR, −27.8% MaxDD**. OOS 2024-01→2026-07: **−8.4% CAGR, −35.9% MaxDD**. Computed from `strategies/fable15/results/swing_eq_vcp_{IS,OOS}.csv` |
| VCP sleeve inside EQ-STACK | `strategies/fable15/engine/10_stack.py` | The same signal as the 30% satellite of the EQ-STACK dual-hedge book (70% FABLE-15 momentum core + 30% VCP), optionally regime-gated for new entries with panic-tightened trails in crashes | Sleeve alone, full period 2020-07→2026-07: **11.8% CAGR, −37.1% MaxDD, Sharpe 0.84** (`strategies/fable15/results/nav_stack_vcp_full.csv`) against the momentum core's 42.7% / Sharpe 1.63. **The VCP sleeve is a drag on the stack, not a diversifier** — the blended 2-way book earns 33.2% versus 42.7% for the core alone. It is kept because the overlay hedges, not the VCP sleeve, are what defended 2025–26; see [`../regime_overlays_hedges/`](#regime_overlays_hedges) |

Run: `cd strategies/fable15/engine && python3 01_clean.py && python3 03_features.py`, then
`python3 08_swing.py` (per-sleeve IS/OOS) or `python3 10_stack.py oos` (locked stack on OOS +
full period). `python3 10_stack.py is` runs the small in-sample tuning grid — tune only there.

### Screener compression template (2 entries)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `tight_coiled_spring` | `scanners/nifty500_screener/backend/app/signals/setups.py` | Volatility-compressed near 52-week highs — Bollinger width under the 20th percentile, volatility regime "compressed", multi-timeframe aligned — buy the fresh breakout | Failed the PIT template head-to-head and is **not** on the live watchlist. `scanners/nifty500_screener/README.md` |
| Volatility-regime classifier | `scanners/nifty500_screener/backend/app/indicators/volatility_regime.py` | Labels each bar compressed / expanding / elevated; the primitive the coiled-spring template gates on | Indicator, no standalone record |

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1`, then
`python3 -m scripts.template_head_to_head`.

### Cross-references

- `dryup_at_pivot` and `volume_dry_up_standalone` are the same idea at two levels of
  qualification; the standalone version lives in
  [`../accumulation_volume/`](#accumulation_volume).
- `vcpswing_daily_flag` is a *daily-timeframe* flag rather than a multi-week VCP base and is
  catalogued in [`../pullback_continuation/`](#pullback_continuation).
- `base_count_late_stage_risk` (penalise a fourth or fifth base in one Stage-2 campaign) is
  spec-only and lives in [`../stage_analysis_weinstein/`](#stage_analysis_weinstein).

---

## stage_analysis_weinstein

**The bet:** a stock is in exactly one of four stages — basing, advancing, topping, declining —
and almost all the money is made by owning Stage 2 and nothing else. Stage is therefore a
*gate* rather than a signal: it decides eligibility, and a separate setup decides timing.
Weinstein's framework, usually read on weekly bars, with Minervini's Trend Template as the
operational test.

**Bias posture:** **full-period only — treat as in-sample**. FABLE-15's `sig_stage2` sleeve carries the split: 14.2% in-sample, **−4.2% out-of-sample**. Stage analysis is best read as an eligibility gate whose value is avoiding losers, which a CAGR column measures badly.

### Stage-2 gates (3 entries)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `stage2_trend_template` | `scanners/engine/minervini_scanners.py`, run via `scanners/engine/run_minervini_scan.py` | Minervini's Trend Template: price and moving-average alignment consistent with an advancing Stage-2 stock, plus relative strength. Marked `implemented_context` — the live runner uses it internally to gate the other Minervini setups rather than emitting it as a standalone signal | None published. `scanners/registry/MINERVINI_SCANNER_DEEP_SPEC.md` documents the intended thresholds |
| Weinstein stage classifier | `scanners/nifty500_screener/backend/app/indicators/stage_analysis.py` | Per-bar stage label (1–4) feeding the screener's Tier-1 trend summary; several templates require Stage 2 | Indicator, no standalone record. **Known bug:** `weinstein_stage` is written only on each ticker's latest bar and is NULL across all ~222 k historical bars, so historical stage queries do not work without recomputing from truncated OHLCV. Documented in `scanners/nifty500_screener/README.md` |
| `sig_stage2` | `strategies/fable15/engine/sw.py`, run via `strategies/fable15/engine/08_swing.py` | Stage-2 entry as one of the five FABLE-15 swing sleeves, traded with ATR stop and chandelier trail | IS 2020-07→2023-12: **14.2% CAGR, −23.1% MaxDD**. OOS 2024-01→2026-07: **−4.2% CAGR, −37.4% MaxDD**. The weakest positive in-sample sleeve and negative out-of-sample. From `strategies/fable15/results/swing_eq_stage2_{IS,OOS}.csv` |

Templates in `scanners/nifty500_screener/backend/app/signals/setups.py` that require Stage 2:
`pullback_to_support_in_uptrend`, `oversold_in_uptrend`, `relative_strength_leader`. Each is
catalogued under its own style; the stage requirement is the shared gate.

Run: `cd scanners/engine && python3 run_minervini_scan.py`.
`cd strategies/fable15/engine && python3 08_swing.py` (after `01_clean.py` → `03_features.py`).

### Stage failure as an exit rule (2 policies)

| Policy | Real file | What it is | Track record |
|---|---|---|---|
| `w_stage2_structural_off` | `scanners/engine/backtest_exit_rule_matrix.py` | Exit when the looser structural Stage-2 definition turns false | 4,752 trades on 1,058 symbols: **31.8% win rate, +34.0% average return, 136-day average hold**. Identical in every column to `w_close_below_40ema` — on this data the structural Stage-2 test and a weekly close below the 40-week EMA are the *same rule*. `results/prior_research/exit_rules/exit_rule_matrix_summary.csv` |
| `w_stage2_strict_off` | `scanners/engine/backtest_exit_rule_matrix.py` | Exit when the strict weekly Stage-2 definition turns false | Genuinely different and much faster: 6,763 trades, **35.0% win rate, +18.1% average return, 54-day average hold**. Strictness buys you a higher hit rate and halves the average win — the trade-off runs all the way through that matrix |

Run: `cd scanners/engine && python3 backtest_exit_rule_matrix.py` (defaults to
`scanners/engine/data/watchlist_db/daily_ohlcv.parquet`, which symlinks to the canonical panel, so it runs
out of the box). Full family in [`../exit_policies/`](#exit_policies).

### Specified but not implemented (3)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`:

| ID | What it would do | Status |
|---|---|---|
| `stage2_ema_pullback_cheat` | Established Stage-2 stock pulls back to its rising 10/20/40-week EMA support for a tight-risk campaign entry. Alias `stage2_40w_cheat_entry` | `chat_specification`; overlaps `low_cheat` and `five_star_cheat` |
| `base_count_late_stage_risk` | Count successive bases in one Stage-2 campaign and penalise late-stage fourth/fifth bases | `chat_specification` |
| `stage4_serial_gapper_avoid` | Reject Stage-4 downtrends and serial gap-prone names even when a short-term bounce appears | `chat_specification` |

### Archived: the shaktimaan weekly stage+tag system (1, do not treat as available)

`ARCHIVED_shaktimaan_LOST_SOURCE` → **deleted 2026-08-02** with the rest of `archive/`; recoverable from git history only (see `results/record/provenance/DELETIONS.md` §Pass 4)

A weekly Weinstein-style stage+tag experiment. **Its source code is lost** — it was never
git-tracked and only `.pyc` bytecode survived. What is preserved is the bytecode plus a full
disassembly and string dump (`pyc_only/`, `disassembly/*.dis.txt`) for possible future
reconstruction. It is *not* a strategy you can run, and it is listed here only so the stage
family is complete. Provenance: `results/record/provenance/SOURCES.md`, known-issue 1.

Its research conclusions do not live in this repo. From session notes: three rounds were run;
the baseline lost to equal-weight buy-and-hold, it worked better as a risk overlay than as a
selection system, and a round-3 variant combining a 20th-percentile pullback entry with a
40-week exit beat buy-and-hold out-of-sample. Treat all of that as unverified until the source
is reconstructed.

### Cross-references

- The Minervini setups gated by `stage2_trend_template` are in
  [`../volatility_contraction_vcp/`](#volatility_contraction_vcp).
- `pct_above_200_day` and the breadth composites are the *market-level* analogue of a stage
  gate — see [`../regime_overlays_hedges/`](#regime_overlays_hedges).
- Columbia's `trend_quality` sleeve (`strategies/columbia/code/sleeves.py`) scores trend
  persistence cross-sectionally rather than labelling stages; see
  [`../cross_sectional_ranking/`](#cross_sectional_ranking).

---

## cross_sectional_ranking

**The bet:** momentum is a *race*. Score every eligible stock in the universe on the same
metric each period, hold the top N, drop the rest. Nothing here cares whether a single stock's
trend is up in absolute terms except as an eligibility gate — what matters is its rank against
its peers. This is the style with by far the most committed, audited track record in the repo.

Contrast with [`../time_series_trend/`](#time_series_trend), where each stock's own trend
sign sets its own position independently of every other stock.

### FABLE-15 — the locked production system (1 system, 4 files)

Spec locked 2026-07-14. 15 names, ATR-sized with a 12% weight cap. Score = risk-adjusted
momentum (30% 3-month + 70% 6-month) + 25% volume accumulation/surge + fast-RRG sector bonus
(±0.10), gated by close > EMA200 and 6-month momentum > 0, with a crash-only regime filter.
Weekly rebalance, executed at the *next* session's close.

| File | Role |
|---|---|
| `strategies/fable15/engine/bt.py` | The engine: scoring, weekly rebalance, ATR sizing, RRG bonus, cost model. Signals at the rebalance close, fills at the next close, costs on traded notional |
| `strategies/fable15/engine/05_insample.py` | In-sample tuning grid, 2020-07-01 → 2023-12-31 only |
| `strategies/fable15/engine/06_oos.py` | Locked spec applied to OOS (2024-01-01 → 2026-07-10) and the full period. No tuning here |
| `strategies/fable15/engine/07_scan.py` | Live scanner: prints today's target portfolio and weights |

Run: `cd strategies/fable15/engine && python3 01_clean.py && python3 03_features.py && python3 07_scan.py`.
The derived caches (`features.parquet`, `ohlcv_clean.parquet`) were deliberately not copied into
this repo, so the first two steps are mandatory after any data refresh.

**Track record**, computed from the committed curves of record in `strategies/fable15/results/`:

| Window | CAGR | MaxDD | Sharpe | Equal-weight benchmark |
|---|---|---|---|---|
| Full 2020-07 → 2026-07 (`nav_full.csv`) | **42.7%** | −38.6% | 1.63 | 32.9%, −24.4%, 1.65 (`bench_full.csv`) |
| In-sample 2020-07 → 2023-12 (`nav_is.csv`) | 68.2% | −25.9% | 2.25 | 47.4%, −21.2%, 2.36 |
| **Out-of-sample 2024-01 → 2026-07** (`nav_oos.csv`) | **12.1%** | −38.6% | 0.63 | **14.9%**, −24.4%, 0.80 |

Read that table honestly: the full-period 42.7% is genuine arithmetic on an out-of-sample-tested
spec, but out-of-sample the system *underperformed* an equal-weight hold of the same eligible
universe on both return and Sharpe, at a much worse drawdown. The in-sample Sharpe never beat
the benchmark either. Its documented strength is catching specific waves (the session notes
credit CUPID, metals and AI-datacentre names); its documented weakness is the OOS gap.

Also here: `nav_ensemble.csv` (28.0% CAGR, Sharpe 1.24, 2021+) and `nav_ssrsfam_clone.csv`
(33.0% CAGR, Sharpe 1.34), the latter belonging to the SSR reverse-engineering family below.

### Columbia long-only alpha sleeves (6 sleeves)

Real file: `strategies/columbia/code/sleeves.py`; runner
`strategies/columbia/code/run_sleeves.py`. All on the point-in-time Nifty 500 (1,038 historical
members including delisted names), net of ~13 bps/side Groww delivery costs, signals lagged one
full trading day.

| Sleeve | Function | What it ranks on |
|---|---|---|
| CSMOM top-50 | `csmom_rank` | 12-month return skipping the most recent month, top 50 equal-weight — deliberately mirrors the official Momentum 50 index |
| CSMOM vol-scaled | `csmom_volscaled` | Same ranking, positions scaled to a volatility target |
| Momentum + low volatility | `mom_lowvol` | Top 100 by momentum, keep the calmer half by realised volatility |
| 52-week high | `fifty_two_week_high` | Proximity to the 52-week high (default threshold 0.95) |
| Trend quality | `trend_quality` | Slope/R² style persistence of the 126-day trend |
| Changepoint-lite | `changepoint_lite` | Switches exposure when a lightweight regime test fires |

**Track record** (from `strategies/columbia/docs/FINAL_REPORT.md` §4, post-audit; benchmarks
over 2014–2026: NIFTY 500 TRI 14.4% CAGR / Sharpe 0.92, NIFTY500 Momentum 50 TRI 21.8% / 1.07):

| Book | Freq | CAGR | Sharpe | Excess Sharpe | MaxDD | H1/H2 Sharpe |
|---|---|---|---|---|---|---|
| Momentum + low-vol top-100 EW | Q | **26.5%** | 1.43 | 1.06 | −37% | 1.57 / 1.37 |
| CSMOM top-50 EW | Q | 23.6% | 1.09 | 0.75 | −42% | 0.95 / 1.19 |
| Momentum + low-vol, vol-scaled | M | 12.4% | 1.52 | 0.70 | −16% | — |

Three things that report insists on and this README repeats. CSMOM top-50's monthly returns
correlate **0.92 with the real Momentum 50 index**, which validates the whole engine rather
than just that sleeve. The vol-scaled book's 1.52 Sharpe collapses to 0.70 once you deduct the
~6.5% Indian cash yield — it is a drawdown damper, not a Sharpe leader. And a
best-of-~400-configurations selection warrants a 0.2–0.35 Sharpe haircut, putting the honest
forward expectation for the equal-weight books at roughly 20–23% CAGR and Sharpe 1.0–1.1.

By universe (`FINAL_REPORT.md` §12): the momentum + low-vol family wins everywhere below large
caps — Midcap 150 31% CAGR / 1.41 Sharpe vs a 16% baseline (the cleanest alpha found),
Smallcap 250 27% vs 14%, Microcap 250 33% vs 22% — and on the Nifty 100 **no algorithm beats
the equal-weight baseline at all**.

Run: `cd strategies/columbia/code && python3 run_sleeves.py`. First run rebuilds panel caches
(~10 min). Read `strategies/columbia/docs/AUDIT.md` before quoting any Sharpe.

### Controlled momentum — the anti-overextension book (1 sleeve)

Real files: `strategies/columbia/code/controlled_momentum.py`, run via `run_controlled.py`.

A points system rather than a single metric. A stock must sit above its 200-day average with a
positive 6-month return and near its yearly high, then earns points for controlled volatility,
small candle wicks, mild extension and healthy RSI. Top 20 held, monthly by design.

**Track record:** **30.1% CAGR, Sharpe 1.51, −35% MaxDD**, split-half stable at 1.56 / 1.47 —
the highest CAGR of the base sleeves. Confidence is marked HIGH *with a concentration caveat*:
it holds only 20 names. The related low-vol top-25 book's headline 36.5% CAGR comes from
collapsing to a **median of four holdings and a minimum of one**; imposing a 15-name floor cuts
it to 26% and simultaneously improves its 2026 out-of-sample result from −6.0% to +3.3%. Plan
around the floored number.

The fiscal-year walk-forward holdout (`run_holdout.py`, `FINAL_REPORT.md` §7) is the cleanest
forward test in the repo: at nine April-1 cutoffs, the configuration ranking first on
trailing-only data was the controlled top-20 monthly book with the SMA20 filter **every single
year**, and that frozen pick was positive in eight of nine forward years, including +12.3% in
FY2019-20 when the index fell 26.6%. But fine-grained rank correlation between trailing and
forward performance is essentially zero — trust the top of the distribution, not a precise
ranking.

### Boost overlay (1)

`strategies/columbia/code/boost.py`, run via `run_boost.py` — an overlay that lifts long-only
CAGR and Sharpe on top of a selection sleeve. Results land in `strategies/columbia/results/`.
Documented in `strategies/columbia/code/README.md`; no standalone headline in FINAL_REPORT, so
treat it as research tier.

### Adaptive momentum — 7 ranking models (7 models)

Real file: `scanners/engine/adaptive_momentum_scanner.py`. All variants first require positive
63-day return, close above a rising 200DMA, fresh prices, and ≥ ₹5 crore average traded value;
cross-sectional feature percentiles then combine into a weekly portfolio score.

| Model | Emphasis |
|---|---|
| `baseline_sharpe252` | Pure 252-day risk-adjusted momentum |
| `balanced_relative_strength` | Blend of 63/126/189/252-day absolute momentum ranks |
| `risk_adjusted_multi_horizon` | 126/189/252-day Sharpe plus 200DMA slope |
| `dual_horizon_quality` | Slow Sharpe, medium/fast return, rising 200DMA, 52w-high proximity |
| `slow_momentum_fast_confirmation` | Persistent 189/252-day momentum with 63-day confirmation |
| `low_risk_persistent_momentum` | Persistent medium/slow momentum, rising trend, lower recent vol |
| `robust_training_ensemble` | Conservative predeclared ensemble dominated by slow Sharpe |

Run: `cd scanners/engine && python3 adaptive_momentum_scanner.py --portfolio-size 30 --cost-bps 15`.

**Track record** — 2025 used for selection, 2026 untouched out-of-sample
(`results/prior_research/adaptive_momentum/REPORT.md`, 27 weeks, Thursday-close information,
next-open fills, equal weight, 15 bps one-way):

| Model | OOS 2026 annualised | Sharpe (rf=0) | MaxDD |
|---|---|---|---|
| `slow_momentum_fast_confirmation` | 46.4% | 1.92 | −9.9% |
| `risk_adjusted_multi_horizon` | 45.4% | 1.88 | −10.5% |
| `baseline_sharpe252` (baseline) | 39.4% | 1.77 | −10.4% |
| `low_risk_persistent_momentum` (**the one actually selected**) | 30.7% | 1.47 | −12.0% |

The verdict in that report is the honest one: **no validated upgrade.** The model chosen using
only 2025 data finished *below* the simple 252-day Sharpe baseline in untouched 2026. The
top row is a post-hoc candidate, not a promotion. 27 weeks is also too short to separate these.

### SSR Maverick reverse-engineering (5 models + 1 clone curve)

A family that reverse-engineers an external ranked portfolio from its published weekly
holdings. Research tier by construction — these reconstruct behaviour from observable outputs
and make no claim on the undisclosed production algorithm
(`scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` §6).

| Model | Real file | What it does |
|---|---|---|
| `ssr_maverick_clone` | `scanners/engine/ssr_maverick_clone.py` | Behavioural clone over 42–252-day return, Sharpe, Sortino, Calmar, slope/R² and modified-Sharpe rankings with trend, liquidity, entry-rank and incumbent buffers |
| `ssr_modified_sharpe_policy_search` | `scanners/engine/ssr_modified_sharpe_policy_search.py` | Searches the volatility penalty/exponent and incumbent buffer around the inferred Sharpe-like rule |
| `ssr_dual_horizon_search` | `scanners/engine/ssr_dual_horizon_search.py` | Slower momentum for entry, faster deterioration measures for exit |
| `ssr_hidden_factor_search` | `scanners/engine/ssr_hidden_factor_search.py` | Walk-forward interpretable classifier: which technical factors explain observed additions and removals |
| `ssr_maverick_meta_fit` | `scanners/engine/ssr_maverick_meta_fit.py` | Diagnostic logistic/tree learner for transformations the hand-built clone is missing |

Run: `cd scanners/engine && python3 ssr_maverick_clone.py` (and siblings). Supporting artefacts
in `results/prior_research/ssr_maverick/`: `model_leaderboard.csv`, `actual_holdings.csv`,
`nifty750_point_in_time_membership.csv`, `DEEP_RECONSTRUCTION.md`, `reconstruction_report.md`.
The PIT membership builder is `scanners/engine/build_nifty750_pit.py`
([`../_infrastructure/`](#_infrastructure)).

**Track record:** the FABLE-15 project's independent clone curve
(`strategies/fable15/results/nav_ssrsfam_clone.csv`) does **33.0% CAGR, −34.0% MaxDD,
Sharpe 1.34** over 2021-01 → 2026-07. Per-model fit quality is in the leaderboard CSV, not
here. `ssr_buffered_cash_forensics.py` infers the cash/regime side of the same product and is
catalogued in [`../regime_overlays_hedges/`](#regime_overlays_hedges).

### Screener RS/momentum rank templates (4 entries)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `momentum_leader` | `scanners/nifty500_screener/backend/app/signals/setups.py` | Top 10% by 63-trading-day return, ADX > 25, close above EMA21 | **+2.34 pp mean 21-day alpha** in the PIT head-to-head; on the live watchlist. It replaced `relative_strength_leader`, which scored **−1.08 pp** |
| `relative_strength_leader` | same file | Top-quartile RS with positive absolute and relative momentum, liquidity, Stage-2 trend, no overextension cliff | −1.08 pp; dropped from the live watchlist |
| RS engine | `scanners/nifty500_screener/backend/app/indicators/relative_strength.py` | RS vs Nifty (21d/63d) and vs sector; 8 working sector indices, 98% coverage on `rs_vs_sector_21d` | Indicator. 189 of 503 stocks are tagged sector "Other" and fall back to vs-Nifty |
| Momentum quality | `scanners/nifty500_screener/backend/app/indicators/momentum_quality.py` | Momentum acceleration / quality scoring used by the RS templates | Indicator. `momentum_acceleration` is one of the six columns NULL on historical bars |

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1`, then
`python3 -m scripts.template_head_to_head`.

### Zohren-style ranking sleeves (11, artifact only)

Eleven portfolio-ranking sleeves — `changepoint_lite_switch`, `dmn_cpd_linear_proxy`,
`dmn_linear_sharpe_proxy`, `intermediate_w0_slow`, `intermediate_w05_blend`,
`intermediate_w1_fast_revert`, `macd_vol_norm`, `moskowitz_252_vol_scaled`,
`slow_mom_fast_revert`, `transformer_attention_proxy`, `tsmom_vol_scaled` — are listed in
`scanners/registry/ALL_MOMENTUM_SCANNERS.md` with status **`artifact_only`**: saved rankings
exist but no reproducible runner is present in the scanner workspace. Their *reproducible*
implementations are Columbia's, in [`../time_series_trend/`](#time_series_trend), which is
where they are catalogued. Do not count them twice.

### Cross-references and unresolved

- `leadership_rs_rank_gate` (keep high-RS leaders, reject laggards) and
  `rs_during_market_correction` (find stocks holding flat while the market corrects) are
  `chat_specification` only — `scanners/registry/ALL_MOMENTUM_SCANNERS.md`.
- `aspera_score_unresolved`: the phrase "Aspera score scanner" was used but no stable formula
  was ever found. Preserved as `unresolved`; no formula was invented for it.
- Universe-breadth studies that change *which* names get ranked (`run_universe_expand.py`,
  `run_index_universes.py`, `run_totalmarket_exante.py`, `pit_universe.py`) are in
  [`../_infrastructure/`](#_infrastructure).

### Added 2026-07-26 (late consolidation)

- **momentum_live/** → `strategies/momentum_live/` — Conviction Rotation 7/3 (production
  baseline, advertised at 45.8% CAGR strict net on its own top-700 observed-calendar
  universe) + 7 sibling rotation specs. **The backtest artefacts behind every one of those
  numbers are gitignored upstream and are not present here**, so the siblings are catalogued
  as spec-only. That README also concedes the top-700 proxy universe inflates against PIT and
  gives its own PIT figures — 28.4% observed-calendar, 23.3% monthly, **−4.1% over 2024-26** —
  which our independent 22.3% port corroborates. An earlier version of that pipeline carried a
  confirmed lookahead bug, since fixed. Two of them are not new strategies at all: `baseline_score_top10` and the
  consensus overlays are the same builders as Columbia's `build_fresh` and `build_consensus`,
  and are catalogued once, there.
- **hitpicks/** → `strategies/hitpicks/` — V6 9-point bull score, 264-stock curated
  universe + sector ETF sleeves, monthly rebalance + weekly stops. **The only strategy in
  this repo with a genuine walk-forward test**: three independent windows (2020-21, 2022-23,
  2024-26) in `strategies/hitpicks/results/EXPERIMENT_SUMMARIES.md`. Its own PIT run with friction
  gives **16.8% CAGR** at the production 8-position book (Sharpe 0.92, −27.8% DD; 15-position
  variant 1.02 / −20.4%) — `strategies/hitpicks/results/EXPERIMENT_SUMMARIES.md`, section `production_baseline_8pos_friction/summary.md`.
  That is the honest headline for this strategy, not the 27.2% below, and not the 32.9%
  hand-curated-universe figure that circulates as a hindsight diagnostic. The walk-forward is
  also a warning: its configuration ranks barely survive between windows (0.18 / −0.25 / 0.52).

Both are **also native builtins on the unified engine** as of 2026-07-26
(`backtest/ported_strategies.py`), so they can be compared against everything else
in this repo under one execution model, one itemised cost model and one
no-lookahead guarantee. Full-period runs, 2020-06-01 to 2026-07-24, net:

| builtin | universe | CAGR | Sharpe | max DD | exposure | run |
|---|---|---|---|---|---|---|
| `rotate3_conviction` | PIT Nifty-500 | 22.3% | 1.09 | −30.0% | 97% | `backtest/outputs/rotate3_conviction_full/` |
| `hitpicks_v6` | full watchlist | 27.2% | 1.53 | −24.6% | 63% | `backtest/outputs/hitpicks_v6_full/` |

Read those two rows against each other carefully. Only `rotate3_conviction` is
PIT; the hitpicks run is on the current watchlist and is survivorship-biased, and
its book is only 63% invested on average. **Do not quote the 27.2%** — hitpicks' own
PIT-with-friction number is 16.8%, and the gap between those two figures is the
survivorship bias, measured. The 22.3% port number is likewise far below the 45.8%
momentum-live advertises for the same rule; the artefacts behind that figure are
gitignored and absent here, so 22.3% is the one that can be checked.

Bias posture, stated plainly: `rotate3_conviction` and `mom126_top15` are
**full-period only — treat as in-sample**; `hitpicks_v6` is **walk-forward validated**
in its own stack but not on this engine. Rules and deviations:
`results/record/provenance/TAXONOMY.md` §2a entries 2 and 3.

---

## time_series_trend

**The bet:** each asset's own past return predicts its own future return. Estimate the trend in
the asset, size the position by inverse volatility, hold it while the trend persists. No race
against other stocks — a stock can be held simply because *it* is trending, even if everything
else is trending harder. This is Moskowitz-style TSMOM and Zohren's Oxford line of work that
replaces the two hand-built steps with a network trained on a Sharpe objective.

Contrast with [`../cross_sectional_ranking/`](#cross_sectional_ranking), where only rank
matters.

**Bias posture:** mixed. The two neural models (`dmn.py`, `dmn_v2.py`) are genuinely **walk-forward validated** and the honest verdict is that they do not pay after costs. The classical books (TSMOM, MACD, intermediate) and the seven swing methods are **full-period only — treat as in-sample**, though all of them are at least measured on the point-in-time universe. Only one tuned cell of swing method 7 has a documented in-sample/out-of-sample split.

### Classical time-series signals (5 signals)

Real file: `strategies/columbia/code/strategies.py`; runner `run_classical.py`.
All on the point-in-time Nifty 500, one-day signal lag, net of ~13 bps/side.

| Signal | Function | Rule |
|---|---|---|
| Long-only vol-scaled | `long_only` | Hold every current member sized to a 15% vol target — the naive baseline |
| TSMOM | `tsmom` | Long where trailing 12-month return is positive, inverse-vol sized (Moskowitz) |
| Intermediate w=0 / 0.5 / 1 | `intermediate` | Blend the 12-month trend sign with the 1-month sign at weight w, so the signal turns faster near reversals |
| MACD (Baz et al.) | `macd` | Average three volatility-normalised exponential crossover signals at different speeds |

**Track record** (`strategies/columbia/docs/FINAL_REPORT.md` §4; benchmarks 2014–2026:
NIFTY 500 TRI 14.4% / Sharpe 0.92):

| Book | Freq | CAGR | Sharpe | Excess Sharpe | MaxDD |
|---|---|---|---|---|---|
| MACD fully invested | W | 21.2% | 1.18 | ~0.8 | −42% |
| TSMOM fully invested | Q | 19.0% | 1.09 | ~0.7 | −43% |

Both beat the index but sit below the cross-sectional sleeves, and both are marked
MEDIUM-HIGH confidence rather than HIGH. Frequency finding that applies to all of them
(§8): **daily rebalancing never wins net of costs for any sleeve** — turnover always costs
more than freshness buys. Monthly to two-month is the cost and tax sweet spot.

Run: `cd strategies/columbia/code && python3 run_classical.py`. First run rebuilds panel
caches (~10 min).

### Deep Momentum Network — LSTM on a Sharpe loss (2 variants)

| Entry | Real file | What it is |
|---|---|---|
| DMN | `strategies/columbia/code/dmn.py`, run via `run_dmn.py` | An LSTM reads eight momentum and MACD features and outputs a position through a tanh, trained end-to-end on a Sharpe-ratio loss under a walk-forward protocol |
| DMN cost-aware (v2) | `strategies/columbia/code/dmn_v2.py`, run via `run_dmn_v2.py` | Same, with turnover penalised inside the loss plus post-hoc signal transforms, so the network learns to trade less |

**Track record** (`FINAL_REPORT.md` §4) — this is the most instructive negative result in the
repo. The walk-forward DMN delivers **the best gross Sharpe of anything tested, 1.83**, and is
positive in seven of seven full calendar years including COVID. It is still not deployable:
it runs at about **1% realised volatility**, so at rf=0 that headline is not economically real,
and at realistic daily-rebalance costs the entire edge is handed back in turnover. The
cost-aware loss makes a quarterly variant net-positive and honest at **Sharpe 0.52**, with the
higher-penalty configurations correctly *rejected as degenerate always-long books*. Verdict:
research tier, promote to paper trading, do not bank the gross number.

### Momentum Transformer (3 files)

| Entry | Real file | What it is |
|---|---|---|
| Transformer | `strategies/columbia/code/tft.py`, run via `run_tft.py` | Simplified decoder-only Momentum Transformer: the DMN pipeline with a causal attention block plus two cheap changepoint features that score regime breaks |
| Tuning harness | `strategies/columbia/code/tft_tune.py`, run via `run_tft_tune.py` | 20-configuration search over architecture, capacity, sequence length, features and learning rate, using only pre-2021 training data, scored on a 2021–22 tuning window |
| Finisher | `strategies/columbia/code/run_tft_finish.py` | Scores the surviving candidates on untouched 2023–2026 walk-forward windows across three seeds |

**Track record** (`FINAL_REPORT.md` §11) — three verdicts, all worth keeping. Naive selection
fails exactly as predicted: the search's top scorer reached 1.73 net on the tuning window and
**collapsed to 0.11** on untouched data, and **15 of 20 configurations degenerated into
always-long books** because the cost-aware objective's easiest optimum is to stop trading. The
best attention configuration (2 blocks, 126-day sequences, 12 features) was stable across seeds
at **1.04 net** on untouched windows against **0.98** for the plain LSTM under the same
protocol — so attention genuinely works and barely beats a simpler model. Decisively, the ML
sleeve **correlates ~0.8 with every simple momentum book**, so blending it dilutes rather than
diversifies: at 85/15 the blend Sharpe *falls* from 1.33 to 1.32. Machine learning stays
research tier with **no allocation**.

### Futures long-short TSMOM — REMOVED

The three F&O runners, the single-stock-futures price store and the six futures result CSVs
were all deleted from this repo on 2026-07-27. Full inventory of what went and where it still
exists: [`DELETIONS.md`](DELETIONS.md).

The finding they produced is worth keeping even though the code is gone
(`strategies/columbia/docs/FINAL_REPORT.md` §9): in-sample net Sharpes reached roughly
1.1-1.24 at 1-4% volatility, but **every variant was negative in the 2026 H1 out-of-sample
window** and the historical F&O membership list is survivorship-affected. It was never
promoted past paper. Nothing here reads a futures path any more.

### Swing trend-following methods (6 entries)

| Entry | Real file | Rule | Track record (PIT 2014–26 / biased n500full) |
|---|---|---|---|
| Method 1 — Kaufman %-swing | `strategies/swing_methods/strat_kaufman.py` | Long while the last confirmed ±5% swing points up | **−0.0% / +20.2%** |
| Method 2 — Gann 3-day swing | `strategies/swing_methods/strat_gann.py` | Direction flips after three consecutive higher highs or lower lows | **+4.9% / +13.0%** |
| Method 6 — multi-timeframe trend | `strategies/swing_methods/strat_mtf.py` | Daily 50/200 + weekly 30w + monthly 10m alignment | **+16.5% / +33.0%** |
| Method 7 — MTF + RS + sector | `strategies/swing_methods/strat_mtfrs.py` | Method 6 plus a cross-sectional RS gate and a strongest-sectors gate | **+8.9% / +30.1%** |
| Benchmark harness | `strategies/swing_methods/run_bench.py` | 7 methods × 8 universes + 11 index series | EW buy-and-hold on PIT: **+19.0%** |
| Tuning sweep | `strategies/swing_methods/run_sweep.py` | 720-cell sweep per universe: entry × exit × RS lookback × top-k sectors × regime | see below |

Full report: `strategies/swing_methods/out/REPORT.md` (linked here as
`swing_methods_REPORT.md`). The three findings that matter:

1. **On the honest PIT universe, all seven default methods lose to equal-weight buy-and-hold.**
   India 2014–26 paid you to hold, not to swing.
2. Of 648 tuned method-7 cells, only **4 beat the benchmark in both IS (2014–21) and OOS
   (2022+)**; **zero** method-6 cells did. Four-in-648 is close to what luck alone produces. The
   best stable cell — fresh MTF alignment + 63d RS top quartile + top-5 sectors, exit below the
   100d SMA, no regime filter — does 20.2% IS / **21.7% OOS**, −36% MaxDD, on 305 trades.
   Position it as an overlay on capital you would otherwise index, not as a discovery.
3. Stable patterns across the sweep: slow exits (SMA100/SMA200) beat fast ones, top-5 sectors
   beats top-2, and fresh-alignment entries transfer best out-of-sample.

Run: `cd strategies/swing_methods && python3 run_bench.py pit` then
`python3 run_sweep.py pit s7`. First run builds `_cache/*.pkl` (~1 min; not copied into this
repo — delete after any data refresh).

### The same seven methods inside the scanner workspace (7 + 1 composite)

| Entry | Real file | Note |
|---|---|---|
| `method_1_kaufman_pct_swing` … `method_7_mtf_rs_group` | `scanners/engine/backtest_swing_transcript_methods.py` | An independent implementation of the same seven rules. **Its headline CAGRs are not comparable** to the numbers above: it runs on a current-universe panel and uses market-cap buckets as the sector-group proxy, which `scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` §5 explicitly flags as making them research diagnostics, not deployable expectations |
| `three_six_seven_composite` | `scanners/engine/strategy_3_6_7_signals.py` | Counts agreement across methods 3 (Taylor pullback), 6 (MTF trend) and 7 (MTF + RS/group). `hits=3` means all three agree. Also cross-listed under [`../confluence_composite_scoring/`](#confluence_composite_scoring) and [`../pullback_continuation/`](#pullback_continuation) |

Run: `cd scanners/engine && python3 backtest_swing_transcript_methods.py`.
`python3 strategy_3_6_7_signals.py --top 25` — **note** its default `--cache-path` points at
`cache/yahoo_histories_nse_mcap_gt_1500cr_2024_2026.pkl`, a fetch cache that was deliberately
not copied into this repo (`results/record/provenance/SOURCES.md`), so you must pass your own panel.

### Multi-timeframe primitive (1)

`scanners/nifty500_screener/backend/app/indicators/multi_tf.py` — daily/weekly/monthly trend
alignment scoring, the primitive behind the screener's Tier-1 MTF alignment score. Indicator, no
standalone record. `mtf_alignment_score` is one of the six columns written only on the latest
bar and NULL historically.

### Cross-references

- The eleven `artifact_only` Zohren sleeves listed in
  `scanners/registry/ALL_MOMENTUM_SCANNERS.md` are saved rankings whose reproducible
  implementations are the Columbia files above. They are catalogued here, not in
  [`../cross_sectional_ranking/`](#cross_sectional_ranking), to avoid double-counting.
- Regime and moving-average *overlays* on these signals live in
  [`../regime_overlays_hedges/`](#regime_overlays_hedges).
- `mean_reversion_long` and the fast-revert end of the intermediate family are in
  [`../mean_reversion_reclaim/`](#mean_reversion_reclaim).

---

## mean_reversion_reclaim

**The bet:** something actually broke — a support level was undercut, a flush happened, an
oscillator went oversold — and then it was *taken back*. The signal is the recovery, not the
break. These are momentum setups despite the name: almost all of them require the longer trend
to remain intact, so they buy a violation inside an uptrend rather than a falling knife.

Contrast with [`../pullback_continuation/`](#pullback_continuation), which requires the dip
to stay *controlled* and never violate structure.

**Bias posture:** **full-period only — treat as in-sample**, with no out-of-sample evidence anywhere in this style. All three screener templates here failed the point-in-time head-to-head, and none of the three live watchlist survivors is a mean-reversion template.

### Shakeout and reversal-recovery scanners (4)

All in `scanners/engine/batch2_overlay_scanners.py`, driven by
`scanners/engine/run_batch2_overlay_scan.py`.

| Scanner | What it looks for |
|---|---|
| `shakeout_undercut_recover` | Brief undercut of support or a prior low, then a decisive recovery |
| `squat_reversal_recovery` | Sharp rejection or reversal after a failed push or flush, then recovery |
| `early_day_reversal_daily_proxy` | Daily-bar approximation of an early intraday reversal with a strong finish |
| `tennis_ball_health_score` | Scores whether pullbacks bounce back quickly like a strong leader, instead of staying weak — a *quality* read on how a stock behaves after every dip, not a single-date trigger |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`
(`--asof YYYY-MM-DD` to force a date, `--no-refresh` for cached candles).

**Track record:** none published per scanner. `scanners/engine/backtest_momentum_entry_scanners.py`
is the frozen-rule no-lookahead replay harness if you want one.

### Screener reclaim and oversold templates (3 templates, 2 primitives)

Real file for the templates: `scanners/nifty500_screener/backend/app/signals/setups.py`.

| Template | Trigger | Track record |
|---|---|---|
| `oversold_in_uptrend` | Stage-2 trend, close above EMA50, RSI < 35 — a counter-trend long *inside* an established uptrend | Failed the PIT template head-to-head; **not** on the live watchlist. `scanners/nifty500_screener/README.md` |
| `mean_reversion_long` | Mean-reverting regime (Hurst < 0.45), RSI < 25, still above 0.85 × EMA200 | Failed the head-to-head; not on the live watchlist. Note the ranking layer treats it specially in `app/ranking/score.py` because a regime filter tuned for momentum works against it |
| `anchored_vwap_reclaim` | Reclaim of the anchored VWAP measured from the 52-week high, with meaningful margin, volume/flow confirmation and a non-stale hold — the interpretation is that overhead supply from the high has been absorbed | Failed the head-to-head; not on the live watchlist |

| Primitive | Real file | What it is |
|---|---|---|
| Hurst exponent | `scanners/nifty500_screener/backend/app/indicators/hurst.py` | Distinguishes trending (H > 0.5) from mean-reverting (H < 0.5) behaviour; the gate `mean_reversion_long` depends on. **`hurst_exponent` is one of the six columns written only on each ticker's latest bar and NULL across all historical bars** — so any historical study of this template needs recomputation from truncated OHLCV |
| Anchored VWAP | `scanners/nifty500_screener/backend/app/indicators/anchored_vwap.py` | Three anchors: from the 52-week high, the 52-week low, and 90 days back. Feeds the reclaim template and the Tier-1 summary |

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1`, then
`python3 -m scripts.template_head_to_head` for the head-to-head replay and
`python3 -m scripts.replay_baseline_validation` for the vs-naive-baseline replay.

Honest reading of that evidence: all three of this style's screener templates were rejected by
the replay. None of the three survivors on the live watchlist is a mean-reversion template.

### Cross-references

- The fast-reversion end of Columbia's intermediate family
  (`intermediate` at w = 1, and `slow_mom_fast_revert`) combines a slow trend direction with
  tactical short-horizon reversion. Implementation and track record are in
  [`../time_series_trend/`](#time_series_trend) — Columbia's `strategies.py`.
- `overextension_from_50day` (price stretched too far above the 50-day average, vulnerable to
  reversion) is used as an *exit* signal and lives in
  [`../exit_policies/`](#exit_policies).
- `low_cheat` reclaims a tight internal level before the pivot; because the qualification is
  contraction it is catalogued in
  [`../volatility_contraction_vcp/`](#volatility_contraction_vcp).

### Specified but not implemented (2)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`:

| ID | What it would do | Status |
|---|---|---|
| `early_day_reversal_intraday` | The exact intraday version: opening weakness, demand reclaim, VWAP acceptance, volume confirmation. Alias `early-day-reversal exact` | `chat_specification`; needs intraday OHLCV + VWAP. The daily proxy above is what exists |
| `double_bottom_cheat` | Low-risk entry on a constructive second bottom before the neckline breakout | `chat_specification`; catalogued in [`../breakout_patterns/`](#breakout_patterns) |

---

## event_earnings

**The bet:** the catalyst is a result print. Either the market's *reaction* to the print reveals
who is in control (supply absorbed, gap held), or the *content* of the print reveals genuine
acceleration that the price has not finished discounting. This is the only style in the repo
whose signal is not derivable from price and volume alone — which is also why most of it is
blocked on data.

**What is left here after the 2026-07-27 curation pass:** one working family (post-earnings
absorption) plus one price-only gap proxy. Fifteen scanner rows that depended on a
fundamental, estimate, shareholding or news feed were deleted — they ran against header-only
schema stubs and had never produced a single real signal.

**Read that precisely: "earnings scanners" were not all removed.** Two survivors have
earnings in their names and read nothing but OHLCV, so they stayed —
`power_earnings_gap_proxy` here and `earnings_gap_down_30min_rule_proxy` in
[`../exit_policies/`](#exit_policies). What went was everything that needed a feed. See [`DELETIONS.md`](DELETIONS.md) and the scanner dedup record.
Price-and-volume event logic survives; anything needing a results calendar, analyst estimates,
shareholding or news does not.

### Post-earnings absorption (1 scanner + 3 variants + 1 sweep)

Real file: `scanners/engine/post_earnings_absorption_scanner.py`. This is the most fully
specified event model in the repo and the only one that works on price alone.

The logic (`scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` §2): find a rapid prior impulse
inside 35 sessions that completed within 12 bars; then a bad reaction day (a decline ≥ 4%, a gap
≥ 3%, or a weak-close decline ≥ 2%); then evidence supply was absorbed — the following seven
sessions broadly hold the reaction low, and confirmation is a reclaim of the reaction/prior close
or a gap-up. The pullback may retrace no more than 55% of the prior advance, price should respect
the 50DMA or repeatedly find demand at the same floor, and market-wide weakness, rapid recovery
and multiple gap-ups all improve the score.

| Entry | What differs |
|---|---|
| `post_earnings_absorption` | The base model |
| `post_earnings_absorption_10pct` | Discovery net — 10% minimum prior impulse |
| `post_earnings_absorption_20pct` | Balanced — 20% minimum |
| `post_earnings_absorption_30pct` | Higher conviction — 30% minimum |
| `post_earnings_absorption_threshold_sweep_5_to_70` | `scanners/engine/sweep_absorption_impulse_thresholds.py` — sweeps the impulse threshold from 5% to 70% in 5-point steps |

Run: `cd scanners/engine && python3 post_earnings_absorption_scanner.py --scan-start 2026-01-01`.
**Note** its defaults point at `cache/yahoo_histories_nse_mcap_gt_1500cr_2024_2026.pkl` and
`outputs/yahoo_nse_mcap_gt_1500cr_universe.csv`; the pickle cache was deliberately not copied
(`results/record/provenance/SOURCES.md`), so pass `--cache-path`/`--universe-path` of your own. The universe CSV does
survive, at `results/prior_research/universes/yahoo_nse_mcap_gt_1500cr_universe.csv`.

**Bias posture: full-period only — treat as in-sample.** The threshold sweep was run, which is
why three named variants exist, but no summary table survived into this repo. The variants are
therefore *tuned* on the whole history and their thresholds are in-sample choices. There is no
out-of-sample evidence for any of them.

### Gap-based event proxies (1 kept, 1 deleted)

| Entry | Real file | What it is | Status |
|---|---|---|---|
| `power_earnings_gap_proxy` | `scanners/engine/batch2_overlay_scanners.py` | Large gap that holds, with volume and constructive post-gap structure | **`implemented`, `daily_ohlcv`.** It was previously mislabelled `feed_dependent` by a string heuristic that matched "earnings_calendar" in a metadata field; it reads nothing but OHLCV and fires today. The honest caveat stands: with no earnings calendar it **cannot prove earnings caused the gap** — it is a gap proxy wearing an earnings name |
| ~~`own_earnings_cycle_resilience`~~ | — | How well a stock held through its own earnings events | **Deleted 2026-07-27** — this one genuinely needed `earnings_calendar.csv`, which never existed here |

The other survivor with an earnings-sounding name is `earnings_gap_down_30min_rule_proxy`, a
daily-bar branch in `sell_trigger_overlays()` — it is an **exit** signal, catalogued in
[`../exit_policies/`](#exit_policies), and it too reads only OHLCV.

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`.

### Removed: the eleven fundamental and catalyst overlays

`meet_beat_streak_counter`, `consecutive_strong_quarter_streak`, `meaningful_beat_magnitude`,
`forward_estimate_trend`, `guidance_raise_scanner`, `catalyst_news`, `cockroach_sympathy_peers`,
`annual_eps_floor`, `small_float_supply`, `institutional_sponsorship_trend` and
`earnings_quality_red_flags` were deleted along with their adapter module. Each needed a
point-in-time fundamental, estimate, shareholding or news feed that this repo has never had, so
each ran on an empty stub and returned nothing. Keeping eleven catalogued scanners that cannot
fire was the single most misleading thing in the old catalog. Their specifications survive in
`scanners/registry/STRATEGY_REGISTRY.md` if a real feed ever appears.

### Specified but not implemented (4)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`:

| ID | What it would do | Status |
|---|---|---|
| `earnings_urgency` | Pre/post-result urgency: acceleration, strong participation, VWAP acceptance, recent-high break | `chat_specification` |
| `pre_result_tape` | Unusual pre-result relative strength, volume pace, VWAP hold, recent-high pressure. Alias `pre_result_tape_accumulation` | `chat_specification` |
| `post_result_vwap_acceptance` | Requires the result-day move to accept above VWAP and hold the upper candle range before entry | `chat_specification` |
| `e2e_gandhar_similarity` | Ranks result-day tape against a reference pattern of explosive earnings with supply disappearing | `prototype` — research outputs exist, no unified runner |

### Cross-references

- `earnings_gap_down_30min_rule_proxy` (daily approximation) and
  `earnings_gap_down_30min_exact` (the true first-30-minutes rule, `chat_specification`) are
  exit signals — see [`../exit_policies/`](#exit_policies).
- `absorption_memory_watch` remembers a demand bar without requiring an earnings event; it is
  in [`../pullback_continuation/`](#pullback_continuation).
- Nothing in `scanners/nifty500_screener/` is earnings-aware: its README states plainly that it
  has no fundamentals, no news and no earnings-calendar awareness.

---

## regime_overlays_hedges

**The bet:** stock selection is not the only lever. Deciding *whether* to hold anything, *how
much*, and *what to hold against it* can matter more than which names you pick. Nothing in this
folder generates a stock candidate — every entry either gates, scales, rotates or hedges a book
produced elsewhere.

This is also the style where the evidence is most seductive and most fragile, so each entry
below carries its selection caveat.

**Bias posture:** mixed, and the differences matter. Columbia's `final_stack` configs sit inside a genuine fiscal-year selection-frozen holdout (**walk-forward validated**), and the EQ-STACK hedge carries FABLE-15's documented split. Everything else is **full-period only — treat as in-sample**. One specific warning: the SMA20 moving-average regime filter is the most overfit thing in the repo — best-of-ten averages fitted to two crashes — so do not headline its ~1.9-2.1 Sharpe.

### Market-state and breadth gates (7 metrics)

All computed inside `build_market_state()` in `scanners/engine/batch2_overlay_scanners.py`,
driven by `scanners/engine/run_batch2_overlay_scan.py`. Registry note worth knowing: these are
**branches and metrics inside one aggregate function**, not independently callable scanners —
which is why the "57 formal scanners" count includes 14 such branches
(`scanners/registry/ALL_MOMENTUM_SCANNERS.md`).

| Metric | What it measures |
|---|---|
| `up_down_volume_ratio` | Market-wide upside vs downside volume, including thrust-style 9:1-or-stronger days |
| `follow_through_day` | Index advance on stronger volume after a market low or rally attempt |
| `distribution_day_counter` | Recent institutional-selling days in the major index |
| `market_health_composite` | Composite of breadth, new highs/lows, participation and related measures |
| `pct_above_200_day` | Share of the universe trading above its 200-day average |
| `leader_sneezes_group_rollover` | Simultaneous weakness across leaders, signalling group deterioration |
| `market_regime_buy_pressure_gate` | Allow new risk only when index trend, breadth and up/down-volume pressure agree. **`chat_specification` only** |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`.

**Track record:** none published for the gates themselves.

### Moving-average regime ladder (1 overlay family)

Real files: `strategies/columbia/code/dma_ladder.py`, run via `run_dma_ladder.py`. Moving-average
overlays at both index level and stock level, swept across filter lengths.

**Track record** (`strategies/columbia/docs/FINAL_REPORT.md` §5) — read the caveat as carefully
as the number. Moving the book to cash when the index closes below a chosen average roughly
**halves the drawdown** and lifts reported Sharpe dramatically: controlled-top-20 + SMA20 prints
a reported **Sharpe 2.12 at −13.5% MaxDD**. The single most telling episode is March 2026: the
index fell 11.4% in one month and the two SMA20-filtered books were essentially flat at −0.1%
because they were already in cash, while every unfiltered book fell 8.8–16.5%.

And then the caveat the report insists on: **the SMA20 overlay is the most selection-prone result
in the whole project.** The 20-day length was the best of ten tried, and almost all of its
measured value rests on two drawdown episodes (2020 and 2025–26). A filter fitted to two crashes
will always look wonderful in a sample containing those two crashes. Treat 2.12 as promising, not
bankable; paper-trade before sizing.

Universe-dependence (§12): the fast 20-day filter is best on the Smallcap 250 (Sharpe 1.26 →
1.60, MaxDD −42% → −19%), the Midcap 150 prefers the **slow 200-day** filter (Sharpe 1.57,
−17% MaxDD) and is actively *hurt* by the fast one, and **on the Nifty 100 every filter destroys
value**. The fast filter's 24–29× annual turnover on smaller indices makes SMA-200 the deployable
choice there even where SMA-20 scores higher.

Swing-methods replication of the same idea (`strategies/swing_methods/out/REPORT.md` §4): a
NIFTY500 < 200d-SMA cash filter averaged over all 216 method-7 configs on PIT costs ~nothing on
full CAGR (+0.4 pp), **adds +2.5 pp OOS CAGR**, and cuts mean MaxDD from −39% to −30%. But for
the single recommended cell it is *not* free — 20.8% → 14.0% full CAGR for −36% → −23% MaxDD.

### Sector rotation (2 overlays + the data)

| Entry | Real file | What it is |
|---|---|---|
| Columbia sector overlay | `strategies/columbia/code/sector_overlay.py`, run via `run_sector.py` | Restricts picks to the strongest sectors on top of a selection sleeve |
| `sector_rrg_rotation_gate` | `strategies/fable15/engine/` + `strategies/fable15/results/` (the duplicate `strategies/sector_rotation/` exports were deleted 2026-08-02; its README remains as the pointer) | JdK-style RRG: boosts stocks in Leading/Improving industries using momentum, relative strength and rotation direction. Alias `sector_rotation_rrg_overlay`. Status `research_overlay` — the registry notes the original workflow was Power BI based |
| RRG methodology + exports | `strategies/fable15/engine/02_sectors.py`, `rrg_ratio.parquet`, `rrg_mom.parquet`, `sectors_final.parquet` | Per sector: RS-Ratio = 100 × (sector/bench) ÷ rolling mean, RS-Momentum = 100 × RS-Ratio ÷ rolling mean. Standard windows in the committed parquets are win=63/mwin=21, daily 2020-01 → 2026-07, 11 sectors. **The locked FABLE-15 score uses the *fast* variant (win=40, mwin=10), recomputed at runtime**, with quadrant bonus ±0.10 |

**Track record:** the sector filter restricting to the five strongest sectors raises the low-vol
book's CAGR to about **32%** but widens the drawdown back to index levels — `FINAL_REPORT.md` §5
calls it a return amplifier, not a risk reducer. Within a single index, blending sleeves does not
beat the champion sleeve, because all sleeves in one universe share the same momentum exposure.

Caveat: `strategies/fable15/engine/02_sectors.py` is **reference-only** — its paths still point
at the original Fable project layout (`strategies/README.md`).

### Strategy rotation — tested and rejected (1)

`strategies/columbia/code/run_rotation.py`. Rank all the books on trailing 1–12-month
performance and rotate capital into the recent winner each month, charging 26 bps on every switch.

**Track record** (`FINAL_REPORT.md` §10): the best rule, switching into the trailing two-month
winner, earned **32.4% CAGR at Sharpe 1.47 with −41% MaxDD**, while the static 50/50 blend earned
**33.8% at Sharpe 1.93 with −19%**. No lookback was robust — results swung 23.9% to 32.4% across
five lookbacks in no pattern — and in the 2026 whipsaw the rotation chased the previous year's
leaders into the January reversal and finished the half at −9.1% while static blends were
positive. **Conclusion: owning all the engines at once through a blend beats timing between
them.** Results in `strategies/columbia/results/rotation_grid.csv`.

### Stacked final books (2)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| Columbia final stack | `strategies/columbia/code/final_stack.py`, run via `run_final_stack.py` | Stacks the regime, sector and controlled-momentum edges | The blends in `FINAL_REPORT.md` §6 are the strongest risk-adjusted books in that project: 50/50 controlled+SMA20 with top-25 → **30.4% CAGR, Sharpe 1.62, −21.8% MaxDD**; 40/30/30 adding low-vol top-100 2M → **29.0%, Sharpe 1.68, −25.6%**, with H2 Sharpe 2.24. Every blend beats every one of its own components on Sharpe, which is the signature of real diversification. They still inherit the SMA20 selection caveat |
| **EQ-STACK dual hedge** | `strategies/fable15/engine/10_stack.py`; live dashboard `11_stack_scan.py` | Cash book = 70% locked FABLE-15 momentum + 30% VCP swing sleeve, daily-rebalanced mix. Overlay, accounted as excess return: **HEDGE** shorts Nifty50 at a set size while a fast breadth signal is on (3-day mean of %>50DMA < 0.35 — deliberately faster than the book's own crash filter, to cover the de-risking lag), 3 bps/side; **DIVER** always-on +0.25× gold (GOLDBEES) and +0.25× gilt (LTGILTBEES), each charged financing at the risk-free rate on notional | See table below |

**EQ-STACK track record**, computed from `strategies/fable15/results/`:

| Book | Full 2020-07 → 2026-07 | OOS 2024-01 → 2026-07 |
|---|---|---|
| Stack (book + hedge + diversifier), `nav_stack_stack_*.csv` | **35.0% CAGR, −28.3% MaxDD, Sharpe 1.66** | 12.9% CAGR, −28.4% MaxDD, Sharpe 0.75 |
| Cash book only (70/30), `nav_stack_book_*.csv` | 33.2%, −31.7%, Sharpe 1.60 | 6.3%, −31.8%, Sharpe 0.43 |
| Momentum sleeve alone, `nav_stack_mom_full.csv` | 42.7%, −38.6%, Sharpe 1.63 | — |
| VCP sleeve alone, `nav_stack_vcp_full.csv` | 11.8%, −37.1%, Sharpe 0.84 | — |
| Equal-weight benchmark, `bench_*.csv` | 32.9%, −24.4%, Sharpe 1.65 | 14.9%, −24.4%, Sharpe 0.80 |

What that says, plainly. The **overlay works**: it is what lifts the OOS book from 6.3% to 12.9%
and the full-period Sharpe from 1.60 to 1.66 while cutting drawdown by 3.4 points — the hedge
earned its keep in the 2025–26 stretch. The **VCP sleeve does not**: mixing it in drags the
full-period book from 42.7% to 33.2%. And the whole stack still finished out-of-sample below a
plain equal-weight hold (12.9% vs 14.9%) at a worse drawdown. The diversifier leg is also
gold-dependent, which is a single-asset bet dressed as diversification.

Run: `cd strategies/fable15/engine && python3 10_stack.py oos` (locked spec on OOS + full
period) or `python3 10_stack.py is` (small in-sample grid — tune only here).
`python3 11_stack_scan.py` prints today's state of every sleeve. Both need `01_clean.py` →
`03_features.py` first.

### Inferred cash-regime forensics (2)

| Entry | Real file | What it is |
|---|---|---|
| `ssr_buffered_cash_forensics` | `scanners/engine/ssr_buffered_cash_forensics.py` | Infers a third-party product's probable cash/liquid-fund regimes from public index sensitivity plus contemporaneous market trend and breadth. The registry is explicit that the exact private cash weights remain unknown |
| Index-timing validator | `scanners/engine/validate_ssr_index_timing.py` | Checks the inferred timing against the index series |

Run: `cd scanners/engine && python3 ssr_buffered_cash_forensics.py`. The selection side of that
family is in [`../cross_sectional_ranking/`](#cross_sectional_ranking).

### Cross-references

- FABLE-15's own **crash-only regime filter** is inside
  `strategies/fable15/engine/bt.py` (see the `regime.parquet` input in that folder); the system
  itself is catalogued in [`../cross_sectional_ranking/`](#cross_sectional_ranking).
- SWING-X's **breadth gate** — no new entries unless the share of stocks above their 200EMA
  clears the gate, plus a panic mode below 0.30 breadth that tightens every trail — is part of
  `strategies/fable15/engine/09_swingx.py` in
  [`../breakout_patterns/`](#breakout_patterns).
- Exit rules that are effectively single-stock regime tests (weekly EMA breaches, stage-off)
  live in [`../exit_policies/`](#exit_policies).

---

## exit_policies

**The bet:** nothing here says what to buy. Every entry decides when to *leave*, and the
research in this folder is the most complete like-for-like comparison in the repo — one entry
rule, 1,058 symbols, eighteen exit rules, same trades, only the exit varies.

**Bias posture for the whole comparison: full-period only — treat as in-sample.** There is no
train/test split anywhere in it, and it runs on the current watchlist parquet, which is
survivorship-biased. What makes it worth reading anyway is that the entry rule is held
constant, so the *ranking* of rules against each other is far more trustworthy than any
absolute return in the tables.

The operational rule from `scanners/registry/ALL_MOMENTUM_SCANNERS.md`, worth repeating because
it is the one mistake this folder makes easy: **use one exit policy matched to your holding
period. Do not vote 19 exits simultaneously.** A fast swing position should not inherit the
40-week exit built for a long Stage-2 campaign.

### The exit-rule matrix — 18 rules, one comparison (1 harness)

Real file: `scanners/engine/backtest_exit_rule_matrix.py` — as of 2026-07-27 this is the
**only** exit harness — `RULES` holds all 18 policies. The separate weekly-rules script was
merged into it, so the trailing stop and the two hybrids now sit in the same list and are
scored on the same trades as everything else. ⚠️ Those three were ported with
**daily-precision stops** rather than weekly-bar stops, so their returns shift slightly from
the weekly-bar figures published below; treat them as approximate until the matrix is re-run.
Results:
`results/prior_research/exit_rules/exit_rule_matrix_summary.csv` (linked here as
`results_exit_rules`).

Run: `cd scanners/engine && python3 backtest_exit_rule_matrix.py`. It defaults to
`scanners/engine/data/watchlist_db/daily_ohlcv.parquet`, which symlinks to the canonical panel, so
it runs with no arguments. `--hard-stop-pct` defaults to 8.0.

| Rule | Trades | Win rate | Avg return | Avg hold (days) | Median captured MFE |
|---|---:|---:|---:|---:|---:|
| `w_20ema_cross_40ema` | 3,989 | 28.0% | **+44.2%** | 209 | −69.9% |
| `d_50ema_cross_200ema` | 4,170 | 29.1% | +39.5% | 186 | −69.8% |
| `d_20ema_cross_200ema` | 4,420 | 30.9% | +35.8% | 163 | −69.4% |
| `w_10ema_cross_20ema` | 4,727 | 31.8% | +34.2% | 139 | −69.5% |
| `w_close_below_40ema` | 4,752 | 31.8% | +34.0% | 136 | −68.3% |
| `w_stage2_structural_off` | 4,752 | 31.8% | +34.0% | 136 | −68.3% |
| `d_close_below_200ema` | 4,876 | 31.7% | +32.6% | 128 | −68.0% |
| `w_close_below_30ema` | 5,146 | 32.9% | +29.2% | 113 | −67.5% |
| `w_close_below_20ema` | 5,688 | 33.8% | +25.6% | 87 | −66.8% |
| `d_20ema_cross_50ema` | 5,858 | 34.4% | +24.6% | 81 | −67.2% |
| `w_close_below_10ema` | 6,682 | 35.6% | +18.4% | 56 | −60.7% |
| `w_stage2_strict_off` | 6,763 | 35.0% | +18.1% | 54 | −61.8% |
| `d_close_below_50ema` | 6,976 | 35.4% | +15.8% | 48 | −55.5% |
| `d_close_below_30ema` | 7,849 | 36.4% | +9.2% | 33 | −50.1% |
| `d_close_below_20ema` | 8,630 | 36.3% | +7.7% | 24 | −43.6% |

Three readings that are hard to get wrong because the table is perfectly monotone.

**Slower is richer, and it is not close.** Average return per trade runs from +7.7% on a daily
20EMA close to +44.2% on a weekly 20/40 EMA cross — a 5.7× spread produced entirely by how long
you are willing to sit. Win rate moves the other way, 36.3% down to 28.0%, so slow exits win
less often and win far bigger.

**Every rule gives back most of the peak.** `median_captured_mfe_pct` is negative for all
fifteen: the median trade surrenders 44% to 70% of its maximum favourable excursion before the
exit triggers. Fast exits keep more of the peak (−43.6%) and end up with less money; slow exits
surrender more of the peak (−69.9%) and end up with more. If your objective is "don't give back
gains", you are optimising the wrong number.

**`w_stage2_structural_off` and `w_close_below_40ema` agree in every column across 4,752
trades** — but they are *not* the same rule. In code one fires on loss of Stage-2 structure
and the other on a weekly close below the 40-week EMA; on this dataset those happen to
coincide on every trade. Treat it as an empirical coincidence worth knowing, not an alias, and
do not assume it holds on other data. The strict Stage-2 variant is genuinely different and
much faster (6,763 trades, 54-day average hold).

By contrast `ema40w_close` / `ema20w_close` / `ema10w_close`, which used to live in the
separate weekly script, **are** literally the same policies as `w_close_below_40ema` / `_20ema`
/ `_10ema` — verified in code — so they are folded in as aliases rather than listed twice.

The per-30-day normalisation column in that CSV (`avg_return_per_30d_pct`) is negative for all
fifteen rules, which is an artefact of how it is computed rather than a finding — do not quote it.

### The trailing and hybrid rules (3, now inside the same matrix)

Previously a separate script; merged into `backtest_exit_rule_matrix.py`. Historical results:
`results/prior_research/exit_rules/weekly_exit_rule_summary.csv`.

| Rule | Trades | Win rate | Avg return | Avg hold (weeks) |
|---|---:|---:|---:|---:|
| `hybrid_close_10w_to_20w` — 10-week breach early, 20-week once established | 5,984 | 33.9% | +23.9% | 11.7 |
| `hybrid_10w_then_20w` — tight early trail, then 20-week EMA after a profit threshold | 8,360 | 29.9% | +5.4% | 5.6 |
| `prev_week_low_stop` — trail the prior week's low under a hard stop | 9,745 | 32.2% | **+0.9%** | 2.8 |

The other three rules that used to live in the weekly script (`ema40w_close`, `ema20w_close`,
`ema10w_close`) are the **same rules** as `w_close_below_40ema` / `_20ema` / `_10ema` in the
table above, which is why they are no longer listed twice.

The prior-week-low trail is the important negative result: it is the tightest, most intuitive
trail here and it produces essentially **zero average return** over 9,745 trades. It exits at a
2.8-week average hold, which is simply too fast for a system whose winners take months. Both
hybrids underperform the plain slow EMA close they were designed to improve on.

### The 40-week breach event study (1)

Real file: `scanners/engine/evaluate_ema40_exits.py`. Results:
`results/prior_research/exit_rules/{daily,weekly}_sequence_summary.csv`.

Run: `cd scanners/engine && python3 evaluate_ema40_exits.py` (`--min-runup-pct` 20.0 default).

Rather than scoring a policy, this measures what *happens* after a breach — returns, drawdowns
and rebound highs at 4/8/12/26-week horizons — and answers the practical question of whether a
faster signal reliably precedes the slow one:

- After a **weekly 10EMA crossing below the 20EMA** (908 events, 604 symbols): 64.6% go on to
  close below the 40-week EMA within 4 weeks, 80.2% within 12 weeks, 95.0% within a year, median
  2 weeks. So the fast weekly cross is a strong early warning of the slow exit.
- After a **daily 20EMA crossing below the 50EMA** (6,748 events, 1,062 symbols): 46.4% reach the
  200DMA within 20 days, 92.1% within a year, median 29 days.
- After a **daily close below the 20EMA** (55,750 events — i.e. it fires constantly): only 28.2%
  reach the 200DMA within 20 days, median 65 days. This is the quantitative reason the daily
  20EMA close is a bad standalone exit: it is mostly noise.

### Sell-trigger overlays (8 exit signals)

All computed inside `sell_trigger_overlays()` in
`scanners/engine/batch2_overlay_scanners.py`, driven by `run_batch2_overlay_scan.py`. Like the
market-state metrics, these are **branches inside one aggregate function**, not independently
callable scanners.

| Signal | What it flags |
|---|---|
| `failed_breakout` | Breakout that quickly closes back below the pivot or loses support |
| `exhaustion_gap_island_top` | Late-stage gap/exhaustion pattern or isolated top after an extended run |
| `key_reversal_heaviest_volume` | Bearish key reversal on exceptionally heavy volume |
| `largest_weekly_decline` | Abnormally large weekly loss suggesting a character change |
| `trendline_21day_break` | Break of the short-term trendline or 21-day average after a run |
| `overextension_from_50day` | Price stretched excessively above the 50-day average |
| `dead_cat_bounce_non_recovery` | Weak bounce after a break that cannot reclaim important support |
| `earnings_gap_down_30min_rule_proxy` | Earnings gap-down failing the opening recovery / 50% test. **`feed_dependent`** — and a daily-bar approximation, not the real intraday 30-minute rule |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`.
**Track record:** none published for these eight.

### Swing exit policies inside FABLE-15 (1 family)

`strategies/fable15/engine/sw.py` defines the `EXITS` policy dictionary used by all five swing
sleeves and SWING-X: an ATR hard stop (2.5× ATR below entry in SWING-X), a chandelier trail from
the highest close, and a panic mode that tightens every trail to 1.5× ATR when breadth falls
below 0.30.

Run: `cd strategies/fable15/engine && python3 08_swing.py` (after `01_clean.py` →
`03_features.py`). Per-sleeve IS/OOS equity curves are in `strategies/fable15/results/`; the
sleeve-by-sleeve numbers are quoted in [`../breakout_patterns/`](#breakout_patterns),
[`../pullback_continuation/`](#pullback_continuation) and
[`../volatility_contraction_vcp/`](#volatility_contraction_vcp).

### Realised-exit forensics (1)

`scanners/engine/analyze_chartist_exit_context.py` — reconstructs the technical context that was
present at each exit in an external advisory service's realised ledger, to infer what rule it was
actually using. Companion entry-side analysis is in
[`../execution_portfolio_ops/`](#execution_portfolio_ops).

Run: `cd scanners/engine && python3 analyze_chartist_exit_context.py`.

### Specified but not implemented (6)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`, all `chat_specification`:

| ID | What it would flag |
|---|---|
| `earnings_gap_down_30min_exact` | The exact rule: first 30 minutes, recovery of more than half the gap |
| `breakout_20dma_violation` | Invalidate a recent breakout when price loses the 20DMA before a profit cushion |
| `no_follow_through_warning` | Breakout that fails to progress despite adequate opportunity |
| `three_lower_lows_on_volume` | Three successive lower lows on expanding or persistently heavy volume |
| `full_retracement_warning` | Breakout or impulse leg fully retraced back into its origin |
| `squat_failure` | High-volume expansion that immediately stalls or reverses |

`breakout_follow_through_quality` (grades whether a breakout holds its pivot and attracts
continued participation) is a `chat_specification` quality overlay on the same axis.

---

## accumulation_volume

**The bet:** volume tells you who is acting before price tells you what happened. Institutions
cannot buy quietly forever, and their footprint shows up as dry-up on pullbacks, repeated small
up-closes, expansion on advances and contraction on declines. Here the volume *is* the signal,
not a confirmation filter bolted onto a price pattern.

Contrast with [`../volatility_contraction_vcp/`](#volatility_contraction_vcp), where dry-up is
one required leg of a defined base, and with
[`../regime_overlays_hedges/`](#regime_overlays_hedges), where up/down volume is measured
market-wide rather than per stock.

**Bias posture:** **full-period only — treat as in-sample**. Nothing in this style has been isolated and scored on its own; the volume term inside FABLE-15 (`w_volu`, 25% of the score) inherits that system's documented split but has never been ablated out.

### Per-stock volume scanners (4)

All in `scanners/engine/batch2_overlay_scanners.py`, driven by
`scanners/engine/run_batch2_overlay_scan.py`.

| Scanner | Role | What it looks for |
|---|---|---|
| `volume_dry_up_standalone` | entry | Abnormally low volume during a constructive pause near support or a pivot — the standalone version of the idea, without requiring a full VCP base around it |
| `overhead_supply_detector` | quality filter | Measures nearby historical volume/price congestion that can cap a breakout. Rejects setups whose upside runs straight into trapped sellers |
| `low_volume_out_high_volume_in` | quality overlay | Scores healthy campaigns: pullbacks on light volume, advances on heavy volume. `chat_specification` status in the registry |
| `up_down_volume_ratio` | market state | Market-wide upside vs downside volume including 9:1 thrust days. Computed as a branch inside `build_market_state()`, and catalogued primarily under [`../regime_overlays_hedges/`](#regime_overlays_hedges) |

Run: `cd scanners/engine && python3 run_batch2_overlay_scan.py`.

**Track record:** none published. Replay through
`scanners/engine/backtest_momentum_entry_scanners.py` if you need one.

### Volume dry-up at a pivot, qualified (1)

`dryup_at_pivot` in `scanners/engine/minervini_scanners.py`, run via
`scanners/engine/run_minervini_scan.py` — volume dry-up while price tightens immediately below a
*valid* pivot. This is the same observation as `volume_dry_up_standalone` with the base structure
required, and it is catalogued in
[`../volatility_contraction_vcp/`](#volatility_contraction_vcp). It is linked here because if
you are looking for "the dry-up scanner", this is the stricter of the two.

### Volume accumulation inside FABLE-15's score (1)

`strategies/fable15/engine/bt.py` — the locked FABLE-15 score is 30% 3-month + 70% 6-month
risk-adjusted momentum **plus a 25%-weighted volume accumulation/surge term** (the `w_volu`
parameter). That term is a quarter of the score of the only production-locked system in the repo,
which makes it the most consequential use of volume anywhere here.

Its contribution was measured in the in-sample ablation: see
`strategies/fable15/results/insample_ablation.csv` and `insample_v2.csv`. The system itself, with
its full track record (42.7% CAGR full period, 12.1% out-of-sample against a 14.9% equal-weight
benchmark), is catalogued in
[`../cross_sectional_ranking/`](#cross_sectional_ranking).

Run: `cd strategies/fable15/engine && python3 05_insample.py` to regenerate the ablation grid
(after `01_clean.py` → `03_features.py`).

### Screener volume primitives (2)

| Entry | Real file | What it is |
|---|---|---|
| Volume health | `scanners/nifty500_screener/backend/app/indicators/volume_health.py` | OBV trend, Chaikin money flow, and a "volume confirms price" test. Part of the screener's Tier-3 summary. **`volume_trend` is one of the six columns written only on each ticker's latest bar and NULL across all historical bars** (`scanners/nifty500_screener/README.md`) |
| Volume profile | `scanners/nifty500_screener/backend/app/indicators/volume_profile.py` | High-volume and low-volume nodes (HVN/LVN) — where volume has actually transacted, which is the structural version of the overhead-supply idea. Part of Tier 1 |

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1`, then `uvicorn app.main:app --port 8000`.

**Track record:** indicators, no standalone record. Neither feeds one of the three templates that
survived the PIT head-to-head.

### Specified but not implemented (1)

| ID | What it would do | Status |
|---|---|---|
| `mvp_ants_accumulation` | Find persistent small up-days and tight closes that reveal repeated institutional accumulation — the "ants" pattern | `chat_specification` in `scanners/registry/ALL_MOMENTUM_SCANNERS.md`. No code |

### Cross-references

- Breadth and market-wide volume measures (`follow_through_day`,
  `distribution_day_counter`, `market_health_composite`) are in
  [`../regime_overlays_hedges/`](#regime_overlays_hedges).
- `zanger_all_time_high_volume_surge` and `fresh_breakout_with_volume` use volume as a
  *confirmation* on a price trigger, so they live in
  [`../breakout_patterns/`](#breakout_patterns).
- `key_reversal_heaviest_volume` and `three_lower_lows_on_volume` read volume for exits — see
  [`../exit_policies/`](#exit_policies).
- `institutional_sponsorship_trend` and `small_float_supply` measure ownership rather than traded
  volume and need filings feeds; they are in [`../event_earnings/`](#event_earnings).

---

## confluence_composite_scoring

**The bet:** no single style is reliable, but agreement between independent styles is. Each entry
here consumes signals from elsewhere in this taxonomy and emits one score or rank. That makes them
the most likely things in the repo to be accidentally overfitted, because a composite has more
knobs than any of its parts.

The registry's warning applies directly to this folder: *do not run all entries as one
undifferentiated vote* (`scanners/registry/ALL_MOMENTUM_SCANNERS.md`, "Operational rule"). Use
gates, then candidates, then a ranking model, then one exit.

**Bias posture:** **full-period only — treat as in-sample**, and this is the style where that matters most. A composite has more knobs than any of its parts, so it is the easiest thing here to overfit. Despite its name, `meta_intelligence_walk_forward_ranker` has no frozen-selection protocol.

### Five-star cheat — the multi-factor confluence entry (1)

`five_star_cheat` in `scanners/engine/eod_combined_scan.py`. A high-RS, high-ADR setup that
requires sector strength, higher-timeframe alignment *and* a low-risk cheat-entry location — five
conditions from four different styles. Aliases: `five_star`, `5-star cheat`.

Run: `cd scanners/engine && python3 eod_combined_scan.py --include-five-star`. Status
`implemented_optional`: it is deliberately excluded from normal core scans unless requested,
because it needs RS and sector proxies the core scan does not compute.

**Track record:** none published.

### The 3/6/7 composite (1)

`three_six_seven_composite` in `scanners/engine/strategy_3_6_7_signals.py`. Counts agreement
across three independently motivated swing methods, and `hits=3` means all three agree
(`scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` §1):

| Component | Rule |
|---|---|
| `method_3_taylor_pullback` | A Stage-2-style daily uptrend makes two consecutive lower closes but stays above ~97% of the 50DMA — an orderly pullback, not a breakdown |
| `method_6_mtf_trend` | Daily 50DMA above a rising 200DMA, rising weekly 10/20/40 EMA stack, positive and rising 6-month monthly trend |
| `method_7_mtf_rs_group` | Method 6 plus top-quintile 63-day RS, at least 65th-percentile 126-day RS, and a strong group proxy |

Run: `cd scanners/engine && python3 strategy_3_6_7_signals.py --top 25`. **Its default
`--cache-path` points at `cache/yahoo_histories_nse_mcap_gt_1500cr_2024_2026.pkl`, which was
deliberately not copied into this repo** (`results/record/provenance/SOURCES.md`), so supply your own panel.

**Track record:** none as a composite. Its components have one, and it is not encouraging — on the
honest PIT universe method 3 does −0.5% CAGR, method 6 does +16.5% and method 7 does +8.9%, all
against a 19.0% equal-weight benchmark (`strategies/swing_methods/out/REPORT.md`). Two known
implementation limits: the group proxy falls back to **market-cap buckets** when sector metadata
is unavailable, and the harness runs on a current-universe panel.

### Meta-intelligence walk-forward ranker (1)

`meta_intelligence_walk_forward_ranker` in `scanners/engine/meta_intelligence_research.py`. Learns
a signal-time ranking from *prior realised outcomes* of the scanners themselves and predicts only
after a minimum training history — a learned version of "which of my scanners is working now".

Run: `cd scanners/engine && python3 meta_intelligence_research.py --min-train 100`. It reads a
scanner run directory (`--run-dir`) and writes to `outputs/meta_intelligence`.

**Track record:** `results/prior_research/meta_intelligence/report.md` and
`feature_importance.csv` (linked here as `results_meta_intelligence`). Status
`implemented_research` — it was never promoted.

### The screener's classification and base-rate stack (3)

This is the most complete composite scoring implementation in the repo, and the one with real
validation evidence.

| Entry | Real file | What it is |
|---|---|---|
| Classifier | `scanners/nifty500_screener/backend/app/signals/classifier.py` | Runs all nine setup templates against today's row for every stock and emits `setup_matches` |
| Base rates | `scanners/nifty500_screener/backend/app/signals/base_rates.py` | **The moat, per that project's own README.** 11 historical base-rate events × 3 forward horizons (5/10/21 trading days), computed *per stock*, so every match is annotated with that stock's own historical edge rather than a universe-wide proxy. 16,764 rows across 509 tickers. The last 21 trading days are excluded from episode counts to avoid look-ahead |
| Composite score | `scanners/nifty500_screener/backend/app/ranking/score.py` | The legacy composite scorer. Retained for compatibility and experiments; the live watchlist deliberately no longer uses it |

**Track record — and this is the useful part.** From `scanners/nifty500_screener/README.md`:

- The old **composite** watchlist did not beat naive momentum. The composite score had to be
  capped from an unbounded multiplicative blowup (6,244 → 100), the edge factor clamped from
  [0.5, 5.0] to [0.5, 2.0], and a `win_rate`-as-both-fraction-and-percent bug fixed. Those are
  the failure modes of composite scoring, found the hard way.
- The replacement **active-template union** still trailed a naive trailing-63d momentum baseline
  by **−2.07 pp mean 21-day alpha** across the four replay dates, even though 10 of 15 observable
  21-day picks had positive alpha versus the Nifty.
- The template head-to-head is what actually worked: it identified `fresh_breakout_with_volume`
  (+3.23 pp) and `momentum_leader` (+2.34 pp) as keeps and `relative_strength_leader` (−1.08 pp)
  as a drop. **The verdict recorded there is that the direction is template selection and removal,
  not more composite scoring.**
- Base rates are de-rated to 0.7 when `n_episodes < 10`, and are **not** conditioned on market
  regime — they use blended-regime medians, so they do not know whether the Nifty was above or
  below its 200DMA during each historical episode.

Run: from `scanners/nifty500_screener/backend/`,
`python3 -m app.jobs.backfill --all --workers 1` (~10 min, must be `--workers 1` because of DuckDB
writer-lock contention), `python3 -m app.jobs.weekly` to rebuild base rates, then
`python3 -m scripts.template_head_to_head` and
`python3 -m scripts.replay_baseline_validation` for the two validation replays.

### Specified but not implemented (3)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`, all `chat_specification`:

| ID | What it would do |
|---|---|
| `sepa_composite_score` | Combine Trend Template, RS, earnings/sales growth, supply and setup quality into a SEPA-style rank |
| `confluence_overlap_ranker` | Rank names by independent scanner-*family* agreement, explicitly without double-counting aliases or close variants — the deduplication problem this taxonomy also has to solve |
| `intraday_conviction_ranker` | Re-rank daily candidates using opening-range acceptance, VWAP, volume pace and market confirmation. Catalogued in [`../execution_portfolio_ops/`](#execution_portfolio_ops) |

### Cross-references

- Columbia's **blends** are confluence at the *portfolio* level rather than the signal level:
  every blend beats every one of its components on Sharpe (`FINAL_REPORT.md` §6). See
  [`../regime_overlays_hedges/`](#regime_overlays_hedges).
- `quality_plus_setup` combines result quality with the pre-event technical setup — see
  [`../event_earnings/`](#event_earnings).
- `robust_training_ensemble`, an ensemble *within* one style, is in
  [`../cross_sectional_ranking/`](#cross_sectional_ranking).
- The full 154-entry catalogue and the deduplication accounting that produced the "57 formal
  scanners" figure (30 exact callables, 13 aliases, 14 branches inside aggregate functions) are in
  [`../_infrastructure/`](#_infrastructure).

---

## execution_portfolio_ops

**Not a way of picking stocks.** Everything here sits between a signal and a filled order, or
after the fill: intraday confirmation of a daily candidate, position sizing, order generation,
cost modelling, and forensic reconstruction of what a book actually did. Included in the taxonomy
because a signal with no execution layer is not a strategy, and because the one place a full
signal-to-fill simulation was run, it lost money.

**Bias posture:** **full-period only — treat as in-sample**. Nothing in this folder generates a signal, so most entries have no track record at all — the exception is the three-engine portfolio simulation set, which is worth reading precisely because it is negative (−14.2% over five years, 97% of plans rejected for want of a slot).

### The multi-engine portfolio simulator — the honest end-to-end result (1)

`scanners/engine/backtest_simulator.py` is the engine (catalogued in
[`../_infrastructure/`](#_infrastructure)); the *results* of running it end-to-end are here
because they are an execution finding, not a signal finding.

**Track record** (`results/prior_research/portfolio_sims/`, linked here as
`results_portfolio_sims`), on the Dhan ≥ ₹1,500 cr universe (1,137 names), ₹10 lakh start capital,
three engines running daily:

| Run | Window | Signals | Trade plans | Executed | Rejected | Net return |
|---|---|---:|---:|---:|---:|---:|
| `dhan_1500cr_oos_5y_three_engine_daily_sim` | 2021-06 → 2026-06 | 64,010 | 35,441 | 1,140 | 34,301 | **−14.2%** |
| `dhan_1500cr_oos_2026_three_engine_daily_sim` | 2026-01 → 2026-06 | 4,351 | 2,396 | 97 | 2,299 | **−9.2%** |
| `dhan_1500cr_speedcheck_jun2021_*` | Jun 2021 only | 1,293 | 644 | 21 | 623 | +8.1% |

Two things to take from this. The five-year run lost 14.2% while the underlying market roughly
doubled, so **the execution layer, not the signals, is where this configuration failed** — and the
mechanism is visible in the table: 35,441 plans generated, 1,140 filled, **97% rejected** by
capital, risk or liquidity gates. A scanner stack that produces 64,000 signals into a ₹10 lakh
book is not a strategy, it is a firehose. The two `speedcheck` runs are also worth keeping: the
serial and 8-way-parallel versions produce byte-identical results (both +8.1%), which is a real
determinism check on the simulator.

Per-run artefacts in each directory: `equity_curve.csv`, `strategy_stats.csv`, `summary.csv`,
`run_config.json`, `universe_used.csv`, `report.md`. Configs at
`scanners/engine/configs/backtest_dhan_1500cr_oos_2025.json` and `backtest_yahoo_50.json`.
Architecture: `scanners/registry/BACKTEST_SIMULATOR.md`.

### Intraday confirmation of daily candidates (2)

| Entry | Real file | What it is | Track record |
|---|---|---|---|
| `may_15_20_intraday_confirmation` | `scanners/engine/backtest_may_1520_strategy.py` | Confirms daily scanner candidates around 09:15/09:20 using an intraday trigger, volume and risk rules — the question of whether waiting five minutes into the session improves a daily signal | Status `implemented_research`; no summary survived. Needs 5-minute bars **and** it imports `run_may_2026_scan` and calls `yfinance` directly, so it is not runnable offline |
| `intraday_live_scan` | `scanners/engine/intraday_live_scan.py` | Live intraday runner for the core pattern engines during market hours | No track record; it is a live tool, not a backtest |

Run: `cd scanners/engine && python3 intraday_live_scan.py` (needs a live feed).

### Order generation, rebalancing and costs (3)

| Entry | Real file | What it is |
|---|---|---|
| Order generator | `strategies/columbia/code/generate_orders.py` | Turns a target book into an order list. The live book of record it produced is `strategies/columbia/results/orders_2026-07-04.csv` |
| Rebalance transforms | `strategies/columbia/code/rebalance.py` | Rebalance-frequency resampling and long-only position transforms — the machinery behind the frequency ladder |
| Cost model | `strategies/columbia/code/costs.py` | Indian equity-delivery costs: ~13 bps per side plus fixed brokerage and depository charges on every unit of turnover, *including* turnover created by a regime switch or an index reconstitution. A crude short-term capital gains overlay is available for taxable books |

**The frequency finding this layer produced** (`strategies/columbia/docs/FINAL_REPORT.md` §8) is one
of the most actionable results in the repo. Each signal has its own sweet spot — the low-vol
top-100 book is best at **two-month** rebalancing (28.4% CAGR, Sharpe 1.54, beating both its
monthly and quarterly versions), the controlled top-20 book is best **monthly** (30.1%, Sharpe
1.50) because a tighter 20-name selection decays faster, and CSMOM is nearly flat across
frequencies. The universal result: **daily rebalancing never wins net of costs for any sleeve**,
and for the concentrated controlled book daily is catastrophic, dropping to Sharpe 0.48. Monthly to
two-month is the cost and tax sweet spot for Indian cash equities.

Cost-model limitation stated in that report: costs are statutory plus brokerage, **market impact
is not modelled**. Fine at personal size in top-500 names, not fine at scale — and below rank 500
the 13 bps model materially understates real impact, which is why the "momentum pays more as you go
smaller" finding is explicitly an upper bound.

Run: `cd strategies/columbia/code && python3 generate_orders.py`.

### Realised-ledger forensics — reverse-engineering an external book (4)

A family that takes an external advisory service's published recommendations and realised ledger
and reconstructs what was actually being done. Research tier, and none of it is a strategy you can
deploy.

| Entry | Real file | What it does |
|---|---|---|
| Entry context | `scanners/engine/analyze_chartist_entry_context.py` | Reconstructs the technical context present at each recommendation, to infer the entry rule |
| Return reconstruction | `scanners/engine/reconstruct_chartist_dhan_returns.py` | Recomputes realised returns from Dhan prices, independent of the published figures |
| Chronological ledger | `scanners/engine/simulate_chronological_dhan_ledger.py` | Replays the recommendations in true chronological order with realistic fills, which is the only way to test a published track record |
| Star-allocation sim | `scanners/engine/simulate_star_allocation_portfolio.py` | Simulates the service's own conviction-weighted (star) allocation scheme |
| Recommendation paths | `scanners/engine/analyze_screenshot_recommendation_paths.py` | Reconstructs price paths for recommendations that only exist as screenshots |

The exit-side companion, `analyze_chartist_exit_context.py`, is catalogued in
[`../exit_policies/`](#exit_policies).

Run: `cd scanners/engine && python3 simulate_chronological_dhan_ledger.py` (and siblings). Each
expects ledger inputs — check the argparse block before running.

### Specified but not implemented — the four agent specs (4)

From `scanners/registry/ALL_MOMENTUM_SCANNERS.md`, all `agent_specification`. No code exists for
any of them; they are design notes for an agentic operations layer.

| ID | What it would do |
|---|---|
| `risk_first_position_sizer` | Size positions from entry-to-stop risk, portfolio heat, liquidity and correlation |
| `open_position_health_agent` | Continuously evaluate open trades for trend, demand, breakout health and exit-rule state |
| `two_for_one_reallocation_agent` | Rotate capital only when a replacement is materially better on expected quality and risk |
| `journal_feedback_agent` | Feed realised execution and outcome diagnostics back into parameter and ranking research |

`intraday_conviction_ranker` (re-rank daily candidates on opening-range acceptance, VWAP, volume
pace and market confirmation) is a fifth `chat_specification` on this axis; it is listed in
[`../confluence_composite_scoring/`](#confluence_composite_scoring).

### Cross-references

- ATR sizing with a 12% weight cap is inside the locked FABLE-15 spec
  (`strategies/fable15/engine/bt.py`) — see
  [`../cross_sectional_ranking/`](#cross_sectional_ranking).
- Fixed-slot sizing (10 positions × 10%, 0.2%/side, 126-day momentum tie-break, delisting
  force-exits) is the shared convention of the swing-methods harness
  (`strategies/swing_methods/sim.py`, in [`../_infrastructure/`](#_infrastructure)).
- The **name-floor** finding — a 15-name minimum turns a −6.0% 2026 result into +3.3% by
  preventing collapse into a single position — is a position-sizing result reported under
  [`../cross_sectional_ranking/`](#cross_sectional_ranking).

---

## _infrastructure

**Not a momentum style.** This folder exists so that `../results/record/provenance/TAXONOMY.md` can account for every
file in the repo without pretending that a data fetcher is a strategy. Everything here is
plumbing: backtest engines, universe construction, data pipelines, and the registries that
catalogue the rest.

The leading underscore keeps it sorted first and signals "read the other twelve folders for
strategies".

### The registries — read these first (5)

| File | Real path | What it is |
|---|---|---|
| `ALL_MOMENTUM_SCANNERS.md` | `scanners/registry/ALL_MOMENTUM_SCANNERS.md` | **The canonical 154-entry catalogue.** Every scanner, model and policy with role, data requirement, status and implementation file. This taxonomy is a re-cut of it |
| `all_momentum_scanners.py` | `scanners/registry/all_momentum_scanners.py` | The same registry as structured data, with `by_id()`, `filter_scanners()` and `summary()` helpers — query it instead of grepping the markdown |
| `STRATEGY_REGISTRY.md` | `scanners/registry/STRATEGY_REGISTRY.md` | The formal 57-scanner reconciliation: 4 core + 1 five-star + 1 daily flag + 7 Minervini + 44 Batch-2 |
| `RESEARCH_SLEEVE_REGISTRY.md` | `scanners/registry/RESEARCH_SLEEVE_REGISTRY.md` | The non-registry research sleeves — 3/6/7, post-earnings absorption, adaptive momentum, the 11 Zohren sleeves, 7 swing methods, the SSR family, exit research |
| `BACKTEST_SIMULATOR.md` | `scanners/registry/BACKTEST_SIMULATOR.md` | Architecture of the multi-engine simulator |

The counting worth knowing before you trust any total: of the "57 formal scanners", the code audit
found **30 exact Python callables, 13 aliases to differently named callables, and 14 branches or
metrics inside aggregate functions**. So the registry counts behaviours, not functions. The 154
figure adds research sleeves, portfolio models and exit policies on top.

### Backtest and replay engines (4)

| Entry | Real file | What it is |
|---|---|---|
| Multi-engine simulator | `scanners/engine/backtest_simulator.py` | 59 KB. Full signal → trade plan → order → fill simulation with capital, risk and liquidity gates. Configs in `scanners/engine/configs/`. Its end-to-end results, which are unflattering, are reported in [`../execution_portfolio_ops/`](#execution_portfolio_ops) |
| Registry replay | `scanners/engine/backtest_momentum_entry_scanners.py` | **The right harness for most of this taxonomy.** Frozen-rule, no-lookahead replay of the whole scanner registry. Most pattern scanners in this repo have no published track record; this is how you give them one |
| Forward rebalance | `scanners/engine/forward_rebalance_scanner_engine.py` | Walk-forward rebalanced portfolio construction from scanner output |
| Dated scan runner | `scanners/engine/run_may_2026_scan.py` | The combined dated scan whose `ParamSet`/`detect` are imported by the intraday confirmation backtest |

Run: `cd scanners/engine && python3 backtest_momentum_entry_scanners.py --cache <panel> --universe <csv>`.

### The new unified engine and visualiser (2)

| Entry | Real path | What it is |
|---|---|---|
| `unified_backtest_engine` | `backtest/` | One engine, two execution models (EVENT signal-replay and a rebalanced mode), one output contract. Reads from `data/` and never writes to it. Python 3.12, pandas + numpy + pyarrow only. `python3 run_backtest.py …` and `python3 tests/test_engine.py` both work from inside `backtest/` |
| `visualiser` | `visualiser/` | Turns a run directory into charts, a single self-contained HTML report and a machine-readable `metrics.json`. Matplotlib/Agg only, no CDNs. `plot_report.py` for one run, `compare_runs.py` to overlay several, `demo/` for a worked example |

These two are the intended forward path: rather than adding a sixteenth bespoke harness, point the
unified engine at a strategy and render the result. See their own READMEs (`backtest/README.md`,
`visualiser/README.md`) for the output contract.

### Data pipeline and fetchers (7)

| Entry | Real file | What it is |
|---|---|---|
| `watchlist_parquet_db.py` | `scanners/engine/watchlist_parquet_db.py` | Maintains the watchlist parquet DB at `scanners/engine/data/watchlist_db/`, which symlinks to the canonical panel in `data/ohlcv/` |
| `fetch_dhan_daily.py` | `scanners/engine/fetch_dhan_daily.py` | Dhan daily fetcher for the scanner workspace |
| `01_clean.py` | `strategies/fable15/engine/01_clean.py` | FABLE-15 step 1: cleans raw OHLCV into `ohlcv_clean.parquet` |
| `03_features.py` | `strategies/fable15/engine/03_features.py` | FABLE-15 step 2: builds `features.parquet`. **Both derived caches were deliberately excluded from this repo (167 MB + 31 MB), so these two must be run before anything in the FABLE-15 family** |
| `data_layer.py` | `strategies/columbia/code/data_layer.py` | Loads price panels and point-in-time Nifty 500 membership into one `Panel` object; owns all Columbia data paths. Contract: `strategies/columbia/code/CONTRACT.md` |
| `swing_data.py` | `strategies/swing_methods/data.py` | Universe loaders for the eight swing-benchmark datasets |
| `swing_sim.py` | `strategies/swing_methods/sim.py` | Daily portfolio simulator with the shared conventions: signal at day-t close, fill at t+1 open, long-only, 10 slots × 10%, 0.2%/side, 126-day momentum tie-break, delisting force-exits |

**Dhan tokens are 1-day JWTs.** No token is stored in this repo — `code/.dhan_token` was
deliberately excluded as a secret (`results/record/provenance/SOURCES.md`). Paste a fresh one before any fetch.

### Universe construction — where the honesty lives (6)

The single largest measured effect in this entire repo is not a strategy, it is universe choice.
These are the files that determine it.

| Entry | Real file | What it is |
|---|---|---|
| `pit_universe.py` | `strategies/columbia/code/pit_universe.py` | Builds a synthetic point-in-time universe of the top 500/750/1000 names by trailing liquidity, using only data available on each day. It validated itself: the top-500 version reproduces the real PIT Nifty 500 results within tolerance |
| `top1000_universe.py` | `strategies/columbia/code/top1000_universe.py` | Top-1000-by-volume-today universe — the deliberately *biased* construction used to measure bias |
| `build_nifty750_pit.py` | `scanners/engine/build_nifty750_pit.py` | PIT membership builder for the SSR reverse-engineering work; output at `results/prior_research/ssr_maverick/nifty750_point_in_time_membership.csv` |
| `run_universe_expand.py` | `strategies/columbia/code/run_universe_expand.py` | How universe size affects the edge |
| `run_index_universes.py` | `strategies/columbia/code/run_index_universes.py` | Sleeve suite on the piecewise ex-ante ledgers built from archived NSE lists (Nifty 100 / Midcap 150 / Smallcap 250 / Microcap 250) |
| `run_totalmarket_exante.py` | `strategies/columbia/code/run_totalmarket_exante.py` | Builds ex-ante total-market membership from Wayback constituent snapshots, each list used only from its own publication date forward |

**The numbers these produced**, from `strategies/columbia/docs/FINAL_REPORT.md` §7 and §10:

- Running identical configurations on the 1,000 most-traded names *today* instead of a true PIT
  universe added **+9.5 CAGR points and +0.48 Sharpe** across twelve cells, and hit concentrated
  momentum hardest: CSMOM top-50 inflated from 23.6% to **51.2%** CAGR. Roughly 0.4 Sharpe of that
  is plausibly real breadth; the rest is hindsight.
- The nine archived Nifty 500 snapshots **externally validate** the membership ledger the whole
  project rests on, agreeing at 99.2% or better inside the backtest window; the only weaker dates
  (2018, 2019) are explained entirely by ticker renames such as MOTHERSUMI → MOTHERSON.
- The independently measured breadth premium below the Nifty 500 is **3 to 5 CAGR points with no
  risk-adjusted improvement**, revising down an earlier synthetic-universe estimate of 7 points.

The swing study measured the same thing from the other direction: a 20-day breakout does 42.5%
CAGR on the union of past and present Nifty-500 members and **15.0%** on true PIT — about two
thirds of the apparent edge was knowing tomorrow's index members today
(`strategies/swing_methods/out/REPORT.md`).

The adversarial audit (`strategies/columbia/docs/AUDIT.md`) found no lookahead bug and no
survivorship leak, and found that the one data-filter asymmetry that does exist nulls extreme
*positive* returns but not extreme negative ones — making results slightly pessimistic rather than
inflated. **Read that audit before quoting any Sharpe from this repo.**

### Parameter sweeps and reporting (5)

| Entry | Real file | What it is |
|---|---|---|
| `sweep.py` | `strategies/columbia/code/sweep.py` | Parameter-sweep primitives |
| `backtest.py` | `strategies/columbia/code/backtest.py` | The vol-targeted cross-sectional backtester every Columbia sleeve runs through |
| `build_master_table.py` | `strategies/columbia/code/build_master_table.py` | Assembles `strategies/columbia/results/MASTER_TABLE.csv` — the year-by-year grid across strategies |
| `make_plots.py` | `strategies/columbia/code/make_plots.py` | Charts plus `benchmark_comparison.csv` |
| `scanner_inventory.py`, `build_desktop_scanner_catalog.py` | `scanners/engine/` | Inventory and catalogue builders that produced the registry files above. Latest inventory: `results/prior_research/universes/scanner_inventory_latest.csv` |

### Known issues carried into this repo

All from `results/record/provenance/SOURCES.md`, and all of them will bite someone eventually:

1. **shaktimaan source is lost** — only `.pyc` plus disassembly survived. See
   [`../stage_analysis_weinstein/`](#stage_analysis_weinstein).
2. **FABLE-15 `04_*.py` is missing.** `sectors_final.parquet` has no producer script anywhere;
   treat it as a frozen input. The locked spec is **duplicated in four files** (`06_oos.py`,
   `07_scan.py`, `10_stack.py`, `11_stack_scan.py`) and must be kept in sync by hand.
3. **There is no futures data or F&O code here.** Both were deleted 2026-07-27
   ([`DELETIONS.md`](DELETIONS.md)); this repo is cash equity only.
4. **nifty500_screener DuckDB: six indicator columns are NULL on all historical bars**, written
   only on each ticker's latest bar.
5. **The fundamental/event feed stubs and the scanners that read them are gone** (removed
   2026-07-27). They ran on header-only CSVs and never produced a signal. See
   [`../event_earnings/`](#event_earnings).
6. Delisted/suspended tickers freeze at their last trading date by design.

Also not copied and therefore not runnable without a rebuild: `features.parquet` and
`ohlcv_clean.parquet` (FABLE-15), Columbia panel pickle caches (~767 MB), `_cache/` for the swing
methods (744 MB), the Codex yfinance fetch caches (~290 MB) that several scanners default to, and
`node_modules` for the screener frontend.
