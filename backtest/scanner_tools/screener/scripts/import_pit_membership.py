"""Import the Nifty 500 point-in-time membership intervals.

Run once after the schema is up. Safe to re-run: CSV rows are parsed and
validated before existing rows are replaced inside a single transaction.

Survivorship-bias warning: this table is the source of truth for historical
universe selection. Do not use today's constituent JSON to decide which stocks
belonged to Nifty 500 on a past date.

    python -m scripts.import_pit_membership
"""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.db import get_connection, init_schema
from app.paths import find_repo_root
from app.universe import normalize_nse_symbol, yfinance_ticker_for_symbol

logger = logging.getLogger(__name__)

REPO_ROOT = find_repo_root()
PIT_CSV = REPO_ROOT / "data/pit/pit_nifty500_package/universe/reference/nifty500_membership_intervals.csv"
PIT_SOURCE = "nifty500_membership_intervals.csv"


@dataclass(frozen=True)
class MembershipRecord:
    symbol: str
    normalized_symbol: str
    ticker: str
    isin: str
    security_id: str
    id_scheme: str
    entry_date: date
    exit_date: date | None
    exit_reason: str | None
    company: str


@dataclass(frozen=True)
class SecurityRecord:
    security_id: str
    id_scheme: str
    isin: str
    current_symbol: str
    current_ticker: str
    company: str
    first_seen: date
    last_seen: date | None


def _parse_date(s: str) -> date | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _security_id(isin: str, normalized_symbol: str) -> tuple[str, str]:
    if isin:
        return isin, "ISIN"
    return normalized_symbol, "NSE_SYMBOL"


def _required_columns(fieldnames: list[str] | None) -> None:
    required = {"symbol", "isin", "entry_date", "exit_date", "exit_reason", "company"}
    missing = required - set(fieldnames or [])
    if missing:
        raise ValueError(f"PIT CSV missing required columns: {sorted(missing)}")


def _record_preference_key(record: MembershipRecord) -> tuple[bool, date, int]:
    exit_rank = date.max if record.exit_date is None else record.exit_date
    return bool(record.isin), exit_rank, len(record.company)


def _prefer_record(existing: MembershipRecord, incoming: MembershipRecord) -> MembershipRecord:
    if _record_preference_key(incoming) > _record_preference_key(existing):
        return incoming
    return existing


def _read_records(csv_path: Path) -> tuple[list[MembershipRecord], int, int]:
    if not csv_path.exists():
        raise FileNotFoundError(f"PIT CSV not found: {csv_path}")

    seen: dict[tuple[str, date], MembershipRecord] = {}
    n_dupes = 0
    n_conflicts = 0
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        _required_columns(reader.fieldnames)
        for line_no, row in enumerate(reader, start=2):
            normalized_symbol = normalize_nse_symbol(row["symbol"])
            if not normalized_symbol:
                raise ValueError(f"row {line_no}: empty symbol after normalization")

            entry = _parse_date(row["entry_date"])
            if entry is None:
                raise ValueError(f"row {line_no}: invalid or missing entry_date")

            exit_date = _parse_date(row["exit_date"])
            if row["exit_date"].strip() and exit_date is None:
                raise ValueError(f"row {line_no}: invalid exit_date {row['exit_date']!r}")
            if exit_date is not None and exit_date < entry:
                raise ValueError(
                    f"row {line_no}: exit_date {exit_date} is before entry_date {entry}"
                )

            isin = row["isin"].strip().upper()
            security_id, id_scheme = _security_id(isin, normalized_symbol)
            record = MembershipRecord(
                symbol=normalized_symbol,
                normalized_symbol=normalized_symbol,
                ticker=yfinance_ticker_for_symbol(normalized_symbol),
                isin=isin,
                security_id=security_id,
                id_scheme=id_scheme,
                entry_date=entry,
                exit_date=exit_date,
                exit_reason=row["exit_reason"].strip() or None,
                company=row["company"].strip(),
            )
            key = (record.normalized_symbol, record.entry_date)
            existing = seen.get(key)
            if existing is not None:
                if existing == record:
                    n_dupes += 1
                    continue
                n_conflicts += 1
                seen[key] = _prefer_record(existing, record)
                continue
            seen[key] = record

    return list(seen.values()), n_dupes, n_conflicts


def _security_records(records: list[MembershipRecord]) -> list[SecurityRecord]:
    grouped: dict[str, list[MembershipRecord]] = {}
    for record in records:
        grouped.setdefault(record.security_id, []).append(record)

    securities: list[SecurityRecord] = []
    for security_id, group in grouped.items():
        ordered = sorted(group, key=lambda r: (r.exit_date is None, r.entry_date))
        current = ordered[-1]
        first_seen = min(r.entry_date for r in group)
        if any(r.exit_date is None for r in group):
            last_seen = None
        else:
            last_seen = max(r.exit_date for r in group if r.exit_date is not None)
        securities.append(
            SecurityRecord(
                security_id=security_id,
                id_scheme=current.id_scheme,
                isin=current.isin,
                current_symbol=current.normalized_symbol,
                current_ticker=current.ticker,
                company=current.company,
                first_seen=first_seen,
                last_seen=last_seen,
            )
        )
    return securities


def import_pit_membership(
    csv_path: Path | None = None,
    *,
    db_path: Path | None = None,
) -> int:
    csv_path = csv_path or PIT_CSV
    records, n_dupes, n_conflicts = _read_records(csv_path)
    init_schema(db_path)

    con = get_connection(db_path)
    try:
        con.execute("BEGIN TRANSACTION")
        if n_dupes:
            logger.warning("skipped %s duplicate (symbol, entry_date) rows", n_dupes)
        if n_conflicts:
            logger.warning(
                "resolved %s conflicting duplicate (symbol, entry_date) rows",
                n_conflicts,
            )
        con.execute("CREATE TEMP TABLE pit_membership_keys (symbol VARCHAR, entry_date DATE)")
        con.executemany(
            "INSERT INTO pit_membership_keys VALUES (?, ?)",
            [(r.symbol, r.entry_date) for r in records],
        )
        con.executemany(
            "INSERT OR REPLACE INTO nifty500_membership "
            "(symbol, normalized_symbol, ticker, isin, security_id, entry_date, exit_date, "
            "exit_reason, company, source, loaded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            [
                (
                    r.symbol,
                    r.normalized_symbol,
                    r.ticker,
                    r.isin,
                    r.security_id,
                    r.entry_date,
                    r.exit_date,
                    r.exit_reason,
                    r.company,
                    PIT_SOURCE,
                )
                for r in records
            ],
        )
        con.execute(
            """
            DELETE FROM nifty500_membership AS membership
            WHERE NOT EXISTS (
                SELECT 1
                FROM pit_membership_keys AS keys
                WHERE keys.symbol = membership.symbol
                  AND keys.entry_date = membership.entry_date
            )
            """
        )

        con.execute(
            """
            CREATE TEMP TABLE pit_alias_keys (
                security_id VARCHAR,
                normalized_symbol VARCHAR,
                valid_from DATE,
                source VARCHAR
            )
            """
        )
        con.executemany(
            "INSERT INTO pit_alias_keys VALUES (?, ?, ?, ?)",
            [
                (r.security_id, r.normalized_symbol, r.entry_date, PIT_SOURCE)
                for r in records
            ],
        )
        con.executemany(
            "INSERT OR REPLACE INTO symbol_aliases "
            "(alias_symbol, normalized_symbol, ticker, security_id, isin, valid_from, "
            "valid_to, source, loaded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            [
                (
                    r.symbol,
                    r.normalized_symbol,
                    r.ticker,
                    r.security_id,
                    r.isin,
                    r.entry_date,
                    r.exit_date,
                    PIT_SOURCE,
                )
                for r in records
            ],
        )
        con.execute(
            """
            DELETE FROM symbol_aliases AS aliases
            WHERE aliases.source = ?
              AND NOT EXISTS (
                  SELECT 1
                  FROM pit_alias_keys AS keys
                  WHERE keys.security_id = aliases.security_id
                    AND keys.normalized_symbol = aliases.normalized_symbol
                    AND keys.valid_from = aliases.valid_from
                    AND keys.source = aliases.source
              )
            """,
            [PIT_SOURCE],
        )

        security_records = _security_records(records)
        con.execute("CREATE TEMP TABLE pit_security_keys (security_id VARCHAR, source VARCHAR)")
        con.executemany(
            "INSERT INTO pit_security_keys VALUES (?, ?)",
            [(r.security_id, PIT_SOURCE) for r in security_records],
        )
        con.executemany(
            "INSERT OR REPLACE INTO security_ids "
            "(security_id, id_scheme, isin, current_symbol, current_ticker, company, "
            "first_seen, last_seen, source, loaded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            [
                (
                    r.security_id,
                    r.id_scheme,
                    r.isin,
                    r.current_symbol,
                    r.current_ticker,
                    r.company,
                    r.first_seen,
                    r.last_seen,
                    PIT_SOURCE,
                )
                for r in security_records
            ],
        )
        con.execute(
            """
            DELETE FROM security_ids AS ids
            WHERE ids.source = ?
              AND NOT EXISTS (
                  SELECT 1
                  FROM pit_security_keys AS keys
                  WHERE keys.security_id = ids.security_id
                    AND keys.source = ids.source
              )
            """,
            [PIT_SOURCE],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return len(records)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    n = import_pit_membership()
    print(f"imported {n} PIT membership intervals")
