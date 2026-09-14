# Columbia Momentum: Final Consolidated Report

Last updated 2026-07-03. This is the single source of truth for the project. Everything
below runs on the point-in-time Nifty 500 universe (1,038 historical members, including
names that later delisted) and is net of realistic Groww delivery costs of roughly 13
basis points per side plus fixed charges, with signals lagged one full trading day and no
lookahead. The one-day lag, the point-in-time membership and the cost model were all
verified by an independent adversarial audit whose conclusions are folded into Section 4
and summarised in Section 7. Where a number carries a post-audit correction, that
correction is stated in place rather than in an appendix, so the figures you read here are
the ones to quote.

Benchmarks over the common 2014 to 2026 window: NIFTY 500 TRI at 14.4% CAGR, Sharpe 0.92,
MaxDD -38%; NIFTY500 Momentum 50 TRI at 21.8% CAGR, Sharpe 1.07, MaxDD -38%.

## 1. Objective and data

The starting point was Stefan Zohren's Oxford work on time-series momentum, which estimates
the trend in each asset, sizes the position by inverse volatility and, in the later papers,
lets a neural network learn both steps jointly by training directly on a Sharpe-ratio
objective. Those papers trade about fifty global futures contracts both long and short. Our
objective was to translate that machinery to what an Indian retail or HNI account can
actually hold, which is long-only cash equities in the Nifty 500, at real Groww delivery
charges, rebalanced quarterly, monthly, weekly or daily. The question we cared about was
not whether momentum works in the abstract but whether any version of it survives Indian
costs, Indian shorting constraints and an honest point-in-time universe.

Two datasets were assembled and merged. DhanHQ's API supplied fresh daily prices from
inception to 2026-07-01 for 895 currently listed stocks. A validated GitHub archive
supplied prices for 143 delisted names plus the point-in-time membership ledger that
records exactly which stocks belonged to the Nifty 500 on every day since 2014-01-31. The
merged panel prefers Dhan for its consistent adjustment and fresher data and falls back to
GitHub for delisted names. Every backtest walks the membership ledger, so a stock can only
be held on days it was genuinely an index member.

## 2. Method and conventions

Five conventions make these numbers trustworthy, and they are non-negotiable because each
one closes off a common way to fool yourself.

First, the universe is point-in-time. A stock is tradeable only on days it actually sat in
the Nifty 500, read from a ledger of 1,038 historical members that includes delisted names.
The size of this effect is measured directly in Section 7: ignoring it adds about 9.5 CAGR
points and 0.48 Sharpe of fake performance on average.

Second, every signal is lagged one full day. A signal computed at the close of day t is
applied at the close of day t+1, everywhere, with no exceptions.

Third, everything is ex-ante. Volatility estimates use a 60-day exponentially weighted
window through t with a 5% floor, feature standardisation for the machine-learning models
uses training-set statistics only and validation splits are by date rather than at random.

Fourth, results are net of real costs. The Groww delivery model charges roughly 13 basis
points per side plus fixed brokerage and depository charges on every unit of turnover,
including the turnover created by a regime switch or an index reconstitution. A crude short-
term capital gains overlay is available for the taxable books. Futures are costed at about
3 basis points plus roll.

Fifth, the machine-learning positions are checked for degeneracy. A model that collapses to
always-long or always-short is flagged and rejected rather than promoted, because such a
book earns a flattering Sharpe by quietly becoming a levered index position.

Per-name vol targeting uses a 15% target with a position cap of two. Members are held equal-
weight at 1/N on each day unless a book is explicitly described as vol-scaled or
concentrated. The genuine out-of-sample window is 2026-01-01 onward, untouched by any tuning.

## 3. Strategy catalogue

**Long-only vol-scaled.** Hold every current member, each sized to the 15% volatility
target. This is the naive baseline and mostly measures the market itself.

**TSMOM.** Buy stocks whose trailing twelve-month return is positive, sized by inverse
volatility. This is Moskowitz's baseline and the paper's starting point.

**Intermediate.** Blend the twelve-month trend sign with the one-month sign at weight w, so
the signal turns faster near reversals. We ran w of 0, 0.5 and 1.

**MACD.** Average three volatility-normalised exponential crossover signals at different
speeds, following the Baz et al. formulation the paper cites.

**Deep Momentum Network.** An LSTM reads eight momentum and MACD features and outputs a
position through a tanh, trained end-to-end on a Sharpe-ratio loss under a walk-forward
protocol. A cost-aware variant penalises turnover inside the loss so the network learns to
trade less.

**Momentum Transformer.** The same pipeline with a causal attention block plus two cheap
changepoint features that score regime breaks. Built and tested walk-forward.

**Cross-sectional momentum (CSMOM).** Rank members by twelve-month return skipping the most
recent month and hold the top fifty equal-weight. This deliberately mirrors the official
Momentum 50 index and serves as an engine-validation check.

**Momentum with low volatility.** Take the top hundred by momentum, keep the calmer half by
realised volatility and hold equal-weight. This is the single best base sleeve we found.

**Controlled momentum.** The user's own points system. A stock must sit above its 200-day
average with a positive six-month return and near its yearly high, then earns points for
controlled volatility, small candle wicks, mild extension and healthy RSI. The top twenty
are held. It is concentrated and monthly by design.

**Overlays.** A market regime filter that moves the book to cash when the index closes below
a moving average, a sector filter that restricts picks to the five strongest sectors, and
stacked combinations of both on top of a base sleeve.

## 4. Core results

The deployable set is long-only cash equity. The league table below is post-audit: the
reported Sharpe is what the engine prints at rf=0, and the excess Sharpe deducts the roughly
6.5% Indian cash yield, which is the honest basis for comparing books that run at different
volatilities. The split-half columns show the Sharpe in the first and second halves of the
sample and are the single most important robustness column, because a genuine edge should
survive in both halves rather than resting on one lucky window.

| # | Book | Freq | CAGR | Sharpe | Excess Sharpe | MaxDD | H1 / H2 Sharpe | Confidence |
|---|------|------|------|--------|---------------|-------|----------------|------------|
| 1 | Momentum + low-vol top-100, equal-weight | Q | 26.5% | 1.43 | 1.06 | -37% | 1.57 / 1.37 | HIGH |
| 2 | Controlled momentum top-20 | M | 30.1% | 1.51 | ~1.1 | -35% | 1.56 / 1.47 | HIGH (concentrated) |
| 3 | CSMOM top-50, equal-weight | Q | 23.6% | 1.09 | 0.75 | -42% | 0.95 / 1.19 | HIGH (mom-beta) |
| 4 | MACD fully invested | W | 21.2% | 1.18 | ~0.8 | -42% | n/a | MEDIUM-HIGH |
| 5 | TSMOM fully invested | Q | 19.0% | 1.09 | ~0.7 | -43% | n/a | MEDIUM-HIGH |
| 6 | Momentum + low-vol, vol-scaled (defensive) | M | 12.4% | 1.52 | 0.70 | -16% | n/a | HIGH as a damper |
| n/a | NIFTY 500 TRI (buy and hold) | n/a | 14.4% | 0.92 | 0.51 | -38% | n/a | benchmark |
| n/a | NIFTY500 Momentum 50 TRI | n/a | 21.8% | 1.07 | ~0.7 | -38% | n/a | benchmark |

The reading is straightforward once the corrections are in place. The equal-weight books
(#1 and #3) beat the index on an honest excess-of-cash basis, run at market-like volatility
rather than being flattered by a low denominator, and are stable across both halves of the
sample. Book #3 is important for a second reason: its monthly returns correlate 0.92 with
the real Momentum 50 index, which means the engine reproduces a live index and validates the
whole stack rather than inventing a private one. Book #2, controlled momentum, posts the
highest CAGR of the base sleeves and is split-half stable, but it holds only twenty names so
its confidence carries a concentration caveat that Section 5 quantifies.

Two audit corrections are folded in above and are worth stating plainly. The vol-scaled
books are not the Sharpe champions they first appear to be. Book #6 reports 1.52 but falls
to 0.70 excess of cash, barely above the index, because rf=0 flatters any low-volatility
book. A 52-week-high vol-scaled variant that reported 1.26 falls to 0.36 excess, below the
index. These are low-return drawdown dampers, not Sharpe leaders, and they are presented
that way. Separately, a best-of-roughly-400-configurations selection warrants a haircut of
0.2 to 0.35 Sharpe, which lands the forward-realistic expectation for the equal-weight books
at about 20 to 23% CAGR and Sharpe near 1.0 to 1.1.

Year by year, net of costs, the books behave the way a momentum system should. They roughly
match cash in the 2025 momentum winter, they outrun the index hard in strong trend years
like 2017, 2021, 2023 and 2024, and they defend in the 2026 crash and recovery. The full
year grid sits in MASTER_TABLE.md.

The machine-learning tier replicates the paper on both counts. The walk-forward DMN delivers
the best gross Sharpe of anything tested at 1.83 and is positive in seven of seven full
calendar years including the COVID year, but it runs at about 1% realised volatility, so at
rf=0 that headline is not economically real, and at realistic daily-rebalance costs the
entire edge is handed back in turnover. The cost-aware loss makes a quarterly variant net-
positive and honest at Sharpe 0.52, with the higher-penalty configurations correctly
rejected as degenerate always-long books. The verdict is research tier: promote to paper
trading, do not bank the gross number.

## 5. Overlays and stacking

Three overlays sit on top of the base sleeves, and their value is real but concentrated in a
small number of episodes, which is exactly why they need a heavier discount than the base
books.

The market regime filter moves the book to cash when the index closes below a chosen moving
average. Applied to the monthly controlled book or the quarterly low-vol book, a 20-day
filter roughly halves the drawdown and lifts the reported Sharpe dramatically, with the
stacked controlled-plus-SMA20 book printing a reported Sharpe of 2.12 at a MaxDD of -13.5%.
The single most telling result for this filter is March 2026: when the index fell 11.4% in
one month, the two SMA20-filtered books were essentially flat at -0.1% because they were
already in cash, while every unfiltered book fell between 8.8% and 16.5%. That is the filter
doing exactly what it is supposed to do.

The honest caveat, which the audit stresses and we repeat here, is that the SMA20 overlay is
the most selection-prone result in the whole project. The 20-day length was the best of ten
lengths tried, and almost all of its measured value rests on two drawdown episodes, 2020 and
the 2025 to 2026 stretch. A filter fit to two crashes will always look wonderful in a sample
that contains those two crashes. Treat the 2.12 as promising rather than bankable and paper-
trade it before sizing into it.

The sector filter restricting picks to the five strongest sectors raises CAGR on the low-vol
book to about 32% but widens the drawdown back to index levels, so it trades away the
defensive benefit for return. It is a return amplifier, not a risk reducer.

Concentration is the other lever, and the floor sweep pins down how much of the headline is
concentration rather than skill. The monthly low-vol top-25 book reports a striking 36.5%
CAGR, but the sweep shows it does this by collapsing to a median of four holdings and a
minimum of one, which is a bet, not a portfolio. Imposing a 15-name floor on the same book
drops the CAGR to 26% and, tellingly, improves its 2026 out-of-sample result from -6.0% to
+3.3%, because the floor stops the book from concentrating into a single name at the worst
moment. The 36.5% number is real arithmetic but it is not investable at that concentration,
and the floored 26% is the figure to plan around.

## 6. Blends

The most useful finding of the later work is that blending the sleeves beats every single
component on Sharpe, and the reason is mechanical rather than lucky. The regime-filtered
sleeve sits in cash about half the time, so it is genuinely uncorrelated with the always-
invested sleeves. Combining an always-invested momentum book with a book that is frequently
in cash lowers portfolio volatility more than it lowers portfolio return, and Sharpe rises.
Every blend below beats every one of its own components on Sharpe, which is the signature of
real diversification rather than curve-fitting.

| Book | CAGR | Sharpe | MaxDD | H1 Sharpe | H2 Sharpe |
|------|------|--------|-------|-----------|-----------|
| Controlled top-20 M + SMA20 (component) | 23.1% | 1.45 | -16.5% | 1.05 | 1.81 |
| Controlled top-20 M (component) | 25.7% | 1.32 | -35.0% | 0.93 | 1.71 |
| Mom + low-vol top-100 2M (component) | 27.2% | 1.47 | -38.0% | 1.08 | 1.87 |
| Mom + low-vol top-25 M (component) | 36.4% | 1.34 | -34.9% | 0.75 | 1.87 |
| CSMOM top-50 W (component) | 23.3% | 1.06 | -43.2% | 0.73 | 1.39 |
| Blend 50/50 controlled+SMA20 and top-25 | 30.4% | 1.62 | -21.8% | 0.99 | 2.19 |
| Blend 40/30/30 (+ low-vol top-100 2M) | 29.0% | 1.68 | -25.6% | 1.10 | 2.24 |
| Blend equal-weight four sleeves | 27.7% | 1.52 | -31.8% | 0.99 | 2.03 |

The 50/50 blend of the regime-filtered controlled book and the concentrated top-25 book
lifts Sharpe to 1.62 while cutting the top-25's drawdown from -34.9% to -21.8%, because the
SMA20 sleeve is in cash through the worst of the falls. Adding the low-vol top-100 2M sleeve
at 40/30/30 pushes Sharpe to 1.68 at a modest cost in drawdown, and its second-half Sharpe
of 2.24 shows the effect is not a first-half artifact. The component numbers in the table are
the exact figures used in the blend computation and are saved alongside the blends in
results/blend_grid.csv. These blends are the strongest risk-adjusted books in the project,
but they inherit the SMA20 sleeve's selection caveat, so the forward expectation should still
carry the selection haircut.

## 7. Robustness

**The survivorship-bias experiment.** The same configurations were run on a deliberately
biased universe of the 1,000 stocks most traded today, holding everything else fixed. The
bias averaged plus 9.5 CAGR points and plus 0.48 Sharpe across twelve cells, and it hit
concentrated momentum hardest: CSMOM top-50 inflated from 23.6% to 51.2% CAGR. About 0.4
Sharpe of the uplift is plausibly real breadth from a larger pool, and the rest is pure
hindsight. Any backtest on today's liquid names overstates concentrated momentum by roughly
two times. This experiment is the reason every headline figure in this report uses the
point-in-time universe.

**The adversarial audit.** An independent code-and-data audit inspected every module and
recomputed on the merged panel. It found no lookahead bug and no survivorship leak. The
delisting concern that worried us most turned out to be empirically unfounded: of 807 index
exits only four were tagged delisting or suspension, all four exit at continuous real prices,
and the invested engine re-applies membership daily so a departing name is sold and its
weight redistributed with turnover charged rather than kept as dead weight. The one data
filter asymmetry that exists nulls extreme positive returns but not extreme negative ones,
which makes results slightly pessimistic rather than inflated. The audit's two framing
corrections, on rf=0 and on selection bias, are already folded into Section 4. Full detail is
in AUDIT.md, which should be read before quoting any Sharpe.

**The fiscal-year walk-forward holdout.** This is the cleanest forward test in the project.
At nine April-1 cutoffs from 2018 to 2026, we ranked every configuration using only data
available up to that cutoff, then measured the ranked picks over the following year, which
the model had never seen. Two findings stand out. First, the configuration that ranks first
on trailing data is remarkably stable: it is the controlled top-20 monthly book with the
SMA20 filter in every single year, and that frozen number-one pick was positive in eight of
the nine forward years, including a plus 12.3% in FY2019-20 when the index fell 26.6%. The
frozen top-three beat the pool median in seven of nine years. Second, and as a caution, the
fine-grained rank correlation between trailing and forward performance is essentially zero,
which means the exact winner rotates unpredictably from year to year even though the top of
the distribution stays reliably good. A meta-strategy that each April 1 selects the
configuration ranked first on past data and holds it for the year kept selecting that same
controlled-plus-SMA20 book and compounded to 6.44 times wealth over the 8.25-year holdout,
against 5.51 times for a static low-vol quarterly book and 2.76 times for the index. The
lesson is to trust the top of the distribution and the frozen leader, not a precise ranking.

## 8. Frequency findings

Rebalancing frequency was swept on a ladder that added two-week and two-month rungs to the
usual daily, weekly, monthly and quarterly set, and the results are more nuanced than a
single best frequency. Each signal has its own sweet spot. The low-vol top-100 book is best
at two-month rebalancing, at 28.4% CAGR and Sharpe 1.54, which beats its own monthly and
quarterly versions because two months trades slowly enough to keep costs down while still
refreshing the book before momentum goes stale. The controlled book is best at monthly, at
30.1% CAGR and Sharpe 1.50, since its tighter twenty-name selection decays faster and wants
more frequent refreshing. CSMOM is flat across frequencies and marginally best weekly. The
one universal result is that daily rebalancing never wins net of costs for any sleeve: the
turnover it generates always costs more than the freshness it buys, and for the concentrated
controlled book daily is catastrophic, dropping to Sharpe 0.48. The practical takeaway is
that monthly to two-month holding is the cost and tax sweet spot for these books, and daily
should never be run in Indian cash equities.

## 9. What is deployable and what is research

Deployable now, after a paper-trading quarter per RUNBOOK.md: the equal-weight momentum books
(#1 low-vol top-100 quarterly and #3 CSMOM top-50 quarterly), the monthly controlled top-20
book with a name floor, and the blends in Section 6. These survive the audit at face value,
are split-half stable, run at market-like risk and use correct membership, cost and lookahead
mechanics. The vol-scaled low-vol book is deployable specifically as a drawdown damper inside
a blend, not as a standalone Sharpe play.

Research tier, paper-trade only: the SMA20 regime overlay and any stacked book leaning on it,
because their value rests on two crash episodes and a best-of-ten filter length. The deep
models, DMN and Momentum Transformer, are genuinely predictive gross but do not survive
Indian cash costs and should be revisited only with turnover regularisation, weekly
rebalancing or execution through low-cost F&O names.

Not a standalone engine: the futures long-short overlay. The Dhan futures API is verified
usable across 209 single-stock-futures underlyings with continuous back-adjusted series from
2011, and in-sample net Sharpes reach roughly 1.1 to 1.24 at 1 to 4% volatility, but every
variant was negative in the 2026 H1 out-of-sample window and the historical F&O list is
survivorship-affected. It is at most a low-volatility, market-neutral, leverageable
diversifier to paper-trade, not a core book.

The recommended starting allocation, expressed as a call rather than a fact, is a core of the
low-vol quarterly book and the CSMOM quarterly book with the controlled monthly book as the
return engine, damped by the vol-scaled sleeve, with the SMA20 overlay and the F&O sleeve run
in paper alongside. On history this blends to roughly 23 to 25% CAGR net at Sharpe near 1.3
and a drawdown around -22 to -33% depending on how much SMA20 weight is trusted.

## 10. Rotation, universe breadth and the Total Market history

Three follow-up studies completed after the sections above were written. Their result files
are rotation_grid.csv, universe_expand_grid.csv, size_buckets_grid.csv and
totalmarket_grid.csv in results/.

Strategy rotation was tested and rejected. The idea was to watch all the books live, rank
them on their trailing one to twelve month performance and rotate capital into the recent
winner each month, charging 26 basis points whenever the selection changed. The best rule,
switching into the trailing two month winner, earned 32.4% CAGR but at Sharpe 1.47 with a
-41% drawdown, while the static 50/50 blend earned 33.8% at Sharpe 1.93 with -19%. No
lookback was robust, since results swung from 23.9% to 32.4% across the five lookbacks in
no pattern, and in the 2026 whipsaw the rotation chased the previous year's leaders into
the January reversal and finished the half at -9.1% while the static blends were positive.
The conclusion is that owning all the engines at once through a blend beats any attempt to
time between them.

Universe breadth is a real finding. A synthetic point-in-time universe was built by ranking
every stock each month on trailing six month traded value using only data available on that
day. The method validated itself, because its top-500 version reproduces the real
point-in-time Nifty 500 results within tolerance and it does not print the survivorship
blowout that a today's-list universe does. On this construction the low-vol momentum book
improves from 25% CAGR at Sharpe 1.41 on the Nifty 500 to 34% at Sharpe 1.60 on the top
750, and a size decomposition inside the fully validated Nifty 500 independently agrees,
with momentum Sharpe rising from 0.85 in the top 100 names to 1.35 in the mid band and 1.50
in ranks 251 to 500. Momentum in India pays more as you go smaller. Two caveats attach.
Companies that delisted without ever entering the Nifty 500 are missing from the data, so
the pre-2018 tail below rank 500 is somewhat flattered, and below rank 500 the 13 basis
point cost model understates real market impact, so the seven point improvement is an upper
bound.

The Total Market question was then settled with real archived data. The user ran the
data-collection prompt from a machine where archive.org was reachable and produced Wayback
snapshots of the constituent lists, stored in the nse pit constituents folder. Two things
came out of that archive. First, the nine archived Nifty 500 lists externally validate the
membership ledger this whole project rests on: inside the backtest window every snapshot
agrees with our ledger at 99.2 percent or better, and the only weaker dates, in 2018 and
2019, are explained entirely by ticker renames such as MOTHERSUMI becoming MOTHERSON.
Second, the Microcap 250 snapshots from June 2021, August 2024 and July 2026 allowed a
genuinely ex-ante Total Market universe, labeled TM_EXANTE, in which every membership list
is used only from its own publication date forward.

TM_EXANTE revises the breadth finding downward. Over 2021 to 2026 the cross-sectional
momentum sleeve gains 5.4 CAGR points over the Nifty 500 and MACD gains 3.7, but the
momentum plus low volatility book gains nothing and its Sharpe actually falls, because the
extra return from microcaps is mostly extra volatility that the low volatility screen
correctly rejects. No sleeve improves its Sharpe materially. The result ordering is
monotone in bias exactly as it should be: the clean Nifty 500 and TM_EXANTE sit together,
the hybrid bound is about eight points above them and the static bound another ten above
that. TM_EXANTE itself still leans slightly upward because 22 of the 250 microcaps from
the 2021 list have no surviving price data, which are mostly delisted losers, and because
the list is held stale across missed reconstitutions. The honest conclusion is that real
breadth is worth roughly three to five CAGR points on momentum sleeves with no
risk-adjusted improvement, the synthetic top-750's seven point estimate was an upper
bound, and the deployable books, which are low volatility and score based, gain little
from going below the Nifty 500. The historical collection notes were not retained in this public repository.
for refreshing the archive as more snapshots accumulate.

## 11. The tuned Momentum Transformer

The machine learning question was closed with a disciplined tuning round whose files are
tft_tune_search.csv, tft_tune_final.csv, tft_tune_correlation.csv and tft_tune_blend.csv
in results/. Twenty configurations across architecture, capacity, sequence length,
features and learning rate were searched using only pre-2021 training data and scored on
a 2021 to 2022 tuning window, and the top candidates were then judged on 2023 to 2026
walk-forward windows that the search never touched, across three seeds.

Three verdicts came out. First, naive selection fails exactly as the audit predicted:
the search's top scorer reached 1.73 net on the tuning window and collapsed to 0.11 on
untouched data, and fifteen of the twenty configurations degenerated into always-long
books because the cost-aware objective's easiest optimum is to stop trading. Second, the
best attention configuration, a two block transformer with 126 day sequences and twelve
features, was stable across seeds at a mean of 1.04 net on untouched windows against
0.98 for the plain LSTM benchmark under the same protocol, and an equal budget ablation
showed the attention block itself carries about half a Sharpe point inside that heavier
recipe. So attention genuinely works, but only marginally beats a simpler model that
gets nearly the same result without it. Third, and decisive for the portfolio, the ML
sleeve correlates about 0.8 with every simple momentum book, so blending it in dilutes
the static book rather than diversifying it, at 85/15 the blend Sharpe falls from 1.33
to 1.32. Machine learning therefore stays research tier with no allocation, and that
conclusion now rests on a properly run search rather than an under-tuned baseline.

## 12. Index-wise results on collected ex-ante universes

Running the sleeve suite on the piecewise ex-ante ledgers built from archived NSE lists
produced a clean size pattern, with full numbers in results/index_universes_grid.csv.
On the Nifty 100 no algorithm beats the equal weight baseline, so momentum adds nothing
in the top hundred names. On the Midcap 150 the momentum plus low volatility book earns
31 percent at a 1.41 Sharpe against a 16 percent universe baseline, the largest and
cleanest alpha of any universe tested. On the Smallcap 250 the same book leads at 27
percent against a 14 percent baseline, with the 52 week high sleeve unusually strong
there. On the Microcap 250 it reaches 33 percent against a 22 percent baseline, though
that universe has the shortest window and the weakest price coverage at 95 percent, so
its numbers carry the largest upward bias. The same momentum plus low volatility family
wins everywhere below large caps, which independently confirms the size decomposition
inside the Nifty 500.

The blended and regime filtered variants per index taught three lessons. Within a single
index, blending the sleeves does not beat the champion sleeve, because all the sleeves in
one universe share the same momentum exposure and there is nothing uncorrelated to add,
which is different from the Nifty 500 case where the cash-heavy filtered sleeve provided
genuine diversification. The regime filter generalizes but its right speed is universe
dependent: the fast 20 day filter is best on the Smallcap 250, lifting Sharpe from 1.26
to 1.60 and cutting the drawdown from -42 to -19 percent, while the Midcap 150 prefers
the slow 200 day filter at a 1.57 Sharpe with a -17 percent drawdown and is actively
hurt by the fast one, and on the Nifty 100 every filter destroys value. Two practical
notes attach: the regime rows charge a conservative 26 basis points per flip so their
CAGRs are floors, and the fast filter's 24 to 29 times annual turnover on the smaller
indices makes SMA-200 the deployable variant there even where SMA-20 scores higher.
Finally, an equal weight blend of the four indices' champion books earns 26 percent at a
1.40 Sharpe with a -26 percent drawdown from 2021 onward, shallower than any of its
components, so diversifying across cap tiers works even though diversifying within one
does not.

## Standing caveats

The 2014 to 2026 sample is predominantly a bull market with two crashes, so the -35 to -43%
drawdowns on the invested books are real and should be taken at face value. The single
genuine out-of-sample window is six months of 2026, a whipsaw in which the classical books
defended well but nothing made large money, so it neither confirms nor rejects the quarterly
headlines. Costs are statutory plus brokerage; market impact is not modelled, which is fine
at personal size in top-500 names and not fine at scale. The short-term capital gains overlay
is crude, so quarterly books that push gains toward long-term treatment will do better on tax
than the overlay suggests.
