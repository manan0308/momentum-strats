#!/usr/bin/env python3
"""The one command: run a drop-in strategy file through the whole machine.

    python3 backtest/pipeline/run.py strategies/my_strat/strategy.py
    python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --universe all
    python3 backtest/pipeline/run.py strategies/my_strat/strategy.py --mode walkforward

WHAT IT DOES, IN ORDER
----------------------
1. imports the strategy file and validates the contract (``pipeline.contract``);
2. runs it full-period on each requested universe, through the same
   ``run_portfolio_backtest`` / ``run_event_backtest`` every study in this repo
   uses;
3. if the file declares a ``grid`` and ``--mode`` includes walk-forward, runs
   the fold-causal, research-selected walk-forward protocol over that grid
   (expanding train, 12-month test
   folds, parameters locked by train Sharpe before each window opens, Groww
   costs + 5bps slippage);
4. renders the visualiser report for every run directory, benchmarked against
   NIFTY500 / NIFTY_MIDCAP150 / NIFTY_SMALLCAP250;
5. writes each run to ``backtest/outputs/dropin_<name>_<universe>[_wf]/``, which
   is the directory the web app's catalog scans, so a finished run appears in
   the UI with no registration step;
6. prints one table: every universe by walk-forward estimate and full-period
   CAGR / Sharpe / MaxDD, with the report paths.

READING THE TABLE
-----------------
The ``WF est`` columns are the walk-forward stitch: parameters were chosen on
data strictly before each test window. They are fold-causal, research-selected
walk-forward estimates, not untouched holdout results. The
``full`` columns apply one parameter set over the whole history and are
in-sample -- useful for the trade list and the cost breakdown, not for a claim
about what the strategy would have earned.
"""
from __future__ import annotations

import argparse
import re
import json
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Final, Sequence

import pandas as pd

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from pipeline.contract import ContractError, Dropin, load_dropin  # noqa: E402
from pipeline.data import (  # noqa: E402
    ALL_MARKET_UNIVERSES,
    DEFAULTS,
    UNIVERSES,
    UniverseBundle,
    expand_universe_arg,
    get_universe_loader,
)
from all_market_data import universe_start_error, universe_valid_from  # noqa: E402
from pipeline.runner import (  # noqa: E402
    Costs,
    run_full_period,
    run_provenance,
    run_walkforward,
    validate_fold_window,
)
from artifact_contract import write_artifact_manifest  # noqa: E402
from research_protocol import DEFAULT_PROTOCOL, FULL_PERIOD_IN_SAMPLE_LABEL  # noqa: E402
from holdout_registry import (  # noqa: E402
    DEFAULT_REGISTRY_DIR,
    HoldoutRegistry,
    build_holdout_identity,
)
from data_sources import ALL_MARKET_ENTITIES  # noqa: E402
from pipeline.provenance import research_data_snapshot_sha256  # noqa: E402
from pipeline.publication import run_publication_lock  # noqa: E402

OUTPUTS_DIR: Final[Path] = _BACKTEST / "outputs"
# Prefixed so a drop-in run is identifiable at a glance in outputs/ and in the
# web app's strategy list, and so it sorts next to its siblings.
RUN_PREFIX: Final[str] = "dropin"
DEFAULT_BENCHMARKS: Final[tuple[str, ...]] = (
    "NIFTY500",
    "NIFTY_MIDCAP150",
    "NIFTY_SMALLCAP250",
)
MODES: Final[tuple[str, ...]] = ("full", "walkforward", "both")


def run_dir_for(
    dropin: Dropin, universe: str, walkforward: bool, run_tag: str = ""
) -> Path:
    suffix = "_wf" if walkforward else ""
    tag = f"_{run_tag}" if run_tag else ""
    return OUTPUTS_DIR / f"{RUN_PREFIX}_{dropin.name}_{universe}{suffix}{tag}"


# --------------------------------------------------------------------------- #
# reporting
# --------------------------------------------------------------------------- #
def _render_report_locked(run_dir: Path, benchmarks: Sequence[str]) -> Path | None:
    """Visualiser report into ``<run_dir>/report``. Never fatal to the run.

    Invoked as a subprocess, the way the web app invokes it: ``plot_report``
    imports its neighbours flatly (``import metrics``, ``import page``), which
    only resolves when it is the script being run. Importing it in-process would
    mean putting ``visualiser/`` on ``sys.path`` and letting four very generic
    module names into this process.

    A chart failing is not a reason to discard a backtest that already succeeded
    and is already on disk, so this reports and returns None rather than raising.
    """
    script = _REPO / "results" / "app" / "visualiser" / "plot_report.py"
    if not script.is_file():
        print(f"  [report] skipped: {script} not found")
        return None
    cmd = [sys.executable, str(script), str(run_dir)]
    if benchmarks:
        cmd += ["--benchmarks", ",".join(benchmarks)]
    done = subprocess.run(cmd, capture_output=True, text=True, cwd=str(_REPO))
    if done.returncode != 0:
        # A failed renderer must not leave unmanifested partial assets behind.
        shutil.rmtree(run_dir / "report", ignore_errors=True)
        tail = (done.stderr or done.stdout or "").strip().splitlines()
        print(f"  [report] FAILED for {run_dir.name} (exit {done.returncode})")
        for line in tail[-6:]:
            print(f"           {line}")
        return None
    report = run_dir / "report" / "report.html"
    if not report.is_file():
        shutil.rmtree(run_dir / "report", ignore_errors=True)
        return None
    try:
        _refresh_manifest(run_dir)
    except Exception as exc:
        # Restore the already-valid pre-report artifact rather than leaving a
        # report that the manifest does not inventory.
        shutil.rmtree(run_dir / "report", ignore_errors=True)
        print(f"  [report] discarded for {run_dir.name}: manifest refresh failed: {exc}")
        return None
    return report


def render_report(run_dir: Path, benchmarks: Sequence[str]) -> Path | None:
    """Render and manifest a report while excluding concurrent run replacement."""
    with run_publication_lock(run_dir):
        return _render_report_locked(run_dir, benchmarks)


def _refresh_manifest(run_dir: Path) -> Path | None:
    """Last-manifest semantics for optional report assets generated after a run."""
    path = run_dir / "artifact_manifest.json"
    if not path.is_file():
        return None  # compatibility for historical v1 outputs
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return write_artifact_manifest(
        run_dir,
        str(manifest["run_type"]),
        producer=str(manifest.get("producer") or "backtest/pipeline/run.py"),
        metadata=manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {},
        overwrite=True,
        already_locked=True,
    )


# --------------------------------------------------------------------------- #
# one universe
# --------------------------------------------------------------------------- #
def run_universe(
    dropin: Dropin,
    universe: str,
    args: argparse.Namespace,
    costs: Costs,
) -> dict[str, Any]:
    """Full-period and/or walk-forward for one universe. Returns a table row."""
    row: dict[str, Any] = {"universe": universe, "errors": []}
    print(f"\n{'=' * 78}\n{dropin.name} on {universe}\n{'=' * 78}")

    bundle: UniverseBundle = get_universe_loader(
        universe,
        args.start,
        args.end,
        glitch_filter=args.glitch_filter,
        causal_glitch_filter=args.causal_glitch_filter,
        glitch_threshold=args.glitch_threshold_pct / 100.0,
        ca_risk_policy=args.ca_risk_policy,
        legacy_pit_prices=args.legacy_pit_prices,
        min_history_days=int(dropin.meta.get("min_history", 1)),
    )
    research_label = DEFAULT_PROTOCOL.validate_window(
        bundle.sessions[0], bundle.sessions[-1], purpose=args.purpose,
        sessions=bundle.sessions,
    )
    row["sessions"] = len(bundle.sessions)
    row["window"] = f"{bundle.sessions[0].date()}..{bundle.sessions[-1].date()}"

    if args.purpose == "prospective_holdout":
        if args.legacy_pit_prices:
            raise ValueError(
                "prospective holdout requires the canonical adjusted data generation; "
                "legacy per-symbol price directories cannot be prefix-locked"
            )
        provenance = run_provenance(dropin, bundle, args.argv)
        snapshot_inputs = (
            *getattr(bundle, "input_paths", ()),
            *getattr(dropin, "data_inputs", ()),
            ALL_MARKET_ENTITIES,
        )
        locked_data_sha256 = (
            research_data_snapshot_sha256(snapshot_inputs, DEFAULT_PROTOCOL.cutoff)
            if len(snapshot_inputs) > 1
            else str(provenance["data"]["aggregate_sha256"])
        )
        identity = build_holdout_identity(
            champion=dropin.name,
            champion_sha256=str(provenance["strategy"]["aggregate_sha256"]),
            universe=bundle.name,
            code_sha256=str(provenance["code"]["aggregate_sha256"]),
            data_sha256=locked_data_sha256,
            params=dropin.default_params(),
            run_config={
                "cost_model": costs.cost_model,
                "cost_bps": costs.cost_bps,
                "slippage_bps": costs.slippage_bps,
                "capital": costs.capital,
                "max_participation_pct": costs.max_participation_pct,
                "impact_coefficient_bps": costs.impact_coefficient_bps,
                "impact_cap_bps": costs.impact_cap_bps,
                "adv_window": costs.adv_window,
                "glitch_filter": bool(args.glitch_filter),
                "causal_glitch_filter": bool(args.causal_glitch_filter),
                "glitch_threshold_pct": args.glitch_threshold_pct,
                "legacy_pit_prices": bool(args.legacy_pit_prices),
            },
            strategy_mode=dropin.mode,
            strategy_kind=dropin.kind,
        )
        registry = HoldoutRegistry(args.holdout_registry)
        registration = registry.audit_metadata(identity)
        started = time.time()
        print(f"\n-- one-time preregistered holdout -> {registry.run_dir}")
        with registry.release(identity, bundle.sessions) as staged_out:
            full = run_full_period(
                dropin,
                bundle,
                costs,
                staged_out,
                argv=args.argv,
                research_label=research_label,
                in_sample=False,
                holdout_registration=registration,
            )
            staged_report = render_report(staged_out, args.benchmarks)
        full["out_dir"] = registry.run_dir
        row["full"] = full
        row["full_is_holdout"] = True
        row["full_report"] = (
            registry.run_dir / "report" / "report.html"
            if staged_report is not None else None
        )
        print(
            f"   RELEASED ONCE: CAGR {full['cagr_pct']}%  Sharpe {full['sharpe']}  "
            f"MaxDD {full['max_drawdown_pct']}%  trades {full['n_trades']}  "
            f"({time.time() - started:.0f}s)"
        )
        return row

    if args.mode in ("full", "both"):
        out = run_dir_for(dropin, universe, walkforward=False, run_tag=args.run_tag)
        print(f"\n-- full period ({dropin.default_params() or 'no parameters'}) -> {out.name}")
        started = time.time()
        try:
            full = run_full_period(
                dropin,
                bundle,
                costs,
                out,
                argv=args.argv,
                research_label=(
                    research_label
                    if args.purpose == "prospective_holdout"
                    else FULL_PERIOD_IN_SAMPLE_LABEL
                ),
            )
            row["full"] = full
            row["full_report"] = render_report(out, args.benchmarks)
            print(f"   CAGR {full['cagr_pct']}%  Sharpe {full['sharpe']}  "
                  f"MaxDD {full['max_drawdown_pct']}%  trades {full['n_trades']}  "
                  f"({time.time() - started:.0f}s)")
        except Exception as exc:
            row["errors"].append(f"full-period: {type(exc).__name__}: {exc}")
            traceback.print_exc()

    if args.mode in ("walkforward", "both"):
        if not dropin.grid:
            print("\n-- walk-forward skipped: the strategy declares no META['grid'], "
                  "so there is nothing to select between per fold")
            row["wf_skipped"] = "no grid"
        else:
            out = run_dir_for(dropin, universe, walkforward=True, run_tag=args.run_tag)
            print(f"\n-- walk-forward -> {out.name}")
            try:
                blind = run_walkforward(
                    dropin, bundle, costs, out,
                    train_start=args.train_start,
                    first_test_start=args.first_test_start,
                    test_months=args.test_months,
                    select_by=args.select_by,
                    full_reference=args.full_reference,
                    argv=args.argv,
                    research_label=research_label,
                )
                if blind["summary"].get("oos_execution") == "continuous-live":
                    row["blind"] = blind
                    row["blind_report"] = render_report(out, args.benchmarks)
                else:
                    row["diagnostic"] = blind
                    row["diagnostic_report"] = render_report(out, args.benchmarks)
                    print("   DIAGNOSTIC ONLY: fold state restarts; not a live/OOS curve")
            except Exception as exc:
                row["errors"].append(f"walk-forward: {type(exc).__name__}: {exc}")
                traceback.print_exc()

    return row


# --------------------------------------------------------------------------- #
# the console table
# --------------------------------------------------------------------------- #
def _cell(value: Any, digits: int = 2) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def print_table(dropin: Dropin, rows: Sequence[dict[str, Any]]) -> None:
    header = (
        f"{'universe':<10}{'window':<24}"
        f"{'WF est CAGR':>11}{'WF est SR':>10}{'WF est DD':>10}"
        f"{'full CAGR':>11}{'full SR':>10}{'full DD':>10}"
    )
    print(f"\n\n{'=' * len(header)}")
    print(f"{dropin.name}  ({dropin.mode} mode, {dropin.path.name})")
    print("=" * len(header))
    print(header)
    print("-" * len(header))
    for row in rows:
        blind = row.get("blind") or {}
        full = row.get("full") or {}
        print(
            f"{row['universe']:<10}{row.get('window', '-'):<24}"
            f"{_cell(blind.get('cagr_pct')):>11}{_cell(blind.get('sharpe')):>10}"
            f"{_cell(blind.get('max_drawdown_pct'), 1):>10}"
            f"{_cell(full.get('cagr_pct')):>11}{_cell(full.get('sharpe')):>10}"
            f"{_cell(full.get('max_drawdown_pct'), 1):>10}"
        )
    print("-" * len(header))
    print(
        "WF est = fold-causal, research-selected walk-forward estimate; "
        "not an untouched holdout"
    )
    if any(row.get("full_is_holdout") for row in rows):
        print("full  = the one preregistered fixed-config prospective holdout release")
    else:
        print("full  = one parameter set over the whole history: IN-SAMPLE, not a forecast")

    print("\nrun directories (these are what the web app catalog scans):")
    for row in rows:
        for key, tag in (
            ("full", "full  "), ("blind", "WF est"), ("diagnostic", "diag  ")
        ):
            payload = row.get(key)
            if not payload:
                continue
            out = Path(payload["out_dir"])
            print(f"  {tag} {row['universe']:<9} {out}   ({payload['seconds']:.0f}s)")
            report = row.get(f"{key}_report")
            if report is not None:
                print(f"         report  {report}")

    if any(row.get("diagnostic") for row in rows):
        print("\ndiagnostic walk-forward outputs restart state at fold boundaries; "
              "their metrics are omitted from the WF estimate columns and must not be "
              "quoted as live OOS")

    failures = [(row["universe"], err) for row in rows for err in row.get("errors", [])]
    if failures:
        print("\nFAILURES:")
        for universe, err in failures:
            print(f"  {universe}: {err}")


# --------------------------------------------------------------------------- #
# cli
# --------------------------------------------------------------------------- #
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="run.py",
        description="Run a drop-in strategy file through the engine, the walk-forward "
                    "protocol, the visualiser and into the web app catalog.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "universes:\n"
            "  top500    CANONICAL survivorship-free top-500 (accurate from 1995-05-31)\n"
            "  top750    canonical top500 + 501-750 (accurate from 2004-07-30)\n"
            "  top1000   canonical top750 + 751-1000 (accurate from 2007-01-31)\n"
            "  all       all three canonical universes, narrowest to widest\n"
            "  nifty500  official point-in-time Nifty-500 membership (explicit universe)\n"
        ),
    )
    p.add_argument(
        "strategy", type=Path,
        help="path to a native drop-in .py file (for automatic native/custom routing, "
             "use backtest/run_strategy.py)",
    )
    p.add_argument("--universe", default="top500", choices=[*UNIVERSES, "all"],
                   help="canonical top500 by default; nifty500 is legacy compatibility")
    p.add_argument("--mode", default="both", choices=MODES,
                   help="full = one parameter set over the whole history (in-sample); "
                        "walkforward = fold-causal, research-selected estimate; "
                        "both (default)")
    p.add_argument(
        "--run-tag",
        default="",
        help="optional filename-safe suffix for new artifacts (for example v2)",
    )
    p.add_argument("--start", default=None,
                   help="first session (default: the universe's own earliest usable date)")
    p.add_argument("--end", default=None, help="last session (default: 2026-07-24)")
    p.add_argument("--train-start", default=None,
                   help="walk-forward train start (default: per universe)")
    p.add_argument("--first-test-start", default=None,
                   help="first walk-forward estimate window (default: per universe)")
    p.add_argument("--test-months", type=int, default=12)
    p.add_argument("--select-by", default="sharpe", choices=("sharpe", "calmar", "cagr_pct"),
                   help="the train metric a fold locks its parameters by")
    p.add_argument("--cost-model", default="groww")
    p.add_argument("--cost-bps", type=float, default=10.0)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--capital", type=float, default=1_000_000.0)
    p.add_argument(
        "--max-participation-pct", type=float, default=0.0,
        help="maximum one-side order as percent of causal trailing ADV; 0 disables",
    )
    p.add_argument(
        "--impact-coefficient-bps", type=float, default=0.0,
        help="square-root impact in bps at 100%% of ADV; 0 disables",
    )
    p.add_argument(
        "--impact-cap-bps", type=float, default=0.0,
        help="optional per-side impact cap in bps; 0 means uncapped",
    )
    p.add_argument("--adv-window", type=int, default=20,
                   help="prior-session rolling window used for average daily traded value")
    p.add_argument("--benchmarks", default=",".join(DEFAULT_BENCHMARKS),
                   help="comma-separated index names from data/indices")
    p.add_argument("--glitch-filter", action=argparse.BooleanOptionalAction, default=False,
                   help="rejected: whole-window removal leaks future glitches into earlier folds")
    p.add_argument(
        "--causal-glitch-filter",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="quarantine each symbol only on/after its first observed scale jump",
    )
    p.add_argument("--glitch-threshold-pct", type=float, default=50.0)
    p.add_argument(
        "--ca-risk-policy",
        choices=("known_only", "all_flagged"),
        default="known_only",
        help=(
            "known_only quarantines the six reviewed unresolved CA events; "
            "all_flagged additionally applies the broad pre-2010 residual-move sensitivity set"
        ),
    )
    p.add_argument(
        "--legacy-pit-prices", action="store_true",
        help="nifty500 only: reproduce old PIT/equities CSV prices as a legacy diagnostic",
    )
    p.add_argument("--full-reference", action=argparse.BooleanOptionalAction, default=True,
                   help="walk-forward also reports the hindsight-best single parameter set")
    p.add_argument("--validate-only", action="store_true",
                   help="check the contract and exit without loading any prices")
    p.add_argument(
        "--purpose", choices=("research", "prospective_holdout"), default="research",
        help="research is locked through 2026-07-24; later data needs explicit holdout purpose",
    )
    p.add_argument(
        "--holdout-registry", type=Path, default=DEFAULT_REGISTRY_DIR,
        help=argparse.SUPPRESS,
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.glitch_filter and args.causal_glitch_filter:
        print(
            "CONTRACT ERROR: choose either --glitch-filter or "
            "--causal-glitch-filter, not both",
            file=sys.stderr,
        )
        return 2
    if args.run_tag and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,40}", args.run_tag):
        print("CONTRACT ERROR: --run-tag must be filename-safe", file=sys.stderr)
        return 2
    args.argv = list(sys.argv[1:] if argv is None else argv)
    args.benchmarks = [b.strip() for b in str(args.benchmarks).split(",") if b.strip()]

    if args.purpose == "prospective_holdout":
        if args.mode != "full":
            print(
                "CONTRACT ERROR: prospective holdout requires --mode full; "
                "walk-forward selection on holdout observations is forbidden",
                file=sys.stderr,
            )
            return 2
        if args.universe == "all":
            print(
                "CONTRACT ERROR: prospective holdout requires exactly one universe",
                file=sys.stderr,
            )
            return 2
        if args.start is None or args.end is None:
            print(
                "CONTRACT ERROR: prospective holdout requires explicit --start and --end",
                file=sys.stderr,
            )
            return 2

    try:
        dropin = load_dropin(args.strategy)
    except ContractError as exc:
        if "no META dict" in str(exc):
            print(
                "CONTRACT ERROR: this is not a native drop-in. If it is one of the "
                "intentional composite/stateful strategies, run it through "
                f"`python3 backtest/run_strategy.py run {args.strategy.parent.name}`.",
                file=sys.stderr,
            )
            return 2
        print(f"CONTRACT ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"strategy   {dropin.path}")
    print(f"name       {dropin.name}")
    print(f"mode       {dropin.mode}"
          + (f" ({dropin.kind})" if dropin.mode == "portfolio" else ""))
    print(f"rebalance  {dropin.rebalance if dropin.mode == 'portfolio' else 'event-driven'}")
    combos = dropin.combos()
    print(f"grid       {dropin.grid or 'none'}  ({len(combos)} combo"
          f"{'s' if len(combos) != 1 else ''})")
    print(f"full-run   {dropin.default_params() or 'no parameters'}")
    if args.mode == "walkforward" and not dropin.grid:
        print(
            "\nCONTRACT ERROR: --mode walkforward requires META['grid']; "
            "there is no parameter choice to lock per fold",
            file=sys.stderr,
        )
        return 2
    if args.mode == "both" and not dropin.grid:
        print("\nnote: no META['grid'], so there is nothing for the walk-forward to "
              "select between; only the full-period run will happen")

    universes = expand_universe_arg(args.universe)
    if dropin.supported_universes:
        unsupported = sorted(set(universes) - set(dropin.supported_universes))
        if unsupported:
            print(
                f"CONTRACT ERROR: {dropin.name} supports only "
                f"{list(dropin.supported_universes)}, requested {unsupported}",
                file=sys.stderr,
            )
            return 2
    valid_from, valid_to = dropin.data_valid_window
    for universe in universes:
        requested_dates = [
            pd.Timestamp(args.start or DEFAULTS[universe].train_start)
        ]
        if args.mode in {"walkforward", "both"}:
            requested_dates.extend(
                pd.Timestamp(value)
                for value in (args.train_start, args.first_test_start)
                if value is not None
            )
        requested_start = min(requested_dates)
        requested_end = pd.Timestamp(args.end or DEFAULTS[universe].end)
        if (
            universe in ALL_MARKET_UNIVERSES
            and requested_start < universe_valid_from(universe)
        ):
            print(
                f"CONTRACT ERROR: {universe_start_error(universe, requested_start)}",
                file=sys.stderr,
            )
            return 2
        if args.mode in {"walkforward", "both"} and dropin.grid:
            effective_start = pd.Timestamp(args.start or DEFAULTS[universe].train_start)
            train = pd.Timestamp(args.train_start or max(
                pd.Timestamp(DEFAULTS[universe].train_start), effective_start
            ))
            if args.first_test_start is not None:
                first_test = pd.Timestamp(args.first_test_start)
            else:
                default_test = pd.Timestamp(DEFAULTS[universe].first_test_start)
                if default_test > train:
                    first_test = default_test
                else:
                    default_train = pd.Timestamp(DEFAULTS[universe].train_start)
                    months = (default_test.year - default_train.year) * 12 + (
                        default_test.month - default_train.month
                    )
                    first_test = train + pd.DateOffset(months=months)
            try:
                validate_fold_window(effective_start, requested_end, train, first_test)
            except ValueError as exc:
                print(f"CONTRACT ERROR: {exc}", file=sys.stderr)
                return 2
        if (valid_from and requested_start < pd.Timestamp(valid_from)) or (
            valid_to and requested_end > pd.Timestamp(valid_to)
        ):
            print(
                f"CONTRACT ERROR: {dropin.name} has verified strategy-data coverage "
                f"{valid_from or '-inf'}..{valid_to or '+inf'}, requested "
                f"{requested_start.date()}..{requested_end.date()}",
                file=sys.stderr,
            )
            return 2
    if args.validate_only:
        print("\ncontract OK")
        return 0
    if args.purpose == "research":
        for universe in universes:
            defaults = DEFAULTS[universe]
            DEFAULT_PROTOCOL.validate_window(
                args.start or defaults.train_start, args.end or defaults.end,
                purpose="research",
            )
    for universe in universes:
        defaults = DEFAULTS[universe]
        print(f"  {universe:<9} data from {defaults.train_start}, "
              f"walk-forward estimate from {defaults.first_test_start}")

    costs = Costs(
        cost_model=args.cost_model,
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        capital=args.capital,
        max_participation_pct=args.max_participation_pct,
        impact_coefficient_bps=args.impact_coefficient_bps,
        impact_cap_bps=args.impact_cap_bps,
        adv_window=args.adv_window,
    )
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    started = time.time()
    rows = [run_universe(dropin, universe, args, costs) for universe in universes]
    print_table(dropin, rows)
    print(f"\ntotal {time.time() - started:.0f}s")

    produced = any(
        row.get("full") or row.get("blind") or row.get("diagnostic") for row in rows
    )
    failed = any(row.get("errors") for row in rows)
    if not produced:
        print("\nno run completed", file=sys.stderr)
        return 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
