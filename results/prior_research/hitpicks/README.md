# Hitpicks-Style Equity Strategy Research

Mechanical Indian equity momentum research built around the original Hitpicks
trade logs, Dhan OHLCV, point-in-time Nifty 500 membership, liquidity gates, and
auditable backtests.

## Production Baseline

The old V6/Yahoo/curated-264 headline is no longer the baseline. It was useful
for reverse-engineering, but it mixes a curated quality universe with survivorship
and data-adjustment risk.

Deployable operating baseline is now score-only:

- PIT Nifty 500 daily membership
- Dhan adjusted OHLCV layer
- residual >35% gap symbols excluded
- signal-time `>=250` trading days
- signal-time 60d average turnover `>= Rs 2cr`
- 9-point score with Wilder RSI
- strength tie-break: score, 60d return, 20d return, liquidity
- original NIFTY-vs-SMA200 cash overlay
- no sector sleeve in production
- dynamic 3-8 positions
- monthly rebalance, weekly preserved sell rule

Conservative planning numbers for 2020-01-01 to 2026-04-28 are roughly
+19% gross CAGR, +15% to +17% net CAGR before tax, around 1.0 Sharpe, and
25-30% max drawdown.

Exact current score-only rows:

| Metric | Strategy | NIFTY |
|---|---:|---:|
| Gross CAGR, 8-position isolation | +20.25% | +11.32% |
| Gross Sharpe, 8-position isolation | 1.08 | 0.69 |
| Gross max drawdown, 8-position isolation | -25.25% | n/a |
| Net CAGR after current friction model | +16.83% | n/a |
| Net Sharpe after current friction model | 0.92 | n/a |
| Net max drawdown after current friction model | -27.78% | n/a |
| Avg cash | 36.7% | 0% |
| Annual turnover | ~1320% | n/a |

## Important Current Findings

- The curated 264-name universe still performs much better on adjusted data
  (+32.91% CAGR, 1.63 Sharpe for the strength baseline), but that is now treated
  as a quality-filter upper bound, not the deployable baseline.
- The old broad-label sector sleeve is retired. It mixed PIT broad sectors
  (`Materials`, `Financials`, `Industrials`) with ETF buckets (`Metals`,
  `Banks`, `Defense`, `CPSE`) and silently disabled the intended join.
- The Hitpicks ledger does not support sector rotation as the main alpha source:
  only 1 Metals buy out of 38 stock buys in 2024-2025, average Metals book
  weight 1.9%, max Metals book weight 10.5%.
- A cheap bug-fixed sector test using V6-style granular labels surprised
  positively: sector breadth >60% above SMA50 won all 3 walk-forward windows.
  It remains research-only until the quick mapping is audited.
- The 15-position versions improve full-period Sharpe, but walk-forward rank
  correlations are weak. Do not lock them until robustness improves.
- Transaction costs matter. At 1300-1600% annual turnover, gross results are not
  deployment numbers. Taxes matter even more.
- A daily -10% hard stop was tested against the Hitpicks exit ledger and is not
  promoted. It reduced drawdown in some windows but cut full-period net CAGR and
  over-clipped losses relative to the actual ledger distribution.

## Repository Structure

```
.
├── README.md
├── STRATEGY.md
├── METHODOLOGY.md
├── data/
│   ├── universe.csv
│   ├── universes/
│   ├── hitpicks_og/
│   ├── cache/dhan_ohlcv/
│   └── cache/dhan_ohlcv_adjusted/
├── src/
│   ├── screener.py
│   └── backtest.py                  # legacy 264/Yahoo baseline runner
├── tools/
│   ├── analyze_trade_log.py
│   ├── analyze_trade_log_adjusted.py
│   ├── analyze_exit_discipline.py
│   ├── audit_dhan_cache.py
│   ├── build_adjusted_ohlcv.py
│   ├── dhan_ohlcv_cache.py
│   ├── run_adjusted_backtest.py
│   ├── run_cached_screen.py
│   ├── run_sector_hypotheses.py
│   ├── build_bugfixed_sector_universe.py
│   ├── spotcheck_ca_adjustments.py
│   └── strategy_metrics.py
└── results/
    ├── adjusted_backtests/
    ├── adjusted_price_audit/
    ├── ca_spotcheck/
    ├── friction_top3/
    ├── trade_log_validation_adjusted/
    └── walk_forward/
```

## Main Commands

Build or refresh the Dhan cache:

```bash
python tools/dhan_ohlcv_cache.py --universe nse-es-all --from-date 2014-01-01 --workers 2 --rank-turnover
python tools/dhan_index_cache.py --symbols "NIFTY,NIFTY 500" --from-date 2016-01-01
```

Build the adjusted-price audit layer before any new long backtest:

```bash
python tools/build_adjusted_ohlcv.py --start 2019-01-01 --end 2026-04-28 --top-n 1000 --extra-symbol-file data/universe.csv
```

Run the production baseline isolation:

```bash
python tools/run_adjusted_backtest.py --start 2020-01-01 --end 2026-04-28 --warmup-start 2019-01-01 --suite isolation --output-dir results/position_count_isolation
```

Run friction on the production baseline isolation:

```bash
python tools/run_adjusted_backtest.py --start 2020-01-01 --end 2026-04-28 --warmup-start 2019-01-01 --suite isolation --friction --initial-capital 2000000 --output-dir results/production_baseline_8pos_friction
```

Run the adjusted/PIT Hitpicks ledger fit:

```bash
python tools/analyze_trade_log_adjusted.py
```

Run the exit-discipline hard-stop experiment:

```bash
python tools/run_adjusted_backtest.py --suite exit --start 2020-01-01 --end 2026-04-28 --warmup-start 2019-01-01 --min-turnover-cr 2 --output-dir results/exit_hard_stop/full_2020_2026
python tools/run_adjusted_backtest.py --suite exit --start 2020-01-01 --end 2026-04-28 --warmup-start 2019-01-01 --min-turnover-cr 2 --friction --initial-capital 2000000 --output-dir results/exit_hard_stop/friction_2020_2026
python tools/analyze_exit_discipline.py
```

Spot-check known corporate actions:

```bash
python tools/spotcheck_ca_adjustments.py
```

Run the retired-sector bug-fix research path:

```bash
python tools/build_bugfixed_sector_universe.py
python tools/run_sector_hypotheses.py --hypothesis-suite bugfixed --universe-file data/universes/nifty500_pit_for_dhan_v6_granular.csv --min-turnover-cr 2 --output-dir results/sector_bugfix_hypotheses/full_2020_2026
```

## Strategy Summary

Score every eligible stock 0-9:

- Trend: close above SMA20, SMA50, SMA200
- Momentum: 20d return positive, 60d return above 5%, 60d return above 15%
- Position: near 52-week high but not above it, and sufficiently above 52-week low
- Health: Wilder RSI(14) between 45 and 75

Current default candidate ordering is strength-based, not alphabetical:

1. score
2. 60d return
3. 20d return
4. 60d average turnover
5. ticker only as the final deterministic tie-break

Sell discipline is preserved:

- weekly Friday stop check: sell if `Close < SMA20 AND RSI(14) < 45`
- monthly rebalance: rerun the full screen and equal-weight selected names
- no daily hard stop in production; the tested -10% stop did not match the
  ledger well enough to justify its lower net CAGR

Production sizing is capped at 8 positions. A separate live deployment rule must
also cap each position at `<=0.5%` of the stock's 60d ADV.

## Deployment Readiness

Detailed checklist: `DEPLOYMENT_READINESS.md`.

Before live capital:

- Build an automated live data pipeline that runs the screener on schedule and
  stores immutable daily/monthly outputs.
- Maintain a paper-trading log for 3-6 months with picks, target weights,
  skipped names, exits, realized returns, and benchmark comparison.
- Enforce position size `<=0.5%` of each stock's 60d ADV at order time.
- Add post-tax reporting. At ~1400% turnover, the strategy is tax-inefficient;
  for a 30% slab, planning post-tax CAGR should be around 10-12%, not the gross
  backtest number.

## Known Limits

- Dhan daily candles appear adjusted for known split/bonus actions, confirmed by
  spot checks, but residual >35% gaps are still excluded until reviewed.
- The walk-forward test does not support locking the full-period winner yet.
- The old broad-label sector sleeve is invalid and retired; the bug-fixed
  sector breadth result is research-only until sector labels are audited.
- The friction model is approximate and should be refined with real order logs.
- Static curated-universe results are research diagnostics, not deployable
  point-in-time performance claims.

## Disclaimer

Research code only. Not investment advice. Past performance does not guarantee
future results.
