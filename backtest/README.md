# Unified backtest engine

One engine, two execution models, one versioned artifact contract. Everything reads from
`REPO/data` and never writes to it.

```
backtest/
  data_api.py            loaders: OHLCV store, indices, PIT membership, universes
  all_market_data.py     the same interface over the survivorship-free all-market DB
  engine.py              the library: signal generation, both modes, metrics, writer
  costs.py               itemised Groww delivery charges + the flat-bps model
  builtin_strategies.py  two reference strategies (one per mode)
  ported_strategies.py   two strategies ported from other stacks in the repo
  run_backtest.py        CLI
  walkforward.py         walk-forward parameter selection (honest OOS curve)
  wf_family.py           the shared fold loop every study driver below runs on
  wf_*.py                the study drivers something else imports (§6.1)
  collect_all_metrics.py machine-reads every run on disk into results/all_metrics.json
  pipeline/              the drop-in layer: one .py strategy → one command (results/record/provenance/PIPELINE.md)
  combine/               blend run NAVs with each other and with gold/silver/gilt sleeves
  studies/               closed verdicts: the drivers and directories nothing imports
    _bootstrap.py        finds the repo root; publishes REPO / BACKTEST / STUDIES / OUTPUTS
    wf_*.py              eleven rejected-idea drivers (classical overlays, cpd throttle, …)
    report_*.py          turn a run directory into a results/reports/*.md report
    ml_ranker/ ml_ranker_v2/ ml_allocator/ ml_allocator_nogold/ ml_mix_timer/ dmn_stock/
                         the six ML studies, each with its own training loop and test suite
    leap_cagrfirst/ leap_fastrev/ leap_voltarget/
                         the three research leaps, each with its own driver and report
  tests/                 engine, ported strategies, era study, and per-study regressions
  outputs/               every run artefact — the one run store, and it does not move
```

The split between the top level and `studies/` is import fan-in, not how
interesting the result was — §6.1 states the rule and why each borderline file
landed where it did.

**Where to start.** To run a backtest, §3. To add a strategy, [`../results/record/provenance/PIPELINE.md`](../results/record/provenance/PIPELINE.md)
— you almost certainly want the drop-in layer, not a new `wf_*.py`. To understand a number
someone quoted, find its run directory in
[`../results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../results/record/MASTER_TABLE_ALL_STRATEGIES.md) and
then find the driver that produced it in §6.1 below.

Python 3.12, pandas + numpy + pyarrow only. Modules are flat siblings; each entry
point puts its own directory on `sys.path`, so `python3 run_backtest.py …` and
`python3 tests/test_engine.py` both work from the `backtest/` directory without
installation.

---

## 1. The two modes

### EVENT mode — signal replay

Signals are produced from data through session `t`. Entry is never earlier than
`t+1`:

- if the close at `t` was already above the trigger, fill at the `t+1` **open**
  (`next_open_after_close_breakout`);
- otherwise fill at `max(open, trigger)` on the first of the next
  `entry_valid_days` sessions whose high reaches the trigger
  (`next_session_trigger`);
- a fill more than `no_chase_pct` above the trigger is refused, not chased.

Exit resolution walks bars forward from the entry bar (inclusive), for at most
`max_hold_days` bars:

| situation | booked as | fill |
|---|---|---|
| bar low ≤ stop | `stop` | `min(stop, open)` — gaps fill at the open |
| bar high ≥ target | `target` | `max(target, open)` |
| both on one bar | `stop` (**stop-first**) | `min(stop, open)` |
| `max_hold_days` reached | `time_stop` | close |
| bars ran out at `--end` | `period_end` | last close |

**The gap-fill rule starts at the second bar.** On the entry bar the open printed
*before* our own fill, so exiting there would book a price the trade never had
access to (entry is intrabar at `max(open, trigger)` in the trigger branch). On
that bar the level itself is booked. Stop-first pessimism still applies — a daily
bar cannot prove the low preceded the fill — so the stop is taken, just never
below the stop. `mfe_pct`/`mae_pct` still span the entry bar's full range, so on
that one bar they can overstate what was reachable after entry.

**No-chase is measured against the price we expected to pay** — the signal close
for an already-confirmed breakout, the trigger for a resting order — not against
the trigger in both cases. Measuring both against the trigger rejects on breakout
*size* rather than on how far the fill gapped away, which discarded ~16% of
signals including ones that opened flat or *down*.

The stop is `max(signal stop, entry × (1 - max_stop_pct))`, so a wide structural
stop is capped (default 8%). The target is `entry + target_r × risk`.

The trade list becomes a daily NAV through a **slot portfolio**: `slots`
concurrent positions, `1/slots` of NAV each (or risk-based sizing, capped at
`max_weight`), cash earning nothing. Within one session, only exits known at the
open settle before entries; entries then fill in descending `score` order;
intraday and close exits settle afterwards. Therefore a close exit can never
finance an entry that occurred earlier at the same session's open. Entry-bar
exits settle last. Candidates arriving with no free slot are dropped, never
queued. `max_positions_per_symbol` (default 1) stops one name
from quietly occupying several slots — without it, non-consecutive breakouts in
the same symbol put 20-30% of NAV into one stock on 44% of sessions.

`sizing="risk"` sizes on the risk actually taken (against the *effective* stop,
which is floored at `max_stop_pct`). That floor bounds the risk fraction, so the
implied weight can never fall below `risk_per_trade_pct / max_stop_pct`; if that
already exceeds the weight cap, every trade is capped and risk sizing is
arithmetically identical to equal sizing. The engine **refuses** such a
configuration with a message naming the threshold rather than accepting a knob
that does nothing (the default `1.0 / 0.08 = 12.5% > 10%` cap is exactly this
case — use e.g. `--risk-per-trade-pct 0.25`).

### PORTFOLIO mode — periodic rebalance

A `rank_fn` (top-N by score, equal weight) or a `weight_fn` (explicit weights,
long-only, gross ≤ 1) is evaluated at the close of each rebalance date and
executed at the **next session's close**. Each session, in order: apply the
day's returns and let weights drift, execute any pending target and charge
`cost_bps` on traded notional, then — if today is a rebalance date — compute the
next target. Cadence is `weekly` or `monthly` (last session of each period).

### No-lookahead guarantees

They are structural, not conventions:

- `generate_signals` hands each callback `frame.iloc[:pos+1]` and asserts the
  slice ends exactly on the decision date.
- `MarketView.panel()` / `.history()` return `.loc[:as_of]` and assert the same.
- `MarketView.panel()` is reindexed onto the trading calendar first, because the
  raw panel index is the union of every symbol's dates — stub sessions
  contributed by one or two symbols would otherwise shift positional lookbacks.
- `Universe` eligibility uses trailing statistics only (rolling turnover,
  cumulative bar count, PIT membership as of that date).
- Execution always lands on a later session than the decision.

`tests/test_engine.py` includes a case built so that a lookahead engine returns a
different trade list than the honest one.

---

## 2. Versioned artifact contract

There is deliberately no longer one fictional shape for every historical directory.
Artifacts without a manifest are **implicit v1**: retained, readable, and validated in
compatibility mode. New publications are **v2**, strict, and carry
`artifact_contract_version: 2` plus an explicit `run_type` in `summary.json` and
`config.json`, and a hashed `artifact_manifest.json` written only after validation.

| v2 `run_type` | required artifacts | summary contract |
|---|---|---|
| `engine` | `equity_curve.csv`, `summary.json`, `config.json`, `trades.csv` | the shared keys in `metrics_contract.SUMMARY_KEYS` |
| `walkforward` | `equity_curve.csv`, `summary.json`, `config.json`, `folds.csv` | identity + headline metrics + `n_folds`; a stitched curve does not promise one trade list or a gross curve |
| `combine` | `equity_curve.csv`, `summary.json`, `config.json` | the shared keys in `metrics_contract.SUMMARY_KEYS`; component/rebalance files are optional |
| `study_aggregate` | `summary.json` | study-defined nested metrics; inventoried separately from one-curve run records |

`equity_curve.csv` always has `date,nav`; `nav_gross` is required only when the
producer claims a friction-free counterfactual. `artifact_contract.py` is the authority
for the explicit allowed optional artifacts per run type, legacy validation, strict v2
publication and content hashes:

```bash
python3 backtest/artifact_contract.py validate backtest/outputs/<run>
python3 backtest/artifact_contract.py validate backtest/outputs/<run> --strict
python3 backtest/artifact_contract.py manifest backtest/outputs/<run> \
    --run-type walkforward --producer backtest/<driver>.py
```

A final manifest cannot turn a direct multi-file writer into an atomic v2
publisher. Standalone historical study drivers remain legacy-v1 unless their
complete output is first moved behind the transactional directory boundary.

Old directories are not rewritten in place. A corrected run is published under a new
`*_v2` directory, leaving the v1 evidence and every report that cited it reproducible.
The 36-item implementation/publication status is tracked in
[`results/record/ENGINE_V2_MIGRATION.md`](../results/record/ENGINE_V2_MIGRATION.md).

`cost_breakdown` itemises the whole run in rupees, one entry per component
(`brokerage, stt, stamp, exchange_txn, sebi, ipft, dp, gst, flat_bps,
slippage`), so a run's costs can be attributed rather than just totalled.

Extras written alongside (safe to ignore): `yearly_returns.csv`,
`monthly_returns.csv`, `exposure.csv`, `trades_detail.csv` (contract columns plus
score, hold_sessions, MFE/MAE, weight at entry…), `signals.csv` (event mode),
`open_positions.csv` (portfolio holdings still open at `--end`, excluded from
`trades.csv` because they are not completed trades), `candidates.csv` (event
mode: **every** signal that triggered and its resolved outcome, including the
ones no slot was free for — this is the unbiased read on a scanner's edge),
`excluded_glitches.csv` (`symbol,max_abs_1d_move_pct,glitch_date,n_jumps` —
written only for the explicitly noncausal diagnostic), `causal_glitches.csv`
(the same event fields plus `quarantine_date`, written by
`--causal-glitch-filter`; it records when each quarantine began but does not
remove the symbol from earlier dates),
`benchmark.csv` (`date,nav`, the chosen index rebased to 1.0 at its **first real
observation** inside the window; sessions before that are left blank rather than
back-filled, and `summary.json` carries `benchmark_partial`,
`benchmark_first_date` and `benchmark_sessions_missing` so a late-starting index
like NIFTY_ALPHA50 — which begins 2022-02-14 and is blank for 430 sessions of a
2020 window — cannot be mistaken for full-window performance).

Non-finite metrics (an infinite profit factor, a Sharpe with zero variance)
serialise as JSON `null`.

### 2.1 Cost models

`costs.py` holds both, behind one interface (`order_cost(value_inr, side)` →
itemised `OrderCost` in rupees):

| model | charge |
|---|---|
| `groww` (**default**) | Current NSE delivery charges per executed order: brokerage `min(₹20, 0.1%)` with a ₹5 floor and 2.5%-of-value regulatory cap, 0.1% STT both legs, 0.015% stamp duty buy-side only, March-2026 exchange/IPFT split (₹306.99/₹0.01 per crore), SEBI 0.0001%, a ₹20 male-account DP sell charge (₹3.50 below ₹100), and 18% GST on service charges but not STT or stamp duty |
| `flat` | One symmetric `--cost-bps` per side, value-proportional — the engine's original behaviour |

`--slippage-bps` (default 5) is charged per side on top of either model.

The Groww model is **not** a constant bps rate. Brokerage is capped in rupees
and the DP charge is flat, so order size dominates: a ₹5,000 order pays 46.5 bps
per side against 11.8 bps for a ₹5,00,000 one. That is why runs carry a
`--capital` base (default ₹10,00,000) — it sets the order sizes the fixed
charges are measured against. At ₹1,00,000 per order the model works out to
14.7 bps per side, of which 10 bps is STT that no broker choice avoids.

That figure is deliberately more conservative than the ~13.1 bps per side in
`REPO/strategies/columbia/code/costs.py`, for two documented reasons: brokerage
is charged on both legs rather than folded into a single round-trip lump, and
GST is applied to brokerage and the DP charge as well as to the exchange fee.
`costs.py`'s module docstring carries the full reconciliation.

### 2.2 Capacity and market-impact stress (portfolio mode)

Capacity stress is opt-in; all four defaults preserve the old unlimited-fill
result exactly. `--max-participation-pct P` limits each buy or sell order to
`P%` of the security's average daily traded value (ADV). ADV is the arithmetic
mean of `close * volume` over `--adv-window` complete sessions (default 20),
shifted by one session. Thus an order executing today never sizes itself from
today's not-yet-known volume. The canonical tape adjusts price and volume in
opposite directions for share-count actions, leaving traded value comparable.

`--impact-coefficient-bps C` adds the following adverse cost on each side, on
top of ordinary `--slippage-bps`:

```
impact_bps = C * sqrt(order_value / trailing_ADV)
```

`--impact-cap-bps` optionally caps that estimate; zero means no cap. If either
capacity or impact is enabled and a full ADV window is unavailable, the order
is not filled. In portfolio mode a participation-constrained target is partially
filled and its residual is retried on each following session; a newer strategy
rebalance supersedes and cancels the old residual. In event mode an entry or
exit must fit within one session's limit in full. It is rejected (or the run
fails closed for a stop/exit) rather than inventing a multi-session partial
event fill whose intraday prices cannot be known from daily bars. The gross
counterfactual follows the same capacity decisions but pays no fees, base
slippage or impact.

Every summary records the assumptions and audit totals: constrained and
missing-ADV order counts, unfilled notional, maximum realised participation,
base slippage and market-impact rupees. Portfolio outputs also record retry,
supersession and end-of-run residual status; event outputs record rejected
entries and exits. This is a stress model, not a claim that all securities have
identical impact curves.

```bash
# Example: no order above 1% of prior 20-day ADV; 25 bps impact at 100% ADV
python3 run_backtest.py --mode portfolio --signals mom126_top15 \
    --start 2020-06-01 --end 2026-07-24 --universe top1000 \
    --max-participation-pct 1 --impact-coefficient-bps 25 --adv-window 20 \
    --out outputs/mom126_capacity_stress
```

---

## 3. CLI

```bash
cd "REPO/backtest"

# event: 20-day Donchian breakout above the 200DMA, official Nifty 500 membership
python3 run_backtest.py --mode event --signals donchian20_above200 \
    --start 2020-06-01 --end 2026-07-24 --universe nifty500 --cost-bps 10 \
    --out outputs/demo_donchian20_pit

# portfolio: top 15 by 126-day return, monthly rebalance, causal top 500
python3 run_backtest.py --mode portfolio --signals mom126_top15 \
    --start 2020-06-01 --end 2026-07-24 --universe top500 --cost-bps 10 \
    --out outputs/demo_mom126_top15

# replay any signals CSV (signal_date,symbol,trigger,stop[,score,reason])
python3 run_backtest.py --mode event --signals /path/to/signals.csv \
    --start 2024-01-01 --end 2026-07-24 --universe top1000 --out outputs/my_scanner
```

`--signals` takes a builtin name or a CSV path. The builtins:

| mode | name | rules |
|---|---|---|
| event | `donchian20_above200` | fresh 20-session Donchian breakout with close above the 200DMA |
| portfolio | `mom126_top15` | top 15 by 126-session return, equal weight |
| portfolio | `rotate3_conviction` | Conviction Rotation 7/3 (§5.1) |
| portfolio | `hitpicks_v6` | Hitpicks V6 nine-point score (§5.1) — run with `--rebalance weekly` |

Key flags: `--universe {top500,top750,top1000,nifty500}`,
`--cost-model {groww,flat}`, `--capital`,
`--cost-bps` (flat model only) and `--slippage-bps` (both per side),
`--causal-glitch-filter / --no-causal-glitch-filter`, the fail-closed legacy
`--glitch-filter`, and `--glitch-threshold-pct`,
`--min-turnover-cr`, `--min-history-days`, `--symbols`, `--max-symbols`;
event-only `--slots --sizing {equal,risk} --entry-valid-days --max-hold-days
--target-r --max-stop-pct --no-chase-pct --signal-mode {vectorized,callable}`;
portfolio-only `--rebalance {weekly,monthly} --top-n --lookback --max-weight`;
capacity-only `--max-participation-pct --impact-coefficient-bps
--impact-cap-bps --adv-window`;
`--benchmark NIFTY500` (pass `--benchmark ''` to skip). `--help` lists defaults.

The CLI prints `summary.json`, the year-wise table and the month-wise table.

---

## 4. Library use

```python
from data_api import load_ohlcv, load_pit_membership, Universe, UniverseSpec
from engine import (EventConfig, PortfolioConfig, Signal, generate_signals,
                    run_event_backtest, run_portfolio_backtest,
                    yearly_returns, monthly_returns, monthly_table)

store = load_ohlcv()                                  # 1,239 symbols
universe = Universe(store, UniverseSpec(pit_nifty500=True, min_turnover_cr=1.0),
                    load_pit_membership())

# --- event mode ---------------------------------------------------------
def my_signal(symbol: str, hist: pd.DataFrame) -> Signal | None:
    """hist ends on the decision date — there is no future to peek at."""
    if len(hist) < 60 or hist["close"].iloc[-1] <= hist["close"].iloc[-60:].max():
        return None
    return Signal(symbol=symbol, signal_date=hist.index[-1],
                  trigger=float(hist["high"].iloc[-20:].max()),
                  stop=float(hist["low"].iloc[-10:].min()), score=1.0)

sessions = store.sessions("2024-01-01", "2026-07-24")
signals = generate_signals(store, my_signal, sessions, min_history=60,
                           universe=universe)
result = run_event_backtest(store, signals, EventConfig(strategy="my_signal",
                            cost_bps=10.0), "2024-01-01", "2026-07-24", universe)
result.write(Path("outputs/my_signal"), config={"note": "example"})

# --- portfolio mode -----------------------------------------------------
def rank(view) -> pd.Series:                      # view is truncated at t
    panel = view.panel("close").loc[:, view.eligible]
    return panel.iloc[-1] / panel.iloc[-127] - 1.0

result = run_portfolio_backtest(store, PortfolioConfig(top_n=15,
                                rebalance="monthly", cost_bps=10.0),
                                "2020-06-01", "2026-07-24", rank_fn=rank,
                                universe=universe)
print(result.summary(), yearly_returns(result.nav), monthly_table(result.nav))
```

`generate_signals` accepts any callable; a prebuilt signals DataFrame can be
passed straight to `run_event_backtest` instead. `BacktestResult.metrics()`,
`.summary()`, `.equity_curve()` and `.write()` cover reporting;
`yearly_returns`, `monthly_returns` and `monthly_table` do the calendar splits.

### Data API

- `load_ohlcv(symbols=None, start=None, end=None)` → `OhlcvStore` with
  `.symbols`, `.frame(sym)`, `.panel(field)`, `.calendar()`, `.sessions(a, b)`,
  `.subset(syms)`, `.truncate(end)`.
- `load_all_market_store(symbols, start, end)` → canonical corporate-action-
  adjusted equity history from 1994-11-03; eligibility is applied separately.
- `load_index(name)` / `available_indices()` — NIFTY50, NIFTY100, NIFTY500,
  NIFTY_MIDCAP150, NIFTY_SMALLCAP250, NIFTY_BANK, NIFTY_ALPHA50, NIFTY_NEXT50.
- `load_symbol_meta()` — name, market cap, security id, 3-month volume.
- `load_pit_membership()` → `PitMembership` with `in_universe(symbol, date)`
  (scalar or vectorised over an array of dates), `members_on(date)` and
  `mask(dates, symbols)`. Membership is half-open `[entry_date, exit_date)`.
- `UniverseSpec(pit_nifty500, min_turnover_cr, turnover_window,
  min_history_days, symbols)` + `Universe(store, spec, membership)` →
  `.eligible_on(date)`, `.is_eligible(sym, date)`, `.filter_signals(df)`,
  `.eligible_panel`.

---

## 5. Ported strategies and outside scanners

### 5.1 The two ported builtins

`ported_strategies.py` carries two strategies re-implemented on this engine from
other stacks in the repo, so they can be compared against everything else under
one execution model, one cost model and one no-lookahead guarantee.

**`rotate3_conviction`** — momentum-live's promoted production baseline
(`rotate3_score`); the score and gate definitions come from
`REPO/strategies/columbia/code/controlled_momentum.py`. A three-leg trend gate
(close > EMA200, 126-day return ≥ 0, close ≥ 70% of the 52-week high) admits
names to a points score that rewards *non*-overextension — low realised vol, low
ATR/price, narrow Bollinger width, flat EMA20 slope, small upper wicks, price
near EMA20, weekly RSI between 50 and 70 — plus cross-sectional 126-day and
63-day rank. Each rebalance keeps at most 7 current holdings still ranked in the
top 25 and refills to 10 names, equal weight.

**`hitpicks_v6`** — the Hitpicks V6 nine-point bull score
(`REPO/strategies/hitpicks/STRATEGY.md` is canonical): nine trend, momentum,
structure and RSI conditions; score ≥ 7 to be eligible; a top-10 sector gate by
60-day return; tiered pick counts; and a NIFTY-vs-SMA200 cash overlay that holds
20/30/45/55% cash as the index sits above +5%, 0 to +5%, -3 to 0, or below -3%
of its own SMA200. Picks refresh on the first call of each month; in between,
weekly stop checks exit anything closing below its SMA20 *and* under RSI 45 —
so run it with `--rebalance weekly`.

Both carry documented deviations from their original stacks, all conservative,
listed in the module docstring: hitpicks uses the median constituent 60-day
return for every sector rather than preferring sector ETFs where one exists,
executes one session later than the original, and restricts the universe to the
intersection of the curated 264-name list with the watchlist store.

Full-period runs (2020-06-01 to 2026-07-24, `--cost-model groww`, net of costs)
live in `outputs/rotate3_conviction_full` and `outputs/hitpicks_v6_full`:

| strategy | universe | CAGR | gross CAGR | Sharpe | max DD | exposure | trades |
|---|---|---|---|---|---|---|---|
| `rotate3_conviction` | PIT Nifty 500 | 22.33% | 26.23% | 1.09 | -29.96% | 97% | 533 |
| `hitpicks_v6` | full watchlist | 27.21% | 31.30% | 1.53 | -24.60% | 63% | 472 |

Read the two rows against each other with care: `rotate3_conviction` runs on
point-in-time Nifty 500 membership, while `hitpicks_v6` runs on the curated
watchlist, which is survivorship-biased. The hitpicks number also comes from a
book that is only 63% invested on average, so its Sharpe and drawdown flatter it
relative to a fully invested strategy while its CAGR is earned on less capital.

### 5.2 Plugging an external scanner into the event engine

> **The flat `scanners/engine` workspace this section used to point at no longer exists.** It
> was removed with the rest of `scanners/` at `98c5524`. It was tracked, so git history is a
> complete copy: `git show b1c3601:scanners/engine/minervini_scanners.py` reads one module,
> `git checkout b1c3601 -- scanners/` restores the tree. Those 39 modules are still the
> easiest fit for this pattern, because each is a pure `(symbol, hist) -> rows` function.
>
> The scanner code that survived in the working tree is the Nifty-500 screener at
> [`scanner_tools/screener/`](scanner_tools/screener), and it is **not** a drop-in
> replacement. Its indicator primitives are pure and reusable —
> `app/indicators/core.py` (`rsi`, `atr`, `adx`, `bollinger_bands`, `donchian_channels`,
> `fifty_two_week_levels`) and `app/indicators/stage_analysis.py::weinstein_stage` all take a
> plain OHLCV frame — but its nine setup templates in `app/signals/setups.py` take a
> *prepared context dict*, not a price frame, and `app/indicators/pipeline.py` builds that
> context out of the screener's DuckDB store. Wiring a setup template in therefore means
> building the ctx yourself; wiring an indicator in is one import.
>
> **The recipe itself is unchanged.** It is a statement about the event engine's contract,
> not about any particular scanner.

Whatever the source, the shape is the same: put the module's directory on `sys.path` and
call its pure functions. Wrap each one in a `signal_fn` that reads only the `hist` it is
given:

```python
import sys
sys.path.insert(0, str(REPO / "backtest" / "scanner_tools" / "screener"))
# or, for one of the retired flat modules:
#   git show b1c3601:scanners/engine/minervini_scanners.py > /tmp/minervini_scanners.py
from scanner_module import run_setups

def scanner_signal(symbol: str, hist: pd.DataFrame) -> Signal | None:
    rows = run_setups(symbol, hist)                      # hist ends at t
    usable = [r for r in rows if r.get("trigger") and r.get("stop")]
    if not usable:
        return None
    best = max(usable, key=lambda r: r.get("score", 0.0))
    if best["stop"] >= best["trigger"]:
        return None
    return Signal(symbol=symbol, signal_date=hist.index[-1],
                  trigger=float(best["trigger"]), stop=float(best["stop"]),
                  score=float(best.get("score", 0.0)),
                  reason=str(best.get("setup_type", "")))
```

Then `generate_signals(store, scanner_signal, sessions, min_history=200,
universe=universe)` and run it through `run_event_backtest`. Three rules:

1. never read anything except the `hist` handed to you (no globals, no reloading
   from disk inside the callback);
2. return `None` rather than a signal with `stop >= trigger`;
3. handle repeat firing yourself, or pass `dedupe_consecutive=True` to keep only
   the first date of each run of consecutive signalling sessions.

Scanners that already emit a dated signal table can skip the callback entirely:
write `signal_date,symbol,trigger,stop[,score,reason]` to CSV and pass it to
`--signals`. A vectorised builder is often 100× faster than the per-bar callable
— `builtin_strategies.py` ships both for the Donchian demo, and
`test_callable_and_vectorized_donchian_agree_on_real_data` asserts they agree
bar for bar on real data, which is the pattern to copy when you optimise one.

---

## 6. Walk-forward parameter selection — `walkforward.py`

Every result in `outputs/` is full-period: the parameters were chosen knowing how
the whole window turned out. `walkforward.py` is the tool for asking whether that
choice was curve-fitting. It tunes on a training window, **locks** the winner,
trades the next window with it, rolls forward, and stitches the out-of-sample
pieces into one curve.

```bash
cd backtest
python3 walkforward.py --grid "lookback=63,126,252;top_n=10,15,25" \
    --train-years 2 --test-months 6 --pit --out outputs/wf_momentum
```

The stitched curve is honest OOS by construction — the parameters used in any
test window were selected using only data that ended before that window opened.
Read it against the same strategy's full-period backtest: a large gap is the
measurement of how much the full-period number owes to hindsight.

Folds use an **expanding** training window (every fold trains from `--start`, not
a rolling window) and march forward `--test-months` at a time. `--select-by`
picks the training metric that chooses the winner: `sharpe` (default), `calmar`
or `cagr_pct`. Costs, universe and rebalance flags mirror `run_backtest.py`, and
the grid is capped at 200 combinations because the cost is combos × folds full
backtests.

**Two limits worth knowing before you trust a run.**

First, the grid is wired to one strategy family. `run_combo` builds
`momentum_rank_fn(lookback)` with `top_n`, so `--grid` can only vary those two
axes; any other axis name raises `KeyError`. Widening it to another strategy
means editing `run_combo`, not just the flag.

Second, the output is a **subset** of the run contract in §2, not the whole
thing. It writes `equity_curve.csv`, `summary.json`, `config.json` (with the
per-fold record) and `folds.csv` — one row per fold with the chosen parameters,
the training metric that won, and the realised OOS return. But `equity_curve.csv`
carries `date,nav` only (**no `nav_gross`**), `summary.json` has 20 keys and is
missing five contract keys (`cagr_gross_pct`, `total_cost_pct`, `cost_breakdown`,
`slippage_bps`, `rebalance_mode`), several others are `null` because a stitched
curve has no single trade list, and **no `trades.csv` is written at all**. The
visualiser and the combiner both consume it anyway — verified on
`outputs/wf_smoke` — because they treat gross NAV and trades as optional. Tools
that require them will not work on a walk-forward run.

`outputs/wf_smoke` is this generic harness's own smoke test — three folds over an
18-month span, proof the harness runs and nothing more. **Every real blind result
in this repo comes from a per-family driver instead** (§6.1), because
`walkforward.py`'s grid is wired to the plain momentum-rank family only.

**The house protocol**, shared by every driver below so their numbers are
comparable:

| | |
|---|---|
| Price panel | canonical `data/db/all_market_adjusted.parquet`; legacy PIT CSV splice only via `--legacy-pit-prices` |
| Universe | point-in-time Nifty 500 membership, delisted names kept, ≥ ₹1 cr median turnover over 63 sessions |
| Train | expanding window from 2014-01-01 |
| Test | ten 12-month blind folds, 2017-01-02 → 2026-07-24 |
| Selection | highest **train** Sharpe (`--select-by` for calmar / cagr) |
| Costs | Groww itemised + 5 bps slippage, ₹10 lakh capital |

### 6.1 The study drivers — one per family, each with its report

All run from `backtest/`. Every one writes a run directory under `outputs/` and
has a report in `../results/reports/`; the master table indexes all of them.

**Drivers are shared plumbing and live centrally; a strategy folder is a
contract (`strategy.py`) plus a record (`README.md`), and nothing else.** That is
the whole layout rule. Moving each driver down into the strategy folder it serves
was considered and rejected: `wf_rotate3.py` alone has thirteen importers
including `wf_all_market.py`, the drop-in loader
(`pipeline/contract.py::_import_by_path`) puts only `backtest/` and the repo root
on `sys.path` so a relocated driver would break the very `strategy.py` that
imports it, and four folders with a `backtest/` subdirectory beside twelve
without one is not a layout. §6.1a below is the strategy-centric view, and it
costs no files.

**Where a driver lives within `backtest/`.** The top level holds the engine and
the plumbing — anything imported by more than one family. A driver whose verdict
is closed and which nothing else imports lives under `studies/`. The test is
import fan-in, not how interesting the result was:

- **top level** if any other module imports it (`wf_rotate3.py` has thirteen
  importers, `wf_csmom_variants.py` serves five families, `wf_donchian.py` and
  `wf_mtf_trend.py` are imported by `wf_all_market.py`, `wf_hitpicks.py` by
  `wf_sectors.py`), or if it is a multi-family driver that cannot be assigned to
  one strategy at all (`wf_all_market.py`), or live tooling (`wf_capatch.py`,
  `collect_all_metrics.py`);
- **`studies/`** if it generated a rejected-idea verdict and no one imports it.

A `studies/` script keeps running from `backtest/` — `python3 studies/wf_x.py
--out outputs/...` — so `outputs/` stays the one run store. It reaches the engine
through [`studies/_bootstrap.py`](studies/_bootstrap.py), which finds the repo
root by the `run_tests.py` marker and publishes `REPO` / `BACKTEST` / `STUDIES` /
`OUTPUTS`. Those anchors exist because `Path(__file__).parent` no longer means
`backtest/` from one level down, and a study that computed its own output path
that way would quietly write into `backtest/studies/outputs/`.

| Driver | What it walks forward | Report |
|---|---|---|
| `wf_momentum_pit.py` | Naive cross-sectional momentum (the plainest rule here) | leaderboard |
| `wf_ram15.py` | RAM-15 — risk-adjusted momentum, 15 names (the FABLE-15 analogue) | leaderboard |
| `wf_rotate3.py` | Keep-Winners Rotation 7/3 — the two-decade survivor | leaderboard |
| `wf_hitpicks.py` | The Bull-Score nine-point family (Hitpicks V6) | leaderboard |
| `wf_relative_strength.py` | Cross-sectional relative strength (CSMOM 12-1) | leaderboard |
| `wf_calm_fresh.py` | Calm-Momentum with a fresh top-N book | leaderboard |
| `wf_csmom_variants.py` | The five Columbia sleeves — **including `mom_lowvol`, the champion** | leaderboard |
| `studies/wf_classical_overlays.py` | TSMOM / intermediate / MACD, DMA ladder, final stack, EQ-STACK | [`CLASSICAL_OVERLAYS_REPORT.md`](../results/reports/CLASSICAL_OVERLAYS_REPORT.md) |
| `studies/wf_mlive_variants.py` | The four momentum-live embellishments nobody had tested blind | [`MLIVE_VARIANTS_REPORT.md`](../results/reports/MLIVE_VARIANTS_REPORT.md) |
| `studies/wf_weighting_overlays.py` | The momentum-live weighting overlays over the plain 7/3 book | leaderboard |
| `wf_gold_overlay.py` | A static gold sleeve over the rotation book — the EQ-STACK question, done blind | leaderboard |
| `studies/wf_regime_stack.py` | A regime-switching crash-hedge stack | leaderboard |
| `wf_swing_methods.py` | The seven podcast swing methods | [`SWING_METHODS_BLIND_REPORT.md`](../results/reports/SWING_METHODS_BLIND_REPORT.md) |
| `wf_fable_swings.py` | FABLE's six event-driven swing sleeves | [`FABLE_SWING_SLEEVES_REPORT.md`](../results/reports/FABLE_SWING_SLEEVES_REPORT.md) |
| `studies/wf_event_alloc.py` | Freeze the swing signal, walk the *book construction* forward | [`EVENT_ALLOC_REPORT.md`](../results/reports/EVENT_ALLOC_REPORT.md) |
| `wf_mtf_trend.py` | Multi-timeframe trend alignment as a portfolio | leaderboard |
| `wf_donchian.py` | Donchian breakout (event mode) as a walk-forward family | leaderboard |
| `studies/wf_cpd_throttle.py` | The changepoint detector as an exposure throttle, with hysteresis | [`CPD_THROTTLE_REPORT.md`](../results/reports/CPD_THROTTLE_REPORT.md) |
| `studies/wf_champion_upgrades.py` | A holding buffer and a four-asset blend over the champion | [`CHAMPION_UPGRADES_REPORT.md`](../results/reports/CHAMPION_UPGRADES_REPORT.md) |
| `wf_all_market.py` | The momentum families on the all-market top-500/750/1000 bands (§6.2) | [`all_market_universes_section.md`](../results/reports/all_market_universes_section.md), [`FULL_GRID_500_750.md`](../results/reports/FULL_GRID_500_750.md) |
| `studies/wf_era_study.py` | The four validated champions over 2000-2016, every parameter pinned (§6.3) | [`ERA_STUDY_1999_2016.md`](../results/reports/ERA_STUDY_1999_2016.md) |
| `wf_capatch.py` | Re-runs the two champions on corporate-action-repaired prices | [`results/record/provenance/pit_validation/PATCH_REPORT.md`](../results/record/provenance/pit_validation/PATCH_REPORT.md) |
| `wf_sectors.py` | Sector classification for the all-market panel, and when to trust it | — |
| `studies/ablate_mom_lowvol.py` | Control: is the volatility screen doing the work in `mom_lowvol`? | — |
| `compare_capatch.py` | Per-fold deltas between a baseline run and its CA-repaired re-run | — |

Most share the fold loop in `wf_family.py`; `wf_momentum_pit.py`, `wf_ram15.py`,
`wf_rotate3.py` and `wf_hitpicks.py` are self-contained. Results are collected in
[`../results/record/WALKFORWARD_LEADERBOARD.md`](../results/record/WALKFORWARD_LEADERBOARD.md).

### 6.1a Strategy → driver → runs → report

§6.1 is indexed by driver. This is the same information indexed by **strategy**,
which is the direction you actually read it in: you have a folder in
`../strategies/` and want to know what produced its number. Every driver path is
relative to `backtest/` and every run directory to `backtest/outputs/`. Each
strategy's own README carries its row as a one-line header, so the two never have
to be read together.

"leaderboard" means [`../results/record/WALKFORWARD_LEADERBOARD.md`](../results/record/WALKFORWARD_LEADERBOARD.md);
every row is also in [`../results/record/MASTER_TABLE_ALL_STRATEGIES.md`](../results/record/MASTER_TABLE_ALL_STRATEGIES.md).

| Strategy | Driver | Blind run | Report |
|---|---|---|---|
| `bollinger_extreme_weekly` | `bband_extreme/run.py` | `bband_extreme/`, `dropin_bband_extreme_nifty500/` | [`BBAND_EXTREME_REPORT.md`](../results/reports/BBAND_EXTREME_REPORT.md) |
| `calm_and_fresh_momentum` | `wf_calm_fresh.py` | `wf_calm_fresh_rerun3/` | leaderboard |
| `champion_blend_lowvol_gold` | `combine/combine.py` blending `wf_mom_lowvol` with GOLDBEES at 0.4 | `blend_momlowvol_gold40_rerun3/` | leaderboard |
| `changepoint_momentum` | `wf_csmom_variants.py --family cpd_lite` | `wf_cpd_lite_rerun3/`, `dropin_cpd_lite_nifty500_wf/` | leaderboard |
| `classic_12_1_momentum` | `wf_momentum_pit.py` | `wf_momentum_pit_rerun3/` | leaderboard |
| `donchian_weekly_breakout` | `wf_donchian.py`, driven by `outputs/wf_swing_donchian_pit_reference/wf_donchian_pit.py` | `wf_swing_donchian_pit_reference_rerun3/`, `dropin_donchian_nifty500_wf/` | leaderboard |
| `fable15_regime_momentum` | `wf_ram15.py` | `wf_ram15_rerun3/` | leaderboard |
| `gold_diversifier_overlay` | `wf_gold_overlay.py` | `wf_gold_overlay_rerun3/`, `wf_gold_overlay_ext_rerun3/` | leaderboard |
| `kaufman_adaptive_swing` | `wf_swing_methods.py --method kaufman` | `wf_swingm_kaufman_leaderboard_rerun3/` | [`SWING_METHODS_BLIND_REPORT.md`](../results/reports/SWING_METHODS_BLIND_REPORT.md) |
| `keep_winners_rotation` | `wf_rotate3.py` | `wf_rotate3_rerun3/` | leaderboard |
| `momentum_low_volatility` | `wf_csmom_variants.py --family mom_lowvol` | `wf_mom_lowvol_rerun3/`, `dropin_mom_lowvol_nifty500_wf/` | leaderboard |
| `multi_timeframe_rs_swing` | `wf_swing_methods.py --method mtfrs` | `wf_swingm_mtfrs_leaderboard_rerun3/` | [`SWING_METHODS_BLIND_REPORT.md`](../results/reports/SWING_METHODS_BLIND_REPORT.md) |
| `relative_strength_vs_index` | `wf_relative_strength.py` | `wf_relative_strength_rerun3/` | leaderboard |
| `sector_rrg_bonus` | `pipeline/run.py` on the drop-in; base score from `wf_ram15.py::compute_cross_section` | `dropin_sector_rrg_nifty500/` | leaderboard |
| `volatility_scaled_momentum` | `wf_csmom_variants.py --family csmom_volscaled` | `wf_csmom_volscaled_rerun3/`, `dropin_csmom_volscaled_nifty500_wf/` | leaderboard |
| `weinstein_stage2_swing` | `wf_fable_swings.py --sleeve stage2` | `wf_swing_stage2_rerun3/` | [`FABLE_SWING_SLEEVES_REPORT.md`](../results/reports/FABLE_SWING_SLEEVES_REPORT.md) |

Three drivers serve more than one strategy — `wf_csmom_variants.py` covers three
of the rows above (plus two families with no strategy folder),
`wf_swing_methods.py` covers two, `wf_ram15.py` is both a driver and the score
`sector_rrg_bonus` builds on. That is exactly why the drivers stay central: there
is no single strategy folder any of them could move into.

### 6.1b The study directories

Nine studies needed more than a driver — a training loop with its own fold
discipline, feature caching and model persistence. Each is self-contained, with
its own `run.py`, its own `tests.py` and (mostly) its own README. All nine are
closed verdicts, so all nine live under `studies/`:

| Directory | Study | Report |
|---|---|---|
| `studies/ml_ranker/` | Gradient-boosted cross-sectional ranker, v1 | [`ML_RANKER_REPORT.md`](../results/reports/ML_RANKER_REPORT.md) |
| `studies/ml_ranker_v2/` | Repaired objectives + holding buffer; the low-vol pool books | [`ML_RANKER_V2_REPORT.md`](../results/reports/ML_RANKER_V2_REPORT.md) |
| `studies/dmn_stock/` | LSTM on a Sharpe loss as a stock-level position sizer | [`DMN_STOCK_REPORT.md`](../results/reports/DMN_STOCK_REPORT.md) |
| `studies/ml_allocator/` | Momentum Transformer allocating across nine sleeves | [`ML_ALLOCATOR_REPORT.md`](../results/reports/ML_ALLOCATOR_REPORT.md) |
| `studies/ml_allocator_nogold/` | The same, with gold and gilt removed | [`ML_ALLOCATOR_NOGOLD_REPORT.md`](../results/reports/ML_ALLOCATOR_NOGOLD_REPORT.md) |
| `studies/ml_mix_timer/` | Anchored monthly equity/gold/gilt/cash timer | [`ML_MIX_TIMER_REPORT.md`](../results/reports/ML_MIX_TIMER_REPORT.md) |
| `studies/leap_cagrfirst/` | CAGR-first selection, wider grids, concentration, skip-month | [`LEAP_CAGRFIRST_REPORT.md`](../results/reports/LEAP_CAGRFIRST_REPORT.md) |
| `studies/leap_fastrev/` | Fast mean-reversion sleeve, changepoint-weighted against slow trend | [`LEAP_FASTREV_REPORT.md`](../results/reports/LEAP_FASTREV_REPORT.md) |
| `studies/leap_voltarget/` | Vol-targeted leverage over the champion blend | [`LEAP_VOLTARGET_REPORT.md`](../results/reports/LEAP_VOLTARGET_REPORT.md) |

Every one of the nine reports a **mechanical control** alongside its model or
variant, and in every case the control won. That is the finding, not a footnote —
see [`../results/record/STORY.md`](../results/record/STORY.md) §5 and §6.

### 6.1c `combine/` — blending runs

`combine/combine.py` takes any number of run directories or price CSVs with
weights and produces a blended NAV under the same output contract, so a blend can
be reported and compared like any other run. `combine/sweep_overlay.py` sweeps one
component's weight across a grid. This is what produced `blend_momlowvol_gold40`
(25.24% / 1.77 / −24.6%), the best risk-adjusted row in the repo.

**Read `combine/README.md` before quoting a blend.** NAV-level blends are not
re-costed at the daily rebalance a constant weight implies, so every blend row is
optimistic by that amount — and two directories under `combine/outputs/`
(`engine_rundir_gilt`, `columbia_pair_smoke`) are code-path smoke tests that read
like 15-17% strategies and are deliberately excluded from every results table.

### 6.1d `pipeline/` — the drop-in layer

One `.py` file is one strategy; one command runs it on every universe, walks it
forward blind, benchmarks it, renders the report and registers it in the web app.
This is the supported way to add a strategy — you should not need to write a new
`wf_*.py`. Full contract in [`../results/record/provenance/PIPELINE.md`](../results/record/provenance/PIPELINE.md).

For existing strategies, `python3 backtest/run_strategy.py list` is the single
catalog and `python3 backtest/run_strategy.py run <folder> ...` is the front
door. It automatically sends native strategies through `pipeline/run.py` and
the five intentional composite/stateful rules through their dedicated runners.

It is glue, and glue that changes the answer is a bug, so the claim is tested:
`strategies/momentum_low_volatility/strategy.py` re-states the champion rule in the
drop-in contract's terms and its walk-forward reproduces `outputs/wf_mom_lowvol`
**bit for bit** — CAGR 28.8876%, Sharpe 1.4376, identical parameters in all ten
folds, max NAV difference over 2,360 sessions **0.0**.

### 6.2 Beyond the Nifty 500 — `wf_all_market.py`

All of the above trade the point-in-time Nifty 500. `wf_all_market.py` runs the
same three momentum families against the survivorship-free all-market database
instead, over the supported top-500 / 750 / 1000 liquidity universes:

```bash
python3 wf_all_market.py --family rotate3 --universe top1000 \
    --out outputs/wf_rotate3_top1000
python3 studies/report_all_market.py --append ../results/WALKFORWARD_LEADERBOARD.md
```

It imports the strategy code from the three per-family drivers rather than
copying it, so a run here and a run there differ in exactly two things: the price
panel (`data/db/all_market_adjusted.parquet`) and the universe. `--family` is one
of `momentum` / `ram15` / `rotate3`; `--universe` is one of `top500`, `top750`,
or `top1000`.

The panel and universe plumbing lives in `all_market_data.py`, whose
`AllMarketUniverse` duck-types `data_api.Universe` (the engine only ever calls
`eligible_on`, `eligible_panel` and `label`). Month-end band membership is
forward-filled from the month-end **inclusive**, which is causal because the
band ranking uses turnover through that session's close.

The price database begins 1994-11-03. Full-width universe support begins at
1995-05-31 for `top500`, 2004-07-30 for `top750`, and 2007-01-31 for `top1000`.
Compare widths over the same requested window; the loader refuses an earlier
start instead of silently shrinking the universe.

### 6.3 Before 2017 — `studies/wf_era_study.py`

Everything above is measured on one regime. `studies/wf_era_study.py` runs the validated
champions over **2000-01-01 → 2016-12-31** on the back-extended all-market panel,
with **every parameter pinned at the value that strategy's own published
walk-forward already selected** — nothing is tuned, so it is a pure out-of-sample
read.

```bash
python3 studies/wf_era_study.py --strategy all --universe top500 --warmup-start 1997-01-01 \
    --first-test-start 2000-01-01 --end 2016-12-31 --test-months 12 \
    --cost-model groww --sensitivity-bps 25 --min-turnover-cr 1.0 \
    --out outputs/era_study_2000_2016
python3 studies/report_era_study.py --run outputs/era_study_2000_2016 \
    --out ../results/reports/ERA_STUDY_1999_2016.md
```

It ships its own sensitivity runs (a ₹0.25 cr liquidity floor, and a version that
stands aside after every residual >40% move) because the answer depends on both.
**The rank order inverts against the modern window** — read
[`../results/reports/ERA_STUDY_1999_2016.md`](../results/reports/ERA_STUDY_1999_2016.md) before
quoting any leaderboard row as a forecast.

### 6.4 Reproduce anything

Every number in this repo traces to a run directory, and every run directory
traces to a command. The chain:

```bash
# 1. Find the run directory for the number, in the master table's "Run dir" column
#    ../results/record/MASTER_TABLE_ALL_STRATEGIES.md

# 2. Find the driver: each report carries its own reproduce block. E.g.
cd backtest
python3 wf_csmom_variants.py --family mom_lowvol --out outputs/wf_mom_lowvol
python3 studies/wf_classical_overlays.py --study dma --out outputs/wf_dma_ladder
python3 wf_swing_methods.py --method taylor --costs leaderboard \
    --out outputs/wf_swingm_taylor_leaderboard

# 3. Re-derive the whole master table from what is on disk
python3 collect_all_metrics.py          # -> ../results/all_metrics.json

# 4. Render a report for any run
cd ../results/app/visualiser && python3 plot_report.py \
    ../../../backtest/outputs/wf_mom_lowvol \
    --benchmarks NIFTY500,NIFTY_MIDCAP150
```

The ML and leap studies run from their own directories: `cd studies/ml_ranker_v2
&& python3 tests.py && python3 run.py`. Run their tests first — they are fast, and
they pin the causality guarantees the results depend on.

**Run the suites through `run_tests.py` from the repo root, never a bare
`pytest`.** Three harness styles are in play; the script-style suites record
results with a `check()` helper that appends to a list instead of asserting, so
anything pytest collects from them passes **unconditionally** — a green tick with
no evidence behind it. `../results/record/provenance/PIPELINE.md` §5 has the detail.

---

## 7. Performance

Measured on the real parquet (1,239 symbols, 1,529 sessions from 2020-06-01 to
2026-07-24), system python3 on this machine:

| run | time |
|---|---|
| `load_ohlcv()` (whole parquet → 1,239 frames) | ~4 s |
| portfolio mode, monthly, full period | ~5 s |
| event mode, vectorised signals, PIT (21,420 signals) | ~19 s |
| event mode, vectorised signals, full watchlist (42,202 signals) | ~27 s |
| `generate_signals` callable path | ~26k symbol-bar evaluations/s |

The callable path costs roughly 70 s for the whole watchlist over the full
period — fine for research, but write a vectorised builder for anything you plan
to sweep, and pin it against the callable the way the Donchian test does.

## 8. Tests

```bash
python3 tests/test_engine.py     # plain script, prints PASS/FAIL per test
python3 tests/test_ported.py
python3 -m pytest tests/ -q      # both files
```

`test_engine.py` — 23 tests, ~17s. Hand-computed cost accounting for both modes
(including Groww's itemised charges to the paisa), gross-vs-net NAV consistency,
stop-first and gap-fill precedence, slot-cap and slot-release regressions,
calendar-split reconciliation, the callable-vs-vectorised equality check, and
both demo strategies end-to-end on real data with the output contract asserted
column by column.

`test_ported.py` — 7 tests, <1s, entirely synthetic. Pins the rules the two
ported strategies are easiest to break silently: each leg of the rotate3 trend
gate isolated by a series that fails only that leg, the keep-top-25 and
keep-at-most-7 incumbency rules, the hitpicks nine-point score hand-computed on
crafted series (9, 8, 4, 1, 0 and NaN), the tier-9-before-tier-8 pick order, the
four cash-overlay tiers with their boundaries, the monthly pick freeze, and the
weekly stop-loss exit.

Seven of them are regressions pinning bugs an independent audit reproduced:
entry-bar pre-fill exits, the no-chase reference price, the long-only guard
running after weights were filtered, `entry_valid_days` never scanning past the
first bar, the missing per-symbol position cap, back-filled benchmark history,
and inert risk sizing. One more covers the corporate-action glitch filter
(a synthetic 60% collapse is excluded, and returns when the filter is off).

Three of them attack lookahead specifically:

1. `test_no_lookahead_entry_window` — a symbol whose trigger is only touched two
   sessions after the entry window closed. A cheating engine books that trade;
   the honest one books nothing.
2. `test_no_lookahead_signal_slice_is_causal` — every callback slice ends exactly
   on its decision date.
3. `test_truncating_the_future_does_not_change_the_past` — the decisive one, on
   real data. Both modes run twice, once against the full parquet and once
   against a store physically truncated 18 months earlier, and the overlapping
   NAVs, trades and signals must be **bit-identical**. Any leak of future
   information into a decision would show up here as a difference. Verified at
   full scale too (1,239 symbols, 1,121 overlapping sessions, 912 trades, 16,519
   signals): zero difference, exactly 0.0.

---

## 9. Caveats

Read these before quoting any number from this engine.

- **Warm-up.** Canonical runs load history before `--start`, so custom starts do
  not erase indicator warm-up. Eligibility also has an explicit, causal
  per-security observed-close gate: each strategy pins `min_history_days` to
  its longest implemented feature (for example 253 bars for a 252-session
  momentum return, 280 for the shared 12-1/volatility feature set). Therefore
  an IPO cannot enter merely because the market calendar has existed for years.
  A universe can still begin only when its causal membership band is full; the
  loader fails closed before that boundary. Changing a strategy's longest
  lookback requires changing its declared history gate and rerunning results.
- **Calendar.** Canonical equity stores use the generation-bound NIFTY50 session
  index from `indices.parquet`. The calendar is not inferred from a percentage
  of whatever symbols happen to be loaded, so extending a run to include future
  listings cannot change historical sessions or positional lookbacks.
- **Daily bars cannot resolve intraday order.** When a bar spans entry, stop and
  target, the engine books the pessimistic path (stop-first). Real fills may
  differ either way.
- **Survivorship.** Every supported universe is causal: `nifty500` uses official
  point-in-time membership, while `top500` through `top1000` use dated liquidity
  bands. The unscreened current watchlist is not an engine universe.
- **Suspension/delisting is explicit and conservative.** A held name may carry its
  last tradable mark for at most `max_stale_sessions` (default 5). It is then
  removed at the configured `stale_recovery_pct` (default 0%, a full write-off),
  with the recovery and reason recorded. The engine never pretends to sell at a
  permanently stale exchange price. Historical exchange records cannot always
  distinguish a temporary suspension from a permanent delisting, especially
  before 2002, so the recovery rule is a model assumption and must stay visible.
- **Corporate-action repair is canonical, but old-history residuals remain.**
  `data/db/all_market_adjusted.parquet` is the sole default price panel and already
  contains every accepted repair; active runs do not apply a separate `_capatch`
  layer. Three official actions remain deliberately refused because the official
  factor conflicts materially with the tape, and pre-2010 residual jumps are
  noisier. `--causal-glitch-filter` is an optional date-local quarantine for a
  newly observed jump. Whole-window `--glitch-filter` remains rejected by honest
  pipeline/walk-forward entry points because a future jump cannot erase a symbol
  from earlier folds.
- **Unresolved corporate-action risk is date-local.** The default `known_only`
  policy quarantines new entries around the reviewed unresolved/refused event ledger.
  If a position is already held, the engine forces an explicit `ca_risk_exit` on the
  next executable session: EVENT exits at the open and PORTFOLIO exits at that session's
  close. If the security has no executable bar, the exit remains pending; the engine does
  not invent a settlement price. `all_flagged` is the wider pre-2010 sensitivity policy,
  not the canonical default.
- **Costs are itemised, but still a model.** The default `--cost-model groww`
  charges real per-order Indian delivery charges (§2.1); `--cost-model flat`
  restores the old symmetric `--cost-bps`. Neither has a market-impact model, and
  cash earns 0%. Because the Groww model has rupee-denominated components, its
  bps cost depends on `--capital` — halve the capital and the fixed charges
  double in bps terms.
- **Slot dropping dominates event-mode NAV.** Only the candidates that find a
  free slot ever trade — in the 2026 demo window that was 129 of 1,815 signals,
  and over the full period 1,298 of 21,177. The `score` ordering therefore shapes
  the result independently of the entry rule: replaying one identical signal set
  with `score` = 126-day momentum gives -21.1% CAGR versus -18.2% with `score`
  zeroed (alphabetical tie-break). That spread used to be far wider (-22.8% vs
  +2.5%) before `max_positions_per_symbol` stopped single names from taking
  several slots. Judge a scanner on `candidates.csv` — every candidate that
  triggered and its outcome, slot or no slot — and treat the NAV as one
  particular capital-allocation policy layered on top.
- **The demo strategies are plumbing proofs, not recommendations.** Numbers in
  `outputs/` are what the rules actually produced, including the losing ones.
