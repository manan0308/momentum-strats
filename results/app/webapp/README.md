# results/app/webapp/ — Momentum Backtest Lab

One-command local UI over the whole stack: pick a strategy, set rebalance frequency
(weekly / monthly / quarterly), costs (Groww itemized or flat bps), slippage, capital,
the canonical top-500 universe by default (or top750/top1000 at their fixed
accuracy boundaries, plus explicit PIT Nifty-500 compatibility), blend in a
*second strategy* at a chosen weight, and add
Gold / Silver / Gilt sleeves with sliders — then Run. The full visualiser report renders
inline; past runs sit in a sidebar with multi-select compare.

Every run is measured against NIFTY500, NIFTY_MIDCAP150 and NIFTY_SMALLCAP250 by default —
a momentum book's real question is whether it beat the size segment it fishes in, not just
the broad index. The CAGR tile carries the primary benchmark's CAGR over the identical
window and the gap in percentage points beneath it. Deselect every index for none.

```bash
cd results/app/webapp && python3 serve.py     # opens http://127.0.0.1:8787
```

Everything stays on this machine: the server binds 127.0.0.1 only, never runs a shell,
and only ever spawns the four repo CLIs (`run_backtest.py`, `combine.py`,
`plot_report.py`, `compare_runs.py`) with validated argv.

## How it works

- `capabilities.py` parses each CLI's `--help` at startup — the UI only offers flags and
  choices the CLIs actually have, so engine upgrades appear here with no code change.
- `runconfig.py` is the single trust boundary: every browser field becomes a bounded
  number, ISO date, or catalog id. Strategies are ids resolved against a repo scan
  (engine builtins, existing run dirs under `backtest/outputs/`, FABLE-15 NAV, and the
  six Columbia book NAVs from `results/prior_research/navs/columbia/`). Unsupported
  archived top1500 runs are excluded from the active catalogue. Run dirs whose
  `summary.json` says `portfolio-walkforward` are labelled `[walk-forward OOS]`; the
  engine's throwaway `smoke_*`, `wf_smoke` and `demo_donchian*` fixtures are hidden.
- `pipeline.py` runs up to four subprocesses per job (engine → engine2 when two strategies
  are blended → blend → report; each builtin sleeve gets its own engine run), caches
  by SHA1 of config + CLI capabilities + a SHA-256 content fingerprint of the engine,
  selected strategy and loader code, combiner, visualiser, entity-lineage ledger,
  ranked-universe manifests, selected source runs/NAVs and actual price, universe,
  overlay, calendar and benchmark inputs in
  `results/app/webapp/runs/<key>/`, and keeps stderr tails
  so failures show a reason, never a spinner.
- `serve.py` + `ui.html` — stdlib HTTP server + a single self-contained page in the
  visualiser's design system. Static serving is restricted to `results/app/webapp/runs/`
  and `results/app/webapp/compare/`.

### Cache migration

Cache schema v4 adds the explicit universe to the v3 runtime dependency graph. Completed v1/v2/v3 run
directories remain readable in history, but are never reused for a new submission;
the first v4 submission computes a new key and run directory. Once old reports are no
longer useful, stop the server and remove only the obsolete directories under
`results/app/webapp/runs/`. Never copy an old `job.json` into a v3 directory: its key
does not attest to strategy code, entity lineage or every market-data input.

## Tests

```bash
cd results/app/webapp && python3 tests/test_webapp.py
```

Covers config validation (bounds, enums, traversal ids, cache-key stability, benchmark
defaults), capability re-detection (all four engine builtins, quarterly, cost models,
slippage), the run-dir catalog (walk-forward labels, hidden smoke fixtures), the
vs-benchmark subtitle's inputs, the `ui.html` literals, the strategy+strategy sleeve
(self-blend rejected, weight bounds, weight splits, cache-key effects) and a live
end-to-end pass: server boot, blend run with gold against all three default indices,
Groww-cost quarterly engine run, a two-strategy blend, report + comparison serving,
cache hit, and path-traversal probes.
