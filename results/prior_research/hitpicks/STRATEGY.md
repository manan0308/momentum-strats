# Strategy Specification (V6)

This document describes the strategy in pure terms — math, rules, parameters — independent of any code. Use this as the canonical reference for verification, modification, or porting to another language/framework.

## 1. Universe

- **Stocks**: 264 NSE-listed equities, hand-curated for liquidity and quality. See `data/universe.csv`. Each stock is tagged with one of 27 sectors.
- **ETFs**: 14 sector ETFs covering 12 unique sectors (Banks, IT, Auto, Pharma, Metals, Healthcare, ConsDisc, FMCG, NBFC, CPSE, Defense, Energy). See `data/etfs.csv`.
- **Benchmark**: NIFTY 50 (`^NSEI`).

## 2. Schedule

- **Daily mark-to-market** for performance tracking.
- **Weekly stop-loss check** on every Friday.
- **Monthly rebalance** on the first NSE trading day of each month.

## 3. Feature Computation (per stock, per date)

Let `close` = adjusted close price series ending at date `d`. All features require ≥250 trading days of history.

| Feature | Formula |
|---|---|
| `cur` | `close[d]` |
| `sma20` | mean of last 20 closes |
| `sma50` | mean of last 50 closes |
| `sma200` | mean of last 200 closes |
| `r20` | `(cur / close[d-21] - 1) * 100` |
| `r60` | `(cur / close[d-61] - 1) * 100` |
| `high_252` | max of last 252 closes |
| `low_252` | min of last 252 closes |
| `dist_52w_high` | `(cur / high_252 - 1) * 100` |
| `dist_52w_low` | `(cur / low_252 - 1) * 100` |
| `rsi` | Wilder's RSI(14): `100 - 100/(1 + avg_gain/avg_loss)` over 14d |

## 4. The 9-Point Bull Score

Every candidate stock receives one point for each of the following nine conditions met:

| # | Condition | Category |
|---|---|---|
| 1 | `cur > sma20` | Trend |
| 2 | `cur > sma50` | Trend |
| 3 | `cur > sma200` | Trend |
| 4 | `r20 > 0` | Momentum |
| 5 | `r60 > 5` | Momentum |
| 6 | `r60 > 15` | Momentum |
| 7 | `-25 ≤ dist_52w_high ≤ 0` | Position |
| 8 | `dist_52w_low > 20` | Position |
| 9 | `45 ≤ rsi ≤ 75` | Health |

Score ranges 0–9. Only stocks scoring **≥7** are eligible for selection.

## 5. Sector Ranking (top 10 of 27)

For each sector, compute a 60-day return:

- **If the sector has a tradable ETF** (12 of 27 sectors): use the ETF's 60d return directly. When a sector has multiple ETFs (e.g., Banks has BANKBEES + PSUBNKBEES + PVTBANIETF), average their 60d returns equally.
- **Otherwise**: compute the median 60d return across all constituents of that sector in the universe (requires ≥2 constituents).

Sort sectors descending by 60d return. The **top 10** are the *allowed sectors*. Stocks in non-allowed sectors are excluded entirely from selection at this rebalance.

## 6. Candidate Selection & Position Sizing

After filtering the universe to allowed sectors and computing scores:

```
score9 = stocks with score == 9
score8 = stocks with score == 8
score7 = stocks with score == 7

pool_8plus = score9 + score8

if len(pool_8plus) >= 10:
    n_pos = 10
    picks = pool_8plus[:10]
elif len(pool_8plus) >= 4:
    n_pos = len(pool_8plus)
    picks = pool_8plus
else:
    # Top up with score-7s to reach 3 minimum
    need = max(0, 3 - len(pool_8plus))
    take_from_7 = min(need, len(score7))
    n_pos = max(3, len(pool_8plus) + take_from_7)
    picks = pool_8plus + score7[:take_from_7]
```

Within each tier, sort alphabetically by ticker (deterministic — no momentum cherry-pick within tier).

## 7. Cash Overlay

Compute the NIFTY 50's percentage above/below its SMA200 at date `d`. Set the cash fraction:

| NIFTY vs SMA200 | Cash fraction | Equity fraction |
|---|---|---|
| > +5% | 20% | 80% |
| 0% to +5% | 30% | 70% |
| -3% to 0% | 45% | 55% |
| < -3% | 55% | 45% |

Each pick gets `(1 - cash_fraction) / n_pos` of the portfolio (equal-weighted within the equity allocation).

## 8. Trading Rules

### Monthly rebalance (first trading day of each month)

1. Mark portfolio to market.
2. Compute `target_equity = portfolio_value × (1 - cash_fraction)`.
3. Determine new picks via Sections 5–6.
4. **Sell** every existing position not in the new picks list — proceeds to cash.
5. **Buy/adjust** every new pick to weight `target_equity / n_pos`.
6. Trades smaller than ₹100 are skipped (rounding noise).

### Weekly stop-loss check (every Friday)

For each currently held position, sell if **both**:
- `cur < sma20`
- `rsi < 45`

Stop-loss is a hard sell — proceeds to cash. The position is not re-entered until the next monthly rebalance, even if it would otherwise qualify.

## 9. Constants

| Constant | Value | Note |
|---|---|---|
| `INITIAL_CAPITAL` | ₹100,000 | Backtest seed |
| `MIN_HISTORY_DAYS` | 250 | ~1 trading year |
| `LOOKBACK_DAYS` | 252 | 52-week window |
| `TOP_N_SECTORS` | 10 | Sector filter |
| `MIN_POSITIONS` | 3 | Floor |
| `MAX_POSITIONS` | 10 | Ceiling |

## 10. Determinism / Reproducibility

The strategy is fully deterministic given:
- Yahoo Finance closing prices for the universe + ETFs + NIFTY
- The dates `start_date` and `end_date`
- The contents of `universe.csv` and `etfs.csv`

There is **no randomness, no model fitting at runtime, no parameter tuning per period**. The same inputs always produce the same picks.

Sources of small variance between runs:
- Yahoo's adjusted prices change retroactively (corporate actions, splits)
- Rare ticker delistings/renames affect long-window backtests

## 11. What the Strategy Does NOT Do

- **No fundamental data.** P/E, earnings, ROE, debt — none of these enter the calculation.
- **No leverage, shorts, or derivatives.**
- **No intraday trading.** All decisions use closing prices.
- **No look-ahead in the backtest.** Every decision at date `d` uses only `index <= d` data.
- **No survivorship-bias correction.** The universe is "stocks that exist today and have ≥250 days of history." Stocks that delisted before today are not in the universe. This biases the backtest *upward* by an unknown amount (probably 0.5-1.5 ppt CAGR). The screener is unaffected (forward-looking).
- **No transaction costs in the backtest.** Real-world deployment will see ~50-100 bps annual drag.

## 12. Parameter Provenance

These parameters were derived by reverse-engineering the Hitpicks Quant smallcase trading record (~117 actual trades) and validating on out-of-sample windows:

- **Train window**: Jan 2022 – Jan 2024 (developed bull score thresholds)
- **Test window**: Feb 2024 – Apr 2026 (validated improvements held)

Variations tested and *rejected* because they didn't improve OOS:
- Top-4 or top-6 sector filter (too narrow, hurt 2025 test)
- Top-12 sector filter (too wide, lost the rotation edge)
- Inverse-volatility position sizing (smaller drawdown but lower CAGR)
- 7-position fixed sizing (worse drawdown than 3-10 dynamic)
- Wider universe (Nifty 500 or 750 stocks) — train improved but test dropped to negative alpha
- Score-9-only filter (similar performance to current; not adopted to avoid concentration risk)

Variations tested and *adopted*:
- Top-10 sector filter (current default)
- Dynamic 3-10 position sizing (current default)
- ETF-based sector momentum where ETFs exist (replaces median for 12 sectors)
- Defense ETF (MODEFENCE) and Energy ETF (added to V6.5; performance neutral but cleaner signal)
