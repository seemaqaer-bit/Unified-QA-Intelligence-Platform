
import json
import re
from collections import defaultdict

from database import get_connection

from requirement_intelligence import (
    normalize_requirement,
    analyze_requirements as analyze_requirement_quality,
)

from requirement_rule_engine import (
    analyze_requirement_statement,
)


PROJECT_ID = 1

ANALYZABLE_TYPES = {
    "business_objective",
    "functional_requirement",
    "non_functional_requirement",
    "business_rule",
    "user_story",
}


def parse_json(value):
    if not value:
        return {}

    try:
        result = json.loads(value)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def extract_requirement_statement(item_type, fields, description):
    """
    Prefer the original requirement text from extracted table fields.
    Avoid using generated descriptions containing metadata such as priority.
    """

    aliases = {
        "business_objective": (
            "business objective",
            "objective",
        ),
        "functional_requirement": (
            "functional requirement",
            "requirement",
        ),
        "non_functional_requirement": (
            "non-functional requirement",
            "non functional requirement",
        ),
        "business_rule": (
            "business rule",
            "rule",
        ),
        "user_story": (
            "user story",
            "story",
        ),
    }

    normalized_fields = {
        re.sub(r"[_\s-]+", " ", str(key).strip().lower()): value
        for key, value in fields.items()
    }

    for alias in aliases.get(item_type, ()):
        for key, value in normalized_fields.items():
            if alias in key and isinstance(value, str) and value.strip():
                return value.strip()

    # Fallback: select the longest meaningful field, excluding metadata.
    candidates = []

    for key, value in normalized_fields.items():
        if not isinstance(value, str) or not value.strip():
            continue

        if any(
            excluded in key
            for excluded in (" id", "priority", "status", "type")
        ):
            continue

        candidates.append(value.strip())

    if candidates:
        return max(candidates, key=len)

    return str(description or "").strip()


def build_source_identity(row):
    return {
        "project_id": row["project_id"],
        "document_source_id": row["document_source_id"],
        "document_version_id": row["document_version_id"],
        "extracted_item_id": row["extracted_item_id"],
        "document": row["relative_path"],
        "original_id": row["original_item_id"],
        "source_line_start": row["source_line_start"],
        "source_line_end": row["source_line_end"],
        "section": row["section"],
        "source_evidence": row["source_evidence"],
    }


def load_requirement_items(project_id):
    conn = get_connection()

    try:
        rows = conn.execute("""
            SELECT
                s.project_id,
                s.id AS document_source_id,
                s.relative_path,
                v.id AS document_version_id,
                v.content_sha256,
                v.parser_version,
                i.id AS extracted_item_id,
                i.item_type,
                i.original_item_id,
                i.title,
                i.description,
                i.section,
                i.source_line_start,
                i.source_line_end,
                i.source_evidence,
                i.fields_json
            FROM requirement_extracted_items i
            JOIN requirement_document_versions v
                ON v.id = i.document_version_id
            JOIN requirement_document_sources s
                ON s.id = v.document_source_id
            WHERE s.project_id = ?
              AND i.item_type IN (
                  'business_objective',
                  'functional_requirement',
                  'non_functional_requirement',
                  'business_rule',
                  'user_story'
              )
            ORDER BY
                s.id,
                v.id,
                i.item_order
        """, (project_id,)).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()

def clean_requirement_text(text):
    if not text:
        return ""

    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"__(.*?)__", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()
def analyze_single_requirement(statement):
    cleaned_statement = clean_requirement_text(statement)

    quality_report = analyze_requirement_quality(cleaned_statement)
    quality_results = quality_report.get("requirements", [])

    quality = (
        quality_results[0]
        if quality_results
        else {
            "status": "needs_review",
            "issues": ["Quality analysis did not return a result."]
        }
    )

    quality = dict(quality)
    quality.pop("requirement_id", None)

    rule_analysis = analyze_requirement_statement(cleaned_statement)

    return {
        "quality": quality,
        "rule_analysis": rule_analysis
    }

def analyze_source_aware_requirements(project_id):
    rows = load_requirement_items(project_id)

    if not rows:
        raise ValueError(
            f"No extracted requirement records found for project {project_id}."
        )

    analyzed_items = []

    original_id_groups = defaultdict(list)
    normalized_text_groups = defaultdict(list)
    type_counts = defaultdict(int)
    analysis_errors = []

    for row in rows:
        fields = parse_json(row["fields_json"])

        statement = extract_requirement_statement(
            row["item_type"],
            fields,
            row["description"],
        )

        identity = build_source_identity(row)

        if not statement:
            analysis_errors.append({
                **identity,
                "error": "Requirement statement is empty."
            })
            continue

        cleaned_statement = clean_requirement_text(statement)
        normalized = normalize_requirement(cleaned_statement)

        original_id = str(
            row["original_item_id"] or ""
        ).strip().upper()

        if original_id:
            original_id_groups[original_id].append(identity)

        if normalized:
            normalized_text_groups[normalized].append({
                **identity,
                "statement": statement,
            })

        try:
            intelligence = analyze_single_requirement(statement)

            record = {
                **identity,
                "item_type": row["item_type"],
                "title": row["title"],
                "requirement_statement": statement,
                "normalized_statement": normalized,
                "priority": fields.get("priority"),
                "analysis": intelligence,
                "analysis_status": "completed",
                "analysis_method": "rule_based",
                "requires_manual_review": bool(
                    intelligence["quality"]
                    and intelligence["quality"].get("issues")
                ),
            }

            analyzed_items.append(record)
            type_counts[row["item_type"]] += 1

        except Exception as exc:
            analysis_errors.append({
                **identity,
                "error": str(exc),
            })

    # --------------------------------------------------
    # Duplicate original IDs across different documents
    # --------------------------------------------------
    duplicate_original_ids = []

    for original_id, records in sorted(original_id_groups.items()):
        distinct_documents = sorted({
            record["document"]
            for record in records
        })

        if len(distinct_documents) > 1:
            duplicate_original_ids.append({
                "original_id": original_id,
                "documents": distinct_documents,
                "source_records": records,
                "requires_manual_review": True,
                "classification": "document_scoped_id_collision",
            })

    # --------------------------------------------------
    # Exact normalized text duplicates across documents
    # --------------------------------------------------
    exact_duplicate_groups = []

    for normalized, records in normalized_text_groups.items():
        distinct_documents = sorted({
            record["document"]
            for record in records
        })

        if len(records) > 1 and len(distinct_documents) > 1:
            exact_duplicate_groups.append({
                "normalized_statement": normalized,
                "documents": distinct_documents,
                "matching_records": records,
                "classification": "exact_cross_document_text_match",
                "requires_manual_review": True,
            })

    # --------------------------------------------------
    # Quality summary
    # --------------------------------------------------
    total = len(analyzed_items)

    needs_review = sum(
        1 for item in analyzed_items
        if item["requires_manual_review"]
    )

    passed = total - needs_review

    ambiguous_count = sum(
        1
        for item in analyzed_items
        if item["analysis"]["quality"]
        and item["analysis"]["quality"].get("ambiguous_terms")
    )

    missing_ac_count = sum(
        1
        for item in analyzed_items
        if item["analysis"]["quality"]
        and not item["analysis"]["quality"].get(
            "has_acceptance_criteria", False
        )
    )

    scenario_distribution = defaultdict(int)

    for item in analyzed_items:
        scenarios = item["analysis"]["rule_analysis"].get(
            "scenario_types", []
        )

        for scenario in scenarios:
            scenario_distribution[scenario] += 1

    return {
        "project_id": project_id,
        "analysis_method": "source_aware_rule_based",
        "summary": {
            "total_source_records": len(rows),
            "successfully_analyzed": total,
            "analysis_errors": len(analysis_errors),
            "by_requirement_type": dict(type_counts),
            "passed_basic_quality_checks": passed,
            "requiring_manual_review": needs_review,
            "ambiguous_requirements": ambiguous_count,
            "requirements_without_explicit_acceptance_criteria": (
                missing_ac_count
            ),
            "duplicate_original_ids_across_documents": len(
                duplicate_original_ids
            ),
            "exact_cross_document_text_duplicate_groups": len(
                exact_duplicate_groups
            ),
            "scenario_type_distribution": dict(
                scenario_distribution
            ),
        },
        "duplicate_original_ids": duplicate_original_ids,
        "exact_text_duplicates": exact_duplicate_groups,
        "analysis_errors": analysis_errors,
        "requirements": analyzed_items,
        "limitations": [
            "Analysis is rule-based and does not represent business approval.",
            "Original IDs are preserved and are not treated as globally unique.",
            "Duplicate original IDs are not automatically merged.",
            "Acceptance criteria presence is a textual heuristic.",
            "Exact text matching does not detect semantic duplicates.",
            "No existing RTM records are created or modified.",
        ],
    }


if __name__ == "__main__":
    report = analyze_source_aware_requirements(PROJECT_ID)

    print("\n========== SOURCE-AWARE REQUIREMENT INTELLIGENCE ==========")
    print(json.dumps(
        report,
        indent=4,
        ensure_ascii=False,
        default=str,
    ))
