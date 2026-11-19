import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from database import get_connection
import project_registry as registry
from project_understanding import understand_project


router = APIRouter(
    prefix="/api/analysis-workspace",
    tags=["Guided Analysis Workspace"]
)


def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def initialize_analysis_sessions():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analysis_sessions (
                id TEXT PRIMARY KEY,
                project_id INTEGER NOT NULL,
                service_id TEXT NOT NULL,
                status TEXT NOT NULL,
                input_json TEXT NOT NULL DEFAULT '{}',
                result_json TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                FOREIGN KEY(project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_analysis_sessions_project
            ON analysis_sessions(project_id, created_at DESC)
        """)


initialize_analysis_sessions()


class StartAnalysisRequest(BaseModel):
    service_id: str = "project_understanding"


def execute_analysis_session(session_id: str):
    started_at = current_timestamp()

    with get_connection() as conn:
        conn.execute("""
            UPDATE analysis_sessions
            SET status = 'running',
                started_at = ?
            WHERE id = ?
        """, (started_at, session_id))

        row = conn.execute("""
            SELECT *
            FROM analysis_sessions
            WHERE id = ?
        """, (session_id,)).fetchone()

    if row is None:
        return

    try:
        project = registry.get_project(row["project_id"])

        if not project:
            raise ValueError("Registered project no longer exists.")

        if row["service_id"] == "project_understanding":
            result = understand_project(project["root_path"])
        else:
            raise ValueError(
                f"Unsupported analysis service: {row['service_id']}"
            )

        completed_at = current_timestamp()

        with get_connection() as conn:
            conn.execute("""
                UPDATE analysis_sessions
                SET status = 'completed',
                    result_json = ?,
                    completed_at = ?,
                    error_message = NULL
                WHERE id = ?
            """, (
                json.dumps(result, default=str),
                completed_at,
                session_id
            ))

    except Exception as exc:
        completed_at = current_timestamp()

        with get_connection() as conn:
            conn.execute("""
                UPDATE analysis_sessions
                SET status = 'failed',
                    error_message = ?,
                    completed_at = ?
                WHERE id = ?
            """, (
                str(exc),
                completed_at,
                session_id
            ))


@router.get("/services")
def get_analysis_services():
    return {
        "services": [
            {
                "service_id": "project_understanding",
                "name": "Project Understanding",
                "description": (
                    "Analyze project structure, dependencies, "
                    "technology stack, and available services."
                ),
                "status": "ready",
                "requires_input": False
            }
        ]
    }


@router.post(
    "/projects/{project_id}/sessions",
    status_code=202
)
def start_analysis_session(
    project_id: int,
    background_tasks: BackgroundTasks,
    request: StartAnalysisRequest
):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    if request.service_id != "project_understanding":
        raise HTTPException(
            status_code=400,
            detail="Unsupported analysis service."
        )

    session_id = str(uuid4())
    created_at = current_timestamp()

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO analysis_sessions (
                id,
                project_id,
                service_id,
                status,
                input_json,
                created_at
            )
            VALUES (?, ?, ?, 'pending', ?, ?)
        """, (
            session_id,
            project_id,
            request.service_id,
            json.dumps({
                "project_path": project["root_path"]
            }),
            created_at
        ))

    background_tasks.add_task(
        execute_analysis_session,
        session_id
    )

    return {
        "message": "Analysis session created.",
        "session": {
            "id": session_id,
            "project_id": project_id,
            "project_name": project["name"],
            "service_id": request.service_id,
            "status": "pending",
            "created_at": created_at
        }
    }


@router.get("/projects/{project_id}/sessions")
def get_project_analysis_history(project_id: int):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                id,
                project_id,
                service_id,
                status,
                error_message,
                created_at,
                started_at,
                completed_at
            FROM analysis_sessions
            WHERE project_id = ?
            ORDER BY created_at DESC
        """, (project_id,)).fetchall()

    return {
        "project_id": project_id,
        "project_name": project["name"],
        "total": len(rows),
        "sessions": [dict(row) for row in rows]
    }


@router.get("/sessions/{session_id}")
def get_analysis_session(session_id: str):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT
                s.*,
                p.name AS project_name,
                p.root_path
            FROM analysis_sessions s
            JOIN projects p ON p.id = s.project_id
            WHERE s.id = ?
        """, (session_id,)).fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Analysis session not found."
        )

    session = dict(row)

    try:
        session["input"] = json.loads(
            session.pop("input_json") or "{}"
        )
    except (TypeError, json.JSONDecodeError):
        session["input"] = {}

    try:
        result_json = session.pop("result_json")
        session["result"] = (
            json.loads(result_json)
            if result_json
            else None
        )
    except (TypeError, json.JSONDecodeError):
        session["result"] = None

    return {"session": session}
