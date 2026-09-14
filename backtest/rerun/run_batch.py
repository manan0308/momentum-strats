#!/usr/bin/env python3
"""Run the catalog rerun described by manifest.json.

    # see the plan without running anything
    python3 backtest/rerun/run_batch.py --dry-run

    # run everything, 5 at a time (resumable: re-invoke after an interruption)
    python3 backtest/rerun/run_batch.py --workers 5

    # one family only
    python3 backtest/rerun/run_batch.py --family wf_all_market

Guarantees:

* **Resumable.** A job whose ``_rerun3`` dir already holds a parseable
  ``summary.json`` is skipped unless ``--force``. Progress is appended to
  ``ledger.jsonl`` as each job finishes, so a kill -9 costs at most the jobs
  in flight.
* **Two phases.** Everything with no dependency runs first; the ``combine.py``
  blends (and ``leap_voltarget``) run only after the runs whose equity curves
  they consume have succeeded. A blend whose source failed is not run at all --
  it would silently blend a stale curve.
* **Longest first.** Within a phase, jobs are ordered by estimated runtime
  descending, which packs a fixed worker pool better than manifest order.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
MANIFEST_JSON = HERE / "manifest.json"
LEDGER = HERE / "ledger.jsonl"
LOG_DIR = HERE / "logs"

# Scheduling-only estimates for jobs the source markdown never timed. These are
# NOT facts and deliberately do not live in manifest.json (where est_runtime_s
# stays null for exactly these jobs). They only affect ordering and the
# wall-clock projection.
ASSUMED_RUNTIME_S: dict[str, int] = {
    # "~60 min, 4 processes at a time" across 24 jobs -> ~150s each.
    "leap_cagrfirst": 150,
    # "30s to 8 min depending on how many symbols build() walks" -> midpoint.
    "wf_swing_methods": 255,
    # "runs 28 variants internally in one process ... likely the single longest".
    "leap_voltarget": 900,
}
DEFAULT_ASSUMED_RUNTIME_S = 120


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_path(name: str) -> Path:
    return LOG_DIR / (re.sub(r"[^A-Za-z0-9_.-]", "__", name) + ".log")


def est_runtime(job: dict, default: int) -> int:
    if job["est_runtime_s"] is not None:
        return job["est_runtime_s"]
    return ASSUMED_RUNTIME_S.get(job["family"], default)


def has_valid_summary(job: dict) -> bool:
    """A rerun counts as done only if its summary.json parses to an object."""
    path = REPO_ROOT / job["rerun_dir"] / "summary.json"
    if not path.is_file():
        return False
    try:
        return isinstance(json.loads(path.read_text()), dict)
    except (json.JSONDecodeError, OSError):
        return False


def runtime_argv(job: dict) -> list[str]:
    """Run Python jobs with this runner's interpreter, not an ambient PATH Python."""
    argv = list(job["argv"])
    if argv and argv[0] in {"python", "python3"}:
        argv[0] = sys.executable
    return argv


def select_jobs(jobs: list[dict], families: set[str], names: set[str]) -> list[dict]:
    out = jobs
    if families:
        out = [j for j in out if j["family"] in families or j["section"] in families]
    if names:
        out = [j for j in out if j["name"] in names]
    return out


def completed_dependencies(
    jobs: list[dict], by_name: dict[str, dict], is_complete=has_valid_summary
) -> dict[str, str]:
    """Statuses for unselected dependencies already complete on disk."""
    results: dict[str, str] = {}
    for job in jobs:
        for dependency in job["depends_on"]:
            dependency_job = by_name.get(dependency)
            if dependency_job is not None and is_complete(dependency_job):
                results[dependency] = "ok"
    return results


class Ledger:
    """Append-only JSONL, flushed per record so an interrupt loses nothing."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def append(self, record: dict) -> None:
        with self._lock:
            with self.path.open("a") as handle:
                handle.write(json.dumps(record) + "\n")
                handle.flush()


def run_job(job: dict, ledger: Ledger, counter: dict) -> dict:
    log_file = log_path(job["name"])
    cwd = REPO_ROOT / job["cwd"]
    started = time.time()

    (REPO_ROOT / job["rerun_dir"]).mkdir(parents=True, exist_ok=True)

    argv = runtime_argv(job)
    try:
        with log_file.open("w") as handle:
            handle.write(f"# {job['name']}\n# cwd: {cwd}\n"
                         f"# argv: {' '.join(argv)}\n# started: {now_iso()}\n\n")
            handle.flush()
            proc = subprocess.run(argv, cwd=cwd, stdout=handle,
                                  stderr=subprocess.STDOUT, check=False)
        rc = proc.returncode
        error = None
    except OSError as exc:
        rc = -1
        error = str(exc)

    runtime = round(time.time() - started, 1)
    if rc == 0 and not has_valid_summary(job):
        status = "no_summary"
        error = error or "exited 0 but wrote no parseable summary.json"
    else:
        status = "ok" if rc == 0 else "failed"

    record = {
        "job": job["name"], "status": status, "rc": rc, "runtime_s": runtime,
        "finished": now_iso(), "log": str(log_file.relative_to(REPO_ROOT)),
        "rerun_dir": job["rerun_dir"], "error": error,
    }
    ledger.append(record)

    with counter["lock"]:
        counter["done"] += 1
        mark = {"ok": "ok", "failed": "FAILED", "no_summary": "NO SUMMARY"}[status]
        print(f"[{counter['done']}/{counter['total']}] {mark:10s} "
              f"{job['name']}  ({runtime}s)", flush=True)
    return record


def format_plan(phases: list[list[dict]], workers: int, default: int) -> str:
    lines: list[str] = []
    total_cpu = 0
    total_wall = 0
    for phase_no, phase in enumerate(phases, start=1):
        if not phase:
            continue
        cpu = sum(est_runtime(j, default) for j in phase)
        # Greedy longest-processing-time packing onto `workers` slots.
        slots = [0] * workers
        for job in phase:
            i = slots.index(min(slots))
            slots[i] += est_runtime(job, default)
        wall = max(slots)
        total_cpu += cpu
        total_wall += wall
        lines.append(f"\n--- phase {phase_no}: {len(phase)} jobs, "
                     f"{cpu / 60:.0f} min CPU, ~{wall / 60:.0f} min wall at {workers} workers")
        for job in phase:
            secs = est_runtime(job, default)
            src = "doc" if job["est_runtime_s"] is not None else "est"
            dep = f"  <- {','.join(job['depends_on'])}" if job["depends_on"] else ""
            lines.append(f"  {secs:5d}s [{src}]  {job['name']:52s} "
                         f"{job['cwd']}{dep}")
    lines.append(f"\nTOTAL: {total_cpu / 60:.0f} min CPU, "
                 f"~{total_wall / 60:.0f} min wall-clock at {workers} workers")
    lines.append("Phases run strictly in order, so wall-clock is the sum of phase walls.")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=5, help="parallel jobs (default 5)")
    ap.add_argument("--family", action="append", default=[],
                    help="restrict to a family or section (repeatable)")
    ap.add_argument("--name", action="append", default=[],
                    help="restrict to exact job name(s) (repeatable)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    ap.add_argument("--force", action="store_true",
                    help="rerun even where a valid summary.json already exists")
    ap.add_argument("--include-nonrewritable", action="store_true",
                    help="also run jobs that would OVERWRITE their original run dir")
    ap.add_argument("--assume-runtime", type=int, default=DEFAULT_ASSUMED_RUNTIME_S,
                    help="seconds assumed for undocumented, unfamiliar jobs")
    args = ap.parse_args()

    if args.workers < 1:
        ap.error("--workers must be >= 1")

    manifest = json.loads(MANIFEST_JSON.read_text())
    all_jobs = manifest["jobs"]
    by_name = {job["name"]: job for job in all_jobs}
    jobs = select_jobs(all_jobs, set(args.family), set(args.name))
    if not jobs:
        print("no jobs matched the filters", file=sys.stderr)
        return 1

    blocked = [j for j in jobs if not j["out_rewritable"]]
    if blocked and not args.include_nonrewritable:
        for job in blocked:
            print(f"REFUSING {job['name']}: {job['note']}", file=sys.stderr)
        jobs = [j for j in jobs if j["out_rewritable"]]

    skipped = []
    if not args.force:
        done = [j for j in jobs if has_valid_summary(j)]
        skipped = [j["name"] for j in done]
        jobs = [j for j in jobs if j["name"] not in set(skipped)]
        if skipped:
            print(f"resuming: {len(skipped)} job(s) already have a valid summary.json")

    order = sorted(jobs, key=lambda j: -est_runtime(j, args.assume_runtime))
    phases = [[j for j in order if j["phase"] == 1], [j for j in order if j["phase"] == 2]]

    if args.dry_run:
        print(f"PLAN: {len(jobs)} job(s) to run"
              + (f", {len(skipped)} already done" if skipped else "")
              + (f", {len(blocked)} refused" if blocked and not args.include_nonrewritable else ""))
        print(format_plan(phases, args.workers, args.assume_runtime))
        return 0

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(LEDGER)
    counter = {"done": 0, "total": len(jobs), "lock": threading.Lock()}
    results: dict[str, str] = {name: "ok" for name in skipped}
    # A forced phase-2-only selection is allowed to consume an already-complete
    # dependency even when that dependency was not itself selected. Previously
    # `--force --name <blend>` always became skipped_dep despite the source rerun
    # sitting validly on disk.
    for dependency, status in completed_dependencies(jobs, by_name).items():
        results.setdefault(dependency, status)
    wall_start = time.time()

    for phase_no, phase in enumerate(phases, start=1):
        if not phase:
            continue
        runnable, held = [], []
        for job in phase:
            unmet = [d for d in job["depends_on"] if results.get(d) != "ok"]
            (held if unmet else runnable).append((job, unmet))
        runnable = [j for j, _ in runnable]

        for job, unmet in held:
            record = {"job": job["name"], "status": "skipped_dep", "rc": None,
                      "runtime_s": 0.0, "finished": now_iso(), "log": None,
                      "rerun_dir": job["rerun_dir"],
                      "error": f"dependency not ok: {unmet}"}
            ledger.append(record)
            results[job["name"]] = "skipped_dep"
            print(f"SKIP {job['name']}: dependency not ok: {unmet}", file=sys.stderr)

        if not runnable:
            continue
        print(f"\n=== phase {phase_no}: {len(runnable)} job(s), "
              f"{args.workers} workers ===", flush=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for record in pool.map(lambda j: run_job(j, ledger, counter), runnable):
                results[record["job"]] = record["status"]

    ran = {k: v for k, v in results.items() if k not in set(skipped)}
    failures = {k: v for k, v in ran.items() if v != "ok"}
    print(f"\ndone in {(time.time() - wall_start) / 60:.1f} min: "
          f"{sum(1 for v in ran.values() if v == 'ok')} ok, {len(failures)} not ok")
    for name, status in sorted(failures.items()):
        print(f"  {status:12s} {name}  -> {log_path(name)}")
    print(f"ledger: {LEDGER}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
