"""Immutable preregistration and one-time prospective-holdout release.

The registry intentionally contains no default champion.  Research must finish
first; only then may a caller create exactly one preregistration.  The future
holdout pipeline compares its live identity with that record and publishes the
run plus its release receipt as one atomic directory replacement.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Iterator, Mapping

import pandas as pd

from pipeline.provenance import sha256_file
from pipeline.publication import atomic_run_directory
from research_protocol import DEFAULT_PROTOCOL, ResearchProtocol


REGISTRATION_SCHEMA: Final[str] = "prospective-holdout-preregistration-v3"
RECEIPT_SCHEMA: Final[str] = "prospective-holdout-release-v2"
DEFAULT_REGISTRY_DIR: Final[Path] = Path(__file__).resolve().parent / "prospective_holdout"
_IDENTITY_FIELDS: Final[tuple[str, ...]] = (
    "champion",
    "champion_sha256",
    "config_sha256",
    "universe",
    "code_sha256",
    "data_sha256",
    "protocol_sha256",
    "holdout_start",
    "minimum_holdout_sessions",
)


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("utf-8")


def canonical_sha256(value: object) -> str:
    """Hash a JSON-safe value with stable ordering and no display whitespace."""
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _require_hash(label: str, value: str) -> None:
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")


@dataclass(frozen=True)
class HoldoutIdentity:
    """The only mutable research choices that a holdout may execute."""

    champion: str
    champion_sha256: str
    config_sha256: str
    universe: str
    code_sha256: str
    data_sha256: str
    protocol_sha256: str
    holdout_start: str
    minimum_holdout_sessions: int

    def __post_init__(self) -> None:
        if not self.champion.strip():
            raise ValueError("champion must not be empty")
        if not self.universe.strip():
            raise ValueError("universe must not be empty")
        for label in (
            "champion_sha256", "config_sha256", "code_sha256", "data_sha256",
            "protocol_sha256",
        ):
            _require_hash(label, str(getattr(self, label)))
        if pd.Timestamp(self.holdout_start).normalize() != pd.Timestamp(self.holdout_start):
            raise ValueError("holdout_start must be a date without a time component")
        if self.minimum_holdout_sessions < 1:
            raise ValueError("minimum_holdout_sessions must be positive")

    def metadata(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def aggregate_sha256(self) -> str:
        return canonical_sha256(self.metadata())


def build_holdout_identity(
    *,
    champion: str,
    champion_sha256: str,
    universe: str,
    code_sha256: str,
    data_sha256: str,
    params: Mapping[str, Any],
    run_config: Mapping[str, Any],
    strategy_mode: str,
    strategy_kind: str,
    protocol: ResearchProtocol = DEFAULT_PROTOCOL,
) -> HoldoutIdentity:
    """Build the locked identity without hashing future price observations."""
    fixed_config = build_holdout_specification(
        champion=champion,
        champion_sha256=champion_sha256,
        universe=universe,
        params=params,
        run_config=run_config,
        strategy_mode=strategy_mode,
        strategy_kind=strategy_kind,
        protocol=protocol,
    )
    return HoldoutIdentity(
        champion=champion,
        champion_sha256=champion_sha256,
        config_sha256=canonical_sha256(fixed_config),
        universe=universe,
        code_sha256=code_sha256,
        data_sha256=data_sha256,
        protocol_sha256=canonical_sha256(protocol.metadata()),
        holdout_start=protocol.prospective_holdout_start,
        minimum_holdout_sessions=protocol.minimum_holdout_sessions,
    )


def build_holdout_specification(
    *,
    champion: str,
    champion_sha256: str,
    universe: str,
    params: Mapping[str, Any],
    run_config: Mapping[str, Any],
    strategy_mode: str,
    strategy_kind: str,
    protocol: ResearchProtocol = DEFAULT_PROTOCOL,
) -> dict[str, Any]:
    """Return the exact human-auditable configuration whose digest is locked."""
    return {
        "champion": champion,
        "champion_sha256": champion_sha256,
        "strategy_mode": strategy_mode,
        "strategy_kind": strategy_kind,
        "params": dict(params),
        "run_config": dict(run_config),
        "universe": universe,
        "holdout_start": protocol.prospective_holdout_start,
        "minimum_holdout_sessions": protocol.minimum_holdout_sessions,
        "execution": "single-fixed-config-full-run",
    }


class HoldoutRegistry:
    """A fail-closed registry holding one registration and one release."""

    def __init__(self, root: Path | str = DEFAULT_REGISTRY_DIR) -> None:
        self.root = Path(root).expanduser().resolve()
        self.registration_path = self.root / "preregistration.json"
        self.release_dir = self.root / "release"
        self.receipt_path = self.release_dir / "release_receipt.json"
        self.run_dir = self.release_dir / "run"
        self._lock_path = self.root / ".registry.lock"

    @contextmanager
    def _lock(self) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        handle = self._lock_path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()

    def preregister(
        self,
        identity: HoldoutIdentity,
        *,
        specification: Mapping[str, Any],
        registered_at: str | None = None,
        protocol: ResearchProtocol = DEFAULT_PROTOCOL,
    ) -> Path:
        """Atomically create the sole immutable preregistration.

        Even an identical second request is rejected: accepting rewrites would
        make the supposedly immutable record operationally ambiguous.
        """
        if self.registration_path.exists():
            raise RuntimeError("prospective holdout is already preregistered")
        if self.release_dir.exists():
            raise RuntimeError("prospective holdout was already released")
        timestamp = registered_at or datetime.now(timezone.utc).isoformat()
        try:
            registered = pd.Timestamp(timestamp)
        except (TypeError, ValueError) as exc:
            raise ValueError("registered_at must be an ISO-8601 timestamp") from exc
        if registered.tzinfo is not None:
            registered = registered.tz_convert("UTC").tz_localize(None)
        self._assert_protocol(identity, protocol)
        fixed_specification = dict(specification)
        if canonical_sha256(fixed_specification) != identity.config_sha256:
            raise RuntimeError(
                "prospective holdout specification does not match config_sha256"
            )
        if fixed_specification.get("champion") != identity.champion:
            raise RuntimeError("prospective holdout specification champion mismatch")
        if fixed_specification.get("universe") != identity.universe:
            raise RuntimeError("prospective holdout specification universe mismatch")
        if registered.normalize() >= protocol.holdout_start:
            raise RuntimeError(
                "prospective holdout preregistration is too late: it must be "
                f"locked before {protocol.holdout_start.date()}"
            )
        payload = {
            "schema": REGISTRATION_SCHEMA,
            "registered_at": timestamp,
            "identity": identity.metadata(),
            "identity_sha256": identity.aggregate_sha256,
            "specification": fixed_specification,
            "protocol": protocol.metadata(),
        }
        with self._lock():
            if self.registration_path.exists():
                raise RuntimeError("prospective holdout is already preregistered")
            if self.release_dir.exists():
                raise RuntimeError("prospective holdout was already released")
            fd, temporary = tempfile.mkstemp(
                prefix=".preregistration-", suffix=".json", dir=self.root,
            )
            temp_path = Path(temporary)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"))
                    handle.write(b"\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                # A hard link is an atomic create-if-absent operation.  Unlike
                # os.replace it can never overwrite an existing registration.
                os.link(temp_path, self.registration_path)
                directory_fd = os.open(self.root, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                temp_path.unlink(missing_ok=True)
        return self.registration_path

    def read_registration(self) -> dict[str, Any]:
        if not self.registration_path.is_file():
            raise RuntimeError(
                "no prospective holdout preregistration exists; choose and lock "
                "one final champion before requesting release"
            )
        try:
            payload = json.loads(self.registration_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError("prospective holdout preregistration is unreadable") from exc
        if not isinstance(payload, dict) or payload.get("schema") != REGISTRATION_SCHEMA:
            raise RuntimeError("prospective holdout preregistration has an invalid schema")
        identity = payload.get("identity")
        if not isinstance(identity, dict) or set(identity) != set(_IDENTITY_FIELDS):
            raise RuntimeError("prospective holdout preregistration identity is malformed")
        try:
            parsed = HoldoutIdentity(**identity)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("prospective holdout preregistration identity is malformed") from exc
        if payload.get("identity_sha256") != parsed.aggregate_sha256:
            raise RuntimeError("prospective holdout preregistration digest does not match its identity")
        specification = payload.get("specification")
        if not isinstance(specification, dict):
            raise RuntimeError("prospective holdout preregistration specification is malformed")
        if canonical_sha256(specification) != parsed.config_sha256:
            raise RuntimeError("prospective holdout preregistration specification digest mismatch")
        protocol = payload.get("protocol")
        if not isinstance(protocol, dict) or canonical_sha256(protocol) != parsed.protocol_sha256:
            raise RuntimeError("prospective holdout preregistration protocol digest mismatch")
        return payload

    def assert_matches(self, identity: HoldoutIdentity) -> dict[str, Any]:
        payload = self.read_registration()
        expected = payload["identity"]
        mismatches = [
            key for key in _IDENTITY_FIELDS
            if str(expected.get(key)) != str(identity.metadata()[key])
        ]
        if mismatches:
            raise RuntimeError(
                "prospective holdout identity mismatch: " + ", ".join(mismatches)
            )
        return payload

    @staticmethod
    def _assert_protocol(
        identity: HoldoutIdentity,
        protocol: ResearchProtocol,
    ) -> None:
        mismatches: list[str] = []
        if identity.protocol_sha256 != canonical_sha256(protocol.metadata()):
            mismatches.append("protocol_sha256")
        if identity.holdout_start != protocol.prospective_holdout_start:
            mismatches.append("holdout_start")
        if identity.minimum_holdout_sessions != protocol.minimum_holdout_sessions:
            mismatches.append("minimum_holdout_sessions")
        if mismatches:
            raise RuntimeError(
                "prospective holdout protocol mismatch: " + ", ".join(mismatches)
            )

    def status(
        self,
        available_sessions: pd.DatetimeIndex,
        *,
        protocol: ResearchProtocol = DEFAULT_PROTOCOL,
        as_of: pd.Timestamp | str | None = None,
    ) -> dict[str, Any]:
        """Return an honest, non-evaluative readiness status.

        This reports dates and counts only.  It never loads prices, computes NAV,
        or creates a registration/release artifact, so routine monitoring cannot
        accidentally peek at holdout performance.
        """
        observed = pd.DatetimeIndex(available_sessions).normalize().unique().sort_values()
        observed = observed[observed >= protocol.holdout_start]
        required = int(protocol.minimum_holdout_sessions)
        registration_exists = self.registration_path.is_file()
        release_exists = self.release_dir.is_dir()
        if registration_exists:
            registered = self.read_registration()
            self._assert_protocol(HoldoutIdentity(**registered["identity"]), protocol)
        now = pd.Timestamp(as_of or datetime.now(timezone.utc))
        if now.tzinfo is not None:
            now = now.tz_convert("UTC").tz_localize(None)

        if release_exists:
            phase = "released"
        elif registration_exists and len(observed) == 0:
            phase = "awaiting_next_session"
        elif not registration_exists and (
            len(observed) > 0 or now.normalize() >= protocol.holdout_start
        ):
            phase = "expired_unregistered"
        elif not registration_exists:
            phase = "awaiting_preregistration"
        elif len(observed) < required:
            phase = "collecting_unseen_sessions"
        else:
            phase = "ready_for_one_time_release"

        release_window = observed[:required]
        return {
            "phase": phase,
            "can_release": bool(
                registration_exists and not release_exists and len(observed) >= required
            ),
            "registration_exists": registration_exists,
            "release_exists": release_exists,
            "holdout_start": str(protocol.holdout_start.date()),
            "available_through": (
                str(observed[-1].date()) if len(observed) else None
            ),
            "sessions_observed": int(min(len(observed), required)),
            "sessions_required": required,
            "sessions_remaining": max(0, required - len(observed)),
            "candidate_release_end": (
                str(release_window[-1].date()) if len(release_window) == required else None
            ),
            "performance_evaluated": False,
        }

    @contextmanager
    def release(
        self,
        identity: HoldoutIdentity,
        sessions: pd.DatetimeIndex,
        *,
        protocol: ResearchProtocol = DEFAULT_PROTOCOL,
    ) -> Iterator[Path]:
        """Yield a private run directory, then publish run and receipt together."""
        observed = pd.DatetimeIndex(sessions).normalize().unique().sort_values()
        if len(observed) == 0:
            raise ValueError("prospective holdout has no sessions")
        # This happens before any release directory or staging directory exists.
        protocol.validate_window(
            observed[0], observed[-1], purpose="prospective_holdout", sessions=observed,
        )
        self._assert_protocol(identity, protocol)
        registration = self.assert_matches(identity)

        with self._lock():
            # Re-read under the lock so an edited/corrupt record cannot race the
            # earlier validation.  The immutable create API never edits it.
            registration = self.assert_matches(identity)
            if self.release_dir.exists():
                raise RuntimeError("prospective holdout was already released")
            with atomic_run_directory(self.release_dir) as stage:
                staged_run = stage / "run"
                yield staged_run
                manifest = staged_run / "artifact_manifest.json"
                config = staged_run / "config.json"
                summary = staged_run / "summary.json"
                missing = [p.name for p in (manifest, config, summary) if not p.is_file()]
                if missing:
                    raise RuntimeError(
                        "holdout run is incomplete; missing " + ", ".join(missing)
                    )
                (stage / ".run.publish.lock").unlink(missing_ok=True)
                receipt = {
                    "schema": RECEIPT_SCHEMA,
                    "released_at": datetime.now(timezone.utc).isoformat(),
                    "registration_sha256": sha256_file(self.registration_path),
                    "identity": identity.metadata(),
                    "identity_sha256": identity.aggregate_sha256,
                    "window": {
                        "start": str(observed[0].date()),
                        "end": str(observed[-1].date()),
                        "sessions": int(len(observed)),
                    },
                    "artifacts": {
                        "artifact_manifest_sha256": sha256_file(manifest),
                        "config_sha256": sha256_file(config),
                        "summary_sha256": sha256_file(summary),
                    },
                    "preregistered_at": registration["registered_at"],
                }
                (stage / "release_receipt.json").write_text(
                    json.dumps(receipt, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )

    def audit_metadata(self, identity: HoldoutIdentity) -> dict[str, Any]:
        registration = self.assert_matches(identity)
        return {
            "registry_schema": registration["schema"],
            "registration_sha256": sha256_file(self.registration_path),
            "registered_at": registration["registered_at"],
            "identity": identity.metadata(),
            "identity_sha256": identity.aggregate_sha256,
        }


__all__ = [
    "DEFAULT_REGISTRY_DIR",
    "HoldoutIdentity",
    "HoldoutRegistry",
    "build_holdout_identity",
    "build_holdout_specification",
    "canonical_sha256",
]
