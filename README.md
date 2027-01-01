# Momentum Strats

**[Open the backtest explorer](https://www.mananagarwal.in/ai-tinkering/backtests/)** · [AI Projects](https://www.mananagarwal.in/ai-tinkering/)

How much did ₹100 grow under two Indian equity momentum strategies, and how
far did each portfolio fall along the way? Compare **19 ranked historical
runs** over **3,598 trading sessions from 2 January 2012 to 24 July 2026**.
The browser uses published daily portfolio values. You need no account, data
download or broker connection.

## What happened after 24 July?

The **NSE indices** panel tracks 110 trading sessions from the
[24 July 2026 close](https://archives.nseindia.com/content/indices/ind_close_all_24072026.csv)
to the [1 January 2027 close](https://archives.nseindia.com/content/indices/ind_close_all_01012027.csv).
It covers Nifty500 Momentum 50, Nifty 500, Nifty200 Momentum 30, Nifty 50
and Nifty India Internet. The 1-day, 21-day and full-window price returns
exclude dividends. Max fall uses every closing high in this period.

All 22 backtests still end on 24 July. The
[research protocol](explorer/RESEARCH.md#read-before-quoting-a-result)
requires a strategy to be registered before its first test session.
The proposed test period [began on 27 July before registration](results/record/ENGINE_V2_MIGRATION.md),
so the index returns provide market context only. They cannot verify
how any strategy performed after 24 July.

## Compare two strategies

1. Pick a **Universe** and date range. **All sizes** lets you compare across the Top 500, 750 and 1,000 stocks ranked by liquidity. A period button selects a trailing window ending on 24 July 2026.
2. Choose strategies **A** and **B** from the menus or the results table. Switch between **Growth**, **Log scale** and **Drawdown**. Tap the chart or use the arrow keys to inspect a trading day.
3. Open **Calendar returns and strategy rules** for the year-by-year breakdown. **Download daily curves** saves both growth and drawdown series. **Download results** saves the filtered strategy table with links to the original runs.

## Read the numbers

- **Growth** resets both portfolios to ₹100 at the first selected close. The filters use trading dates inside your interval. You need at least two sessions. Changing the dates recalculates the metrics from existing portfolios without rerunning the strategies.
- **CAGR** measures compounded annual growth. For windows shorter than 365 days the cards show total return instead. **Max fall** is the largest decline from a prior peak inside your window.
- **Sharpe** measures mean daily return relative to daily volatility, annualised using 252 sessions with a zero risk-free rate. See the [metric definitions](backtest/metrics_contract.py) and [browser calculations](explorer/site/metrics.js).

## Evidence and limits

The ranking includes [15 common-window runs](results/TOP_STRATEGIES_MATRIX.md),
three repaired Weinstein Stage 2 runs and a separate
[Top 500 equity and gold study](results/reports/CHAMPION_NESTED_G16_REPORT.md).
**Include hindsight studies** shows three additional runs with sector labels
that could introduce future information. They stay outside the ranking.

The universes use historical liquidity rankings, which differ from Nifty
index membership. All runs include modelled fees and five basis points of
slippage. They exclude dividends and full market impact. Researchers used
the same period to develop the strategies over 15 walk-forward test windows.
These hypothetical results cannot establish future performance. No live
prices, orders or investment recommendations are provided.

## Run locally

From the repository root, start a static file server and open
[the local explorer](http://127.0.0.1:8000/).

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory explorer/site
```

For hosting, publish only the five files inside [explorer/site/](explorer/site/)
at a URL ending in `/`. They include derived daily portfolio values.
Individual stock prices and trade logs stay out of the web app.

## Rebuild and verify

The [builder](explorer/build.py) reads the checked-in run summaries, manifests
and equity curves. It verifies SHA-256 hashes, aligns all daily calendars and
checks three full-period metrics against the reports before writing
`explorer/site/history.js`. It uses the Python standard library. Install Node
to enable the browser calculation check for all 22 portfolios.

```sh
python3 explorer/build.py
python3 -m unittest discover -s explorer -p 'test_explorer.py' -v
```

To verify the separate market panel, use Python 3.10 or later and a cache
outside the public site. The [report list](explorer/market.sha256) pins
111 NSE files, including the baseline close. The command checks each
file’s hash, index dates, high and low bounds, and daily changes against
the preceding close before comparing the table with the page.

```sh
python3 explorer/market.py work/index-reports --fetch --check
```

Omit `--fetch` to reuse a complete offline cache. Omit `--check` to
rebuild just the market section from that edition. To review a later
edition, extend the dated checksums, review the end date and session count
in [market.py](explorer/market.py), then run both sets of checks. This
process leaves the original strategy curves and rankings untouched.

## Work with the research engine

The [research guide](explorer/RESEARCH.md) covers the Python 3.12 setup,
the frozen dataset, strategy commands and evidence behind the reports.
The current [dependencies](requirements.txt) and [Modal worker](modal_backtests.py)
include maintenance updates. The published results are unchanged. For
historical provenance, see the original
[dependency pins](https://github.com/manan0308/momentum-strats/blob/9b68b486039a3b0c5ede46bbaeeb0a48c747a266/requirements.txt)
and [worker definition](https://github.com/manan0308/momentum-strats/blob/9b68b486039a3b0c5ede46bbaeeb0a48c747a266/modal_backtests.py).
Those archived versions have known security advisories.
