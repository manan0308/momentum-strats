"""FastAPI dependency-injection helpers for the API layer.

This module is the spec-named entry point referenced in the task contract
(``backend/app/api/deps.py``). The actual implementation lives in
``app.api._deps`` (created earlier in this project) — we re-export the public
names here so either import path works:

    from app.api.deps import get_db, table_exists, ...
    from app.api._deps import get_db, table_exists, ...

Late-imports ``app.db`` so partially-built environments do not crash on import.
"""

from __future__ import annotations

from app.api._deps import (
    fetch_columns,
    get_db,
    rows_to_dicts,
    table_exists,
)

__all__ = [
    "fetch_columns",
    "get_db",
    "rows_to_dicts",
    "table_exists",
]
