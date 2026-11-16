from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, HttpUrl
from typing import Optional

from backend.database import get_connection

router = APIRouter(prefix="/api/projects", tags=["Projects"])


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    application_url: Optional[HttpUrl] = None
    environment: str = Field(default="test", min_length=2, max_length=30)


@router.post("/")
def create_project(project: ProjectCreate):

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO projects (name, application_url, environment)
            VALUES (?, ?, ?)
            """,
            (
                project.name,
                str(project.application_url) if project.application_url else None,
                project.environment
            )
        )

        project_id = cursor.lastrowid

        row = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        return dict(row)


@router.get("/")
def get_projects():

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY id DESC"
        ).fetchall()

        return [dict(row) for row in rows]


@router.get("/{project_id}")
def get_project(project_id: int):

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found"
            )

        return dict(row)

