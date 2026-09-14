# Constrained anchored-residual ML challenger

This study is the canonical rerun of the repository's small tabular asset-mix
models on the G15 clean Top-1000 momentum-low-volatility equity sleeve.
It is a research-selected challenger, never an untouched holdout result.

The book begins at 60% equity / 40% gold. Once a year an expanding-window model
is trained only on labels which closed before that test year. It makes monthly
decisions, executes one session later, and may move at most 10 percentage points
away from the anchor. A one-year label embargo separates training from test.
Turnover is charged at 10 bps one way and stressed at 50 bps.

The primary model is fixed as ridge. Logistic regression and histogram gradient
boosting are challengers; the static anchor and a trailing-momentum rule are the
simple controls. Results are published atomically as a strict v2
`study_aggregate` run.

Reproduce with Python 3.12:

```bash
cd backtest/studies/ml_anchored_residual
python3.12 tests.py
python3.12 run.py
```
