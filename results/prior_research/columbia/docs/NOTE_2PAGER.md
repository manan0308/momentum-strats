# Research Note: Momentum Strategies on Indian Equities
### Adapted from Stefan Zohren's Momentum Transformer research. July 3, 2026.

## 1. What we set out to do

The starting point was Zohren's Oxford research on time-series momentum: estimate the
trend in each asset, size the position by inverse volatility and, in the later papers,
let a neural network learn both steps jointly by training directly on a Sharpe ratio
objective. The papers trade about fifty global futures contracts long and short. Our job
was to translate that machinery to what an Indian account can actually trade, which means
long-only cash equities in the Nifty 500, with real Groww delivery charges of roughly
0.13 percent per side and quarterly, monthly, weekly or daily rebalancing.

## 2. How the backtest was built

We assembled two datasets. DhanHQ's API supplied fresh daily prices from inception to
July 1, 2026 for 895 currently listed stocks, and a validated archive supplied prices for
143 delisted names plus the point-in-time membership ledger that records exactly which
stocks were in the Nifty 500 on every day since 2014. Every backtest walks that ledger,
so a stock can only be bought on days it was truly an index member. Signals computed at
one close are filled at the next close. Volatility estimates, feature scalers and
validation splits use only past data. Costs are charged on every unit of turnover
including regime switches. An independent adversarial audit later verified all of this.

## 3. The strategies and how each works

**Long-only vol-scaled.** Hold every member, sized to a 15 percent volatility target.
**TSMOM.** Buy stocks whose trailing 12-month return is positive. The paper's baseline.
**Intermediate.** Blend the 12-month trend sign with the 1-month sign at weight w, which
softens turning points. We ran w of 0, 0.5 and 1.
**MACD.** Average three exponential crossover signals at different speeds, normalized by
volatility, per the Baz et al formulation the paper cites.
**Deep Momentum Network.** An LSTM reads eight momentum and MACD features and outputs a
position through tanh, trained on the Sharpe loss with a walk-forward protocol. We added
a cost-aware version that penalizes turnover inside the loss.
**Momentum Transformer.** The same pipeline with a causal attention block, plus two cheap
changepoint features that score regime breaks. Built and tested walk-forward.
**Cross-sectional momentum.** Rank members by 12-month return skipping the last month and
hold the top 50 equal weight. This mirrors the official Momentum 50 index.
**Momentum with low volatility.** Take the top 100 by momentum, keep the calmer half by
realized volatility and hold equal weight. The single best base sleeve found.
**Controlled momentum.** The user's own points system. A stock must sit above its 200-day
average with positive 6-month return and near its yearly high, then earns points for
controlled volatility, small wicks, mild extension and healthy RSI. Top 20 are held.
**Overlays.** A market filter that moves the book to cash when the index closes below a
moving average, a sector filter that restricts picks to the five strongest sectors, and
combinations of all of the above.

## 4. Experiments run

Roughly 400 configurations were tested across nine agent workstreams: every strategy at
daily, weekly, monthly and quarterly rebalancing, gross and net of costs, in long-short,
long-or-cash and fully-invested forms, a concentration ladder from 100 names down to 10,
moving-average filters from 10 to 200 days, sector rotation, ensembles, machine-learning
variants, a real stock-futures backtest on 209 F&O names and a deliberately biased
top-1000-by-volume universe to measure survivorship bias, which inflated momentum CAGR
by about 9.5 points a year and Sharpe by about 0.5. That experiment is why every headline
number here uses the point-in-time universe.

## 5. Results, audited

The audit found no lookahead and no survivorship leak, confirmed delisted names exit at
real prices with sale costs charged, and found one data filter that actually understates
returns slightly. It flagged two framing problems. First, Sharpe ratios were computed
against zero interest, which flatters low-volatility books since Indian cash yields about
6.5 percent. Second, picking the best of 400 configurations inflates the winner, so a
haircut of 0.2 to 0.35 Sharpe is appropriate. The numbers below carry those corrections.

| Strategy, net of costs | Freq | CAGR | Sharpe | Excess Sharpe | MaxDD |
|---|---|---|---|---|---|
| Momentum + low-vol top 100 EW | Q | 26.5% | 1.43 | 1.06 | -37% |
| Controlled momentum top 20 | M | 30.1% | 1.51 | ~1.1 | -35% |
| Cross-sectional top 50 EW | Q | 23.6% | 1.09 | 0.75 | -42% |
| MACD fully invested | W | 21.2% | 1.18 | ~0.8 | -42% |
| Nifty 500 TRI benchmark | | 14.4% | 0.92 | 0.51 | -38% |
| Momentum 50 index TRI | | 21.8% | 1.07 | ~0.7 | -38% |

The equal-weight momentum books beat the index on an honest excess-of-cash basis and are
stable in both halves of the sample. Forward-realistic expectation after the selection
haircut is roughly 20 to 23 percent CAGR at Sharpe near 1.0 to 1.1. The vol-scaled
variants that looked like Sharpe champions are really cash-heavy drawdown dampers once
the risk-free rate is deducted, and the deep networks, though genuinely predictive, do
not survive Indian cash costs and stay research-tier. The moving-average regime filter
roughly halves drawdowns and lifted the stacked controlled book to a reported Sharpe of
2.12, but the audit ranks it the most selection-prone result since the 20-day window was
the best of ten tried and its value rests on two crash episodes. Treat it as promising
and paper-trade it rather than banking the backtest number.

## 6. Year-wise returns, net of costs, percent

| Year | Index TRI | MomLowVol Q | Controlled M | CSMOM Q | Controlled + MA filter |
|---|---|---|---|---|---|
| 2014 | 39.3 | 50.6 | 110.5 | 45.4 | 86.8 |
| 2015 | 0.2 | 26.2 | 28.5 | 19.0 | 18.3 |
| 2016 | 5.1 | 4.1 | 8.4 | -5.7 | 15.8 |
| 2017 | 37.7 | 69.9 | 48.0 | 76.2 | 37.3 |
| 2018 | -2.1 | -7.2 | -11.2 | -19.4 | 1.6 |
| 2019 | 9.0 | 11.4 | 10.4 | 10.5 | 13.1 |
| 2020 | 17.9 | 19.8 | 47.6 | 37.1 | 69.1 |
| 2021 | 31.6 | 73.2 | 77.3 | 76.4 | 31.8 |
| 2022 | 4.2 | 8.7 | 15.8 | -7.0 | 31.8 |
| 2023 | 26.9 | 47.6 | 42.1 | 50.7 | 35.7 |
| 2024 | 16.2 | 49.5 | 36.2 | 43.5 | 28.1 |
| 2025 | 7.8 | -1.1 | -1.8 | -6.2 | 0.7 |
| 2026 H1 | -5.3 | -0.7 | 0.9 | 8.8 | 6.8 |

2025 was the momentum winter everywhere and the strategies roughly matched cash. In the
2026 crash and recovery the momentum books defended well while the index fell.

## 7. Blends, frequency and a forward test

Two later results firm up the case. First, blending the sleeves beats every single
component on Sharpe, because a regime-filtered book that sits in cash for roughly half the
history is genuinely uncorrelated with the always-invested books, so mixing them lowers
volatility more than it lowers return. A fifty-fifty blend of the regime-filtered
controlled book and a concentrated top-25 book returns 30.4 percent at Sharpe 1.62 while
cutting the worst fall to about 22 percent, and a forty-thirty-thirty blend that adds the
two-monthly low-volatility book reaches Sharpe 1.68. Frequency has a sweet spot too: the
low-volatility book is best at two-monthly rebalancing rather than monthly or quarterly,
the concentrated book prefers monthly, and daily rebalancing never survives costs. Second,
a walk-forward test ranked every configuration on past data only at nine yearly cutoffs and
then measured the picks forward. The book that ranked first was the same one every year, the
regime-filtered controlled top-20, and it was positive in eight of the nine following years
including a gain of 12.3 percent in the year the index fell 26.6 percent. The precise
ranking of the also-rans rotates unpredictably, so the lesson is to trust the top of the
distribution rather than a fine-grained order.

## 8. What we would do next

Paper-trade the two equal-weight books and the regime-filtered stack for a quarter per
the runbook, compare live fills against the backtest, keep the futures long-short work
parked and revisit the deep models only with turnover regularization and more history.
Full detail sits in docs/FINAL_REPORT.md, docs/MASTER_TABLE.md and docs/AUDIT.md.
