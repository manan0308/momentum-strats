#!/usr/bin/env python3
"""Sector classification for the all-market panel, and the rule for when to trust it.

``wf_hitpicks`` needs a sector for every name it might hold. On the PIT Nifty 500
panel it gets one from ``data/pit/.../reference/sector_map.csv`` with
``strategies/fable15/engine/sectors_final.parquet`` filling the gaps, and the
~255 names neither file knows BYPASS the sector gate rather than being dropped by
it — dropping them would quietly delete the delisted companies again.

The all-market panel is a harder case. Its top-750 universe has ever-members that
neither reference file has ever heard of, because both were built from Nifty-500
and fable15 constituent lists. So the same bypass rule, applied unchanged, would
let most of the universe through a gate that binds on a shrinking classified
minority. That is not a sector gate; it is a sector gate applied to whichever
names happen to be documented, which is a survivorship-flavoured selection in its
own right.

THE RULE
--------
Measure the classified share of the *eligible* universe (not of the symbol list)
in each year of the run. If it ever falls below :data:`MIN_CLASSIFIED_PCT`, the
sector gate is not measurable on that universe and the family runs with the gate
switched off — ``n_sectors_allowed`` pinned to a value at or above the number of
classified sectors, which is exactly the control ``wf_hitpicks`` already used to
ask whether the gate earns its place. The decision, the coverage series and the
grid actually run are all written into ``summary.json`` so a reader can see that
the axis was dropped rather than silently collapsed.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wf_hitpicks import (  # noqa: E402
    FALLBACK_SECTOR_PARQUET,
    PIT_SECTOR_CSV,
    SECTOR_ALIASES,
    UNKNOWN,
)

# Below this share of the eligible universe carrying a sector, the gate is
# reporting on a minority and the axis is dropped. 60% is the mission's bar.
MIN_CLASSIFIED_PCT: Final[float] = 60.0


def _normalise(sector: object) -> str:
    text = str(sector).strip()
    if not text or text.lower() in {"nan", "none", ""}:
        return UNKNOWN
    return SECTOR_ALIASES.get(text, text)


def all_market_sector_map() -> dict[str, str]:
    """symbol -> sector over the union of both reference files.

    ``wf_hitpicks.load_sector_map`` keys the result on the PIT csv alone, so a
    name outside the Nifty 500 is absent and callers fall back to ``UNKNOWN``.
    Here the fallback parquet contributes keys of its own, which is the only
    change: an all-market name that fable15 classified now carries its sector
    instead of bypassing the gate by accident of which file was read first.
    """
    out: dict[str, str] = {}
    if FALLBACK_SECTOR_PARQUET.exists():
        frame = pd.read_parquet(FALLBACK_SECTOR_PARQUET)
        for row in frame.itertuples():
            symbol = str(row.ticker).replace(".NS", "").strip().upper()
            sector = _normalise(row.sector_final)
            if sector != UNKNOWN:
                out[symbol] = sector
    pit = pd.read_csv(PIT_SECTOR_CSV)
    for row in pit.itertuples():
        symbol = str(row.symbol).strip().upper()
        sector = _normalise(row.sector)
        # The PIT file is the authority where it has an opinion; where it says
        # Unknown, whatever the fallback already put in stands.
        if sector != UNKNOWN:
            out[symbol] = sector
        else:
            out.setdefault(symbol, UNKNOWN)
    return out


def classified_share(coverage_rows: list[dict[str, Any]]) -> float:
    """Worst year's classified share of the eligible universe, in percent."""
    shares = [
        100.0 - float(row["unclassified_pct"])
        for row in coverage_rows
        if row.get("unclassified_pct") is not None
    ]
    return min(shares) if shares else 0.0


def gate_decision(
    coverage_rows: list[dict[str, Any]], n_classified_sectors: int
) -> dict[str, Any]:
    """Whether the sector gate is measurable here, and what to do if not."""
    worst = classified_share(coverage_rows)
    keep = worst >= MIN_CLASSIFIED_PCT
    return {
        "min_classified_pct_required": MIN_CLASSIFIED_PCT,
        "worst_year_classified_pct": round(worst, 1),
        "sector_gate_active": keep,
        # With N classified sectors, allowing N of them admits every one.
        "gate_off_n_sectors_allowed": int(n_classified_sectors),
        "note": (
            "sector gate kept: the eligible universe is classified well enough "
            "for the gate to bind on a majority of names"
            if keep else
            "SECTOR GATE DROPPED: in the worst year only "
            f"{worst:.1f}% of the eligible universe carries a sector, below the "
            f"{MIN_CLASSIFIED_PCT:.0f}% bar. Unclassified names bypass the gate, "
            "so a gate at this coverage would restrict a minority of the book "
            "while the rest walked past it — that measures documentation "
            "coverage, not sector momentum. n_sectors_allowed is pinned so every "
            "classified sector is admitted; the min_score axis is unaffected."
        ),
    }


__all__ = [
    "MIN_CLASSIFIED_PCT",
    "all_market_sector_map",
    "classified_share",
    "gate_decision",
]
