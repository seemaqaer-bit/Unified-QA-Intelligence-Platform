
import json

from database import get_connection


VALID_REVIEW_STATUSES = {"pending", "approved", "rejected"}


def _parse_json(value, fallback=None):
    if fallback is None:
        fallback = {}

    try:
        return json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback


def _get_display_title(original_title, original_id, fields):
    if original_title:
        return original_title

    title_keys = (
        "title",
        "name",
        "functional requirement",
        "non functional requirement",
        "requirement",
        "user story",
        "business rule",
        "test case",
        "scenario",
    )

    normalized_fields = {
        str(key).strip().lower(): value
        for key, value in fields.items()
    }

    for key in title_keys:
        value = normalized_fields.get(key)

        if isinstance(value, str) and value.strip():
            return value.strip()

    return original_id or "Untitled requirement"


def _get_display_description(original_description, fields):
    description_keys = (
        "body",
        "description",
        "details",
        "requirement description",
        "business description",
    )

    normalized_fields = {
        str(key).strip().lower(): value
        for key, value in fields.items()
    }

    for key in description_keys:
        value = normalized_fields.get(key)

        if isinstance(value, str) and value.strip():
            description = value.strip()

            # Remove Acceptance Criteria from the description.
            description = description.split(
                "**Acceptance Criteria:**"
            )[0].strip()

            return description or None

    return None


def _extract_acceptance_criteria(fields):
    body = fields.get("body", "")

    if not isinstance(body, str) or not body.strip():
        return []

    lines = body.splitlines()
    criteria = []
    inside_criteria = False

    for line in lines:
        stripped = line.strip()

        if (
            "acceptance criteria" in stripped.lower()
            and stripped.startswith("**")
        ):
            inside_criteria = True
            continue

        if inside_criteria:
            if stripped.startswith(("- ", "* ")):
                criterion = stripped[2:].strip()

                if criterion:
                    criteria.append(criterion)

            elif stripped.startswith("**"):
                inside_criteria = False

    return criteria


def list_requirement_reviews(
    project_id,
    status=None,
    item_type=None,
    version_id=None,
    limit=100,
    offset=0,
    latest_only=True,
):
    if status and status not in VALID_REVIEW_STATUSES:
        raise ValueError("Invalid review status.")

    if limit < 1 or limit > 500:
        raise ValueError("Limit must be between 1 and 500.")

    if offset < 0:
        raise ValueError("Offset cannot be negative.")

    query = """
        SELECT
            r.id AS review_id,
            r.extracted_item_id,
            r.status,
            r.edited_title,
            r.edited_description,
            r.edited_fields_json,
            r.reviewer_comments,
            r.reviewed_by,
            r.created_at,
            r.updated_at,
            r.reviewed_at,

            e.document_version_id,
            e.item_type,
            e.original_item_id,
            e.title AS original_title,
            e.description AS original_description,
            e.section,
            e.source_line_start,
            e.source_line_end,
            e.source_evidence,
            e.fields_json,
            e.item_order,

            s.project_id,
            s.file_name,
            v.parser_version,
            v.extraction_status

        FROM requirement_item_reviews r

        JOIN requirement_extracted_items e
            ON e.id = r.extracted_item_id

        JOIN requirement_document_versions v
            ON v.id = e.document_version_id

        JOIN requirement_document_sources s
            ON s.id = v.document_source_id

        WHERE s.project_id = ?
    """

    
    if latest_only and version_id is None:
        query += """
            AND e.document_version_id = (
                SELECT MAX(v2.id)
                FROM requirement_document_versions v2
                WHERE v2.document_source_id = s.id
            )

            AND NOT EXISTS (
                SELECT 1
                FROM requirement_document_versions v3

                JOIN requirement_document_sources s3
                    ON s3.id = v3.document_source_id

                WHERE s3.project_id = s.project_id
                  AND s3.file_name = s.file_name
                  AND v3.content_sha256 = v.content_sha256
                  AND v3.id > v.id
            )
        """


    params = [project_id]

    if status:
        query += " AND r.status = ?"
        params.append(status)

    if item_type:
        query += " AND e.item_type = ?"
        params.append(item_type)

    if version_id is not None:
        query += " AND e.document_version_id = ?"
        params.append(version_id)

    query += """
        ORDER BY
            e.document_version_id DESC,
            e.item_order ASC,
            e.id ASC
        LIMIT ? OFFSET ?
    """

    params.extend([limit, offset])

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

        results = []

        for row in rows:
            item = dict(row)

            item["original_fields"] = _parse_json(
                item.pop("fields_json"),
                {},
            )

            item["edited_fields"] = _parse_json(
                item.pop("edited_fields_json"),
                {},
            )

            item["display_title"] = (
                item["edited_title"]
                if item["edited_title"] is not None
                else _get_display_title(
                    item["original_title"],
                    item["original_item_id"],
                    item["original_fields"],
                )
            )

            item["display_description"] = (
                item["edited_description"]
                if item["edited_description"] is not None
                else _get_display_description(
                    item["original_description"],
                    item["original_fields"],
                )
            )

            item["acceptance_criteria"] = item["edited_fields"].get(
                "acceptance_criteria",
                _extract_acceptance_criteria(item["original_fields"])
            )

            results.append(item)

        return results
def count_requirement_reviews(
    project_id,
    status=None,
    item_type=None,
    version_id=None,
    latest_only=True,
):
    if status and status not in VALID_REVIEW_STATUSES:
        raise ValueError("Invalid review status.")

    query = """
        SELECT COUNT(*)
        FROM requirement_item_reviews r

        JOIN requirement_extracted_items e
            ON e.id = r.extracted_item_id

        JOIN requirement_document_versions v
            ON v.id = e.document_version_id

        JOIN requirement_document_sources s
            ON s.id = v.document_source_id

        WHERE s.project_id = ?
    """

    
    if latest_only and version_id is None:
        query += """
            AND e.document_version_id = (
                SELECT MAX(v2.id)
                FROM requirement_document_versions v2
                WHERE v2.document_source_id = s.id
            )

            AND NOT EXISTS (
                SELECT 1
                FROM requirement_document_versions v3

                JOIN requirement_document_sources s3
                    ON s3.id = v3.document_source_id

                WHERE s3.project_id = s.project_id
                  AND s3.file_name = s.file_name
                  AND v3.content_sha256 = v.content_sha256
                  AND v3.id > v.id
            )
        """


    params = [project_id]

    if status:
        query += " AND r.status = ?"
        params.append(status)

    if item_type:
        query += " AND e.item_type = ?"
        params.append(item_type)

    if version_id is not None:
        query += " AND e.document_version_id = ?"
        params.append(version_id)

    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()

        return row[0] if row else 0

def get_requirement_review(project_id, extracted_item_id):
    items = list_requirement_reviews(
        project_id=project_id,
        limit=500,
        offset=0,
        latest_only=False,
        
    )

    for item in items:
        if item["extracted_item_id"] == extracted_item_id:
            return item

    return None

def update_requirement_review(
    project_id,
    extracted_item_id,
    edited_title=None,
    edited_description=None,
    edited_fields=None,
    reviewer_comments=None,
):
    if edited_fields is not None and not isinstance(edited_fields, dict):
        raise ValueError("edited_fields must be a dictionary.")

    if edited_title is not None and not isinstance(edited_title, str):
        raise ValueError("edited_title must be a string.")

    if edited_description is not None and not isinstance(edited_description, str):
        raise ValueError("edited_description must be a string.")

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                r.id,
                r.edited_fields_json
            FROM requirement_item_reviews r
            JOIN requirement_extracted_items e
                ON e.id = r.extracted_item_id
            JOIN requirement_document_versions v
                ON v.id = e.document_version_id
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE s.project_id = ?
              AND r.extracted_item_id = ?
            """,
            (project_id, extracted_item_id),
        ).fetchone()

        if row is None:
            raise ValueError("Requirement review item not found.")

        current_fields = _parse_json(row["edited_fields_json"], {})

        if edited_fields is not None:
            current_fields.update(edited_fields)

        conn.execute(
            """
            UPDATE requirement_item_reviews
            SET
                edited_title = COALESCE(?, edited_title),
                edited_description = COALESCE(?, edited_description),
                edited_fields_json = ?,
                reviewer_comments = COALESCE(?, reviewer_comments),
                status = 'pending',
                reviewed_by = NULL,
                reviewed_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                edited_title,
                edited_description,
                json.dumps(current_fields, ensure_ascii=False),
                reviewer_comments,
                row["id"],
            ),
        )

    return get_requirement_review(
        project_id,
        extracted_item_id,
    )


def decide_requirement_review(
    project_id,
    extracted_item_id,
    decision,
    reviewed_by,
    reviewer_comments=None,
):
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected.")

    if not isinstance(reviewed_by, str) or not reviewed_by.strip():
        raise ValueError("Reviewer name is required.")

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                r.id,
                r.status
            FROM requirement_item_reviews r
            JOIN requirement_extracted_items e
                ON e.id = r.extracted_item_id
            JOIN requirement_document_versions v
                ON v.id = e.document_version_id
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE s.project_id = ?
              AND r.extracted_item_id = ?
            """,
            (project_id, extracted_item_id),
        ).fetchone()

        if row is None:
            raise ValueError("Requirement review item not found.")

        if row["status"] != "pending":
            raise ValueError(
                "Only pending requirements can be approved or rejected."
            )

        result = conn.execute(
            """
            UPDATE requirement_item_reviews
            SET
                status = ?,
                reviewed_by = ?,
                reviewer_comments = ?,
                reviewed_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'pending'
            """,
            (
                decision,
                reviewed_by.strip(),
                reviewer_comments,
                row["id"],
            ),
        )

        if result.rowcount != 1:
            raise ValueError(
                "Review status changed. Please reload and try again."
            )

    return get_requirement_review(
        project_id,
        extracted_item_id,
    )
