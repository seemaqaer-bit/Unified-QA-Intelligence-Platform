
import json
import re
import sqlite3
from datetime import datetime, timezone

from database import get_connection


class ImportNotFoundError(Exception):
    pass


class ImportConflictError(Exception):
    pass


class ImportValidationError(Exception):
    pass


# Explicit mapping into the existing RTM enum.
# The original extracted item_type is also retained in the import audit.
REQUIREMENT_TYPE_MAP = {
    "user_story": "user_story",
    "functional_requirement": "frd",
    "non_functional_requirement": "frd",
    "business_objective": "other",
    "business_rule": "other",
}

VALID_PRIORITIES = {"low", "medium", "high", "critical"}

VALID_SCENARIO_TYPES = {
    "positive", "negative", "boundary", "api", "integration", "other"
}


REFERENCE_PATTERN = re.compile(
    r"\b(?:BO|FR|NFR|BR|US)-\d+(?:-AC-\d+)?\b"
    r"|\b(?:UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT)-\d+\b",
    re.IGNORECASE,
)



def _parse_json(value):
    if isinstance(value, dict):
        return value

    if not value:
        return {}

    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _normalized_fields(item, review):
    fields = _parse_json(item["fields_json"])
    edited_fields = _parse_json(review["edited_fields_json"])

    # Reviewer-edited values take precedence over extracted values.
    fields.update(edited_fields)
    return fields


def _get_field(fields, *names):
    normalized = {
        str(key).strip().lower(): value
        for key, value in fields.items()
    }

    for name in names:
        value = normalized.get(name.lower())
        if value is not None and str(value).strip():
            return str(value).strip()

    return None


def _normalize_priority(fields):
    value = _get_field(fields, "priority")
    value = value.lower() if value else "medium"

    return value if value in VALID_PRIORITIES else "medium"


def _normalize_scenario_type(fields):
    value = _get_field(fields, "type", "scenario type", "scenario_type")
    value = value.lower().strip() if value else "positive"

    return value if value in VALID_SCENARIO_TYPES else "other"


def _extract_acceptance_criteria(fields):
    body = _get_field(fields, "body")
    if not body:
        return []

    criteria = []
    inside_criteria = False

    for line in body.splitlines():
        stripped = line.strip()

        if (
            "acceptance criteria" in stripped.lower()
            and stripped.startswith("**")
        ):
            inside_criteria = True
            continue

        if not inside_criteria:
            continue

        if stripped.startswith(("- ", "* ")):
            text = stripped[2:].strip()
            if text:
                criteria.append(text)
        elif stripped.startswith("**"):
            inside_criteria = False

    return criteria


def _ensure_import_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS requirement_rtm_import_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            extracted_item_id INTEGER NOT NULL UNIQUE,
            review_id INTEGER NOT NULL,
            document_source_id INTEGER NOT NULL,
            document_version_id INTEGER NOT NULL,
            original_item_id TEXT NOT NULL,
            item_type TEXT NOT NULL,
            destination_table TEXT NOT NULL,
            destination_record_id INTEGER NOT NULL,
            imported_by TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id),
            FOREIGN KEY(extracted_item_id)
                REFERENCES requirement_extracted_items(id),
            FOREIGN KEY(review_id)
                REFERENCES requirement_item_reviews(id),
            FOREIGN KEY(document_source_id)
                REFERENCES requirement_document_sources(id),
            FOREIGN KEY(document_version_id)
                REFERENCES requirement_document_versions(id)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_rtm_import_project
        ON requirement_rtm_import_records(project_id)
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_rtm_import_source_version
        ON requirement_rtm_import_records(document_version_id)
    """)


def _get_item_context(conn, project_id, extracted_item_id):
    row = conn.execute("""
        SELECT
            p.id AS project_id,
            p.name AS project_name,
            s.id AS document_source_id,
            s.relative_path,
            v.id AS document_version_id,
            i.id AS extracted_item_id,
            i.item_type,
            i.original_item_id,
            i.title AS original_title,
            i.description AS original_description,
            i.fields_json,
            i.source_evidence,
            r.id AS review_id,
            r.status AS review_status,
            r.edited_title,
            r.edited_description,
            r.edited_fields_json,
            r.reviewed_by,
            r.reviewed_at
        FROM requirement_extracted_items i
        JOIN requirement_document_versions v
            ON v.id = i.document_version_id
        JOIN requirement_document_sources s
            ON s.id = v.document_source_id
        JOIN projects p
            ON p.id = s.project_id
        JOIN requirement_item_reviews r
            ON r.extracted_item_id = i.id
        WHERE p.id = ?
          AND i.id = ?
    """, (project_id, extracted_item_id)).fetchone()

    if not row:
        raise ImportNotFoundError(
            "Extracted item or its review record was not found."
        )

    if row["review_status"] != "approved":
        raise ImportValidationError(
            "Only approved requirement items can be imported."
        )

    if not row["reviewed_by"]:
        raise ImportValidationError(
            "The approved review is missing reviewer identity."
        )

    if not row["original_item_id"]:
        raise ImportValidationError(
            "The extracted item has no original ID. Import is blocked."
        )

    return row


def _insert_acceptance_criteria(conn, requirement_id, requirement_key, fields):
    criteria = _extract_acceptance_criteria(fields)
    inserted = 0

    for index, description in enumerate(criteria, start=1):
        criterion_key = f"{requirement_key}-AC-{index:02d}"

        existing = conn.execute("""
            SELECT id
            FROM acceptance_criteria
            WHERE requirement_id = ?
              AND criterion_key = ?
        """, (requirement_id, criterion_key)).fetchone()

        if existing:
            continue

        conn.execute("""
            INSERT INTO acceptance_criteria (
                requirement_id,
                criterion_key,
                description
            )
            VALUES (?, ?, ?)
        """, (requirement_id, criterion_key, description))

        inserted += 1

    return inserted


def _extract_references(traceability_row):
    references = set()

    row_data = _parse_json(traceability_row["row_data_json"])
    stored = row_data.get("referenced_ids", [])

    if isinstance(stored, list):
        for value in stored:
            if isinstance(value, str):
                references.update(
                    match.upper()
                    for match in REFERENCE_PATTERN.findall(value)
                )

    for column in (
        "requirement_reference",
        "acceptance_criteria_reference",
        "test_case_reference",
    ):
        value = traceability_row[column]

        if value:
            references.update(
                match.upper()
                for match in REFERENCE_PATTERN.findall(str(value))
            )

    return references



def _create_traceability_mappings(conn, document_version_id):
    """
    Create mappings only when referenced requirement and test case:
    - exist exactly once in this document version;
    - have already been imported;
    - point to valid RTM records.

    Explicit acceptance criteria references are resolved against
    the imported requirement. Invalid or ambiguous references are skipped.
    """

    extracted_rows = conn.execute("""
        SELECT id, item_type, original_item_id
        FROM requirement_extracted_items
        WHERE document_version_id = ?
          AND original_item_id IS NOT NULL
    """, (document_version_id,)).fetchall()

    by_original_id = {}

    for row in extracted_rows:
        key = row["original_item_id"].upper()
        by_original_id.setdefault(key, []).append(row)

    traceability_rows = conn.execute("""
        SELECT
            id,
            row_data_json,
            requirement_reference,
            acceptance_criteria_reference,
            test_case_reference
        FROM requirement_document_traceability
        WHERE document_version_id = ?
        ORDER BY id
    """, (document_version_id,)).fetchall()

    created = 0
    skipped_ambiguous = 0

    for trace_row in traceability_rows:
        references = _extract_references(trace_row)

        requirement_items = []
        test_case_items = []

        for reference in references:
            matches = by_original_id.get(reference, [])

            if len(matches) != 1:
                if len(matches) > 1:
                    skipped_ambiguous += 1
                continue

            item = matches[0]

            if item["item_type"] == "test_case":
                test_case_items.append(item)

            elif item["item_type"] in REQUIREMENT_TYPE_MAP:
                requirement_items.append(item)

        # Resolve explicit acceptance criteria reference separately.
        raw_criterion_reference = (
            trace_row["acceptance_criteria_reference"]
        )

        criterion_references = []

        if raw_criterion_reference:
            criterion_references = [
                value.upper()
                for value in REFERENCE_PATTERN.findall(
                    str(raw_criterion_reference)
                )
            ]

            # Multiple or unparseable explicit references are unsafe.
            if len(criterion_references) != 1:
                skipped_ambiguous += 1
                continue

        for requirement_item in requirement_items:
            requirement_import = conn.execute("""
                SELECT destination_record_id, destination_table
                FROM requirement_rtm_import_records
                WHERE extracted_item_id = ?
            """, (requirement_item["id"],)).fetchone()

            if (
                not requirement_import
                or requirement_import["destination_table"] != "requirements"
            ):
                continue

            requirement_id = requirement_import["destination_record_id"]

            acceptance_criteria_id = None

            # If an explicit criterion reference exists,
            # it must belong to this requirement.
            if criterion_references:
                criterion_matches = conn.execute("""
                    SELECT id
                    FROM acceptance_criteria
                    WHERE requirement_id = ?
                      AND UPPER(criterion_key) = ?
                """, (
                    requirement_id,
                    criterion_references[0],
                )).fetchall()

                if len(criterion_matches) != 1:
                    if len(criterion_matches) > 1:
                        skipped_ambiguous += 1
                    continue

                acceptance_criteria_id = criterion_matches[0]["id"]

            for test_item in test_case_items:
                test_import = conn.execute("""
                    SELECT destination_record_id, destination_table
                    FROM requirement_rtm_import_records
                    WHERE extracted_item_id = ?
                """, (test_item["id"],)).fetchone()

                if (
                    not test_import
                    or test_import["destination_table"] != "rtm_test_cases"
                ):
                    continue

                test_case_id = test_import["destination_record_id"]

                existing = conn.execute("""
                    SELECT id
                    FROM requirement_test_case_map
                    WHERE requirement_id = ?
                      AND test_case_id = ?
                      AND acceptance_criteria_id IS ?
                """, (
                    requirement_id,
                    test_case_id,
                    acceptance_criteria_id,
                )).fetchone()

                if existing:
                    continue

                conn.execute("""
                    INSERT INTO requirement_test_case_map (
                        requirement_id,
                        acceptance_criteria_id,
                        test_case_id
                    )
                    VALUES (?, ?, ?)
                """, (
                    requirement_id,
                    acceptance_criteria_id,
                    test_case_id,
                ))

                created += 1

    return {
        "created": created,
        "skipped_ambiguous_references": skipped_ambiguous,
    }



def import_approved_item(project_id, extracted_item_id, imported_by=None):
    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_import_schema(conn)

        item = _get_item_context(
            conn, project_id, extracted_item_id
        )

        existing_import = conn.execute("""
            SELECT
                id,
                destination_table,
                destination_record_id,
                original_item_id
            FROM requirement_rtm_import_records
            WHERE extracted_item_id = ?
        """, (extracted_item_id,)).fetchone()

        if existing_import:
            conn.commit()
            return {
                "status": "already_imported",
                "extracted_item_id": extracted_item_id,
                "destination_table": existing_import["destination_table"],
                "destination_record_id": existing_import["destination_record_id"],
                "original_item_id": existing_import["original_item_id"],
                "mappings": {
                    "created": 0,
                    "skipped_ambiguous_references": 0,
                },
            }

        fields = _normalized_fields(item, item)

        title = (
            item["edited_title"]
            or _get_field(
                fields,
                "title",
                "name",
                "business objective",
                "business rule",
                "functional requirement",
                "requirement",
                "test scenario",
            )
            or item["original_title"]
        )

        description = (
            item["edited_description"]
            or item["original_description"]
            or item["source_evidence"]
        )

        if not title or not str(title).strip():
            raise ImportValidationError(
                "The approved item does not have a usable title."
            )

        original_id = item["original_item_id"].strip()
        item_type = item["item_type"]

        if item_type not in REQUIREMENT_TYPE_MAP and item_type != "test_case":
            raise ImportValidationError(
                f"Unsupported extracted item type: {item_type}"
            )

        actor = imported_by or item["reviewed_by"]
        if not actor or not str(actor).strip():
            raise ImportValidationError("Importer identity is required.")

        if item_type == "test_case":
            existing_key = conn.execute("""
                SELECT id
                FROM rtm_test_cases
                WHERE project = ?
                  AND test_case_key = ?
            """, (item["project_name"], original_id)).fetchone()

            if existing_key:
                raise ImportConflictError(
                    f"Test case key {original_id} already exists in "
                    f"project {item['project_name']}. Existing data "
                    "was not modified."
                )

            scenario = _normalize_scenario_type(fields)
            steps = _get_field(fields, "test steps", "steps")
            expected = _get_field(
                fields, "expected result", "expected_result"
            )

            cursor = conn.execute("""
                INSERT INTO rtm_test_cases (
                    project,
                    test_case_key,
                    title,
                    scenario_type,
                    steps,
                    expected_result
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                item["project_name"],
                original_id,
                str(title).strip(),
                scenario,
                steps,
                expected,
            ))

            destination_table = "rtm_test_cases"
            destination_id = cursor.lastrowid
            acceptance_criteria_count = 0

        else:
            requirement_type = REQUIREMENT_TYPE_MAP[item_type]

            existing_key = conn.execute("""
                SELECT id
                FROM requirements
                WHERE project = ?
                  AND requirement_key = ?
            """, (item["project_name"], original_id)).fetchone()

            if existing_key:
                raise ImportConflictError(
                    f"Requirement key {original_id} already exists in "
                    f"project {item['project_name']}. Existing data "
                    "was not modified."
                )

            cursor = conn.execute("""
                INSERT INTO requirements (
                    project,
                    requirement_key,
                    title,
                    description,
                    requirement_type,
                    priority
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                item["project_name"],
                original_id,
                str(title).strip(),
                description,
                requirement_type,
                _normalize_priority(fields),
            ))

            destination_table = "requirements"
            destination_id = cursor.lastrowid

            acceptance_criteria_count = 0
            if item_type == "user_story":
                acceptance_criteria_count = _insert_acceptance_criteria(
                    conn,
                    destination_id,
                    original_id,
                    fields,
                )

        conn.execute("""
            INSERT INTO requirement_rtm_import_records (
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
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            item["project_id"],
            extracted_item_id,
            item["review_id"],
            item["document_source_id"],
            item["document_version_id"],
            original_id,
            item_type,
            destination_table,
            destination_id,
            str(actor).strip(),
            datetime.now(timezone.utc).isoformat(),
        ))

        mapping_result = _create_traceability_mappings(
            conn,
            item["document_version_id"],
        )

        conn.commit()

        return {
            "status": "imported",
            "project_id": project_id,
            "extracted_item_id": extracted_item_id,
            "original_item_id": original_id,
            "item_type": item_type,
            "destination_table": destination_table,
            "destination_record_id": destination_id,
            "acceptance_criteria_created": acceptance_criteria_count,
            "mappings": mapping_result,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
