"""GET /api/run/last and POST /api/run/now."""

from __future__ import annotations

import inspect
import json
import logging
import threading
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends

from app.api._deps import fetch_columns, get_db, rows_to_dicts, table_exists
from app.api.models import RunMetadataResponse, RunNowResponse

if TYPE_CHECKING:
    import duckdb

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["run"])


def _parse_failed_tickers(raw: object) -> list[str]:
    """``failed_tickers`` is stored as VARCHAR — be liberal in parsing."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    s = str(raw).strip()
    if not s:
        return []
    # Try JSON list first.
    if s.startswith("[") and s.endswith("]"):
        import json

        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x) for x in parsed]
        except json.JSONDecodeError:
            pass
    # Fall back to comma-separated.
    return [part.strip() for part in s.split(",") if part.strip()]


def _persist_run_started(
    con: "duckdb.DuckDBPyConnection",
    run_id: str,
    started_at: datetime,
) -> None:
    """Create the run row returned by /run/now before the background work starts."""
    con.execute(
        """
        INSERT INTO run_metadata (
            run_id, started_at, completed_at,
            n_tickers_processed, n_tickers_failed, failed_tickers
        ) VALUES (?, ?, NULL, 0, 0, ?)
        ON CONFLICT(run_id) DO UPDATE SET
            started_at = excluded.started_at,
            completed_at = NULL,
            n_tickers_processed = 0,
            n_tickers_failed = 0,
            failed_tickers = excluded.failed_tickers
        """,
        [run_id, started_at, json.dumps([])],
    )


def _summary_int(summary: object, key: str) -> int:
    if not isinstance(summary, dict):
        return 0
    value = summary.get(key)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _mark_run_completed(
    run_id: str,
    *,
    summary: object = None,
    error: str | None = None,
) -> None:
    """Best-effort completion update for the exact run_id returned to the client."""
    from app.db import get_connection

    completed_at = datetime.utcnow()
    con = get_connection()
    try:
        existing = con.execute(
            "SELECT completed_at FROM run_metadata WHERE run_id = ?",
            [run_id],
        ).fetchone()
        if existing is None:
            con.execute(
                """
                INSERT INTO run_metadata (
                    run_id, started_at, completed_at,
                    n_tickers_processed, n_tickers_failed, failed_tickers
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    run_id,
                    completed_at,
                    completed_at,
                    0,
                    1 if error else 0,
                    json.dumps(["__pipeline__"]) if error else json.dumps([]),
                ],
            )
            return
        if existing[0] is not None:
            return

        n_processed = _summary_int(summary, "n_processed")
        n_failed = _summary_int(summary, "n_failed")
        failed_tickers = json.dumps(["__pipeline__"]) if error else json.dumps([])
        if error and n_failed == 0:
            n_failed = 1

        con.execute(
            """
            UPDATE run_metadata
            SET completed_at = ?,
                n_tickers_processed = ?,
                n_tickers_failed = ?,
                failed_tickers = ?
            WHERE run_id = ?
            """,
            [completed_at, n_processed, n_failed, failed_tickers, run_id],
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to mark run %s completed: %s", run_id, exc)
    finally:
        con.close()


def _accepts_run_id(fn: Any) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return True
    return any(
        name == "run_id" or param.kind == inspect.Parameter.VAR_KEYWORD
        for name, param in sig.parameters.items()
    )


@router.get("/run/last", response_model=RunMetadataResponse | None)
def run_last(
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
) -> RunMetadataResponse | None:
    """Return the most recent ``run_metadata`` row, or ``None`` if no runs yet."""
    if not table_exists(con, "run_metadata"):
        return None

    cur = con.execute(
        "SELECT run_id, started_at, completed_at, n_tickers_processed, "
        "n_tickers_failed, failed_tickers "
        "FROM run_metadata "
        "ORDER BY COALESCE(completed_at, started_at) DESC NULLS LAST LIMIT 1"
    )
    cols = fetch_columns(cur)
    rows = rows_to_dicts(cur.fetchall(), cols)
    if not rows:
        return None
    r = rows[0]
    return RunMetadataResponse(
        run_id=str(r["run_id"]),
        started_at=r["started_at"],
        completed_at=r.get("completed_at"),
        n_tickers_processed=int(r.get("n_tickers_processed") or 0),
        n_tickers_failed=int(r.get("n_tickers_failed") or 0),
        failed_tickers=_parse_failed_tickers(r.get("failed_tickers")),
    )


def _run_pipeline_async(run_id: str) -> None:
    """Background entry point — late-imports the nightly pipeline so the API
    can boot even before the jobs module is wired up."""
    try:
        from app.jobs.nightly import run_pipeline  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        logger.error("run_pipeline unavailable for run_id=%s: %s", run_id, exc)
        _mark_run_completed(run_id, error=str(exc))
        return

    try:
        if _accepts_run_id(run_pipeline):
            summary = run_pipeline(run_id=run_id)  # type: ignore[call-arg]
        else:
            summary = run_pipeline()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline run %s failed: %s", run_id, exc)
        _mark_run_completed(run_id, error=str(exc))
        return
    _mark_run_completed(run_id, summary=summary)


@router.post("/run/now", response_model=RunNowResponse, status_code=202)
def run_now(
    background_tasks: BackgroundTasks,
    con: Annotated["duckdb.DuckDBPyConnection", Depends(get_db)],
) -> RunNowResponse:
    """Kick off the nightly pipeline asynchronously and return immediately."""
    started_at = datetime.utcnow()
    run_id = f"run_{started_at.strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    _persist_run_started(con, run_id, started_at)

    # FastAPI's BackgroundTasks runs after the response — but the spec asks
    # for a thread, so spin one off too. BackgroundTasks alone would block
    # request teardown for the entire pipeline; a thread is non-blocking.
    def _kick() -> None:
        threading.Thread(
            target=_run_pipeline_async,
            args=(run_id,),
            name=f"pipeline-{run_id}",
            daemon=True,
        ).start()

    background_tasks.add_task(_kick)
    logger.info("Scheduled pipeline run %s", run_id)
    return RunNowResponse(run_id=run_id, message="started")
