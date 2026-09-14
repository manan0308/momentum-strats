# g14 common-window batch

This is a prepared 24-row plan. Preparing and validating it are local-only;
they do not contact Modal.

- 7 independent strategies × `top500`, `top750`, and `top1000` = 21 runs.
- 3 downstream fixed 60/40 momentum-low-volatility + gold blends, one per universe.
- Load/train start: `2007-01-31`.
- Dedicated-runner indicator warmup starts `2006-01-01`; it is never scored.
- Selection boundary: `2012-01-01`; first actual OOS session: `2012-01-02`.
- Common end: `2026-07-24`.
- Every call must use the one code SHA and one canonical data generation recorded in
  `g14_common_window.json`.

After the repository is frozen, refresh and validate the snapshot locally:

```bash
python -m backtest.batch.g14_common_window prepare
python -m backtest.batch.g14_common_window validate
```

Previewing either launch phase does not spawn calls because `--execute` is absent:

```bash
modal run modal_backtests.py::g14_batch --action launch-independent
modal run modal_backtests.py::g14_batch --action launch-blends
```

Actual launch sequence, only when explicitly approved:

```bash
modal run modal_backtests.py::g14_batch --action launch-independent --execute
modal run modal_backtests.py::g14_batch --action status
modal run modal_backtests.py::g14_batch --action launch-blends --execute
modal run modal_backtests.py::g14_batch --action status
```

`work/modal_g14_calls.json` is created before the first spawn. Each job is first
recorded as `spawning`, then its returned Modal call ID is persisted using an
fsync'd temporary file and atomic rename before the next job can spawn. A
`spawning` record after an interrupted launcher is therefore a visible recovery
condition, never silent permission to relaunch.

If persistence raises an ordinary I/O exception after Modal returns an ID, the
launcher cancels that call before failing. No filesystem operation can be
transactional with Modal across a hard process/host kill in the few instructions
between remote spawn and local fsync; in that case the durable `spawning`
tombstone deliberately blocks relaunch until the call is reconciled in Modal.

The blend phase refuses to run until the three matching low-volatility call
records are `succeeded`. Re-running a launch phase refuses every duplicate job ID.
