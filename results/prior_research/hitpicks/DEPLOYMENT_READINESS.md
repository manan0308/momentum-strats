# Deployment Readiness Checklist

No live capital before these are complete.

## 1. Live Data Pipeline

- [ ] Daily Dhan OHLCV cache refresh runs without manual API calls.
- [ ] NIFTY index cache refresh runs before the screener.
- [ ] Monthly rebalance screen runs on the first trading day of each month.
- [ ] Friday sell-rule check runs every trading Friday.
- [ ] Every run writes immutable outputs: candidates, picks, diagnostics, data freshness, exclusions.
- [ ] Every run records the exact code version or file hash set used.
- [ ] Failed or stale data runs are marked invalid instead of producing picks.

## 2. Paper Trading Log

Track for 3-6 months before real capital.

- [ ] Signal date and execution date.
- [ ] Picked tickers, target weights, prices, score, RSI, r20, r60, liquidity, cash regime.
- [ ] Skipped names and reason: data stale, liquidity, ADV cap, corporate-action flag, manual block.
- [ ] Stop exits and rebalance exits.
- [ ] Realized return per position.
- [ ] Basket return versus NIFTY and NIFTY 500.
- [ ] Slippage estimate versus signal close and execution price.
- [ ] Monthly review comparing live picks to backtest expectations.

## 3. Capacity And Risk Gates

- [ ] Position size must be `<= 0.5%` of that stock's 60d average daily traded value.
- [ ] Portfolio max positions: 8.
- [ ] No position can be opened if 60d ADV is missing.
- [ ] No position can be opened in residual corporate-action/outlier flagged symbols.
- [ ] No position can be opened if Dhan cache is stale versus the latest valid NIFTY date.
- [ ] Record expected trade notional as a percentage of 60d ADV before every order.

## 4. Cost And Tax Reporting

- [ ] Brokerage, fees, slippage, and impact-cost estimates are attached to every paper trade.
- [ ] Monthly net return is reported after estimated friction.
- [ ] Short-term capital gains tax estimate is reported separately.
- [ ] Planning post-tax CAGR is shown alongside gross and pre-tax net CAGR.

Current expectation: gross research CAGR around 19-20%, pre-tax net around
15-17%, and post-tax CAGR likely around 10-12% for a 30% tax slab because
turnover is roughly 1300-1400% per year.

## 5. Promotion Gate

- [ ] At least 3 months of clean paper execution before any pilot capital.
- [ ] Prefer 6 months if market regime is one-sided or paper results are noisy.
- [ ] Paper-traded max drawdown and turnover must be inside the researched band.
- [ ] No unresolved data-quality or corporate-action incidents.
- [ ] A manual kill switch exists before order placement.
