# `backtest/combine` — strategy blender and overlay sweeper

Blend several strategy equity curves into one portfolio, optionally with
gold / silver / gilt sleeves, and see whether the blend actually improves
anything. Output follows the same run contract as the backtest engine
(`equity_curve.csv` + `summary.json` + `config.json`), so a blend is directly
comparable with — and consumable by the same tools as — an engine run.

```
combine.py         blend N components into one portfolio
sweep_overlay.py   sweep one overlay asset's weight 0..50% against a base strategy
loaders.py         component spec parsing + tolerant NAV/OHLCV loading
blend_metrics.py   compatibility imports from the shared `../metrics_contract.py`
tests/test_combine.py
```

Python 3.12, pandas, numpy. Nothing here writes outside `backtest/combine/`, and
`data/` is only ever read.

---

## 1. Quick start

```bash
cd "REPO/backtest/combine"

# 70% FABLE-15 + 30% gold, rebalanced monthly at 10bps
python3 combine.py \
    --component "FABLE15:../../strategies/fable15/results/nav_full.csv:0.7" \
    --component "GOLD:index:ETF_GOLDBEES:0.3" \
    --allow-legacy-components \
    --rebalance monthly --cost-bps 10 \
    --out outputs/fable15_gold

# does gold help at all? sweep 0,5,...,50%
python3 sweep_overlay.py \
    --base "FABLE15:../../strategies/fable15/results/nav_full.csv" \
    --overlay "GOLD:index:ETF_GOLDBEES" \
    --allow-legacy-components \
    --weights 0:50:5 --rebalance monthly --cost-bps 10 \
    --out outputs/sweep_fable15_gold

python3 tests/test_combine.py
```

---

## 2. Component path forms

Each `--component` is `NAME:path:weight`, with an optional fourth field naming
the value column (`NAME:path:weight:ColName`). The spec is parsed from the
right — the weight is the trailing field that parses as a number — so a path
containing `:` still works. Weights must sum to **1.0**; percentages are
rejected with a hint.

By default, every component must be either a canonical `index:NAME` asset or a
strict-v2 run directory whose manifest, full file inventory and SHA-256 hashes
validate. A tampered run, an implicit-v1 run directory, and a bare CSV all fail
closed. `--allow-legacy-components` is the only escape hatch for historical
comparisons: it accepts implicit-v1 directories and bare CSVs and labels the
published summary/config as `explicit-legacy-override`, including the names of
the affected components. It does not make those inputs v2 evidence.

`path` may be any of:

| Form | What is read | Example |
|---|---|---|
| **Canonical index asset** | `close` for one key in `data/db/indices.parquet` | `GOLD:index:ETF_GOLDBEES:0.3` |
| **Strict-v2 run directory** | validates its manifest/provenance, then reads `equity_curve.csv` (`date,nav`) | `MOM:../outputs/demo_mom126_top15_pit_v2:0.5` |
| **Implicit-v1 run directory** | `equity_curve.csv`; requires `--allow-legacy-components` | `MOM:../outputs/wf_mom_lowvol:0.5` |
| **date,value CSV (legacy/explicit)** | first column = date; requires `--allow-legacy-components` | `FABLE15:../../strategies/fable15/results/nav_full.csv:0.7` |
| **OHLCV CSV (legacy/explicit)** | the `close` column, rebased; requires `--allow-legacy-components` | `GOLD:/path/to/compat/GOLDBEES.csv:0.3` |

Value-column detection, in order: an explicit `--nav-col` / fourth field → a
full `open,high,low,close` set (uses `close`) → a column named `nav` → the only
other column in a two-column file → otherwise an error listing the available
columns. This tolerance matters because the real strategy NAV files were written
by pandas with an unnamed index, so their header is literally `,0` or `date,0`
rather than `date,nav`.

NAVs and prices are handled identically — only returns are used — so mixing a
strategy NAV with an ETF price series is fine.

A series is rejected (never silently repaired) if it has unparseable dates,
duplicate dates, non-positive values, or fewer than two usable rows.

**Timezones.** Date columns are normalised to tz-naive on load (a tz-aware
column keeps its local wall date, so `2020-01-01T00:00+05:30` becomes
`2020-01-01`). Without this, mixing a tz-aware component with a tz-naive one —
or with the reference calendar — died on a raw pandas
`Cannot compare tz-naive and tz-aware timestamps`.

> **Note on `strategies/columbia/results/`:** as of this writing it contains only
> summary/grid CSVs (`MASTER_TABLE.csv`, `*_grid.csv`, `final_stack_yearly.csv`,
> …) — there is no daily equity series in there to blend, so nothing in that
> folder is usable as a component yet. The moment a columbia run emits a
> `date,value` daily series, the generic loader reads it as-is (use `--nav-col`
> if it has more than two columns).

---

## 3. Calendar, window and late starts

**Calendar.** Components are aligned onto the sessions of a reference index —
by default `index:NIFTY500` from `data/db/indices.parquet`, override with `--calendar` — using
a forward fill. So if an ETF did not trade on an index session (holiday
mismatches between the NSE cash calendar and an ETF's own trading days), it
simply earns **0% that day** rather than shifting the whole series forward by
one. Component dates that are not reference sessions are dropped. Forward fill
is bounded to five consecutive sessions by default; a longer internal gap is
rejected rather than treating a stale component value as tradable indefinitely.
Use `--max-ffill-sessions` only when the longer gap is deliberate. Every summary
and config records observed, filled and maximum-consecutive-gap counts.

**Density guard.** Because those dates are dropped, a reference calendar
*coarser* than the components is silently destructive: feed a monthly calendar
to daily components and you get fewer, larger returns, which rescales every
risk metric (a Sharpe of 1.82 became 8.43 in testing). So if any component has
more than **5%** of its own in-window dates missing from the reference calendar,
the run hard-errors naming that component. Override with
`--allow-sparse-calendar` if you genuinely mean it. For reference, the real
overlays are comfortably inside the limit — the worst, GILT5YBEES, misses 4
sessions out of 1,309 (0.3%).

**Window end.** Always the **earliest** last date across components. Past that
point a component would have to be invented. This is why blending FABLE-15
(ends 2026-07-10) with GOLDBEES (ends 2026-07-24) produces a blend ending
2026-07-10 — not a gold-only tail.

**Window start.** By default the **latest** first date, i.e. the blend starts
only once every component exists. With `--allow-late-start` it starts at the
**earliest** first date instead, and a component that does not exist yet has its
weight **held in cash at 0%** until its series begins; the one-off conversion of
that cash into the asset on its first live session pays `cost_bps`. No cash
yield is assumed.

⚠️ **`--allow-late-start` is a footgun on its own.** GOLDBEES starts in 2007 but
FABLE-15 starts 2020-07, so a bare `--allow-late-start` blend of the two runs
from 2007 with 70% of the book sitting in cash for thirteen years — technically
what you asked for, and a meaningless CAGR. The tool tells you rather than
hiding it: components in cash for more than 25% of the window trigger a stderr
warning, and every summary reports `invested_weight_at_start` and
`pct_sessions_in_cash`. Pair the flag with `--start`:

```bash
# silver only lists 2022-02, but the blend should still start with FABLE-15
--allow-late-start --start 2020-07-01
```

`--start` / `--end` only ever tighten the window; they cannot invent data.

---

## 4. Rebalancing and costs

`--rebalance monthly|weekly|none`. Monthly and weekly restore target weights at
the **close of the last session of each calendar month / ISO week**. The first
and last sessions of the window are never rebalance dates (rebalancing on the
final session would only burn a cost). `none` lets the weights drift — a pure
buy-and-hold blend after its opening acquisition. Components already live at
the start pay one buy-side cost, the same as a late sleeve when it becomes live.

`--cost-bps` is charged **per side on the traded notional**, so a rebalance
costs

```
cost = sum_i | target_value_i - held_value_i | * cost_bps / 10000
```

Both the buys and the sells pay: moving 2.5% of the book out of equities and
2.5% into gold trades 5% of notional and pays 5% × 10bps = 0.5bps of NAV. The
cost is deducted from NAV, then the sleeves are set to their post-cost targets.
Moving *cash* for a not-yet-live sleeve is free.

### How cost is reported

The shared engine/combine contract gives `total_cost_pct` one definition:

```
total_cost_pct = (1 - net_final / gross_final) * 100
```

This terminal friction drag is directly comparable with an engine run.
`explicit_cost_rate_pct = sum_t(cost_t / nav_t) * 100` remains available for
fee-budget analysis; it is not presented as return drag. `cost_breakdown` and
`total_cost_inr` use the configured capital reporting base (default ₹10 lakh).

`attribution.csv` is the one place that deliberately keeps the window-opening
NAV as its base — including its `cost_pct` column. That is what makes the
columns *additive* (`components − cost = total_return_pct` exactly), so its cost
figure is a contribution-to-return in nav[0] units and will not match
`total_cost_pct`. Both are right for their own job.

---

## 5. Outputs

Written to `--out`:

| File | Contents |
|---|---|
| `equity_curve.csv` | `date,nav,nav_gross`, daily, both start at 1.0 |
| `summary.json` | engine contract metric block (`cagr_pct`, `sharpe`, `sortino`, `max_drawdown_pct`, `calmar`, `total_return_pct`, `ann_vol_pct`, `n_sessions`, …) plus `weights`, `n_rebalances`, `total_cost_pct`, `turnover_pct_per_yr`, `weight_drift_max_abs_pct`, per-component `component_metrics`, `attribution_pct`, and the late-start fields |
| `config.json` | full config echo: argv, cost convention, calendar, window rule, and each component's resolved source file and value column |
| `artifact_manifest.json` | v2 contract identity plus SHA-256, size and path for every published artifact; written last after strict validation |
| `components.csv` | per component: `nav_<NAME>` (rebased to 1.0 at its first live session, NaN before) and `weight_<NAME>` (the **drifted** weight at that close, *before* any rebalance that day), plus `nav_blend`, `traded_notional`, `cost` |
| `attribution.csv` | per calendar year and `ALL`: each component's contribution to return, the cost drag, and the total |
| `yearly_returns.csv` | calendar-year net returns |

**Sortino uses the Bawa-Lindenberg convention** — downside deviation is
`sqrt(mean(min(r, 0)^2))` annualised by `sqrt(252)`, averaging squared
shortfalls over *all* observations. The tempting alternative,
`returns[returns < 0].std()`, is a *demeaned* dispersion of the losses, which
measures how varied the losing days were rather than how much downside there
was, and inflates Sortino on curves whose losses are few but large. This matches
`visualiser/metrics.py` and `backtest/engine.py` exactly, and the test suite
asserts equality against the visualiser on a fixed synthetic curve so the three
implementations cannot drift apart.

`win_rate_pct` and `profit_factor` are null and `n_trades` is zero because a
blend has no security-level trade ledger. `exposure_avg` is the average weight
allocated to live component sleeves (not look-through exposure inside each
strategy NAV). Non-finite metrics serialise as JSON `null`, matching the engine.

**Attribution is exact, not approximate.** For any window,
`sum(component contributions) - cost = the NAV change`, because each day's
contribution is measured as the component's *value* change scaled by the
window's opening NAV. The tests assert the identity on both synthetic and real
data.

---

## 6. Worked example: FABLE-15 + gold + silver

```bash
python3 combine.py \
    --component "FABLE15:../../strategies/fable15/results/nav_full.csv:0.6" \
    --component "GOLD:index:ETF_GOLDBEES:0.2" \
    --component "SILVER:index:ETF_SILVERBEES:0.2" \
    --allow-legacy-components \
    --rebalance monthly --cost-bps 10 --allow-late-start --start 2020-07-01 \
    --out outputs/fable15_gold_silver
```

Window 2020-07-01 → 2026-07-10, 1,497 sessions, 72 rebalances, silver in cash
until it lists on 2022-02-07:

```
  CAGR                35.52%        FABLE15 standalone: CAGR 42.68%  Sharpe 1.63  MaxDD -38.60%
  Sharpe               1.86         GOLD    standalone: CAGR 18.27%  Sharpe 1.07  MaxDD -24.44%
  Sortino              2.59         SILVER  standalone: CAGR 31.74%  Sharpe 1.00  MaxDD -45.01%
  Max drawdown       -21.49%
  Calmar               1.65
  Ann vol             17.41%
  Total cost           0.30% of NAV (per-day normalised), 0.049%/yr
```

Attribution shows what the metals actually bought you — 2025 is the year the
equity sleeve went backwards and the overlays carried the book:

```
period  FABLE15_contrib_pct  GOLD_contrib_pct  SILVER_contrib_pct  cost_pct  total_return_pct
  2021                60.64             -0.75                0.00     -0.05             59.84
  2022                 7.03              2.55                2.12     -0.06             11.64
  2025                -5.28             11.31               22.24     -0.06             28.21
   ALL               330.58             81.51              112.88     -0.98            524.00
```

Trading ~4 points of CAGR (42.7% → 35.5%) for 17 points of drawdown
(-38.6% → -21.5%) and Sharpe 1.63 → 1.86.

### Is that a real effect?

The gold sweep (`sweep_overlay.py`, monthly, 10bps, identical 2020-07-01 →
2026-07-10 window on every row) is monotonic, which is the honest read: gold
costs return and buys risk reduction, and it never adds return.

| Overlay % | CAGR % | Sharpe | Sortino | MaxDD % | Calmar | Cost % |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 42.68 | 1.63 | 2.23 | -38.60 | 1.11 | 0.00 |
| 10 | 40.75 | 1.71 | 2.35 | -33.88 | 1.20 | 0.10 |
| 20 | 38.68 | 1.79 | 2.48 | -29.24 | 1.32 | 0.18 |
| 30 | 36.49 | 1.86 | 2.59 | -24.43 | 1.49 | 0.24 |
| 40 | 34.18 | 1.92 | 2.68 | -19.39 | 1.76 | 0.28 |
| 50 | 31.76 | 1.92 | 2.72 | -16.20 | 1.96 | 0.29 |

Best CAGR is always 0% overlay; Sharpe peaks around 45% and Calmar keeps rising
to 50%. Read it as a risk-preference dial, not a free lunch — and remember this
is one overlay asset over one six-year window that contained an exceptional
metals run, so treat any Sharpe/Calmar improvement as a hypothesis.

---

## 7. Tests

```bash
python3 tests/test_combine.py          # plain python3, no pytest needed; exit 0 = pass
python3 -m pytest tests/test_combine.py -q   # same suite under pytest
```

Both runners work. Standalone, a failed check is recorded and the run continues,
so one invocation reports every failure at once; under pytest each check raises
on the spot so a red test is a real red test (a suite that silently collects
zero tests, or collects them but can never fail, is worse than no suite).

Covers: hand-computed blend NAV for drift, monthly rebalance **with** the cost
deduction, and a zero-cost control; month-end/ISO-week rebalance date selection;
attribution reconciling to the NAV change; weight/spec/series validation errors;
all three path forms including a real engine run directory and a path containing
a colon; the real FABLE-15 + GOLDBEES 70/30 blend against the output contract;
the real 0-50% gold sweep; and the real silver late-start behaviour in all three
modes (strict / bare `--allow-late-start` / pinned with `--start`).

Plus the regressions that pin the conventions above: Sortino equality against
`visualiser/metrics.py` on a fixed synthetic curve, cost normalisation, the
calendar-density guard and its override, and tz-aware date handling.
