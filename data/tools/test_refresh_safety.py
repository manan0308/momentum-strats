from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest


REPO = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_dhan_overlap_detects_adjustment_scale_change() -> None:
    module = _load("fetch_dhan_daily_test", REPO / "data/tools/fetch_dhan_daily.py")
    dates = pd.to_datetime(["2026-07-01", "2026-07-02"])
    old = pd.DataFrame({"close": [100.0, 102.0]}, index=dates)
    same = pd.DataFrame({"close": [100.0, 102.0]}, index=dates)
    rebased = pd.DataFrame({"close": [50.0, 51.0]}, index=dates)
    assert module.overlap_close_error(old, same) == (2, 0.0)
    rows, error = module.overlap_close_error(old, rebased)
    assert rows == 2 and error == 1.0


def test_transient_bhavcopy_failure_is_not_persisted_as_holiday(tmp_path, monkeypatch) -> None:
    module = _load(
        "fetch_bhavcopies_test",
        REPO / "data/94-26 backtest data/pipeline/fetch_bhavcopies.py",
    )
    monkeypatch.setattr(module, "OUT", tmp_path)
    outcomes = iter([
        module.FetchResult(error="TimeoutError: timed out"),
        module.FetchResult(confirmed_missing=True),
    ])
    monkeypatch.setattr(module, "fetch", lambda _url: next(outcomes))
    module._run_locked("2026-08-03", "2026-08-03", 0.0)
    assert "20260803" not in (tmp_path / "_holidays.txt").read_text()


def test_confirmed_404_pair_is_persisted_as_holiday(tmp_path, monkeypatch) -> None:
    module = _load(
        "fetch_bhavcopies_missing_test",
        REPO / "data/94-26 backtest data/pipeline/fetch_bhavcopies.py",
    )
    monkeypatch.setattr(module, "OUT", tmp_path)
    monkeypatch.setattr(
        module, "fetch", lambda _url: module.FetchResult(confirmed_missing=True)
    )
    module._run_locked("2026-08-03", "2026-08-03", 0.0)
    assert "20260803" in (tmp_path / "_holidays.txt").read_text()


def test_atomic_parquet_reopens_stage_and_rejects_epoch_date_corruption(tmp_path) -> None:
    sys.path.insert(0, str(REPO / "data"))
    from ops_safety import atomic_parquet

    destination = tmp_path / "panel.parquet"
    original = pd.DataFrame(
        {"date": pd.to_datetime(["2024-11-21"]), "symbol": ["SAFE"], "close": [1.0]}
    )
    original.to_parquet(destination, index=False)

    class CorruptingFrame(pd.DataFrame):
        @property
        def _constructor(self):
            return CorruptingFrame

        def to_parquet(self, path, **kwargs):
            corrupted = pd.DataFrame(self).copy()
            corrupted["date"] = pd.Timestamp("1970-01-01")
            return corrupted.to_parquet(path, **kwargs)

    proposed = CorruptingFrame(
        {"date": pd.to_datetime(["2024-11-22"]), "symbol": ["NEW"], "close": [2.0]}
    )
    with pytest.raises(RuntimeError, match="date vector changed"):
        atomic_parquet(proposed, destination, index=False)

    # The corrupt stage never reaches os.replace; the previous generation stays readable.
    pd.testing.assert_frame_equal(pd.read_parquet(destination), original)


def test_secret_scan_catches_dhan_env_assignment(tmp_path) -> None:
    module = _load(
        "secret_scan_test",
        REPO / "backtest/scanner_tools/screener/scripts/secret_scan.py",
    )
    source = tmp_path / "leak.py"
    variable = "DHAN_" + "ACCESS_TOKEN"
    source.write_text(f"{variable}='this-is-a-fake-but-long-token-value'\n")
    findings = module.scan(tmp_path)
    assert [(label, path.name, line) for label, path, line in findings] == [
        ("secret_env_assignment", "leak.py", 1)
    ]


def test_official_index_overlap_and_ohlc_quarantine() -> None:
    module = _load("refresh_indices_test", REPO / "data/tools/refresh_indices.py")
    old = pd.DataFrame(
        {"date": pd.to_datetime(["2026-08-03", "2026-08-04"]), "close": [100.0, 101.0]}
    )
    same = pd.DataFrame(
        {"date": pd.to_datetime(["2026-08-03", "2026-08-04"]), "close": [100.0, 101.0]}
    )
    rebased = same.assign(close=[50.0, 50.5])
    assert module.overlap_close_error(old, same) == (2, 0.0)
    rows, error = module.overlap_close_error(old, rebased)
    assert rows == 2 and error == 1.0

    bad = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-03"]),
            "open": [101.0],
            "high": [99.0],
            "low": [98.0],
            "close": [100.0],
            "volume": [float("nan")],
        }
    )
    clean, quarantined = module.sanitize_ohlc(bad)
    assert quarantined == 1
    assert clean[["open", "high", "low"]].isna().all(axis=None)
    assert clean.loc[0, "close"] == 100.0


def test_index_asset_manifest_has_unique_honest_inception_rows() -> None:
    module = _load(
        "validate_index_assets_test", REPO / "data/tools/validate_index_assets.py"
    )
    coverage, payload = module.build_manifest()
    by_name = coverage.set_index("series")
    assert payload["duplicate_series_date_keys"] == 0
    assert by_name.loc["NIFTY500", "first_date"] == "1995-01-01"
    assert by_name.loc["ETF_GOLDBEES", "first_date"] == "2007-03-19"
    assert by_name.loc["ETF_SILVERBEES", "first_date"] >= "2022-01-01"
    assert bool(by_name.loc["ETF_SILVERBEES", "tradable"]) is True


def test_overlay_csvs_are_exact_canonical_compatibility_views() -> None:
    canonical = pd.read_parquet(REPO / "data/db/indices.parquet")
    canonical["date"] = pd.to_datetime(canonical["date"])
    for symbol in ("GOLDBEES", "SILVERBEES", "LTGILTBEES", "GILT5YBEES"):
        expected = (
            canonical.loc[
                canonical["index_name"] == f"ETF_{symbol}",
                ["date", "open", "high", "low", "close", "volume"],
            ]
            .sort_values("date")
            .reset_index(drop=True)
        )
        actual = pd.read_csv(REPO / f"data/overlays/{symbol}.csv", parse_dates=["date"])
        pd.testing.assert_frame_equal(actual, expected, check_dtype=False)
