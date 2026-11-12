
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from project_registry import get_project
from database import get_connection

from requirement_rtm_import_service import (
    import_approved_item,
    ImportNotFoundError,
    ImportConflictError,
    ImportValidationError,
)


router = APIRouter(
    prefix="/api/requirement-rtm-import",
    tags=["Requirement RTM Import"],
)


def _validate_project(project_id):
    project = get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found.",
        )

    return project


def _handle_import_error(exc):
    if isinstance(exc, ImportNotFoundError):
        status_code = 404
    elif isinstance(exc, ImportConflictError):
        status_code = 409
    elif isinstance(exc, ImportValidationError):
        status_code = 400
    else:
        status_code = 500

    raise HTTPException(
        status_code=status_code,
        detail=str(exc),
    )


@router.post("/{project_id}/items/{extracted_item_id}")
def import_requirement_item(
    project_id: int,
    extracted_item_id: int,
    imported_by: Optional[str] = Query(default=None, min_length=1),
):
    _validate_project(project_id)

    try:
        result = import_approved_item(
            project_id=project_id,
            extracted_item_id=extracted_item_id,
            imported_by=imported_by,
        )

        return {
            "message": (
                "Requirement item imported successfully."
                if result["status"] == "imported"
                else "Requirement item was already imported."
            ),
            "result": result,
        }

    except (
        ImportNotFoundError,
        ImportConflictError,
        ImportValidationError,
    ) as exc:
        _handle_import_error(exc)


@router.get("/{project_id}")
def get_requirement_import_history(
    project_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    item_type: Optional[str] = None,
):
    _validate_project(project_id)

    conn = get_connection()

    try:
        conditions = ["project_id = ?"]
        params = [project_id]

        if item_type:
            conditions.append("item_type = ?")
            params.append(item_type)

        where_clause = " AND ".join(conditions)

        total = conn.execute(
            f"""
            SELECT COUNT(*)
            FROM requirement_rtm_import_records
            WHERE {where_clause}
            """,
            params,
        ).fetchone()[0]

        rows = conn.execute(
            f"""
            SELECT
                id,
                project_id,
                extracted_item_id,
                review_id,
                document_source_id,
                document_version_id,
                original_item_id,
                item_type,
                destination_table,
                destination_record_id,
                imported_by,
                imported_at
            FROM requirement_rtm_import_records
            WHERE {where_clause}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            params + [limit, offset],
        ).fetchall()

        return {
            "project_id": project_id,
            "total_items": total,
            "limit": limit,
            "offset": offset,
            "items": [dict(row) for row in rows],
        }

    except Exception as exc:
        if "no such table" in str(exc).lower():
            return {
                "project_id": project_id,
                "total_items": 0,
                "limit": limit,
                "offset": offset,
                "items": [],
            }

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve requirement import history.",
        )

    finally:
        conn.close()
