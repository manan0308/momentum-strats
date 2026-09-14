# results

Output tables from the backtest runners in `code/`. Every runner writes into this folder. Regenerable `.pkl` and `.parquet` artifacts are gitignored. The subfolders `monthly/`, `plots/` and `signals/` hold per-strategy monthly tables, generated charts and saved position or signal series.

Files come in a few families. A `*_grid.csv` is the full parameter sweep for a strategy. A `*_oos2026.csv` is the out-of-sample 2026 leaderboard. A `*_monthly_best.csv` or `*_monthly2026_*.csv` is the month-by-month return of the selected configuration. A `*_vs_*.csv` compares a strategy against a benchmark or another universe.

## Which script produces what

| CSV family | Produced by |
| --- | --- |
| `classical_*` (full_history, oos2026, monthly2026) | `run_classical.py` |
| `sleeves_grid`, `sleeves_oos2026`, `sleeves_vs_benchmarks` | `run_sleeves.py` |
| `variants_grid`, `variants_oos2026`, `variants_top20` | `run_variants.py` |
| `boost_grid`, `boost_oos2026`, `boost_monthly_best` | `run_boost.py` |
| `controlled_grid`, `controlled_oos2026`, `controlled_monthly_best` | `run_controlled.py` |
| `dma_ladder_grid`, `dma_ladder_oos2026`, `dma_ladder_monthly_best` | `run_dma_ladder.py` |
| `dmn_*` (walkforward, oos2026, monthly) | `run_dmn.py` |
| `dmn_v2_grid`, `dmn_v2_monthly_best` | `run_dmn_v2.py` |
| `tft_grid`, `tft_oos2026`, `tft_monthly_best` | `run_tft.py` |
| `sector_overlay_grid`, `sector_overlay_oos2026`, `sector_overlay_monthly_best` | `run_sector.py` |
| `top1000_grid`, `top1000_oos2026`, `top1000_monthly_best`, `top1000_vs_pit` | `run_top1000.py` |
| `totalmarket_grid` and the `snapshot_*` membership files | `run_totalmarket.py` and `run_totalmarket_exante.py` |
| `size_buckets_grid`, `universe_coverage`, `universe_expand_grid`, `universe_overlap` | `run_universe_expand.py` |
| `rotation_grid` | `run_rotation.py` |
| `holdout_by_fy`, `holdout_meta_strategy`, `holdout_selection` | `run_holdout.py` |
| `sweep_floor`, `sweep_frequency_ladder`, `sweep_leaderboard_yearly`, `sweep_march2026` | `run_sweep.py` |
| `final_stack_grid`, `final_stack_oos2026`, `final_stack_monthly_best`, `final_stack_yearly` | `run_final_stack.py` |
| `MASTER_TABLE.csv` | `build_master_table.py` |
| `benchmark_comparison.csv` and everything under `plots/` | `make_plots.py` |
