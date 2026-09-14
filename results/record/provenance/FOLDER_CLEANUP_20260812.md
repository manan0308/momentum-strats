# Folder cleanup — 2026-08-12

## Outcome

The repository now has a versioned cleanup policy and a single dry-run-first
housekeeping command. The cleanup affected **10,203 files** totalling
**1,225,592,903 logical bytes**. It did not delete or move canonical market
data, immutable data generations, the raw bhavcopy cold archive, strict G14
artifacts, tracked historical outputs, research reports, user-authored research,
Modal downloads, Git history, or the small unsupported top-1500 snapshot.

| Action | Targets | Files | Logical bytes | Result |
|---|---:|---:|---:|---|
| delete rebuildable caches/environment | 62 | 8,395 | 315,765,467 | deleted |
| recoverable quarantine | 3 | 1,808 | 909,827,436 | moved atomically outside repo |
| **total** | **65** | **10,203** | **1,225,592,903** | verified |

The three quarantined paths were:

- `work/all_market_refresh_20260809` — completed refresh diagnostics and bulky
  duplicate scratch panels;
- `results/app/webapp/runs` — generated local UI run history;
- `results/app/webapp/compare` — generated UI comparison cache.

The deleted class consisted only of `__pycache__`, `.pytest_cache`,
`.ruff_cache`, `.mypy_cache`, and `work/qa-venv`. The virtual environment is
reproducible from the pinned Python and `requirements.txt`.

## Recovery evidence

The primary quarantine is:

`/Users/mananagarwal/Desktop/consolidated momentum quarantine/20260812T071248.153577Z/`

Its `manifest.json` is **411,282 bytes** and records every original path, file
size, and SHA-256 hash. All **1,808 files / 909,827,436 bytes** were independently
rehashed after the move and matched the manifest. `RESTORE.md` contains the
non-overwriting restore command. A second cleanup removed 41 caches recreated
by the focused safety test; its audit-only manifest is timestamped
`20260812T071329.859122Z`.

## Validation

- Cleanup safety tests: **4 passed**.
- Post-apply policy validation: protected paths present and all selected cleanup
  targets absent.
- Strict G14 output directories still present: **24**.
- Canonical direct DB files remain hard-linked to immutable generations; the
  repeated directory listings therefore do not represent duplicate disk blocks.

Commands:

```bash
python3.12 maintenance/repo_cleanup.py             # dry run
python3.12 maintenance/repo_cleanup.py --apply     # policy apply
python3.12 maintenance/repo_cleanup.py --validate  # protected/clean check
```

The canonical folder/data/result flow is documented in
[`../../../FOLDER_LAYOUT.md`](../../../FOLDER_LAYOUT.md); policy details and the
restore contract are in [`../../../maintenance/README.md`](../../../maintenance/README.md).
