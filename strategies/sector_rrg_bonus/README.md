# sector_rrg_bonus

> **Driver:** `backtest/pipeline/run.py` on `strategy.py`; base score from `backtest/wf_ram15.py` · **Runs:** [`dropin_sector_rrg_nifty500/`](../../backtest/outputs/dropin_sector_rrg_nifty500) · **Report:** [`WALKFORWARD_LEADERBOARD.md`](../../results/record/WALKFORWARD_LEADERBOARD.md)
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

> ### ⚠ No causal full-window walk-forward run of record.
>
> The sector leg of FABLE-15 was isolated in a bounded official-only run through 2022-04-29.
> `backtest/wf_ram15.py` is the FABLE-15 port and its docstring says in as many words *"No
> sector RRG bonus"* — so the 19.05% on [`../fable15_regime_momentum/`](../fable15_regime_momentum)
> is the rule **without** this leg. The bounded fold-causal, research-selected
> estimate for 2017-01-02 → 2022-04-29 is **28.98% CAGR / 1.332 Sharpe / −34.69% MaxDD**,
> across five complete folds plus one partial fold
> (`outputs/dropin_sector_rrg_nifty500_wf_sectorpit-final-v2-20260810`). It is useful bounded
> evidence, but it is not comparable to a full 2017-2026 row and is not an untouched holdout.

**Shape A — a real drop-in.** It composes two things that already existed:
`backtest/wf_ram15.py::compute_cross_section` for the base risk-adjusted-momentum score, and
`backtest/strategy_sources/fable15/bt.py::rrg_stock_bonus` for the sector leg.

Per sector, build an equal-weight sector index and divide it by an equal-weight universe
benchmark; `RS-Ratio = 100 × (sector/bench) / rolling_mean(sector/bench, 40)` and
`RS-Momentum = 100 × RS-Ratio / rolling_mean(RS-Ratio, 10)` place each sector in one of four
JdK quadrants, which pays every stock in it a bonus in score units — Leading +1.0, Improving
+0.6, Weakening 0.0, Lagging −1.0 — scaled by `rrg_bonus` and added to the momentum z-score
before the top `n_hold` are taken. `rrg_bonus = 0.0` is in the grid on purpose: it is exactly
RAM-15, so a fold that picks it is saying the sector leg does not earn its place.

The current generation-bound sector asset contains 54,072 official monthly rows, 19,298
explicitly noncausal official-observation edge extensions, and 3,159
static/unsynchronised Desktop fallback rows. Official rows win wherever their intervals
are active; labelled fallbacks fill other symbols and dates. That makes `top500`
and post-2022 runs executable, but the complete run must retain
`sector_data_posture=official-pit-with-static-unsynced-fallback` and
`data_posture=noncausal-research`. It is not a causal sector-history estimate. For a bounded
official-only historical comparison use 2014-01-01 through 2022-04-29 and separately exclude
fallback-assisted classifications. The older artefact on disk is a legacy three-year smoke run,
[`backtest/outputs/dropin_sector_rrg_nifty500/`](../../backtest/outputs/dropin_sector_rrg_nifty500)
(2020-01-01 → 2022-12-30, 31.89% CAGR **in-sample over a bull window and using an undated
snapshot** — not evidence about the rule and no longer reproducible without replacing that data).

## Two things to know before trusting a number this produces

**`02_sectors.py` is not the rule.** The file next to `bt.py` in
`backtest/strategy_sources/fable15/` is a threaded Yahoo Finance fetcher that builds the sector
map at *import* time. It is a data-ingest script, not a strategy, and nothing here imports it.
The original RRG arithmetic lives in `bt.py::rrg_table` / `rrg_stock_bonus`. The strategy now
builds sector returns with the classification active on each historical day.

**One honest deviation.** A drop-in's `view` exposes only the eligible set as of the decision
date, so the trailing sector index still uses today's eligible names across the trailing window.
Classification is now date-local; removing this remaining bounded eligibility tilt needs a
study-level PIT eligibility panel.

The runtime and provenance contract both bind to the same two files inside the
active immutable data generation. Mutable compatibility copies under
`data/reference` are rebuild evidence only and are not hashed as substitutes
for files actually consumed. Every new result explicitly records
`quote_eligible=false`, `strategy_research_only=true`, and the decision-date
membership/trailing-window deviation above.
