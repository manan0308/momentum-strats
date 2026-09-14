# `dmn_stock` — the Deep Momentum Network as a position sizer

Zohren's Deep Momentum Network (Columbia/Bloomberg deck, pp. 7–9 and 18) applied
at the **stock** level: an LSTM trained end-to-end on the **Sharpe-ratio loss**,
outputting position sizes directly for the names inside a book that is already
known to work.

It does not choose what to hold. The candidate set is fixed by the validated
low-volatility momentum rule (`wf_csmom_variants.py::mom_lowvol`, extended with
the brief's two trend gates), and the network decides only **how much of each**.

Findings and the full argument: **`results/reports/DMN_STOCK_REPORT.md`**.

```
python3 tests.py    # 50 leakage / construction pins, ~5 s
python3 run.py      # the study, CPU, ~30 min
python3 run.py --quick            # two folds, one seed — wiring check only
python3 run.py --channels no_cpd  # the changepoint ablation
```

| file | what lives there |
|---|---|
| `data.py` | loads the shared PIT panel by path from `ml_ranker/data.py` — same prices, same eligibility, same splice as every leaderboard row |
| `features.py` | the paper's twelve input channels: five vol-normalised returns, three MACD z-scores, changepoint location and severity at two lookbacks |
| `universe.py` | the gated pool and its top-30 momentum slice; also the `mom_lowvol` rebuild used as the harness check |
| `model.py` | the LSTM, the softmax-with-cap position head, the Sharpe loss with its differentiable turnover penalty, and the purged walk-forward |
| `portfolio.py` | one function that puts every book — learned or rule-based — through `run_portfolio_backtest` under identical costs and execution |
| `diagnostics.py` | concentration (L1-from-uniform, effective N), sizing IC, turnover |
| `run.py` | the study: walk-forward, controls, cost stress, artefacts |

Run contract: `backtest/outputs/wf_dmn_stock/`. Working artefacts: `outputs/`.
