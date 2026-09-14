# Canonical data-refresh writer audit

_Audited 2026-08-09. This records mechanics, not permission to publish the
in-progress corporate-action repair._

Active canonical parquet writers stage on the destination filesystem, reopen
the staged parquet, verify its footer, exact row count and schema, and—when a
`date` column exists—compare the complete serialized date vector with the
in-memory source before `os.replace`. The previous destination remains readable
if serialization, validation, interruption or process logic fails.

Top-level refresh commands hold an advisory lock for their full transaction:

| Refresh family | Lock/publication path |
|---|---|
| 1994-2026 all-market raw/PIT/adjusted/universe builders and session repair | `data/db/.refresh.lock`; atomic parquet/CSV/text, with session repair also rechecking serialized date/symbol keys |
| Compatibility DB builder (`data/tools/build_db.py`) | `data/db/.refresh.lock`; all four parquets use reopened staged publication |
| PIT corporate-action patch derivation | `data/db/.refresh.lock`; patch/audit tables publish atomically |
| Index/defensive-asset refresh, build and coverage manifests | `data/indices/.refresh.lock`; atomic sources, reopened canonical parquet, coverage manifest after validation |
| Dhan/watchlist and AMFI refreshers | their documented refresh lock; atomic cache/CSV/parquet publication |

Transient NSE failures are not committed as holidays, Dhan overlap scale changes
fail closed, and a normal rebuild cannot shorten existing canonical coverage
without an explicit truncation override.

`data/94-26 backtest data/qc/`, `data/tools/export_columbia_layout.py`, and
research-source caches under `backtest/strategy_sources/` are diagnostic/export
writers, not canonical refreshers. Canonical loaders do not accept their files as
replacement market databases.

The 2026-08-09 CA/date repair has cleared its publication hold.  The live PIT and
adjusted panels were reopened from disk and verified at 11,054,059 rows, 7,857
sessions, 1994-11-03 through 2026-08-07, with exact key parity and no invalid or
duplicate dates.  Later repairs must pass the same round-3, hash and coverage
checks before replacing this verified generation.
