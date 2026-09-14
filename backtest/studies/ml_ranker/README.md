# ml_ranker — cross-sectional learning-to-rank on the PIT Nifty 500

Ranks ~460 stocks against each other every month with a gradient-boosted model,
buys the top 20 equal-weighted, and asks whether that beats sorting on a single
momentum feature.

**Short answer: it ranks better and earns less.** IC 0.057 (t = 5.76, positive
in all ten blind years) against 0.044 for plain 12-1 momentum — but 21.37% CAGR
against the feature's 24.75%, because it turns over 9.9× a year instead of 3.9×.
Full write-up, including the per-year and per-seed breakdowns, in
[`results/reports/ML_RANKER_REPORT.md`](../../../results/reports/ML_RANKER_REPORT.md).

```bash
python3 tests.py    # 40 leakage/contract pins, ~11s
python3 run.py      # the study, ~3-8 min CPU
```

## Layout

```
data.py         panel + universe (wraps wf_ram15's loaders, same PIT source)
features.py     19 causal raw features -> 38 within-date model inputs; the label
model.py        expanding walk-forward, annual retrain, label-end purging
portfolio.py    score book -> top-20 book through run_portfolio_backtest
diagnostics.py  IC, IC decay, decile spread, permutation importance, pick profile
run.py          the orchestrator; writes outputs/ and backtest/outputs/wf_ml_ranker/
tests.py        the pins
```

## The three things that make it honest

Each is a test, not a convention (`tests.py`, 40/40):

1. **Features are causal.** Rebuilt on a panel truncated 18 months early, every
   one of the 19 matches the full build over the overlap to *exactly* 0.0.
2. **Standardisation is within-date only.** Corrupting all other dates by
   `×1000 + 7` leaves a given date's 38 inputs bit-identical. No scaler spans
   time, so no test-period statistic can reach a training row.
3. **Folds purge on the label's end date.** A sample dated 2016-12-09 knows
   returns into January 2017, so it is dropped from the fold that tests 2017 —
   cutting on the sample's own date instead would leak the answer.

Plus: predictions carry the last date their training labels could observe, and
that is checked with a strict inequality on every weight-function call.

## Protocol

Identical to the walk-forward leaderboard, so the comparisons are like-for-like:
PIT Nifty 500 with ≥ ₹1 cr/63d turnover, Groww itemised costs + 5 bps slippage,
₹10 lakh capital, monthly rebalance, decided at a close and executed at the next,
blind 2017-01-02 → 2026-07-24 with ten annual retrains from a 2014 start.

Training uses weekly cross-sections (4× the data, overlapping labels); trading is
monthly. 327,510 stock-dates, 38 features, 3 seeds.
