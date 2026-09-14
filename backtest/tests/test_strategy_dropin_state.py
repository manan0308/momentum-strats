"""State/data-boundary tests for the kept strategy drop-ins."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

_HERE = Path(__file__).resolve().parent
_BACKTEST = _HERE.parent
_REPO = _BACKTEST.parent
for _path in (str(_BACKTEST), str(_REPO)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from strategies.keep_winners_rotation import strategy as keep_winners  # noqa: E402
from strategies.sector_rrg_bonus import strategy as sector_rrg  # noqa: E402
from data_api import OhlcvStore  # noqa: E402
from engine import PortfolioConfig, run_portfolio_backtest  # noqa: E402
from pipeline.contract import load_dropin  # noqa: E402
from pipeline.provenance import content_fingerprint  # noqa: E402


class _View:
    def __init__(
        self,
        date: str,
        panel_cache: dict | None = None,
        current_weights: pd.Series | None = None,
    ) -> None:
        self.as_of = pd.Timestamp(date)
        self.eligible = ("A", "B")
        self._panel_cache = {} if panel_cache is None else panel_cache
        self.current_weights = (
            pd.Series(dtype=float) if current_weights is None else current_weights
        )


class _RankCache:
    def ranked(self, view: _View) -> pd.Series:
        if view.as_of.month == 1:
            return pd.Series([2.0, 1.0], index=["A", "B"])
        return pd.Series([2.0, 1.0], index=["B", "A"])


def test_keep_winners_state_is_owned_by_one_explicit_run(monkeypatch) -> None:
    """Continuous dates retain A; a new run at the same later date starts with B."""
    monkeypatch.setattr(keep_winners, "_CACHE", _RankCache())
    params = {"keep_rank": 2, "max_keep": 1, "book": 1}

    jan = keep_winners.build(_View("2020-01-31"), params)
    feb_continuous = keep_winners.build(
        _View("2020-02-28", current_weights=jan), params
    )
    feb_new_run = keep_winners.build(_View("2020-02-28"), params)

    assert list(jan.index) == ["A"]
    assert list(feb_continuous.index) == ["A"]  # incumbent stays inside keep_rank
    assert list(feb_new_run.index) == ["B"]     # train/test boundary starts flat


def test_keep_winners_parameter_switch_uses_live_book_not_stale_combo_state(monkeypatch) -> None:
    """A -> B -> A parameter switches must not resurrect A's old incumbent book."""
    monkeypatch.setattr(keep_winners, "_CACHE", _RankCache())
    keep = {"keep_rank": 2, "max_keep": 1, "book": 1}
    replace = {"keep_rank": 2, "max_keep": 0, "book": 1}

    jan_a = keep_winners.build(_View("2020-01-31"), keep)
    feb_b = keep_winners.build(
        _View("2020-02-28", current_weights=jan_a), replace
    )
    mar_a = keep_winners.build(
        _View("2020-03-31", current_weights=feb_b), keep
    )

    assert list(jan_a.index) == ["A"]
    assert list(feb_b.index) == ["B"]
    assert list(mar_a.index) == ["B"]


def test_keep_winners_fails_clearly_without_explicit_current_weights(monkeypatch) -> None:
    monkeypatch.setattr(keep_winners, "_CACHE", _RankCache())

    class _LegacyView:
        as_of = pd.Timestamp("2020-01-31")
        eligible = ("A", "B")

    with pytest.raises(RuntimeError, match="MarketView.current_weights"):
        keep_winners.build(
            _LegacyView(), {"keep_rank": 2, "max_keep": 1, "book": 1}
        )


def test_keep_winners_receives_the_live_engine_book(monkeypatch) -> None:
    """The engine/strategy boundary carries the filled book into month two."""
    monkeypatch.setattr(keep_winners, "_CACHE", _RankCache())
    dates = pd.DatetimeIndex(pd.bdate_range("2020-01-01", "2020-03-10"), name="date")
    frame = pd.DataFrame(
        {
            "open": 100.0,
            "high": 100.0,
            "low": 100.0,
            "close": 100.0,
            "volume": 1_000_000.0,
        },
        index=dates,
    )
    store = OhlcvStore({"A": frame, "B": frame})
    params = {"keep_rank": 2, "max_keep": 1, "book": 1}
    books_seen: list[pd.Series] = []

    def weight_fn(view) -> pd.Series:
        books_seen.append(view.current_weights)
        return keep_winners.build(view, params)

    run_portfolio_backtest(
        store,
        PortfolioConfig(
            strategy="keep_winners_state_test",
            rebalance="monthly",
            top_n=1,
            cost_model="flat",
            cost_bps=0.0,
            slippage_bps=0.0,
        ),
        weight_fn=weight_fn,
    )

    assert len(books_seen) >= 2
    assert books_seen[0].empty
    assert list(books_seen[1][books_seen[1] > 0.0].index) == ["A"]


def test_sector_rrg_rejects_the_committed_static_snapshot(monkeypatch) -> None:
    static = pd.DataFrame(
        {"ticker": ["A.NS"], "sector_final": ["Industrials"]}
    )
    monkeypatch.setattr(sector_rrg, "_SECTOR_HISTORY", None)
    monkeypatch.setattr(sector_rrg.pd, "read_parquet", lambda _path: static)
    with pytest.raises(sector_rrg.StaticSectorDataError, match="static, non-PIT"):
        sector_rrg._sector_map(pd.Timestamp("2020-01-31"))


def test_sector_rrg_selects_the_classification_active_on_the_date(monkeypatch) -> None:
    dated = pd.DataFrame(
        {
            "ticker": ["A.NS", "A.NS"],
            "sector_final": ["Old", "New"],
            "effective_from": ["2010-01-01", "2020-01-01"],
            "effective_to": ["2019-12-31", None],
        }
    )
    monkeypatch.setattr(sector_rrg, "_SECTOR_HISTORY", None)
    monkeypatch.setattr(sector_rrg.pd, "read_parquet", lambda _path: dated)

    assert sector_rrg._sector_map(pd.Timestamp("2019-06-30")) == {"A": "Old"}
    assert sector_rrg._sector_map(pd.Timestamp("2020-06-30")) == {"A": "New"}


def test_sector_rrg_provenance_hashes_exact_generation_bound_runtime_inputs() -> None:
    dropin = load_dropin(_REPO / "strategies" / "sector_rrg_bonus" / "strategy.py")

    assert dropin.data_inputs == (
        sector_rrg.SECTOR_CLASSIFICATION_PARQUET.resolve(),
        sector_rrg.SECTOR_CLASSIFICATION_MANIFEST.resolve(),
    )
    assert all(path.parent == dropin.data_inputs[0].parent for path in dropin.data_inputs)
    assert dropin.data_inputs[0].parent.name.startswith("2026")
    fingerprint = content_fingerprint(
        {f"data_{index}": path for index, path in enumerate(dropin.data_inputs)}
    )
    assert all(
        item["kind"] == "file" and item["sha256"]
        for item in fingerprint["inputs"].values()
    )


def test_sector_rrg_metadata_remains_explicitly_research_only() -> None:
    metadata = sector_rrg.result_metadata()

    assert metadata["quote_eligible"] is False
    assert metadata["strategy_research_only"] is True
    assert "decision-date-current-membership" in metadata["sector_index_membership_posture"]
    assert "not quote-eligible" in metadata["strategy_accuracy_claim"]
