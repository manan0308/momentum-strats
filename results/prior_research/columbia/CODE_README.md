# code

All Python for the Columbia Momentum project. Run scripts from this folder or the project root. Paths resolve through `DATA_DIR` and the other constants in `data_layer.py`, so data lives under `../data` and outputs land in `../results`. `CONTRACT.md` documents the data contract the code relies on.

## Fetchers (pull raw data into ../data)

| File | Purpose |
| --- | --- |
| `fetch_dhan.py` | Pull DhanHQ daily bars for the Nifty 500 symbols into `data/dhan_nifty500`. |
| `fetch_all_nse.py` | Extend the DhanHQ pull to every active NSE equity into `data/dhan_all_nse`. |
| `fetch_niftytotalmarket.py` | Pull current NSE index membership lists into `data/nse_current_lists`. |

## Data and universe layer

| File | Purpose |
| --- | --- |
| `data_layer.py` | Load price panels and point-in-time Nifty 500 membership into one `Panel` object. Owns all data paths. |
| `pit_universe.py` | Build a synthetic point-in-time broad universe of the top 500, 750 or 1000 names by liquidity. |
| `top1000_universe.py` | Build the top-1000-by-volume-today universe panel. |

## Engine (core backtest primitives)

| File | Purpose |
| --- | --- |
| `strategies.py` | Classical momentum signal generators. |
| `backtest.py` | Vol-targeted cross-sectional backtester. |
| `rebalance.py` | Rebalance-frequency resampling and long-only position transforms. |
| `costs.py` | Indian equity-delivery cost model. |
| `sleeves.py` | Long-only alpha sleeves. |
| `boost.py` | Boost overlay that lifts long-only CAGR and Sharpe. |
| `sweep.py` | Parameter-sweep primitives. |
| `controlled_momentum.py` | Anti-overextension long-only momentum score and books. |
| `dma_ladder.py` | Moving-average overlay ladder with index-level and stock-level filters. |
| `dmn.py` | LSTM Deep Momentum Network. |
| `dmn_v2.py` | Cost-aware Deep Momentum Network with post-hoc signal transforms. |
| `tft.py` | Simplified decoder-only Momentum Transformer. |
| `sector_overlay.py` | Sector-rotation overlays on the selection sleeves. |
| `final_stack.py` | Stack of the regime, sector and controlled momentum edges. |

## Runners (produce ../results tables)

| File | Purpose |
| --- | --- |
| `run_classical.py` | Run the classical momentum strategies end-to-end. |
| `run_sleeves.py` | Evaluate the alpha sleeves against benchmarks. |
| `run_variants.py` | Sweep strategy variants. |
| `run_boost.py` | Run the boost experiments. |
| `run_controlled.py` | Run the controlled momentum strategy. |
| `run_dma_ladder.py` | Run the moving-average ladder. |
| `run_dmn.py` | Drive the LSTM Deep Momentum Network. |
| `run_dmn_v2.py` | Drive the cost-aware Deep Momentum Network. |
| `run_tft.py` | Drive the Momentum Transformer. |
| `run_sector.py` | Run the sector-rotation overlays. |
| `run_top1000.py` | Backtest on the top-1000 universe. |
| `run_totalmarket.py` | Backtest on the NSE total-market universe. |
| `run_totalmarket_exante.py` | Build ex-ante total-market membership from constituent snapshots and backtest. |
| `run_universe_expand.py` | Study how universe size affects the edge. |
| `run_rotation.py` | Run the rotation grid. |
| `run_holdout.py` | Hold-out and meta-strategy selection by fiscal year. |
| `run_sweep.py` | Run the automated parameter sweeps. |
| `run_final_stack.py` | Run the stacked final strategy. |

## Support

| File | Purpose |
| --- | --- |
| `build_master_table.py` | Assemble `results/MASTER_TABLE.csv` across strategies. |
| `make_plots.py` | Generate the charts and `benchmark_comparison.csv`. |
| `CONTRACT.md` | The data contract the code depends on. |
