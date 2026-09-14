# Production Runbook: Columbia Momentum (spec, not yet built)

Market hours 9:15–15:30 IST are irrelevant to signal generation: everything runs
off the daily close. No intraday infrastructure needed.

## Daily cycle (every trading day, ~18:00 IST)
1. **Token**: Dhan access tokens live 24h, regenerate each morning (web.dhan.co →
   DhanHQ API) and drop into `code/.dhan_token`, or automate via their token API.
2. **Data**: incremental fetch, for each symbol in the universe, request only the
   last 5 sessions and append (fetch_dhan.py already dedupes by date). ~500 calls,
   ~3 min. Validate: every current member has today's close; alert on gaps.
3. **Signals**: recompute sleeves from the updated panel (all are pure functions of
   closes, deterministic, seconds).
4. **Rebalance check**: orders are generated ONLY on schedule:
   - Quarterly sleeves (#1 mom_lowvol EW, #3 csmom50): last trading day of Mar/Jun/Sep/Dec.
   - Monthly defensive sleeve (#2): last trading day of month.
   - Paper sleeves (DMN, F&O): weekly, Friday close.
5. **Order generation**: diff target weights vs held book → order list (symbol, side,
   qty at expected notional). Execute NEXT morning ~9:30 as limit orders near open,
   or in stages to the close (backtest assumed next-day close fills, opening
   execution is a slightly different fill; track the difference).

## Paper-trade gate (mandatory before real money)
Run ≥1 full quarter recording: model portfolio vs actual fills, slippage per order,
tracking error vs backtest daily returns. Promote a sleeve only when tracking error
< 1%/month and slippage < 10bps average. The DMN and F&O sleeves stay paper until
they show positive net OOS over ≥2 quarters.

## Monitoring & kill criteria
- Daily: NAV, drawdown vs backtest envelope, position count, failed fetches.
- Momentum crash guard: if the sleeve draws down >20% OR the index falls >15% in a
  month, the mom_lowvol vol-scaled sleeve (defensive sizing) naturally de-risks;
  do NOT manually override the others mid-quarter, that's how momentum returns die.
- Re-audit annually: refresh PIT membership file (NSE index changes), rerun the full
  backtest, confirm live returns sit inside the historical distribution.

## Capital notes
- Fixed costs (₹20 brokerage + ₹20 DP per order) mean each position should be
  ≥₹50k → a 50-100 name book wants ≥₹25-50L. Below that, run csmom top-20/25
  variants instead (rerun sleeves with top_n=25 before doing this).
- Impact is unmodeled: keep any single order <5% of the stock's 20-day ADV.
