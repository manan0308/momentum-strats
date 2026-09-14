from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "repo_cleanup", REPO / "maintenance/repo_cleanup.py"
)
assert SPEC and SPEC.loader
CLEANUP = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CLEANUP
SPEC.loader.exec_module(CLEANUP)


def test_cleanup_defaults_to_dry_run() -> None:
    args = CLEANUP.parse_args([])
    assert args.apply is False
    assert args.validate is False
    assert args.restore is None


def test_cleanup_policy_protects_evidence_and_canonical_data() -> None:
    policy = json.loads(CLEANUP.POLICY_PATH.read_text())
    protected = set(policy["protected_path_prefixes"])
    assert "data/db/generations" in protected
    assert "backtest/outputs" in protected
    assert "results/record" in protected
    assert "results/prior_research" in protected
    assert "work/modal_downloads" in protected
    assert CLEANUP._validate_preserved(policy) == []


def test_discovery_never_selects_a_protected_path() -> None:
    policy = CLEANUP._load_policy()
    protected = policy["protected_path_prefixes"]
    for target in CLEANUP.discover(policy):
        relative = CLEANUP._relative(target.path)
        assert not CLEANUP._has_protected_prefix(relative, protected)


def test_quarantine_is_outside_repository() -> None:
    assert CLEANUP.DEFAULT_QUARANTINE.parent == CLEANUP.REPO.parent
    assert not CLEANUP._inside_repo(CLEANUP.DEFAULT_QUARANTINE)
