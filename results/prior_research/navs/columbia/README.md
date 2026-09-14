# Columbia daily NAV exports

Daily NAV curves for the headline books of `strategies/columbia/`, produced by
`code/export_navs.py`. Each file is `date,nav` with `nav` seeded at 1.0 on the
trading day before the first return, so `nav.pct_change()` is the book's daily
net return stream. These load directly via `backtest/combine/loaders.py:load_nav`.

Universe for every series: PIT Nifty-500 membership on the `merged` panel
(`data_layer.load_panel("merged")` -- Dhan prices where available, GitHub prices
for delisted names).

No lookahead: the one-day position lag is applied inside the engines
(`backtest.run_backtest` and `run_variants.run_long_only_invested` both trade the
day-t book against the day-(t+1) return). `export_navs.py` does no shifting of
its own; it only calls the same functions the original runners call.

Cost model: `costs.groww_cost_bps()` = 13.15 bps per unit of turnover
(Groww equity-delivery: ~11.1 bps symmetric proportional + ~2 bps amortised fixed).
It is an approximation -- no slippage or market impact is modelled.

## Series

### `classical_tsmom.csv`

- **Rule:** sign of the 252d trailing return, resampled monthly, clipped long-only (negatives -> flat), sized to a 15% per-name vol target and capped at 2x, averaged 1/N over the active PIT Nifty-500 members.
- **Window:** monthly rebalance (last trading day of each month).
- **Cost:** net, 13.15 bps per unit |dP| (costs.groww_cost_bps).
- **Source:** strategies.tsmom -> rebalance.resample_signal('M') -> rebalance.to_long_only_clip -> backtest.run_backtest (pattern: run_variants._run_variant, mode='long-only-clip').

### `classical_macd.csv`

- **Rule:** Baz et al. MACD averaged over (8,24)/(16,48)/(32,96), clipped to [-1,1], resampled monthly, clipped long-only, vol-targeted and 1/N averaged as above.
- **Window:** monthly rebalance (last trading day of each month).
- **Cost:** net, 13.15 bps per unit |dP| (costs.groww_cost_bps).
- **Source:** strategies.macd -> rebalance.resample_signal('M') -> rebalance.to_long_only_clip -> backtest.run_backtest (pattern: run_variants._run_variant, mode='long-only-clip').

### `csmom_top50.csv`

- **Rule:** top 50 PIT Nifty-500 members by 12-1 momentum (252d return skipping the last 21d), equal weight, fully invested, no leverage.
- **Window:** weekly rebalance (last trading day of each week).
- **Cost:** net, 13.15 bps per unit of one-sided weight turnover.
- **Source:** sleeves.csmom_rank(top_n=50) -> rebalance.resample_signal('W') -> rebalance.to_long_only_invested -> run_variants.run_long_only_invested (pattern: run_sleeves.run_equal_weight; same book as generate_orders.py).

### `controlled_fresh_top20_monthly.csv`

- **Rule:** controlled-momentum trend gate (close > EMA200, 126d return >= 0, close >= 70% of the 252d high) then the top 20 by the anti-overextension points score, rebuilt from scratch each rebalance; equal weight, fully invested.
- **Window:** monthly rebalance (last trading day of each month).
- **Cost:** net, 13.15 bps per unit of one-sided weight turnover.
- **Source:** controlled_momentum.build_features + build_fresh(freq='M', n=20) -> run_variants.run_long_only_invested (pattern: run_controlled._backtest_weights, book 'fresh_top20_M').

### `controlled_rotate3_monthly.csv`

- **Rule:** low-churn 10-name rotation of the same controlled score: keep current holdings still ranked in the top 25 (at most 7 of them), refill the rest with the best unheld names; equal weight, fully invested.
- **Window:** monthly rebalance (last trading day of each month).
- **Cost:** net, 13.15 bps per unit of one-sided weight turnover.
- **Source:** controlled_momentum.build_features + build_rotate3(freq='M', book=10, keep_rank=25, max_keep=7) -> run_variants.run_long_only_invested (pattern: run_controlled._backtest_weights, book 'rotate3_M').

### `final_stack.csv`

- **Rule:** three stacked edges: controlled fresh-top-20 whose trend gate is intersected with the sector-top5 allow frame (sectors ranked by 126d benchmark return), then the whole book held only while NIFTY500 TRI > its SMA20 (cash otherwise).
- **Window:** monthly rebalance; sector filter applied to the daily signal before resampling; regime filter applied daily to the weights.
- **Cost:** net, 13.15 bps per unit of one-sided weight turnover (the switch-to-cash turnover is charged).
- **Source:** final_stack.sector_top_k_allow + index_sma20_on + controlled_weights(freq='M', n=20, allow, on) -> final_stack.backtest_weights (run_final_stack named config C_controlled_full = 'controlled_M_full').

## Regenerating

```bash
cd strategies/columbia/code
python3 export_navs.py            # all series
python3 export_navs.py --only csmom_top50,final_stack
```

The first run builds `_panel_cache_merged.pkl` and `_ohlcv_cache.pkl` and takes
several minutes; later runs read the caches.
