#!/usr/bin/env python3
"""Pinned tests for the rerun manifest parse.

Real assertions, run under pytest OR standalone:

    python3 -m pytest backtest/rerun/test_manifest.py -q
    python3 backtest/rerun/test_manifest.py

These pin the parse so a reworded RERUN_MANIFEST.md cannot silently change the
job list, and so the three hand-audited argv rewrites stay byte-exact.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_manifest import MANIFEST_JSON, build  # noqa: E402
from run_batch import completed_dependencies, runtime_argv  # noqa: E402

# Pinned 2026-08-02 against RERUN_MANIFEST.md as compiled 2026-08-01.
EXPECTED_N_JOBS = 171
EXPECTED_N_PHASE2 = 5
EXPECTED_SECTION_COUNTS = {
    "Core leaderboard": 13,
    "Regime-switching crash hedge": 4,
    "Universe widening, all-market panel": 25,
    "Columbia sleeve variants": 5,
    "Corporate-action-repaired re-runs": 2,
    "Classical trend books, DMA ladder, final stack, EQ-STACK": 32,
    "Momentum-live embellishments": 7,
    "FABLE's six swing sleeves": 7,
    "Swing methods 1-7, both cost profiles": 14,
    "Event-driven allocation surface": 2,
    "Changepoint exposure throttle": 8,
    "Champion-book upgrades: buffer and four-asset blend": 6,
    "Weighting overlays": 6,
    "LEAP 1 — concentration/objective ladder": 24,
    "LEAP gold blends": 4,
    "LEAP 2 — fast reversion inside slow trend": 11,
    "LEAP 3 — vol-targeted leverage": 1,
}


def _jobs() -> dict[str, dict]:
    return {j["name"]: j for j in build()["jobs"]}


def test_job_count():
    manifest = build()
    assert manifest["n_jobs"] == EXPECTED_N_JOBS
    assert manifest["n_phase2"] == EXPECTED_N_PHASE2
    assert sum(EXPECTED_SECTION_COUNTS.values()) == EXPECTED_N_JOBS


def test_section_counts():
    jobs = build()["jobs"]
    got: dict[str, int] = {}
    for job in jobs:
        got[job["section"]] = got.get(job["section"], 0) + 1
    assert got == EXPECTED_SECTION_COUNTS


def test_family_is_the_study_not_the_shelf():
    """`studies/` is a directory, not a strategy family.

    When the closed studies moved under ``backtest/studies/`` the job scripts
    gained a ``studies/`` prefix, and ``family_of`` -- which takes the first path
    segment -- silently merged seven families into one called "studies". Nothing
    else in this file looks at the family list, so the collapse passed every
    other pin. This asserts the shelf never becomes a family again.
    """
    manifest = json.loads(MANIFEST_JSON.read_text())
    assert "studies" not in manifest["families"], (
        "family_of() is grouping by the studies/ shelf instead of the study"
    )
    for expected in ("wf_classical_overlays", "wf_cpd_throttle", "wf_mlive_variants",
                     "wf_event_alloc", "wf_champion_upgrades", "wf_regime_stack",
                     "wf_weighting_overlays", "leap_fastrev"):
        assert expected in manifest["families"], f"{expected} lost its own family"


def test_skip_list_excluded():
    """Nothing from the SKIPPED block, and no ML/torch study, may appear."""
    names = set(_jobs())
    for banned in ("wf_smoke", "demo_donchian20_pit", "smoke_rotate3",
                   "era_study_dryrun", "_local_baseline_rotate3_top500",
                   "hitpicks_v6_full", "wf_ml_ranker", "wf_ml_allocator",
                   "wf_dmn_stock", "era_study_2000_2016",
                   "leap_verify/gold_regression"):
        assert banned not in names, f"{banned} leaked past the skip list"


def test_spotcheck_nested_out_redirect():
    """Nested jobs redirect the RUN DIR segment, not the whole path.

    Suffixing the tail would write into the original wf_calm_fresh/ dir.
    """
    job = _jobs()["wf_calm_fresh/ablation_n10_strict"]
    assert job["cwd"] == "backtest"
    assert job["argv"] == [
        "python3", "wf_calm_fresh.py",
        "--grid", "n=10;gate_strict=true",
        "--no-full-reference", "--no-verify-rotate3",
        "--out", "outputs/wf_calm_fresh_rerun3/ablation_n10_strict",
    ]
    assert job["orig_dir"] == "backtest/outputs/wf_calm_fresh/ablation_n10_strict"


def test_spotcheck_fastrev_cwd_exception():
    """The one family that runs from backtest/studies/leap_fastrev/ with ../../outputs."""
    job = _jobs()["wf_leap_fastrev/blend_cpd_monthly"]
    assert job["cwd"] == "backtest/studies/leap_fastrev"
    assert job["argv"] == [
        "python3", "wf_fastrev.py",
        "--mode", "blend-cpd", "--rebalance", "monthly",
        "--n-rev", "5,10", "--max-hold", "21,42,63",
        "--cpd-lookback", "21,63", "--cpd-quantile", "0.7,0.85",
        "--out", "../../outputs/wf_leap_fastrev_rerun3/blend_cpd_monthly",
    ]
    # ../../outputs resolves back to backtest/outputs for the delta reporter.
    assert job["orig_dir"] == "backtest/outputs/wf_leap_fastrev/blend_cpd_monthly"
    assert job["rerun_dir"] == "backtest/outputs/wf_leap_fastrev_rerun3/blend_cpd_monthly"


def test_spotcheck_combine_components_repointed():
    """A blend must consume the RERUN equity curve, not the old one."""
    job = _jobs()["blend_momlowvol_gold40"]
    assert job["argv"] == [
        "python3", "combine/combine.py",
        "--component", "MOMLOWVOL:outputs/wf_mom_lowvol_rerun3:0.6",
        "--component", "GOLD:../data/overlays/GOLDBEES.csv:0.4",
        "--rebalance", "monthly", "--cost-bps", "10",
        "--out", "outputs/blend_momlowvol_gold40_rerun3",
    ]
    assert job["depends_on"] == ["wf_mom_lowvol"]
    assert job["phase"] == 2


def test_non_output_components_untouched():
    """Overlay CSVs are inputs, not run dirs; they must never gain a suffix."""
    for job in build()["jobs"]:
        for token in job["argv"]:
            if "overlays/" in token:
                assert "_rerun3" not in token, f"{job['name']}: {token}"


def test_every_job_writes_under_a_rerun3_dir():
    for job in build()["jobs"]:
        assert job["rerun_dir"].startswith("backtest/outputs/")
        run_dir = job["rerun_dir"].split("/")[2]
        assert run_dir.endswith("_rerun3"), job["name"]
        # No rerun may write inside an original run dir.
        assert "_rerun3" not in job["orig_dir"], job["name"]


def test_voltarget_flagged_non_rewritable():
    """The one job whose output path cannot be redirected is flagged, not hidden."""
    job = _jobs()["wf_leap_voltarget"]
    assert job["out_rewritable"] is False
    assert job["note"] and "OVERWRITE" in job["note"]
    assert job["depends_on"] == ["wf_rotate3"]
    assert all(j["out_rewritable"] for n, j in _jobs().items()
               if n != "wf_leap_voltarget")


def test_dependencies_resolve_and_are_acyclic():
    jobs = _jobs()
    for name, job in jobs.items():
        for dep in job["depends_on"]:
            assert dep in jobs, f"{name} -> unknown {dep}"
            assert jobs[dep]["phase"] == 1, f"{name} -> phase-2 dep {dep}"


def test_documented_runtimes_only():
    """est_runtime_s is null wherever the source markdown documents no timing."""
    jobs = _jobs()
    assert jobs["wf_event_alloc_breakout"]["est_runtime_s"] == 211
    assert jobs["wf_eqstack"]["est_runtime_s"] == 5
    assert jobs["wf_cpd_throttle/mom_lowvol_signed"]["est_runtime_s"] == 20
    # Explicitly undocumented families stay null rather than being invented.
    assert jobs["wf_ram15"]["est_runtime_s"] is None
    assert jobs["wf_rotate3_top500"]["est_runtime_s"] is None
    assert jobs["wf_leap_voltarget"]["est_runtime_s"] is None
    assert sum(1 for j in jobs.values() if j["est_runtime_s"] is not None) == 26


def test_manifest_json_on_disk_is_current():
    assert MANIFEST_JSON.exists(), "run build_manifest.py"
    on_disk = json.loads(MANIFEST_JSON.read_text())
    assert on_disk == build(), "manifest.json is stale; rerun build_manifest.py"


def test_runtime_argv_uses_the_runner_interpreter():
    original = _jobs()["wf_rotate3"]["argv"]
    actual = runtime_argv({"argv": original})
    assert actual[0] == sys.executable
    assert actual[1:] == original[1:]
    assert original[0] == "python3", "the immutable manifest stays human-portable"


def test_forced_phase2_selection_can_reuse_completed_unselected_dependency():
    jobs = _jobs()
    blend = jobs["wf_leap_cagrfirst_blend_mom121_gold40"]
    dependency = blend["depends_on"][0]
    complete = lambda job: job["name"] == dependency
    assert completed_dependencies([blend], jobs, complete) == {dependency: "ok"}


if __name__ == "__main__":
    failures = 0
    for fname, fn in sorted(globals().items()):
        if fname.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {fname}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {fname}: {exc}")
    print(f"\n{failures} failure(s)")
    raise SystemExit(1 if failures else 0)
