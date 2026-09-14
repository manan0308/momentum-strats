"""Job execution: run the CLIs, cache by config hash, expose progress.

A run is up to four subprocesses — engine, a second engine when two strategies
are blended, combiner, visualiser — each spawned with an explicit argv list, no
shell, a 15 minute ceiling and both streams captured. On failure the job stops at that phase and keeps the tail of stderr so
the UI can show why instead of spinning forever.

Results live in ``results/app/webapp/runs/<cache-key>/``. The key is a SHA1 over the
validated config, detected CLI capabilities and a SHA-256 content fingerprint of
every resolved runtime input. Re-submitting an unchanged job serves the existing
report immediately; changing strategy code, lineage, data or source artifacts
creates a new key. A "force rerun" simply deletes that exact directory first.
"""

from __future__ import annotations

import json
import importlib.util
import fcntl
import os
import signal
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Final, Sequence

from capabilities import (
    COMBINE,
    COMPARE_RUNS,
    PLOT_REPORT,
    RUN_BACKTEST,
    Capabilities,
)
from runconfig import (
    COMPARE_DIR,
    REPO,
    RUNS_DIR,
    ConfigError,
    RunConfig,
    StrategySource,
    blend_args,
    compare_args,
    engine_args,
    overlay_path,
    report_args,
    resolve_strategy,
)

SUBPROCESS_TIMEOUT_S: Final[int] = 15 * 60
STDERR_TAIL_CHARS: Final[int] = 4000
MAX_CONCURRENT_JOBS: Final[int] = 2
HISTORY_LIMIT: Final[int] = 60
STALE_JOB_AGE_S: Final[int] = 24 * 60 * 60


def _load_provenance_helper():
    """Load the shared pipeline fingerprint code despite this module's name collision."""
    path = REPO / "backtest" / "pipeline" / "provenance.py"
    spec = importlib.util.spec_from_file_location("backtest_pipeline_provenance", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load fingerprint helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_PROVENANCE = _load_provenance_helper()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tail(text: str, limit: int = STDERR_TAIL_CHARS) -> str:
    clean = (text or "").strip()
    return clean if len(clean) <= limit else "…\n" + clean[-limit:]


@dataclass
class Step:
    """One subprocess: what ran, how long it took, and what it printed."""

    name: str
    argv: list[str] = field(default_factory=list)
    cwd: str = ""
    returncode: int | None = None
    seconds: float = 0.0
    stderr_tail: str = ""
    stdout_tail: str = ""
    skipped_reason: str = ""

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command": " ".join(self.argv),
            "returncode": self.returncode,
            "seconds": round(self.seconds, 2),
            "stderr_tail": self.stderr_tail,
            "stdout_tail": self.stdout_tail,
            "skipped_reason": self.skipped_reason,
        }


@dataclass
class Job:
    """Mutable job record. Read by /api/status while the worker mutates it."""

    job_id: str
    config: RunConfig
    state: str = "queued"  # queued | running | done | error
    phase: str = "queued"
    created_at: str = field(default_factory=_now)
    finished_at: str = ""
    seconds: float = 0.0
    cached: bool = False
    error: str = ""
    report_url: str = ""
    run_dir: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    input_fingerprint: str = ""

    def as_json(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "state": self.state,
            "phase": self.phase,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "seconds": round(self.seconds, 2),
            "cached": self.cached,
            "error": self.error,
            "report_url": self.report_url,
            "run_dir": self.run_dir,
            "metrics": self.metrics,
            "steps": [step.as_json() for step in self.steps],
            "notes": self.notes,
            "input_fingerprint": self.input_fingerprint,
            "summary": self.config.summary(),
            "config": self.config.cache_payload(),
        }


def _terminate_process_group(process: subprocess.Popen[str], grace_s: float = 3.0) -> None:
    """Terminate a CLI and every descendant it may have spawned."""
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        process.terminate()
    try:
        process.wait(timeout=grace_s)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()
    try:
        process.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        pass


def run_cli(
    cli: Path,
    args: Sequence[str],
    name: str,
    *,
    cancel_event: threading.Event | None = None,
    on_start: Callable[[subprocess.Popen[str]], None] | None = None,
    on_finish: Callable[[subprocess.Popen[str]], None] | None = None,
) -> Step:
    """Spawn one whitelisted CLI. Never uses a shell; argv is passed as a list."""
    from capabilities import ALLOWED_CLIS

    if cli not in ALLOWED_CLIS:
        raise ConfigError(f"refusing to execute non-whitelisted CLI: {cli}")
    argv = [sys.executable, str(cli), *args]
    step = Step(name=name, argv=argv, cwd=str(cli.parent))
    started = time.monotonic()
    try:
        process = subprocess.Popen(  # noqa: S603 - whitelisted path, list argv, shell=False
            argv,
            cwd=str(cli.parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        if on_start is not None:
            on_start(process)
        deadline = time.monotonic() + SUBPROCESS_TIMEOUT_S
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    _terminate_process_group(process)
                    stdout, stderr = process.communicate()
                    step.returncode = process.returncode if process.returncode is not None else -1
                    step.stderr_tail = _tail((stderr or "") + "\nserver shutdown cancelled subprocess")
                    step.stdout_tail = _tail(stdout or "", 1500)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _terminate_process_group(process)
                    stdout, stderr = process.communicate()
                    step.returncode = -1
                    step.stderr_tail = _tail((stderr or "") + f"\ntimed out after {SUBPROCESS_TIMEOUT_S}s")
                    step.stdout_tail = _tail(stdout or "", 1500)
                    break
                try:
                    stdout, stderr = process.communicate(timeout=min(0.25, remaining))
                except subprocess.TimeoutExpired:
                    continue
                step.returncode = process.returncode
                step.stderr_tail = _tail(stderr or "")
                step.stdout_tail = _tail(stdout or "", 1500)
                break
        finally:
            if on_finish is not None:
                on_finish(process)
    except OSError as exc:
        step.returncode = -1
        step.stderr_tail = f"could not start {cli.name}: {exc}"
    step.seconds = time.monotonic() - started
    return step


#: Per-benchmark fields lifted out of metrics.json for the result strip.
BENCHMARK_FIELDS: Final[tuple[str, ...]] = (
    "cagr_pct", "sharpe", "max_drawdown_pct", "total_return_pct",
)


def _benchmark_metrics(payload: dict[str, Any], requested: str) -> tuple[dict[str, Any], str]:
    """``({name: metrics}, primary name)`` from a visualiser ``metrics.json``.

    The visualiser measures every benchmark over the strategy's own window, so
    these numbers are directly comparable with the strategy's. ``requested``
    decides which one is primary — the first name the user asked for that the
    report actually produced — falling back to the report's own first entry.
    """
    block = payload.get("benchmarks")
    if isinstance(block, list):
        block = {
            str(item.get("name") or item.get("label")): item
            for item in block
            if isinstance(item, dict) and (item.get("name") or item.get("label"))
        }
    if not isinstance(block, dict):
        return {}, ""
    found = {
        name: {field: value.get(field) for field in BENCHMARK_FIELDS}
        for name, value in block.items()
        if isinstance(value, dict)
    }
    if not found:
        return {}, ""
    wanted = [part.strip() for part in requested.split(",") if part.strip()]
    primary = next((name for name in wanted if name in found), next(iter(found)))
    return found, primary


def read_metrics(
    run_dir: Path, report_dir: Path, capital: float, benchmarks: str = ""
) -> dict[str, Any]:
    """Headline numbers for the result strip.

    ``metrics.json`` from the visualiser is preferred because it is computed from
    the same equity curve the charts use; ``summary.json`` from the engine is the
    fallback. Final rupees are derived here as ``capital x final NAV`` so the
    strip is correct whether or not the engine understands ``--capital``.
    """
    out: dict[str, Any] = {"capital": capital}

    metrics_path = report_dir / "metrics.json"
    if metrics_path.is_file():
        try:
            payload = json.loads(metrics_path.read_text(encoding="utf-8"))
            strategy = payload.get("strategy") or {}
            found, primary = _benchmark_metrics(payload, benchmarks)
            out.update(
                {
                    "cagr_pct": strategy.get("cagr_pct"),
                    "sharpe": strategy.get("sharpe"),
                    "max_drawdown_pct": strategy.get("max_drawdown_pct"),
                    "total_return_pct": strategy.get("total_return_pct"),
                    "start": strategy.get("start"),
                    "end": strategy.get("end"),
                    "label": payload.get("label") or strategy.get("label"),
                    "benchmarks": found,
                    "primary_benchmark": primary,
                }
            )
        except (OSError, ValueError, AttributeError):
            pass

    summary_path = run_dir / "summary.json"
    if summary_path.is_file():
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            for key in ("cagr_pct", "sharpe", "max_drawdown_pct", "total_return_pct"):
                if out.get(key) is None and summary.get(key) is not None:
                    out[key] = summary[key]
            for key in ("n_trades", "turnover_annual", "exposure_avg", "cost_breakdown",
                        "late_components", "allow_late_start", "start", "end"):
                if key in summary:
                    out.setdefault(key, summary[key])
        except (OSError, ValueError, AttributeError):
            pass

    final_nav = _final_nav(run_dir / "equity_curve.csv")
    if final_nav is not None:
        out["final_nav"] = final_nav
        out["final_value"] = capital * final_nav
    #: The visualiser reports max drawdown as a positive magnitude and the engine
    #: as a negative number; the UI wants one sign.
    if isinstance(out.get("max_drawdown_pct"), (int, float)):
        out["max_drawdown_pct"] = -abs(float(out["max_drawdown_pct"]))
    return out


def _final_nav(equity_csv: Path) -> float | None:
    """Last NAV value, read from the tail of the CSV without pandas."""
    if not equity_csv.is_file():
        return None
    try:
        header = equity_csv.open("r", encoding="utf-8").readline().strip().split(",")
        size = equity_csv.stat().st_size
        with equity_csv.open("rb") as handle:
            handle.seek(max(0, size - 8192))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    column = header.index("nav") if "nav" in header else 1
    for line in reversed(tail.splitlines()):
        parts = line.split(",")
        if len(parts) <= column:
            continue
        try:
            return float(parts[column])
        except ValueError:
            continue
    return None


class JobRunner:
    """Thread-pool job store. One instance per server process."""

    def __init__(self, caps: Capabilities, sources: Sequence[StrategySource]) -> None:
        self.caps = caps
        self.sources = list(sources)
        self._jobs: dict[str, Job] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS,
                                        thread_name_prefix="run")
        self._fingerprint_cache: dict[tuple[tuple[str, str], ...], tuple[tuple, str]] = {}
        self._shutdown = threading.Event()
        self._process_lock = threading.Lock()
        self._active_processes: set[subprocess.Popen[str]] = set()
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        COMPARE_DIR.mkdir(parents=True, exist_ok=True)
        self._cleanup_stale_outputs()
        self._load_existing()

    # ---------------------------------------------------------------- jobs ---

    def submit(self, config: RunConfig) -> Job:
        """Queue a run, or return the finished job when the config is cached."""
        input_fingerprint = self._dependency_fingerprint(config)
        job_id = config.cache_key(self.caps, input_fingerprint)
        base = RUNS_DIR / job_id

        with self._lock:
            existing = self._jobs.get(job_id)
            if config.force:
                if existing is not None and existing.state in {"running", "queued"}:
                    return existing
                self._jobs.pop(job_id, None)
                if job_id in self._order:
                    self._order.remove(job_id)
            elif existing is not None and existing.state in {"running", "queued"}:
                return existing
            elif existing is not None and existing.state == "done":
                existing.cached = True
                return existing

            job = Job(job_id=job_id, config=config, input_fingerprint=input_fingerprint)
            self._jobs[job_id] = job
            self._order.append(job_id)
            del self._order[: max(0, len(self._order) - HISTORY_LIMIT)]

        self._pool.submit(self._execute, job)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def history(self) -> list[dict[str, Any]]:
        """Newest first, so the sidebar reads top-down."""
        with self._lock:
            jobs = [self._jobs[key] for key in self._order if key in self._jobs]
        return [job.as_json() for job in reversed(jobs)]

    # ------------------------------------------------------------ execution ---

    def _execute(self, job: Job) -> None:
        started = time.monotonic()
        lock_dir = RUNS_DIR / ".locks"
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_handle = (lock_dir / f"{job.job_id}.lock").open("a+", encoding="utf-8")
        try:
            try:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                job.state = "error"
                job.error = "identical job is already owned by another webapp server"
                return
            if self._shutdown.is_set():
                job.state = "error"
                job.error = "webapp server shut down before the job started"
                return
            job.state = "running"
            if job.config.force:
                base = RUNS_DIR / job.job_id
                if base.exists():
                    shutil.rmtree(base, ignore_errors=True)
            try:
                self._pipeline(job)
            finally:
                fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        except ConfigError as exc:
            job.state, job.error = "error", str(exc)
        except Exception as exc:  # noqa: BLE001 - a crashed worker must still报 report
            job.state, job.error = "error", f"{type(exc).__name__}: {exc}"
        finally:
            job.seconds = time.monotonic() - started
            job.finished_at = _now()
            if job.state == "running":
                job.state = "done" if job.report_url else "error"
                job.error = job.error or "pipeline finished without producing a report"
            job.phase = job.state
            self._persist(job)
            lock_handle.close()

    def _register_process(self, process: subprocess.Popen[str]) -> None:
        with self._process_lock:
            self._active_processes.add(process)

    def _unregister_process(self, process: subprocess.Popen[str]) -> None:
        with self._process_lock:
            self._active_processes.discard(process)

    def _run_cli(self, cli: Path, args: Sequence[str], name: str) -> Step:
        return run_cli(
            cli,
            args,
            name,
            cancel_event=self._shutdown,
            on_start=self._register_process,
            on_finish=self._unregister_process,
        )

    def close(self, *, wait: bool = True) -> None:
        """Stop queued work and terminate every active CLI process group."""
        self._shutdown.set()
        with self._process_lock:
            active = list(self._active_processes)
        for process in active:
            _terminate_process_group(process)
        self._pool.shutdown(wait=wait, cancel_futures=True)

    def _materialise(
        self, job: Job, source: StrategySource, out_dir: Path, step_name: str
    ) -> tuple[Path, Path | None]:
        """Produce one strategy sleeve's series.

        Returns ``(series to blend, run dir usable as a report input)``. A
        builtin is run by the engine here; a run dir or NAV file is consumed
        read-only. A bare NAV file is not a valid report input, hence ``None``.
        """
        config = job.config
        if source.kind == "builtin":
            job.phase = step_name
            if out_dir.is_dir():
                shutil.rmtree(out_dir, ignore_errors=True)
            args = engine_args(config, out_dir, self.caps, source=source)
            step = self._run_cli(RUN_BACKTEST, args, step_name)
            job.steps.append(step)
            if step.returncode != 0 or not (out_dir / "equity_curve.csv").is_file():
                raise ConfigError(
                    f"run_backtest.py failed for {source.label} (exit {step.returncode})"
                )
            return out_dir, out_dir

        if source.path is None or not source.path.exists():
            raise ConfigError(f"{source.label} is no longer on disk")
        job.steps.append(
            Step(name=step_name, skipped_reason=f"using {source.kind} {source.label}",
                 returncode=0)
        )
        return source.path, (source.path if source.kind == "run_dir" else None)

    def _pipeline(self, job: Job) -> None:
        config = job.config
        source = resolve_strategy(config.strategy_id, self.sources)
        allow_legacy_components = source.kind in {"nav", "run_dir"}
        base = RUNS_DIR / job.job_id
        base.mkdir(parents=True, exist_ok=True)

        strategy_series, final_run_dir = self._materialise(
            job, source, base / "strategy", "engine"
        )

        second_series: Path | None = None
        if config.has_second_strategy:
            second_source = resolve_strategy(config.second_strategy_id, self.sources)
            allow_legacy_components |= second_source.kind in {"nav", "run_dir"}
            second_series, _ = self._materialise(
                job, second_source, base / "strategy2", "engine2"
            )

        needs_blend = config.has_overlays or config.has_second_strategy or final_run_dir is None
        if needs_blend:
            job.phase = "blend"
            blend_out = base / "blend"
            if blend_out.is_dir():
                shutil.rmtree(blend_out, ignore_errors=True)
            args = blend_args(config, strategy_series, blend_out, self.caps,
                              second_path=second_series,
                              allow_legacy_components=allow_legacy_components)
            step = self._run_cli(COMBINE, args, "blend")
            job.steps.append(step)
            if step.returncode != 0 or not (blend_out / "equity_curve.csv").is_file():
                job.state = "error"
                job.error = self._blend_hint(step, config)
                return
            final_run_dir = blend_out
        else:
            job.steps.append(
                Step(name="blend", skipped_reason="nothing to blend with: no second strategy "
                     "and no overlay weight", returncode=0)
            )

        assert final_run_dir is not None
        job.phase = "report"
        report_out = base / "report"
        if report_out.is_dir():
            shutil.rmtree(report_out, ignore_errors=True)
        step = self._run_cli(
            PLOT_REPORT, report_args(final_run_dir, report_out, config, self.caps), "report"
        )
        job.steps.append(step)
        if step.returncode != 0 or not (report_out / "report.html").is_file():
            job.state = "error"
            job.error = f"plot_report.py failed (exit {step.returncode})"
            return

        job.run_dir = str(final_run_dir)
        job.report_url = f"/runs/{job.job_id}/report/report.html"
        job.metrics = read_metrics(final_run_dir, report_out, config.capital, config.benchmarks)
        job.notes = self._notes(config, job.metrics)
        job.state = "done"

    @staticmethod
    def _blend_hint(step: Step, config: RunConfig) -> str:
        """Turn the combiner's most common refusal into an actionable message."""
        base = f"combine.py failed (exit {step.returncode})"
        if "late-start" in step.stderr_tail or "allow-late-start" in step.stderr_tail:
            return (
                f"{base}. Components do not overlap over {config.start}→{config.end}. "
                "Tick 'allow late start' to hold a late sleeve in cash, or move the "
                "start date forward."
            )
        return base

    def _notes(self, config: RunConfig, metrics: dict[str, Any]) -> list[str]:
        notes: list[str] = []
        if not self.caps.has_capital:
            notes.append(
                "The engine has no --capital flag yet, so the rupee figures are "
                "capital x NAV computed here; percentage metrics are unaffected."
            )
        if config.cost_model and not self.caps.has_cost_model:
            notes.append("--cost-model is not available on this engine build; --cost-bps was used.")
        late = metrics.get("late_components") or {}
        if late:
            joined = ", ".join(f"{name} from {when}" for name, when in sorted(late.items()))
            notes.append(f"Late-starting sleeves held in cash until they begin: {joined}.")
        actual_start = str(metrics.get("start") or "")
        if actual_start and actual_start > config.start:
            notes.append(
                f"The blend starts {actual_start}, not {config.start}: the combiner begins at the "
                "latest component start unless late starts are allowed."
            )
        return notes

    # ------------------------------------------------------------ compare ----

    def compare(self, job_ids: Sequence[str]) -> dict[str, Any]:
        """Run ``compare_runs.py`` over finished jobs. Synchronous: it is quick."""
        chosen: list[Job] = []
        for job_id in job_ids:
            job = self.get(job_id)
            if job is None or job.state != "done" or not job.run_dir:
                raise ConfigError(f"run {job_id} has not finished successfully")
            chosen.append(job)
        if len(chosen) < 2:
            raise ConfigError("select at least two finished runs to compare")

        key = "_".join(sorted(job.job_id for job in chosen))[:120]
        out_dir = COMPARE_DIR / key
        if out_dir.is_dir():
            shutil.rmtree(out_dir, ignore_errors=True)
        labels = [job.config.summary()[:40] for job in chosen]
        args = compare_args([Path(job.run_dir) for job in chosen], labels, out_dir, self.caps)
        step = self._run_cli(COMPARE_RUNS, args, "compare")
        if step.returncode != 0 or not (out_dir / "comparison.html").is_file():
            raise ConfigError(
                f"compare_runs.py failed (exit {step.returncode}). {step.stderr_tail[-600:]}"
            )
        return {
            "url": f"/compare/{key}/comparison.html",
            "seconds": round(step.seconds, 2),
            "runs": [job.job_id for job in chosen],
        }

    # ----------------------------------------------------------- persistence -

    def _persist(self, job: Job) -> None:
        """Write job.json so history survives a server restart."""
        base = RUNS_DIR / job.job_id
        try:
            base.mkdir(parents=True, exist_ok=True)
            destination = base / "job.json"
            staged = base / f".job.json.tmp-{os.getpid()}-{threading.get_ident()}"
            staged.write_text(json.dumps(job.as_json(), indent=2, default=str), encoding="utf-8")
            os.replace(staged, destination)
        except OSError:
            pass

    def _load_existing(self) -> None:
        """Rehydrate previously completed runs whose report is still on disk."""
        from runconfig import RunConfig as _RunConfig

        records: list[tuple[str, Job]] = []
        for job_file in RUNS_DIR.glob("*/job.json"):
            try:
                payload = json.loads(job_file.read_text(encoding="utf-8"))
                saved_config = dict(payload["config"])
                # Cache schema v3 stored only the old PIT boolean. Preserve
                # recoverability while schema v4 names the universe explicitly.
                saved_config.setdefault(
                    "universe", "nifty500" if saved_config.get("pit") else "top500"
                )
                config = _RunConfig(**saved_config)
                job = Job(
                    job_id=payload["job_id"],
                    config=config,
                    state=payload.get("state", "done"),
                    phase=payload.get("phase", "done"),
                    created_at=payload.get("created_at", ""),
                    finished_at=payload.get("finished_at", ""),
                    seconds=float(payload.get("seconds") or 0.0),
                    cached=True,
                    error=payload.get("error", ""),
                    report_url=payload.get("report_url", ""),
                    run_dir=str(payload.get("run_dir", "")) or "",
                    metrics=payload.get("metrics") or {},
                    notes=payload.get("notes") or [],
                    input_fingerprint=str(payload.get("input_fingerprint") or ""),
                )
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if job.state != "done":
                continue
            if not (job_file.parent / "report" / "report.html").is_file():
                continue
            job.run_dir = job.run_dir or str(
                job_file.parent / ("blend" if (job_file.parent / "blend").is_dir() else "strategy")
            )
            records.append((job.finished_at or job.created_at, job))

        for _, job in sorted(records, key=lambda pair: pair[0]):
            self._jobs[job.job_id] = job
            self._order.append(job.job_id)
        del self._order[: max(0, len(self._order) - HISTORY_LIMIT)]

    def _cleanup_stale_outputs(self) -> None:
        """Delete abandoned queued/running/orphan cache dirs from dead server processes."""
        now = time.time()
        for base in RUNS_DIR.iterdir():
            if not base.is_dir():
                continue
            job_file = base / "job.json"
            age = 0.0
            try:
                age = now - base.stat().st_mtime
                state = ""
                if job_file.is_file():
                    payload = json.loads(job_file.read_text(encoding="utf-8"))
                    state = str(payload.get("state") or "")
            except (OSError, ValueError, AttributeError):
                state = ""
            if age > STALE_JOB_AGE_S and state not in {"done", "error"}:
                shutil.rmtree(base, ignore_errors=True)
        for staged in RUNS_DIR.glob("*/.job.json.tmp-*"):
            try:
                if now - staged.stat().st_mtime > 60:
                    staged.unlink(missing_ok=True)
            except OSError:
                pass

    def _dependency_paths(self, config: RunConfig) -> dict[str, Path]:
        """Exact code and input artifacts that can change this job's numbers/report."""
        paths: dict[str, Path] = {}

        def add_csv_inputs(label: str, directory: Path) -> None:
            """Add only loader-visible CSVs, never refresh temp/log files beside them."""
            files = sorted(path for path in directory.glob("*.csv") if path.is_file())
            if not files:
                # A stable missing sentinel changes to a populated file set on the
                # next submission, without hashing unrelated directory contents.
                paths[f"{label}:<no-csv-inputs>"] = directory / ".no-csv-inputs"
                return
            for path in files:
                paths[f"{label}:{path.name}"] = path

        code_files = (
            "backtest/run_backtest.py", "backtest/engine.py", "backtest/costs.py",
            "backtest/data_api.py", "backtest/builtin_strategies.py",
            "backtest/ported_strategies.py", "backtest/all_market_data.py",
            "backtest/data_sources.py",
            "backtest/wf_ram15.py", "backtest/pipeline/data.py",
            "backtest/research_protocol.py", "backtest/metrics_contract.py",
            "backtest/artifact_contract.py", "results/app/webapp/runconfig.py",
            "results/app/webapp/pipeline.py",
        )
        for relative in code_files:
            paths[f"code:{relative}"] = REPO / relative
        # Hash executable modules, not tests, README files, generated reports or
        # Python caches in the same trees.
        for path in sorted((REPO / "backtest" / "combine").glob("*.py")):
            paths[f"code:combine/{path.name}"] = path
        for path in sorted((REPO / "results" / "app" / "visualiser").glob("*.py")):
            paths[f"code:visualiser/{path.name}"] = path

        # The active all-market loader supports top500/top750/top1000 from the
        # canonical DB membership plus its validity manifest. Historical wider-
        # band files are archives, not runtime/cache dependencies.
        paths["data:entity-lineage"] = REPO / "data" / "db" / "all_market_entities.csv"
        paths["data:band-valid-from"] = REPO / "data" / "db" / "_band_valid_from.json"

        sources = [resolve_strategy(config.strategy_id, self.sources)]
        if config.has_second_strategy:
            sources.append(resolve_strategy(config.second_strategy_id, self.sources))
        for index, source in enumerate(sources, start=1):
            if source.kind == "builtin":
                if source.id.rsplit(":", 1)[-1] == "hitpicks_v6":
                    paths["strategy:hitpicks-sector-map"] = (
                        REPO / "backtest" / "strategy_sources" / "hitpicks_universe.csv"
                    )
                    paths["strategy:hitpicks-nifty50-regime"] = (
                        REPO / "data" / "indices" / "NIFTY50.csv"
                    )
                if config.pit:
                    paths["data:pit-membership"] = (
                        REPO / "data" / "pit" / "pit_nifty500_package" / "universe"
                        / "reference" / "nifty500_membership_intervals.csv"
                    )
                    add_csv_inputs(
                        "data:pit-prices",
                        REPO / "data" / "pit" / "pit_nifty500_package" / "prices" / "dhan",
                    )
                    add_csv_inputs("data:pit-tail", REPO / "data" / "equities_csv")
                    paths["data:pit-symbol-reference"] = (
                        REPO / "data" / "pit" / "pit_nifty500_package" / "universe"
                        / "reference" / "pit_symbol_reference.csv"
                    )
                    paths["data:pit-ca-patches"] = (
                        REPO / "data" / "pit_patches" / "ca_fixes.csv"
                    )
                    paths["data:pit-membership-patches"] = (
                        REPO / "data" / "pit_patches" / "nifty500_membership_fixes.csv"
                    )
                else:
                    paths["data:all-market-prices"] = (
                        REPO / "data" / "db" / "all_market_adjusted.parquet"
                    )
                    paths["data:all-market-membership"] = (
                        REPO / "data" / "db" / "all_market_universes.parquet"
                    )
            elif source.path is not None:
                if source.kind == "run_dir":
                    for name in ("equity_curve.csv", "summary.json", "config.json", "trades.csv"):
                        paths[f"source{index}:{name}"] = source.path / name
                else:
                    paths[f"source{index}:nav"] = source.path

        for overlay_id in config.overlays:
            paths[f"overlay:{overlay_id}"] = overlay_path(overlay_id)
        if config.has_overlays or config.has_second_strategy or sources[0].kind == "nav":
            paths["data:blend-calendar"] = REPO / "data" / "db" / "indices.parquet"
        if config.benchmarks and config.benchmarks != "none":
            paths["data:canonical-benchmarks"] = REPO / "data" / "db" / "indices.parquet"
        return paths

    @staticmethod
    def _stat_signature(paths: dict[str, Path]) -> tuple:
        """Cheap change detector; content is rehashed whenever ordinary metadata moves."""
        rows: list[tuple[str, str, int, int, int, int]] = []
        for label, path in sorted(paths.items()):
            candidates = [path]
            if path.is_dir():
                candidates = sorted(
                    p for p in path.rglob("*")
                    if p.is_file() and not any(
                        part in {"__pycache__", ".pytest_cache", ".git"} for part in p.parts
                    ) and p.suffix not in {".pyc", ".pyo"}
                )
            for candidate in candidates:
                try:
                    stat = candidate.stat()
                    relative = str(candidate.relative_to(path)) if path.is_dir() else candidate.name
                    rows.append((label, relative, stat.st_size, stat.st_mtime_ns,
                                 stat.st_ctime_ns, stat.st_ino))
                except OSError:
                    rows.append((label, "<missing>", -1, -1, -1, -1))
        return tuple(rows)

    def _dependency_fingerprint(self, config: RunConfig) -> str:
        paths = self._dependency_paths(config)
        key = tuple((label, str(path)) for label, path in sorted(paths.items()))
        signature = self._stat_signature(paths)
        cached = self._fingerprint_cache.get(key)
        if cached is not None and cached[0] == signature:
            return cached[1]
        payload = _PROVENANCE.content_fingerprint(paths)
        digest = str(payload["aggregate_sha256"])
        self._fingerprint_cache[key] = (signature, digest)
        return digest
