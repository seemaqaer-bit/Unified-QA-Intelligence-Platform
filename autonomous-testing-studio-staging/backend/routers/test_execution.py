
import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.database import get_connection
from backend.services.execution_readiness import assess_test_case_readiness
from backend.execution.process_supervisor import execute_playwright_supervised


router = APIRouter(
    prefix="/api/projects/{project_id}/test-cases",
    tags=["Test Execution"]
)


class TestExecutionRequest(BaseModel):
    execution_name: str | None = Field(default=None, max_length=200)


def find_active_authorization(conn, project):

    rows = conn.execute(
        """
        SELECT *
        FROM project_test_authorizations
        WHERE project_id = ?
          AND application_url = ?
          AND environment = ?
          AND status = 'active'
        ORDER BY id DESC
        """,
        (
            project["id"],
            project["application_url"],
            project["environment"]
        )
    ).fetchall()

    now = datetime.now(timezone.utc)

    for authorization in rows:

        if authorization["expires_at"]:

            try:
                expires_at = datetime.fromisoformat(
                    authorization["expires_at"]
                )
            except ValueError:
                expires_at = now

            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(
                    tzinfo=timezone.utc
                )

            if now >= expires_at:

                conn.execute(
                    """
                    UPDATE project_test_authorizations
                    SET status = 'expired'
                    WHERE id = ? AND status = 'active'
                    """,
                    (authorization["id"],)
                )

                conn.execute(
                    """
                    INSERT INTO project_authorization_events (
                        authorization_id,
                        event_type,
                        actor,
                        comment
                    )
                    VALUES (?, 'expired', 'system', ?)
                    """,
                    (
                        authorization["id"],
                        "Authorization expired before test execution."
                    )
                )

                continue

        return authorization

    return None


@router.post("/{test_case_id}/execute")
def execute_test_case(
    project_id: int,
    test_case_id: int,
    payload: TestExecutionRequest
):

    # -----------------------------------------------
    # 1. Validate project and authorization
    # -----------------------------------------------

    conn = get_connection()

    try:

        project = conn.execute(
            """
            SELECT id, name, application_url, environment
            FROM projects
            WHERE id = ?
            """,
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        authorization = find_active_authorization(
            conn,
            project
        )
        conn.commit()

        if authorization is None:
            raise HTTPException(
                status_code=403,
                detail=(
                    "An active authorization matching the project's "
                    "application URL and environment is required."
                )
            )

        # -----------------------------------------------
        # 2. Validate requirement and test-case approval
        # -----------------------------------------------

        test_case = conn.execute(
            """
            SELECT
                tc.*,
                er.requirement_key,
                er.review_status AS requirement_review_status
            FROM test_cases tc
            LEFT JOIN extracted_requirements er
                ON tc.requirement_id = er.id
            WHERE tc.id = ?
              AND tc.project_id = ?
            """,
            (test_case_id, project_id)
        ).fetchone()

        if test_case is None:
            raise HTTPException(
                status_code=404,
                detail="Test case not found in this project."
            )

        if test_case["requirement_review_status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail="The parent requirement must be approved before execution."
            )

        if test_case["review_status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail="Only approved test cases can be executed."
            )

        # -----------------------------------------------
        # 3. Load structured execution steps
        # -----------------------------------------------

        try:
            execution_steps = json.loads(
                test_case["execution_steps"] or "[]"
            )
        except (TypeError, json.JSONDecodeError):
            execution_steps = []

        test_case_data = dict(test_case)

        readiness = assess_test_case_readiness(
            test_case=test_case_data,
            application_url=project["application_url"],
            environment=project["environment"],
            authorization_confirmed=True
        )

        if not readiness["ready"]:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": (
                        "Test case is not ready for browser execution."
                    ),
                    "blockers": readiness["blockers"]
                }
            )

        # -----------------------------------------------
        # 4. Create execution history record
        # -----------------------------------------------

        started_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

        execution_name = (
            payload.execution_name
            or f"Execution for TC-{test_case_id}"
        )

        cursor = conn.execute(
            """
            INSERT INTO test_executions (
                project_id,
                execution_name,
                application_url,
                status,
                started_at
            )
            VALUES (?, ?, ?, 'running', ?)
            """,
            (
                project_id,
                execution_name,
                project["application_url"],
                started_at
            )
        )

        execution_id = cursor.lastrowid
        conn.commit()

        application_url = project["application_url"]

    finally:
        conn.close()

   
    
    # -----------------------------------------------
    # 5. Execute Playwright steps
    # -----------------------------------------------

    try:
        result = execute_playwright_supervised(
            application_url=application_url,
            execution_steps=execution_steps
        )

    except Exception as exc:

        # Preserve execution history if supervisor fails unexpectedly.
        duration_ms = max(
            0,
            int(
                (
                    datetime.now(timezone.utc)
                    - datetime.fromisoformat(started_at)
                ).total_seconds() * 1000
            )
        )

        result = {
            "status": "error",
            "error_message": (
                f"Execution supervisor failed: {type(exc).__name__}"
            ),
            "duration_ms": duration_ms,
            "screenshot_path": None,
            "trace_path": None,
            "evidence_suppressed_for_secrets": False
        }

        
    completed_at = datetime.now(timezone.utc).isoformat(
    timespec="seconds"
    )

    # -----------------------------------------------
    # 6. Save execution result and evidence metadata
    # -----------------------------------------------
    
    result_conn = get_connection()

    try:

        result_conn.execute(
            """
            INSERT INTO execution_results (
                execution_id,
                test_case_id,
                status,
                error_message,
                screenshot_path,
                trace_path,
                duration_ms
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                test_case_id,
                result["status"],
                result["error_message"],
                result["screenshot_path"],
                result["trace_path"],
                result["duration_ms"]
            )
        )

        result_conn.execute(
            """
            UPDATE test_executions
            SET status = ?,
                completed_at = ?
            WHERE id = ?
            """,
            (
                result["status"],
                completed_at,
                execution_id
            )
        )

        result_conn.commit()

    finally:
        result_conn.close()

    return {
        "project_id": project_id,
        "execution_id": execution_id,
        "test_case_id": test_case_id,
        "authorization_id": authorization["id"],
        "status": result["status"],
        "duration_ms": result["duration_ms"],
        "error_message": result["error_message"],
        "screenshot_path": result["screenshot_path"],
        "trace_path": result["trace_path"],
        "evidence_suppressed_for_secrets": (
            result["evidence_suppressed_for_secrets"]
        ),
        "started_at": started_at,
        "completed_at": completed_at,
        "message": "Test execution completed."
    }
