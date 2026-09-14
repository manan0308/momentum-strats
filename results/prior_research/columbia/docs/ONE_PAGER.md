# Momentum on Indian Equities: One-Pager

**What this is.** We took Oxford's "Momentum Transformer" research line, meaning trend-
following sized by volatility and then deep networks trained directly on the Sharpe ratio,
and rebuilt it for what an Indian retail or HNI account can actually trade: long-only cash
equities, Groww's real delivery charges, and the Nifty 500 universe as it existed on each
historical day including companies that later delisted. That last point matters because
omitting delisted names is the single biggest source of fake backtest performance.

**The verdict in one line.** Simple slow momentum portfolios beat the market and the
official momentum index net of costs; the deep-learning models are the best on a gross
basis but only survive costs after being explicitly trained to trade less; daily
rebalancing is never worth it in cash equities.

**What to actually run (net of all charges, 2014 to 2026).** Sharpe is the raw engine
figure; excess deducts the roughly 6.5% cash yield and is the honest number for comparing
books that run at different volatilities.

| Portfolio | Rebalance | CAGR | Sharpe | Excess | Worst fall |
|---|---|---|---|---|---|
| Top-100 momentum, low-vol half, equal-weight | 2-monthly | **28.4%** | 1.54 | ~1.15 | -38% |
| Same book, quarterly (lower turnover) | Quarterly | 26.5% | 1.43 | 1.06 | -37% |
| Controlled momentum, top 20 names | Monthly | **30.1%** | 1.51 | ~1.1 | -35% |
| Top-50 by 12-month momentum | Quarterly | 23.6% | 1.09 | 0.75 | -43% |
| Same signal, volatility-sized (defensive damper) | Monthly | 12.4% | 1.52 | 0.70 | -16% |
| *Nifty 500 (buy and hold)* | | *14.4%* | *0.92* | *0.51* | *-38%* |
| *Momentum 50 index* | | *21.8%* | *1.07* | *~0.7* | *-38%* |

Two honesty adjustments from the audit are already in the excess column. The volatility-
sized book is not the Sharpe champion its raw 1.52 suggests: on an excess-of-cash basis it
is 0.70, barely above the index, so treat it as a drawdown damper rather than a return
engine. And because these are the best of many hundred configurations tested, a selection
haircut of 0.2 to 0.35 Sharpe is prudent, which lands the equal-weight books at a forward-
realistic 20 to 23% CAGR at Sharpe near 1.0 to 1.1.

**Blending beats any single book.** Mixing an always-invested momentum book with one that
sits in cash during market downtrends raises Sharpe, because the cash-heavy sleeve is
genuinely uncorrelated. A 50/50 blend of the regime-filtered controlled book and the
concentrated top-25 book returns 30.4% CAGR at Sharpe 1.62 while cutting the worst fall to
-22%, and a 40/30/30 blend that adds the two-monthly low-vol book reaches Sharpe 1.68.
Both beat every one of their components on risk-adjusted return, which is the mark of real
diversification rather than curve-fitting.

**2026 so far (true out-of-sample, Jan to Jul 1).** The market crashed 11% in March and
V-recovered in April. The momentum books defended: quarterly and weekly variants ended
flat to positive while the index fell 15% at its worst, and the only books that sidestepped
the March crash entirely were the two with a 20-day index regime filter, which were in cash
and lost 0.1% versus the index's 11.4%. Nothing made large money in the whipsaw, but the
system did its job.

**Key facts learned.**
- *Costs decide everything.* The gross-best model, a deep LSTM at Sharpe 1.83, becomes
  worthless at Groww delivery charges of roughly 0.25% round trip unless retrained cost-
  aware, after which a quarterly version is a modest but honest net-positive.
- *Frequency has a sweet spot.* Two-monthly is best for the low-vol book, monthly for the
  concentrated controlled book, and daily never wins net for any sleeve.
- *Survivorship bias is huge.* Backtesting today's 1,000 most-traded names inflates
  momentum CAGR by about 9.5 points a year. Only a point-in-time universe tells the truth.
- *A frozen leader holds up forward.* Ranking every config on past data only at nine annual
  cutoffs picked the same book every time, and it was positive in eight of the nine
  following years including when the index fell 26.6%.

**Risks, honestly.** 2014 to 2026 was mostly a bull market and a -35% drawdown is in the
history and will recur. Momentum crashes arrive fast. Market impact is not modelled, which
is fine only at personal size. Six months of out-of-sample is a sanity check, not proof.

**Next.** Paper-trade per RUNBOOK.md, meaning signal at close and orders next morning, and
promote a sleeve only after a quarter of live tracking within 1% per month of the backtest.
