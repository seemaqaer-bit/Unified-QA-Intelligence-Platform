
import os
from pathlib import Path
from uuid import uuid4
import logging

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)

from backend.database import get_connection
from backend.auth.dependencies import (
    require_csrf,
    require_project_permission,
)
from backend.auth.permissions import Permissions
from backend.services.document_extractor import (
    extract_text,
    SUPPORTED_EXTENSIONS,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/projects/{project_id}/documents",
    tags=["Requirement Documents"],
)

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = Path(os.environ.get("ATS_UPLOADS_DIR") or (BASE_DIR / "uploads")).expanduser().resolve()

MAX_FILE_SIZE = 20 * 1024 * 1024


@router.post(
    "/upload",
    dependencies=[Depends(require_csrf)],
)
async def upload_document(
    project_id: int,
    file: UploadFile = File(...),
    authorized_user: dict = Depends(
        require_project_permission(Permissions.DOCUMENT_UPLOAD)
    ),
):
    original_name = Path(file.filename or "").name
    extension = Path(original_name).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, DOCX and TXT files are supported",
        )

    with get_connection() as conn:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    project_upload_dir = UPLOAD_DIR / str(project_id)
    project_upload_dir.mkdir(parents=True, exist_ok=True)

    stored_name = f"{uuid4().hex}{extension}"
    file_path = project_upload_dir / stored_name

    total_size = 0

    try:
        with file_path.open("xb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Maximum document size is 20 MB",
                    )

                destination.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Uploaded document is empty",
            )

        extracted_text = extract_text(str(file_path))

        with get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO requirement_documents (
                    project_id,
                    file_name,
                    file_type,
                    file_path,
                    extracted_text,
                    processing_status
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    original_name,
                    extension.lstrip("."),
                    str(file_path),
                    extracted_text,
                    "processed",
                ),
            )

            document_id = cursor.lastrowid

            row = conn.execute(
                """
                SELECT
                    id,
                    project_id,
                    file_name,
                    file_type,
                    processing_status,
                    created_at
                FROM requirement_documents
                WHERE id = ?
                """,
                (document_id,),
            ).fetchone()

            return {
                **dict(row),
                "extracted_character_count": len(extracted_text),
                "message": (
                    "Document uploaded and text extracted successfully"
                ),
            }

    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise

    except Exception:
        logger.exception(
            "Document processing failed for project_id=%s",
            project_id,
        )

        file_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=422,
            detail="Document processing failed.",
        )

    finally:
        await file.close()


@router.get("/")
def get_project_documents(
    project_id: int,
    authorized_user: dict = Depends(
        require_project_permission(Permissions.DOCUMENT_VIEW)
    ),
):
    with get_connection() as conn:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
            )

        rows = conn.execute(
            """
            SELECT
                id,
                project_id,
                file_name,
                file_type,
                processing_status,
                created_at
            FROM requirement_documents
            WHERE project_id = ?
            ORDER BY id DESC
            """,
            (project_id,),
        ).fetchall()

        return {
            "project_id": project_id,
            "total_documents": len(rows),
            "documents": [dict(row) for row in rows],
        }

