# fable15/ — FABLE-15, the swing sleeves, SWING-X and EQ-STACK

Copied whole from `~/Desktop/Fable Does Momentum` on 2026-07-26. The parent folder's README
([`../README.md`](../README.md)) carries the verdicts; this file is how to run it.

## What is here

| Path | What |
|---|---|
| `engine/` | The numbered pipeline (`01_clean.py` → `03_features.py` → `07_scan.py`), the FABLE-15 spec, `sw.py` (five swing setups), `09_swingx.py`, `10_stack.py` (EQ-STACK), `02_sectors.py` |
| `results/` | The curves of record: `nav_full.csv`, `nav_oos.csv`, `holdings_full.parquet`, the stack chart |
| `daily_ohlcv.parquet`, `symbols.parquet` | Symlinks to `../../data/ohlcv/` (canonical, 2026-07-24) |

## Running it

```bash
cd engine
python3 01_clean.py && python3 03_features.py && python3 07_scan.py
```

The derived caches (`features.parquet` 167 MB, `ohlcv_clean.parquet` 31 MB) were deliberately
not copied — steps 01 and 03 regenerate them. Expect the first run to take a while.

## Two things to know before you edit anything

**The spec is duplicated in four files.** `06_oos.py`, `07_scan.py`, `10_stack.py` and
`11_stack_scan.py` each carry identical `Params` literals (as `LOCKED` / `SPEC` / `FABLE15`).
They must be kept in sync by hand. The spec was locked 2026-07-14 and lives in `07_scan.py`'s
docstring.

**`04_*.py` does not exist.** `sectors_final.parquet` has no producer script anywhere on this
machine — treat the copied parquet as a frozen input (`results/record/provenance/SOURCES.md` §Known issues).

## What the numbers mean

FABLE's own posture is an **OOS split**: in-sample 2020-07→2023-12, out-of-sample
2024-01→2026-07, stated in `06_oos.py`. That gives **68.3% in-sample, 12.1% out-of-sample, 42.7%
full period** — and the equal-weight benchmark did **14.9%** over that same out-of-sample window.
Quote all three numbers or none.

Under the repo's shared blind protocol these sleeves land far lower — FABLE-15's analogue at
**19.05%**, EQ-STACK at **16.66%**, SWING-X at **3.47%**, and the VCP sleeve that EQ-STACK
allocates 30% to at **0.45%**. See
[`../../FABLE_SWING_SLEEVES_REPORT.md`](../../reports/FABLE_SWING_SLEEVES_REPORT.md) and
the red-flag appendix of the master table. **Never quote 42.7%, 35.0% or 32.5%.**

The five `sig_*` functions in `sw.py` are **not** the same code as the similarly-named scanners
in `scanners/engine/`, despite the names — see `results/record/provenance/TAXONOMY.md` §2b.
