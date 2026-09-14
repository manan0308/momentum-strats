from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd

BACKTEST = Path(__file__).resolve().parents[1]
if str(BACKTEST) not in sys.path:
    sys.path.insert(0, str(BACKTEST))

from data_api import OhlcvStore, PitMembership  # noqa: E402
from studies.ml_mix_timer import breadth  # noqa: E402


def _frame(index: pd.DatetimeIndex, values: list[float]) -> pd.DataFrame:
    close = pd.Series(values, index=index, dtype=float)
    return pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1_000.0,
        },
        index=index,
    )


def test_price_loader_defaults_to_canonical_and_preserves_requested_window(monkeypatch) -> None:
    sentinel = object()
    calls: list[tuple[object, object, object]] = []

    def canonical(symbols, *, start, end):
        calls.append((tuple(symbols), start, end))
        return sentinel

    monkeypatch.setattr(breadth, "load_all_market_store", canonical)
    monkeypatch.setattr(
        breadth,
        "load_ohlcv_csv",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("legacy loader used")),
    )

    out = breadth._load_price_store(["AAA"], "2011-01-01", "2020-01-01")

    assert out is sentinel
    assert calls == [(('AAA',), "2011-01-01", "2020-01-01")]


def test_legacy_pit_csv_loader_requires_explicit_opt_in(monkeypatch) -> None:
    sentinel = object()
    calls: list[tuple[object, object, object, Path]] = []

    def legacy(symbols, *, start, end, directory):
        calls.append((tuple(symbols), start, end, directory))
        return sentinel

    monkeypatch.setattr(breadth, "load_ohlcv_csv", legacy)
    monkeypatch.setattr(
        breadth,
        "load_all_market_store",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("canonical loader used")),
    )

    out = breadth._load_price_store(
        ["AAA"], "2011-01-01", "2020-01-01", legacy_pit_prices=True
    )

    assert out is sentinel
    assert calls == [(('AAA',), "2011-01-01", "2020-01-01", breadth.PIT_PRICE_DIR)]


def test_canonical_default_never_reads_unversioned_legacy_cache(tmp_path, monkeypatch) -> None:
    canonical_cache = tmp_path / "breadth_canonical.parquet"
    legacy_cache = tmp_path / "breadth.parquet"
    canonical_source = tmp_path / "all_market_adjusted.parquet"
    canonical_source.write_bytes(b"source fingerprint fixture")
    legacy = pd.DataFrame(
        {"breadth_200dma": [0.1], "n_members": [1]},
        index=pd.DatetimeIndex(["2020-01-01"], name="date"),
    )
    expected = pd.DataFrame(
        {"breadth_200dma": [0.9], "n_members": [2]},
        index=pd.DatetimeIndex(["2020-01-02"], name="date"),
    )
    legacy.to_parquet(legacy_cache)
    monkeypatch.setattr(breadth, "CACHE", canonical_cache)
    monkeypatch.setattr(breadth, "LEGACY_CACHE", legacy_cache)
    monkeypatch.setattr(breadth, "ADJUSTED_PARQUET", canonical_source)
    monkeypatch.setattr(breadth, "build_breadth", lambda **kwargs: expected)

    actual = breadth.load_breadth()

    pd.testing.assert_frame_equal(actual, expected)
    assert canonical_cache.exists()
    assert breadth._metadata_path(canonical_cache).exists()


def test_membership_gate_and_rolling_warmup_are_preserved(monkeypatch) -> None:
    dates = pd.date_range("2020-01-01", periods=4, freq="D")
    store = OhlcvStore(
        {
            "AAA": _frame(dates, [1.0, 2.0, 3.0, 4.0]),
            "BBB": _frame(dates, [2.0, 3.0, 4.0, 5.0]),
        }
    )
    membership = PitMembership(
        pd.DataFrame(
            {
                "symbol": ["AAA", "BBB"],
                "entry_date": [dates[0], dates[2]],
                "exit_date": [pd.NaT, pd.NaT],
            }
        )
    )
    monkeypatch.setattr(breadth, "load_pit_membership", lambda: membership)
    monkeypatch.setattr(breadth, "_load_price_store", lambda *args, **kwargs: store)
    monkeypatch.setattr(breadth, "_calendar", lambda raw: raw.index)
    monkeypatch.setattr(breadth, "SMA_WINDOW", 2)
    monkeypatch.setattr(breadth, "MIN_MEMBERS", 1)

    out = breadth.build_breadth("2020-01-01", "2020-01-04")

    assert out.loc[dates[0], "n_members"] == 0  # 200DMA warm-up analogue
    assert out.loc[dates[1], "n_members"] == 1  # BBB is not an official member yet
    assert out.loc[dates[2], "n_members"] == 2
