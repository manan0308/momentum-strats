# results/app/visualiser

Turns a backtest run directory into charts, a standalone HTML report and a
machine-readable `metrics.json`. Matplotlib only (Agg backend), no seaborn, no
CDNs — a report is a single HTML file you can email or open offline.

```
results/app/visualiser/
  metrics.py       pure metric computation (no filesystem access)
  runs.py          loading run directories and benchmark index CSVs
  design.py        design tokens + matplotlib theme + figure IO + formatting
  page.py          HTML shell and components (hero, sticky nav, cards, tables)
  plot_report.py   CLI: full report for one run
  compare_runs.py  CLI: overlay several runs
  make_demo.py     CLI: build the demo run from real index data
  demo/            worked example (see "Demo" below)
  tests/           test_visualiser.py, runnable with plain python3
```

Dependency direction is one-way: `metrics` and `design` know nothing about each
other, `page` imports only `design`, and the two CLIs compose all four.

## Requirements

Python 3.10+ with `pandas`, `numpy`, `matplotlib`. Verified against pandas 2.2.3,
numpy 2.1.3, matplotlib 3.10.8 on Python 3.12. If matplotlib is missing:

```bash
python3 -c "import matplotlib"          # check
pip install --user matplotlib           # only if the check fails
```

## Quick start

```bash
cd "<repo>/results/app/visualiser"

# report for one run, benchmarked against two indices
python3 plot_report.py ../../../backtest/outputs/fable15_2026-07-26 \
        --benchmarks NIFTY500,NIFTY_MIDCAP150

# same, custom output directory and rolling window
python3 plot_report.py <run_dir> --out /tmp/report --rolling-window 126

# no benchmarks at all
python3 plot_report.py <run_dir> --benchmarks none

# compare runs
python3 compare_runs.py <run_dir_a> <run_dir_b> <run_dir_c> \
        --out ./comparison --benchmarks NIFTY500 --labels "v1,v2,v3"

# rebuild the demo (real NIFTY_ALPHA50 data) and its report
python3 make_demo.py

# tests
python3 tests/test_visualiser.py
```

Both CLIs print every file they wrote with its size, and exit non-zero on failure.

## Input contract

A **run directory** contains:

| File | Required | Columns / shape |
| --- | --- | --- |
| `equity_curve.csv` | yes | `date,nav` — daily, `nav` starts at 1.0 |
| `trades.csv` | no | `symbol,strategy,signal_date,entry_date,entry_price,exit_date,exit_price,exit_reason,net_return_pct,net_r` |
| `summary.json` | no | `{strategy, mode, start, end, universe, cost_bps, n_trades, cagr_pct, sharpe, sortino, max_drawdown_pct, calmar, win_rate_pct, profit_factor, exposure_avg}` |

Notes on tolerance and failure:

* `equity_curve.csv` is the only hard requirement. A missing `nav` or `date`
  column raises; unparseable rows are dropped with a warning on stderr; duplicate
  dates keep the last row; a non-positive NAV raises (an equity curve cannot hit
  zero).
* `trades.csv` needs `net_return_pct` (percent units, `5.0` means +5%). `net_r`,
  `exit_reason`, `entry_date` and `exit_date` enrich the report when present and
  are skipped when absent. Without `trades.csv` the report says so explicitly
  instead of showing empty trade stats.
* `summary.json` is echoed verbatim into the report's config block. It is never
  used to compute anything — every number in the report is recomputed from the
  equity curve, so a report will disagree with a stale `summary.json` rather than
  repeat it.
* The report label comes from `summary.json` as `"strategy (mode)"`, falling back
  to the run directory name.

## Outputs

`plot_report.py` writes six files into `--out` (default `<run_dir>/report`):

| File | Contents |
| --- | --- |
| `equity_vs_benchmarks.png` | log-scale growth of 1.0, strategy vs each benchmark, each line labelled at its right edge |
| `drawdown.png` | strategy drawdown area with benchmark drawdowns overlaid, worst trough annotated |
| `monthly_heatmap.png` | year x month P&L heatmap, standalone (the HTML uses a native table instead) |
| `rolling.png` | rolling 63-day return vs the primary benchmark |
| `report.html` | the whole report as one page — see below |
| `metrics.json` | every computed number, strict JSON (NaN/inf serialise as `null`) |

`compare_runs.py` writes `comparison_equity.png`, `comparison_drawdown.png`,
`comparison.html` and `comparison_metrics.json`.

### report.html

One page, not a stack of stitched-together sections: a hero header (strategy,
period, universe, benchmarks, costs, mode), a sticky nav that highlights the
section you are reading, and six cards — **Overview** (six key-stat tiles plus the
strategy-vs-benchmarks metrics table), **Equity**, **Drawdown** (chart, worst-episode
table, rolling-return chart), **Monthly P&L**, **Trades**, **Config**.

The three line charts are embedded as base64 PNGs. The metrics comparison and the
monthly P&L heatmap are **native HTML tables**, so they inherit the page's
typography and stay selectable, searchable and screen-reader accessible; every
heatmap cell also carries its exact value in a `title` tooltip.
`monthly_heatmap.png` is still written to disk for pasting elsewhere, but it is not
what the page displays.

## Design system

`design.py` holds every token; `page.py` turns them into CSS. Change a colour or a
spacing step in one place and both the charts and the page follow.

* **Type** — `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica
  Neue", Arial, sans-serif` for UI text; `ui-monospace, "SF Mono", Menlo,
  monospace` for numbers and code. Metric tables use `tabular-nums` so digits line
  up in columns; the big stat-tile figures use proportional figures, because equal-width
  digits look loose at display sizes. System fonts only — nothing is fetched.
* **Chart fonts** — matplotlib cannot resolve the CSS keyword `-apple-system`, so
  `design.resolve_font()` picks the first *installed* family from the same stack.
  On this machine that is **Helvetica Neue** (with Menlo for the mono end labels),
  a close neighbour of the page's SF Pro rather than a pixel-identical match.
* **Colour** — one accent (deep indigo `#4338CA`) carries the strategy everywhere,
  in the charts and on the page. Benchmarks are muted greys separated from each
  other by dash pattern as well as grey step, so identity never rests on colour
  alone. Green/red mean only the sign of a value. The monthly ramp is diverging:
  red pole, neutral grey midpoint, green pole.
* **Comparison mode** needs several strategy identities at once and uses a fixed
  four-hue categorical order (indigo, amber, green, cyan), validated all-pairs for
  colour-vision deficiency; past four runs the hues repeat with a new dash pattern
  rather than inventing a fifth hue.
* **Charts** carry no junk: no top/right spines, a solid hairline horizontal grid
  one shade off the surface, no tick marks, frameless legends, left-aligned titles.

Light theme only — these reports are made to be printed and emailed, and there is a
`@media print` block that drops the sticky nav and card shadows.

## Metric conventions

* Risk-free rate is **0** throughout.
* CAGR uses **calendar** days: `(nav_end/nav_start) ** (365.25/days) - 1`.
* Volatility and Sharpe annualise daily returns with **sqrt(252)**; the standard
  deviation is the sample one (`ddof=1`).
* Sortino divides the annualised mean return by the annualised root-mean-square
  shortfall below zero, averaging squared shortfalls over **all** observations
  (the Bawa–Lindenberg convention), not only the losing days.
* Drawdowns are reported as **positive magnitudes in percent**: `33.29` means
  -33.29%. `max_drawdown` also returns peak, trough and recovery dates; recovery
  is `null` when the curve never regained its old peak inside the sample.
* Calmar is `CAGR / |max drawdown|`, `NaN` when there is no drawdown.
* Monthly returns chain exactly: the first month runs from the curve's own start
  date, so the product of `(1 + monthly)` reproduces the total return, and each
  `Year` cell chains that year's months. A partial first or last month is
  therefore a partial-period return, not a full-month one.
* Profit factor is `gross profit / gross loss`, `inf` when there are no losses
  (rendered as `inf` in HTML and `null` in JSON).
* Insufficient data yields `NaN` metrics; malformed data raises. Nothing is
  silently swallowed — non-fatal problems print `[visualiser] WARNING: ...` to
  stderr.

## Benchmarks

Benchmarks are index CSVs in `<repo>/data/indices/` with columns
`date,open,high,low,close`; the file stem is the benchmark name. Available today:

```
NIFTY50  NIFTY100  NIFTY500  NIFTY_NEXT50  NIFTY_BANK
NIFTY_MIDCAP150  NIFTY_SMALLCAP250  NIFTY_ALPHA50
```

Default when `--benchmarks` is omitted: `NIFTY500,NIFTY50`. The first name is the
**primary** benchmark (the one drawn on `rolling.png`). Pass `--benchmarks none`
to skip benchmarks entirely.

**To add a benchmark:** drop `<NAME>.csv` with a `date` and `close` column into
`data/indices/` and pass `<NAME>` to `--benchmarks`. No code change is needed.
Use `--indices-dir` to read indices from somewhere else. An unknown name warns
and is skipped rather than aborting the report.

How a benchmark is aligned: the `close` column is forward-filled onto the union
of index and strategy dates, reindexed onto the strategy's dates, clipped to the
strategy window, then divided by its first value so both curves start at 1.0.
If the benchmark's history starts *after* the strategy (e.g. `NIFTY_ALPHA50`
begins 2022-02-14, `NIFTY_SMALLCAP250` later than the large-cap indices), it is
rebased at its own first available date and a warning states that the curve is
not comparable over the missing window.

`compare_runs.py` instead rebases every run to the **common window** shared by
all of them (latest start, earliest end) and lists which runs were truncated in
the report. Runs with no overlapping window raise.

## Demo

`demo/` is a worked example built from real data by `make_demo.py`:

* `demo/nifty_alpha50_buyhold/` — buy-and-hold of `data/indices/NIFTY_ALPHA50.csv`
  as a run directory, plus its generated `report/`
* `demo/nifty_midcap150_buyhold/` — the same for NIFTY_MIDCAP150
* `demo/comparison/` — `compare_runs.py` output for the two

`trades.csv` in the demo is that same continuous exposure sliced into
month-long holds at actual index closes, so chaining the trades reproduces the
curve; `net_r` assumes a notional 5% initial risk per trade. It exists to
exercise the trade-stats section — it is not a real strategy, and `summary.json`
says so in its `note` field.

## Tests

```bash
python3 results/app/visualiser/tests/test_visualiser.py   # 14 checks, no pytest needed
```

The suite asserts hand-computed CAGR (`0.4145493070645705`) and max drawdown
(`0.40`) on a crafted deterministic curve, that monthly returns chain to the
total return, hand-computed trade statistics, input validation, and benchmark
rebasing against the real index files. It then runs both CLIs end to end and
checks that every output exists and is non-trivial in size, that the page has its
hero, a nav link and a section for each of the six anchors, key-stat tiles, a
native heatmap table, `tabular-nums` and both system font stacks, exactly three
inlined charts, and no `http(s)://`, `<link>` or `@import` anywhere. It also builds
and reports on the real-data demo. Artefacts go to a temp directory that is
deleted only when everything passes.

## Using it as a library

```python
import sys; sys.path.insert(0, "<repo>/results/app/visualiser")
from runs import load_run
from plot_report import generate_report
import metrics as mx

run = load_run("<run_dir>")
print(mx.curve_metrics(run.nav, run.label).to_dict())
print(mx.monthly_return_table(run.nav))
generate_report("<run_dir>", ["NIFTY500"])        # returns {filename: Path}
```
