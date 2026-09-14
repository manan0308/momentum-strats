# Columbia Momentum

Systematic momentum strategies for Indian equities, adapted from Stefan Zohren's
"Momentum Transformer" research (Oxford-Man Institute; papers 1904.04912, 2105.13727,
2112.08534) to the realities of Indian cash equities: long-only, real Groww delivery
costs, point-in-time Nifty 500 universe, no lookahead.

**Read first:** `STORY.md` (the complete narrative with assumptions, validation and
conclusion), then `docs/FINAL_REPORT.md` (the full and authoritative results), then
`docs/RUNBOOK.md` (how to run it live). The adversarial audit in `docs/AUDIT.md` should
be read before quoting any Sharpe.

## Folder map

```
columbia momentum/
├── README.md, STORY.md          orientation and the full narrative
├── code/                        all source (see below; code/README.md has the index)
├── data/                        all price and membership data (data/README.md explains each)
│   ├── dhan_nifty500/           DhanHQ daily OHLCV, 895 PIT-Nifty500 symbols, to 2026-07
│   ├── dhan_all_nse/            all 2,733 active NSE equities + turnover rank
│   ├── pit_nifty500_package/    validated PIT package: delisted-name prices,
│   │                            membership ledger 2014→2026, TRI benchmarks
│   ├── nse_constituent_snapshots/ Wayback-archived NSE index lists (ex-ante ledgers)
│   └── nse_current_lists/       current NSE constituent lists
├── docs/                        all reports: FINAL_REPORT (authoritative), AUDIT,
│                                MASTER_TABLE, ONE_PAGER, NOTE_2PAGER, RUNBOOK,
│                                IMPLEMENTATION_NOTES
└── results/                     backtest grids (flat CSVs by prefix; results/README.md
    ├── monthly/                 maps each family to its run script), monthly tables,
    ├── plots/                   equity-curve PNGs
    └── signals/                 and ML signal pickles (gitignored, regenerable)
```

## Code map (`code/`)

| File | What |
|---|---|
| `data_layer.py` | `load_panel("github"\|"merged")` → Panel(close, returns, PIT membership). Pickle-cached. |
| `strategies.py` | Paper's classical signals: TSMOM, Intermediate(w), MACD, long-only. |
| `sleeves.py` | New sleeves: csmom rank, momentum∩low-vol, trend-quality, changepoint-lite, 52-wk-high. |
| `backtest.py` | Vol-targeted engine: 1-day signal lag, ex-ante EWM vol, 1/N members, turnover costs, metrics. |
| `rebalance.py` | `resample_signal(sig, "D"/"W"/"M"/"Q")` + long-only transforms. |
| `costs.py` | Groww delivery cost model (~13bps/side) + crude STCG overlay. |
| `dmn.py` / `dmn_v2.py` | LSTM Deep Momentum Network (Sharpe loss) / cost-aware + smoothed variants. |
| `tft.py` | Momentum Transformer (attention-LSTM hybrid) + changepoint-lite features. |
| `boost.py` | Concentration ladder, sleeve ensembles, 200-DMA regime filter. |
| `fetch_dhan.py` / `fetch_all_nse.py` | DhanHQ downloaders (need fresh 24h token in `code/.dhan_token`). |
| `run_*.py` | One runner per experiment; each writes CSVs into `results/`. |

## How to run

```bash
cd strategies/columbia/code        # from the repo root; always run from here
python3 run_classical.py merged      # paper's classical strategies
python3 run_variants.py merged       # frequency × long-only × cost grid
python3 run_sleeves.py               # new sleeves grid
python3 run_dmn.py merged walkforward
python3 run_boost.py                 # ensembles / concentration / regime filter
```

Data refresh needs a fresh Dhan token (24h validity) saved to `code/.dhan_token`,
then `python3 fetch_dhan.py`.

**Note for repo clones:** all raw data IS committed (daily equity prices through
2026-07-24 for the PIT Nifty 500 and all NSE equities; PIT-package prices
validated through 2026-04-24; plus the membership ledger): clone and run, no data setup needed. Only the panel caches and ML signal
pickles are gitignored; they regenerate automatically on first run (panel build takes
a few minutes once, then it's cached). A Dhan token is only needed to EXTEND data
past 2026-07-24.

## Non-negotiable conventions (why these numbers are trustworthy)

1. **Point-in-time universe**: a stock is tradeable only on days it was actually a
   Nifty 500 member (membership ledger, 1,038 historical members incl. delisted).
   The `top1000` experiment measured what ignoring this does: **+9.5 CAGR points /
   +0.48 Sharpe of fake performance** on average.
2. **One-day lag**: signal computed at close t is filled at close t+1, everywhere.
3. **Ex-ante everything**: vol estimates, feature standardization (train stats only),
   date-based validation splits.
4. **Net of real costs**: ~13bps/side Groww delivery + fixed charges; STCG overlay
   available. Cash equity only — this repo holds no futures data.
5. **Degenerate-model checks**: ML positions must be two-sided and non-collapsed;
   configs failing this are flagged, not promoted.

## Headline results (net of costs, PIT universe, 2014 to 2026)

Sharpe is what the engine prints at rf=0. Excess deducts the roughly 6.5% Indian cash
yield and is the honest basis for comparing books that run at different volatilities. See
`docs/FINAL_REPORT.md` and `docs/AUDIT.md` before quoting any single number.

| Book | Freq | CAGR | Sharpe | Excess Sharpe | MaxDD |
|---|---|---|---|---|---|
| Momentum + low-vol top-100 EW | Q | 26.5% | 1.43 | 1.06 | -37% |
| Momentum + low-vol top-100 EW | 2M | 28.4% | 1.54 | ~1.15 | -38% |
| Controlled momentum top-20 | M | 30.1% | 1.51 | ~1.1 | -35% |
| CSMOM top-50 EW | Q | 23.6% | 1.09 | 0.75 | -42% |
| MACD fully invested | W | 21.2% | 1.18 | ~0.8 | -42% |
| Momentum + low-vol, vol-scaled (defensive damper) | M | 12.4% | 1.52 | 0.70 | -16% |
| Blend 50/50 controlled+SMA20 and low-vol top-25 | M | 30.4% | 1.62 | n/a | -22% |
| Blend 40/30/30 (adds low-vol top-100 2M) | mix | 29.0% | 1.68 | n/a | -26% |
| Nifty 500 TRI (buy and hold) | n/a | 14.4% | 0.92 | 0.51 | -38% |
| NIFTY500 Momentum 50 TRI | n/a | 21.8% | 1.07 | ~0.7 | -38% |

Two framing points carried over from the audit and reflected above: the vol-scaled book's
1.52 Sharpe is really 0.70 excess of cash, so it is a drawdown damper rather than a Sharpe
leader, and a best-of-many-configs selection warrants a 0.2 to 0.35 Sharpe haircut, which
lands the equal-weight books at a forward-realistic 20 to 23% CAGR and Sharpe near 1.0 to
1.1. The blends beat every component on Sharpe because the SMA20 sleeve sits in cash about
half the time and is genuinely uncorrelated with the always-invested sleeves. Two-month
rebalancing, not monthly or quarterly, is the sweet spot for the low-vol book; daily never
wins net of costs for any sleeve.

Full tables, the fiscal-year walk-forward holdout, DMN and transformer tiers and all
caveats: `docs/FINAL_REPORT.md`. That report also discusses a futures long-short sleeve
whose code, data and result CSVs were deleted from this repo on 2026-07-27
(`../../docs/DELETIONS.md`) — treat those passages as history, not as something you can
rerun here.
