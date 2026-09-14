# Year-Wise Scanner Backtest — Which Works When (2021 → July 2026)

Run 2026-07-26/27 on the frozen-rule no-lookahead replay engine: signals computed with
data through day t only, entry t+1, 2R target / 8% capped stop / 10-session time stop,
stop-first on ambiguous bars, 5bps slippage + 10bps cost per side. 333,628 executed
trades across ~26 price/volume entry scanners, seven windows. Two universe views per
window: **watchlist** (today's 1,239 names replayed back — survivorship-biased) and
**pit_n500** (trade counted only if the stock was in the Nifty 500 that day — honest).

Files: `yearwise_scanner_matrix.csv` (every scanner × window × universe),
`which_works_when_avg_net_r_*.csv`, `which_works_when_pf_*.csv`, per-window
`scanner_summary.csv` + `manifest.json`.

## Headline: regime dominates scanner choice

Pooled across ALL scanners (watchlist view):

| Window | Trades | Win rate | Avg net R | Profit factor |
|---|---:|---:|---:|---:|
| 2021 | 62,787 | 44.5% | **+0.09** | 1.20 |
| 2022 | 42,251 | 41.1% | -0.05 | 0.91 |
| 2023 | 71,273 | 49.8% | **+0.15** | **1.42** |
| 2024 | 71,946 | 40.8% | -0.04 | 0.92 |
| 2025 | 41,935 | 37.3% | **-0.15** | 0.70 |
| 2026 YTD | 27,260 | 43.1% | -0.00 | 1.03 |
| Last 3m | 16,176 | 42.2% | -0.01 | 0.98 |

Breakout/continuation entries as a *class* made money in exactly two of six years
(2021, 2023 — both broad smallcap bull runs) and lost in chop (2022, 2024, 2025).
**No scanner was positive in 2025.** The single most valuable overlay is therefore a
regime gate (breadth / 200-DMA / distribution days), not a better entry pattern.

## Scanners that held up across regimes (positive or near-flat in most windows, both universes)

1. **tennis_ball_health_score** — positive in 6 of 7 watchlist windows (+0.28R in 2021,
   +0.12 in 2024, +0.11 last-3m). Quality filter, not an entry: pullbacks that bounce
   fast. PIT sample is thin — treat as a strong *candidate-ranking* overlay.
2. **zanger_inverted_head_shoulders** — positive/flat in 5 of 7, and genuinely strong
   in PIT 2021-2024 (+0.16/+0.13/+0.20/+0.05); fell apart only in 2025-26.
3. **dryup_at_pivot** — small but steady; the best 2025 survivor (+0.01 watchlist,
   -0.01 PIT ≈ flat in the worst regime on record here).
4. **zanger_descending_channel** — the standout in the recent regime (+0.21R 2026,
   +0.13 last-3m, confirmed in PIT), weak 2024/2025 before it.
5. **shakeout_undercut_recover** — big in 2023 (+0.23) and 2026 (+0.17), poor in 2025;
   the dip-snapback trade needs a forgiving tape.
6. **inside_days_3_weeks_tight / volume_dry_up_standalone / base_on_base** — the
   compression family: mildly positive in bull years, mildly negative in chop, never
   disastrous. Reasonable default entries when a regime gate is open.

## Consistently negative — documented as NOT working in this framework

`squat_reversal_recovery`, `stair_step_continuation`, `zanger_wedge_key_reversal`,
`low_cheat`, `short_reversal_3_5d`, `vcpswing_daily_flag`, `livermore_pivot_system`,
`early_day_reversal_daily_proxy`, `flag_breakout` (Minervini variant), `power_play`
(spectacular in 2023 +0.24/+0.33, catastrophic otherwise), `zanger_all_time_high_volume_surge`.
Negative in most windows in BOTH universes. With this exit policy (2R/8%/10 sessions)
these patterns did not pay after costs.

## Survivorship bias, measured live

The PIT columns are worse than the watchlist columns in nearly every cell — pooled
2021: +0.09 watchlist vs +0.05 PIT; 2026: -0.00 vs -0.05. Replaying today's watchlist
backward flatters every scanner. Quote only PIT numbers for multi-year claims.

## Caveats

- One exit policy for all scanners (2R target / 8% stop / 10-session time cap). A
  pattern could pay under a different exit; this compares *entries* on equal terms.
- Slot-free event study: every triggered signal is scored, no capital constraint —
  this measures signal quality, not portfolio results.
- Several rule families were originally calibrated on May-June 2026 data (manifest
  states this per window); 2021-2024 windows are out-of-calibration but share the
  2020+ data era.
- 2021 window starts with ~1 year of indicator warm-up available (panel starts 2020-01);
  long-lookback scanners fire less in early 2021.
