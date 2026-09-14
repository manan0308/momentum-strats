# Repository housekeeping

`repo_cleanup.py` is the single conservative cleanup entrypoint. Its default is
a dry run. The versioned `cleanup_policy.json` distinguishes three classes:

- **protected:** canonical data, immutable generations, G14/other backtest
  evidence, reports, raw-source insurance and user-authored research;
- **delete/rebuild:** interpreter caches, test/lint caches and `work/qa-venv`;
- **quarantine:** bulky generated UI history and one completed refresh scratch
  tree. These are moved outside the repository, never overwritten, and can be
  restored from a SHA-256 manifest.

```bash
python3.12 maintenance/repo_cleanup.py
python3.12 maintenance/repo_cleanup.py --apply
python3.12 maintenance/repo_cleanup.py --validate
```

The default quarantine is the adjacent folder `consolidated momentum
quarantine/<UTC timestamp>/`. Each run contains `manifest.json`, `RESTORE.md`
and the original relative paths below `payload/`.

This tool intentionally does not prune `.git`, `backtest/outputs`, old research
results, raw bhavcopies, data generations, `work/modal_downloads`, or the small
unsupported top-1500 evidence snapshot. Those require a separate evidence or
retention decision, not routine housekeeping.
