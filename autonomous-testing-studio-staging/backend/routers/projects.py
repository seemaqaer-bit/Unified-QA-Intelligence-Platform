
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl
from typing import Optional

from backend.database import get_connection
from backend.auth.dependencies import (
    get_current_user,
    require_csrf,
    require_platform_admin,
    require_project_permission,
)
from backend.auth.permissions import Permissions


router = APIRouter(prefix="/api/projects", tags=["Projects"])


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    application_url: Optional[HttpUrl] = None
    environment: str = Field(default="test", min_length=2, max_length=30)


@router.post(
    "/",
    dependencies=[
        Depends(require_csrf),
        Depends(require_platform_admin),
    ],
)
def create_project(project: ProjectCreate):
    """
    Only authenticated platform administrators can create projects.
    CSRF protection is mandatory.
    No project membership is automatically assigned.
    """

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO projects (name, application_url, environment)
            VALUES (?, ?, ?)
            """,
            (
                project.name,
                str(project.application_url) if project.application_url else None,
                project.environment,
            ),
        )

        project_id = cursor.lastrowid

        row = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        return dict(row)


@router.get("/")
def get_projects(
    current_user: dict = Depends(get_current_user),
):
    """
    Platform Admin:
        Returns all projects.

    Other authenticated users:
        Returns only projects with active membership.
    """

    is_admin = current_user.get("is_platform_admin") is True

    with get_connection() as conn:

        if is_admin:
            rows = conn.execute(
                """
                SELECT *
                FROM projects
                ORDER BY id DESC
                """
            ).fetchall()

        else:
            rows = conn.execute(
                """
                SELECT p.*
                FROM projects p
                INNER JOIN project_memberships pm
                    ON pm.project_id = p.id
                WHERE pm.user_id = ?
                  AND pm.status = 'active'
                ORDER BY p.id DESC
                """,
                (current_user["user_id"],),
            ).fetchall()

        return [dict(row) for row in rows]


@router.get("/{project_id}")
def get_project(
    project_id: int,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.PROJECT_VIEW)
    ),
):
    """
    Platform Admin:
        Can view any existing project.

    Other users:
        Must have active membership and project.view permission.
    """

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
            )

        return dict(row)
