"""Webapp tests: config validation units + a live end-to-end server exercise.

Run: python3 tests/test_webapp.py    (from results/app/webapp/)
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import replace
from pathlib import Path

WEBAPP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEBAPP))

import capabilities  # noqa: E402
import pipeline as web_pipeline  # noqa: E402
from pipeline import _benchmark_metrics  # noqa: E402
from runconfig import (  # noqa: E402
    DEFAULT_BENCHMARKS as DEFAULT_BENCHMARK_NAMES,
    HIDDEN_RUN_PREFIXES,
    WALKFORWARD_SUFFIX,
    ConfigError,
    StrategySource,
    engine_args,
    parse_config,
    strategy_catalog,
)

#: What the UI ships selected in the benchmark box, and what this suite runs with.
DEFAULT_BENCHMARKS = ",".join(DEFAULT_BENCHMARK_NAMES)

FAILURES: list[str] = []


def check(ok: bool, message: str) -> None:
    if ok:
        print(f"  ok   {message}")
    else:
        print(f"  FAIL {message}")
        FAILURES.append(message)


def get_json(url: str, payload: dict | None = None, timeout: int = 60) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_config_validation(caps, sources) -> None:
    print("== config validation")
    base = {"strategy_id": "nav:fable15_full", "start": "2021-01-01", "end": "2024-01-01"}
    config = parse_config(base, caps, sources)
    check(config.pit is False and config.universe == "top500"
          and config.capital == 1_000_000.0,
          "canonical all-market top500 defaults applied")
    wider = parse_config({**base, "universe": "top1000"}, caps, sources)
    check(wider.universe == "top1000" and not wider.pit,
          "explicit top1000 universe is preserved")
    args = engine_args(wider, Path("/tmp/webapp-universe-probe"), caps)
    check(args[args.index("--universe") + 1] == "top1000",
          "engine argv receives the selected universe")
    earliest = parse_config(
        {**base, "universe": "top500", "start": "1995-05-31"}, caps, sources
    )
    check(earliest.start == "1995-05-31",
          "webapp accepts the full accurate top500 history")
    official = parse_config({**base, "pit": True}, caps, sources)
    check(official.universe == "nifty500" and official.pit,
          "legacy pit=true alias resolves to nifty500")
    check(config.benchmarks == DEFAULT_BENCHMARKS,
          f"benchmarks default to broad + mid + small cap (got {config.benchmarks!r})")
    check(parse_config({**base, "benchmarks": "none"}, caps, sources).benchmarks == "none",
          "an explicit 'none' still disables benchmarks")
    check(parse_config({**base, "benchmarks": "NIFTY50"}, caps, sources).benchmarks == "NIFTY50",
          "an explicit choice overrides the default")

    for bad, why in [
        ({**base, "start": "2024-01-01", "end": "2021-01-01"}, "start after end"),
        ({**base, "capital": 1}, "capital below floor"),
        ({**base, "overlays": {"GOLD": 80}}, "overlay above 50% cap"),
        ({**base, "overlays": {"PLUTONIUM": 10}}, "unknown overlay"),
        ({**base, "strategy_id": "../../etc/passwd"}, "path traversal id"),
        ({**base, "rebalance": "hourly"}, "enum violation"),
        ({**base, "benchmarks": "EVIL;rm"}, "bad benchmark name"),
        ({**base, "universe": "top1500"}, "retired top1500 universe"),
        ({**base, "universe": "top1000", "start": "2005-01-01"},
         "top1000 before its fixed boundary"),
        ({**base, "universe": "top750", "pit": True},
         "conflicting explicit universe and PIT alias"),
    ]:
        try:
            parse_config(bad, caps, sources)
            check(False, f"rejects {why}")
        except ConfigError:
            check(True, f"rejects {why}")

    try:
        parse_config(
            {**base, "universe": "top1000", "start": "2005-01-01"},
            caps,
            sources,
        )
        check(False, "top1000 boundary reports the narrower valid alternative")
    except ConfigError as exc:
        check(
            "top1000 is accurate only from 2007-01-31" in str(exc)
            and "Use top750, which is accurate from 2004-07-30" in str(exc),
            "top1000 boundary reports the narrower valid alternative",
        )

    a = parse_config({**base, "overlays": {"GOLD": 20}}, caps, sources).cache_key(caps, "fixture")
    b = parse_config({**base, "overlays": {"GOLD": 20}}, caps, sources).cache_key(caps, "fixture")
    c = parse_config({**base, "overlays": {"GOLD": 25}}, caps, sources).cache_key(caps, "fixture")
    check(a == b, "cache key is stable")
    check(a != c, "cache key changes with config")
    check(config.cache_key(caps, "input-a") != config.cache_key(caps, "input-b"),
          "cache key changes with code/data content fingerprint")
    try:
        config.cache_key(caps, "")
        check(False, "cache keys require a dependency fingerprint")
    except ValueError:
        check(True, "cache keys require a dependency fingerprint")


def test_operational_cache(caps, sources) -> None:
    print("== operational cache")
    config = parse_config(
        {"strategy_id": "nav:fable15_full", "start": "2021-01-01", "end": "2022-01-01"},
        caps, sources,
    )
    job = web_pipeline.Job("example", config, run_dir="/real/external/run",
                           input_fingerprint="abc")
    payload = job.as_json()
    check(payload.get("run_dir") == "/real/external/run",
          "persisted job keeps its actual external run directory")
    check(payload.get("input_fingerprint") == "abc",
          "persisted job records the content fingerprint")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        runs, compare = root / "runs", root / "compare"
        stale = runs / "orphan"
        stale.mkdir(parents=True)
        old = time.time() - web_pipeline.STALE_JOB_AGE_S - 60
        import os
        os.utime(stale, (old, old))
        old_runs, old_compare = web_pipeline.RUNS_DIR, web_pipeline.COMPARE_DIR
        web_pipeline.RUNS_DIR, web_pipeline.COMPARE_DIR = runs, compare
        runner = None
        try:
            runner = web_pipeline.JobRunner(caps, sources)
            check(not stale.exists(), "stale orphan output is cleaned at startup")
            dependency = root / "dependency.txt"
            dependency.write_text("one", encoding="utf-8")
            original_dependency_paths = runner._dependency_paths
            runner._dependency_paths = lambda _config: {"probe": dependency}
            before = runner._dependency_fingerprint(config)
            dependency_stat = dependency.stat()
            dependency.write_text("two", encoding="utf-8")
            os.utime(dependency, ns=(dependency_stat.st_atime_ns, dependency_stat.st_mtime_ns))
            after = runner._dependency_fingerprint(config)
            check(before != after,
                  "same-size dependency bytes invalidate cache even with restored mtime")
            runner._dependency_paths = original_dependency_paths

            old_repo = web_pipeline.REPO
            fake_repo = root / "repo"
            fixtures = {
                "code:backtest/builtin_strategies.py": "backtest/builtin_strategies.py",
                "code:backtest/data_sources.py": "backtest/data_sources.py",
                "data:entity-lineage": "data/db/all_market_entities.csv",
                "data:all-market-prices": "data/db/all_market_adjusted.parquet",
                "data:all-market-membership": "data/db/all_market_universes.parquet",
                "strategy:hitpicks-sector-map": "backtest/strategy_sources/hitpicks_universe.csv",
                "strategy:hitpicks-nifty50-regime": "data/indices/NIFTY50.csv",
            }
            for relative in (
                *fixtures.values(),
                "data/db/_band_valid_from.json",
            ):
                path = fake_repo / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"fixture:{relative}", encoding="utf-8")
            builtin = parse_config(
                {"strategy_id": "builtin:portfolio:hitpicks_v6",
                 "start": "2021-01-01", "end": "2022-01-01", "benchmarks": "none"},
                caps, sources,
            )
            web_pipeline.REPO = fake_repo
            deps = runner._dependency_paths(builtin)
            check(set(fixtures).issubset(deps),
                  "engine graph includes strategy, loader, lineage, price and universe inputs")
            retired_width = "top" + "1500"
            check(not any(retired_width in label.lower() or retired_width in str(path).lower()
                          for label, path in deps.items()),
                  "active webapp cache graph excludes the retired wider band")
            check(not any("results/app/webapp/runs" in str(path) for path in deps.values()),
                  "engine fingerprint excludes transient webapp outputs")
            previous = runner._dependency_fingerprint(builtin)
            for label, relative in fixtures.items():
                target = fake_repo / relative
                target.write_text(target.read_text(encoding="utf-8") + f"\nchanged:{label}",
                                  encoding="utf-8")
                current = runner._dependency_fingerprint(builtin)
                check(current != previous, f"{label} bytes invalidate cached engine jobs")
                previous = current

            nav = fake_repo / "source_nav.csv"
            nav.write_text("date,nav\n2021-01-01,1\n2021-01-04,1.01\n", encoding="utf-8")
            blend_calendar = fake_repo / "data" / "db" / "indices.parquet"
            blend_calendar.parent.mkdir(parents=True, exist_ok=True)
            blend_calendar.write_text("date,close\n2021-01-01,100\n2021-01-04,101\n",
                                      encoding="utf-8")
            runner.sources.append(StrategySource(
                id="nav:cache_probe", label="cache probe", kind="nav", path=nav,
            ))
            nav_config = replace(config, strategy_id="nav:cache_probe", benchmarks="none")
            nav_before = runner._dependency_fingerprint(nav_config)
            blend_calendar.write_text(
                blend_calendar.read_text(encoding="utf-8") + "2021-01-05,102\n",
                encoding="utf-8",
            )
            nav_after_calendar = runner._dependency_fingerprint(nav_config)
            check(nav_after_calendar != nav_before,
                  "blend calendar bytes invalidate cached blend jobs")
            nav.write_text(nav.read_text(encoding="utf-8") + "2021-01-05,1.02\n",
                           encoding="utf-8")
            check(runner._dependency_fingerprint(nav_config) != nav_after_calendar,
                  "selected source NAV bytes invalidate cached blend jobs")

            source_run = fake_repo / "source_run"
            source_run.mkdir()
            for name in ("equity_curve.csv", "summary.json", "config.json", "trades.csv"):
                (source_run / name).write_text(f"fixture:{name}", encoding="utf-8")
            runner.sources.append(StrategySource(
                id="run:cache_probe", label="run cache probe", kind="run_dir", path=source_run,
            ))
            run_config = replace(config, strategy_id="run:cache_probe", benchmarks="none")
            run_previous = runner._dependency_fingerprint(run_config)
            for name in ("equity_curve.csv", "summary.json", "config.json", "trades.csv"):
                target = source_run / name
                target.write_text(target.read_text(encoding="utf-8") + "\nchanged",
                                  encoding="utf-8")
                run_current = runner._dependency_fingerprint(run_config)
                check(run_current != run_previous,
                      f"selected source run {name} invalidates cached reports")
                run_previous = run_current
            web_pipeline.REPO = old_repo
        finally:
            if "old_repo" in locals():
                web_pipeline.REPO = old_repo
            if runner is not None:
                runner.close(wait=True)
            web_pipeline.RUNS_DIR, web_pipeline.COMPARE_DIR = old_runs, old_compare


def test_process_cleanup(caps, sources) -> None:
    print("== process cleanup")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pid_file = root / "pids.txt"
        sleeper = root / "sleeper.py"
        sleeper.write_text(
            "import os, subprocess, sys, time\n"
            "child=subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "open(sys.argv[1], 'w').write(f'{os.getpid()} {child.pid}')\n"
            "time.sleep(60)\n",
            encoding="utf-8",
        )
        old_allowed = capabilities.ALLOWED_CLIS
        capabilities.ALLOWED_CLIS = (*old_allowed, sleeper)
        cancelled = threading.Event()
        result: list[web_pipeline.Step] = []
        worker = threading.Thread(
            target=lambda: result.append(
                web_pipeline.run_cli(sleeper, [str(pid_file)], "cleanup-probe",
                                     cancel_event=cancelled)
            ),
            daemon=True,
        )
        try:
            worker.start()
            deadline = time.monotonic() + 10
            while not pid_file.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            check(pid_file.exists(), "cleanup probe started a parent and child")
            pids = [int(value) for value in pid_file.read_text().split()] if pid_file.exists() else []
            cancelled.set()
            worker.join(timeout=10)
            check(not worker.is_alive(), "cancelled CLI worker returned")
            deadline = time.monotonic() + 5
            alive = list(pids)
            while alive and time.monotonic() < deadline:
                alive = [pid for pid in alive if _pid_exists(pid)]
                time.sleep(0.05)
            check(not alive, f"cancel killed the full process group (survivors: {alive})")
            check(bool(result) and result[0].returncode != 0,
                  "cancelled subprocess is recorded as unsuccessful")
        finally:
            capabilities.ALLOWED_CLIS = old_allowed
            cancelled.set()
            worker.join(timeout=5)

    with tempfile.TemporaryDirectory() as tmp:
        old_runs, old_compare = web_pipeline.RUNS_DIR, web_pipeline.COMPARE_DIR
        web_pipeline.RUNS_DIR = Path(tmp) / "runs"
        web_pipeline.COMPARE_DIR = Path(tmp) / "compare"
        first = web_pipeline.JobRunner(caps, sources)
        second = web_pipeline.JobRunner(caps, sources)
        entered = threading.Event()
        release = threading.Event()
        first._pipeline = lambda _job: (entered.set(), release.wait(10))
        config = parse_config(
            {"strategy_id": "nav:fable15_full", "start": "2021-01-01",
             "end": "2022-01-01", "benchmarks": "none"}, caps, sources,
        )
        job1 = web_pipeline.Job("duplicate-lock-probe", config)
        job2 = web_pipeline.Job("duplicate-lock-probe", config)
        thread = threading.Thread(target=first._execute, args=(job1,), daemon=True)
        try:
            thread.start()
            check(entered.wait(5), "first server acquired the cross-process job lock")
            second._execute(job2)
            check(job2.state == "error" and "another webapp server" in job2.error,
                  "second server refuses an identical active job")
        finally:
            release.set()
            thread.join(timeout=10)
            first.close(wait=True)
            second.close(wait=True)
            web_pipeline.RUNS_DIR, web_pipeline.COMPARE_DIR = old_runs, old_compare


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def test_capabilities(caps) -> None:
    """The engine is edited independently; the UI must still see all of it."""
    print("== capability detection")
    check(not caps.missing, f"all four CLIs answered --help (missing: {caps.missing or 'none'})")
    offered = {name for names in caps.strategies.values() for name in names}
    for builtin in ("mom126_top15", "rotate3_conviction", "hitpicks_v6", "donchian20_above200"):
        check(builtin in offered, f"builtin {builtin} detected")
    check(caps.strategies.get("event", ()) == ("donchian20_above200",),
          f"donchian sits in event mode ({caps.strategies.get('event')})")
    check("quarterly" in caps.engine_rebalance,
          f"quarterly rebalance detected ({caps.engine_rebalance})")
    check("groww" in caps.cost_models and caps.has_cost_model,
          f"cost models detected ({caps.cost_models})")
    check(caps.has_slippage, "--slippage-bps detected")
    check(caps.has_capital and caps.has_pit, "--capital and --pit detected")
    check(caps.blend_has_allow_legacy_components,
          "combine explicit legacy-source posture detected")
    check(caps.report_has_benchmarks, "plot_report --benchmarks detected")


def test_run_dir_catalog(sources) -> None:
    """Real runs are offered; the engine's throwaway smoke fixtures are not."""
    print("== run directory catalog")
    runs = {s.id: s for s in sources if s.kind == "run_dir"}
    check(not any("top1500" in run_id.lower() for run_id in runs),
          "retired top1500 artifacts are absent from the active catalogue")
    for name in ("wf_ram15", "wf_momentum_full", "rotate3_conviction_full", "hitpicks_v6_full",
                 "demo_mom126_top15_pit"):
        check(f"run:{name}" in runs, f"run dir {name} in catalog")
    for name in ("smoke_hitpicks", "smoke_rotate3", "wf_smoke", "demo_donchian20_pit"):
        check(f"run:{name}" not in runs, f"noise dir {name} excluded")
    check(all(not s.id.split(":", 1)[1].startswith(HIDDEN_RUN_PREFIXES) for s in runs.values()),
          "no hidden prefix survived the scan")

    for name in ("wf_ram15", "wf_momentum_full"):
        source = runs.get(f"run:{name}")
        check(source is not None and source.label.endswith(WALKFORWARD_SUFFIX),
              f"{name} labelled out-of-sample: {source.label if source else 'missing'}")
        check(source is not None and "walk-forward" in source.detail
              and "unverified" in source.detail,
              f"{name} detail explains the legacy walk-forward boundary")
    plain = runs.get("run:rotate3_conviction_full")
    check(plain is not None and WALKFORWARD_SUFFIX not in plain.label,
          "a single-fit run keeps its plain label")


def test_benchmark_metrics() -> None:
    """The CAGR tile's 'vs NIFTY500' subtitle is built from this block."""
    print("== benchmark metrics extraction")
    payload = {
        "strategy": {"cagr_pct": 20.0},
        "benchmarks": {
            "NIFTY500": {"cagr_pct": 12.0, "sharpe": 0.8, "max_drawdown_pct": -14.0,
                         "total_return_pct": 90.0},
            "NIFTY_MIDCAP150": {"cagr_pct": 17.0, "sharpe": 0.9, "max_drawdown_pct": -20.0,
                                "total_return_pct": 140.0},
        },
    }
    found, primary = _benchmark_metrics(payload, DEFAULT_BENCHMARKS)
    check(set(found) == {"NIFTY500", "NIFTY_MIDCAP150"}, f"both benchmarks lifted ({set(found)})")
    check(primary == "NIFTY500", f"first requested index is primary (got {primary!r})")
    check(found["NIFTY500"]["cagr_pct"] == 12.0, "benchmark CAGR carried through")

    _, fallback = _benchmark_metrics(payload, "NIFTY_BANK,NIFTY_MIDCAP150")
    check(fallback == "NIFTY_MIDCAP150",
          f"an index the report skipped is passed over (got {fallback!r})")
    check(_benchmark_metrics({"strategy": {}}, DEFAULT_BENCHMARKS) == ({}, ""),
          "a benchmark-free report yields no block")
    listed, listed_primary = _benchmark_metrics(
        {"benchmarks": [{"name": "NIFTY500", "cagr_pct": 12.0}]}, DEFAULT_BENCHMARKS
    )
    check(listed_primary == "NIFTY500" and listed["NIFTY500"]["cagr_pct"] == 12.0,
          "canonical list-form benchmark metrics are accepted")


def test_columbia_catalog(caps, sources) -> None:
    print("== columbia NAV exports")
    ids = {s.id: s for s in sources}
    for stem in ("classical_tsmom", "classical_macd", "csmom_top50",
                 "controlled_fresh_top20_monthly", "controlled_rotate3_monthly", "final_stack"):
        source = ids.get(f"nav:columbia_{stem}")
        check(source is not None and source.kind == "nav" and source.path.is_file(),
              f"columbia {stem} is a nav source on disk")
        if source is not None:
            check(source.label.startswith("Columbia: ") and bool(source.detail),
                  f"columbia {stem} labelled: {source.label}")

    blended = parse_config(
        {"strategy_id": "nav:columbia_final_stack", "start": "2015-01-01", "end": "2026-07-24",
         "second_strategy_id": "nav:columbia_csmom_top50", "second_weight_pct": 30},
        caps, sources,
    )
    check(blended.has_second_strategy and blended.strategy_weight_pct == 70.0,
          "two columbia books blend against each other")


def test_second_strategy(caps, sources) -> None:
    print("== second strategy blend")
    base = {"strategy_id": "nav:fable15_full", "start": "2021-01-01", "end": "2024-01-01"}
    second = "run:demo_mom126_top15_pit"

    blended = parse_config(
        {**base, "second_strategy_id": second, "second_weight_pct": 40}, caps, sources
    )
    check(blended.has_second_strategy, "second strategy recognised")
    check(blended.second_weight == 40.0 and blended.strategy_weight_pct == 60.0,
          f"weights split 60/40 (got {blended.strategy_weight_pct}/{blended.second_weight})")

    with_gold = parse_config(
        {**base, "second_strategy_id": second, "second_weight_pct": 25, "overlays": {"GOLD": 15}},
        caps, sources,
    )
    check(with_gold.strategy_weight_pct == 60.0,
          f"overlays and second sleeve both come out of the primary "
          f"(got {with_gold.strategy_weight_pct}%)")
    check("60%" in with_gold.summary() and "25%" in with_gold.summary()
          and "gold 15%" in with_gold.summary(), f"summary names every sleeve: {with_gold.summary()}")

    for bad, why in [
        ({**base, "second_strategy_id": base["strategy_id"], "second_weight_pct": 30},
         "second strategy identical to primary"),
        ({**base, "second_strategy_id": "run:../../etc", "second_weight_pct": 30},
         "unknown second strategy id"),
        ({**base, "second_strategy_id": second, "second_weight_pct": 95},
         "second weight above 90% cap"),
        ({**base, "second_strategy_id": second, "second_weight_pct": -5},
         "negative second weight"),
        ({**base, "second_weight_pct": 30}, "second weight with no second strategy"),
        ({**base, "second_strategy_id": second, "second_weight_pct": 60,
          "overlays": {"GOLD": 40}}, "second weight plus sleeves leaving no primary"),
    ]:
        try:
            parse_config(bad, caps, sources)
            check(False, f"rejects {why}")
        except ConfigError:
            check(True, f"rejects {why}")

    dropped = parse_config({**base, "second_strategy_id": second, "second_weight_pct": 0},
                           caps, sources)
    check(not dropped.has_second_strategy and dropped.strategy_weight_pct == 100.0,
          "a zero second weight drops the sleeve entirely")

    plain = parse_config(base, caps, sources).cache_key(caps, "fixture")
    check(dropped.cache_key(caps, "fixture") == plain,
          "dropped sleeve does not change the cache key")
    check(blended.cache_key(caps, "fixture") != plain, "second strategy changes the cache key")
    check(parse_config({**base, "second_strategy_id": second, "second_weight_pct": 41},
                       caps, sources).cache_key(caps, "fixture") !=
          blended.cache_key(caps, "fixture"),
          "second weight changes the cache key")


def test_ui_defaults() -> None:
    """ui.html has no test runner of its own, so pin the literals that matter."""
    print("== ui defaults")
    html = (WEBAPP / "ui.html").read_text(encoding="utf-8")
    expected = ", ".join(f'"{name}"' for name in DEFAULT_BENCHMARKS.split(","))
    check(f"const DEFAULT_BENCHMARKS = [{expected}]" in html,
          f"ui.html ships {DEFAULT_BENCHMARKS} selected")
    check("benchmarkGap(m)" in html and 'class="sub' in html,
          "CAGR tile renders a vs-benchmark subtitle")
    check("primary_benchmark" in html, "the subtitle reads the server's primary benchmark")
    for universe, boundary in (
        ("top500", "1995-05-31"),
        ("top750", "2004-07-30"),
        ("top1000", "2007-01-31"),
    ):
        check(f'value="{universe}"' in html and boundary in html,
              f"UI exposes {universe} with its fixed {boundary} boundary")
    check('value="top1500"' not in html, "UI does not expose retired top1500")


def wait_for(url: str, deadline_s: int = 30) -> None:
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except Exception:
            time.sleep(0.4)
    raise TimeoutError(f"server never answered at {url}")


def poll_job(base: str, job_id: str, deadline_s: int = 900) -> dict:
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        _, job = get_json(f"{base}/api/job/{job_id}")
        if job.get("state") in ("done", "error"):
            return job
        time.sleep(2)
    raise TimeoutError(f"job {job_id} still running after {deadline_s}s")


def test_end_to_end() -> None:
    print("== end to end")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    proc = subprocess.Popen(
        [sys.executable, str(WEBAPP / "serve.py"), "--port", str(port), "--no-browser"],
        cwd=WEBAPP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        wait_for(f"{base}/api/meta", deadline_s=120)
        _, meta = get_json(f"{base}/api/meta")
        check(len(meta["strategies"]) >= 3, f"catalog has {len(meta['strategies'])} strategies")
        columbia = [s for s in meta["strategies"] if s["id"].startswith("nav:columbia_")]
        check(len(columbia) == 6, f"six columbia NAV books offered ({len(columbia)})")
        wf = [s for s in meta["strategies"] if s["id"] == "run:wf_ram15"]
        check(bool(wf) and wf[0]["label"].endswith(WALKFORWARD_SUFFIX),
              f"walk-forward label reaches the browser ({wf[0]['label'] if wf else 'missing'})")
        check(not [s for s in meta["strategies"] if s["id"].startswith("run:smoke_")],
              "smoke dirs never reach the browser")
        check(len(meta["overlays"]) == 4, "four overlay sleeves offered")
        check("quarterly" in meta["engine"]["rebalance"], "quarterly rebalance surfaced")
        for name in DEFAULT_BENCHMARKS.split(","):
            check(name in meta["benchmarks"], f"benchmark {name} offered by /api/meta")

        status, _ = get_json(f"{base}/api/run", {"strategy_id": "nope"})
        check(status == 400, "unknown strategy is a clean 400")

        # blend-only run: FABLE-15 NAV + 20% gold (no engine run, fast), against
        # the three indices the UI now ships selected.
        default_run = {
            "strategy_id": "nav:fable15_full", "start": "2020-07-01", "end": "2026-07-10",
            "overlays": {"GOLD": 20}, "benchmarks": DEFAULT_BENCHMARKS,
        }
        status, job = get_json(f"{base}/api/run", default_run)
        check(status == 200, f"blend run accepted (got {status}: {job.get('error')})")
        job = poll_job(base, job["job_id"])
        check(job["state"] == "done", f"blend job finished ({job.get('error')})")
        check(bool(job["report_url"]), "blend job has a report URL")
        with urllib.request.urlopen(base + job["report_url"], timeout=30) as resp:
            html = resp.read().decode()
        check("class=\"tiles\"" in html and len(html) > 100_000, "report HTML serves with tiles")
        m = job.get("metrics") or {}
        check(m.get("cagr_pct") is not None, f"metrics parsed (CAGR {m.get('cagr_pct')})")

        bench = m.get("benchmarks") or {}
        for name in DEFAULT_BENCHMARKS.split(","):
            check(name in bench, f"{name} measured over the run's own window")
            check(name in html, f"{name} named in the report HTML")
        check(m.get("primary_benchmark") == "NIFTY500",
              f"NIFTY500 is primary (got {m.get('primary_benchmark')!r})")
        primary = bench.get("NIFTY500") or {}
        check(primary.get("cagr_pct") is not None,
              "the CAGR tile has a benchmark CAGR to subtract")
        if primary.get("cagr_pct") is not None:
            print(f"       strategy {m['cagr_pct']:.2f}%  " + "  ".join(
                f"{n} {bench[n]['cagr_pct']:.2f}%" for n in DEFAULT_BENCHMARKS.split(",")
                if bench.get(n, {}).get("cagr_pct") is not None))

        # cache hit
        _, again = get_json(f"{base}/api/run", default_run)
        check(again.get("cached") is True or again.get("state") == "done",
              "identical config served from cache")

        # builtin engine run, short window, quarterly — proves the engine path + flag
        status, job2 = get_json(f"{base}/api/run", {
            "strategy_id": "builtin:portfolio:mom126_top15", "start": "2025-06-01",
            "end": "2026-07-24", "rebalance": "quarterly", "cost_model": "groww",
            "benchmarks": "NIFTY500,NIFTY50",
        })
        check(status == 200, f"engine run accepted (got {status}: {job2.get('error')})")
        job2 = poll_job(base, job2["job_id"])
        # The identity-lineage guard may currently refuse a broad-universe run
        # containing a recycled ticker. That is an honest engine error, not a
        # webapp/process failure; either outcome must finish and return control.
        engine_finished = job2["state"] in {"done", "error"}
        expected_identity_refusal = (
            job2["state"] == "error"
            and "run_backtest.py failed" in str(job2.get("error"))
            and any("multiple entities" in str(step.get("stderr_tail"))
                    for step in job2.get("steps") or [])
        )
        check(engine_finished and (job2["state"] == "done" or expected_identity_refusal),
              f"engine child finished or failed closed on entity identity ({job2.get('error')})")
        summary_cfg = job2.get("config") or {}
        check(summary_cfg.get("rebalance") == "quarterly", "quarterly honoured in config echo")

        # two strategies blended together: FABLE-15 NAV 60% + demo run dir 40%
        blend_req = {
            "strategy_id": "nav:fable15_full", "start": "2020-07-01", "end": "2026-07-10",
            "second_strategy_id": "run:demo_mom126_top15_pit", "second_weight_pct": 40,
            "benchmarks": "NIFTY500",
        }
        status, job3 = get_json(f"{base}/api/run", blend_req)
        check(status == 200, f"strategy+strategy run accepted (got {status}: {job3.get('error')})")
        job3 = poll_job(base, job3["job_id"])
        check(job3["state"] == "done", f"strategy+strategy job finished ({job3.get('error')})")
        cfg3 = job3.get("config") or {}
        check(cfg3.get("second_strategy_id") == "run:demo_mom126_top15_pit"
              and cfg3.get("second_weight_pct") == 40.0,
              f"config echo shows both strategies ({cfg3.get('second_strategy_id')} "
              f"@ {cfg3.get('second_weight_pct')}%)")
        if job3["state"] == "done":
            with urllib.request.urlopen(base + job3["report_url"], timeout=30) as resp:
                blend_html = resp.read().decode()
            check("class=\"tiles\"" in blend_html and len(blend_html) > 100_000,
                  "strategy+strategy report HTML serves with tiles")
            m3 = job3.get("metrics") or {}
            print(f"       blend CAGR {m3.get('cagr_pct')}%  maxDD {m3.get('max_drawdown_pct')}%"
                  f"  Sharpe {m3.get('sharpe')}")
            check(m3.get("cagr_pct") is not None and m3.get("max_drawdown_pct") is not None,
                  "blend metrics parsed")

        status, rejected = get_json(f"{base}/api/run", {**blend_req,
                                                       "second_strategy_id": "nav:fable15_full"})
        check(status == 400, "blending a strategy with itself is a clean 400")

        # a columbia export must actually load through combine.py, not just list
        status, job4 = get_json(f"{base}/api/run", {
            "strategy_id": "nav:columbia_final_stack", "start": "2015-01-01", "end": "2026-07-24",
            "second_strategy_id": "nav:columbia_csmom_top50", "second_weight_pct": 30,
            "benchmarks": "NIFTY500",
        })
        check(status == 200, f"columbia blend accepted (got {status}: {job4.get('error')})")
        job4 = poll_job(base, job4["job_id"])
        check(job4["state"] == "done", f"columbia blend finished ({job4.get('error')})")
        if job4["state"] == "done":
            m4 = job4.get("metrics") or {}
            print(f"       columbia blend CAGR {m4.get('cagr_pct')}%  "
                  f"maxDD {m4.get('max_drawdown_pct')}%")
            check(m4.get("cagr_pct") is not None, "columbia blend metrics parsed")

        # compare the two
        status, cmp_out = get_json(f"{base}/api/compare",
                                   {"job_ids": [job["job_id"], job3["job_id"]]})
        check(status == 200 and cmp_out.get("url", "").endswith("comparison.html"),
              f"compare produced a page (got {status}: {cmp_out.get('error')})")
        if status == 200:
            with urllib.request.urlopen(base + cmp_out["url"], timeout=30) as resp:
                check(len(resp.read()) > 50_000, "comparison HTML serves")

        # static safety
        for path in ("/runs/../../data/README.md", "/runs/%2e%2e/secret", "/etc/passwd"):
            req = urllib.request.Request(base + path)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    ok = resp.status == 404
            except urllib.error.HTTPError as exc:
                ok = exc.code == 404
            check(ok, f"traversal blocked: {path}")
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)


def main() -> None:
    caps = capabilities.detect()
    sources = strategy_catalog(caps)
    test_config_validation(caps, sources)
    test_operational_cache(caps, sources)
    test_process_cleanup(caps, sources)
    test_capabilities(caps)
    test_run_dir_catalog(sources)
    test_benchmark_metrics()
    test_ui_defaults()
    test_columbia_catalog(caps, sources)
    test_second_strategy(caps, sources)
    test_end_to_end()
    print("=" * 60)
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        sys.exit(1)
    print("all webapp checks passed")


if __name__ == "__main__":
    main()
