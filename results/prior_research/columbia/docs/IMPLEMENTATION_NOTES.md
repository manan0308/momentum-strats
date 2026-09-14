# Applying the Momentum Transformer paper to Indian (Nifty) stocks: point of view

Source: Stefan Zohren, "The Momentum Transformer: An Intelligent and Interpretable
Deep Learning Trading Strategy" (Columbia–Bloomberg talk, Sep 2022). Underlying papers:
Deep Momentum Networks [1904.04912], DMN + Changepoints [2105.13727], Momentum
Transformer [2112.08534].

## 1. What the paper actually does

The ladder of strategies, each building on the last:

1. **TSMOM (Moskowitz)**: position = sign of trailing 12-month return, per asset,
   scaled by sigma_tgt / sigma_i (ex-ante vol). Univariate "follow the winner".
2. **Intermediate (Garg et al.)**: blend slow (252d) and fast (21d) momentum signs:
   X = (1-w)·sgn(r252) + w·sgn(r21). Handles momentum turning points better.
3. **MACD (Baz et al.)**: vol-normalized trend indicator averaged over three
   timescale pairs (8,24), (16,48), (32,96), passed through a response curve
   phi(z) = z·exp(-z²/4)/0.89.
4. **Deep Momentum Network (DMN)**: LSTM that maps normalized multi-horizon
   returns + MACD features directly to a position in (-1,1) via tanh, trained
   end-to-end on a **Sharpe-ratio loss** (not prediction error). Key insight:
   learn trend estimation and position sizing jointly. Learns to blend slow
   momentum with fast mean reversion.
5. **DMN + Changepoint Detection**: GP-based online CPD features (changepoint
   location and severity) let the LSTM switch regimes faster.
6. **Momentum Transformer**: Decoder-only Temporal Fusion Transformer replaces
   the LSTM; attention segments history into regimes, robust in crises (COVID).

Crucially, the whole framework rests on **volatility scaling** (Kim et al.): every
asset is levered to the same target vol, and the Sharpe loss consumes vol-scaled
returns.

## 2. Key differences translating from their setting to Nifty single stocks

The paper trades ~50 **liquid ratio-adjusted futures** (commodities, FX, rates,
equity indices). Nifty 500/1000 single stocks are a different animal:

- **Shorting is hard.** Their book is symmetric long/short. In India, single-stock
  shorting is only practical intraday or via the ~180-200 F&O names (with margin,
  lot sizes, roll costs). Realistic adaptations: (a) run signals long-only
  (clip X at 0), (b) long-short only within the F&O subset, or (c) treat the
  short side as "go to cash". We backtest the raw paper strategy first
  (long-short, as science), and note the long-only variant is the deployable one.
- **Single stocks ≠ futures.** Stock returns carry beta; ~500 stocks trending
  together is mostly one market factor. TSMOM on stocks partially becomes a
  levered market-timing strategy. Cross-sectional dispersion helps, but expect
  higher correlation across "assets" than their futures book.
- **Survivorship bias is the #1 killer.** A momentum backtest on today's
  constituents flatters returns badly (winners survived). We use the
  point-in-time Nifty 500 membership ledger (2014-2026), a stock only enters
  the portfolio on days it was actually an index member.
- **Costs are brutal for daily rebalancing.** STT (0.1% delivery), stamp duty,
  impact. The paper's own table shows LSTM DMN Sharpe dies at ~3-4bps cost in
  futures. For Indian cash equities, daily-rebalanced DMN needs turnover
  regularization or weekly/monthly rebalancing. We report 0bps and 15bps.
- **Corporate actions.** Splits/bonuses are frequent; unadjusted prices create
  fake momentum signals. Data must be ratio-adjusted consistently (Dhan charts
  data is adjusted; the GitHub dataset was validated for this).
- **Universe.** "Nifty 1000/1500" doesn't exist as an index; practical universes
  are Nifty 500 (investable, this dataset) or Nifty Total Market (750). Below
  the top 500, liquidity makes vol-scaled positions fictional. We run the full
  PIT Nifty 500 (~1038 historical members).

## 3. How we implement it here

- **Data**: two sources. (a) `historical data from github`, validated PIT
  Nifty 500 package, daily prices 2010→2026-04-24, membership intervals from
  2014-01-31; (b) `dhan data`, fresh pull of the same universe from DhanHQ v2
  `/charts/historical` to 2026-07-01. Merged panel prefers Dhan (consistent
  adjustment, fresher), falls back to GitHub for delisted names.
- **No-lookahead rules**: every signal at t uses data ≤ close of t; positions are
  shifted +1 day before being applied to returns; ex-ante vol is EWM (span 60)
  through t; DMN feature standardization uses training-set stats only;
  train/validation split is by date, never random; OOS = 2026-01-01 onward,
  strictly untouched by any tuning.
- **Strategies backtested**: Long-Only, TSMOM, Intermediate (w=0, 0.5, 1), MACD,
  LSTM DMN (Sharpe loss). Each vol-scaled to 15% per asset, equal-weighted
  across the active PIT universe (1/N_t), with and without 15bps costs.
- **DMN walk-forward**: expanding window (train <2019 → test 19-20, <2021 →
  21-22, <2023 → 23-24, <2025 → 25-26), mirroring the paper's 5-year expanding
  protocol at 2-year granularity.
- **Not implemented (deliberately)**: GP changepoint features (the online GP fit
  per stock per day is compute-heavy, worth it only after the plain DMN proves
  out on this universe) and the full Momentum Transformer (small marginal gain
  vs. engineering cost at this stage; the paper itself shows the LSTM DMN
  captures most of the lift over classical).

## 4. What I expect to find (prior, written before results)

- Long-only vol-scaled will look strong in absolute return (India 2014-2026 was
  a bull market) but with meaningful drawdowns (2020).
- TSMOM long-short on single stocks: positive but modest Sharpe gross, badly
  hurt by costs; the short side drags in a rising market.
- MACD: similar or slightly better risk-adjusted than TSMOM (as in the paper).
- DMN: likely to beat classical gross Sharpe in-sample and walk-forward, with
  much higher turnover, costs decide whether it survives. Its fast-reversion
  behavior may work well in India's high-retail-noise microstructure.
- 2026 OOS (Jan-Jun) is only ~6 months, treat it as a sanity check, not proof.
