# The Story: Momentum on Indian Equities

This document is the complete narrative of the project, from the paper that started it to
the book we would actually run. Detailed numbers live in docs/FINAL_REPORT.md and
docs/MASTER_TABLE.md. This is the story with the reasoning attached.

## 1. Where it started

The starting point was Stefan Zohren's Momentum Transformer research from the Oxford-Man
Institute. The papers make three claims. Trend following works better when every position
is scaled to a constant volatility target. Slow trend and fast reversal coexist and can be
blended. A neural network trained directly on a Sharpe ratio objective can learn both the
trend estimation and the position sizing at once. The papers trade about fifty global
futures contracts long and short. Our question was whether any of this survives contact
with what an Indian retail account can actually trade, which means long-only cash
equities, real delivery charges of about 13 basis points per side and a universe that has
to be reconstructed as it existed on each historical day.

## 2. What we built

We assembled daily prices for every stock that was ever a Nifty 500 member since 2014,
including 143 companies that later delisted, and walked a point-in-time membership ledger
so the backtest can only buy stocks that were actually in the index on that day. Every
signal computed at one close is filled at the next close. Every volatility estimate,
feature scaler and validation split uses only past data. Costs are charged on every unit
of turnover including regime switches. On this foundation we implemented the paper's
ladder, which is TSMOM, the Intermediate blends, MACD and the LSTM Deep Momentum Network
with its Sharpe loss, then extended it with cross-sectional rank momentum, a momentum plus
low volatility intersection, a 52-week-high sleeve, a changepoint proxy, a Momentum
Transformer variant, the user's own controlled momentum score, moving average regime
filters, sector rotation and blends. Roughly 450 configurations were tested across about
fifteen agent workstreams.

## 3. Findings, in the order they mattered

First, momentum works in India after costs, and it works best in simple form. The
momentum plus low volatility book at 26.5 percent CAGR net and the controlled momentum
score at 30.1 percent both beat the Nifty 500 total return index by ten or more CAGR
points with comparable drawdowns, and they beat the official Momentum 50 index as well.
Our cross-sectional sleeve correlates 0.92 with that official index, which validates the
whole engine.

Second, frequency matters more than sophistication. Daily rebalancing never wins net of
costs for any sleeve. Weekly suits smooth signals like MACD, monthly suits the score
based book and two-monthly turned out to be the sweet spot for the low volatility book.
The deep learning models are the extreme case: genuinely predictive gross, with the
walk-forward LSTM at a 1.83 gross Sharpe, but they trade so much that Indian delivery
costs erase everything. Only after retraining with the cost penalty inside the loss, or
simply smoothing the signal, do they survive, and even then they trail the simple books.
A disciplined tuning round settled the machine learning question properly. Twenty
configurations were searched using only pre-2023 data and judged on walk-forward windows
the search never touched. Fifteen of the twenty collapsed into disguised always-long
books, and the search's naive winner scored 1.73 on the tuning window then 0.11 on
untouched data, a live demonstration of why promoted backtests need haircuts. The best
attention configuration was stable across seeds at about 1.04 net against the plain
LSTM's 0.98 under the same protocol, so tuning bought a marginal improvement and the
attention block genuinely earns its keep only inside a heavier recipe with longer
sequences and richer features. The decisive test was correlation: the ML sleeve moves
with the simple momentum books at about 0.8, so adding it to the blend dilutes rather
than diversifies, and machine learning therefore earns no allocation in the final book.

Third, protection is where the surprising alpha lives. A fast 20-day moving average
filter on the index, which moves the book to cash in downtrends, roughly halves every
drawdown, and stacking it on the controlled score produced the best risk-adjusted book of
the project at 29.1 percent CAGR with a maximum drawdown of 13.5 percent. In March 2026,
when the index fell 11.4 percent, the filtered books were flat because they had exited in
February. Nothing fully invested escaped that month.

Fourth, the things that did not work are as important as the things that did. Rotating
between strategies based on recent performance failed at every lookback and lost 9
percent in the 2026 whipsaw while the static blends were positive. The winner among
strategies rotates unpredictably from year to year, so owning several engines at once
through a blend beats trying to time between them. Concentration looked like alpha but
was not: the top-25 book's 36.5 percent CAGR came from periods when its filters collapsed
it into three or four names, and a sane minimum-holdings floor returns it to an ordinary
26 percent. Futures long-short is tradeable and cheap but earned a net Sharpe of only 0.5
to 0.7 on real futures prices and lost money in the 2026 half, so it is a diversifier at
best. And backtesting on today's most liquid names instead of the point-in-time universe
inflated momentum results by 9.5 CAGR points on average, which is a measured warning
about most backtests one sees quoted.

Fifth, breadth is worth less than it first appeared. A synthetic point-in-time top-750
universe suggested seven extra CAGR points. The genuinely ex-ante Total Market test built
from archived NSE constituent lists revised that to three to five points on raw momentum
sleeves and nothing on the low volatility book, with no Sharpe improvement anywhere,
because the microcap return is mostly additional volatility. The core book stays on the
Nifty 500.

## 4. Assumptions

| Assumption | Value used | Why and what it misses |
|---|---|---|
| Trading costs | ~13.2 bps per side (Groww delivery statutory charges plus brokerage) | Matches published tariffs. Excludes market impact, which is fine at personal size in top-500 names and optimistic below rank 500. |
| Execution | Signal at close of day t, fill at close of day t+1 | Conservative one-day lag. Real fills near the open will differ slightly; the paper-trading phase measures this. |
| Universe | Point-in-time Nifty 500 membership, 1,038 historical members | Externally validated against nine archived NSE lists at 99.2 percent agreement or better in the backtest window. |
| Risk-free rate | Zero in engine Sharpe, 6.5 percent in the excess Sharpe corrections | Engine numbers flatter low-volatility books; the audit's excess figures are the honest comparison basis. |
| Taxes | Crude overlay of 20 percent on positive annual returns where shown | Overstates the drag for quarterly books whose winners age into long-term treatment. |
| Selection discipline | Best of ~450 configs promoted | An honest 0.2 to 0.35 Sharpe haircut applies to every promoted number. |
| Sample | February 2014 to July 2026 | Predominantly a bull market with two crashes. The drawdowns in the tables are real and will recur. |

## 5. Validation

The project was validated six independent ways. An adversarial audit of every module
found no lookahead and no survivorship leak, confirmed that delisting exits happen at
real prices with sale costs charged, and identified the two framing corrections now
carried in all documents, namely the risk-free adjustment and the selection haircut. The
cross-sectional sleeve's 0.92 correlation with the official Momentum 50 index confirmed
the engine reproduces a real-world product. The survivorship experiment measured, rather
than assumed, what a biased universe does to results. A fiscal-year walk-forward froze
strategy selection at nine successive April firsts and found the frozen first choice was
positive in eight of nine forward years, including a gain of 12.3 percent in the COVID
year while the index lost 26.6 percent. The membership ledger was cross-checked against
nine independently archived NSE lists. And the sole genuinely out-of-sample window, the
first half of 2026, played out as the design intended, with the filtered books flat
through the crash and cross-sectional momentum leading the recovery at plus 12.3 percent
year to date against the index at minus 5.3.

## 6. Conclusion

The best single book is the controlled momentum score, top 20 names monthly, gated by a
20-day moving average filter on the index. It printed 29.1 percent CAGR net at a 2.12
Sharpe with a 13.5 percent maximum drawdown, was the frozen first pick at every
walk-forward cutoff and finished the 2026 half up 6.8 percent. The best aggressive
variant is a 50/50 blend of that book with the concentrated top-25 momentum book, at 30.4
percent CAGR with drawdowns cut by a third relative to concentration alone. The best 2026
performer specifically was plain cross-sectional momentum, weekly, at plus 12.3 percent.
After the audit's haircut the forward-realistic expectation for the core book is 20 to 24
percent CAGR at a Sharpe near 1.5, which is roughly double the index return at a third of
its drawdown. The one step that remains between these numbers and real money is a quarter
of paper trading against live fills, as specified in docs/RUNBOOK.md. Every number in
this story can be regenerated from the code and data in this repository.
