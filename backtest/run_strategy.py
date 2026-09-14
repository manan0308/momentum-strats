#!/usr/bin/env python3
"""One front door for native strategies and intentional custom runners."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

BACKTEST = Path(__file__).resolve().parent
REPO = BACKTEST.parent
for path in (str(BACKTEST), str(REPO)):
    if path not in sys.path:
        sys.path.insert(0, path)

from pipeline.registry import (  # noqa: E402
    RegistryError,
    StrategyRecord,
    discover_strategies,
    resolve_strategy,
    validate_strategy,
)


def command_for(record: StrategyRecord, strategy_args: Sequence[str]) -> list[str]:
    """Return the exact command; execution stays in the existing authoritative runner."""
    if record.style == "native":
        return [sys.executable, str(BACKTEST / "pipeline" / "run.py"), str(record.path), *strategy_args]
    return [sys.executable, str(record.path), *strategy_args]


def print_catalog(records: Sequence[StrategyRecord], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps([record.as_dict() for record in records], indent=2))
        return
    print(f"{'strategy folder':<34} {'runtime name':<18} {'type':<8} {'engine':<10} {'mode':<10} description")
    print("-" * 132)
    for record in records:
        runtime_name = record.runtime_name if record.runtime_name != record.name else "-"
        print(
            f"{record.name:<34} {runtime_name:<18} {record.style:<8} {record.engine:<10} "
            f"{record.mode:<10} {record.description}"
        )
    native = sum(record.style == "native" for record in records)
    custom = len(records) - native
    print(f"\n{len(records)} strategies: {native} native unified-engine, {custom} dedicated runners")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_strategy.py",
        description=(
            "Discover, validate, and run every strategy through one front door. "
            "Native META strategies route to pipeline/run.py; composite/stateful "
            "strategies route to their dedicated runner."
        ),
        epilog=(
            "examples:\n"
            "  python3 backtest/run_strategy.py list\n"
            "  python3 backtest/run_strategy.py validate all\n"
            "  python3 backtest/run_strategy.py run classic_12_1_momentum --mode walkforward\n"
            "  python3 backtest/run_strategy.py run gold_diversifier_overlay --dry-run\n\n"
            "Arguments after the strategy name are passed unchanged to the correct runner."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="action", required=True)

    list_parser = sub.add_parser("list", help="list discovered strategies and their runner type")
    list_parser.add_argument("--json", action="store_true", help="emit machine-readable metadata")

    validate_parser = sub.add_parser("validate", help="validate one strategy or the whole catalog")
    validate_parser.add_argument("strategy", nargs="?", default="all", help="name/path or 'all'")

    run_parser = sub.add_parser("run", help="route a strategy to its authoritative runner")
    run_parser.add_argument("strategy", help="strategy registry name, folder name, or file path")
    run_parser.add_argument(
        "strategy_args", nargs=argparse.REMAINDER,
        help="arguments passed unchanged (use the strategy's --help to inspect them)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        records = discover_strategies()
        if args.action == "list":
            print_catalog(records, as_json=args.json)
            return 0

        if args.action == "validate":
            selected = records if args.strategy == "all" else (resolve_strategy(args.strategy, records),)
            failed = False
            for record in selected:
                try:
                    dropin = validate_strategy(record)
                    detail = "dedicated runner"
                    if dropin is not None:
                        shape = dropin.mode if dropin.mode == "event" else f"{dropin.mode}/{dropin.kind}"
                        detail = f"{shape}, {len(dropin.combos())} combo(s)"
                    print(f"OK    {record.name:<34} {record.style:<8} {detail}")
                except RegistryError as exc:
                    failed = True
                    print(f"FAIL  {record.name:<34} {exc}", file=sys.stderr)
            return 1 if failed else 0

        record = resolve_strategy(args.strategy, records)
        validate_strategy(record)
        cmd = command_for(record, args.strategy_args)
        route = "unified pipeline" if record.style == "native" else "dedicated runner"
        print(f"route      {route}", flush=True)
        print(f"strategy   {record.name}", flush=True)
        return subprocess.run(cmd, cwd=str(REPO)).returncode
    except RegistryError as exc:
        print(f"STRATEGY ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
