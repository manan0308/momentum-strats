# multi_timeframe_rs_swing

> **Current clean-engine G15 diagnostic (2012-01-02 → 2026-07-24):** Top 500
> **19.4226% CAGR / 0.9253 Sharpe / −45.0883% MaxDD**; Top 750 **26.9915% /
> 1.2069 / −51.0512%**; Top 1,000 **22.4354% / 1.0392 / −50.6444%**.
> Execution and fold selection are causal, but the data posture is explicitly
> **noncausal-research** because dates outside official PIT sector history use the
> approved static fallback. Do not rank these as causal strategy evidence.

> **Continuity migration complete:** the driver composes selected entry/exit panels by
> effective date and simulates one uninterrupted position book. The full 2017-2026 `rerun3`
> result is retained only as non-causal legacy evidence; the bounded official-only run is a
> historical comparison and the hybrid full-window run must retain its noncausal label.

> **Driver:** `backtest/wf_swing_methods.py --method mtfrs` · **Runs:** [`wf_swingm_mtfrs_leaderboard_rerun3/`](../../backtest/outputs/wf_swingm_mtfrs_leaderboard_rerun3) · **Report:** [`SWING_METHODS_BLIND_REPORT.md`](../../results/reports/SWING_METHODS_BLIND_REPORT.md)

> **Sector-history posture:** the generation-bound default uses official monthly
> symbol-sector intervals where available and the user-authorized 2026 Desktop
> snapshot as an unsynchronised fallback elsewhere. This permits the full window,
> but every result is labelled `official-pit-with-static-unsynced-fallback` and
> `noncausal-research`; it is not a pure causal sector estimate.
> `--allow-static-sector-map` bypasses official intervals for pure-static legacy
> reproduction and remains a diagnostic that is never finalized as v2.
> For a bounded causal result, use `--sector-mode official-pit` with `--universe
> nifty500`, a warm-up no earlier than `2013-04-30`, and an end no later than
> `2022-04-29`. This mode rejects all fallback classifications and intersects
> entry eligibility with exact dated archive rows; excluded symbol-sessions are
> written into result metadata.
>
> The driver lives in `backtest/` because drivers are shared plumbing; this
> folder is the contract (`strategy.py`) and the record (this file). The full
> map is [`backtest/README.md`](../../backtest/README.md) §6.1a.

**Shape B — an honest runner, not a drop-in.** Three obstacles. The relative-strength gate is
a *percentile across the cross-section* (the 126-day return must sit at or above the `rs_min`
quantile of every other name's), and `signal(symbol, hist, params)` sees one symbol. The
sector gate needs equal-weight 63-day momentum for every sector plus membership in the top
`top_k` — the same problem again, plus a sector map. And the exit is a mask, not a stop: it
fires on a close below the 50- or 100-day SMA, which the event engine's fixed stop / target /
time-limit vocabulary cannot express. `backtest/wf_swing_methods.py` additionally asserts the
on-disk identity of every strategy module it imports, precisely so the rule cannot be restated
elsewhere; `strategy.py` calls the study instead of copying it.

Swing method 7: start from multi-timeframe trend alignment, enter either on a 20-day breakout
or on the first session the timeframes agree (`entry_mode`), then require both the
cross-sectional RS gate and top-`top_k` sector membership, and exit on a close below the 50-
or 100-day SMA (`exit_mode`). Ten slots at 10% of NAV each, ranked by 126-day return. The
bounded official-only fold-causal, research-selected walk-forward estimate for 2017-01-02 →
2022-04-29 is **15.42% CAGR / 0.800 Sharpe / −33.77% MaxDD** over 166 trades, across five
complete folds plus one partial fold (`outputs/wf_swingm_mtfrs_sectorpit-final-v2-20260810`).
The old **6.22% / 0.407 / −43.87%** 2017-2026 result at
[`backtest/outputs/wf_swingm_mtfrs_leaderboard_rerun3/`](../../backtest/outputs/wf_swingm_mtfrs_leaderboard_rerun3)
used non-causal sector data and is not publishable causal evidence;
reproduce with `python3 strategies/multi_timeframe_rs_swing/strategy.py`, which runs `cd
backtest && python3 wf_swing_methods.py --method mtfrs --costs leaderboard --out
outputs/wf_swingm_mtfrs_leaderboard`.

> **The bounded official-only result roughly matches its benchmark's 15.08% CAGR, with higher
> drawdown-adjusted performance.** It covers only 2017-01-02 through 2022-04-29 and has been
> research-selected, so do not compare it as if it were a full-window untouched result.
