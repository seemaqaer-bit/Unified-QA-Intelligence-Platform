
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend.database import get_connection


router = APIRouter(
    prefix="/api/projects/{project_id}/authorizations",
    tags=["Project Test Authorization"]
)


class CreateAuthorization(BaseModel):
    authorized_by: str = Field(min_length=2, max_length=100)
    authorization_scope: str = Field(min_length=10, max_length=2000)
    expires_at: datetime | None = None

    @field_validator("authorized_by")
    @classmethod
    def validate_authorized_by(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Authorized person name is required.")
        return value

    @field_validator("authorization_scope")
    @classmethod
    def validate_scope(cls, value):
        value = value.strip()
        if len(value) < 10:
            raise ValueError("A meaningful testing scope is required.")
        return value

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value):
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(
                    "Expiry must include a timezone, for example +05:30."
                )

            value = value.astimezone(timezone.utc)

            if value <= datetime.now(timezone.utc):
                raise ValueError("Expiry must be in the future.")

        return value


class ActivateAuthorization(BaseModel):
    actor: str = Field(min_length=2, max_length=100)
    confirm_authorization: bool = False
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("actor")
    @classmethod
    def validate_actor(cls, value):
        return value.strip()


class RevokeAuthorization(BaseModel):
    actor: str = Field(min_length=2, max_length=100)
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("actor")
    @classmethod
    def validate_actor(cls, value):
        return value.strip()

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value):
        return value.strip()


def expire_authorization_if_needed(conn, authorization):

    if authorization["status"] not in ("pending", "active"):
        return False

    expiry = authorization["expires_at"]

    if not expiry:
        return False

    expires_at = datetime.fromisoformat(expiry)

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) < expires_at:
        return False

    conn.execute(
        """
        UPDATE project_test_authorizations
        SET status = 'expired'
        WHERE id = ?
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
        VALUES (?, 'expired', 'system', 'Authorization expired.')
        """,
        (authorization["id"],)
    )

    return True


def validate_project_environment(project):

    if project["environment"] not in ("test", "staging"):
        raise HTTPException(
            status_code=409,
            detail="Authorization is allowed only for test or staging projects."
        )

    parsed = urlparse(project["application_url"] or "")

    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise HTTPException(
            status_code=422,
            detail="Project must have a valid HTTP or HTTPS application URL."
        )


@router.post("/")
def create_authorization_request(
    project_id: int,
    payload: CreateAuthorization
):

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

        validate_project_environment(project)

        expiry = (
            payload.expires_at.isoformat(timespec="seconds")
            if payload.expires_at else None
        )

        cursor = conn.execute(
            """
            INSERT INTO project_test_authorizations (
                project_id,
                application_url,
                environment,
                authorized_by,
                authorization_scope,
                status,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                project_id,
                project["application_url"],
                project["environment"],
                payload.authorized_by,
                payload.authorization_scope,
                expiry
            )
        )

        authorization_id = cursor.lastrowid

        return {
            "authorization_id": authorization_id,
            "project_id": project_id,
            "application_url": project["application_url"],
            "environment": project["environment"],
            "authorized_by": payload.authorized_by,
            "status": "pending",
            "expires_at": expiry,
            "message": (
                "Authorization request created. "
                "Explicit activation is required before testing."
            )
        }


@router.get("/")
def list_authorizations(project_id: int):

    with get_connection() as conn:

        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found."
            )

        rows = conn.execute(
            """
            SELECT *
            FROM project_test_authorizations
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,)
        ).fetchall()

        for row in rows:
            expire_authorization_if_needed(conn, row)

        updated_rows = conn.execute(
            """
            SELECT *
            FROM project_test_authorizations
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,)
        ).fetchall()

        return {
            "project_id": project_id,
            "count": len(updated_rows),
            "authorizations": [
                dict(row) for row in updated_rows
            ]
        }


@router.post("/{authorization_id}/activate")
def activate_authorization(
    project_id: int,
    authorization_id: int,
    payload: ActivateAuthorization
):

    if not payload.confirm_authorization:
        raise HTTPException(
            status_code=422,
            detail="Explicit authorization confirmation is required."
        )

    with get_connection() as conn:

        authorization = conn.execute(
            """
            SELECT *
            FROM project_test_authorizations
            WHERE id = ? AND project_id = ?
            """,
            (authorization_id, project_id)
        ).fetchone()

        if authorization is None:
            raise HTTPException(
                status_code=404,
                detail="Authorization record not found."
            )

        if expire_authorization_if_needed(conn, authorization):
            return {
                "authorization_id": authorization_id,
                "status": "expired",
                "message": "Authorization has expired and cannot be activated."
            }

        if authorization["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail="Only pending authorization records can be activated."
            )

        if payload.actor.casefold() != authorization["authorized_by"].casefold():
            raise HTTPException(
                status_code=403,
                detail="Activation must be confirmed by the recorded authorizing person."
            )

        other_active = conn.execute(
            """
            SELECT *
            FROM project_test_authorizations
            WHERE project_id = ?
              AND application_url = ?
              AND environment = ?
              AND status = 'active'
            """,
            (
                project_id,
                authorization["application_url"],
                authorization["environment"]
            )
        ).fetchall()

        for row in other_active:
            expire_authorization_if_needed(conn, row)

        other_active = conn.execute(
            """
            SELECT id
            FROM project_test_authorizations
            WHERE project_id = ?
              AND application_url = ?
              AND environment = ?
              AND status = 'active'
            """,
            (
                project_id,
                authorization["application_url"],
                authorization["environment"]
            )
        ).fetchone()

        if other_active:
            raise HTTPException(
                status_code=409,
                detail="An active authorization already exists for this project environment."
            )

        authorized_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

        conn.execute(
            """
            UPDATE project_test_authorizations
            SET status = 'active',
                authorized_at = ?
            WHERE id = ?
            """,
            (authorized_at, authorization_id)
        )

        conn.execute(
            """
            INSERT INTO project_authorization_events (
                authorization_id,
                event_type,
                actor,
                comment
            )
            VALUES (?, 'activated', ?, ?)
            """,
            (
                authorization_id,
                payload.actor,
                payload.comment
            )
        )

        return {
            "authorization_id": authorization_id,
            "status": "active",
            "authorized_by": payload.actor,
            "authorized_at": authorized_at,
            "message": "Authorization activated successfully."
        }


@router.post("/{authorization_id}/revoke")
def revoke_authorization(
    project_id: int,
    authorization_id: int,
    payload: RevokeAuthorization
):

    with get_connection() as conn:

        authorization = conn.execute(
            """
            SELECT *
            FROM project_test_authorizations
            WHERE id = ? AND project_id = ?
            """,
            (authorization_id, project_id)
        ).fetchone()

        if authorization is None:
            raise HTTPException(
                status_code=404,
                detail="Authorization record not found."
            )

        if expire_authorization_if_needed(conn, authorization):
            return {
                "authorization_id": authorization_id,
                "status": "expired",
                "message": "Authorization has already expired."
            }

        if authorization["status"] != "active":
            raise HTTPException(
                status_code=409,
                detail="Only active authorization records can be revoked."
            )

        if payload.actor.casefold() != authorization["authorized_by"].casefold():
            raise HTTPException(
                status_code=403,
                detail="Revocation must be performed by the recorded authorizing person."
            )

        revoked_at = datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        )

        conn.execute(
            """
            UPDATE project_test_authorizations
            SET status = 'revoked',
                revoked_at = ?,
                revoked_by = ?,
                revocation_reason = ?
            WHERE id = ?
            """,
            (
                revoked_at,
                payload.actor,
                payload.reason,
                authorization_id
            )
        )

        conn.execute(
            """
            INSERT INTO project_authorization_events (
                authorization_id,
                event_type,
                actor,
                comment
            )
            VALUES (?, 'revoked', ?, ?)
            """,
            (
                authorization_id,
                payload.actor,
                payload.reason
            )
        )

        return {
            "authorization_id": authorization_id,
            "status": "revoked",
            "revoked_by": payload.actor,
            "revoked_at": revoked_at,
            "message": "Authorization revoked successfully."
        }


@router.get("/{authorization_id}/history")
def get_authorization_history(
    project_id: int,
    authorization_id: int
):

    with get_connection() as conn:

        authorization = conn.execute(
            """
            SELECT id
            FROM project_test_authorizations
            WHERE id = ? AND project_id = ?
            """,
            (authorization_id, project_id)
        ).fetchone()

        if authorization is None:
            raise HTTPException(
                status_code=404,
                detail="Authorization record not found."
            )

        rows = conn.execute(
            """
            SELECT *
            FROM project_authorization_events
            WHERE authorization_id = ?
            ORDER BY id DESC
            """,
            (authorization_id,)
        ).fetchall()

        return {
            "authorization_id": authorization_id,
            "count": len(rows),
            "history": [dict(row) for row in rows]
        }
