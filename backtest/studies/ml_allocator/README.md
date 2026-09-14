# ML meta-allocator — Momentum Transformer across our own strategies

An implementation of Zohren's *Momentum Transformer* deck
(`StefanZohren_Columbia-Bloomberg.pdf`, 35 pages) applied one level up from the
paper: the "assets" are **our strategies**, not stocks. The model decides how
much capital each sleeve gets each week.

The question it answers: **does ML meta-allocation beat a static blend?**
Short answer, on our data: **no**. See `REPO/results/reports/ML_ALLOCATOR_REPORT.md`.

```
sleeves.py       the 9 return streams + availability masks + benchmark indices
features.py      the paper's 12 DMN inputs (returns, MACD, changepoint nu/gamma)
portfolio.py     weekly-rebalanced drift-aware simulator (+ a slow reference)
models.py        linear / LSTM-DMN / Momentum-Transformer encoders, capped softmax
train.py         expanding-window walk-forward, Sharpe loss, early stopping
benchmarks.py    the four static and rule-based bars to clear
metrics.py       CAGR/Sharpe/Sortino/MaxDD/Calmar + alpha-beta regressions
interpret.py     attention-by-lag and permutation importance (deck §4)
run.py           orchestrator -> outputs/
interpret_run.py interpretability pass -> outputs/
tests.py         12 correctness pins; run this first
outputs/         artefacts (run contract + comparison table + diagnostics)
```

```bash
cd backtest/studies/ml_allocator
python3 tests.py          # 12 pins, ~5s
python3 run.py            # 3 archs x 3 seeds x 7 folds, ~11 min on CPU
python3 interpret_run.py  # attention + feature importance, ~2 min
```

## The sleeves

Six stitched **walk-forward OOS** strategy curves from `backtest/outputs/wf_*`
(`ram15`, `rotate3`, `momentum_pit`, `relative_strength`, `calm_fresh`,
`mtf_trend`), plus `GOLDBEES`, `LTGILTBEES` and cash at 0%. Using the OOS
curves rather than full-period ones is deliberate — feeding the allocator
in-sample sleeve returns would let it learn from performance no live allocator
could have seen.

`LTGILTBEES` only starts 2019-10-31. It is masked unavailable before that
rather than back-filled, and the model cannot hold a masked sleeve.

## What is faithful to the paper, and what is adapted

| deck | here |
|---|---|
| features p.18: returns at {1,21,63,126,252}/vol, MACD (8,24)(16,48)(32,96), CPD ν and γ | same 12 inputs, per sleeve |
| CPD module: online GP with a Matérn-3/2 changepoint kernel | CPD-lite two-sample break statistic (severity **and** location), adapted from `strategies/columbia/code/tft.py::_cpd_score` — a GP is overkill for nine daily series |
| loss eq. (2): negative annualised Sharpe | same, but of the **allocated portfolio net of switching costs** |
| `tanh` position in (−1,1), long/short | **capped softmax** over sleeves — we allocate capital between strategies, we cannot short them; 50% cap per sleeve |
| expanding window, retrain every 5 years, 90/10 train/val, early stopping | expanding window, retrain **yearly** (we have 9 years, not 30), 90/10 chronological split, early stopping |
| 5 repeats, report the median-Sharpe run | 3 seeds, report mean ± range **and** the seed-average-weight ensemble |
| architectures: LSTM DMN → decoder-only TFT | linear reference → LSTM DMN → Momentum Transformer (attention code adapted from `columbia/code/tft.py`, copied not imported) |

## Timing and costs

Decisions are made weekly at a session close, executed at the **next** session's
close, and first earn a return the session after that — the same convention as
`backtest/README.md` §1 for PORTFOLIO mode. Weights drift with the sleeves
between rebalances. Turnover is charged at 10bps one-way (the training cost) and
re-scored at 50bps, because reallocating between sleeves means trading the
underlying stocks.

## Why you can trust the numbers

`tests.py` pins the things that would silently invalidate everything:

1. the vectorised simulator reproduces a day-by-day reference loop to 1e-14;
2. **the torch training objective computes the same portfolio the evaluator
   reports** — so the model is optimising the strategy we actually measure;
3. features are causal: rebuilding them on a panel truncated 18 months early
   changes nothing in the overlap;
4. fold standardisation ignores post-training rows (corrupting the future
   leaves training-window z-scores bit-identical);
5. the execution lag is real — a weight set on day *t* earns nothing on *t* or
   *t+1* and captures the move on *t+2*;
6. the 50% cap binds, masked sleeves get exactly zero, weights sum to 1.

## Caveats

- **Nine sleeves, 343 weekly decisions.** This is a small-data problem. The
  transformer has 4,097 parameters and the first fold trains on 91 decisions.
- **The six strategy sleeves are highly correlated** (all long Indian equity
  momentum). Most of the allocator's real choice is equity-vs-gold-vs-cash.
- **Sleeve curves inherit their own caveats** — costs, the glitch filter and the
  survivorship notes in `backtest/README.md` §9 all still apply underneath.
- **The training-loss turnover is exact**, but sleeve-level turnover ignores
  that two sleeves may hold the same stock; real switching cost is therefore
  somewhat lower than charged. The 50bps stress brackets this from the other
  side.
