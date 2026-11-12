
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from database import get_connection
from requirement_document_loader import load_requirement_documents


PARSER_VERSION = "1.1.0"

REQUIREMENT_ID_PATTERN = re.compile(
    r"^(BO|FR|NFR|BR|US)-\d{2,}$",
    re.IGNORECASE,
)

TEST_CASE_ID_PATTERN = re.compile(
    r"^(UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT)-\d{2,}$",
    re.IGNORECASE,
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


def _validate_document_path(file_path, project_root):
    path = Path(file_path).resolve()
    root = Path(project_root).resolve()

    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Document not found: {path}")

    if path.suffix.lower() != ".md":
        raise ValueError(f"Unsupported document format: {path}")

    try:
        relative_path = path.relative_to(root).as_posix()
    except ValueError:
        raise ValueError(
            f"Document must be inside the registered project: {path}"
        )

    return path, relative_path


def _validate_loaded_document(document, relative_path):
    metadata = document.get("document", {})

    required = [
        "content_sha256",
        "path_identity",
        "line_count",
        "file_name",
    ]

    missing = [key for key in required if metadata.get(key) is None]

    if missing:
        raise ValueError(
            f"Document metadata missing required fields: {missing}"
        )

    expected_path_hash = hashlib.sha256(
        relative_path.lower().encode("utf-8")
    ).hexdigest()

    if metadata["path_identity"] != expected_path_hash:
        raise ValueError(
            f"Document path identity mismatch: {relative_path}"
        )

    if len(metadata["content_sha256"]) != 64:
        raise ValueError("Invalid document content SHA-256.")

    if len(metadata["path_identity"]) != 64:
        raise ValueError("Invalid document path identity SHA-256.")


def _get_reference_values(traceability):
    referenced_ids = traceability.get("referenced_ids", [])

    requirement_ids = []
    test_case_ids = []

    for value in referenced_ids:
        value = str(value).strip()

        if REQUIREMENT_ID_PATTERN.fullmatch(value):
            requirement_ids.append(value)

        elif TEST_CASE_ID_PATTERN.fullmatch(value):
            test_case_ids.append(value)

    return (
        ", ".join(requirement_ids) or None,
        None,  # Acceptance criteria classification is not yet established.
        ", ".join(test_case_ids) or None,
    )


def _save_document_source(conn, project_id, metadata, now):
    existing = conn.execute(
        """
        SELECT id
        FROM requirement_document_sources
        WHERE project_id = ?
          AND path_identity_sha256 = ?
        """,
        (project_id, metadata["path_identity"]),
    ).fetchone()

    if existing:
        source_id = existing["id"]

        conn.execute(
            """
            UPDATE requirement_document_sources
            SET relative_path = ?,
                file_name = ?,
                document_format = ?,
                status = 'active',
                last_seen_at = ?
            WHERE id = ?
            """,
            (
                metadata["relative_path"],
                metadata["file_name"],
                "markdown",
                now,
                source_id,
            ),
        )

        return source_id, False

    cursor = conn.execute(
        """
        INSERT INTO requirement_document_sources (
            project_id,
            relative_path,
            path_identity_sha256,
            file_name,
            document_format,
            status,
            first_seen_at,
            last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
        """,
        (
            project_id,
            metadata["relative_path"],
            metadata["path_identity"],
            metadata["file_name"],
            "markdown",
            now,
            now,
        ),
    )

    return cursor.lastrowid, True


def _find_existing_version(conn, source_id, content_hash):
    return conn.execute(
        """
        SELECT id
        FROM requirement_document_versions
        WHERE document_source_id = ?
          AND content_sha256 = ?
          AND parser_version = ?
        """,
        (source_id, content_hash, PARSER_VERSION),
    ).fetchone()


def _save_extracted_items(conn, version_id, items):
    for index, item in enumerate(items, start=1):
        source_line = item.get("source_line")

        if source_line is not None:
            source_line = int(source_line)

        fields = item.get("fields") or {}

        conn.execute(
            """
            INSERT INTO requirement_extracted_items (
                document_version_id,
                item_type,
                original_item_id,
                title,
                description,
                section,
                source_line_start,
                source_line_end,
                source_evidence,
                fields_json,
                item_order
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                item["item_type"],
                item.get("original_id"),
                fields.get("title") or fields.get("name"),
                item.get("description"),
                item.get("section"),
                source_line,
                source_line,
                item.get("source_evidence"),
                _json(fields),
                index,
            ),
        )


def _save_traceability(conn, version_id, references):
    for reference in references:
        requirement_ref, acceptance_ref, test_case_ref = (
            _get_reference_values(reference)
        )

        source_line = reference.get("source_line")

        if source_line is not None:
            source_line = int(source_line)

        conn.execute(
            """
            INSERT INTO requirement_document_traceability (
                document_version_id,
                source_line_start,
                source_line_end,
                row_data_json,
                requirement_reference,
                acceptance_criteria_reference,
                test_case_reference
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                source_line,
                source_line,
                _json(reference),
                requirement_ref,
                acceptance_ref,
                test_case_ref,
            ),
        )


def _save_document_version(conn, source_id, document):
    metadata = document["document"]
    summary = document["summary"]
    now = _now()

    cursor = conn.execute(
        """
        INSERT INTO requirement_document_versions (
            document_source_id,
            content_sha256,
            parser_version,
            line_count,
            extraction_status,
            extraction_summary_json,
            warnings_json,
            extracted_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_id,
            metadata["content_sha256"],
            PARSER_VERSION,
            metadata["line_count"],
            (
                "completed_with_warnings"
                if document.get("warnings")
                else "completed"
            ),
            _json(summary),
            _json(document.get("warnings", [])),
            now,
        ),
    )

    version_id = cursor.lastrowid

    _save_extracted_items(
        conn,
        version_id,
        document.get("extracted_items", []),
    )

    _save_traceability(
        conn,
        version_id,
        document.get("traceability_references", []),
    )

    return version_id


def ingest_requirement_documents(project_id, file_paths):
    """
    Extract and persist Markdown requirement documents.

    - Requires an existing registered project.
    - Preserves previous document versions.
    - Does not write to existing RTM tables.
    - Repeated ingestion of unchanged content is idempotent.
    - All documents in this call are persisted in one transaction.
    """

    if not isinstance(project_id, int) or project_id <= 0:
        raise ValueError("A valid positive project_id is required.")

    if not file_paths:
        raise ValueError("At least one document path is required.")

    with get_connection() as conn:
        project = conn.execute(
            """
            SELECT id, root_path
            FROM projects
            WHERE id = ?
            """,
            (project_id,),
        ).fetchone()

    if not project:
        raise ValueError(f"Project not found: {project_id}")

    project_root = Path(project["root_path"]).resolve()

    validated_paths = []
    expected_paths = {}

    for file_path in file_paths:
        path, relative_path = _validate_document_path(
            file_path,
            project_root,
        )

        validated_paths.append(path)
        expected_paths[str(path)] = relative_path

    loaded = load_requirement_documents(
        validated_paths,
        project_root=project_root,
    )

    documents = loaded["documents"]

    for document in documents:
        relative_path = document["document"]["relative_path"]

        _validate_loaded_document(
            document,
            relative_path,
        )

        if relative_path not in expected_paths.values():
            raise ValueError(
                f"Unexpected document path returned by loader: {relative_path}"
            )

    results = []
    now = _now()

    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")

        for document in documents:
            metadata = document["document"]

            source_id, source_created = _save_document_source(
                conn,
                project_id,
                metadata,
                now,
            )

            existing_version = _find_existing_version(
                conn,
                source_id,
                metadata["content_sha256"],
            )

            if existing_version:
                results.append({
                    "file_name": metadata["file_name"],
                    "relative_path": metadata["relative_path"],
                    "source_id": source_id,
                    "version_id": existing_version["id"],
                    "status": "unchanged",
                    "source_created": source_created,
                    "already_ingested": True,
                    "item_count": document["summary"]["total_items"],
                    "traceability_count": (
                        document["summary"]["total_traceability_rows"]
                    ),
                })

                continue

            version_id = _save_document_version(
                conn,
                source_id,
                document,
            )

            results.append({
                "file_name": metadata["file_name"],
                "relative_path": metadata["relative_path"],
                "source_id": source_id,
                "version_id": version_id,
                "status": "new_version",
                "source_created": source_created,
                "already_ingested": False,
                "item_count": document["summary"]["total_items"],
                "traceability_count": (
                    document["summary"]["total_traceability_rows"]
                ),
            })

    return {
        "project_id": project_id,
        "parser_version": PARSER_VERSION,
        "document_count": len(results),
        "new_versions": sum(
            result["status"] == "new_version"
            for result in results
        ),
        "unchanged_documents": sum(
            result["status"] == "unchanged"
            for result in results
        ),
        "total_extracted_items": sum(
            result["item_count"] for result in results
        ),
        "total_traceability_rows": sum(
            result["traceability_count"] for result in results
        ),
        "documents": results,
    }
