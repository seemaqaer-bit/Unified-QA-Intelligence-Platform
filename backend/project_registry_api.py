
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import project_registry as registry
from project_scanner import scan_project


router = APIRouter(
    prefix="/api/projects",
    tags=["Project Registry"]
)


class ProjectRegisterRequest(BaseModel):
    project_path: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.post("", status_code=201)
def register_new_project(request: ProjectRegisterRequest):
    try:
        return registry.register_project(
            request.project_path,
            metadata=request.metadata
        )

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

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Project is already registered."
        )


@router.get("")
def get_registered_projects():
    return {
        "total": len(registry.list_projects()),
        "projects": registry.list_projects()
    }


@router.post("/{project_id}/scan")
def run_project_scan(project_id: int):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    try:
        report = scan_project(project["root_path"])

        saved_scan = registry.save_project_scan(
            project_id=project_id,
            scan_report=report,
            scan_status="completed"
        )

        return {
            "message": "Project scan completed successfully.",
            "scan": saved_scan,
            "report": report
        }

    except Exception:
        try:
            registry.save_project_scan(
                project_id=project_id,
                scan_report={"error": "Project scan failed."},
                scan_status="failed"
            )
        except Exception:
            pass

        raise HTTPException(
            status_code=500,
            detail="Project scan failed."
        )


@router.get("/{project_id}/scans")
def get_project_scan_history(project_id: int):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    scans = registry.list_project_scans(project_id)

    return {
        "project_id": project_id,
        "total_scans": len(scans),
        "scans": scans
    }


@router.get("/scans/{scan_id}")
def get_complete_scan_report(scan_id: int):
    scan = registry.get_project_scan(scan_id)

    if not scan:
        raise HTTPException(
            status_code=404,
            detail="Scan record not found."
        )

    return scan
