# Constrained anchored-residual ML challenger — G14 Top-1000

> **Superseded research diagnostic; not a current clean-engine result.** The equity
> sleeve comes from the old G14 generation, before the explicit minimum-history gate,
> canonical equity-session calendar, CA-risk quarantine and immutable index-asset loader.
> The strict-v2 artifact is valid for the inputs it records. Its clean-generation
> replacement is now complete; use
> [`ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md`](ML_ANCHORED_RESIDUAL_G15_CLEAN_REPORT.md)
> for the current result.

**Historical verdict:** no learned model established a robust edge over the
simple controls. This run used the pre-repair G14 equity sleeve and is retained
only as old-generation research evidence. It is not a current-pipeline result,
an untouched holdout result, or quote-eligible. The corrected loader is now
bound to the immutable canonical data generation, and the repaired Top-1,000
low-volatility sleeve has since been tested in the linked G15 report.

The common input is the old-generation G14 Top-1000 Momentum Low-Volatility walk-forward equity
sleeve plus the canonical GOLDBEES index. All books start from a 60/40
equity/gold anchor, decide monthly, execute on the next session, pay 10 bps one
way, and are re-scored at 50 bps. Models retrain yearly on an expanding window,
with a full twelve-month embargo between the last admissible label and test
year. Model changes are capped at plus or minus ten percentage points.

| Book | CAGR | Sharpe | Max drawdown | Turnover/year | Sharpe at 50 bps |
|---|---:|---:|---:|---:|---:|
| 12-month relative-momentum rule | **23.29%** | **1.577** | **-22.79%** | 0.67x | 1.558 |
| Logistic residual | 23.43% | 1.575 | -28.14% | 0.49x | **1.560** |
| Static 60/40 control | 21.79% | 1.570 | -25.47% | **0.37x** | 1.559 |
| Histogram gradient boosting residual | 22.61% | 1.561 | -27.00% | 0.72x | 1.540 |
| Ridge residual, designated primary | 22.77% | 1.552 | -28.14% | 0.58x | 1.535 |

The designated primary ridge model lost 0.018 Sharpe to the static control. The
logistic model's 0.004 Sharpe advantage is too small to distinguish from noise,
comes with a 2.7 percentage-point worse drawdown, and does not beat the simple
momentum rule. At 50 bps, static 60/40, logistic and the rule are effectively
tied. The honest conclusion is therefore to reject the ML challenger, not to
promote the best model after inspection.

The simple relative-momentum control is the research winner. It may be used as
a candidate for a newly preregistered prospective test, but the figures above
remain research-selected forever.

Reproduce:

```bash
cd backtest/studies/ml_anchored_residual
python3.12 tests.py
python3.12 run.py
```

Strict-v2 result directory:
`backtest/outputs/wf_ml_anchored_residual_top1000_g14/`.
