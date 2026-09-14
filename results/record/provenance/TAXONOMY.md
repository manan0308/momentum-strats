# TAXONOMY — the catalog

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

Every distinct thing this repo can run, listed **exactly once**. If an idea exists in three
files, it is one entry here with three pointers — not three entries. If two files look alike
but produce different results, they are two entries and the row says why.

Three sections, because there are three kinds of thing and mixing them is how a research
diagnostic ends up quoted as a track record:

| Section | Question it answers |
|---|---|
| [SCANNERS](#1-scanners) | "Which stocks look interesting *today*?" |
| [STRATEGIES](#2-strategies) | "What do I hold, and when do I trade?" |
| [EXIT RULES & OVERLAYS](#3-exit-rules--overlays) | "When do I get out / when do I stand aside?" |

Plain-English names come from [`GUIDE.md`](GUIDE.md). The browsable view of the same
material, organised by style and citing the real files by path, is
[`BY_MOMENTUM_STYLE.md`](BY_MOMENTUM_STYLE.md). What was deleted, and
where it still exists: [`DELETIONS.md`](DELETIONS.md).

## Counts

<!-- COUNTS
SCANNERS: runnable=60 spec=14 archived=0
STRATEGIES: runnable=36 spec=5 archived=1
EXITS: runnable=55 spec=13 archived=0
-->

| Section | Unique entries | Runnable here | Spec only | Archived |
|---|---:|---:|---:|---:|
| SCANNERS | 74 | 60 | 14 | 0 |
| STRATEGIES | 42 | 36 | 5 | 1 |
| EXIT RULES & OVERLAYS | 68 | 55 | 13 | 0 |
| **Total** | **184** | **151** | **32** | **1** |

Entries are numbered within each section, contiguously from 1, and the numbering *is* the
count — `verify_taxonomy.py` enforces that. A row numbered `21–28` is eight entries that share
one implementation (branches inside one function); a row numbered `48` that names seven
scoring policies is one entry, because there is one scanner with a policy argument.

Down from the 230 the previous version of this file claimed, and the difference is almost
entirely **de-duplication, not deletion**. The old count listed the same strategy under its
research name, its production name and its ported name; counted eleven saved ranking files
alongside the code that reproduces them; and counted `w_close_below_40ema` three times because
it appears in two harnesses under three aliases. The handful of genuine deletions is logged in
[`DELETIONS.md`](DELETIONS.md).

## Bias posture — read this before quoting any number

Every entry carries one of exactly four labels. Nothing is allowed to claim more than its
evidence supports.

| Label | What it means |
|---|---|
| **walk-forward validated** | Parameters or config selection were frozen using only prior data, then scored on the window that followed, repeatedly. The strongest evidence in this repo. |
| **OOS split documented** | One explicit train/test date split, stated in the code, with both numbers published. Weaker than walk-forward — the split was chosen once — but honest. |
| **full-period only — treat as in-sample** | Backtested across the whole history in one pass. Perfectly useful for comparing rules against each other; **not** a forecast. |
| **spec only, never backtested** | Written rules, no run. |

Two further caveats attach to the *numbers* rather than the method, and they matter more than
the choice of strategy:

1. **Universe honesty dominates everything.** The same 20-day breakout earns 42.5% CAGR on the
   union of all past and present Nifty-500 members and 15.0% on a true point-in-time universe
   (`strategies/swing_methods/out/REPORT.md`). Columbia measured the same effect independently
   at +9.5 CAGR points. **Any figure not labelled PIT is inflated.** Rows below say which
   universe produced the number.
2. **2014–2026 was a bull market**, and most of the equity here was fitted inside it.
   `strategies/columbia/docs/AUDIT.md` recommends a **0.2–0.35 Sharpe haircut** for
   best-of-many-configs selection on top of everything reported.

---

# 1. SCANNERS

Per-stock entry signals: given today's bars, which names qualify. They do not size positions,
hold cash, or decide when to sell — that is sections 2 and 3.

**Posture for this whole section, stated once:** every scanner here is
**full-period only — treat as in-sample**, except the fourteen marked spec-only, which were
never run at all. No scanner in this repo has a documented out-of-sample split. The
comparative studies (which of these fires more usefully than that one) hold the entry rule
constant and are worth reading; the absolute hit rates are not forecasts. They also run on the
current watchlist parquet, which is survivorship-biased — the honest PIT re-runs live in
`backtest/`, not here.

Full per-scanner detail — what each one flags, how to run it, what it found — is in the style
sections of [`BY_MOMENTUM_STYLE.md`](BY_MOMENTUM_STYLE.md). This table is
the index.

**Why 60 here but 45 in the scanner registry.** They count different things and both are
right. `scanners/registry/ALL_MOMENTUM_SCANNERS.md` counts 45 *formal registry* scanners, all
of them inside `scanners/engine/`. This table adds the 21 `nifty500_screener` templates and
indicators, which the engine registry has never covered, and in the other direction collapses
two families that the registry lists per-policy: the adaptive momentum ranker (7 policies → 1
entry, #48) and the SSR policy searches (4 harnesses → 1 entry, #50). Net: 39 engine-side rows
+ 21 screener rows = 60. Each row below points at code that exists.

| # | Plain-English name | Aliases / old names | What it flags | Canonical implementation |
|---|---|---|---|---|
| 1 | Pole-and-base breakout | `pole_base` | Sharp advance, tight base, break of the base high | `scanners/engine/eod_combined_scan.py` |
| 2 | Pre-breakout watch | `high_priority_prebreakout` | Coiled just under a visible ceiling, not through it yet | `scanners/engine/eod_combined_scan.py` |
| 3 | Livermore pivotal price | `livermore_pivot_system` | Clears the pivotal price with confirmation | `scanners/engine/batch2_overlay_scanners.py` |
| 4 | Zanger bull flag | `zanger_bull_flag` | Flag after a pole, breaking the flag high | `scanners/engine/batch2_overlay_scanners.py` |
| 5 | Zanger flat channel | `zanger_flat_channel` | Horizontal channel top cleared | `scanners/engine/batch2_overlay_scanners.py` |
| 6 | Zanger descending channel | `zanger_descending_channel` | Downward channel broken upward | `scanners/engine/batch2_overlay_scanners.py` |
| 7 | Zanger inverted head & shoulders | `zanger_inverted_head_shoulders` | Neckline break of an inverse H&S | `scanners/engine/batch2_overlay_scanners.py` |
| 8 | Zanger wedge key reversal | `zanger_wedge_key_reversal` | Wedge resolved by a key reversal bar | `scanners/engine/batch2_overlay_scanners.py` |
| 9 | All-time high on volume surge | `zanger_all_time_high_volume_surge` | New all-time high with a volume expansion | `scanners/engine/batch2_overlay_scanners.py` |
| 10 | Fresh breakout with volume | `fresh_breakout_with_volume` | New high plus participation (live watchlist template) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 11 | 52-week-high breakout | `52w_high_breakout` | Clears the 52-week high (template currently inactive) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 12 | Chart-pattern primitives | flag / new-high-cluster / tight-consolidation | Shared geometry other templates consume | `scanners/nifty500_screener/backend/app/indicators/patterns.py` |
| 13 | Short reversal 3–5 day | `short_reversal`, `3-5d-reversal` → `short_reversal_3_5d` | Strong name pauses 3–5 sessions, then resumes | `scanners/engine/eod_combined_scan.py` |
| 14 | Absorption memory watch | `absorption_memory_watch` | Revisits a level where supply was previously absorbed | `scanners/engine/eod_combined_scan.py` |
| 15 | Stair-step continuation | `stair_step_continuation` | Orderly higher-low ladder, next step starting | `scanners/engine/batch2_overlay_scanners.py` |
| 16 | Daily flag | `vcpswing_daily_flag` (+ `_strict`, `_adaptive` settings) | Tight daily flag inside an uptrend. The three strictness settings are configuration, not separate scanners | `scanners/engine/daily_flag_screener.py` |
| 17 | Pullback to support in uptrend | `pullback_to_support_in_uptrend` | Shallow retracement into a rising average | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 18 | Fractal pullback profiler | 5-bar fractal | Per-stock pullback depth/duration base layer | `scanners/nifty500_screener/backend/app/signals/pullback.py` |
| 19 | VCP footprint | `vcp_footprint` | Successive contractions measured inside a base | `scanners/engine/minervini_scanners.py` |
| 20 | Volume dry-up at pivot | `dryup_at_pivot` | Volume contracts into the pivot | `scanners/engine/minervini_scanners.py` |
| 21 | VCP pivot breakout | `minervini_vcp_breakout` → `vcp_pivot_breakout` | Contraction sequence resolved upward | `scanners/engine/minervini_scanners.py` |
| 22 | Low cheat entry | `low_cheat` | Early entry low in the base, Minervini's cheat | `scanners/engine/minervini_scanners.py` |
| 23 | Power play | `power_play` | Explosive advance then a tight high-level pause | `scanners/engine/minervini_scanners.py` |
| 24 | Flag breakout (contraction-qualified) | `flag_breakout` | Flag that also passes the contraction test | `scanners/engine/minervini_scanners.py` |
| 25 | Three weeks tight / inside days | `inside_days_3_weeks_tight` | Three tight weekly closes or stacked inside days | `scanners/engine/batch2_overlay_scanners.py` |
| 26 | Base on base | `base_on_base` | Second base built on top of the first without giving back | `scanners/engine/batch2_overlay_scanners.py` |
| 27 | Time-compression rejection | `time_compression_rejection` | Quality filter: base built too fast to be real | `scanners/engine/batch2_overlay_scanners.py` |
| 28 | Coiled spring | `tight_coiled_spring` | Volatility squeeze template (inactive) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 29 | Volatility-regime classifier | — | Labels each stock's volatility state for the templates above | `scanners/nifty500_screener/backend/app/indicators/volatility_regime.py` |
| 30 | Stage-2 trend template | `stage2_trend_template` | Minervini's eight-condition Stage-2 gate | `scanners/engine/minervini_scanners.py` |
| 31 | Weinstein stage classifier | — | Assigns stage 1–4 (NULL on historical bars — known bug) | `scanners/nifty500_screener/backend/app/indicators/stage_analysis.py` |
| 32 | Shakeout and recover | `shakeout_undercut_recover` | Support undercut then immediately reclaimed | `scanners/engine/batch2_overlay_scanners.py` |
| 33 | Squat reversal recovery | `squat_reversal_recovery` | High-volume stall that reverses back up | `scanners/engine/batch2_overlay_scanners.py` |
| 34 | Early-day reversal (daily proxy) | `early_day_reversal_daily_proxy` | Intraday reversal approximated on daily bars | `scanners/engine/batch2_overlay_scanners.py` |
| 35 | Tennis-ball health score | `tennis_ball_health_score` | How sharply a name bounces from its dips | `scanners/engine/batch2_overlay_scanners.py` |
| 36 | Oversold in uptrend | `oversold_in_uptrend` | Oscillator washout with the trend intact (inactive) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 37 | Hurst-gated mean reversion | `mean_reversion_long` | Mean reversion only where Hurst says the series reverts (inactive) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 38 | Anchored-VWAP reclaim | `anchored_vwap_reclaim` | Price reclaims the VWAP anchored at 52wH/52wL/90d (inactive) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 39 | Hurst exponent | — | Trend-vs-revert measure (NULL historically — known bug) | `scanners/nifty500_screener/backend/app/indicators/hurst.py` |
| 40 | Anchored VWAP | — | The anchored-VWAP levels themselves | `scanners/nifty500_screener/backend/app/indicators/anchored_vwap.py` |
| 41 | Post-earnings absorption | `post_earnings_absorption` (+ 10/20/30% impulse settings) | Result-day supply absorbed rather than sold into. The three thresholds are settings of one scanner | `scanners/engine/post_earnings_absorption_scanner.py` |
| 42 | Absorption threshold sweep | `post_earnings_absorption_threshold_sweep_5_to_70` | Sensitivity study of #41, not a signal | `scanners/engine/sweep_absorption_impulse_thresholds.py` |
| 43 | Momentum leader | `momentum_leader` | Top-ranked by composite momentum (live watchlist) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 44 | Relative-strength leader | `relative_strength_leader` | Leads on RS vs index and sector (dropped from watchlist) | `scanners/nifty500_screener/backend/app/signals/setups.py` |
| 45 | Relative-strength engine | — | RS vs Nifty and vs sector, feeding the above | `scanners/nifty500_screener/backend/app/indicators/relative_strength.py` |
| 46 | Momentum-quality / acceleration | — | Is the momentum smooth and accelerating or lumpy | `scanners/nifty500_screener/backend/app/indicators/momentum_quality.py` |
| 47 | Multi-timeframe alignment | — | Daily / weekly / monthly trend agreement | `scanners/nifty500_screener/backend/app/indicators/multi_tf.py` |
| 48 | Adaptive momentum ranker | 7 policies: `baseline_sharpe252`, `balanced_relative_strength`, `risk_adjusted_multi_horizon`, `dual_horizon_quality`, `slow_momentum_fast_confirmation`, `low_risk_persistent_momentum`, `robust_training_ensemble` | One ranker with seven scoring policies — listed as one entry, policies named | `scanners/engine/adaptive_momentum_scanner.py` |
| 49 | SSR maverick clone | `ssr_maverick_clone` | Reverse-engineered clone of an external subscription screen | `scanners/engine/ssr_maverick_clone.py` |
| 50 | SSR policy searches | `ssr_modified_sharpe_policy_search`, `ssr_dual_horizon_search`, `ssr_hidden_factor_search`, `ssr_maverick_meta_fit` | Four search harnesses over the same clone target — one entry, heavily tuned by construction | `scanners/engine/ssr_*.py` |
| 51 | Five-star cheat | `five_star_cheat` | Five independent conditions agreeing on one name | `scanners/engine/eod_combined_scan.py --include-five-star` |
| 52 | 3-6-7 composite | `three_six_seven_composite` | Three-of-six-of-seven vote across styles | `scanners/engine/strategy_3_6_7_signals.py` |
| 53 | Meta-intelligence ranker | `meta_intelligence_walk_forward_ranker` | Ranks the scanners themselves; despite the name, no frozen-selection protocol | `scanners/engine/meta_intelligence_research.py` |
| 54 | Setup classifier | — | Applies all nine screener templates across the universe | `scanners/nifty500_screener/backend/app/signals/classifier.py` |
| 55 | Per-stock base rates | — | 11 events × 3 horizons, historical hit rates per stock | `scanners/nifty500_screener/backend/app/signals/base_rates.py` |
| 56 | Composite score helper | — | Legacy blended score; the live watchlist deliberately bypasses it | `scanners/nifty500_screener/backend/app/ranking/score.py` |
| 57 | Intraday live scan | — | Same signals against a live intraday feed | `scanners/engine/intraday_live_scan.py` |
| 58 | Volume dry-up, standalone | `volume_dry_up_standalone` | Volume contraction on its own, not qualified by a base — the un-gated cousin of #20 | `scanners/engine/batch2_overlay_scanners.py` |
| 59 | Overhead-supply detector | `overhead_supply_detector` | Quality filter: how much trapped supply sits above the current price | `scanners/engine/batch2_overlay_scanners.py` |
| 60 | Power earnings gap (proxy) | `power_earnings_gap_proxy` | Large gap that holds, with volume and constructive post-gap structure. **Honest caveat: this is an OHLCV gap proxy** — with no earnings calendar it cannot prove earnings caused the gap | `scanners/engine/batch2_overlay_scanners.py` |

**Spec only, never backtested (14).** Written down, no code:
`high_tight_flag`, `handle_pivot`, `double_bottom_cheat`, `ipo_young_leader_primary_base`,
`gap_up_pullback_cheat`, `stage2_ema_pullback_cheat`, `base_count_late_stage_risk`,
`stage4_serial_gapper_avoid`, `leadership_rs_rank_gate`, `rs_during_market_correction`,
`sepa_composite_score`, `confluence_overlap_ranker`, `mvp_ants_accumulation`,
`low_volume_out_high_volume_in`. Several need data this repo does not have — intraday bars,
IPO metadata. Definitions: `scanners/registry/ALL_MOMENTUM_SCANNERS.md`.

Four further earnings concepts (`earnings_urgency`, `pre_result_tape`,
`post_result_vwap_acceptance`, `e2e_gandhar_similarity`) were dropped from the catalog with
the fundamental-scanner purge — they had no code, and every one of them needed a
point-in-time results feed this repo does not have. See [`DELETIONS.md`](DELETIONS.md) §3.

**Not counted, and why.** One phrase, `aspera_score_unresolved`, was used in conversation and
never given a definition; nothing was invented to fill the gap. The seven swing methods also
exist as a diagnostic panel in `scanners/engine/backtest_swing_transcript_methods.py`; that
panel runs on the current universe and is **not** a separate strategy — it points at entries
30–36 in the next section, which are the PIT-honest versions.

---

# 2. STRATEGIES

Portfolio-level systems: they decide what to hold, how much, and when to trade it.

## 2a. Runnable on the unified engine

`cd backtest && python3 run_backtest.py --mode portfolio --signals <id> --pit`

Entries 2 and 3 became native engine builtins on 2026-07-26
(`backtest/ported_strategies.py`), joining 1 and 4; all four now run from the
same CLI. Every result below is net of the default itemised Groww delivery cost
model (`costs.py`), and each run directory carries a `nav_gross` column and a
`cost_breakdown` so the drag can be attributed. Run `hitpicks_v6` with
`--rebalance weekly` so its Friday stop checks can fire.

| # | Plain-English name | Aliases | What it does | Canonical | Other representations | Bias posture | Best honest documented result |
|---|---|---|---|---|---|---|---|
| 1 | **Momentum Top-15** | `mom126_top15` | Hold the 15 strongest by 6-month return, equal weight, rebalance monthly | `backtest/builtin_strategies.py::momentum_rank_fn` | — | **full-period only — treat as in-sample.** `backtest/walkforward.py` covers exactly this family, but only an 18-month smoke run has been done (`outputs/wf_smoke`) | PIT Nifty-500, 2020-06→2026-07, net of itemised Groww delivery costs: **24.8% CAGR, Sharpe 0.98, −42.4% max drawdown** (`backtest/outputs/demo_mom126_top15_pit/`) |
| 2 | **Keep-Winners Rotation 7/3** | Conviction Rotation 7/3, `rotate3_score`, `rotate3_conviction` | Score on trend + calmness (rewards *not* being overextended); each month keep up to 7 holdings still in the top 25, replace the rest with the best fresh names. Low churn | `backtest/ported_strategies.py::rotate3_weight_fn` | Research origin: `strategies/columbia/code/controlled_momentum.py::build_rotate3`. Written spec: `strategies/momentum_live/strategies/conviction_rotation_7_3.md` | **full-period only — treat as in-sample** | PIT Nifty-500, 2020-06→2026-07, net: **22.3% CAGR, Sharpe 1.09, −30.0% max drawdown** (`backtest/outputs/rotate3_conviction_full/`). ⚠️ `momentum_live/README.md` advertises 45.78% CAGR for the same rule, and **that figure is not re-derivable from anything in this repo** — its outputs are gitignored upstream. It also runs a top-700 proxy universe, which its own README admits inflates against PIT. The PIT numbers from that same stack are **28.4% observed-calendar PIT, 23.3% PIT-monthly, and −4.1% PIT-monthly over 2024-26** — the last of which matters most and is the one nobody quotes. Our independent engine port landing at 22.3% is consistent with that PIT-monthly lineage, which is mutual corroboration rather than coincidence. An earlier version of that pipeline also had a confirmed lookahead bug, since fixed — a reason to prefer the numbers computed here. **Use 22.3%, and never 45.78%** |
| 3 | **Bull-Score 9-Point System** | Hitpicks V6, `hitpicks_v6`, `hitpicks_v6_bull_score` | Score every stock 0–9 on trend/momentum/structure/RSI; buy only 7+, only in the 10 strongest sectors; hold 20–55% cash depending on NIFTY vs its 200-day; weekly stop checks | `strategies/hitpicks/` (`STRATEGY.md` is the spec, `src/backtest.py` + `src/screener.py` the code) | Engine port: `backtest/ported_strategies.py::hitpicks_v6_weight_fn`, with three documented conservative deviations | **walk-forward validated** — three independent windows (2020-21, 2022-23, 2024-26), `strategies/hitpicks/results/EXPERIMENT_SUMMARIES.md` | Own stack, **PIT Nifty-500 with friction**, 2020-01→2026-04. The production baseline is the 8-position book: **16.8% CAGR, Sharpe 0.92, −27.8% max drawdown**; the 15-position variant in the same file is 16.8% / 1.02 / −20.4% (`strategies/hitpicks/results/EXPERIMENT_SUMMARIES.md`, section `production_baseline_8pos_friction/summary.md`). Deploy-honest number: **16.8%**. A 32.9% figure circulates for this strategy — that is the hand-curated universe run and is a hindsight diagnostic, not deployable. ⚠️ The engine port's 27.2% / 1.53 run used the **full current watchlist**, not PIT — survivorship-biased, do not quote it. Walk-forward also shows config ranks are weak-to-negative across windows (Spearman 0.18 / −0.25 / 0.52), so the *family* is better evidenced than any specific configuration |
| 4 | **Fresh Breakout** | `donchian20_above200` | Buy 20-day-high breakouts above the 200-day average | `backtest/builtin_strategies.py::build_donchian_signals` | — | **full-period only — treat as in-sample** | PIT Nifty-500, event mode, 2020-06→2026-07, net: **−3.2% CAGR** (gross +4.9%, eaten entirely by cost on 1,300 trades). Kept as an honest baseline, not a recommendation |

## 2b. FABLE-15 family — `strategies/fable15/`

Weekly, risk-adjusted momentum. The one family in the repo with a clean, code-stated
in-sample / out-of-sample split: **IS 2020-07→2023-12, OOS 2024-01→2026-07**
(`strategies/fable15/engine/06_oos.py`). Benchmark in every row is the equal-weight eligible
universe over the same window, which did **47.4% IS / 14.9% OOS / 32.9% full**.

| # | Plain-English name | Aliases | What it does | Canonical | Bias posture | Result |
|---|---|---|---|---|---|---|
| 5 | **Risk-Adjusted Momentum Top-15** | FABLE-15, locked spec 2026-07-14 | 15 names by risk-adjusted 3m+6m momentum + volume accumulation + sector-rotation bonus, weekly, with a crash filter | `strategies/fable15/engine/bt.py` (the locked `Params` literal is duplicated in `06_oos.py`, `07_scan.py`, `10_stack.py` and `11_stack_scan.py` and must be kept in sync by hand — there is no single source of truth for it) | **OOS split documented** | IS **68.3%** CAGR / 2.25 Sharpe · OOS **12.1%** / 0.63 · full 42.7% / 1.63, −38.6% DD. **Out-of-sample it lost to its own equal-weight benchmark (12.1% vs 14.9%).** Both numbers are real; only the second is evidence |
| 6 | **Hedged Momentum Stack** | EQ-STACK | 70% of #5 + 30% VCP breakout sleeve, plus gold/gilt diversifiers and a tactical index short in bad markets | `strategies/fable15/engine/10_stack.py`, `11_stack_scan.py` | **OOS split documented** | Full **35.0%** CAGR / 1.66 / −28.3% · OOS **12.9%** / 0.75 (vs 14.9% benchmark). The hedges bought a shallower drawdown, not more return. The VCP sleeve is the drag: 11.8% full-period on its own |
| 7 | **Breadth-Gated Breakout Book** | SWING-X | Concentrated breakout book that stops taking new trades when market breadth dies | `strategies/fable15/engine/09_swingx.py` | **full-period only — treat as in-sample** (no OOS curve was exported for this one) | Full period **32.5% CAGR, Sharpe 1.29, −34.5% DD** |
| 8 | Swing sleeve — **breakout** | `sig_breakout` | 20-day-high style breakout entry with the shared ATR/chandelier exits | `strategies/fable15/engine/sw.py` | **OOS split documented** | IS 35.3% / 1.39 · **OOS 16.4% / 0.73** — the only sleeve of the five still positive out-of-sample |
| 9 | Swing sleeve — **VCP** | `sig_vcp` | Volatility-contraction entry | `strategies/fable15/engine/sw.py` | **OOS split documented** | IS 26.8% / 1.58 · **OOS −8.4% / −0.64** |
| 10 | Swing sleeve — **pullback** | `sig_pullback` | Shallow-retracement entry | `strategies/fable15/engine/sw.py` | **OOS split documented** | IS 44.7% / 1.60 · **OOS −9.5% / −0.26** — the biggest in-sample-to-out-of-sample collapse in the repo |
| 11 | Swing sleeve — **Stage 2** | `sig_stage2` | Weinstein Stage-2 entry | `strategies/fable15/engine/sw.py` | **OOS split documented** | IS 14.2% / 0.99 · **OOS −4.2% / −0.15** |
| 12 | Swing sleeve — **episodic** | `sig_episodic` | Episodic-pivot / gap-driven entry | `strategies/fable15/engine/sw.py` | **OOS split documented** | IS −1.9% · **OOS −11.0%** — negative in both windows. Listed because it was tested, not because it works |

> Entries 8–12 name the same five setup families as scanners 1–12 (breakout), 13–18
> (pullback), 19–29 (VCP) and 30–31 (Stage 2) in section 1, but they are
> **different code doing a different job**: `sw.py`'s `sig_*` functions emit vectorised panel
> signals for FABLE-15's portfolio backtester and carry their own `EXITS` policy, while the
> scanner modules emit dated per-stock candidate rows for daily screening. Cross-referenced,
> counted once each. See [`DELETIONS.md`](DELETIONS.md) §2.

## 2c. Columbia family — `strategies/columbia/`

Long-only Indian cash equity on the **point-in-time Nifty-500**, 2014→2026, net of a ~13bps
Groww delivery model, signals one-day-shifted. Numbers below are from
`strategies/columbia/docs/MASTER_TABLE.md`. **Read `strategies/columbia/docs/AUDIT.md` before quoting any Sharpe** —
it found no lookahead and no survivorship leak, but it does show that every vol-scaled Sharpe
is flattered by assuming a zero risk-free rate (Indian cash is ~6.5%).

`run_holdout.py` implements a genuine fiscal-year **selection-frozen** walk-forward across
**nine cutoffs**: pick configs on Sharpe through 31 March using no later data, then score them
on the year that follows. Combined with split-half stability tests and an adversarial audit,
this is the most rigorously evidenced work in the repo.

**The honest forward number for this whole family**, after the audit's selection haircut, is
**~20–23% CAGR at Sharpe ~1.0–1.1** for the equal-weight books. Every headline below is higher
than that. The gap is the haircut, and it is not optional.

| # | Plain-English name | Aliases | What it does | Canonical | Bias posture | Result |
|---|---|---|---|---|---|---|
| 13 | **Trend Following, 12-month** | TSMOM, Moskowitz | Long what rose over the past year, sized by inverse volatility | `strategies/columbia/code/strategies.py` | **full-period only — treat as in-sample** | Fully-invested monthly: 19.3% CAGR / 1.10 / −43.1%. Vol-scaled weekly: 5.3% / 1.18 (Sharpe rf-flattered) |
| 14 | **Trend Following, MACD-style** | MACD (Baz et al.), 3-speed normalised | Same idea via smoothed crossovers at three speeds | `strategies/columbia/code/strategies.py` | **full-period only — treat as in-sample** | Fully-invested weekly: 21.2% CAGR / 1.18 / −41.9% |
| 15 | **Intermediate blend** | `intermediate` w = 0 / 0.5 / 1 | Blends slow trend with fast reversal; w is one knob, not three strategies | `strategies/columbia/code/strategies.py` | **full-period only — treat as in-sample** | Vol-scaled weekly (w=0.5): 3.4% CAGR / 1.28 |
| 16 | **Long-only vol-scaled baseline** | `long_only` | Reference book: hold everything, inverse-vol sized | `strategies/columbia/code/strategies.py` | **full-period only — treat as in-sample** | Baseline for the rows above, not a recommendation |
| 17 | **Relative-Strength Rotation Top-50** | CSMOM 12-1, `csmom_rank` | Rank by 12-month return skipping the last month, hold the top 50 | `strategies/columbia/code/sleeves.py` | **walk-forward validated** (in the `run_holdout.py` pool) | Quarterly EW: **23.6% CAGR / 1.09 / −41.7%**. AUDIT verdict: survives at face value, ~0.75 Sharpe excess-of-cash. Correlates 0.92 with the NIFTY500 MOM50 index, which validates the engine |
| 18 | **Calm-Momentum Top-100** | `mom_lowvol`, momentum ∩ low-vol | Momentum names filtered to the low-volatility half | `strategies/columbia/code/sleeves.py` | **walk-forward validated** | Quarterly EW: **26.6% CAGR / 1.43 / −37.3%** — the best base sleeve. AUDIT: ~1.06 excess-of-cash, split-half stable |
| 19 | **Vol-scaled CSMOM** | `csmom_volscaled` | #17 with inverse-vol sizing instead of equal weight | `strategies/columbia/code/sleeves.py` | **full-period only — treat as in-sample** | Lower return, lower drawdown. Its Sharpe is rf-flattered — present as a damper, not a Sharpe leader |
| 20 | **52-week-high sleeve** | `fifty_two_week_high` | Rank by proximity to the 52-week high | `strategies/columbia/code/sleeves.py` | **full-period only — treat as in-sample** | Vol-scaled monthly: 9.2% / 1.26 headline → **~0.36 excess-of-cash, i.e. below the index.** Do not headline this one |
| 21 | **Trend-quality sleeve** | `trend_quality` | Rank by smoothness of the trend, not its size | `strategies/columbia/code/sleeves.py` | **full-period only — treat as in-sample** | Vol-scaled weekly: 2.6% / 1.14 |
| 22 | **Changepoint-lite sleeve** | `changepoint_lite` | Down-weights names whose trend just broke | `strategies/columbia/code/sleeves.py` | **full-period only — treat as in-sample** | The reproducible version of the `changepoint_lite_switch` saved ranking |
| 23 | **Calm-Momentum Top-20 / Fresh-Strength book** | controlled `fresh_top20`, momentum-live `baseline_score_top10` (same builder, book size 10) | Full refresh each period into the top N by the controlled score. High churn by design | `strategies/columbia/code/controlled_momentum.py::build_fresh` | Written spec for the top-10 variant: `strategies/momentum_live/strategies/fresh_strength_top10.md` | **walk-forward validated** — it was the top selection-frozen pick in four consecutive fiscal years | Monthly, top-20: **30.1% CAGR / 1.51 / −35.0%**. In the FY holdouts `controlled_fresh20_M_SMA20` was rank 1 on the selection window in FY2018-19 through FY2021-22 and beat the pool median in three of four |
| 24 | **Consensus Vote Book** | controlled `consensus`, momentum-live `consensus5_*` | Hold names agreed on by ≥2 of three momentum lenses (controlled score, CSMOM top-50, mom_lowvol) | `strategies/columbia/code/controlled_momentum.py::build_consensus` | Written spec: `strategies/momentum_live/strategies/consensus.md` (which explicitly calls it diagnostic, not production) | **full-period only — treat as in-sample** | Monthly: 29.5% CAGR / 1.44 / −35.0% |
| 25 | **Concentration boost overlay** | `boost` | Concentration ladder + sleeve ensembles + a 200-DMA regime filter on top of a base sleeve | `strategies/columbia/code/boost.py` | **full-period only — treat as in-sample** | Research tier. Best cell: mom_lowvol top-25 monthly, 36.5% CAGR / 1.35 — but that is best-of-ladder and the AUDIT haircut applies hardest here |
| 26 | **AI Momentum (LSTM)** | DMN, Deep Momentum Network | Neural net trained to size momentum bets directly for best Sharpe | `strategies/columbia/code/dmn.py` | **walk-forward validated** (`run_dmn.py walkforward`; signal starts exactly 2019-01-01, no pre-2019 leakage — verified in AUDIT) | Net @11bps, daily: **5.6% CAGR / 1.01** at ~1% volatility. ⚠️ The famous **gross Sharpe 1.83 is an rf=0 artefact** and is net-negative after costs — AUDIT says drop the "29% CAGR-equivalent" framing. Research tier, **no allocation** |
| 27 | **AI Momentum, cost-aware** | DMN v2 | The same net, retrained with turnover in the loss | `strategies/columbia/code/dmn_v2.py` | **walk-forward validated** | Quarterly: 0.5% CAGR / **0.52 Sharpe**. Honest and near-flat. Research tier |
| 28 | **AI Momentum (Transformer)** | TFT, Momentum Transformer | Attention-based variant of #26, plus a tuning harness (`tft_tune.py`) | `strategies/columbia/code/tft.py` | **full-period only — treat as in-sample** | Attention works and barely beats the simpler model; correlates ~0.8 with every plain momentum book, so blending dilutes rather than diversifies (85/15 blend Sharpe *falls* 1.33→1.32). Research tier, **no allocation** |
| 29 | **Cash long-short TSMOM reference** | TSMOM long-short | Two-sided TSMOM on the full cash universe | `strategies/columbia/code/run_variants.py` | **full-period only — treat as in-sample** | 3.3% CAGR / 0.91. Flagged **not deployable** — Indian cash equity has no practical short leg |

## 2d. Swing-methods replication — `strategies/swing_methods/`

Seven methods from a podcast transcript, independently replicated on own data with realistic
fills (signal at t close, fill at t+1 open, 0.2%/side). Full report:
`strategies/swing_methods/out/REPORT.md`. **Every number here is PIT 2014–26**, against an
equal-weight buy-and-hold benchmark of **19.0%**.

**All seven are now walk-forward validated** (`backtest/wf_swing_methods.py`, added
2026-08-01, [`results/reports/SWING_METHODS_BLIND_REPORT.md`](../../reports/SWING_METHODS_BLIND_REPORT.md)).
The blind column below is ten 12-month folds, 2017-01-02 → 2026-07-24, parameters
re-chosen from prior data each fold, Groww costs + 5 bps. The PIT column is the
original full-period study at default parameters, kept because it is what the
methods were first scored on.

| # | Plain-English name | Alias | Bias posture | **Blind CAGR** | PIT result (in-sample) |
|---|---|---|---|---:|---|
| 30 | Kaufman %-swing | Swing method 1, `strat_kaufman.py` | **walk-forward validated** | **4.10%** / 0.30 / −61.8% | **−0.0%** (biased universe: +20.2%) |
| 31 | Gann 3-day swing | Swing method 2, `strat_gann.py` | **walk-forward validated** | **4.51%** / 0.32 / −43.5% | **+4.9%** (biased: +13.0%) |
| 32 | Taylor pullback | Swing method 3, `strat_taylor.py` | **walk-forward validated** | **8.55%** / 0.52 / −46.9% | **−0.5%** (biased: +3.5%). The external table claiming 77.4% for this method does not reproduce — it trades ~4-day holds at enormous turnover, and a 0.4% round trip erases it. Blind, it is the one method with a genuinely positive **per-trade** edge: 495 trades/yr, 62.9% win rate, +0.23% net per trade |
| 33 | Flag / pennant proxy | Swing method 4, `strat_flag.py` | **walk-forward validated** | **0.42%** / 0.10 / −43.3% | **+1.0%** (biased: +10.8%) |
| 34 | 20-day Donchian breakout | Swing method 5, `strat_breakout.py` | **walk-forward validated** | **15.05%** / 0.74 / −54.6% | **+15.0%** (biased: **+42.5%** — this gap is the survivorship bias, measured) |
| 35 | Multi-timeframe trend | Swing method 6, `strat_mtf.py` | **walk-forward validated**, twice — `wf_mtf_trend` (portfolio driver) and `wf_swingm_mtf` (event replay) | **13.84%** / 0.69 / −56.5% (11.78% on the event driver) | **+16.5%** (biased: +33.0%) |
| 36 | MTF + relative strength + sector | Swing method 7, `strat_mtfrs.py` | **walk-forward validated** | **6.22%** / 0.41 / −43.9% | Default parameters **+8.9%**. The tuned best cell (fresh-align entry, SMA100 exit, top sectors) was flagged as **4 survivors out of 648 cells**, close to what luck alone produces. Blind confirms the flag: pinned over the blind window that cell returns **24.35% / 1.17**, and blind selection found **6.22%** — an 18-point honesty gap, the largest in the repo |

**The headline finding of this study, which applies to everything above it:** on truthful
point-in-time data, all seven methods at default parameters **lose to equal-weight
buy-and-hold**. India 2014–26 paid you to hold, not to swing.

**And the walk-forward did not rescue any of them.** Blind, six of seven lose to
NIFTY500 buy-and-hold (13.21%); the seventh, Donchian breakout, clears it by under
two points while carrying 16 points more drawdown. Re-choosing parameters ten times
from prior data changed the ranking slightly and the verdict not at all. The
choice of cost model turned out to be irrelevant: Groww + 5 bps and the study's
own flat 0.2%/side never differ by more than 0.32 points of CAGR.

## 2e. Specification only

Rules written down in `strategies/momentum_live/strategies/`. Four of the five were
blind-walked-forward on 2026-07-29 by `backtest/studies/wf_mlive_variants.py` — see
[`results/reports/MLIVE_VARIANTS_REPORT.md`](../../reports/MLIVE_VARIANTS_REPORT.md). The upstream
project's own backtest artefacts remain gitignored and absent here, so every number below
is this repo's, computed on the PIT Nifty-500 panel under the leaderboard protocol.

| # | Name | What it does | Bias posture | Blind result, 2017-01→2026-07 |
|---|---|---|---|---|
| — | Fresh Anti-Chase Top 10 (`anti_chase_fresh`) | Top-10 refresh that refuses names already extended | **walk-forward tested — rejected** | **15.1% CAGR / 0.84 / −55.2%** at book 10 (16.7% / 0.97 / −53.3% with book free). Worst row in the family; −5.6 pp/fold vs the plain rule. The screens were chosen every fold and cost money every time |
| — | Core-Satellite Anti-Chase (`core6_score_sat4_anti`) | 6 core holdings + 4 anti-chase satellites | **walk-forward tested — no edge** | **18.8% CAGR / 0.99 / −46.9%**, −0.5 pp/fold (t = −0.19). The spec's own 6/4/rotate-2 config was chosen in **zero** folds; the search shrank the satellite sleeve toward nothing |
| — | Breadth-Adaptive Rotation (`adaptive_breadth`) | Switch to a fresh actual-like book when breadth thins | **walk-forward tested — rejected 10/10** | **19.6% CAGR / 0.99 / −39.0%** — bit-identical to never switching, because train Sharpe picked the off switch in all ten folds. Not vacuous: the switch would have fired on 66 of 115 blind rebalances |
| — | Winner Trail (`winner_trail_10_cap2`, `winner_trail_40_cap1`) | Let winners run under a trailing cap | **walk-forward tested — overfit confirmed** | **17.9% CAGR / 0.92 / −34.8%**, −2.6 pp/fold. Chosen in 10/10 folds by train Sharpe and lost anyway; 27.9% hindsight vs 17.9% blind is the largest honesty gap in the study. Does buy the smallest drawdown here |
| — | Weighting Overlays | Alternative weighting schemes over any of the above (rank tilt, score tilt, inverse vol, score × inverse vol) | **walk-forward tested — rejected** | **19.2% CAGR / 1.04 / −41.3%** (`wf_weighting_overlays`), against equal weight's **20.4% / 1.08 / −40.0%**. Blind selection chose an overlay in **10/10** folds and finished below *every* pinned scheme — inv_vol 19.3%, score_inv_vol 19.4%, rank_tilt 19.9%, score_tilt 20.3%, none of them beating plain equal weight. The equal-weight control reproduces `wf_mlive_plain_control_b15` exactly, so the comparison is like-for-like |

The reference point for all four is momentum_live's own Conviction 7/3 run with **no search
at all**: **19.6% CAGR / 0.99 / −39.0%** at book 10 and **20.4% / 1.08 / −40.0%** at book 15
(`backtest/outputs/wf_mlive_plain_control*/`). Every embellishment has a negative mean fold
difference against it and none clears |t| = 2 — so the strict reading is "all four are noise",
and the practical reading is that **none should be promoted**.

These five are still counted as **one** line in the section total (`momentum_live` spec
family) — see the note under Counts.

| # | Name | Status |
|---|---|---|
| 37 | **Shaktimaan weekly stage+tag system** | **Archived — source lost.** Only `.pyc` bytecode and a generated disassembly ever survived, and those were **deleted 2026-08-02** with the rest of `archive/` — they exist in git history alone (`results/record/provenance/DELETIONS.md` §Pass 4). Its research conclusions exist only in notes. Not runnable; this catalogue row is now all that is left of it in the working tree |

---

# 3. EXIT RULES & OVERLAYS

Two things that are not entries and not portfolios: rules for leaving a position, and rules
for deciding whether to be invested at all.

## 3a. Exit rules

**18 policies in one file.** `RULES` in `backtest_exit_rule_matrix.py` has 18 entries and all
18 are catalogued below. Three of them (`prev_week_low_stop`, `hybrid_10w_then_20w`,
`hybrid_close_10w_to_20w`) were merged in from a separate weekly runner during the 2026-07-27
consolidation, and **were ported with daily-precision stops rather than weekly-bar stops** — so
their returns shift slightly from the previously published weekly-bar figures quoted below.
Treat those three rows as approximate until the matrix is re-run.

**Posture for the whole comparison study: full-period only — treat as in-sample.** There is no
train/test split anywhere in it, and it runs on the current watchlist parquet, which is
survivorship-biased. What makes it worth reading anyway is that it holds the entry rule
constant — one entry, 1,058 symbols, same trades, only the exit varies — so the *ranking* of
rules against each other is far more trustworthy than any absolute return in the table.
Harness: `scanners/engine/backtest_exit_rule_matrix.py`. Results:
`results/prior_research/exit_rules/`.

| # | Rule | Aliases | Trades | Win rate | Avg return |
|---|---|---|---:|---:|---:|
| 1 | Weekly 20EMA crosses below 40EMA | `w_20ema_cross_40ema` | 3,989 | 28.0% | **+44.2%** |
| 2 | Daily 50EMA crosses below 200EMA | `d_50ema_cross_200ema` | 4,170 | 29.1% | +39.5% |
| 3 | Daily 20EMA crosses below 200EMA | `d_20ema_cross_200ema` | 4,420 | 30.9% | +35.8% |
| 4 | Weekly 10EMA crosses below 20EMA | `w_10ema_cross_20ema` | 4,727 | 31.8% | +34.2% |
| 5 | Weekly close below 40EMA | `w_close_below_40ema` = `ema40w_close` (verified the same policy in code) | 4,752 | 31.8% | +34.0% |
| 6 | Stage-2 structural failure | `w_stage2_structural_off` | 4,752 | 31.8% | +34.0% |
| 7 | Daily close below 200EMA | `d_close_below_200ema` | 4,876 | 31.7% | +32.6% |
| 8 | Weekly close below 30EMA | `w_close_below_30ema` | 5,146 | 32.9% | +29.2% |
| 9 | Weekly close below 20EMA | `w_close_below_20ema` = `ema20w_close` | 5,688 | 33.8% | +25.6% |
| 10 | Daily 20EMA crosses below 50EMA | `d_20ema_cross_50ema` | 5,858 | 34.4% | +24.6% |
| 11 | Weekly close below 10EMA | `w_close_below_10ema` = `ema10w_close` | 6,682 | 35.6% | +18.4% |
| 12 | Stage-2 strict off | `w_stage2_strict_off` — genuinely different from #6, and much faster | 6,763 | 35.0% | +18.1% |
| 13 | Daily close below 50EMA | `d_close_below_50ema` | 6,976 | 35.4% | +15.8% |
| 14 | Daily close below 30EMA | `d_close_below_30ema` | 7,849 | 36.4% | +9.2% |
| 15 | Daily close below 20EMA | `d_close_below_20ema` | 8,630 | 36.3% | +7.7% |
| 16 | Hybrid: 10-week trail, then 20-week after a profit threshold | `hybrid_10w_then_20w` | 8,360 | 29.9% | +5.4% |
| 17 | Hybrid: 10-week breach early, 20-week once established | `hybrid_close_10w_to_20w` | 5,984 | 33.9% | +23.9% |
| 18 | Trail the prior week's low | `prev_week_low_stop` | 9,745 | 32.2% | **+0.9%** |

Three readings the table makes hard to get wrong:

- **Slower is richer, and it is not close.** +7.7% to +44.2% per trade, a 5.7× spread produced
  entirely by how long you are willing to sit. Win rate moves the other way (36.3% → 28.0%):
  slow exits win less often and win far bigger.
- **Every rule gives back most of the peak.** Median captured MFE is negative for all of them —
  the median trade surrenders 44% to 70% of its best unrealised gain before the exit fires. If
  your objective is "don't give back gains", you are optimising the wrong number.
- **The two Stage-2 exits are not variants of each other.** `w_stage2_structural_off` (#6) is
  a different test in code from `w_close_below_40ema` (#5) — it fires on loss of Stage-2
  *structure*, not on a moving-average close — yet the two agree in every column across all
  4,752 trades. That is an empirical coincidence in this dataset, not an alias, so both are
  listed. `w_stage2_strict_off` (#12) is genuinely different and much faster.
- **The tightest, most intuitive trail is worth nothing.** `prev_week_low_stop` produces
  essentially zero average return over 9,745 trades, because its 2.8-week average hold is far
  too fast for a system whose winners take months. Both hybrids also underperform the plain
  slow EMA close they were built to improve on.

Also do not quote `avg_return_per_30d_pct` from that CSV — it is negative for all fifteen rules
as an artefact of how it is computed, not as a finding.

| # | Entry | What it is | Bias posture |
|---|---|---|---|
| 19 | **40-week breach event study** (`ema40w_breach_event_study`) | Not a policy — measures what *happens* after a breach at 4/8/12/26-week horizons. Finds the weekly 10/20 EMA cross is a strong early warning (64.6% reach the 40-week exit within 4 weeks, 95.0% within a year), and that the daily 20EMA close fires 55,750 times with only 28.2% follow-through — the quantitative reason it is a bad standalone exit (`scanners/engine/evaluate_ema40_exits.py`) | **full-period only** |
| 20 | **FABLE-15 EXITS family** | ATR hard stop, chandelier trail from the highest close, and a panic mode that tightens every trail to 1.5×ATR when breadth falls below 0.30. Used by all five swing sleeves and SWING-X (`strategies/fable15/engine/sw.py`) | **OOS split documented** — carried by entries 8–12 above |
| 21 | **Realised-exit forensics** | Reconstructs what rule an external advisory service was actually using, from its realised ledger (`scanners/engine/analyze_chartist_exit_context.py`) | **full-period only** |
| 22–29 | **Sell-trigger overlays (8)** | `failed_breakout`, `exhaustion_gap_island_top`, `key_reversal_heaviest_volume`, `largest_weekly_decline`, `trendline_21day_break`, `overextension_from_50day`, `dead_cat_bounce_non_recovery`, `earnings_gap_down_30min_rule_proxy`. All branches inside one `sell_trigger_overlays()` function — distinct behaviours, but you cannot import them individually | **full-period only**; no track record has ever been published for these eight |

**Spec only, never backtested (7):** `earnings_gap_down_30min_exact`,
`breakout_20dma_violation`, `no_follow_through_warning`, `three_lower_lows_on_volume`,
`full_retracement_warning`, `squat_failure`, `breakout_follow_through_quality`.

> **The operating rule for this whole section:** use **one** exit policy matched to your
> holding period. Do not vote nineteen exits simultaneously. A fast swing position should not
> inherit the 40-week exit built for a long Stage-2 campaign.

## 3b. Regime overlays and hedges

Nothing here picks a stock. Each one gates, scales, rotates or hedges a book produced elsewhere.

| # | Plain-English name | Aliases | What it does | Canonical | Bias posture | Result |
|---|---|---|---|---|---|---|
| 30–35 | **Market-state metrics (6)** | `up_down_volume_ratio`, `follow_through_day`, `distribution_day_counter`, `market_health_composite`, `pct_above_200_day`, `leader_sneezes_group_rollover` | Branches inside one `build_market_state()` function that score overall market health | `scanners/engine/batch2_overlay_scanners.py` | **full-period only — treat as in-sample** | No published track record |
| 36 | **Moving-average regime ladder** | `dma_ladder`, index SMA20 / SMA200 filter | Go to cash when the index loses a chosen moving average | `strategies/columbia/code/dma_ladder.py` | **full-period only — treat as in-sample** | ⚠️ **The most overfit thing in the repo.** AUDIT: the SMA20 variant is best-of-ten-averages fitted to two crashes; its ~1.9–2.1 Sharpe should not be headlined. The SMA200 variant is the defensible one |
| 37 | **Sector-strength overlay** | `sector_overlay`, sector-top5 | Restrict the book to the strongest N sectors | `strategies/columbia/code/sector_overlay.py` | **full-period only — treat as in-sample** | A return amplifier, not a risk reducer: mom_lowvol Q + sector-top5 = 32.1% CAGR / 1.47 but −39.0% drawdown, deeper than the sleeve alone |
| 38 | **RRG sector rotation gate** | `sector_rrg_rotation_gate` | JdK-style RS-Ratio / RS-Momentum quadrants; Leading +1.0 … Lagging −1.0, scaled to a ±0.10 score bonus | Code: `strategies/fable15/engine/02_sectors.py` + `bt.py::rrg_table()`. Data exports: `strategies/fable15/engine/sectors_final.parquet` + `strategies/fable15/results/rrg_ratio.parquet` (the byte-identical `strategies/sector_rotation/` copies were deleted 2026-08-02) | **OOS split documented** — it is a scoring term inside FABLE-15, so it carries entry #5's split | Embedded in #5; never isolated |
| 39 | **Columbia final stack** | `final_stack` | Composes a base sleeve + regime filter + sector overlay into one book | `strategies/columbia/code/final_stack.py` | **walk-forward validated** (its configs are in the `run_holdout.py` pool) | Best cell: controlled + SMA20 monthly, 29.1% CAGR / 2.12 / −13.5%. That Sharpe inherits #35's overfitting warning — the honest read is the FY holdout, where the frozen top-3 picks beat the pool median in three of four years and **missed in FY2021-22** |
| 40 | **Strategy rotation grid** | `run_rotation` | Rotate between strategies based on their own trailing performance | `strategies/columbia/code/run_rotation.py` | **full-period only — treat as in-sample** | **Tested and rejected.** Kept so nobody re-runs the experiment |
| 41 | **EQ-STACK dual hedge** | short-Nifty + gold + gilt | The hedge layer of entry #6, isolated | `strategies/fable15/engine/10_stack.py`, `11_stack_scan.py` | **OOS split documented** | Saved 2025 (−4% vs −12% unhedged) at the cost of full-period return. Gold-dependent |
| 42 | **Buffered-cash forensics** | `ssr_buffered_cash_forensics` | Reverse-engineers how much cash an external service was actually holding | `scanners/engine/ssr_buffered_cash_forensics.py` | **full-period only** | Research |
| 43 | **Index-timing validator** | — | Checks whether an index-timing claim survives honest timestamps | `scanners/engine/validate_ssr_index_timing.py` | **full-period only** | Research tool |
| 44 | **Portfolio blender** | `combine.py`, `sweep_overlay.py` | Blends any set of runs with gold / silver / gilt sleeves at chosen weights and rebalance frequency | `backtest/combine/` | Inherits the posture of whatever you feed it — **a blend of two in-sample curves is still in-sample** | See `GUIDE.md` for the invocation |
| 45 | **Walk-forward harness** | — | Tunes on a training window, locks the winner, trades the next window out-of-sample, rolls forward, stitches the honest curve | `backtest/walkforward.py` | The tool that *produces* the strongest label. Currently wired only to the plain momentum-rank family (`momentum_rank_fn`) — extending it to entries 2–4 is the highest-value open work in this repo | Smoke run only: 3 folds, 2023-01→2024-06, 35.7% CAGR / 1.31 Sharpe. Eighteen months is a demonstration, not a validation |

**Spec only, never backtested (1):** `market_regime_buy_pressure_gate`. The momentum-live
`weighting_overlays` family is also an overlay but is counted once, in §2e, with the rest of
that spec family.

**Embedded regime logic, catalogued with its parent rather than here:** FABLE-15's crash-only
filter (`strategies/fable15/engine/bt.py`, entry #5) and SWING-X's breadth gate
(`09_swingx.py`, entry #7).

## 3c. Execution plumbing

Between the signal and the fill, and after it. None of this picks a stock or decides an exit,
but a signal with no execution layer is not a strategy, so it is catalogued rather than
ignored. **Bias posture for this whole subsection: full-period only — treat as in-sample**,
and most of it has no track record at all because it produces no returns to measure.

| # | Plain-English name | What it does | Canonical |
|---|---|---|---|
| 46 | **Order generation** | Turns a target book into an executable order list | `strategies/columbia/code/generate_orders.py` |
| 47 | **Rebalance-frequency transforms** | Resamples any signal to D/W/M/Q and applies long-only transforms | `strategies/columbia/code/rebalance.py` |
| 48 | **Indian delivery cost model** | ~13bps/side Groww delivery plus fixed charges, and a crude short-term capital-gains overlay. Charges turnover created by a regime switch or an index reconstitution, same as any other turnover. **No market impact is modelled** | `strategies/columbia/code/costs.py` |
| 49 | **Intraday confirmation of a daily candidate** (`may_15_20_intraday_confirmation`) | Confirms a daily signal on 5-minute bars before committing | `scanners/engine/backtest_may_1520_strategy.py` — **cannot run here**: needs 5-minute bars and a live feed, neither of which this repo has |
| 50 | **Realised-entry context forensics** | Reconstructs the technical context present at each entry in an external advisory service's ledger, to infer the rule it was really using | `scanners/engine/analyze_chartist_entry_context.py` |
| 51 | **Realised-return reconstruction** | Rebuilds what that ledger actually earned from broker data | `scanners/engine/reconstruct_chartist_dhan_returns.py` |
| 52 | **Chronological ledger replay** | Replays the same ledger in strict date order, so the result cannot benefit from hindsight ordering | `scanners/engine/simulate_chronological_dhan_ledger.py` |
| 53 | **Star-allocation portfolio sim** | Sizes positions by an external service's conviction stars and simulates the book | `scanners/engine/simulate_star_allocation_portfolio.py` |
| 54 | **Screenshot recommendation paths** | Traces what happened after each recommendation captured from screenshots | `scanners/engine/analyze_screenshot_recommendation_paths.py` |
| 55 | **Three-engine daily portfolio simulations** | Saved artefacts (5-year, 2026 OOS, speed checks). Worth reading precisely because the answer is bad: **−14.2% over five years, with 97% of candidate plans rejected for want of a slot** — the clearest evidence in the repo that signal generation is not the binding constraint | `results/prior_research/portfolio_sims/` |

**Spec only, never backtested (5):** `risk_first_position_sizer`, `open_position_health_agent`,
`two_for_one_reallocation_agent`, `journal_feedback_agent` (four agent specifications) and
`intraday_conviction_ranker`.

---

## How this catalog was de-duplicated

The rules applied, so that the counts mean something:

1. **One strategy, one entry, however many files implement it.** Keep-Winners Rotation 7/3
   exists as research code in Columbia, as a written spec in momentum-live, and as the runnable
   engine port. That is one entry with three pointers.
2. **Configuration settings are not separate items.** The three post-earnings absorption
   thresholds, the three daily-flag strictness levels, and the `intermediate` w-values are
   knobs, named inside their parent's row.
3. **Identical results mean identical rules.** `w_close_below_40ema`, `ema40w_close` and
   `w_stage2_structural_off` agree in every column across 4,752 trades, so they are one exit,
   not three. `w_stage2_strict_off` genuinely differs and is listed separately.
4. **Saved rankings are not implementations.** Eleven Zohren-style saved ranking files with no
   runner used to be counted as items; they are dropped in favour of the Columbia code that
   reproduces them (entries 13–16, 22).
5. **The same rule in two codebases is two entries only when the evidence differs, and the row
   must say so.** The seven swing methods exist PIT-honest in `strategies/swing_methods/`
   (entries 30–36) and as a current-universe diagnostic panel in
   `scanners/engine/backtest_swing_transcript_methods.py`. Only the first is catalogued as a
   strategy; the second is named in the SCANNERS note as a diagnostic, because conflating them
   is precisely how a research panel becomes a quoted track record.
6. **Branches inside an aggregate function are listed but flagged.** The six market-state
   metrics and eight sell-trigger overlays are distinct behaviours you cannot import
   individually.
7. **Indicators sit under the style they serve**, not in a separate layer, so that "what do I
   own that trades stage analysis" returns the stage classifier too.

## Verifying this document

```bash
python3 results/record/provenance/tools/verify_taxonomy.py
```

Checks that every repo-relative path cited in backticks here or in
`results/record/provenance/BY_MOMENTUM_STYLE.md` actually exists, that the section counts above match the number
of entry rows underneath them, and that nothing still points at the deleted futures code.

The symlink check it used to run first was retired on 2026-08-01, when the 14 style
sub-directories and their 166 symlinks were collapsed into that single README. The cited-path
check now carries the whole load: with no links to the real files, a backticked path is the
only thing tying a catalog row to the code.
