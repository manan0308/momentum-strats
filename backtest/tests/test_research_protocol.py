from __future__ import annotations

import pandas as pd
import pytest

from backtest.research_protocol import DEFAULT_PROTOCOL


def test_research_window_is_capped_at_locked_panel_end() -> None:
    label = DEFAULT_PROTOCOL.validate_window("2017-01-02", "2026-07-24")
    assert label == "fold-causal, research-selected walk-forward estimate"
    with pytest.raises(ValueError, match="prospective holdout"):
        DEFAULT_PROTOCOL.validate_window("2017-01-02", "2026-07-27")


def test_holdout_must_be_later_and_long_enough() -> None:
    short = pd.bdate_range("2026-07-27", periods=10)
    with pytest.raises(ValueError, match="requires exactly 252"):
        DEFAULT_PROTOCOL.validate_window(
            short[0], short[-1], purpose="prospective_holdout", sessions=short
        )

    full = pd.bdate_range("2026-07-27", periods=252)
    label = DEFAULT_PROTOCOL.validate_window(
        full[0], full[-1], purpose="prospective_holdout", sessions=full
    )
    assert label == "prospective untouched holdout"


def test_holdout_window_cannot_start_late_or_include_extra_sessions() -> None:
    late = pd.bdate_range("2026-07-28", periods=252)
    with pytest.raises(ValueError, match="must start exactly"):
        DEFAULT_PROTOCOL.validate_window(
            late[0], late[-1], purpose="prospective_holdout", sessions=late
        )

    extra = pd.bdate_range("2026-07-27", periods=253)
    with pytest.raises(ValueError, match="requires exactly 252"):
        DEFAULT_PROTOCOL.validate_window(
            extra[0], extra[-1], purpose="prospective_holdout", sessions=extra
        )


def test_holdout_session_index_must_be_exact_and_chronological() -> None:
    full = pd.bdate_range("2026-07-27", periods=252)
    with pytest.raises(ValueError, match="duplicates"):
        DEFAULT_PROTOCOL.validate_window(
            full[0], full[-1], purpose="prospective_holdout",
            sessions=full.insert(1, full[0]),
        )
    with pytest.raises(ValueError, match="chronological"):
        DEFAULT_PROTOCOL.validate_window(
            full[0], full[-1], purpose="prospective_holdout",
            sessions=full[::-1],
        )
    with pytest.raises(ValueError, match="exactly match"):
        DEFAULT_PROTOCOL.validate_window(
            full[0], full[-1], purpose="prospective_holdout",
            sessions=full[1:],
        )
