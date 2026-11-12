
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from rtm_mapping_review_service import (
    create_rtm_mapping_review,
    get_rtm_mapping_review_history
)


router = APIRouter(
    prefix="/api/rtm-mapping-reviews",
    tags=["RTM Mapping Reviews"]
)


class RTMMappingReviewRequest(BaseModel):
    decision: Literal["confirmed", "needs_correction"]

    reviewed_by: str = Field(min_length=1)

    reviewer_comments: Optional[str] = None


@router.post("/{mapping_id}", status_code=201)
def submit_rtm_mapping_review(
    mapping_id: int,
    request: RTMMappingReviewRequest
):
    try:
        return create_rtm_mapping_review(
            mapping_id=mapping_id,
            decision=request.decision,
            reviewed_by=request.reviewed_by,
            reviewer_comments=request.reviewer_comments
        )

    except ValueError as exc:
        message = str(exc)

        if message == "RTM mapping not found.":
            raise HTTPException(
                status_code=404,
                detail=message
            )

        raise HTTPException(
            status_code=400,
            detail=message
        )


@router.get("/{mapping_id}")
def get_rtm_mapping_reviews(mapping_id: int):
    try:
        return {
            "mapping_id": mapping_id,
            "reviews": get_rtm_mapping_review_history(mapping_id)
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc)
        )
