from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "data" / "tools" / "build_sector_classifications.py"
SPEC = importlib.util.spec_from_file_location("build_sector_classifications_tested", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def test_official_observations_extend_coverage_without_claiming_causality() -> None:
    entities = pd.read_csv(REPO / "data" / "db" / "all_market_entities.csv")
    extension = builder._official_observed_fallback_intervals(entities)

    assert not extension.empty
    assert set(extension["quality_status"]) == {
        "official_observed_future_backfill",
        "official_observed_stale_forward",
    }
    assert not extension["is_causal"].any()
    assert set(
        extension.groupby("quality_status")["precedence"].first().to_dict().items()
    ) == {
        ("official_observed_future_backfill", builder.OFFICIAL_FUTURE_PRECEDENCE),
        ("official_observed_stale_forward", builder.OFFICIAL_STALE_PRECEDENCE),
    }
    finite = extension["effective_to"].notna()
    assert (
        extension.loc[finite, "effective_to"]
        >= extension.loc[finite, "effective_from"]
    ).all()
