
import re
from collections import defaultdict


AMBIGUOUS_TERMS = [
    "user-friendly",
    "easy to use",
    "fast",
    "quick",
    "simple",
    "efficient",
    "as soon as possible",
    "etc.",
    "etc",
    "appropriate",
    "sufficient",
    "seamless",
    "robust",
    "adequate",
    "reasonable",
    "many",
    "few",
    "normally",
    "generally",
]


def normalize_requirement(text):
    """Normalize text while preserving word boundaries."""
    if not text:
        return ""

    text = str(text).lower().strip()

    # Replace punctuation with spaces instead of deleting it.
    text = re.sub(r"[^\w\s]", " ", text)

    # Collapse repeated whitespace.
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def extract_requirements(requirement_text):
    """Extract requirement statements from pasted BRD/FRD text."""

    if not isinstance(requirement_text, str):
        raise ValueError("Requirement text must be a string.")

    if not requirement_text.strip():
        raise ValueError("Please provide requirement text.")

    lines = requirement_text.splitlines()
    extracted = []

    for line in lines:
        line = line.strip()

        if not line:
            continue

        # Ignore common document headings.
        if re.match(
            r"^(requirements?|acceptance criteria|"
            r"functional requirements?|non-functional requirements?)\s*:?\s*$",
            line,
            re.IGNORECASE
        ):
            continue

        # Remove common bullet and numbering formats.
        line = re.sub(
            r"^\s*(?:[-*•]+|\d+[.)]|[A-Za-z][.)])\s*",
            "",
            line
        ).strip()

        if len(line) < 12:
            continue

        extracted.append(line)

    # Fallback: use the entire text if no individual lines were extracted.
    if not extracted and requirement_text.strip():
        extracted = [requirement_text.strip()]

    return extracted


def analyze_requirements(requirement_text):
    """Perform rule-based requirement quality analysis."""

    requirements = extract_requirements(requirement_text)

    normalized_groups = defaultdict(list)

    for index, requirement in enumerate(requirements):
        normalized = normalize_requirement(requirement)
        normalized_groups[normalized].append(index)

    results = []

    for index, requirement in enumerate(requirements):

        normalized = normalize_requirement(requirement)

        duplicate = len(normalized_groups[normalized]) > 1

        lower_text = requirement.lower()

        ambiguous_terms = [
            term
            for term in AMBIGUOUS_TERMS
            if re.search(
                r"\b" + re.escape(term) + r"\b",
                lower_text
            )
        ]

        # Check whether acceptance criteria appear explicitly.
        has_acceptance_criteria = bool(
            re.search(
                r"\b(acceptance criteria|given|when|then)\b",
                lower_text
            )
        )

        issues = []

        if duplicate:
            issues.append("Possible duplicate requirement.")

        if ambiguous_terms:
            issues.append(
                "Potentially ambiguous terms: "
                + ", ".join(ambiguous_terms)
            )

        if not has_acceptance_criteria:
            issues.append(
                "Acceptance criteria are not explicitly stated."
            )

        if len(requirement.split()) < 5:
            issues.append(
                "Requirement may lack sufficient detail."
            )

        results.append({
            "requirement_id": f"REQ-{index + 1:03d}",
            "requirement_text": requirement,
            "duplicate": duplicate,
            "ambiguous_terms": ambiguous_terms,
            "has_acceptance_criteria": has_acceptance_criteria,
            "issues": issues,
            "status": "needs_review" if issues else "passed"
        })

    total = len(results)

    duplicate_count = sum(
        1 for item in results if item["duplicate"]
    )

    ambiguous_count = sum(
        1 for item in results if item["ambiguous_terms"]
    )

    missing_ac_count = sum(
        1 for item in results
        if not item["has_acceptance_criteria"]
    )

    passed_count = sum(
        1 for item in results if item["status"] == "passed"
    )

    quality_score = round(
        (passed_count / total) * 100,
        2
    ) if total else 0

    recommendations = []

    if duplicate_count:
        recommendations.append(
            "Review and consolidate duplicate requirements."
        )

    if ambiguous_count:
        recommendations.append(
            "Replace vague terms with measurable and specific statements."
        )

    if missing_ac_count:
        recommendations.append(
            "Define clear acceptance criteria for each requirement."
        )

    if not recommendations:
        recommendations.append(
            "No basic requirement quality issues were detected."
        )

    return {
        "total_requirements": total,
        "passed_requirements": passed_count,
        "requirements_needing_review": total - passed_count,
        "duplicate_requirements": duplicate_count,
        "ambiguous_requirements": ambiguous_count,
        "requirements_missing_acceptance_criteria": missing_ac_count,
        "quality_score": quality_score,
        "analysis_method": "rule_based",
        "requirements": results,
        "recommendations": recommendations
    }
