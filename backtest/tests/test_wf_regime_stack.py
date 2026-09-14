from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

BACKTEST = Path(__file__).resolve().parents[1]
STUDIES = BACKTEST / "studies"
for path in (BACKTEST, STUDIES):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import wf_regime_stack  # noqa: E402
from wf_family import ScheduledParams  # noqa: E402
from wf_ram15 import RunSettings  # noqa: E402
from wf_regime_stack import (  # noqa: E402
    GOLD,
    RegimeParams,
    regime_stack_scheduled_weight_fn,
    run_schedule,
)


class View:
    def __init__(self, date: str) -> None:
        self.as_of = pd.Timestamp(date)


class CountingRankCache:
    def __init__(self) -> None:
        self.calls = 0

    def ranked(self, _view: View) -> pd.Series:
        self.calls += 1
        # A second call would deliberately return a different book. The fold
        # switch must not manufacture that refresh inside the same month.
        names = ["A", "B", "C"] if self.calls == 1 else ["X", "Y", "Z"]
        return pd.Series([3.0, 2.0, 1.0], index=names)


class ParameterAwareRegime:
    def __init__(self, first: RegimeParams) -> None:
        self.first = first
        self.index = pd.DatetimeIndex(["2024-01-08", "2024-01-16"])

    def states(self, params: RegimeParams) -> pd.DataFrame:
        risk_off = params != self.first
        return pd.DataFrame(
            {"risk_off": risk_off, "panic": risk_off}, index=self.index
        )


def test_regime_schedule_keeps_equity_sleeve_state_across_fold_boundary() -> None:
    first = RegimeParams(breadth_off=0.25, gold_w=0.4, mr_dd=20, mr_frac=0.0)
    second = RegimeParams(breadth_off=0.35, gold_w=0.6, mr_dd=30, mr_frac=0.5)
    schedule = [
        ScheduledParams(first, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-15")),
        ScheduledParams(second, pd.Timestamp("2024-01-16"), pd.Timestamp("2024-01-31")),
    ]
    cache = CountingRankCache()
    callback = regime_stack_scheduled_weight_fn(
        schedule,
        cache,  # type: ignore[arg-type] -- minimal cache protocol used by the callback
        ParameterAwareRegime(first),  # type: ignore[arg-type] -- minimal regime protocol
        {GOLD: pd.Timestamp("2020-01-01")},
    )

    before = callback(View("2024-01-08"))
    after = callback(View("2024-01-16"))

    assert set(before.index) == {"A", "B", "C"}
    assert set(after.index) == {"A", "B", "C", GOLD}
    assert not {"X", "Y", "Z"}.intersection(after.index)
    assert cache.calls == 1
    assert after.loc[["A", "B", "C"]].sum() == 0.5
    assert after.loc[GOLD] == 0.3


def test_regime_schedule_uses_one_engine_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    params = RegimeParams(breadth_off=0.25, gold_w=0.4, mr_dd=20, mr_frac=0.0)
    schedule = [
        ScheduledParams(params, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-15")),
        ScheduledParams(params, pd.Timestamp("2024-01-16"), pd.Timestamp("2024-01-31")),
    ]
    calls: list[tuple[pd.Timestamp, pd.Timestamp]] = []

    class Store:
        @staticmethod
        def calendar() -> pd.DatetimeIndex:
            return pd.DatetimeIndex(["2023-12-29", "2024-01-01", "2024-01-31"])

    class Result:
        nav = pd.Series(
            [1_000_000.0, 999_000.0, 1_010_000.0],
            index=pd.DatetimeIndex(["2023-12-29", "2024-01-01", "2024-01-31"]),
        )

    def fake_engine(_store, _cfg, start, end, **_kwargs):
        calls.append((start, end))
        return Result()

    monkeypatch.setattr(wf_regime_stack, "run_portfolio_backtest", fake_engine)
    nav = run_schedule(
        Store(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        schedule,
        RunSettings("weekly", "flat", 0.0, 0.0, 1_000_000.0),
        CountingRankCache(),  # type: ignore[arg-type]
        ParameterAwareRegime(params),  # type: ignore[arg-type]
        {},
    )

    assert calls == [(pd.Timestamp("2023-12-29"), pd.Timestamp("2024-01-31"))]
    assert nav.index.equals(Result.nav.loc["2024-01-01":].index)
