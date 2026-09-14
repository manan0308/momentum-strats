"""Shared FastAPI dependencies + tiny DuckDB helpers for the API layer.

Late-imports ``app.db`` so that partially-built environments (where
``app.db`` may not yet expose ``get_connection``) don't crash on import.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import duckdb


def get_db() -> Iterator["duckdb.DuckDBPyConnection"]:
    """Yield a DuckDB connection; close it after the request finishes."""
    from app.db import get_connection  # late import — see module docstring

    con = get_connection()
    try:
        yield con
    finally:
        try:
            con.close()
        except Exception:  # noqa: BLE001 — best-effort close
            pass


def rows_to_dicts(
    rows: Sequence[Sequence[Any]] | None,
    columns: Sequence[str],
) -> list[dict[str, Any]]:
    """Convert DuckDB ``fetchall()`` rows + a column-name list to dicts."""
    if not rows:
        return []
    return [dict(zip(columns, row, strict=False)) for row in rows]


def fetch_columns(cursor: "duckdb.DuckDBPyConnection") -> list[str]:
    """Return column names from the cursor's most recent execute()."""
    desc = cursor.description or []
    return [d[0] for d in desc]


def table_exists(con: "duckdb.DuckDBPyConnection", table_name: str) -> bool:
    """Best-effort check for whether a table exists (avoids raising on empty DBs)."""
    try:
        row = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
            [table_name],
        ).fetchone()
        return bool(row and row[0] > 0)
    except Exception:  # noqa: BLE001
        return False


def table_columns(con: "duckdb.DuckDBPyConnection", table_name: str) -> set[str]:
    """Return known columns for ``table_name``; empty set when unavailable."""
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            [table_name],
        ).fetchall()
    except Exception:  # noqa: BLE001
        return set()
    return {str(row[0]) for row in rows if row and row[0] is not None}
