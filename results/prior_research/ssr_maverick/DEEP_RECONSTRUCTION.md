# SSR Maverick Momentum: Deep Reconstruction

## Bottom line

The evidence now supports a much narrower behavioral specification than the original
hypothesis. The most likely core is a modified risk-adjusted momentum rank, a long
trend gate, and strongly asymmetric entry/retention thresholds. The exact proprietary
formula is still not identified: high basket overlap is largely inherited from the
actual prior basket, while exact additions remain difficult to reproduce.

This is therefore a tested behavioral clone, not a claim to possess SSR's source code.

## Publicly confirmed mechanics

| Component | Evidence-backed rule |
|---|---|
| Universe | Nifty Total Market / Nifty 750 |
| Portfolio | 30 stocks, approximately equal weighted |
| Review clock | Review after Thursday close; communicate/act Friday |
| Core factor | Proprietary modification of Sharpe ranking over a lookback period |
| Context gate | Basic stock-level trend-following filters |
| Review frequency | Weekly review; changes are conditional, not forced |

Primary source: https://sandeeprao.co/blog/ssr-nifty-750-maverick-momentum-strategy/

## Point-in-time universe repair

The first reconstruction incorrectly used one May 2025 constituent snapshot for all
of 2025 and a July 2026 snapshot for all of 2026. This admitted future members and
omitted valid contemporaneous candidates.

The repaired universe now applies:

- The archived 4 May 2025 Nifty Total Market constituent snapshot.
- The 34-for-34 review effective 30 September 2025.
- The `DHANI -> RATNAMANI` corporate-action replacement effective 28 October 2025.
- The 59-for-59 review effective 30 March 2026.
- Symbol continuations for `JCHAC -> BOSCH-HCIL`, `GANESHHOUC -> GANESHHOU`,
  `ITDCEM -> CEMPRO`, `AMIORG -> ACUTAAS`, and `SUNDARMHLD -> TSFINV`.

All 1,710 observed holding rows now belong to the point-in-time universe in their
actual week. There are zero observed-universe mismatches.

Official notices:

- https://www.niftyindices.com/Press_Release/ind_prs22082025.pdf
- https://www.niftyindices.com/Press_Release/ind_prs20102025.pdf
- https://www.niftyindices.com/Press_Release/ind_prs23022026.pdf

## Exchange-series repair

NSE bhavcopies sometimes contain one symbol in multiple series on the same date.
Before repair, 90 weekly symbol keys were duplicated by rows such as `EQ` plus `T0`
or `N3`. The merge now keeps one primary row per symbol, preferring `EQ`, then `BE`
and `BZ`. The clean feature panel has no duplicate date-symbol keys.

## Timing validation

The workbook index was reconstructed from its own constituents and local OHLCV.

| Holdings used for each day's return | Correlation | Mean absolute error |
|---|---:|---:|
| Same-day holdings block | 0.9974 | 4.25 bp/day |
| Prior-session holdings block | **0.9978** | **3.89 bp/day** |
| Two-session lag | 0.9964 | 5.61 bp/day |

This supports Thursday-close information and Friday execution. Every feature in the
clone uses the last completed session before the portfolio effective date.

## Observed rebalance behavior

- 57 holdings snapshots and 56 transitions from 6 June 2025 through 10 July 2026.
- 41 of 56 transitions changed at least one stock; 15 made no changes.
- Mean replacement rate: 1.96 names per transition; maximum: 9.
- Median completed holding period: 10.5 snapshots / 75 calendar days.
- 22 completed spells ended within three reviews, so a mandatory four-week minimum
  hold is not an exact SSR rule even when it helps a fitted surrogate.

## Strongest scalar reconstruction

The rule grid now includes volatility exponents rather than assuming standard Sharpe.
The 2025-selected scalar model is:

```text
score = 252-session total return / sqrt(annualized 252-session volatility)
gate  = close above 200DMA
enter = strongest outsider pool
hold  = incumbent tolerated to approximately rank 240
```

The square-root volatility denominator is important. A full volatility penalty
(ordinary Sharpe) is close, but the 0.5 exponent is selected after the universe and
series repairs. This is a plausible meaning of the disclosed "proprietary modification."

### 2026 out-of-sample fidelity

| Metric | Result |
|---|---:|
| Mean one-step constituent overlap | 28.21 / 30 |
| Mean overlap on actual turnover weeks | 27.37 / 30 |
| Turnover MAE | 1.43 names/week |
| Addition F1 on turnover weeks | 0.021 |
| Exit F1 on turnover weeks | 0.167 |
| Exact addition sets | 0 / 19 |
| Exact exit sets | 2 / 19 |
| Recursive overlap | 13.46 / 30 |

The 28/30 figure is not an exact-clone result. It is mostly prior-basket inertia. The
low action F1 and recursive overlap are the honest measures of unresolved mechanics.

## Hidden-factor diagnostic

An interpretable sparse learner was selected only on 2025 and evaluated on untouched
2026. It was given the actual number of weekly replacements, so this test measures
ranking quality separately from turnover timing.

### Entry fingerprint

The stable non-zero entry coefficients are, in descending order:

1. 189-session Sharpe rank.
2. 126-session return rank.
3. 63-session return rank.
4. 252-session Sharpe rank.
5. Rising 200DMA rank.
6. Recent traded-value participation, with a much smaller weight.

In 2026, 61% of actual additions were inside this model's top-10 outsider pool,
82% were inside the top 20, 86% inside the top 30, and 96% inside the top 60. The
median actual addition ranked eighth. The model therefore finds the right candidate
neighborhood but not SSR's exact tie-break among that neighborhood.

### Exit fingerprint

The dominant exit diagnostics are distance below the recent high and deterioration
in 63-session relative return. Long-horizon ranks often remain strong when SSR exits.
That is consistent with a fast deterioration override layered on a slower admission
score.

Using the known weekly turnover count, the 2025-selected diagnostic captured 67.3%
of actual 2026 exits and 20.4% of actual additions.

### Action percentiles

| Feature percentile | Addition | Exit | Retained |
|---|---:|---:|---:|
| 63D return | 96.1% | 52.5% | 91.6% |
| 126D return | 96.3% | 86.9% | 95.3% |
| 189D Sharpe | 96.2% | 87.2% | 96.2% |
| 252D Sharpe | 95.3% | 90.3% | 96.3% |
| Rising-200DMA strength | 94.2% | 94.0% | 96.2% |
| Distance to 52-week high | 95.2% | 57.9% | 86.9% |
| 20D traded-value rank | 76.2% | 65.1% | 70.5% |

## Hypothesis verdicts

| Hypothesis | Verdict | Evidence |
|---|---|---|
| 63/126-day relative return | **Supported** | Both dominate entry diagnostics; 63D deterioration dominates exits. |
| 6-9 month risk-adjusted momentum | **Supported** | 189D and 252D Sharpe ranks are the strongest stable entry features. |
| Rising 200DMA | **Supported** | Public trend-filter disclosure, scalar grid, and entry fingerprint agree. |
| Recent contraction / controlled pullback | **Weak / not stable** | Helped one late-2025 validation slice but did not improve untouched 2026 over core momentum. |
| Price/volume investability filters | **Supported as thresholds** | Additions are liquid, but liquidity is not the primary rank driver. |
| Wide incumbent buffer | **Strongly supported** | Best scalar rules retain incumbents through roughly rank 240; action-first rules prefer an even wider buffer. |
| Four-week rank persistence | **Rejected** | Persistence features did not improve validation or 2026. |
| Mandatory four-week holding period | **Rejected as exact** | 22 observed completed spells ended within three reviews. |
| Corporate-action / surveillance override | **Operationally necessary, not identified** | Raw OHLCV contains several split/demerger-like jumps; holdings alone cannot identify SSR's exact override list. |

## Dual-horizon test

A direct slow-entry / fast-exit engine was selected on 2025:

- Entry: 252D return divided by volatility to the 0.75 power.
- Exit: 63D return divided by square-root volatility.
- Gate: rising 200DMA.
- Incumbent buffer: rank 300.

It improved some exit ordering but reduced 2026 one-step overlap to 25.89/30 and did
not improve recursive fidelity enough to replace the simpler scalar clone. Treat the
fast/slow asymmetry as a useful diagnostic, not a proven production formula.

## Highest-confidence reconstruction

The evidence supports this operating approximation:

1. Build the point-in-time Nifty 750 universe and normalize symbol history.
2. Use corporate-action-adjusted prices and one primary exchange series per symbol.
3. Review after Thursday close using only completed data.
4. Require price above a flat-to-rising 200DMA.
5. Rank admissions by a blend of 126D return and 189-252D risk-adjusted momentum.
6. Use a volatility exponent around 0.5-0.75, not necessarily standard Sharpe.
7. Admit only from roughly the top 20-60 candidate pool.
8. Give incumbents a wide buffer, approximately the top 240-300 ranks.
9. Accelerate removal when 63D relative strength collapses or price falls materially
   away from its recent high.
10. Hold 30 approximately equal-weight stocks and trade on Friday.

## What remains unidentified

The unresolved part is the exact tie-break inside the top candidate pool and the exact
weekly turnover trigger. Possible causes are an undisclosed transformation of Sharpe,
point-in-time surveillance/investability exclusions, adjusted-price vendor differences,
or a manual operational override. With only 56 transitions, an exact match obtained by
adding more parameters would be memorization, not reconstruction.

## Reproducible artifacts

- `build_nifty750_pit.py`: point-in-time universe reconstruction.
- `ssr_maverick_clone.py`: scalar rule grid and behavioral clone.
- `ssr_hidden_factor_search.py`: 2025-selected factor ablations and 2026 diagnostics.
- `ssr_modified_sharpe_policy_search.py`: volatility-exponent and buffer sweep.
- `ssr_dual_horizon_search.py`: slow-entry / fast-exit test.
- `outputs/ssr_maverick_clone/nifty750_point_in_time_membership.csv`: dated membership.
- `outputs/ssr_maverick_clone/hidden_factor/factor_ablation.csv`: factor verdicts.
- `outputs/ssr_maverick_clone/hidden_factor/selected_entry_coefficients.csv`: entry weights.
- `outputs/ssr_maverick_clone/hidden_factor/selected_exit_coefficients.csv`: exit weights.
