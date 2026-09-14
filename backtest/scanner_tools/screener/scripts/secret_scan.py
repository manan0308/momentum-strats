"""Scan the project tree for accidentally persisted secrets.

This is intentionally small and conservative. It catches the common failure
mode for this project: a pasted Dhan JWT or bearer token ending up in source,
docs, fixtures, reports, or logs. It skips binary/cache/build artifacts.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path


DEFAULT_EXCLUDES = {
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "dist",
    "node_modules",
    "screener.duckdb",
}

BINARY_SUFFIXES = {
    ".parquet", ".duckdb", ".zip", ".zst", ".gz", ".pdf", ".png", ".jpg",
    ".jpeg", ".xlsx", ".xls", ".doc", ".pyc", ".pkl",
}

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}")),
    ("bearer", re.compile(r"bearer\s+[A-Za-z0-9._-]{32,}", re.IGNORECASE)),
    ("dhan_token_literal", re.compile(r"access-token\s*[:=]\s*['\"][^'\"]{24,}", re.IGNORECASE)),
    ("secret_env_assignment", re.compile(
        r"(?:DHAN_ACCESS_TOKEN|API_KEY|API_SECRET|ACCESS_TOKEN|CLIENT_SECRET|PASSWORD)"
        r"\s*=\s*['\"][^'\"]{16,}['\"]",
        re.IGNORECASE,
    )),
)


def _should_skip(path: Path) -> bool:
    return (
        any(part in DEFAULT_EXCLUDES for part in path.parts)
        or path.suffix.lower() in BINARY_SUFFIXES
    )


def _iter_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file() and not _should_skip(path))


def scan(root: Path) -> list[tuple[str, Path, int]]:
    findings: list[tuple[str, Path, int]] = []
    for path in _iter_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, pattern in PATTERNS:
                if pattern.search(line):
                    findings.append((label, path, line_no))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args()

    findings = scan(args.root)
    if findings:
        for label, path, line_no in findings:
            print(f"{label}: {path}:{line_no}")
        return 1
    print("No persisted secrets matched the scan patterns.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
