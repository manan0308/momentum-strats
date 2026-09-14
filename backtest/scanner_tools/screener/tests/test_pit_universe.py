from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path

import pytest

from app.data.nse_archive import (
    NseArchiveDownload,
    archive_url_candidates,
    extract_csv,
)
from app.db import get_connection, init_schema
from app.universe import get_active_symbols, normalize_nse_symbol
from scripts.import_pit_membership import import_pit_membership


def _write_membership_csv(path: Path, rows: list[str]) -> None:
    path.write_text(
        "symbol,isin,entry_date,exit_date,exit_reason,company\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


def test_init_schema_creates_symbol_history_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "pit.duckdb"
    init_schema(db_path)

    con = get_connection(db_path)
    try:
        tables = {
            row[0]
            for row in con.execute("SELECT table_name FROM information_schema.tables").fetchall()
        }
        assert {"security_ids", "symbol_aliases", "sector_history"} <= tables

        membership_columns = {
            row[1] for row in con.execute("PRAGMA table_info('nifty500_membership')").fetchall()
        }
        assert {"normalized_symbol", "ticker", "security_id", "source", "loaded_at"} <= (
            membership_columns
        )
    finally:
        con.close()


def test_import_pit_membership_normalizes_and_queries_active_members(tmp_path: Path) -> None:
    db_path = tmp_path / "pit.duckdb"
    csv_path = tmp_path / "membership.csv"
    _write_membership_csv(
        csv_path,
        [
            " abc.ns ,INE000A01010,2020-01-01,2020-01-05,review,ABC Ltd",
            "ABC,INE000A01010,2020-01-01,2020-01-05,review,ABC Ltd",
            "M&M,INE101A01026,2020-01-03,,,Mahindra & Mahindra",
        ],
    )

    assert normalize_nse_symbol("NSE: abc.ns ") == "ABC"
    assert import_pit_membership(csv_path, db_path=db_path) == 2

    con = get_connection(db_path)
    try:
        row = con.execute(
            """
            SELECT symbol, normalized_symbol, ticker, security_id, source
            FROM nifty500_membership
            WHERE symbol = 'ABC'
            """
        ).fetchone()
        assert row == (
            "ABC",
            "ABC",
            "ABC.NS",
            "INE000A01010",
            "nifty500_membership_intervals.csv",
        )
        assert con.execute("SELECT COUNT(*) FROM symbol_aliases").fetchone()[0] == 2
        assert con.execute("SELECT COUNT(*) FROM security_ids").fetchone()[0] == 2
    finally:
        con.close()

    assert get_active_symbols(date(2020, 1, 4), db_path=db_path) == ["ABC.NS", "M&M.NS"]
    assert get_active_symbols(date(2020, 1, 5), db_path=db_path) == ["M&M.NS"]


def test_import_rejects_bad_date_range_before_replacing_existing_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "pit.duckdb"
    good_csv = tmp_path / "good.csv"
    bad_csv = tmp_path / "bad.csv"
    _write_membership_csv(good_csv, ["ABC,INE000A01010,2020-01-01,,,ABC Ltd"])
    _write_membership_csv(bad_csv, ["ABC,INE000A01010,2020-02-01,2020-01-01,review,ABC Ltd"])

    assert import_pit_membership(good_csv, db_path=db_path) == 1
    with pytest.raises(ValueError, match="exit_date .* before entry_date"):
        import_pit_membership(bad_csv, db_path=db_path)

    con = get_connection(db_path)
    try:
        assert con.execute("SELECT COUNT(*) FROM nifty500_membership").fetchone()[0] == 1
    finally:
        con.close()


def test_nse_archive_candidates_and_zip_extraction() -> None:
    candidates = archive_url_candidates(date(2025, 5, 23))
    urls = [candidate.url for candidate in candidates]

    assert urls[0].endswith("BhavCopy_NSE_CM_0_0_0_20250523_F_0000.csv.zip")
    assert "sec_bhavdata_full_23052025.csv" in urls[1]
    assert urls[2].endswith("/PR230525.zip")

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as zf:
        zf.writestr("small.csv", "SYMBOL\nABC\n")
        zf.writestr("large.csv", "SYMBOL\nABC\nM&M\n")

    csv_payload = extract_csv(
        NseArchiveDownload(candidate=candidates[0], content=payload.getvalue())
    )
    assert csv_payload.filename == "large.csv"
    assert csv_payload.content.decode("utf-8").splitlines() == ["SYMBOL", "ABC", "M&M"]
