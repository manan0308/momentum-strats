# ml_ranker_v2/

The repair attempt on `ml_ranker`, and the source of both the repo's highest CAGR row and its
sharpest warning about what a high CAGR row means.

**Full write-up: [`../../results/reports/ML_RANKER_V2_REPORT.md`](../../../results/reports/ML_RANKER_V2_REPORT.md).**

## The question

`ml_ranker` v1 produced a genuinely better information coefficient than the momentum feature it
was built from and still lost money to it, on turnover. Two things were blamed: the loss
function optimised the whole cross-section when only the top 20 names are ever held, and nothing
controlled turnover. This study fixed both — top-of-book objectives (LambdaRank@20, a
top-decile classifier, regression on extremes) and a holding buffer.

## The answer

**Both repairs were collected by the control, not the model.** The objectives written
specifically to fix the problem produced the two worst books in the repo — LambdaRank@20 at
**6.66% CAGR / −83.0% MaxDD** and the top-decile classifier at **8.59% / −80.4%**, both with
negative IC. *"Training the loss on the top of the book made the top of the book worse."* And
the buffer worked, for the plain 12-1 momentum control: the winning "ranker" in the full-universe
study is `ctl_mom121_buf60` at **27.12% / 1.116**, which contains no learned model at all.

**On the repo's highest row.** `wf_ml_ranker_v2_lowvol` returns **33.44% / 1.45**, the largest
CAGR anywhere here. Its protocol is clean — 94 test pins pass, the screen is causal, folds are
purged, and it survives a 25 bps stress at 31.57% / 1.380 — but it is the **argmax over 36 books
scored on the blind window**, produced by the objective with the most negative IC in the study
(−0.017), and the mechanical control in the same pool (`lowvol_ctl_mom121_n8`, plain 12-1, no
model) returns **29.90% / 1.388 at lower turnover and a better drawdown**. The learned part is
worth about 3.5 points of CAGR, −0.06 Sharpe and a worse drawdown. Read it as low-vol pool plus
eight-name concentration, not as an edge — which is how the master table tables it.

## Layout and running it

| File | What |
|---|---|
| `run.py` | The study driver — trains, walks forward, writes every book |
| `objective.py` | The four learned objectives plus the mechanical controls |
| `book.py` | Book construction: screening, concentration, the holding buffer |
| `tests.py` | **94 pins**, including "walk-forward predictions are causal" for all four objectives and "the screen does not move when later data is removed" |
| `outputs/` | Per-book runs plus `folds.csv` (`last_train_label_end` precedes every `test_start`) |

```bash
cd backtest/studies/ml_ranker_v2
python3 tests.py     # run this first — it pins the causality guarantees
python3 run.py       # ~626s
```

Costs are Groww + 5 bps, as everywhere else. This directory is deliberately outside the drop-in
pipeline: a fitted model is state that has to be reset per fold, and `build(view, params)` has
nowhere to put it.
