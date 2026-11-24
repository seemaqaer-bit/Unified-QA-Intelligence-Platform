from datetime import datetime
from pathlib import Path
import tempfile
from typing import Literal

import json

from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Form,
    Depends,
)

from backend.auth.dependencies import (
    require_csrf,
    require_project_permission,
)
from backend.auth.permissions import Permissions

from pydantic import BaseModel, Field, field_validator

from backend.database import get_connection

from backend.services.javascript_scripts import (
    save_javascript_script,
    get_latest_javascript_script,
    calculate_script_hash,
)

from backend.services.javascript_report_ingestion import (
    import_javascript_report,
    MAX_REPORT_SIZE_BYTES,
)

from backend.reports.playwright_json_parser import (
    InvalidPlaywrightReportError,
)


router = APIRouter(
    prefix="/api/projects/{project_id}/test-cases/{test_case_id}/javascript-scripts",
    tags=["JavaScript Test Scripts"]
)


class JavaScriptScriptRequest(BaseModel):
    script_content: str = Field(min_length=1, max_length=200000)

    @field_validator("script_content")
    @classmethod
    def validate_script(cls, value):
        if not value.strip():
            raise ValueError("JavaScript script cannot be empty.")
        return value


class JavaScriptScriptReview(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=2, max_length=100)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("reviewer")
    @classmethod
    def validate_reviewer(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Reviewer name must contain at least 2 characters.")
        return value

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value):
        return value.strip() if value else None


@router.post("/")
def create_javascript_script(
    project_id: int,
    test_case_id: int,
    payload: JavaScriptScriptRequest
):
    try:
        return save_javascript_script(
            project_id=project_id,
            test_case_id=test_case_id,
            script_content=payload.script_content
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/")
def get_javascript_script(
    project_id: int,
    test_case_id: int
):
    script = get_latest_javascript_script(
        project_id,
        test_case_id
    )

    if script is None:
        raise HTTPException(
            status_code=404,
            detail="No JavaScript script found for this test case."
        )

    return script


@router.post("/{script_id}/review")
def review_javascript_script(
    project_id: int,
    test_case_id: int,
    script_id: int,
    payload: JavaScriptScriptReview
):
    if payload.decision == "rejected" and not payload.comment:
        raise HTTPException(
            status_code=422,
            detail="A comment is required when rejecting a script."
        )

    conn = get_connection()

    try:
        script = conn.execute(
            """
            SELECT *
            FROM javascript_test_scripts
            WHERE id = ?
              AND project_id = ?
              AND test_case_id = ?
            """,
            (script_id, project_id, test_case_id)
        ).fetchone()

        if script is None:
            raise HTTPException(
                status_code=404,
                detail="JavaScript script not found."
            )

        if script["review_status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail="Only pending scripts can be reviewed."
            )

        latest = conn.execute(
            """
            SELECT MAX(version) AS latest_version
            FROM javascript_test_scripts
            WHERE project_id = ?
              AND test_case_id = ?
            """,
            (project_id, test_case_id)
        ).fetchone()

        if script["version"] != latest["latest_version"]:
            raise HTTPException(
                status_code=409,
                detail="Only the latest script version can be reviewed."
            )

        actual_hash = calculate_script_hash(
            script["script_content"]
        )

        if actual_hash != script["content_sha256"]:
            raise HTTPException(
                status_code=409,
                detail="Script integrity verification failed."
            )

        reviewed_at = datetime.utcnow().isoformat(timespec="seconds")

        conn.execute(
            """
            UPDATE javascript_test_scripts
            SET review_status = ?
            WHERE id = ?
            """,
            (payload.decision, script_id)
        )

        conn.execute(
            """
            INSERT INTO javascript_script_reviews (
                script_id,
                decision,
                reviewer,
                comment,
                reviewed_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                script_id,
                payload.decision,
                payload.reviewer,
                payload.comment,
                reviewed_at
            )
        )

        conn.commit()

        return {
            "script_id": script_id,
            "version": script["version"],
            "review_status": payload.decision,
            "reviewer": payload.reviewer,
            "reviewed_at": reviewed_at,
            "message": f"JavaScript script {payload.decision} successfully."
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
@router.post(
    "/{script_id}/import-report",
    dependencies=[
        Depends(require_csrf),
        Depends(
            require_project_permission(
                Permissions.JS_SCRIPT_EXECUTE
            )
        ),
    ],
)
def import_playwright_report(
    project_id: int,
    test_case_id: int,
    script_id: int,
    script_version: int = Form(..., ge=1),
    report_file: UploadFile = File(...),
):
    temp_path = None

    media_type = (
        report_file.content_type or ""
    ).split(";", 1)[0].strip().lower()

    if media_type != "application/json":
        raise HTTPException(
            status_code=415,
            detail="Only application/json reports are supported.",
        )

    try:
        with tempfile.NamedTemporaryFile(
            prefix="ats-js-report-",
            suffix=".json",
            delete=False,
        ) as temp_file:

            temp_path = Path(temp_file.name)
            total_size = 0

            while True:
                chunk = report_file.file.read(64 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_REPORT_SIZE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Report exceeds the 10 MB size limit.",
                    )

                temp_file.write(chunk)

        return import_javascript_report(
            project_id=project_id,
            test_case_id=test_case_id,
            script_id=script_id,
            script_version=script_version,
            report_source_path=temp_path,
        )

    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=400,
            detail="Report must contain valid UTF-8 JSON.",
        )

    except InvalidPlaywrightReportError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )

    finally:
        if temp_path and temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass