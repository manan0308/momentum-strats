# strategy_sources/ — the original files the ports still need

On 2026-08-02 the seven prior-project folders under `strategies/` were cut down to the ones
backing the top-10 blind strategies (see [`../../results/record/provenance/DELETIONS.md`](../../results/record/provenance/DELETIONS.md)
§"Pass 5"). Five of them — `fable15/`, `hitpicks/`, `columbia/`, `swing_methods/`,
`sector_rotation/` — were deleted outright.

Before that could happen, the walk-forward ports had to actually be self-contained. Ten of the
twelve were: their entire import closure touches nothing outside `backtest/`. The rest read real
files out of the project folders, and those files live here now. **Nothing in this directory is
a copy — each file was `git mv`'d out of the folder that was deleted, so there is exactly one of
each.**

## What is here and who reads it

| File | Read by | Was |
|---|---|---|
| `sectors_final.parquet` | `wf_hitpicks.py` (as `FALLBACK_SECTOR_PARQUET`, which `wf_sectors.py`, `wf_swing_methods.py` and `wf_classical_overlays.py` inherit through their import closure) | `strategies/fable15/engine/` |
| `hitpicks_universe.csv` | `ported_strategies.py::_load_hitpicks_sectors` | `strategies/hitpicks/data/universe.csv` |
| `swing_methods/*.py` (10 modules) | `wf_swing_methods.py::load_strategy_modules`, which imports them by name and then asserts each `module.__file__` **is** the file on disk | `strategies/swing_methods/` |
| `fable15/sw.py` | `../outputs/verify_sw_port.py`, which diffs the port against the original | `strategies/fable15/engine/` |
| `fable15/{bt.py, 02_sectors.py, sectors.parquet, sector_cache.json, rrg_ratio.parquet, rrg_mom.parquet}` | Nothing automated — see below | `strategies/fable15/` |

## Why the RRG sector-rotation files survive with no consumer

Sector rotation is the one strategy in the keep-list with **no port anywhere in `backtest/`**.
`wf_ram15.py` is the FABLE-15 port, but its docstring (line 27) says in as many words: *"No
sector RRG bonus"* — the port is a deliberately simplified subset. `results/record/provenance/TAXONOMY.md` entry #38
agrees, describing the gate as *"Embedded in #5; never isolated"*, and there is no standalone row
for it in `results/MASTER_TABLE_ALL_STRATEGIES.md`.

So the rule was applied as written: no port, therefore retain the minimal original code that
keeps the strategy runnable rather than the whole folder. That is `bt.py` (`rrg_table()` and
`rrg_stock_bonus()` — it imports only `dataclasses`, `pathlib`, `numpy` and `pandas`, so it is
self-contained), `02_sectors.py` (builds the sector map), and the four data files they produce
and consume.

⚠️ **`02_sectors.py` is a script, not a module.** It fetches from Yahoo Finance in a 12-thread
pool at *import* time and writes `sectors.parquet`. Never `import` it — run it deliberately, and
note that its `ROOT / "symbols.parquet"` input was a symlink to `data/ohlcv/symbols.parquet`
that did not survive the move. Point it at that path before running.

## Rules

- These are **inputs**, not strategies. Nothing here is a walk-forward driver; the drivers are
  the `wf_*.py` files one level up.
- Do not "tidy" `swing_methods/` — `wf_swing_methods.py` asserts the identity of every module it
  imports, so renaming or editing one makes the study refuse to run rather than run differently.
  That assertion is deliberate: it is what stops the port from silently drifting into a
  reimplementation.
- The deleted projects' written records are under
  [`../../results/prior_research/`](../../results/prior_research/), one copy each.
