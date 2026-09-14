"""Research-window labels and the prospective holdout lock.

The repository's 2017-2026 walk-forward window has been inspected repeatedly
while strategies were compared and upgraded.  Fold-level parameter selection is
causal, but the window is no longer an untouched research-program holdout.  This
module makes that distinction machine-readable and prevents ordinary research
runs from drifting into the next, genuinely unseen window after the canonical
1994-2026 panel is refreshed.

The lock is deliberately data-independent: refreshing prices does not move the
research cutoff.  A future holdout release must be an explicit, one-time action
and must contain exactly the first ``minimum_holdout_sessions`` sessions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final, Literal, Sequence

import pandas as pd


WindowPurpose = Literal["research", "prospective_holdout"]
FULL_PERIOD_IN_SAMPLE_LABEL: Final[str] = "full-period in-sample diagnostic"


@dataclass(frozen=True)
class ResearchProtocol:
    """Immutable boundary between explored history and unseen observations."""

    locked_at: str
    research_cutoff: str
    prospective_holdout_start: str
    minimum_holdout_sessions: int
    historical_label: str = "fold-causal, research-selected walk-forward estimate"
    holdout_label: str = "prospective untouched holdout"

    @property
    def cutoff(self) -> pd.Timestamp:
        return pd.Timestamp(self.research_cutoff)

    @property
    def holdout_start(self) -> pd.Timestamp:
        return pd.Timestamp(self.prospective_holdout_start)

    def validate_window(
        self,
        start: pd.Timestamp | str,
        end: pd.Timestamp | str,
        *,
        purpose: WindowPurpose = "research",
        sessions: pd.DatetimeIndex | None = None,
    ) -> str:
        """Validate a run window and return its honest reporting label.

        Research may use all history through the locked cutoff, never later
        observations.  Holdout evaluation may use only later observations and
        is rejected until the exact preregistered-length window is supplied.
        """
        first = pd.Timestamp(start).normalize()
        last = pd.Timestamp(end).normalize()
        if first > last:
            raise ValueError("run start must not be after run end")

        if purpose == "research":
            if last > self.cutoff:
                raise ValueError(
                    f"research end {last.date()} crosses locked cutoff "
                    f"{self.cutoff.date()}; later observations are reserved for "
                    "the prospective holdout"
                )
            return self.historical_label

        if purpose != "prospective_holdout":
            raise ValueError(f"unknown research purpose: {purpose!r}")
        if first != self.holdout_start:
            raise ValueError(
                f"holdout must start exactly at reserved boundary "
                f"{self.holdout_start.date()}, got {first.date()}"
            )
        if sessions is None:
            raise ValueError("prospective holdout validation requires its session index")
        raw = pd.DatetimeIndex(sessions).normalize()
        if raw.has_duplicates:
            raise ValueError("prospective holdout sessions must not contain duplicates")
        if not raw.is_monotonic_increasing:
            raise ValueError("prospective holdout sessions must be strictly chronological")
        if len(raw) == 0 or raw[0] != first or raw[-1] != last:
            raise ValueError(
                "prospective holdout start/end must exactly match its session index"
            )
        observed = raw[(raw >= first) & (raw <= last)]
        if len(observed) != self.minimum_holdout_sessions:
            raise ValueError(
                f"prospective holdout has {len(observed)} sessions; "
                f"the preregistered window requires exactly "
                f"{self.minimum_holdout_sessions} sessions"
            )
        return self.holdout_label

    def metadata(self) -> dict[str, object]:
        return asdict(self)


# This first attempted boundary was never preregistered before its first market
# session.  It is retained as an audit tombstone and must never be described as
# untouched.  After the final research specification is selected, create a new
# protocol whose start is the first canonical session strictly after its lock.
DEFAULT_PROTOCOL: Final[ResearchProtocol] = ResearchProtocol(
    locked_at="2026-08-09",
    research_cutoff="2026-07-24",
    prospective_holdout_start="2026-07-27",
    minimum_holdout_sessions=252,
)


def protocol_metadata() -> dict[str, object]:
    """Serializable metadata for every new run's config and summary."""
    return DEFAULT_PROTOCOL.metadata()


def validate_research_cli_args(argv: Sequence[str] | None = None) -> None:
    """Reject an explicit post-cutoff ``--end`` before required CLI parsing.

    Standalone studies often require ``--out`` or a strategy mode.  The
    research boundary is a safety gate, so an attempted post-cutoff run must be
    refused even when another required option is absent.
    """
    import argparse

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--train-start")
    parser.add_argument("--end")
    known, _ = parser.parse_known_args(argv)
    if known.end is not None:
        DEFAULT_PROTOCOL.validate_window(
            known.train_start or "1900-01-01", known.end, purpose="research"
        )


def write_protocol(path: Path) -> Path:
    """Write the lock for documentation tools without adding a JSON dependency."""
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(protocol_metadata(), indent=2) + "\n")
    return path
