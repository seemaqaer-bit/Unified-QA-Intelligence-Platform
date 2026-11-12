from pydantic import BaseModel
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from project_registry import get_project
from requirement_review_service import (
    list_requirement_reviews,
    count_requirement_reviews,
    get_requirement_review,
    update_requirement_review,
    decide_requirement_review,
)


router = APIRouter(
    prefix="/api/requirement-reviews",
    tags=["Requirement Reviews"]
)


class RequirementReviewUpdate(BaseModel):
    edited_title: Optional[str] = None
    edited_description: Optional[str] = None
    edited_fields: Optional[dict] = None
    reviewer_comments: Optional[str] = None


class RequirementReviewDecision(BaseModel):
    decision: str
    reviewed_by: str
    reviewer_comments: Optional[str] = None


def _validate_project(project_id):
    project = get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )


def _handle_service_error(exc):
    message = str(exc)

    if "not found" in message.lower():
        status_code = 404
    elif "only pending" in message.lower():
        status_code = 409
    else:
        status_code = 400

    raise HTTPException(
        status_code=status_code,
        detail=message
    )


@router.get("/{project_id}")

def get_requirement_reviews(
    project_id: int,
    status: Optional[str] = None,
    item_type: Optional[str] = None,
    version_id: Optional[int] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    _validate_project(project_id)

    try:
        items = list_requirement_reviews(
            project_id=project_id,
            status=status,
            item_type=item_type,
            version_id=version_id,
            limit=limit,
            offset=offset,
        )

        total_items = count_requirement_reviews(
            project_id=project_id,
            status=status,
            item_type=item_type,
            version_id=version_id,
        )

        return {
            "project_id": project_id,
            "total_items": total_items,
            "limit": limit,
            "offset": offset,
            "items": items,
        }

    except ValueError as exc:
        _handle_service_error(exc)



@router.get("/{project_id}/items/{extracted_item_id}")
def get_requirement_review_detail(
    project_id: int,
    extracted_item_id: int,
):
    _validate_project(project_id)

    item = get_requirement_review(
        project_id,
        extracted_item_id
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Requirement review item not found."
        )

    return item


@router.put("/{project_id}/items/{extracted_item_id}")
def edit_requirement_review(
    project_id: int,
    extracted_item_id: int,
    payload: RequirementReviewUpdate,
):
    _validate_project(project_id)

    try:
        updated_item = update_requirement_review(
            project_id=project_id,
            extracted_item_id=extracted_item_id,
            **payload.dict(exclude_unset=True)
        )

        return {
            "message": "Requirement review updated successfully.",
            "item": updated_item,
        }

    except ValueError as exc:
        _handle_service_error(exc)


@router.post(
    "/{project_id}/items/{extracted_item_id}/decision"
)
def submit_requirement_review_decision(
    project_id: int,
    extracted_item_id: int,
    payload: RequirementReviewDecision,
):
    _validate_project(project_id)

    try:
        result = decide_requirement_review(
            project_id=project_id,
            extracted_item_id=extracted_item_id,
            decision=payload.decision,
            reviewed_by=payload.reviewed_by,
            reviewer_comments=payload.reviewer_comments,
        )

        return {
            "message": (
                f"Requirement {payload.decision} successfully."
            ),
            "item": result,
        }

    except ValueError as exc:
        _handle_service_error(exc)
