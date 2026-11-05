from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from project_understanding import understand_project


router = APIRouter(
    prefix="/api/project-understanding",
    tags=["Project Understanding"]
)


class ProjectUnderstandingRequest(BaseModel):
    project_path: str = Field(min_length=1)


@router.post("/analyze")
def analyze_project(request: ProjectUnderstandingRequest):
    try:
        report = understand_project(request.project_path)

        return {
            "message": "Project understanding analysis completed.",
            "report": report
        }

    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Project directory not found."
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Project understanding analysis failed."
        )