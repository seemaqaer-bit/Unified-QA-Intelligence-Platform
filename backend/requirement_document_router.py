
import json
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile

from database import get_connection
from project_registry import get_project
from requirement_document_service import ingest_requirement_documents


router = APIRouter(
    prefix="/api/requirement-documents",
    tags=["Requirement Documents"]
)

MAX_UPLOAD_SIZE = 2 * 1024 * 1024


def _parse_json(value, fallback):
    try:
        return json.loads(value) if value else fallback
    except (TypeError, json.JSONDecodeError):
        return fallback


def _get_project_root(project):
    root = Path(project["root_path"]).resolve()

    if not root.exists() or not root.is_dir():
        raise HTTPException(
            status_code=400,
            detail="Registered project directory is unavailable."
        )

    return root


@router.post("/upload/{project_id}", status_code=201)
async def upload_requirement_document(
    project_id: int,
    file: UploadFile = File(...)
):
    project = get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    raw_filename = (file.filename or "").replace("\\", "/")
    filename = raw_filename.split("/")[-1].strip()

    if not filename or not filename.lower().endswith(".md"):
        raise HTTPException(
            status_code=400,
            detail="Only Markdown (.md) documents are supported."
        )

    filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    filename = filename.strip("._")

    if not filename or not filename.lower().endswith(".md"):
        raise HTTPException(
            status_code=400,
            detail="Invalid Markdown filename."
        )

    content = await file.read(MAX_UPLOAD_SIZE + 1)
    await file.close()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded document is empty."
        )

    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Document exceeds the 2 MB upload limit."
        )

    try:
        decoded_content = content.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Document must use UTF-8 encoding."
        )

    if "\x00" in decoded_content:
        raise HTTPException(
            status_code=400,
            detail="Document contains invalid binary content."
        )

    project_root = _get_project_root(project)

    upload_dir = (
        project_root / ".qa-platform" / "requirement-documents"
    ).resolve()

    try:
        upload_dir.relative_to(project_root)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid document storage location."
        )

    upload_dir.mkdir(parents=True, exist_ok=True)

    destination = (upload_dir / filename).resolve()

    try:
        destination.relative_to(upload_dir)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid document filename."
        )

    previous_content = (
        destination.read_bytes()
        if destination.exists()
        else None
    )

    temporary_file = upload_dir / f".upload-{uuid4().hex}.tmp"

    try:
        temporary_file.write_bytes(content)
        temporary_file.replace(destination)

        result = ingest_requirement_documents(
            project_id=project_id,
            file_paths=[str(destination)]
        )

        return {
            "message": "Requirement document uploaded and processed successfully.",
            "upload": {
                "file_name": filename,
                "size_bytes": len(content)
            },
            "ingestion": result
        }

    except Exception as exc:
        if previous_content is None:
            destination.unlink(missing_ok=True)
        else:
            destination.write_bytes(previous_content)

        raise HTTPException(
            status_code=400,
            detail=f"Document ingestion failed: {str(exc)}"
        )

    finally:
        temporary_file.unlink(missing_ok=True)


@router.get("/{project_id}")
def get_requirement_documents(project_id: int):
    project = get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                s.id AS source_id,
                s.project_id,
                s.file_name,
                s.relative_path,
                s.document_format,
                s.status AS source_status,
                s.first_seen_at,
                s.last_seen_at,
                v.id AS version_id,
                v.content_sha256,
                v.parser_version,
                v.line_count,
                v.extraction_status,
                v.extraction_summary_json,
                v.warnings_json,
                v.extracted_at
            FROM requirement_document_sources s
            LEFT JOIN requirement_document_versions v
                ON v.document_source_id = s.id
            WHERE s.project_id = ?
            ORDER BY s.id DESC, v.id DESC
            """,
            (project_id,)
        ).fetchall()

    documents = []

    for row in rows:
        item = dict(row)
        item["extraction_summary"] = _parse_json(
            item.pop("extraction_summary_json"),
            {}
        )
        item["warnings"] = _parse_json(
            item.pop("warnings_json"),
            []
        )
        documents.append(item)

    return {
        "project_id": project_id,
        "total_versions": len([
            item for item in documents
            if item["version_id"] is not None
        ]),
        "documents": documents
    }


@router.get("/{project_id}/versions/{version_id}/items")
def get_extracted_requirement_items(
    project_id: int,
    version_id: int
):
    project = get_project(project_id)

    if not project:
        raise HTTPException(
            status_code=404,
            detail="Registered project not found."
        )

    with get_connection() as conn:
        version = conn.execute(
            """
            SELECT
                v.id,
                v.document_source_id,
                v.extraction_status,
                s.project_id,
                s.file_name,
                s.relative_path
            FROM requirement_document_versions v
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE v.id = ?
              AND s.project_id = ?
            """,
            (version_id, project_id)
        ).fetchone()

        if version is None:
            raise HTTPException(
                status_code=404,
                detail="Document version not found for this project."
            )

        item_rows = conn.execute(
            """
            SELECT *
            FROM requirement_extracted_items
            WHERE document_version_id = ?
            ORDER BY item_order, id
            """,
            (version_id,)
        ).fetchall()

        traceability_rows = conn.execute(
            """
            SELECT *
            FROM requirement_document_traceability
            WHERE document_version_id = ?
            ORDER BY id
            """,
            (version_id,)
        ).fetchall()

    items = []

    for row in item_rows:
        item = dict(row)
        item["fields"] = _parse_json(
            item.pop("fields_json"),
            {}
        )
        items.append(item)

    traceability = []

    for row in traceability_rows:
        reference = dict(row)
        reference["row_data"] = _parse_json(
            reference.pop("row_data_json"),
            {}
        )
        traceability.append(reference)

    return {
        "project_id": project_id,
        "document": {
            "version_id": version["id"],
            "file_name": version["file_name"],
            "relative_path": version["relative_path"],
            "extraction_status": version["extraction_status"]
        },
        "total_items": len(items),
        "items": items,
        "total_traceability_rows": len(traceability),
        "traceability": traceability
    }
