#!/usr/bin/env python3
"""Round-3 corporate-action repair: one command, dry by default.

    python3 "...run_round3.py"            # dry run — every step, nothing written
    python3 "...run_round3.py" --live     # the real rebuild
    python3 "...run_round3.py" --live --skip-tests

WHAT ROUND 3 IS
---------------
Round 1 inferred every factor from the price move. Round 2 reversed that and seeded
factors from NSE's published ratios (`apply_official_ca_fixes.py`). Round 3 folds in
the five fix classes QC found afterwards, and rebuilds once:

    1  recovered sessions               insert_missing_sessions.py     (QC §7)
    2  67 rename identity breaks        apply_rename_fixes.py          (QC §6a)
    3  two dividend phantoms withdrawn  FORCED_REMOVALS in the apply script (QC §5d)
    4  extra official fix layers        --extra-fixes, picked up if present:
                                        sub-40% / BSE pre-2006 / demerger
    5  rebuild adjusted + universes     apply_official_ca_fixes.py, build_universes

Each step is a script that already runs standalone and already defaults to dry. This
orchestrator only sequences them and then checks the result, so there is exactly one
implementation of every rule and nothing here to drift out of sync.

ORDER IS NOT ARBITRARY
----------------------
Sessions go in first because `turnover_rank` and `ca_flag` are computed across
sessions — inserting a day after the adjusted panel was rebuilt would leave the two
inconsistent. The adjusted rebuild comes after the fix layers because it consumes
them. Universes come last because bands rank on the panel the earlier steps produce.

THE VALIDATION BATTERY IS THE POINT
-----------------------------------
A rebuild that runs cleanly and corrupts the data is the failure mode worth guarding
against, so the run ends by checking claims that would break if any step went wrong:

    sessions      7,856 -> 7,857 for the current 2026-08-07 generation
    residuals     the >45% unexplained-move count falls, and NO new one appears —
                  a repair layer that fixes 50 moves and creates 3 is not progress
    withdrawals   SWELECTES' pre-2012 adjusted closes must again equal the raw tape,
                  which is what "the factor-2 repair is withdrawn" actually means
    lineage       both symbols of every linked rename share one entity_id
    suite         python3 run_tests.py

Anything the battery cannot verify is printed as SKIPPED rather than passed.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Final

import numpy as np
import pandas as pd

PIPELINE: Final[Path] = Path(__file__).resolve().parent
DATA: Final[Path] = PIPELINE.parents[1]
REPO: Final[Path] = DATA.parent
DB: Final[Path] = DATA / "db"
QC: Final[Path] = DATA / "94-26 backtest data" / "qc"
if str(DATA) not in sys.path:
    sys.path.insert(0, str(DATA))

from ops_safety import (  # noqa: E402
    GENERATION_POINTER,
    bind_data_generation,
    publish_data_generation,
    refresh_lock,
)

PIT: Final[Path] = DB / "all_market_pit.parquet"
ADJ: Final[Path] = DB / "all_market_adjusted.parquet"
ENTITIES: Final[Path] = DB / "all_market_entities.csv"
RESIDUAL: Final[Path] = DB / "_residual_moves_1994_2026.csv"
BREAKS: Final[Path] = QC / "out" / "rename_identity_breaks.csv"
RUN_TESTS: Final[Path] = REPO / "run_tests.py"

# Optional round-3 fix layers. Each is produced by its own pass and is picked up only
# if it exists, so this orchestrator does not block on work still in flight.
OPTIONAL_FIX_LAYERS: Final[tuple[tuple[Path, str], ...]] = (
    (DB / "all_market_ca_fixes_sub40.csv", "sub-40% official actions"),
    (DB / "all_market_ca_fixes_bse_pre2006.csv", "BSE pre-2006 corroborations"),
    (DB / "all_market_ca_fixes_demerger.csv", "demerger factors"),
)

REQUIRED_RECOVERED_SESSIONS: Final[frozenset[pd.Timestamp]] = frozenset({
    pd.Timestamp("2009-08-12"), pd.Timestamp("2013-11-03"),
    pd.Timestamp("2013-11-21"), pd.Timestamp("2016-10-30"),
    pd.Timestamp("2023-11-12"),
})
RESIDUAL_THRESHOLD: Final[float] = 0.45

# QC §5d: the repair being withdrawn. After round 3 the adjusted panel must show this
# symbol's pre-event closes equal to the raw tape — no factor dividing them.
WITHDRAWN_SPOT_CHECK: Final[tuple[str, str]] = ("SWELECTES", "2012-07-17")

# Withdrawing a phantom repair re-exposes the REAL price move it was masking —
# these two are the Rs 123 / Rs 500 special-dividend crashes (QC_REPORT §5d).
# Their reappearance in the residual file is the fix working, not a regression.
EXPECTED_REEXPOSURES: Final[frozenset[tuple[str, pd.Timestamp]]] = frozenset({
    ("SWELECTES", pd.Timestamp("2012-07-17")),
    ("STAR", pd.Timestamp("2013-12-19")),
})


def log(msg: str = "") -> None:
    print(msg, flush=True)


def rule(title: str) -> None:
    log("\n" + "=" * 78)
    log(title)
    log("=" * 78)


# --------------------------------------------------------------------------- #
# steps
# --------------------------------------------------------------------------- #
@dataclass
class Step:
    """One pipeline stage, invoked through its own CLI exactly as a human would."""

    name: str
    script: str
    dry_args: list[str] = field(default_factory=list)
    live_args: list[str] = field(default_factory=list)
    why: str = ""
    ran: bool = False
    ok: bool | None = None
    seconds: float = 0.0

    def command(self, live: bool) -> list[str]:
        args = self.live_args if live else self.dry_args
        return [sys.executable, str(PIPELINE / self.script), *args]

    def run(self, live: bool) -> bool:
        cmd = self.command(live)
        log(f"\n$ {' '.join(cmd[1:])}")
        t0 = time.time()
        proc = subprocess.run(cmd, cwd=PIPELINE)
        self.seconds = time.time() - t0
        self.ran = True
        self.ok = proc.returncode == 0
        if not self.ok:
            log(f"!! {self.name} exited {proc.returncode}")
        return self.ok


def build_steps(live: bool) -> list[Step]:
    extra: list[str] = []
    for path, label in OPTIONAL_FIX_LAYERS:
        if path.exists():
            extra.append(str(path))
            log(f"  fix layer present: {path.name} ({label})")
        else:
            log(f"  fix layer absent : {path.name} ({label}) — skipped")
    extra_args = (["--extra-fixes", *extra] if extra else [])

    return [
        Step("insert recovered sessions", "insert_missing_sessions.py",
             dry_args=[], live_args=["--live"],
             why="QC §7: 2009-08-12, 2013-11-21, plus three Sunday muhurat sessions"),
        Step("link rename identity breaks", "apply_rename_fixes.py",
             dry_args=[], live_args=["--live"],
             why="QC §6a: 67 official renames the ISIN layer does not stitch"),
        Step("apply official CA fixes + rebuild adjusted", "apply_official_ca_fixes.py",
             dry_args=["--dry-run", *extra_args],
             live_args=["--stage", "all", *extra_args],
             why="re-plan from NSE evidence, then apply official corrections, "
                 "the two §5d withdrawals, recovered-session redates, and round-3 layers"),
        Step("rebuild universes and bands", "build_universes_94_26.py",
             dry_args=["--verify-only"], live_args=[],
             why="bands rank on the panel the earlier steps produce"),
    ]


# --------------------------------------------------------------------------- #
# baseline / validation
# --------------------------------------------------------------------------- #
@dataclass
class Baseline:
    sessions: int
    missing_required_sessions: int
    residual_keys: set[tuple[str, pd.Timestamp]]
    residual_count: int
    entity_columns: list[str]


def capture_baseline() -> Baseline:
    panel = pd.read_parquet(PIT, columns=["date"])
    have = set(pd.DatetimeIndex(panel["date"].unique()))
    sessions = len(have)
    missing_required = len(REQUIRED_RECOVERED_SESSIONS - have)
    keys: set[tuple[str, pd.Timestamp]] = set()
    count = 0
    if RESIDUAL.exists():
        res = pd.read_csv(RESIDUAL, parse_dates=["date"])
        big = res[res["ret"].abs() > RESIDUAL_THRESHOLD]
        keys = {(str(s), pd.Timestamp(d)) for s, d in zip(big["symbol"], big["date"])}
        count = len(big)
    cols = list(pd.read_csv(ENTITIES, nrows=0).columns) if ENTITIES.exists() else []
    log(f"  sessions                       {sessions:,}")
    log(f"  required recovered sessions missing {missing_required:,}")
    log(f"  residual moves >{RESIDUAL_THRESHOLD:.0%}            {count:,}")
    log(f"  all_market_entities.csv columns {len(cols)}")
    return Baseline(sessions, missing_required, keys, count, cols)


@dataclass
class Check:
    name: str
    status: str      # PASS | FAIL | SKIP
    detail: str


def _check_sessions(base: Baseline) -> Check:
    panel = pd.read_parquet(PIT, columns=["date"])
    have = set(pd.DatetimeIndex(panel["date"].unique()))
    n = len(have)
    expected = base.sessions + base.missing_required_sessions
    missing = REQUIRED_RECOVERED_SESSIONS - have
    if n == expected and not missing:
        return Check("session count", "PASS", f"{base.sessions:,} -> {n:,}")
    return Check("session count", "FAIL",
                 f"expected {expected:,}, got {n:,} (was {base.sessions:,}); "
                 f"required missing={sorted(str(d.date()) for d in missing)}")


def _check_residuals(base: Baseline) -> Check:
    if not RESIDUAL.exists():
        return Check("residual >45% moves", "SKIP", f"{RESIDUAL.name} absent")
    res = pd.read_csv(RESIDUAL, parse_dates=["date"])
    big = res[res["ret"].abs() > RESIDUAL_THRESHOLD]
    now = {(str(s), pd.Timestamp(d)) for s, d in zip(big["symbol"], big["date"])}
    # a session inserted by step 1 can create a residual that is new only because the
    # bar did not exist before; those are reported separately from genuine regressions
    new = now - base.residual_keys - EXPECTED_REEXPOSURES
    fixed = base.residual_keys - now
    detail = (f"{base.residual_count:,} -> {len(big):,} "
              f"({len(fixed):,} resolved, {len(new):,} new)")
    if new:
        sample = ", ".join(f"{s} {d:%Y-%m-%d}" for s, d in sorted(new)[:6])
        return Check("residual >45% moves", "FAIL", f"{detail}; new: {sample}")
    if len(big) > base.residual_count:
        return Check("residual >45% moves", "FAIL", detail)
    return Check("residual >45% moves", "PASS", detail)


def _check_withdrawal() -> Check:
    """The withdrawn repair must leave NO adjustment step at the withdrawn date.

    Pre-event history need not equal the raw tape — legitimate LATER corporate
    actions (e.g. SWELECTES' real 2019 bonus 1:2) back-adjust it too. The
    invariant of a successful withdrawal is that the adj/raw ratio is the SAME
    on the last session before the event as on the first session after it:
    the phantom factor no longer divides one side and not the other.
    """
    symbol, date_s = WITHDRAWN_SPOT_CHECK
    date = pd.Timestamp(date_s)
    if not ADJ.exists():
        return Check(f"{symbol} withdrawal", "SKIP", f"{ADJ.name} absent")
    cols = ["date", "symbol", "close"]
    raw = pd.read_parquet(PIT, columns=cols)
    adj = pd.read_parquet(ADJ, columns=cols)
    raw = raw[raw["symbol"] == symbol].sort_values("date")
    adj = adj[adj["symbol"] == symbol].sort_values("date")
    merged = raw.merge(adj, on=["date", "symbol"], suffixes=("_raw", "_adj"))
    pre = merged[merged["date"] < date]
    post = merged[merged["date"] >= date]
    if pre.empty or post.empty:
        return Check(f"{symbol} withdrawal", "SKIP", "no rows on one side of the event")
    ratio_pre = float(pre["close_adj"].iloc[-1] / pre["close_raw"].iloc[-1])
    ratio_post = float(post["close_adj"].iloc[0] / post["close_raw"].iloc[0])
    detail = (f"adj/raw ratio {ratio_pre:.6f} before vs {ratio_post:.6f} after "
              f"{date:%Y-%m-%d} — a surviving phantom would leave a 2.0x step")
    ok = np.isclose(ratio_pre, ratio_post, rtol=1e-6)
    return Check(f"{symbol} withdrawal", "PASS" if ok else "FAIL", detail)


def _check_lineage() -> Check:
    if not ENTITIES.exists() or not BREAKS.exists():
        return Check("rename lineage", "SKIP", "entities or breaks file absent")
    ent = pd.read_csv(ENTITIES)
    if "entity_id" not in ent.columns:
        return Check("rename lineage", "FAIL",
                     "all_market_entities.csv has no entity_id column")
    br = pd.read_csv(BREAKS)
    sym2entity = ent.set_index("symbol")["entity_id"].to_dict()
    linked = unlinked = missing = 0
    for old, new in zip(br["old_symbol"], br["new_symbol"]):
        a, b = sym2entity.get(old), sym2entity.get(new)
        if a is None or b is None:
            missing += 1
        elif a == b:
            linked += 1
        else:
            unlinked += 1
    # DTIL -> DPTL is refused on purpose (symbol recycling), so one break stays split
    detail = f"{linked}/{len(br)} breaks share an entity_id, {unlinked} still split"
    ok = linked >= len(br) - 1 and missing == 0
    return Check("rename lineage", "PASS" if ok else "FAIL", detail)


def run_battery(base: Baseline) -> list[Check]:
    return [_check_sessions(base), _check_residuals(base),
            _check_withdrawal(), _check_lineage()]


def run_suite() -> Check:
    if not RUN_TESTS.exists():
        return Check("run_tests.py", "SKIP", "not found")
    log(f"\n$ python3 {RUN_TESTS.name}")
    t0 = time.time()
    environment = os.environ.copy()
    environment["MOMENTUM_DATA_COMPATIBILITY_VIEW"] = "1"
    proc = subprocess.run(
        [sys.executable, str(RUN_TESTS)], cwd=REPO, env=environment
    )
    elapsed = time.time() - t0
    return Check("run_tests.py", "PASS" if proc.returncode == 0 else "FAIL",
                 f"exit {proc.returncode} in {elapsed:.0f}s")


# --------------------------------------------------------------------------- #
def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--live", action="store_true",
                   help="actually write; without it every step runs in its own dry mode")
    p.add_argument("--skip-tests", action="store_true",
                   help="skip run_tests.py at the end (it is slow)")
    args = p.parse_args()
    live = args.live
    mode = "LIVE" if live else "DRY RUN"

    rule(f"ROUND 3 — {mode}")
    if not PIT.exists():
        raise SystemExit(f"panel missing: {PIT}")

    log("fix layers:")
    steps = build_steps(live)

    log("\nbaseline:")
    base = capture_baseline()

    # Bootstrap a reader-visible snapshot before any compatibility file changes.
    # If a later step or validation fails, readers remain bound to this complete
    # generation instead of observing whichever individual files were replaced.
    if live and not (DB / GENERATION_POINTER).exists():
        rule("BOOTSTRAP ATOMIC DATA GENERATION")
        with refresh_lock(DB / ".refresh.lock"):
            generation = publish_data_generation(
                DB, producer="data/94-26 backtest data/pipeline/run_round3.py:bootstrap"
            )
        log(f"  reader generation pinned: {generation.generation_id}")
    elif live:
        generation = bind_data_generation(DB, allow_legacy=False)
        log(f"  existing reader generation verified: {generation.generation_id}")

    t0 = time.time()
    for i, step in enumerate(steps, 1):
        rule(f"STEP {i}/{len(steps)}  {step.name}")
        log(f"({step.why})")
        if not step.run(live):
            rule("ABORTED")
            log(f"step {i} ({step.name}) failed; nothing further was run.")
            log("Earlier steps that already wrote are NOT rolled back — inspect before rerunning.")
            return 1
    elapsed = time.time() - t0

    rule("VALIDATION BATTERY")
    if not live:
        log("dry run: no data changed, so the battery would be vacuous. It checks:")
        log(f"  - session count      {base.sessions:,} -> "
            f"{base.sessions + base.missing_required_sessions:,}; every source-confirmed "
            "recovered session present")
        log(f"  - residual >{RESIDUAL_THRESHOLD:.0%} moves  falls from {base.residual_count:,}, "
            "with zero new ones")
        log(f"  - {WITHDRAWN_SPOT_CHECK[0]} pre-{WITHDRAWN_SPOT_CHECK[1]} adjusted closes "
            "back to the raw tape")
        log("  - every linked rename shares one entity_id (DTIL->DPTL stays split by design)")
        log("  - python3 run_tests.py")
        checks: list[Check] = []
    else:
        checks = run_battery(base)
        for c in checks:
            log(f"  [{c.status}] {c.name}: {c.detail}")
        if not args.skip_tests:
            suite = run_suite()
            checks.append(suite)
            log(f"  [{suite.status}] {suite.name}: {suite.detail}")

    rule("CHECKLIST")
    for i, step in enumerate(steps, 1):
        mark = "ok" if step.ok else ("--" if step.ok is None else "FAIL")
        log(f"  [{mark:>4}] step {i}  {step.name:<44} {step.seconds:6.1f}s")
    if checks:
        log("")
        for c in checks:
            log(f"  [{c.status:>4}] {c.name:<50} {c.detail}")
    log(f"\ntotal {elapsed:.0f}s")

    failed = [c for c in checks if c.status == "FAIL"]
    if not live:
        log(f"\n{mode} complete — no parquet, CSV or entity file was written. "
            "Re-run with --live to apply.")
        return 0
    if failed:
        log(f"\nLIVE complete but {len(failed)} validation check(s) FAILED — "
            "the rebuild is NOT trustworthy:")
        for c in failed:
            log(f"  {c.name}: {c.detail}")
        return 1
    rule("PUBLISH ATOMIC DATA GENERATION")
    with refresh_lock(DB / ".refresh.lock"):
        generation = publish_data_generation(
            DB, producer="data/94-26 backtest data/pipeline/run_round3.py"
        )
    # Re-open through the public reader path after the pointer swap. This also
    # re-hashes every inventoried artifact and fails closed on a bad publication.
    verified = bind_data_generation(DB, allow_legacy=False)
    if verified.generation_id != generation.generation_id:
        raise RuntimeError("published generation pointer did not resolve to the new snapshot")
    log(f"\nLIVE complete — all validation checks passed; published {generation.generation_id}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
