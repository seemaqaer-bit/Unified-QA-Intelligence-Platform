
from fastapi import APIRouter, HTTPException, Query

from backend.database import get_connection


router = APIRouter(
    prefix="/api/projects/{project_id}/executions",
    tags=["Execution History"]
)


@router.get("/")
def get_execution_history(
    project_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0)
):

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id, name FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        total = conn.execute(
            """
            SELECT COUNT(*)
            FROM test_executions
            WHERE project_id = ?
            """,
            (project_id,)
        ).fetchone()[0]

        rows = conn.execute(
            """
            SELECT
                te.id AS execution_id,
                te.execution_name,
                te.application_url,
                te.status,
                te.started_at,
                te.completed_at,
                te.created_at,
                COALESCE(
                    jem.engine,
                    'python-playwright'
                ) AS execution_engine,
                CASE
                    WHEN jem.id IS NULL THEN 'native_execution'
                    ELSE 'imported_report'
                END AS execution_source,
                jem.script_id AS javascript_script_id,
                jem.script_version AS javascript_script_version,
                jem.report_sha256 AS imported_report_sha256,
                COALESCE(jem.retry_count, 0) AS retry_count,
                COALESCE(jem.attempt_count, 1) AS attempt_count,
                COALESCE(jem.flaky, 0) AS flaky,
                COUNT(xr.id) AS total_test_cases,
                COALESCE(
                    SUM(CASE WHEN xr.status = 'passed' THEN 1 ELSE 0 END),
                    0
                ) AS passed_count,
                COALESCE(
                    SUM(CASE WHEN xr.status = 'failed' THEN 1 ELSE 0 END),
                    0
                ) AS failed_count,
                COALESCE(
                    SUM(CASE WHEN xr.status = 'timed_out' THEN 1 ELSE 0 END),
                    0
                ) AS timed_out_count,
                COALESCE(
                    SUM(CASE WHEN xr.status = 'error' THEN 1 ELSE 0 END),
                    0
                ) AS error_count,
                COALESCE(
                    SUM(CASE WHEN xr.status = 'skipped' THEN 1 ELSE 0 END),
                    0
                ) AS skipped_count
            FROM test_executions te
            LEFT JOIN execution_results xr
                ON xr.execution_id = te.id
            LEFT JOIN javascript_execution_metadata jem
                ON jem.execution_id = te.id
            WHERE te.project_id = ?
            GROUP BY te.id, jem.id
            ORDER BY te.created_at DESC, te.id DESC
            LIMIT ? OFFSET ?
            """,
            (project_id, limit, offset)
        ).fetchall()

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "total_executions": total,
            "limit": limit,
            "offset": offset,
            "executions": [
                {
                    **dict(row),
                    "flaky": bool(row["flaky"])
                }
                for row in rows
            ]
        }


@router.get("/{execution_id}")
def get_execution_details(
    project_id: int,
    execution_id: int
):

    with get_connection() as conn:

        execution = conn.execute(
            """
            SELECT
                te.id AS execution_id,
                te.project_id,
                te.execution_name,
                te.application_url,
                te.status,
                te.started_at,
                te.completed_at,
                te.created_at,
                COALESCE(
                    jem.engine,
                    'python-playwright'
                ) AS execution_engine,
                CASE
                    WHEN jem.id IS NULL THEN 'native_execution'
                    ELSE 'imported_report'
                END AS execution_source,
                jem.script_id AS javascript_script_id,
            jem.script_version AS javascript_script_version,
            jem.report_sha256 AS imported_report_sha256,
            COALESCE(jem.retry_count, 0) AS retry_count,
            COALESCE(jem.attempt_count, 1) AS attempt_count,
            COALESCE(jem.flaky, 0) AS flaky
            FROM test_executions te
            LEFT JOIN javascript_execution_metadata jem
                ON jem.execution_id = te.id
            WHERE te.id = ? AND te.project_id = ?
            """,
            (execution_id, project_id)
        ).fetchone()

        if execution is None:
            raise HTTPException(
                status_code=404,
                detail="Execution not found in this project."
            )

        rows = conn.execute(
            """
            SELECT
                xr.id AS result_id,
                xr.execution_id,
                xr.test_case_id,
                tc.title AS test_case_title,
                tc.test_type,
                tc.priority,
                req.requirement_key,
                ac.criterion_key,
                xr.status,
                xr.error_message,
                xr.duration_ms,
                xr.created_at,
                CASE
                    WHEN xr.screenshot_path IS NOT NULL THEN 1
                    ELSE 0
                END AS screenshot_available,
                CASE
                    WHEN xr.trace_path IS NOT NULL THEN 1
                    ELSE 0
                END AS trace_available
            FROM execution_results xr
            LEFT JOIN test_cases tc
                ON tc.id = xr.test_case_id
            LEFT JOIN extracted_requirements req
                ON req.id = tc.requirement_id
            LEFT JOIN acceptance_criteria ac
                ON ac.id = tc.acceptance_criterion_id
            WHERE xr.execution_id = ?
            ORDER BY xr.id
            """,
            (execution_id,)
        ).fetchall()

        return {
            "execution": {
                **dict(execution),
                "flaky": bool(execution["flaky"])
            },
            "result_count": len(rows),
            "results": [
                dict(row) for row in rows
            ]
        }
