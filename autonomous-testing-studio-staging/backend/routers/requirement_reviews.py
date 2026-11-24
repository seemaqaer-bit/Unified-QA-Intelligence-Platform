
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import Literal

from backend.database import get_connection
from backend.auth.dependencies import (
    require_csrf,
    require_project_permission,
)
from backend.auth.permissions import Permissions


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/projects/{project_id}/requirements",
    tags=["Requirement Review"],
)


class ReviewDecision(BaseModel):
    decision: Literal["approved", "rejected"] = Field(
        examples=["approved"]
    )
    # Retained for backward compatibility.
    # The server never trusts this value for reviewer identity.
    reviewer: str = Field(
        min_length=2,
        max_length=100,
        examples=["QA Reviewer"],
    )
    comment: str | None = Field(
        default=None,
        max_length=2000,
        examples=["Requirement reviewed and verified."],
    )

    @field_validator("reviewer")
    @classmethod
    def validate_reviewer(cls, value):
        value = value.strip()

        if value.lower() in {"string", "test", "unknown"}:
            raise ValueError("Enter a valid reviewer name")

        return value

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, value):
        if value is not None:
            value = value.strip()

            if value.lower() == "string":
                raise ValueError("Enter a meaningful review comment")

        return value


@router.get("/pending")
def get_pending_requirements(
    project_id: int,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.REQUIREMENT_VIEW)
    ),
):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                r.id,
                r.requirement_key,
                r.title,
                r.description,
                r.priority,
                r.review_status,
                COUNT(ac.id) AS acceptance_criteria_count
            FROM extracted_requirements r
            LEFT JOIN acceptance_criteria ac
                ON ac.requirement_id = r.id
            WHERE r.project_id = ?
              AND r.review_status = 'pending'
            GROUP BY r.id
            ORDER BY r.id
            """,
            (project_id,),
        ).fetchall()

        return {
            "project_id": project_id,
            "pending_count": len(rows),
            "requirements": [dict(row) for row in rows],
        }


@router.post(
    "/{requirement_id}/review",
    dependencies=[
        Depends(require_csrf),
        Depends(
            require_project_permission(
                Permissions.REQUIREMENT_APPROVE
            )
        ),
    ],
)
def review_requirement(
    project_id: int,
    requirement_id: int,
    payload: ReviewDecision,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.REQUIREMENT_APPROVE)
    ),
):
    if payload.decision == "rejected" and not (
        payload.comment and payload.comment.strip()
    ):
        raise HTTPException(
            status_code=422,
            detail="A rejection comment is required",
        )

    reviewer_identity = (
        authorized_user.get("display_name")
        or authorized_user.get("email")
    )

    if not reviewer_identity:
        raise HTTPException(
            status_code=403,
            detail="Authenticated reviewer identity is unavailable.",
        )

    with get_connection() as conn:
        requirement = conn.execute(
            """
            SELECT id, review_status
            FROM extracted_requirements
            WHERE id = ? AND project_id = ?
            """,
            (requirement_id, project_id),
        ).fetchone()

        if requirement is None:
            raise HTTPException(
                status_code=404,
                detail="Requirement not found in this project",
            )

        if requirement["review_status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail="Only pending requirements can be reviewed",
            )

        conn.execute(
            """
            INSERT INTO requirement_reviews (
                requirement_id,
                decision,
                reviewer,
                comment
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                requirement_id,
                payload.decision,
                reviewer_identity,
                payload.comment.strip() if payload.comment else None,
            ),
        )

        conn.execute(
            """
            UPDATE extracted_requirements
            SET review_status = ?
            WHERE id = ?
            """,
            (payload.decision, requirement_id),
        )

        return {
            "requirement_id": requirement_id,
            "review_status": payload.decision,
            "reviewer": reviewer_identity,
            "message": "Requirement review saved successfully",
        }


@router.get("/{requirement_id}/review-history")
def get_requirement_review_history(
    project_id: int,
    requirement_id: int,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.REQUIREMENT_VIEW)
    ),
):
    with get_connection() as conn:
        requirement = conn.execute(
            """
            SELECT id
            FROM extracted_requirements
            WHERE id = ? AND project_id = ?
            """,
            (requirement_id, project_id),
        ).fetchone()

        if requirement is None:
            raise HTTPException(
                status_code=404,
                detail="Requirement not found in this project",
            )

        rows = conn.execute(
            """
            SELECT
                id,
                decision,
                reviewer,
                comment,
                reviewed_at
            FROM requirement_reviews
            WHERE requirement_id = ?
            ORDER BY id DESC
            """,
            (requirement_id,),
        ).fetchall()

        return {
            "requirement_id": requirement_id,
            "history_count": len(rows),
            "history": [dict(row) for row in rows],
        }
