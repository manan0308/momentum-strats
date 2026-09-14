#!/usr/bin/env python3
"""Immutably lock one exact champion before its first prospective session."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from holdout_registry import (
    DEFAULT_REGISTRY_DIR,
    HoldoutIdentity,
    HoldoutRegistry,
    canonical_sha256,
)
from research_protocol import ResearchProtocol


def _object(path: Path, label: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be one JSON object")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--specification", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--code-sha256", required=True)
    parser.add_argument("--data-sha256", required=True)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_DIR)
    parser.add_argument(
        "--confirm-immutable-lock",
        action="store_true",
        help="required acknowledgement: this can be created once and never edited",
    )
    args = parser.parse_args(argv)
    if not args.confirm_immutable_lock:
        parser.error("--confirm-immutable-lock is required")

    specification = _object(args.specification, "specification")
    protocol = ResearchProtocol(**_object(args.protocol, "protocol"))
    champion = str(specification.get("champion") or "")
    champion_sha256 = str(specification.get("champion_sha256") or "")
    universe = str(specification.get("universe") or "")
    identity = HoldoutIdentity(
        champion=champion,
        champion_sha256=champion_sha256,
        config_sha256=canonical_sha256(specification),
        universe=universe,
        code_sha256=args.code_sha256,
        data_sha256=args.data_sha256,
        protocol_sha256=canonical_sha256(protocol.metadata()),
        holdout_start=protocol.prospective_holdout_start,
        minimum_holdout_sessions=protocol.minimum_holdout_sessions,
    )
    path = HoldoutRegistry(args.registry).preregister(
        identity, specification=specification, protocol=protocol
    )
    print(json.dumps({
        "status": "immutably_preregistered",
        "path": str(path),
        "identity_sha256": identity.aggregate_sha256,
        "config_sha256": identity.config_sha256,
        "protocol_sha256": identity.protocol_sha256,
        "holdout_start": identity.holdout_start,
        "minimum_holdout_sessions": identity.minimum_holdout_sessions,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
