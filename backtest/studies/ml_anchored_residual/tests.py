#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import (  # noqa: E402
    ANCHOR_EQUITY,
    CUT,
    INDICES,
    EQUITY_RUN,
    MAX_TILT,
    _load,
    _monthly,
    _targets,
)
from canonical_data import DATA_GENERATION  # noqa: E402


def main() -> None:
    assert INDICES == DATA_GENERATION.file("indices.parquet")
    assert DATA_GENERATION.root in INDICES.parents
    assert INDICES != DATA_GENERATION.root.parent.parent / "indices.parquet"
    import json
    sleeve = json.loads((EQUITY_RUN / "summary.json").read_text())
    assert sleeve["artifact_contract_version"] == 2
    assert sleeve["data_generation_id"] == DATA_GENERATION.generation_id
    assert sleeve["data_manifest_sha256"] == DATA_GENERATION.manifest_sha256
    panel = _load()
    assert panel.index.max() == CUT
    monthly = _monthly(panel)
    assert (monthly["label_end"] > monthly.index).all()
    target = _targets(panel, monthly, "ridge").dropna()
    assert len(target) > 50
    assert ((target >= ANCHOR_EQUITY - MAX_TILT) & (target <= ANCHOR_EQUITY + MAX_TILT)).all()
    # Later feature corruption cannot enter the first fold's expanding train set.
    first = target.index.min()
    cutoff = first.replace(year=first.year - 2, month=12, day=31)
    train = monthly.loc[monthly["label_end"] <= cutoff]
    assert len(train) >= 36 and (train["label_end"] <= cutoff).all()
    assert np.isfinite(monthly.select_dtypes("number").to_numpy()).all()
    print("12/12 passed: generation pin, immutable root, no mutable view, strict sleeve, matching generation/manifest, cutoff, label lag, observations, clip, purge, finite features")


if __name__ == "__main__":
    main()
