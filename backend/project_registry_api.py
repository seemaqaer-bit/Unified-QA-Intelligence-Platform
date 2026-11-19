
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import project_registry as registry
from project_scanner import scan_project
from project_understanding import understand_project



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

@router.get("/{project_id}")
def get_project_details(project_id: int):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    return {
        "project": project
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


@router.post("/{project_id}/understand")
def run_project_understanding(project_id: int):
    project = registry.get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    try:
        # Step 1: Scan project only once
        scan_report = scan_project(project["root_path"])

        # Step 2: Save scan report
        saved_scan = registry.save_project_scan(
            project_id=project_id,
            scan_report=scan_report,
            scan_status="completed"
        )

        # Step 3: Reuse the same scan report
        understanding_report = understand_project(
            project["root_path"],
            scan_report=scan_report
        )

        # Step 4: Save understanding report
        saved_understanding = registry.save_project_understanding(
            project_id=project_id,
            scan_id=saved_scan["id"],
            report=understanding_report,
            analysis_status="completed"
        )

        return {
            "message": "Project scan and understanding completed successfully.",
            "project": {
                "id": project["id"],
                "name": project["name"],
                "root_path": project["root_path"]
            },
            "scan": saved_scan,
            "understanding": saved_understanding,
            "report": understanding_report
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Project understanding failed: {str(exc)}"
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

@router.get("/scans/compare")
def compare_saved_project_scans(
    baseline_scan_id: int,
    target_scan_id: int
):
    try:
        return registry.compare_project_scans(
            baseline_scan_id=baseline_scan_id,
            target_scan_id=target_scan_id
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc)
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

@router.get("/scans/{scan_id}")
def get_complete_scan_report(scan_id: int):
    scan = registry.get_project_scan(scan_id)

    if not scan:
        raise HTTPException(
            status_code=404,
            detail="Scan record not found."
        )

    return scan
