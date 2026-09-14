# Handoff Notes for Codex

## What you're getting

A reverse-engineered Indian equity momentum strategy with full documentation, original Hitpicks logs, and a validation tool. The stock score is useful against the actual ledger, but the sector-rotation sleeve should be treated as experimental rather than assumed to be the core Hitpicks rule.

## Read order

1. **README.md** — project overview, install, usage
2. **STRATEGY.md** — pure mathematical/rule specification (no code)
3. **METHODOLOGY.md** — development history, what was tried and rejected
4. **HANDOFF.md** (this file) — open issues + checklist

## Current Status

The original Hitpicks data now lives under `data/hitpicks_og/`, including:
- `Hitpicks - Full Trade History.csv`
- `hitpicks historical index values.csv`
- `Timeline and stocks rebalance.csv`

Run:

```bash
python tools/analyze_trade_log.py
```

This writes `results/trade_log_validation/per_pick_validation.csv` and `summary.md`, using the constituent timeline for actual portfolio weights.

Broad-universe scaffolding now exists:
- `tools/dhan_ohlcv_cache.py` builds a resumable Dhan daily OHLCV cache.
- `tools/validate_universe_cache.py` reports Nifty 500/PIT universe and OHLCV coverage.
- `data/universes/nifty500_current.csv` is the current Nifty 500 list.
- `data/universes/nifty500_membership_intervals.csv` is the point-in-time Nifty 500 interval table.
- `data/universes/nifty500_daily_membership.csv` is available locally but ignored because it is large.
- `data/dhan_symbol_overrides.csv` handles current known aliases/renames.

The last Dhan API test returned `DH-901` invalid/expired token, so no stock-level OHLCV has been downloaded yet in this repo. A fresh Dhan Data API access token should be placed in `config/local.env`.

## ⚠️ KNOWN OPEN BUG

The `src/backtest.py` still does NOT reproduce the documented baseline of **28.59% CAGR**. After fixing RSI to Wilder's RSI, current cached output is **25.07% CAGR** — a 3.52 ppt gap.

### What works
- The screener (`src/screener.py`) is correct. The picks it generates match the V6 reference picks.
- The strategy spec in `STRATEGY.md` is correct.
- The data files in `data/` are correct.
- The cache (`results/data_cache.parquet`) contains correct V6 data.

### What's broken
The backtest produces lower returns than the V6 reference implementation across all years:

| Year | Current backtest | V6 reference | Gap |
|---|---|---|---|
| 2022 | +7.85% | +16.01% | -8.16 ppt |
| 2023 | +56.62% | +60.82% | -4.20 ppt |
| 2024 | +48.71% | +50.13% | -1.42 ppt |
| 2025 | -2.64% | -3.31% | +0.67 ppt |
| 2026 | +4.99% | +7.32% | -2.33 ppt |
| **CAGR** | **+25.07%** | **+28.59%** | **-3.52 ppt** |

### Ledger validation findings

- Wilder RSI improves actual Hitpicks entry coverage: score ≥8 now covers 75/102 scoreable stock buys (73.5%).
- The experimental top-10 sector sleeve covers only 46/102 scoreable stock buys (45.1%).
- The constituent timeline shows mean cash/liquid weight at stock entries of 25.8% and median 21.4%.
- All 140 trade-log rows match a constituent timeline weight.

### What I've already verified is identical
- Bull score formula after the RSI implementation fix (9-point: trend × 3, momentum × 3, position × 2, health × 1)
- Cash overlay thresholds (20/30/45/55% based on NIFTY vs SMA200 at +5/0/-3 cutoffs)
- Dynamic position sizing logic (10 if pool≥10, len(pool) if 4-9, top up to 3 minimum)
- Stop-loss rule (Friday only, Close < SMA20 AND RSI < 45)
- Monthly rebalance schedule (1st trading day of month)
- Equal-weighting within equity allocation
- ETF list (14 ETFs covering 12 sectors)
- Stock universe (264 stocks, identical pickle source)
- Sell rule shape (Friday only, Close < SMA20 AND RSI < 45) is preserved.

### Suspects worth investigating

1. **Sector sleeve vs base score**. The current backtest still hard-filters to top-10 sectors. The actual Hitpicks ledger suggests the score has much stronger explanatory power than this hard sector gate.

2. **Ranking inside score tiers**. Alphabetical ordering is deterministic but weak. A Nifty 500 version should rank within score by strength/liquidity features, not ticker name.

3. **Nifty 500 liquidity gate requires OHLCV cache**. Current cache stores only `Close`, so it cannot compute signal-time 60d average rupee turnover.

4. **Cache key is too weak**. It only checks start/end, not universe hash, ETF list, or schema version. This is dangerous before any Nifty 500/OHLCV expansion.

5. **Calendar model**. The actual Hitpicks event dates are not simply first trading day of each month. Use the OG timeline to validate any future rebalance calendar.

### Recommended diagnostic approach

```python
# 1. Pick a specific rebalance date where V6 outperformed dramatically (e.g. 2024-06-03)
# 2. Run V6 reference (in /home/claude/v6_yearly.py) and dump its picks for that date
# 3. Run handoff backtest with verbose logging enabled at the same date
# 4. Diff the two pick lists. The first divergence will pinpoint the bug.
# 5. Common candidates: different sector ranking → different allowed sectors → different candidate pool
```

The V6 reference implementation lives at `/home/claude/v6_yearly.py` (not included in this package — it depends on internal pickle files). Codex should treat the year-by-year V6 numbers in this README as the canonical baseline to match.

## What's safe to assume

- The **strategy spec** in `STRATEGY.md` is correct. Don't deviate from it.
- The **screener output** matches V6. The 2026-04-29 picks (10 score-9 stocks across Capgoods/Defense/Sugar/Power/BuildingMat) are the real V6 picks.
- The **universe** and **ETF list** in `data/*.csv` are correct.

## Once the backtest is fixed

Once you reproduce 28.59% CAGR, the README's performance table is also correct. Update the README only if you change the performance numbers.

## Future work (NOT for this handoff — just documenting what's on the roadmap)

1. Build a Nifty 500 universe file, but skip Microcap 250 for now.
2. Run the Dhan OHLCV downloader once a fresh token is available, then add a signal-time 60d average rupee-turnover gate > ₹2 cr.
3. Re-test the base score without a hard sector gate, then test sector rotation as an additive sleeve/ranking feature.
4. Replace alphabetical tie-breaks with score-strength, trend, liquidity, or risk-aware ranking.
5. Keep the sell rule shape unchanged while validating RSI/date alignment.

## Contact / Context

The strategy was reverse-engineered from the Hitpicks Quant smallcase trading record over multiple sessions. The 28.59% CAGR figure has been independently verified in `/home/claude/v6_yearly.py` against the original 117-trade Hitpicks ledger.
