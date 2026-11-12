
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import project_workflow as workflow_engine


router = APIRouter(
    prefix="/api/project-workflows",
    tags=["Project Workflow"]
)


class CreateWorkflowRequest(BaseModel):
    project_path: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.post("", status_code=201)
def create_project_workflow(request: CreateWorkflowRequest):
    try:
        workflow = workflow_engine.create_workflow(
            project_path=request.project_path,
            metadata=request.metadata
        )

        return {
            "message": "Project workflow created successfully.",
            "workflow": workflow
        }

    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{workflow_id}/start")
def start_project_workflow(workflow_id: str):
    try:
        workflow = workflow_engine.run_workflow(workflow_id)

        return {
            "message": "Project workflow execution finished.",
            "workflow": workflow
        }

    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/{workflow_id}")
def get_project_workflow(workflow_id: str):
    workflow = workflow_engine.get_workflow(workflow_id)

    if not workflow:
        raise HTTPException(
            status_code=404,
            detail="Workflow not found."
        )

    return workflow


@router.get("/{workflow_id}/steps")
def get_project_workflow_steps(workflow_id: str):
    workflow = workflow_engine.get_workflow(workflow_id)

    if not workflow:
        raise HTTPException(
            status_code=404,
            detail="Workflow not found."
        )

    return {
        "workflow_id": workflow_id,
        "steps": workflow.get("steps", [])
    }


@router.post("/{workflow_id}/resume")
def resume_project_workflow(workflow_id: str):
    try:
        workflow = workflow_engine.resume_workflow(workflow_id)

        return {
            "message": "Workflow resume operation finished.",
            "workflow": workflow
        }

    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
