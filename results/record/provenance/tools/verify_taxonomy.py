#!/usr/bin/env python3
"""Verify results/record/provenance/BY_MOMENTUM_STYLE.md (the taxonomy view) and
results/record/provenance/TAXONOMY.md.

Three checks:
  1. REPORT-ONLY. Every repo-relative path cited in backticks in those two documents
     is resolved and the misses are printed with a count. It does not set the exit
     code — see WHY CHECK 1 IS REPORT-ONLY below.
  2. results/record/provenance/TAXONOMY.md numbers its entries contiguously from 1 inside each of its
     three sections, and the highest number matches the machine-readable COUNTS
     block and the rendered Counts table
  3. nothing anywhere still points at futures/F&O code or data (deleted 2026-07-27,
     see results/record/provenance/DELETIONS.md)

Checks 2 and 3 still fail loudly. They are statements about this repo as it stands:
a miscounted section and a resurrected futures reference are both bugs today.

WHY CHECK 1 IS REPORT-ONLY
--------------------------
As of 2026-08-02, TAXONOMY.md and BY_MOMENTUM_STYLE.md are **historical provenance
documents**, and both carry a banner at the top saying so. They record what this repo
contained when the catalog was taken. Roughly 113 of their citations no longer resolve,
because the files were deleted in `b1c3601` (the scanner tree) and `98c5524` (the
four-folder restructure) — they are recoverable with `git show b1c3601:<path>`, which is
what the banner tells the reader to do.

Those citations were deliberately not rewritten. Rewriting them would erase the record
of what was there, which is the only thing these two files exist to preserve. So failing
on them would be asserting that history is a bug: the script would demand that a
document about the past describe the present, and the only way to satisfy it would be to
destroy the evidence. It prints the misses instead, so the number stays visible without
being a gate.

If a *new* catalog of the current tree is ever written, it should get its own hard check
rather than reusing this one.

There used to be a fourth check, run first: that every symlink under
by_momentum_style/ was relative and resolved inside the repo. It was retired on
2026-08-01 when the 14 style sub-directories and their 166 symlinks were collapsed
into a single README. There are no symlinks left to check, so the check could only
ever pass vacuously. Check 1 is now the load-bearing one: because the browsing view
no longer holds links to the real files, the backticked paths in it are the *only*
thing tying the catalog to the code, and a stale path is no longer caught by a
broken link.

That surviving README became docs/BY_MOMENTUM_STYLE.md on 2026-08-02, when the
one-README-plus-one-script by_momentum_style/ folder was folded into docs/ and this
script moved to docs/tools/. Later the same day docs/ was retired into
results/record/, so the pair now lives in results/record/provenance/ and this script
in results/record/provenance/tools/.

Run from anywhere:  python3 results/record/provenance/tools/verify_taxonomy.py
                    python3 ... /verify_taxonomy.py --list-stale   # print check 1's misses
Exit code 0 = checks 2 and 3 clean.
"""
from __future__ import annotations

import glob as globmod
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
DOCS = REPO / "results" / "record" / "provenance"

# the two documents this script is the gate for
TAXONOMY_DOCS = (DOCS / "BY_MOMENTUM_STYLE.md", DOCS / "TAXONOMY.md")

# The repo's four top-level folders since the 2026-08-02 restructure (98c5524).
TOP_LEVEL = ("strategies/", "data/", "backtest/", "results/")

# Prefixes that were top-level before 2026-08-02 and are cited all over the two
# historical documents. They are recognised only so the report-only check can *count*
# them; a hit here can never resolve on disk and is expected.
RETIRED_TOP_LEVEL = ("scanners/", "webapp/", "visualiser/", "docs/", "strategies_dropin/")

# paths cited in prose to document that they are deliberately absent from the repo
KNOWN_ABSENT: set[str] = set()


def _expand_braces(token: str) -> list[str]:
    m = re.search(r"\{([^{}]*)\}", token)
    if not m:
        return [token]
    out = []
    for part in m.group(1).split(","):
        out.extend(_expand_braces(token[: m.start()] + part.strip() + token[m.end():]))
    return out


def _candidate_paths(text: str) -> set[str]:
    """Backticked repo-relative paths only.

    Deliberately ignores bare filenames like `run_fno.py`. Documentation legitimately
    names deleted files when explaining that they were deleted and why — see
    results/record/provenance/DELETIONS.md and the merge note in
    scanners/registry/RESEARCH_SLEEVE_REGISTRY.md, which still names the weekly exit
    runner so that anyone comparing old exit results learns about the daily-vs-weekly
    stop change (that registry itself went with the scanner tree in b1c3601). Requiring a TOP_LEVEL prefix is what keeps prose about a removal from
    being read as a claim that the file still exists. Do not "tighten" this to match
    bare *.py names without first giving those notes an exemption.
    """
    found = set()
    for raw in re.findall(r"`([^`\n]+)`", text):
        # expand braces before splitting on whitespace: `dir/{a.py, b.py}` is one citation
        for expanded in _expand_braces(raw.strip()):
            token = expanded.split()[0] if expanded.split() else ""
            # `module.py::function` cites a symbol inside a file; check the file
            token = token.split("::")[0].rstrip(",;:.")
            if token.startswith(TOP_LEVEL + RETIRED_TOP_LEVEL):
                found.add(token)
    return found


def report_cited_paths() -> list[str]:
    """Resolve every backticked citation in the two historical documents.

    Returns the warnings for printing. The caller must NOT fold them into the exit
    code: these two files are historical provenance and their stale paths are the
    record, not a defect. See the module docstring.
    """
    warnings = []
    docs = list(TAXONOMY_DOCS)
    total = 0
    for doc in docs:
        text = doc.read_text()
        for rel in sorted(_candidate_paths(text)):
            if rel in KNOWN_ABSENT:
                continue
            total += 1
            if any(ch in rel for ch in "*?["):
                if not globmod.glob(str(REPO / rel)):
                    warnings.append(f"NO MATCH for glob `{rel}` in {doc.relative_to(REPO)}")
            elif not (REPO / rel).exists():
                warnings.append(f"MISSING `{rel}` cited in {doc.relative_to(REPO)}")
    print(f"  {total} cited paths resolved across {len(docs)} documents; "
          f"{len(warnings)} do not exist in the current tree "
          f"(expected — recover with `git show b1c3601:<path>`)")
    return warnings


SECTION_HEADINGS = {
    "# 1. SCANNERS": "SCANNERS",
    "# 2. STRATEGIES": "STRATEGIES",
    "# 3. EXIT RULES & OVERLAYS": "EXITS",
}


def _entry_numbers(body: str) -> list[int]:
    """Expand the '#' column of every entry row: '7' -> [7], '21-28' -> [21..28]."""
    numbers: list[int] = []
    for line in body.splitlines():
        if not line.startswith("|"):
            continue
        cell = line.split("|")[1].strip()
        m = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", cell)
        if m:
            numbers.extend(range(int(m.group(1)), int(m.group(2)) + 1))
        elif cell.isdigit():
            numbers.append(int(cell))
    return numbers


def check_taxonomy_counts() -> list[str]:
    problems = []
    text = (DOCS / "TAXONOMY.md").read_text()

    block = re.search(r"<!--\s*COUNTS\s*(.*?)-->", text, re.S)
    if not block:
        return ["COUNT: results/record/provenance/TAXONOMY.md has no machine-readable "
                "<!-- COUNTS --> block"]
    declared: dict[str, dict[str, int]] = {}
    for line in block.group(1).strip().splitlines():
        name, _, rest = line.partition(":")
        declared[name.strip()] = {
            k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", rest)
        }

    # split the document into its three top-level sections
    bounds = []
    for line_no, line in enumerate(text.splitlines()):
        if line.strip() in SECTION_HEADINGS:
            bounds.append((line_no, SECTION_HEADINGS[line.strip()]))
    lines = text.splitlines()
    for i, (start, section) in enumerate(bounds):
        end = bounds[i + 1][0] if i + 1 < len(bounds) else len(lines)
        body = "\n".join(lines[start:end])
        numbers = _entry_numbers(body)
        counts = declared.get(section)
        if counts is None:
            problems.append(f"COUNT: section '{section}' missing from the COUNTS block")
            continue
        # numbered entries are the things that exist as artefacts here — runnable or
        # archived. Spec-only entries have no code, so they are listed but not numbered.
        expected = counts.get("runnable", 0) + counts.get("archived", 0)
        if sorted(numbers) != list(range(1, expected + 1)):
            missing = sorted(set(range(1, expected + 1)) - set(numbers))
            extra = sorted(n for n in set(numbers) if n > expected)
            dupes = sorted({n for n in numbers if numbers.count(n) > 1})
            problems.append(
                f"COUNT: '{section}' declares runnable+archived={expected} but its entry "
                f"numbering is not 1..{expected} (missing {missing or 'none'}, "
                f"beyond range {extra or 'none'}, duplicated {dupes or 'none'})"
            )

    # the rendered table must agree with the machine-readable block
    labels = {"SCANNERS": "SCANNERS", "STRATEGIES": "STRATEGIES",
              "EXITS": "EXIT RULES & OVERLAYS"}
    for section, counts in declared.items():
        label = re.escape(labels[section])
        m = re.search(rf"^\|\s*{label}\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|",
                      text, re.M)
        if not m:
            problems.append(f"COUNT: no rendered Counts row for '{section}'")
            continue
        total, runnable, spec, archived = (int(m.group(i)) for i in range(1, 5))
        want = (counts.get("runnable", 0), counts.get("spec", 0), counts.get("archived", 0))
        if (runnable, spec, archived) != want:
            problems.append(
                f"COUNT: '{section}' table says {runnable}/{spec}/{archived} "
                f"(runnable/spec/archived) but the COUNTS block says {want[0]}/{want[1]}/{want[2]}"
            )
        elif total != sum(want):
            problems.append(
                f"COUNT: '{section}' totals {total} but {want[0]}+{want[1]}+{want[2]} = {sum(want)}"
            )
    print(f"  {len(declared)} section counts checked against the entry numbering")
    return problems


FUTURES_PATTERN = re.compile(r"fno_universe|run_fno|run_futures_real|fetch_futures|"
                             r"data/futures_csv|dhan_futures", re.I)


def check_no_futures() -> list[str]:
    """Futures code and data were deleted 2026-07-27; nothing may still point at them."""
    problems = []
    checked = 0
    docs = list(TAXONOMY_DOCS) + [
        DOCS / "SOURCES.md",
        DOCS / "GUIDE.md",
        REPO / "README.md",
        REPO / "data" / "README.md",
    ]
    for doc in docs:
        if not doc.exists():
            continue
        checked += 1
        for line_no, line in enumerate(doc.read_text().splitlines(), 1):
            # DELETIONS.md is the record of the removal, so it is allowed to name them,
            # and so is any line that explicitly points the reader at that record.
            if "DELETIONS.md" in line or "deleted" in line.lower():
                continue
            if FUTURES_PATTERN.search(line):
                problems.append(
                    f"FUTURES reference survives: {doc.relative_to(REPO)}:{line_no}: {line.strip()[:90]}"
                )
    for path in sorted(REPO.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        checked += 1
        if FUTURES_PATTERN.search(path.name):
            problems.append(f"FUTURES module survives: {path.relative_to(REPO)}")
    if (REPO / "data" / "futures_csv").exists():
        problems.append("FUTURES data survives: data/futures_csv/")
    print(f"  {checked} files checked for surviving futures references")
    return problems


def main(verbose: bool = False) -> int:
    print("1. cited paths (REPORT-ONLY - historical provenance documents)")
    warnings = report_cited_paths()
    print("2. taxonomy counts")
    p3 = check_taxonomy_counts()
    print("3. no futures references")
    p4 = check_no_futures()

    if warnings:
        print(f"\n{len(warnings)} STALE CITATION(S) - reported, not failed. These name the "
              f"pre-restructure tree;\n  they are recoverable from git history at b1c3601 / "
              f"98c5524 and are deliberately\n  left as written. Pass --list-stale to see "
              f"them.")
        if verbose:
            for w in warnings:
                print("  ", w)

    problems = p3 + p4
    if problems:
        print(f"\n{len(problems)} PROBLEM(S):")
        for p in problems:
            print("  ", p)
        return 1
    print("\nALL GATING CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main(verbose="--list-stale" in sys.argv))
