# Modal results status

Status as of 2026-08-12: **the final canonical generation is uploaded and its
Modal runtime validation passed**.

The current local generation is `20260812T115652.406683Z-cc4c723088b1`
(manifest `20fad9f7322a63a7fa3dda212eb2486ba2e22282546b22d632f4bd8aecb236cf`).
It binds prices, sector assets, the corporate-action risk ledger and canonical
equity-session calendar. Its pointer SHA-256 is
`e76229910fa40fe3df4728b33253002e005977cb27ab8186ee7b529e66d39327`.
The complete generation was uploaded to the `consolidated-momentum-data` Volume.
`validate_runtime` verified every frozen input SHA-256 and Parquet row count, and
the CLI finished with `App completed` in Modal app run
[`ap-tUJMSYCpjmOVHbLhHMSqjn`](https://modal.com/apps/mananagarwal845/main/ap-tUJMSYCpjmOVHbLhHMSqjn).

Input validation alone did **not** make the research batch publishable; the result also had
to finish and pass local artifact validation. The first nested equity-plus-gold app,
`ap-rwkRqkhjTf4ouY270loIIt`,
was cancelled when its non-detached client reached the three-hour session cap; atomic
publication left no artifact. The exact retry, Modal app
[`ap-ng6wU6cQoilJRfcoq6pRnw`](https://modal.com/apps/mananagarwal845/main/ap-ng6wU6cQoilJRfcoq6pRnw),
completed its 36 parameter combinations across 15 folds. The local artifact
`canonical_g16_champion_nested_parallel_top500_wf_2012_2026` independently passed
strict-v2 validation with zero errors and zero warnings. Its 2012-2026 result is
20.4612% CAGR / 1.1512 Sharpe / -42.9537% MaxDD. This is fold-causal,
research-selected evidence, not an untouched holdout.

The paragraph below records the previous verified Modal generation for audit:

The current local canonical generation is
`20260810T062449.687895Z-c32ea3375bf1`; its `all_market_adjusted.parquet` is SHA-256
`6f58f1957278a0172f8cf5cdba624e2d13a058c6f90a117aec69d3e1b23f0ded` with
2,356 applied corporate actions. `modal_backtests.py` pins this exact generation,
including its pointer, manifest, prices, identities, universes, official and
hybrid sectors, indices, and optional AMFI classification. The complete generation
was uploaded to the `consolidated-momentum-data` Volume and `validate_runtime`
completed successfully in Modal app run `ap-mvLbMBJ1HWR4hRZM2iDFYv`.

Do not weaken the hash check. Any future refresh must upload one complete generation
and pass `validate_runtime` before launching reruns. Downloaded results enter the
local store only through `backtest/import_run_artifacts.py`; that importer requires
a valid v2 artifact manifest and will not overwrite a different local generation.
