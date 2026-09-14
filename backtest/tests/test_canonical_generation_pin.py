from __future__ import annotations

import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[2]
BACKTEST = REPO / "backtest"
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import modal_backtests  # noqa: E402
from canonical_data import (  # noqa: E402
    DATA_GENERATION,
    enforce_expected_data_generation,
)


def test_expected_generation_and_manifest_are_both_enforced() -> None:
    enforce_expected_data_generation(
        DATA_GENERATION,
        {
            "MOMENTUM_EXPECTED_DATA_GENERATION": DATA_GENERATION.generation_id,
            "MOMENTUM_EXPECTED_DATA_MANIFEST_SHA256": str(
                DATA_GENERATION.manifest_sha256
            ),
        },
    )
    with pytest.raises(RuntimeError, match="generation mismatch"):
        enforce_expected_data_generation(
            DATA_GENERATION, {"MOMENTUM_EXPECTED_DATA_GENERATION": "different"}
        )
    with pytest.raises(RuntimeError, match="manifest mismatch"):
        enforce_expected_data_generation(
            DATA_GENERATION,
            {"MOMENTUM_EXPECTED_DATA_MANIFEST_SHA256": "0" * 64},
        )


def test_modal_frozen_pointer_and_manifest_match_local_canonical_generation() -> None:
    modal_backtests._verify_frozen_pointer(REPO)
    environment = modal_backtests._frozen_runtime_env()
    assert environment["MOMENTUM_EXPECTED_DATA_GENERATION"] == DATA_GENERATION.generation_id
    assert (
        environment["MOMENTUM_EXPECTED_DATA_MANIFEST_SHA256"]
        == DATA_GENERATION.manifest_sha256
    )


def test_modal_universe_contract_matches_local_engine() -> None:
    assert modal_backtests.MODAL_UNIVERSE_VALID_FROM == {
        "top500": "1995-05-31",
        "top750": "2004-07-30",
        "top1000": "2007-01-31",
    }
    modal_backtests._validate_modal_universe("top1000", "2007-01-31")
    with pytest.raises(
        ValueError,
        match=r"top1000 is accurate only from 2007-01-31.*Use top750.*2004-07-30",
    ):
        modal_backtests._validate_modal_universe("top1000", "2005-01-01")
    with pytest.raises(ValueError, match="unknown universe 'top1500'"):
        modal_backtests._validate_modal_universe("top1500", "2020-01-01")


@pytest.mark.parametrize(
    ("train_start", "first_test_start"),
    [("2005-01-01", "2010-01-01"), ("2007-01-31", "2005-01-01")],
)
def test_modal_wrapper_rejects_fold_dates_before_requested_start(
    train_start: str, first_test_start: str,
) -> None:
    with pytest.raises(ValueError, match="precedes requested start"):
        modal_backtests._validate_modal_universe(
            "top1000", "2010-01-01", train_start, first_test_start
        )


def test_modal_wrapper_accepts_fold_dates_at_universe_boundary() -> None:
    modal_backtests._validate_modal_universe(
        "top1000", "", "2007-01-31", "2009-01-31"
    )


def test_modal_wrapper_rejects_schedule_before_requested_start() -> None:
    with pytest.raises(ValueError, match="precedes requested start"):
        modal_backtests._validate_modal_universe(
            "top1000", "2020-01-01", "2007-01-31", "2012-01-02", "2026-07-24"
        )


def test_modal_wrapper_rejects_inverted_or_post_end_fold_dates() -> None:
    with pytest.raises(ValueError, match="must precede"):
        modal_backtests._validate_modal_universe(
            "top1000", "2020-01-01", "2020-01-01", "2019-01-01", "2026-07-24"
        )
    with pytest.raises(ValueError, match="falls after end"):
        modal_backtests._validate_modal_universe(
            "top1000", "2020-01-01", "2020-01-01", "2027-01-01", "2026-07-24"
        )


def test_modal_snapshot_verifier_makes_remote_repo_importable(monkeypatch) -> None:
    from backtest.batch.g14_common_window import code_snapshot

    expected = code_snapshot(REPO)["sha256"]
    monkeypatch.setattr(modal_backtests, "REMOTE_REPO", REPO)
    monkeypatch.setattr(
        sys,
        "path",
        [entry for entry in sys.path if Path(entry or ".").resolve() != REPO],
    )
    modal_backtests._verify_code_snapshot(expected)
    assert str(REPO) == sys.path[0]
