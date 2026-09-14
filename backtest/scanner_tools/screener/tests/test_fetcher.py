"""Tests for fetch normalization, OHLCV writes, and provider safety."""

from __future__ import annotations

import logging
import socket
from datetime import date

import duckdb
import pandas as pd
import pytest

from app.data.fetcher import (
    _normalize_yf_frame,
    detect_corporate_action,
    full_backfill,
    incremental_update,
    replace_ohlcv,
    update_checksum,
    upsert_ohlcv_with_changes,
)
from app.data.instruments import DhanCsvInstrumentResolver, StaticDhanInstrumentResolver
from app.data.providers import (
    DHAN_ACCESS_TOKEN_ENV,
    DHAN_HISTORICAL_URL,
    DhanProvider,
    FallbackDailyProvider,
    ProviderUnavailableError,
)
from app.data.validator import validate_ohlcv


def _has_internet() -> bool:
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=2.0).close()
        return True
    except OSError:
        return False


network = pytest.mark.skipif(
    not _has_internet(),
    reason="Network unavailable; yfinance smoke tests skipped.",
)


def _create_ohlcv_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE ohlcv (
            ticker VARCHAR,
            date DATE,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            adj_close DOUBLE,
            volume BIGINT,
            PRIMARY KEY (ticker, date)
        )
        """
    )


def _create_ohlcv_table_with_metadata(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE ohlcv (
            ticker VARCHAR,
            date DATE,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            adj_close DOUBLE,
            volume BIGINT,
            provider VARCHAR DEFAULT 'yfinance',
            fetched_at TIMESTAMP,
            quality_status VARCHAR DEFAULT 'ok',
            quality_notes VARCHAR,
            PRIMARY KEY (ticker, date)
        )
        """
    )


def _make_frame(n: int = 5, *, start: str = "2024-01-01") -> pd.DataFrame:
    idx = pd.bdate_range(start, periods=n, name="date")
    close = pd.Series(range(100, 100 + n), index=idx, dtype="float64")
    return pd.DataFrame(
        {
            "open": close - 1.0,
            "high": close + 2.0,
            "low": close - 2.0,
            "close": close,
            "adj_close": close,
            "volume": pd.Series([1000 + i for i in range(n)], index=idx, dtype="int64"),
        },
        index=idx,
    )


def _dhan_epoch(date_string: str) -> int:
    return int(pd.Timestamp(date_string, tz="Asia/Kolkata").timestamp())


def test_normalize_yfinance_ticker_first_multiindex() -> None:
    idx = pd.date_range("2024-01-01", periods=2)
    columns = pd.MultiIndex.from_product(
        [["RELIANCE.NS"], ["Open", "High", "Low", "Close", "Adj Close", "Volume"]]
    )
    raw = pd.DataFrame(
        [[10, 12, 9, 11, 10.5, 1000], [11, 13, 10, 12, 11.5, 1100]],
        index=idx,
        columns=columns,
    )

    df = _normalize_yf_frame(raw, "RELIANCE.NS")

    assert list(df.columns) == ["open", "high", "low", "close", "adj_close", "volume"]
    assert df.index.name == "date"
    assert df.iloc[-1]["close"] == 12
    assert df.iloc[-1]["adj_close"] == 11.5


def test_checksum_detects_changed_recent_bar_for_5d_pull() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE adj_close_checksums (
            ticker VARCHAR,
            check_date DATE,
            adj_close_value DOUBLE,
            PRIMARY KEY (ticker, check_date)
        )
        """
    )
    long_history = _make_frame(40)
    update_checksum(con, "ABC.NS", long_history)

    fresh_5d = long_history.tail(5).copy()
    fresh_5d.iloc[0, fresh_5d.columns.get_loc("adj_close")] *= 0.75

    assert detect_corporate_action(con, "ABC.NS", fresh_5d, tolerance_pct=0.1)


def test_upsert_reports_changed_dates_and_replace_empty_is_noop() -> None:
    con = duckdb.connect(":memory:")
    _create_ohlcv_table(con)
    initial = _make_frame(2)

    first = upsert_ohlcv_with_changes(con, "ABC.NS", initial)
    assert first.rows_written == 2
    assert first.changed_dates == tuple(d.date() for d in initial.index)

    unchanged = upsert_ohlcv_with_changes(con, "ABC.NS", initial)
    assert unchanged.changed_dates == ()

    revised = _make_frame(3)
    revised.iloc[1, revised.columns.get_loc("close")] += 5.0
    revised.iloc[1, revised.columns.get_loc("high")] += 5.0
    changed = upsert_ohlcv_with_changes(con, "ABC.NS", revised)
    assert changed.changed_dates == (
        revised.index[1].date(),
        revised.index[2].date(),
    )

    replace_empty = replace_ohlcv(con, "ABC.NS", pd.DataFrame())
    count = con.execute("SELECT COUNT(*) FROM ohlcv WHERE ticker = 'ABC.NS'").fetchone()[0]
    assert replace_empty.rows_written == 0
    assert count == 3


def test_upsert_preserves_provider_metadata_when_available() -> None:
    con = duckdb.connect(":memory:")
    _create_ohlcv_table_with_metadata(con)
    df = _make_frame(2)
    df["provider"] = "dhan"
    df["fetched_at"] = pd.Timestamp("2024-01-03 09:00:00")
    df["quality_status"] = "ok"
    df["quality_notes"] = "security_id=1333;exchange_segment=NSE_EQ"

    result = upsert_ohlcv_with_changes(con, "RELIANCE.NS", df)

    assert result.rows_written == 2
    rows = con.execute(
        """
        SELECT provider, quality_status, quality_notes
        FROM ohlcv
        WHERE ticker = 'RELIANCE.NS'
        ORDER BY date
        """
    ).fetchall()
    assert rows == [
        ("dhan", "ok", "security_id=1333;exchange_segment=NSE_EQ"),
        ("dhan", "ok", "security_id=1333;exchange_segment=NSE_EQ"),
    ]


def test_validate_ohlcv_rejects_bad_price_relationships() -> None:
    df = _make_frame(3)
    df.iloc[1, df.columns.get_loc("high")] = df.iloc[1]["close"] - 1.0

    ok, warnings = validate_ohlcv(df, incremental=True)

    assert not ok
    assert "high is below" in warnings[0]


def test_validate_ohlcv_requires_full_column_set() -> None:
    df = _make_frame(3).drop(columns=["adj_close"])

    ok, warnings = validate_ohlcv(df, incremental=True)

    assert not ok
    assert "missing required columns" in warnings[0]


def test_validate_ohlcv_rejects_secret_like_provider_metadata() -> None:
    df = _make_frame(3)
    df["provider"] = "dhan"
    df["fetched_at"] = pd.Timestamp("2024-01-03 09:00:00")
    df["quality_status"] = "ok"
    df["quality_notes"] = "access-token=should-not-be-here"

    ok, warnings = validate_ohlcv(df, incremental=True)

    assert not ok
    assert "secret material" in warnings[0]


def test_dhan_provider_redacts_env_token(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "dummy-value-for-redaction-test"
    monkeypatch.setenv(DHAN_ACCESS_TOKEN_ENV, token)

    provider = DhanProvider.from_env()

    assert provider.is_configured
    assert provider.auth_headers()["access-token"] == token
    assert token not in repr(provider)
    assert "<redacted>" in repr(provider)


def test_dhan_csv_resolver_loads_security_id_from_cache(tmp_path) -> None:
    cache_path = tmp_path / "dhan.csv"
    cache_path.write_text(
        "\n".join(
            [
                "EXCH_ID,SEGMENT,SECURITY_ID,ISIN,INSTRUMENT,UNDERLYING_SYMBOL,SERIES",
                "NSE,E,100,INE885A01032,EQUITY,ARE&M,EQ",
            ]
        ),
        encoding="utf-8",
    )

    instrument = DhanCsvInstrumentResolver(cache_path).resolve("ARE&M.NS")

    assert instrument is not None
    assert instrument.security_id == "100"
    assert instrument.exchange_segment == "NSE_EQ"
    assert instrument.instrument == "EQUITY"


def test_dhan_provider_fetch_daily_posts_payload_and_normalizes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "dummy-value-for-dhan-fetch-test"
    captured: dict[str, object] = {}
    monkeypatch.setenv(DHAN_ACCESS_TOKEN_ENV, token)

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, object], timeout: float):
        captured["url"] = url
        captured["headers"] = dict(headers)
        captured["payload"] = dict(payload)
        captured["timeout"] = timeout
        return {
            "open": [10.0, 11.0],
            "high": [12.0, 13.0],
            "low": [9.0, 10.0],
            "close": [10.5, 12.5],
            "volume": [1000, 1100],
            "timestamp": [_dhan_epoch("2024-01-01"), _dhan_epoch("2024-01-02")],
        }

    provider = DhanProvider.from_env(
        instrument_resolver=StaticDhanInstrumentResolver({"RELIANCE": "1333"}),
        http_post=fake_post,
        today=lambda: date(2024, 1, 10),
        timeout_seconds=3.0,
    )

    df = provider.fetch_daily("RELIANCE.NS", period="5d")

    assert captured["url"] == DHAN_HISTORICAL_URL
    assert captured["headers"] == {"access-token": token}
    assert captured["payload"] == {
        "securityId": "1333",
        "exchangeSegment": "NSE_EQ",
        "instrument": "EQUITY",
        "expiryCode": 0,
        "oi": False,
        "fromDate": "2024-01-05",
        "toDate": "2024-01-11",
    }
    assert captured["timeout"] == 3.0
    assert list(df.columns) == [
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "provider",
        "fetched_at",
        "quality_status",
        "quality_notes",
    ]
    assert df.index[0].date() == date(2024, 1, 1)
    assert df.iloc[0]["adj_close"] == 10.5
    assert set(df["provider"]) == {"dhan"}
    assert set(df["quality_status"]) == {"ok"}
    assert "security_id=1333" in str(df.iloc[0]["quality_notes"])
    assert token not in df.astype(str).to_string()


def test_dhan_provider_fails_closed_when_security_id_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "dummy-value-for-unknown-mapping-test"
    called = False
    monkeypatch.setenv(DHAN_ACCESS_TOKEN_ENV, token)

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, object], timeout: float):
        nonlocal called
        called = True
        return {}

    provider = DhanProvider.from_env(
        instrument_resolver=StaticDhanInstrumentResolver({}),
        http_post=fake_post,
    )

    with pytest.raises(ProviderUnavailableError, match="securityId mapping unavailable"):
        provider.fetch_daily("UNKNOWN.NS", period="5d")
    assert not called


def test_fallback_logs_redacted_dhan_provider(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    token = "dummy-value-for-log-redaction-test"
    monkeypatch.setenv(DHAN_ACCESS_TOKEN_ENV, token)

    class BackupProvider:
        def fetch_daily(self, ticker: str, *, period: str) -> pd.DataFrame:
            return _make_frame(1)

    provider = FallbackDailyProvider(
        (
            DhanProvider.from_env(instrument_resolver=StaticDhanInstrumentResolver({})),
            BackupProvider(),
        )
    )
    caplog.set_level(logging.DEBUG, logger="app.data.providers")

    df = provider.fetch_daily("UNKNOWN.NS", period="5d")

    assert not df.empty
    assert token not in caplog.text
    assert "<redacted>" in caplog.text


def test_post_indicator_step_recomputes_changed_and_missing_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.indicators import pipeline
    from app.jobs import nightly

    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE ohlcv (ticker VARCHAR, date DATE)")
    con.execute("CREATE TABLE indicators (ticker VARCHAR, date DATE)")
    d1 = date(2024, 1, 1)
    d2 = date(2024, 1, 2)
    con.executemany("INSERT INTO ohlcv VALUES (?, ?)", [("ABC.NS", d1), ("ABC.NS", d2)])
    con.execute("INSERT INTO indicators VALUES (?, ?)", ["ABC.NS", d1])
    calls: list[tuple[str, tuple[date, ...]]] = []

    def fake_compute(_con: duckdb.DuckDBPyConnection, ticker: str, dates: list[date]) -> None:
        calls.append((ticker, tuple(dates)))

    monkeypatch.setattr(pipeline, "compute_indicators_for_dates", fake_compute)

    nightly._post_indicator_step(con, ["ABC.NS"], {"ABC.NS": (d1,)})

    assert calls == [("ABC.NS", (d1, d2))]


def test_post_classifier_step_persists_dict_matches_atomically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.jobs import nightly
    from app.ranking import score as score_mod
    from app.signals import classifier

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE setup_matches (
            as_of_date DATE,
            ticker VARCHAR,
            setup_name VARCHAR,
            score DOUBLE,
            historical_edge_pct DOUBLE,
            historical_win_rate_pct DOUBLE,
            notes VARCHAR,
            PRIMARY KEY (as_of_date, ticker, setup_name)
        )
        """
    )
    as_of = date(2024, 1, 2)
    con.execute(
        "INSERT INTO setup_matches VALUES (?, ?, ?, ?, ?, ?, ?)",
        [as_of, "ABC.NS", "old_setup", 1.0, 1.0, 50.0, "stale"],
    )

    def fake_classify(
        _con: duckdb.DuckDBPyConnection, ticker: str, _as_of: date
    ) -> list[dict[str, object]]:
        return [
            {
                "setup_name": "fresh_breakout_with_volume",
                "score": 42.0,
                "historical_edge_pct": 3.0,
                "historical_win_rate_pct": 60.0,
                "notes": ticker,
            }
        ]

    monkeypatch.setattr(classifier, "classify_today", fake_classify)
    monkeypatch.setattr(score_mod, "compute_composite_score", lambda match, **_: match["score"])
    monkeypatch.setattr(nightly, "_ticker_metadata", lambda _ticker: {})

    nightly._post_classifier_step(con, ["ABC.NS"], as_of)

    rows = con.execute(
        "SELECT ticker, setup_name, score, notes FROM setup_matches ORDER BY setup_name"
    ).fetchall()
    assert rows == [("ABC.NS", "fresh_breakout_with_volume", 42.0, "ABC.NS")]


@pytest.mark.network
@network
def test_full_backfill_reliance_returns_frame() -> None:
    df = full_backfill("RELIANCE.NS", period="1mo")
    # Must return a frame (possibly empty if yfinance failed); never raise.
    assert df is not None
    if df.empty:
        pytest.skip("yfinance returned an empty frame; likely rate-limited.")

    assert df.index.name == "date"
    expected = {"open", "high", "low", "close", "adj_close", "volume"}
    missing = expected - set(df.columns)
    assert not missing, f"missing columns: {missing}"
    assert len(df) >= 5


@pytest.mark.network
@network
def test_full_backfill_validator_smoke() -> None:
    df = full_backfill("RELIANCE.NS", period="1y")
    if df is None or df.empty:
        pytest.skip("yfinance returned an empty frame; likely rate-limited.")
    ok, warns = validate_ohlcv(df, incremental=False)
    assert ok, f"validator rejected RELIANCE 1y data: {warns}"


@pytest.mark.network
@network
def test_incremental_update_returns_recent_window() -> None:
    df = incremental_update("RELIANCE.NS", lookback_days=5)
    if df is None or df.empty:
        pytest.skip("yfinance returned an empty frame; likely rate-limited.")
    assert len(df) <= 7
    assert "close" in df.columns
