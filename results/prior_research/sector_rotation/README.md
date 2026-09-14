# Sector Mapping & RRG Rotation Data (FABLE-15)

Sector data exported 2026-07-18 from the FABLE-15 momentum engine (spec locked
2026-07-14). **This folder is now a pointer, not data.** All five export files were
`md5`-identical to copies already living under `strategies/fable15/`, so the duplicates here
were deleted on 2026-08-02 (git history holds them). The FABLE-15 copies are the ones the
engine actually reads. The generating code lives at
[`../../../backtest/strategy_sources/fable15/02_sectors.py`](../../../backtest/strategy_sources/fable15/02_sectors.py) (builds the mapping)
and [`../../../backtest/strategy_sources/fable15/bt.py`](../../../backtest/strategy_sources/fable15/bt.py) (`rrg_table()` /
`rrg_stock_bonus()` compute the rotation bonus).

A byte-identical copy of `02_sectors.py` used to sit in this folder with data paths
pointing outside the repo. It was deleted on 2026-07-27 as a duplicate — see
[`../../record/provenance/DELETIONS.md`](../../record/provenance/DELETIONS.md). Run the fable15 copy instead.

## Files — where each one now lives

| file | shape | contents | now at |
|---|---|---|---|
| `sectors_final.parquet` | 1242 x 5 | ticker, name, sector, industry, `sector_final` — the mapping consumed by the engine | [`../../../backtest/strategy_sources/sectors_final.parquet`](../../../backtest/strategy_sources/sectors_final.parquet) |
| `sectors.parquet` | 1242 x 4 | raw yfinance sector/industry pull with error flags (pre-cleanup) | [`../../../backtest/strategy_sources/fable15/sectors.parquet`](../../../backtest/strategy_sources/fable15/sectors.parquet) |
| `sector_cache.json` | — | yfinance response cache read by `../../../backtest/strategy_sources/fable15/02_sectors.py` | [`../../../backtest/strategy_sources/fable15/sector_cache.json`](../../../backtest/strategy_sources/fable15/sector_cache.json) |
| `rrg_ratio.parquet` | 1620 x 11 | JdK-style RS-Ratio per sector vs EW universe, daily 2020-01..2026-07 | [`../../../backtest/strategy_sources/fable15/rrg_ratio.parquet`](../../../backtest/strategy_sources/fable15/rrg_ratio.parquet) |
| `rrg_mom.parquet` | 1620 x 11 | RS-Momentum of the RS-Ratio, same panel | [`../../../backtest/strategy_sources/fable15/rrg_mom.parquet`](../../../backtest/strategy_sources/fable15/rrg_mom.parquet) |

`../../../backtest/strategy_sources/sectors_final.parquet` is a live dependency — `backtest/wf_hitpicks.py`
and `backtest/wf_sectors.py` both read it by path. Do not move it.

## RRG methodology (as used by the locked FABLE-15 spec)

Per sector: equal-weight sector index vs equal-weight eligible-universe benchmark.

- RS-Ratio = 100 x (sector/bench) / rolling mean(sector/bench, win)
- RS-Momentum = 100 x RS-Ratio / rolling mean(RS-Ratio, mwin)
- Standard windows (these files): win=63, mwin=21. The locked FABLE-15 score uses
  the **fast** variant (win=40, mwin=10), recomputed at runtime, with quadrant
  bonus +-0.10: Leading +1.0, Improving +0.6, Weakening 0.0, Lagging -1.0 (scaled).

Quadrants: Leading (ratio>100, mom>100), Improving (ratio<=100, mom>100),
Weakening (ratio>100, mom<=100), Lagging (both <=100).

11 sectors: Basic Materials, Communication Services, Consumer Cyclical,
Consumer Defensive, Energy, Financial Services, Healthcare, Industrials,
Real Estate, Technology, Utilities.
