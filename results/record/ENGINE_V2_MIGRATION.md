# Engine v2 migration record

_Status updated against code and tests in the working tree on 2026-08-12._

This file is the bridge between the 36-item audit and publishable evidence. It
does **not** rewrite the hundreds of historical result directories. Those remain
legacy-v1 evidence so earlier reports can be reproduced. A corrected publication
must use a separately named `*_v2` directory, declare artifact contract version 2
and its run type, and carry a hashed `artifact_manifest.json` written only after
the directory validates.

Status words are deliberately strict:

- **verified** — implementation and a focused regression test are present and
  passed in this workspace;
- **partial** — a material implementation/test exists, but the complete outcome
  or corrected result publication is not yet verified;
- **pending** — the audit requirement has not been demonstrated by code and a
  passing test here.

The historical 2017-2026 walk-forward window is now labelled
**research-selected walk-forward OOS**. It has been inspected repeatedly and is
not an untouched holdout. The attempted 2026-07-27 boundary was not registered
before its first session and is permanently invalid as an untouched holdout. A
new future boundary must be registered only after the final research specification
is frozen and before the first reserved session occurs.

## Canonical 36-item map

| # | Audit requirement | Status | Landed evidence or remaining work |
|---:|---|---|---|
| 1 | Canonical 1994-2026 adjusted price source | **verified** | All active equity loaders and direct strategy drivers default to `data/db/all_market_adjusted.parquet`; official `nifty500` and causal liquidity-band universes differ only in their dated eligibility gates. ML-mix breadth is also entity-aware and canonical by default, with a source/schema/membership/window-attested cache that cannot reuse the old PIT-derived file. The combiner accepts only strict-v2 manifested runs or canonical `index:NAME` assets by default; bare CSV/implicit-v1 sources require `--allow-legacy-components` and are labelled `explicit-legacy-override`. Coverage resolves 1,066 real official aliases and reports exactly nine non-tradable `DUMMY*` placeholders. Corrected results still require the publication gate below. |
| 2 | Stable entity/ISIN lineage and portfolio identity | **verified** | `data_sources.py` stitches ticker history and `engine.py` now owns portfolio holdings/open lots by `entity_id`, coalesces alias prices, maps the live book back to the date-active ticker for strategy callbacks, and treats a rename as a label change rather than a sell/buy. `test_portfolio_identity_survives_ticker_rename_without_second_lot_or_turnover`, `test_portfolio_duplicate_alias_targets_collapse_to_one_entity_lot`, the real GATI→ACLGATI regression, and the EVENT alias-cap regression cover synthetic, real-data and simultaneous-signal cases. Corrected catalog publication remains part of the wider v2 rerun gate; aliases can no longer coexist as separate engine positions. |
| 3 | Explicit causal universe and band validity | **verified** | Universe artifacts retain per-month `band_full` and add explicit `band_usable = band_full & date >= stable_valid_from`; the canonical loader asserts this equivalence and filters on `band_usable`. Active stable starts are top500 1995-05-31, top750 2004-07-30 and top1000 2007-01-31. Top1500 was retired from active APIs/builders and retained only as an unsupported historical archive. Corrected results still require the publication gate below. |
| 4 | 63-session median turnover | **verified** | `data_api.UniverseSpec` uses rolling median and the canonical all-market source exposes a 63-session rank; `test_turnover_floor_is_trailing_median_not_mean` pins it. |
| 5 | Delist/stale-price policy | **verified** | Portfolio execution bounds stale holdings with `max_stale_sessions` and records an explicit recovery/write-off instead of a stale-price sale; engine and Bollinger regressions cover vanished/dead names. |
| 6 | Canonical CA-adjusted layer, no double patch | **verified** | Accepted corporate-action repairs are built into the sole default adjusted tape used by every active backtest path. `wf_capatch.py` is a forced-legacy reproduction harness and cannot patch the canonical loader. Downstream combine provenance validates v2 source manifests/hashes and fails closed on tampering; legacy curves cannot enter silently. Loader/double-patch/provenance regressions cover both paths; corrected results still require the publication gate below. |
| 7 | Continuous walk-forward holdings/state across folds | **verified** | Portfolio families (RAM, all-market, momentum, rotate3, Hitpicks, Keep-Winners, custom swing methods, FastRev, LEAP CAGR-first and Regime Stack) run one uninterrupted OOS schedule. EVENT/FABLE and Event Allocation generate signals causally and call the engine once with date-effective `EventConfigPeriod` values; live cash/positions cross boundaries while each order retains its entry-fold target, max-hold and sizing rules. Event Allocation's fixed-cell surface is also continuous. Fold-boundary and one-engine-call regressions cover all migrated paths. Corrected results still require the publication gate below. |
| 8 | Disjoint stitch keeps the first session | **verified** | `test_stitch_keeps_first_session_of_disjoint_fold` covers the former dropped-session boundary. |
| 9 | EVENT chronological capital ordering | **verified** | `test_close_exit_does_not_fund_an_entry_earlier_that_session` pins ordering and the full 237-test backtest suite passes. |
| 10 | No symbol-local premature `period_end` | **verified** | `test_symbol_tail_is_not_liquidated_before_the_global_period_end` covers the regression and the full suite passes. |
| 11 | Gap-through-target open priority | **verified** | `test_open_gap_through_target_precedes_intraday_stop_ambiguity` covers open priority and the full suite passes. |
| 12 | Entry validity in global sessions | **verified** | `test_entry_validity_counts_global_sessions_not_symbol_rows` covers the rule and the full suite passes. |
| 13 | Strict external-signal validation | **verified** | `test_external_signal_levels_must_be_finite_and_positive` covers non-finite/non-positive levels and the full suite passes. |
| 14 | Fee affordability and no negative NAV | **verified** | Entry planning reserves fees, rejects unaffordable orders and prevents negative NAV; focused engine tests and the full suite pass. |
| 15 | Whole-share execution | **verified** | Whole shares are the default, with fractional execution an explicit compatibility opt-in; `test_portfolio_whole_share_default_and_fractional_opt_in` pins quantity and residual exposure. |
| 16 | Complete partial-rebalance costs, slippage and trade records | **verified** | The portfolio ledger aggregates friction across partial sells/buys and exposes it on the episode record; `test_portfolio_episode_includes_partial_rebalance_friction` and cost hand-checks pass. |
| 17 | Rupee-P&L profit factor | **verified** | `metrics_contract.py` implements money-weighted profit factor; `test_metrics_contract.py` covers notional reconstruction and explicit rupee P&L. The shared metrics/combine/contract suite and full engine file pass. |
| 18 | Blend initial-purchase cost and consistent cost contract | **verified** | `combine.py` uses the shared summary/cost contract; its tests cover opening cost, bounded forward fill and cost normalisation, and completed v2 combine outputs publish a final hashed manifest. The current shared combine/metrics/artifact suite passes. |
| 19 | Bollinger `stop_pct` signal-cache axis | **verified** | Strategy declares `stop_pct` in `signal_axes`; `test_dropin_signal_cache_keys_every_signal_payload_axis` pins distinct cached payloads. |
| 20 | Keep-Winners deterministic state lifecycle | **verified** | Explicit run-owned state replaces process-global identity state; three regressions in `test_strategy_dropin_state.py` cover ownership, parameter switches and missing live weights. |
| 21 | Custom start retains warm-up | **verified** | Pipeline data loading uses the earlier of canonical `warmup_start` and a custom scoring start; `test_narrowed_all_market_start_still_loads_canonical_warmup` passes in the pipeline suite. |
| 22 | Causal date-local glitch filtering; no future-aware exclusions | **verified** | Whole-window exclusion remains fail-closed. Explicit `--causal-glitch-filter` gates each symbol only on/after its first observed jump; prefix-invariance, earlier-fold eligibility, loader-mode and fail-closed regressions pin the boundary. Canonical work still repairs the source instead. |
| 23 | Relabel fixed-40 gold as hindsight/fixed | **verified** | `results/TOP_STRATEGIES_MATRIX.md`, `MASTER_TABLE_ALL_STRATEGIES.md`, `results/README.md`, strategy docs and report banners separate the fixed-40 comparator from nested blind evidence. |
| 24 | Nested WF jointly selects equity parameters and gold | **verified** | `studies/wf_champion_nested.py` offers the full `top_n x vol_split x gold_w` grid to every expanding train fold, precomputes each causal candidate once and executes the selected schedule continuously. Deterministic ordered fork workers are bitwise-equal to serial evaluation on synthetic and real canonical data; the repository gate passes. The strict-v2 artifact `canonical_g16_champion_nested_parallel_top500_wf_2012_2026` validates independently on generation `20260812T115652.406683Z-cc4c723088b1`: 2012-01-02–2026-07-24 CAGR 20.4612%, Sharpe 1.15, MaxDD -42.9537%. Fourteen of 15 folds selected 0% gold; only the partial 2026 fold selected 20%, so a fixed 40% gold blend is not supported as blind nested evidence. |
| 25 | Eliminate false-green tests | **verified** | Era/build checks now assert under pytest; `tests/test_run_tests.py` covers harness behaviour. The stale era return remains only as a labelled legacy fixture. |
| 26 | Include all suites and manifests | **verified** | `run_tests.py` inventories 19 suites, including harness meta-tests, refresh safety and `rerun_manifest`; filtered listing and dependency preflight are tested. |
| 27 | Pin Python and dependencies | **verified** | `.python-version` pins Python 3.12.9 and `requirements.txt` pins exact dependency versions, including pytest. |
| 28 | Tests never mutate tracked artifacts | **verified** | Visualiser tests use temporary outputs; the focused suite leaves the tracked demo artifacts unchanged. |
| 29 | Current metric discovery and collector paths | **verified** | `collect_all_metrics.py` scans canonical outputs plus relocated ML studies and all nine OMD summaries. Its tests pin paths and MaxDD normalisation. Current inventory: 512 metric runs, 10 aggregates, 10 benchmarks, zero collection errors. |
| 30 | Atomic output publication and cleanup | **verified** | Pipeline, direct engine CLI, combine, all five registered dedicated strategy dispatchers and the nested champion study stage complete sibling directories under per-run locks, validate/manifest before commit, fsync the parent, reject concurrent writers, recover one interrupted backup window and remove stale stages/files. Report finalisation is locked and refreshes the recursive manifest last. Other standalone WF/study direct invocations remain explicitly legacy-v1 in `backtest/outputs/WRITER_AUDIT.md`; an after-the-fact manifest cannot promote them. Interruption, recovery, dispatcher-policy and concurrency regressions pass. |
| 31 | Content-addressed caches include code/data/source | **verified** | Webapp cache schema v4 requires a non-empty aggregate SHA and fingerprints the explicit supported universe plus effective strategy/loader/combiner/report code; entity lineage; canonical band validity; selected price/universe/PIT patch inputs; Hitpicks sector/regime inputs; blend calendar, overlays and benchmarks; selected NAVs; and the four report-visible source-run artifacts. Archived wider-band files are not runtime dependencies. Loader-visible CSVs are enumerated explicitly so refresh temp/log files and webapp outputs are excluded. Regressions mutate every dependency class, including same-size bytes with restored mtime. The only production `cache_key` caller supplies the resolved fingerprint; empty attestations fail closed. |
| 32 | Data-refresh locks, atomic publication and no truncating rebuild | **verified** | Active canonical refreshers hold their transaction lock and publish through same-filesystem stages. Every canonical parquet stage is reopened before replacement and checked for footer/schema/exact row count plus full serialized date-vector parity; the session repair additionally validates date/symbol keys. Compatibility DB, PIT-CA and index-manifest gaps are now covered. Crash, lock-contention, truncation and deliberate epoch-date corruption regressions preserve the prior generation. The repaired 2026-08-09 PIT/adjusted generation passed round-3, hash, coverage and exact-key-parity validation and its publication hold is cleared. |
| 33 | Transient NSE failures are not permanent holidays | **verified** | `test_transient_bhavcopy_failure_is_not_persisted_as_holiday` and the confirmed-404 companion pin the distinction. |
| 34 | Dhan overlap/corporate-action safety | **verified** | `test_dhan_overlap_detects_adjustment_scale_change` rejects unsafe overlap scale changes. |
| 35 | Versioned honest artifact contract by run type | **verified** | `artifact_contract.py` defines separate `engine`, `walkforward`, `combine` and `study_aggregate` schemas, legacy compatibility warnings, signed MaxDD and atomic hashed manifests. Its staging-only finaliser cannot promote an already-published legacy directory; dedicated wrappers and the nested study use it before atomic commit. Focused contract/publication tests pass. |
| 36 | Research-selected OOS label and locked prospective holdout | **requires a new future boundary** | The implementation is verified and hardened: `research_protocol.py` labels historical work honestly, `holdout_registry.py` binds champion/config/code/data **and the exact protocol** before release, and `./momentum holdout-status` reports dates/counts without loading returns. The first attempted 2026-07-27 boundary was not preregistered before that session, so it is permanently `expired_unregistered`, not an untouched holdout. After the final research specification is selected, preregister it and reserve the first canonical session strictly after that lock; no empirical holdout result exists yet. |

## Publication gate

A result may be called **engine-v2** only when all of the following are true:

1. its upstream requirements above are verified for that run path;
2. it is written to a new `*_v2` directory, never over an old result;
3. `summary.json` and `config.json` declare `artifact_contract_version: 2`,
   the same explicit `run_type`, and the research-window label;
4. the run-type-specific required artifacts validate, including signed
   `max_drawdown_pct <= 0` and the shared summary metric keys;
5. a final `artifact_manifest.json` hashes every published artifact; and
6. the relevant focused suites and the repository runner pass.

Until then, a passing unit regression means the defect is locally guarded; it
does not retroactively correct any historical CAGR, Sharpe or drawdown figure.
