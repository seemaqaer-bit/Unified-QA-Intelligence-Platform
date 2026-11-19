
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from backend.database import get_connection
from backend.services.execution_readiness import assess_test_case_readiness


router = APIRouter(
    prefix="/api/projects/{project_id}/execution-readiness",
    tags=["Execution Readiness"]
)


def get_active_authorization(conn, project):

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

        expires_at_value = authorization["expires_at"]

        if expires_at_value:

            try:
                expires_at = datetime.fromisoformat(expires_at_value)
            except (TypeError, ValueError):
                # Invalid expiry must fail closed, just like an expired authorization.
                expires_at = now

            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)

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
                        "Authorization expired during readiness assessment."
                    )
                )

                continue

        return authorization

    return None


@router.get("/")
def get_execution_readiness(project_id: int):

    with get_connection() as conn:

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

        authorization = get_active_authorization(conn, project)

        authorization_confirmed = authorization is not None

        rows = conn.execute(
            """
            SELECT
                tc.*,
                er.requirement_key
            FROM test_cases tc
            LEFT JOIN extracted_requirements er
                ON tc.requirement_id = er.id
            WHERE tc.project_id = ?
            ORDER BY tc.id
            """,
            (project_id,)
        ).fetchall()

        results = []

        for row in rows:

            test_case = dict(row)

            assessment = assess_test_case_readiness(
                test_case=test_case,
                application_url=project["application_url"],
                environment=project["environment"],
                authorization_confirmed=authorization_confirmed
            )

            results.append(assessment)

        ready_count = sum(
            1 for item in results if item["ready"]
        )

        return {
            "project_id": project_id,
            "project_name": project["name"],
            "application_url": project["application_url"],
            "environment": project["environment"],
            "authorization_confirmed": authorization_confirmed,
            "authorization_id": (
                authorization["id"] if authorization else None
            ),
            "authorization_scope": (
                authorization["authorization_scope"]
                if authorization else None
            ),
            "total_test_cases": len(results),
            "ready_count": ready_count,
            "blocked_count": len(results) - ready_count,
            "test_cases": results,
            "message": "Execution readiness assessment completed."
        }
