#!/usr/bin/env python3
"""Parse RERUN_MANIFEST.md into backtest/rerun/manifest.json.

The markdown is the ground truth (its job lines were transcribed from each run
dir's recorded ``argv``). This turns those lines into structured jobs with the
``--out`` path redirected to a ``_rerun3`` sibling, so a full catalog rerun can
be executed and diffed without touching the original run dirs.

    python3 backtest/rerun/build_manifest.py [--check]

``--check`` rebuilds in memory and exits non-zero if manifest.json is stale.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_MD = REPO_ROOT / "backtest" / "RERUN_MANIFEST.md"
MANIFEST_JSON = Path(__file__).resolve().parent / "manifest.json"

RERUN_SUFFIX = "_rerun3"

# A job line: "<name> | python3 <script> <args...>". Everything else in the
# markdown is prose, headers or the skip list.
JOB_LINE = re.compile(r"^(?P<name>[A-Za-z0-9_./-]+)\s*\|\s*(?P<cmd>python3\s.+?)\s*$")
SECTION_LINE = re.compile(r"^##\s+(?P<title>.+?)\s*$")
# Everything from this heading down is the deliberate skip list.
SKIP_MARKER = re.compile(r"^#\s+SKIPPED\b")

# Runtimes documented in the manifest's own "Documented per-job runtimes"
# section. Anything absent here is genuinely undocumented and stays null --
# the markdown is explicit that the other families were never timed.
DOCUMENTED_RUNTIME_S: dict[str, int] = {
    "wf_rotate3": 60,
    "wf_hitpicks": 80,
    "wf_momentum_pit": 50,
    "wf_regime_stack": 125,
    "wf_relative_strength": 35,
    "wf_calm_fresh": 35,
    "wf_gold_overlay": 30,
    "wf_mtf_trend": 25,
    "wf_gold_overlay_ext": 35,
    "wf_classical_tsmom": 20,
    "wf_classical_intermediate": 50,
    "wf_classical_macd": 30,
    "wf_classical_macd_ext": 35,
    "wf_dma_ladder": 85,
    "wf_final_stack": 50,
    "wf_eqstack": 5,
    "wf_event_alloc_breakout": 211,
    "wf_event_alloc_stage2": 36,
    # "each run takes under 20 seconds" -- applied to all eight cpd_throttle jobs.
    "wf_cpd_throttle/rotation": 20,
    "wf_cpd_throttle/rotation_calmar": 20,
    "wf_cpd_throttle/rotation_signed": 20,
    "wf_cpd_throttle/rotation_signed_calmar": 20,
    "wf_cpd_throttle/mom_lowvol": 20,
    "wf_cpd_throttle/mom_lowvol_calmar": 20,
    "wf_cpd_throttle/mom_lowvol_signed": 20,
    "wf_cpd_throttle/mom_lowvol_signed_calmar": 20,
}

# The one family whose recorded argv is relative to backtest/studies/leap_fastrev/
# rather than backtest/ -- called out inline in the source markdown.
FASTREV_PREFIX = "leap_fastrev/"


class ParseError(RuntimeError):
    pass


def redirect_out(path: str) -> str:
    """Suffix the run-dir segment of an --out path, not the whole path.

    ``outputs/wf_calm_fresh``                    -> ``outputs/wf_calm_fresh_rerun3``
    ``outputs/wf_calm_fresh/ablation_n10_strict`` -> ``outputs/wf_calm_fresh_rerun3/ablation_n10_strict``
    ``../../outputs/wf_leap_fastrev/rot``         -> ``../../outputs/wf_leap_fastrev_rerun3/rot``

    Suffixing the whole path instead would make nested jobs write *inside* the
    original run dir they are meant to be compared against.
    """
    parts = path.split("/")
    try:
        i = parts.index("outputs")
    except ValueError as exc:
        raise ParseError(f"--out path {path!r} has no 'outputs' segment") from exc
    if i + 1 >= len(parts):
        raise ParseError(f"--out path {path!r} names no run dir under outputs/")
    parts[i + 1] += RERUN_SUFFIX
    return "/".join(parts)


def out_dir_from_backtest(path: str) -> str:
    """Normalise an --out path to a backtest/-relative path.

    leap_fastrev jobs record ``../../outputs/...`` because they run two levels
    down, at ``backtest/studies/leap_fastrev/``. Every leading ``../`` is stripped
    rather than a fixed number, so moving a study deeper again cannot silently
    leave a job pointing at a run store that is not the run store.
    """
    while path.startswith("../"):
        path = path[3:]
    return path


def family_of(script: str) -> str:
    """Group jobs by the study that owns the script.

    ``studies/`` is a shelf, not a family, so it is stripped before grouping.
    Without this every closed study collapses into one family called "studies":
    ``studies/wf_cpd_throttle.py`` belongs to wf_cpd_throttle, and
    ``studies/leap_fastrev/wf_fastrev.py`` to leap_fastrev.
    """
    parts = script.split("/")
    if parts[0] == "studies":
        parts = parts[1:]
    if len(parts) > 1 and parts[0] != "outputs":
        return parts[0]
    return Path(parts[-1]).stem


def rewrite_component(spec: str) -> tuple[str, str | None]:
    """Point a combine --component at the rerun copy of its source run.

    ``NAME:outputs/<run>/equity_curve.csv:0.6`` -> ``NAME:outputs/<run>_rerun3/equity_curve.csv:0.6``
    Non-output components (``../data/overlays/GOLDBEES.csv``) are left alone.
    Returns ``(rewritten_spec, dependency_run_name_or_None)``.

    Without this the blends would consume the *old* equity curves and report a
    zero delta for the equity leg, which is the whole point of the two phases.
    """
    parts = spec.split(":")
    if len(parts) < 3:
        raise ParseError(f"component {spec!r} is not NAME:path:weight")
    # parse_component_spec splits from the right; the path is everything between
    # the name and the trailing weight.
    path = ":".join(parts[1:-1])
    if not re.match(r"^(\.\./)*outputs/", path):
        return spec, None
    segments = path.split("/")
    i = segments.index("outputs")
    dependency = segments[i + 1]
    segments[i + 1] += RERUN_SUFFIX
    return ":".join([parts[0], "/".join(segments), parts[-1]]), dependency


def build_job(name: str, cmd: str, section: str) -> dict:
    argv = shlex.split(cmd)
    if argv[0] != "python3":
        raise ParseError(f"{name}: command does not start with python3")

    scripts = [a for a in argv if a.endswith(".py")]
    if len(scripts) != 1:
        raise ParseError(f"{name}: expected exactly one .py in argv, got {scripts}")
    script = scripts[0]
    family = family_of(script)

    # The leap_fastrev family runs with cwd=backtest/studies/leap_fastrev, so its script
    # path loses the directory prefix that is relative to backtest/.
    if script.startswith(FASTREV_PREFIX):
        cwd = "backtest/studies/leap_fastrev"
        argv[argv.index(script)] = script[len(FASTREV_PREFIX):]
    else:
        cwd = "backtest"

    depends_on: list[str] = []
    for i, token in enumerate(argv):
        if token == "--component":
            argv[i + 1], dep = rewrite_component(argv[i + 1])
            if dep is not None and dep not in depends_on:
                depends_on.append(dep)

    if "--out" in argv:
        oi = argv.index("--out") + 1
        orig_out = argv[oi]
        rerun_out = redirect_out(orig_out)
        argv[oi] = rerun_out
        out_rewritable = True
        note = None
    else:
        # leap_voltarget/run.py hardcodes OUT = backtest/outputs/wf_leap_voltarget
        # and takes no flags, so it cannot be redirected without editing a script
        # outside this task's ownership. Running it as-is would overwrite the
        # baseline the deltas are measured against.
        orig_out = f"outputs/{name}"
        rerun_out = redirect_out(orig_out)
        out_rewritable = False
        note = (
            "Script takes no --out; OUT is hardcoded to backtest/outputs/"
            f"{name}. Running it would OVERWRITE the original run dir, "
            "destroying the delta baseline. run_batch.py refuses it unless "
            "--include-nonrewritable is passed."
        )
        # It also consumes outputs/wf_rotate3/equity_curve.csv.
        depends_on.append("wf_rotate3")

    return {
        "name": name,
        "section": section,
        "family": family,
        "cwd": cwd,
        "argv": argv,
        "orig_out": orig_out,
        "rerun_out": rerun_out,
        "orig_dir": "backtest/" + out_dir_from_backtest(orig_out),
        "rerun_dir": "backtest/" + out_dir_from_backtest(rerun_out),
        "est_runtime_s": DOCUMENTED_RUNTIME_S.get(name),
        "phase": 2 if depends_on else 1,
        "depends_on": depends_on,
        "out_rewritable": out_rewritable,
        "note": note,
    }


def parse(md_text: str) -> list[dict]:
    jobs: list[dict] = []
    section = "(none)"
    for raw in md_text.splitlines():
        if SKIP_MARKER.match(raw):
            break
        header = SECTION_LINE.match(raw)
        if header:
            # Trim the "(`script.py`)" parenthetical for a readable label.
            section = re.sub(r"\s*\(`.*$", "", header.group("title")).strip()
            continue
        hit = JOB_LINE.match(raw)
        if hit:
            jobs.append(build_job(hit.group("name"), hit.group("cmd"), section))

    names = [j["name"] for j in jobs]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ParseError(f"duplicate job names: {sorted(dupes)}")

    known = set(names)
    for job in jobs:
        missing = [d for d in job["depends_on"] if d not in known]
        if missing:
            raise ParseError(f"{job['name']} depends on unknown job(s) {missing}")
    return jobs


def build() -> dict:
    text = SOURCE_MD.read_text()
    jobs = parse(text)
    return {
        "generated_from": "backtest/RERUN_MANIFEST.md",
        "source_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "rerun_suffix": RERUN_SUFFIX,
        "n_jobs": len(jobs),
        "n_phase1": sum(1 for j in jobs if j["phase"] == 1),
        "n_phase2": sum(1 for j in jobs if j["phase"] == 2),
        "families": sorted({j["family"] for j in jobs}),
        "jobs": jobs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="fail if manifest.json differs from a fresh parse")
    args = ap.parse_args()

    manifest = build()
    text = json.dumps(manifest, indent=2) + "\n"

    if args.check:
        if not MANIFEST_JSON.exists():
            print("manifest.json missing", file=sys.stderr)
            return 1
        if MANIFEST_JSON.read_text() != text:
            print("manifest.json is stale; rerun build_manifest.py", file=sys.stderr)
            return 1
        print(f"manifest.json up to date ({manifest['n_jobs']} jobs)")
        return 0

    MANIFEST_JSON.write_text(text)
    print(f"wrote {MANIFEST_JSON} -- {manifest['n_jobs']} jobs "
          f"({manifest['n_phase1']} phase-1, {manifest['n_phase2']} phase-2)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
