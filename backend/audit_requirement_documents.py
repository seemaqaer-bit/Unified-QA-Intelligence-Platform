
import json
import re
from collections import defaultdict

from database import get_connection


PROJECT_ID = 1

REQUIREMENT_PREFIXES = ("BO-", "FR-", "NFR-", "BR-", "US-")
TEST_CASE_PREFIXES = (
    "UQA-TC-", "TCM-", "TFA-", "FGF-", "RCI-",
    "FTI-", "TDI-", "QID-", "INT-", "NFT-"
)


def parse_json(value):
    """Safely parse stored JSON."""
    if value is None:
        return None

    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return None


def classify_reference(reference):
    if not reference:
        return "unknown"

    reference = str(reference).strip().upper()

    if reference.startswith(REQUIREMENT_PREFIXES):
        return "requirement"

    if reference.startswith(TEST_CASE_PREFIXES):
        return "test_case"

    return "unknown"

def extract_reference_tokens(value):
    """Extract individual IDs from comma/semicolon-separated references."""

    if value is None:
        return []

    if isinstance(value, (list, tuple, set)):
        tokens = []
        for entry in value:
            tokens.extend(extract_reference_tokens(entry))
        return tokens

    text = str(value).strip().upper()

    if not text:
        return []

    pattern = re.compile(
        r"(?<![A-Z0-9])"
        r"(?:UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT|NFR|FR|BR|US|BO)"
        r"-\d+"
        r"(?![A-Z0-9])"
    )

    matches = pattern.findall(text)

    if matches:
        return list(dict.fromkeys(matches))

    return [
        part.strip().upper()
        for part in re.split(r"[,;\n|]+", text)
        if part.strip()
    ]


def audit_requirement_documents(project_id):
    conn = get_connection()

    issues = []
    duplicate_ids = []
    unmatched_references = []
    item_ids = defaultdict(set)
    all_item_ids = set()

    try:
        # --------------------------------------------------
        # 1. Load document sources and versions
        # --------------------------------------------------
        documents = conn.execute("""
            SELECT
                s.id AS source_id,
                s.project_id,
                s.relative_path,
                s.status,
                v.id AS version_id,
                v.content_sha256,
                v.parser_version,
                v.line_count,
                v.extraction_status
            FROM requirement_document_sources s
            LEFT JOIN requirement_document_versions v
                ON v.document_source_id = s.id
            WHERE s.project_id = ?
            ORDER BY s.id, v.id
        """, (project_id,)).fetchall()

        if not documents:
            raise ValueError(
                f"No requirement documents found for project {project_id}"
            )

        version_info = {}

        for doc in documents:
            if doc["version_id"] is None:
                issues.append({
                    "type": "missing_version",
                    "document": doc["relative_path"],
                    "message": "Document source has no stored version."
                })
                continue

            version_info[doc["version_id"]] = {
                "source_id": doc["source_id"],
                "path": doc["relative_path"],
                "line_count": doc["line_count"],
                "extraction_status": doc["extraction_status"]
            }

            if doc["status"] != "active":
                issues.append({
                    "type": "inactive_source",
                    "document": doc["relative_path"],
                    "status": doc["status"]
                })

            if doc["extraction_status"] != "completed":
                issues.append({
                    "type": "incomplete_extraction",
                    "document": doc["relative_path"],
                    "version_id": doc["version_id"],
                    "status": doc["extraction_status"]
                })

        # --------------------------------------------------
        # 2. Audit extracted items
        # --------------------------------------------------
        items = conn.execute("""
            SELECT
                i.id,
                i.document_version_id,
                i.item_type,
                i.original_item_id,
                i.title,
                i.description,
                i.section,
                i.source_line_start,
                i.source_line_end,
                i.source_evidence,
                i.fields_json,
                i.item_order
            FROM requirement_extracted_items i
            JOIN requirement_document_versions v
                ON v.id = i.document_version_id
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE s.project_id = ?
            ORDER BY i.document_version_id, i.item_order
        """, (project_id,)).fetchall()

        for item in items:
            version = version_info.get(item["document_version_id"])

            if not version:
                issues.append({
                    "type": "unknown_document_version",
                    "item_id": item["id"]
                })
                continue

            path = version["path"]
            line_count = version["line_count"]

            original_id = item["original_item_id"]

            if not original_id or not str(original_id).strip():
                issues.append({
                    "type": "missing_original_id",
                    "item_id": item["id"],
                    "document": path
                })
            else:
                normalized_id = str(original_id).strip().upper()
                item_ids[normalized_id].add(path)
                all_item_ids.add(normalized_id)

            # Validate source lines.
            start = item["source_line_start"]
            end = item["source_line_end"]

            if (
                not isinstance(start, int)
                or not isinstance(end, int)
                or start < 1
                or end < start
                or end > line_count
            ):
                issues.append({
                    "type": "invalid_source_line",
                    "item_id": item["id"],
                    "original_id": original_id,
                    "document": path,
                    "start": start,
                    "end": end,
                    "document_line_count": line_count
                })

            # Validate fields_json.
            fields = parse_json(item["fields_json"])

            if not isinstance(fields, dict):
                issues.append({
                    "type": "invalid_fields_json",
                    "item_id": item["id"],
                    "original_id": original_id,
                    "document": path
                })

            if not item["source_evidence"] or not str(
                item["source_evidence"]
            ).strip():
                issues.append({
                    "type": "missing_source_evidence",
                    "item_id": item["id"],
                    "original_id": original_id,
                    "document": path
                })

        # --------------------------------------------------
        # 3. Detect duplicate original IDs across documents
        # --------------------------------------------------
        for original_id, paths in sorted(item_ids.items()):
            if len(paths) > 1:
                duplicate_ids.append({
                    "original_id": original_id,
                    "documents": sorted(paths),
                    "document_count": len(paths)
                })

        # --------------------------------------------------
        # 4. Audit traceability references
        # --------------------------------------------------
        traceability_rows = conn.execute("""
            SELECT
                t.id,
                t.document_version_id,
                t.source_line_start,
                t.source_line_end,
                t.row_data_json,
                t.requirement_reference,
                t.acceptance_criteria_reference,
                t.test_case_reference
            FROM requirement_document_traceability t
            JOIN requirement_document_versions v
                ON v.id = t.document_version_id
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE s.project_id = ?
            ORDER BY t.id
        """, (project_id,)).fetchall()

        reference_count = 0

        for row in traceability_rows:
            version = version_info.get(row["document_version_id"])

            if not version:
                issues.append({
                    "type": "traceability_unknown_version",
                    "traceability_id": row["id"]
                })
                continue

            path = version["path"]
            line_count = version["line_count"]

            start = row["source_line_start"]
            end = row["source_line_end"]

            if (
                not isinstance(start, int)
                or not isinstance(end, int)
                or start < 1
                or end < start
                or end > line_count
            ):
                issues.append({
                    "type": "invalid_traceability_source_line",
                    "traceability_id": row["id"],
                    "document": path,
                    "start": start,
                    "end": end,
                    "document_line_count": line_count
                })

            row_data = parse_json(row["row_data_json"])

            if not isinstance(row_data, dict):
                issues.append({
                    "type": "invalid_traceability_json",
                    "traceability_id": row["id"],
                    "document": path
                })
                continue

            references = set()

            stored_references = row_data.get("referenced_ids", [])
            for reference in extract_reference_tokens(stored_references):
                references.add(reference)

            for column in (
                "requirement_reference",
                "acceptance_criteria_reference",
                "test_case_reference"
            ):
                value = row[column]

                if value:
                    for reference in extract_reference_tokens(value):
                        references.add(reference)

            for reference in sorted(references):
                reference_count += 1

                if reference not in all_item_ids:
                    unmatched_references.append({
                        "reference": reference,
                        "reference_type": classify_reference(reference),
                        "document": path,
                        "traceability_id": row["id"]
                    })

        # --------------------------------------------------
        # 5. Prepare final report
        # --------------------------------------------------
        result = {
            "project_id": project_id,
            "summary": {
                "document_sources": len({
                    doc["source_id"] for doc in documents
                }),
                "document_versions": len(version_info),
                "extracted_items": len(items),
                "traceability_rows": len(traceability_rows),
                "unique_original_ids": len(all_item_ids),
                "duplicate_ids_across_documents": len(duplicate_ids),
                "traceability_references_checked": reference_count,
                "unmatched_traceability_references": len(
                    unmatched_references
                ),
                "issues": len(issues)
            },
            "duplicate_original_ids": duplicate_ids,
            "unmatched_references": unmatched_references,
            "issues": issues
        }

        return result

    finally:
        conn.close()


if __name__ == "__main__":
    report = audit_requirement_documents(PROJECT_ID)

    print("\n========== REQUIREMENT DOCUMENT AUDIT ==========")
    print(json.dumps(report, indent=4, ensure_ascii=False))

def extract_reference_tokens(value):
    """Extract individual IDs from comma/semicolon-separated references."""
    if value is None:
        return []

    if isinstance(value, (list, tuple, set)):
        tokens = []
        for entry in value:
            tokens.extend(extract_reference_tokens(entry))
        return tokens

    text = str(value).strip().upper()

    if not text:
        return []

    pattern = re.compile(
        r"(?<![A-Z0-9])"
        r"(?:UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT|NFR|FR|BR|US|BO)"
        r"-\d+"
        r"(?![A-Z0-9])",
        re.IGNORECASE
    )

    matches = pattern.findall(text)

    if matches:
        return list(dict.fromkeys(
            match.upper() for match in matches
        ))

    # Preserve unknown reference formats for reporting.
    return [
        part.strip().upper()
        for part in re.split(r"[,;\n|]+", text)
        if part.strip()
    ]
