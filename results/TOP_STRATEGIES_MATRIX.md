# G15 repaired-engine common-window matrix

> **Current clean comparison (2026-08-12).** All 18 cells below are complete,
> use the final integrated data generation, and pass strict-v2 artifact
> validation. They include the explicit strategy minimum-history gate,
> prefix-invariant canonical equity calendar and date-local corporate-action
> risk quarantine.

Each metric cell is **CAGR % / Sharpe / MaxDD %**. All cells use one continuous
out-of-sample book from **2012-01-02 through 2026-07-24**, with training data
loaded from **2007-01-31**, Groww costs and 5 bps slippage. The data generation is
`20260812T115652.406683Z-cc4c723088b1`; manifest SHA-256 is
`20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf`.

## Results

| Strategy | Top 500 | Top 750 | Top 1,000 | Evidence posture |
|---|---:|---:|---:|---|
| `calm_and_fresh_momentum` | 24.8989 / 1.0981 / -40.0292 | 23.8714 / 1.0395 / -44.0993 | **26.5055 / 1.1196 / -42.6612** | fold-causal, research-selected |
| `changepoint_momentum` | 21.6287 / 0.9186 / -56.6133 | 20.6871 / 0.8800 / -58.0905 | 21.1282 / 0.9048 / -58.3545 | fold-causal, research-selected |
| `momentum_low_volatility` | 20.9588 / 1.1747 / -40.2107 | 21.5950 / 1.2335 / -39.5469 | **22.2557 / 1.2566 / -39.5377** | fold-causal, research-selected |
| `volatility_scaled_momentum` | 20.1807 / 0.8830 / -58.3072 | 20.1159 / 0.8806 / -64.0522 | 19.8470 / 0.8778 / -64.1761 | fold-causal, research-selected |
| `kaufman_adaptive_swing` | 7.9096 / 0.4638 / -64.4113 | 6.2899 / 0.3851 / -62.8193 | 4.6115 / 0.3145 / -76.9401 | fold-causal, research-selected |
| `multi_timeframe_rs_swing` | 19.4226 / 0.9253 / -45.0883 | 26.9915 / 1.2069 / -51.0512 | 22.4354 / 1.0392 / -50.6444 | **noncausal research**: static sector fallback outside official PIT coverage |

## What the table says

- Among the five causal families, `calm_and_fresh_momentum` Top 1,000 has the
  highest CAGR: **26.5055%**.
- `momentum_low_volatility` Top 1,000 has the highest causal Sharpe:
  **1.2566**, with **-39.5377%** maximum drawdown.
- The MTF-RS Top 750 number is not causal strategy evidence. Its sector labels
  outside the official 2013-04-30 through 2022-04-29 history use the approved
  static fallback, so all three MTF cells remain `noncausal-research`.
- Every causal row is still research-selected. The 2012-2026 window has been
  inspected repeatedly and is not an untouched holdout.

## Additional completed final-generation results

Weinstein Stage-2 is shown separately because its repaired literal SMA150 exit is
a different specification from the obsolete fixed-target/time G14 approximation.
These three continuous-live OOS artifacts are strict-v2 valid on the same final
generation and date window:

| Strategy | Top 500 | Top 750 | Top 1,000 | Evidence posture |
|---|---:|---:|---:|---|
| `weinstein_stage2_swing` | 3.7411 / 0.3341 / -41.2737 | 2.7481 / 0.2572 / -50.6464 | 4.6958 / 0.3772 / -48.8651 | fold-causal, research-selected; literal causal SMA150 exit |

The constrained G15 anchored-residual ML study is also complete on the clean Top
1,000 Momentum Low-Volatility sleeve. Its verdict is **reject ML**: the simple
12-month equity-versus-gold rule had the best 10-bps Sharpe and drawdown, while
logistic lost its tiny advantage over static 60/40 at the 50-bps stress. See
[`reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](reports/ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md).

The G16 jointly nested equity-parameter-plus-gold-weight experiment is complete but is not
part of the 18-cell matrix because it is a Top-500-only allocation study. Its continuous-live
2012-2026 result is **20.4612% CAGR / 1.1512 Sharpe / −42.9537% MaxDD**; the
2020-07-01 onward subslice is **31.1449% / 1.5269 / −25.9248%**. Fourteen of 15
folds selected 0% gold and only the partial 2026 fold selected 20%, so the study does not
support a fixed 40% gold weight as fold-causal evidence. It is research-selected, not an
untouched holdout. See
[`reports/CHAMPION_NESTED_G16_REPORT.md`](reports/CHAMPION_NESTED_G16_REPORT.md).

## Provenance

| Strategy | Universe | Run directory |
|---|---|---|
| `calm_and_fresh_momentum` | top500 | `dropin_calm_fresh_top500_wf_g15_clean_2012_2026` |
| `calm_and_fresh_momentum` | top750 | `dropin_calm_fresh_top750_wf_g15_clean_2012_2026` |
| `calm_and_fresh_momentum` | top1000 | `dropin_calm_fresh_top1000_wf_g15_clean_2012_2026` |
| `changepoint_momentum` | top500 | `dropin_cpd_lite_top500_wf_g15_clean_2012_2026` |
| `changepoint_momentum` | top750 | `dropin_cpd_lite_top750_wf_g15_clean_2012_2026` |
| `changepoint_momentum` | top1000 | `dropin_cpd_lite_top1000_wf_g15_clean_2012_2026` |
| `momentum_low_volatility` | top500 | `dropin_mom_lowvol_top500_wf_g15_clean_2012_2026` |
| `momentum_low_volatility` | top750 | `dropin_mom_lowvol_top750_wf_g15_clean_2012_2026` |
| `momentum_low_volatility` | top1000 | `dropin_mom_lowvol_top1000_wf_g15_clean_2012_2026` |
| `volatility_scaled_momentum` | top500 | `dropin_csmom_volscaled_top500_wf_g15_clean_2012_2026` |
| `volatility_scaled_momentum` | top750 | `dropin_csmom_volscaled_top750_wf_g15_clean_2012_2026` |
| `volatility_scaled_momentum` | top1000 | `dropin_csmom_volscaled_top1000_wf_g15_clean_2012_2026` |
| `kaufman_adaptive_swing` | top500 | `canonical_g15_clean_kaufman_adaptive_swing_top500_wf_2012_2026` |
| `kaufman_adaptive_swing` | top750 | `canonical_g15_clean_kaufman_adaptive_swing_top750_wf_2012_2026` |
| `kaufman_adaptive_swing` | top1000 | `canonical_g15_clean_kaufman_adaptive_swing_top1000_wf_2012_2026` |
| `multi_timeframe_rs_swing` | top500 | `canonical_g15_clean_multi_timeframe_rs_swing_top500_wf_2012_2026` |
| `multi_timeframe_rs_swing` | top750 | `canonical_g15_clean_multi_timeframe_rs_swing_top750_wf_2012_2026` |
| `multi_timeframe_rs_swing` | top1000 | `canonical_g15_clean_multi_timeframe_rs_swing_top1000_wf_2012_2026` |

Artifact check: **18/18 G15 matrix cells resolved and strict-v2 valid**.
