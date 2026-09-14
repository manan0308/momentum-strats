# Output-writer audit

_Audited 2026-08-09 for engine-v2 publication safety._

Only these paths are active strict-v2 directory publishers:

| Publisher | Transaction boundary | Concurrency/validation |
|---|---|---|
| `backtest/pipeline/runner.py` | sibling staging directory, then directory replacement | per-run advisory lock, interrupted-backup recovery, strict manifest before commit |
| `backtest/run_backtest.py` | sibling staging directory around engine files and optional diagnostics | same lock/recovery, strict engine manifest before commit |
| `backtest/combine/combine.py` | sibling staging directory around the complete blend artifact set | same lock/recovery, strict combine manifest before commit |
| Five `engine=dedicated` strategy dispatchers under `strategies/` | an outer sibling stage around the authoritative combine/WF driver | champion validates the combiner's strict-v2 output; four legacy-shaped WF drivers are finalised and manifested only inside the private stage before commit |
| `backtest/studies/wf_champion_nested.py` | sibling stage around the complete joint-selection study | strict `study_aggregate` manifest before commit; no files are written directly to the final path |
| `backtest/pipeline/run.py` report finalisation | the already-valid run remains usable; report mutation is locked and the recursive manifest is refreshed last | failed/partial reports are removed; concurrent replacement is rejected |

The lock is keyed by the final run path. A second publisher for the same path
fails rather than interleaving. On the next attempt, a single backup left in the
old-directory-to-backup interruption window is restored before a new stage is
created. Unknown stale optional files cannot survive a successful replacement.

## Explicit legacy-v1 writers

The standalone historical research drivers below write multiple files directly.
They may reproduce a legacy run into a **new empty directory**, but they are not
strict-v2 publishers and must not overwrite or be quoted as corrected `*_v2`
evidence:

- `backtest/walkforward.py`, `wf_family.py`, `wf_ram15.py`,
  `wf_momentum_pit.py`, `wf_hitpicks.py`;
- the remaining `backtest/wf_*.py` study drivers when invoked directly (the
  five registered dedicated strategy front doors above add the audited v2
  publication boundary around their authoritative drivers);
- `backtest/bband_extreme/run.py`;
- direct writers under `backtest/studies/`, except the transactional
  `wf_champion_nested.py` entry point above.

`BacktestResult.write()` is a staging primitive used by the active transactional
publishers; calling it directly does not create an atomic directory or a v2
publication. Adding a manifest after a direct multi-file write does not repair
that missing transaction boundary.

Historical directories without a manifest remain immutable implicit-v1 evidence.
A corrected publication must use an active path above and a separate `*_v2` name.

Metric inventories, generated Markdown, scanner caches and provenance tables are
derived single-file or diagnostic outputs, not run directories. They cannot
confer a v2 evidence label.
