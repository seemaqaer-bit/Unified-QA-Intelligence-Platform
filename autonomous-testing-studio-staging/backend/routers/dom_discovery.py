
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth.dependencies import (
    require_csrf,
    require_project_permission,
)
from backend.auth.permissions import Permissions
from backend.database import get_connection
from backend.routers.test_execution import find_active_authorization
from backend.execution.dom_discovery_supervisor import (
    execute_dom_discovery_supervised,
)


router = APIRouter(
    prefix="/api/projects/{project_id}/dom-discovery",
    tags=["DOM Discovery"],
)


class DOMDiscoveryRequest(BaseModel):
    timeout_ms: int = Field(default=30000, ge=1000, le=30000)


@router.post("", dependencies=[Depends(require_csrf)])
def discover_project_dom(
    project_id: int,
    request: DOMDiscoveryRequest,
    current_user: dict = Depends(
        require_project_permission(Permissions.DOM_DISCOVERY_VIEW)
    ),
):
    conn = get_connection()

    try:
        project = conn.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found.",
            )

        authorization = find_active_authorization(conn, project)

        if authorization is None:
            raise HTTPException(
                status_code=403,
                detail="Active application authorization is required.",
            )

        application_url = project["application_url"]

    finally:
        conn.close()

    result = execute_dom_discovery_supervised(
        application_url=application_url,
        timeout_ms=request.timeout_ms,
    )

    if result.get("status") == "timed_out":
        raise HTTPException(
            status_code=504,
            detail="DOM discovery timed out.",
        )

    if result.get("status") != "success":
        raise HTTPException(
            status_code=500,
            detail="DOM discovery could not be completed.",
        )

    return {
        "project_id": project_id,
        "status": result["status"],
        "discovery": result,
    }
