# Shared interface contract — Columbia Momentum project

All modules live in `code/`. Paths are relative to project root
`the repo root (strategies/columbia/)`.

## Data sources
- `data/pit_nifty500_package/prices/dhan/<SYMBOL>.csv` — daily `date,open,high,low,close,volume`, validated, ends 2026-04-24.
- `data/pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv` — `symbol,isin,entry_date,exit_date,exit_reason` (blank exit_date = current member). PIT Nifty 500 membership from 2014-01-31.
- `data/dhan_nifty500/<SYMBOL>.csv` — same schema, freshly pulled from DhanHQ, from inception to 2026-07-01. May still be downloading; treat as complete only when `data/dhan_nifty500/_FETCH_DONE` exists or the fetch log says FINISHED.
- Benchmarks: `data/pit_nifty500_package/benchmarks/NIFTY500_TRI.csv`.

## data_layer.py (owner: Agent A)
```python
@dataclass
class Panel:
    close: pd.DataFrame       # index: DatetimeIndex (trading days, ascending), columns: symbols
    returns: pd.DataFrame     # simple daily pct returns of close, same shape
    membership: pd.DataFrame  # bool, True where symbol is in Nifty 500 that day, same shape

def load_panel(dataset: str = "github") -> Panel
    # dataset: "github" | "merged"
    # "github": github prices only (through 2026-04-24)
    # "merged": dhan-fetched prices for mapped symbols (consistent corporate-action
    #           adjustment, through 2026-07-01) + github prices for symbols with no
    #           dhan file (delisted); report mismatch stats between the two sources.
```

## strategies.py (owner: Agent B)
Every strategy returns an unscaled signal DataFrame X in [-1, 1], same
index/columns as panel.returns, where X.loc[t, i] uses information up to and
including day t only. NaN where insufficient history.

```python
def long_only(panel) -> pd.DataFrame            # X = 1
def tsmom(panel) -> pd.DataFrame                # sign of trailing 252d return (Moskowitz)
def intermediate(panel, w: float) -> pd.DataFrame  # (1-w)*sgn(r_252) + w*sgn(r_21); w in {0, 0.5, 1}
def macd(panel) -> pd.DataFrame                 # Baz et al., scales (8,24),(16,48),(32,96), phi(z)=z*exp(-z^2/4)/0.89, averaged
```

## backtest.py (owner: Agent B)
```python
def ex_ante_vol(returns, span=60) -> pd.DataFrame  # ann. EWM vol, uses info through t (min_periods=20), floored at 0.05
def run_backtest(panel, signal, sigma_tgt=0.15, cost_bps=0.0) -> BacktestResult
    # Position on day t: P[t,i] = X[t,i] * sigma_tgt / vol[t,i], applied to returns[t+1, i]  (shift signal by 1)
    # Active set day t: membership[t,i] AND valid signal AND valid vol
    # Portfolio return R[t+1] = mean over active i of P[t,i]*r[t+1,i]
    # Costs: cost_bps/1e4 * mean over active i of |P[t,i] - P[t-1,i]| subtracted from R[t+1]
@dataclass
class BacktestResult:
    daily: pd.Series
    def metrics(self) -> dict   # CAGR, AnnVol, Sharpe, Sortino, MaxDD, Calmar, PctPositiveDays
    def monthly_table(self) -> pd.DataFrame  # rows=year, cols=Jan..Dec + YTD, values pct
```
Metrics: CAGR from compounded daily; Sharpe = sqrt(252)*mean/std of daily; MaxDD on compounded curve.

## dmn.py (owner: Agent C)
LSTM Deep Momentum Network (Lim/Zohren). Features per (asset, day), all
info-through-t: normalized returns r_{t-h,t}/(sigma_t*sqrt(h)) for h in
{1,21,63,126,252}; 3 MACD indicators. Target: next-day vol-scaled return.
Sharpe loss. Output positions in (-1,1) via tanh -> same signal DataFrame
convention as strategies.py, consumed by backtest.run_backtest.

```python
def dmn_signal(panel, train_end: str, test_start: str, test_end: str, seed=42) -> pd.DataFrame
    # trains on data < train_end (last 10% of training days as validation, early stopping),
    # returns signal DataFrame covering [test_start, test_end], NaN elsewhere
```

## Conventions
- No lookahead anywhere: any quantity indexed t must be computable at close of t.
- Signals shifted by exactly one day inside run_backtest — strategies must NOT pre-shift.
- OOS evaluation split: everything < 2026-01-01 is in-sample; 2026-01-01 onward is OOS.
- Python 3.12, pandas 2.2, numpy 2.1, torch 2.6. Type hints, pathlib, f-strings.
