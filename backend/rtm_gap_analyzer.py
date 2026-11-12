
import re
from collections import defaultdict


# ============================================================
# CONFIGURATION
# ============================================================

STOP_WORDS = {
    "the", "a", "an", "and", "or", "but", "to", "of", "in",
    "on", "at", "for", "from", "by", "with", "as", "is",
    "are", "was", "were", "be", "been", "being", "this",
    "that", "these", "those", "it", "its", "system", "user",
    "should", "must", "shall", "will", "can", "may", "when",
    "then", "if", "after", "before", "within", "verify",
    "check", "test"
}

BASE_SCENARIO_TYPES = {"positive", "negative", "boundary"}

BOUNDARY_KEYWORDS = {
    "boundary", "limit", "minimum", "maximum", "min", "max",
    "range", "threshold", "length", "age", "amount", "quantity",
    "count", "date", "time", "expiry", "capacity", "size",
    "between", "greater than", "less than", "at least",
    "at most", "equal to"
}

SCENARIO_KEYWORDS = {
    "api": [
        "api", "endpoint", "request", "response", "http",
        "rest", "json", "status code", "authentication",
        "authorization", "token", "payload"
    ],
    "integration": [
        "integration", "third party", "external system",
        "database", "payment gateway", "service",
        "interface", "synchronization", "exchange data"
    ]
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def get_value(record, *keys, default=None):
    """Return the first available non-null dictionary value."""
    if not isinstance(record, dict):
        return default

    for key in keys:
        if key in record and record[key] is not None:
            return record[key]

    return default


def normalize_id(value):
    """Normalize IDs so integer and string IDs can be compared."""
    if value is None:
        return None

    return str(value).strip()


def normalize_text(value):
    """Convert values to normalized lowercase text."""
    if value is None:
        return ""

    return str(value).strip().lower()


def tokenize(text):
    """Extract meaningful words for basic keyword comparison."""
    words = re.findall(r"[a-zA-Z0-9]+", normalize_text(text))

    return {
        word for word in words
        if word not in STOP_WORDS and len(word) > 1
    }


def calculate_percentage(numerator, denominator):
    """Calculate a percentage safely."""
    if denominator == 0:
        return 0.0

    return round((numerator / denominator) * 100, 2)


def get_requirement_text(requirement):
    """Combine requirement title and description."""
    title = get_value(
        requirement,
        "title", "name", "requirement_title",
        default=""
    )

    description = get_value(
        requirement,
        "description", "requirement", "requirement_text",
        default=""
    )

    return f"{title} {description}".strip()


def get_test_case_text(test_case):
    """Combine test case title, description, steps and expected result."""
    title = get_value(
        test_case,
        "title", "name", "test_case_title",
        default=""
    )

    description = get_value(
        test_case,
        "description", "test_case", "test_steps", "steps",
        default=""
    )

    expected_result = get_value(
        test_case,
        "expected_result", "expected",
        default=""
    )

    return f"{title} {description} {expected_result}".strip()


def get_criterion_text(criterion):
    """Combine acceptance criterion description and title."""
    if not criterion:
        return ""

    return " ".join([
        str(get_value(
            criterion,
            "criterion_key", "acceptance_criteria_key",
            default=""
        )),
        str(get_value(
            criterion,
            "description", "title", "acceptance_criteria",
            default=""
        ))
    ]).strip()


def get_scenario_type(test_case):
    """Read and normalize the test scenario type."""
    value = get_value(
        test_case,
        "scenario_type", "test_type", "type", "category",
        default=""
    )

    return normalize_text(value)


# ============================================================
# SCENARIO RECOMMENDATIONS
# ============================================================

def get_scenario_recommendations(requirement_text, existing_types):
    """
    Recommend potentially missing scenario types.

    Positive and negative scenarios are treated as basic
    functional testing recommendations.

    Boundary scenarios are recommended only when the
    requirement contains boundary-related indicators.

    API and integration scenarios are recommended only
    when relevant keywords are identified.

    These are recommendations, not confirmed defects.
    """

    text = normalize_text(requirement_text)

    existing = {
        normalize_text(item)
        for item in existing_types
        if item
    }

    missing = []

    for scenario_type in ("positive", "negative"):
        if scenario_type not in existing:
            missing.append(scenario_type)

    boundary_found = any(
        keyword in text
        for keyword in BOUNDARY_KEYWORDS
    )

    if boundary_found and "boundary" not in existing:
        missing.append("boundary")

    for scenario_type, keywords in SCENARIO_KEYWORDS.items():

        keyword_found = any(
            keyword in text for keyword in keywords
        )

        if keyword_found and scenario_type not in existing:
            missing.append(scenario_type)

    return missing


# ============================================================
# MAIN RTM GAP ANALYZER
# ============================================================

def analyze_rtm_gaps(
    requirements,
    acceptance_criteria,
    test_cases,
    mappings
):
    """
    Analyze Requirement Traceability Matrix coverage.

    Coverage rules:

    1. Requirements with acceptance criteria:
       - Fully covered: all criteria have valid mappings.
       - Partially covered: at least one criterion is mapped,
         or a valid direct requirement mapping exists.
       - Uncovered: neither condition is satisfied.

    2. Requirements without acceptance criteria:
       - Fully covered: at least one valid direct mapping exists.
       - Uncovered: no valid direct mapping exists.

    3. Invalid and duplicate mappings are excluded from coverage.

    4. Coverage is based on traceability, not execution results.

    Returns the existing response fields plus additional metrics.
    """

    requirements = requirements or []
    acceptance_criteria = acceptance_criteria or []
    test_cases = test_cases or []
    mappings = mappings or []

    # --------------------------------------------------------
    # 1. CREATE LOOKUPS
    # --------------------------------------------------------

    requirement_lookup = {}
    acceptance_criteria_lookup = {}
    test_case_lookup = {}

    for requirement in requirements:
        requirement_id = normalize_id(
            get_value(requirement, "id", "requirement_id")
        )

        if requirement_id is not None:
            requirement_lookup[requirement_id] = requirement

    for criterion in acceptance_criteria:
        criterion_id = normalize_id(
            get_value(
                criterion,
                "id",
                "acceptance_criteria_id",
                "criterion_id"
            )
        )

        if criterion_id is not None:
            acceptance_criteria_lookup[criterion_id] = criterion

    for test_case in test_cases:
        test_case_id = normalize_id(
            get_value(test_case, "id", "test_case_id")
        )

        if test_case_id is not None:
            test_case_lookup[test_case_id] = test_case

    # --------------------------------------------------------
    # 2. GROUP ACCEPTANCE CRITERIA BY REQUIREMENT
    # --------------------------------------------------------

    criteria_by_requirement = defaultdict(list)

    for criterion in acceptance_criteria:

        requirement_id = normalize_id(
            get_value(criterion, "requirement_id")
        )

        if requirement_id is not None:
            criteria_by_requirement[requirement_id].append(
                criterion
            )

    # --------------------------------------------------------
    # 3. VALIDATE AND GROUP MAPPINGS
    # --------------------------------------------------------

    mappings_by_requirement = defaultdict(list)
    mappings_by_criterion = defaultdict(list)

    invalid_mappings = []
    duplicate_mappings = []

    seen_mapping_keys = set()

    for mapping in mappings:

        requirement_id = normalize_id(
            get_value(mapping, "requirement_id")
        )

        criterion_id = normalize_id(
            get_value(
                mapping,
                "acceptance_criteria_id",
                "criterion_id"
            )
        )

        test_case_id = normalize_id(
            get_value(mapping, "test_case_id")
        )

        mapping_id = get_value(
            mapping, "id", "mapping_id"
        )

        mapping_errors = []

        requirement = requirement_lookup.get(requirement_id)
        test_case = test_case_lookup.get(test_case_id)

        # Validate requirement reference
        if requirement_id is None:
            mapping_errors.append("Requirement ID is missing")

        elif requirement is None:
            mapping_errors.append(
                f"Requirement {requirement_id} does not exist"
            )

        # Validate test case reference
        if test_case_id is None:
            mapping_errors.append("Test case ID is missing")

        elif test_case is None:
            mapping_errors.append(
                f"Test case {test_case_id} does not exist"
            )

        # Validate acceptance criterion reference
        criterion = None

        if criterion_id is not None:

            criterion = acceptance_criteria_lookup.get(
                criterion_id
            )

            if criterion is None:
                mapping_errors.append(
                    f"Acceptance criterion {criterion_id} does not exist"
                )

            else:
                criterion_requirement_id = normalize_id(
                    get_value(criterion, "requirement_id")
                )

                if criterion_requirement_id != requirement_id:
                    mapping_errors.append(
                        "Acceptance criterion belongs to a different requirement"
                    )

        # Validate project consistency when project information exists
        if requirement is not None and test_case is not None:

            requirement_project = normalize_text(
                get_value(requirement, "project")
            )

            test_case_project = normalize_text(
                get_value(test_case, "project")
            )

            if (
                requirement_project
                and test_case_project
                and requirement_project != test_case_project
            ):
                mapping_errors.append(
                    "Test case belongs to a different project"
                )

        # Exclude invalid mappings from all coverage calculations
        if mapping_errors:

            invalid_mappings.append({
                "mapping_id": mapping_id,
                "requirement_id": requirement_id,
                "acceptance_criteria_id": criterion_id,
                "test_case_id": test_case_id,
                "errors": mapping_errors,
                "status": "invalid"
            })

            continue

        # Detect duplicate mapping combinations
        mapping_key = (
            requirement_id,
            criterion_id,
            test_case_id
        )

        if mapping_key in seen_mapping_keys:

            duplicate_mappings.append({
                "mapping_id": mapping_id,
                "requirement_id": requirement_id,
                "acceptance_criteria_id": criterion_id,
                "test_case_id": test_case_id,
                "status": "duplicate"
            })

            continue

        seen_mapping_keys.add(mapping_key)

        mappings_by_requirement[requirement_id].append(mapping)

        if criterion_id is not None:
            mappings_by_criterion[criterion_id].append(mapping)

    # --------------------------------------------------------
    # 4. REQUIREMENT COVERAGE ANALYSIS
    # --------------------------------------------------------

    requirement_gaps = []
    scenario_gaps = []
    suspicious_mappings = []

    fully_covered = 0
    partially_covered = 0
    uncovered = 0

    for requirement in requirements:

        requirement_id = normalize_id(
            get_value(requirement, "id", "requirement_id")
        )

        requirement_text = get_requirement_text(requirement)

        requirement_title = get_value(
            requirement,
            "title", "name", "requirement_title",
            default=""
        )

        requirement_criteria = criteria_by_requirement.get(
            requirement_id, []
        )

        valid_requirement_mappings = mappings_by_requirement.get(
            requirement_id, []
        )

        mapped_criterion_ids = {
            normalize_id(
                get_value(
                    mapping,
                    "acceptance_criteria_id",
                    "criterion_id"
                )
            )
            for mapping in valid_requirement_mappings
            if get_value(
                mapping,
                "acceptance_criteria_id",
                "criterion_id"
            ) is not None
        }

        # Identify valid direct mappings
        direct_mappings = [
            mapping
            for mapping in valid_requirement_mappings
            if get_value(
                mapping,
                "acceptance_criteria_id",
                "criterion_id"
            ) is None
        ]

        covered_criteria = [
            criterion
            for criterion in requirement_criteria
            if normalize_id(
                get_value(
                    criterion,
                    "id",
                    "acceptance_criteria_id",
                    "criterion_id"
                )
            ) in mapped_criterion_ids
        ]

        total_criteria = len(requirement_criteria)
        covered_criteria_count = len(covered_criteria)

        # Calculate coverage status
        if total_criteria > 0:

            if covered_criteria_count == total_criteria:
                coverage_status = "fully_covered"
                fully_covered += 1

            elif (
                covered_criteria_count > 0
                or len(direct_mappings) > 0
            ):
                coverage_status = "partially_covered"
                partially_covered += 1

            else:
                coverage_status = "uncovered"
                uncovered += 1

        else:

            if direct_mappings:
                coverage_status = "fully_covered"
                fully_covered += 1

            else:
                coverage_status = "uncovered"
                uncovered += 1

        if coverage_status in (
            "partially_covered",
            "uncovered"
        ):

            requirement_gaps.append({
                "requirement_id": requirement_id,
                "requirement_title": requirement_title,
                "coverage_status": coverage_status,
                "total_acceptance_criteria": total_criteria,
                "covered_acceptance_criteria": covered_criteria_count,
                "uncovered_acceptance_criteria": (
                    total_criteria - covered_criteria_count
                ),
                "mapped_test_cases": len({
                    normalize_id(get_value(m, "test_case_id"))
                    for m in valid_requirement_mappings
                })
            })

        # ----------------------------------------------------
        # 5. SCENARIO COVERAGE ANALYSIS
        # ----------------------------------------------------

        existing_scenario_types = []

        for mapping in valid_requirement_mappings:

            test_case_id = normalize_id(
                get_value(mapping, "test_case_id")
            )

            test_case = test_case_lookup.get(test_case_id)

            if test_case:

                scenario_type = get_scenario_type(test_case)

                if scenario_type:
                    existing_scenario_types.append(
                        scenario_type
                    )

        missing_scenarios = get_scenario_recommendations(
            requirement_text,
            existing_scenario_types
        )

        if missing_scenarios:

            scenario_gaps.append({
                "requirement_id": requirement_id,
                "requirement_title": requirement_title,
                "existing_scenarios": sorted(
                    set(existing_scenario_types)
                ),
                "missing_scenarios": missing_scenarios
            })

        # ----------------------------------------------------
        # 6. SUSPICIOUS MAPPING ANALYSIS
        # ----------------------------------------------------

        for mapping in valid_requirement_mappings:

            test_case_id = normalize_id(
                get_value(mapping, "test_case_id")
            )

            test_case = test_case_lookup.get(test_case_id)

            if not test_case:
                continue

            criterion_id = normalize_id(
                get_value(
                    mapping,
                    "acceptance_criteria_id",
                    "criterion_id"
                )
            )

            criterion = acceptance_criteria_lookup.get(
                criterion_id
            )

            # Prefer criterion-level comparison when available
            comparison_text = (
                get_criterion_text(criterion)
                if criterion else requirement_text
            )

            comparison_tokens = tokenize(comparison_text)
            test_case_tokens = tokenize(
                get_test_case_text(test_case)
            )

            if not comparison_tokens or not test_case_tokens:
                continue

            common_tokens = (
                comparison_tokens & test_case_tokens
            )

            overlap_percentage = calculate_percentage(
                len(common_tokens),
                len(comparison_tokens)
            )

            # Low keyword overlap is only a manual-review signal
            if overlap_percentage < 10:

                suspicious_mappings.append({
                    "mapping_id": get_value(
                        mapping, "id", "mapping_id"
                    ),
                    "requirement_id": requirement_id,
                    "acceptance_criteria_id": criterion_id,
                    "test_case_id": test_case_id,
                    "requirement_title": requirement_title,
                    "test_case_title": get_value(
                        test_case,
                        "title", "name", "test_case_title",
                        default=""
                    ),
                    "overlap_percentage": overlap_percentage,
                    "common_keywords": sorted(common_tokens),
                    "reason": (
                        "Low keyword overlap. Manual review is recommended."
                    )
                })

    # --------------------------------------------------------
    # 7. ACCEPTANCE CRITERIA COVERAGE
    # --------------------------------------------------------

    acceptance_criteria_gaps = []

    covered_acceptance_criteria = 0
    uncovered_acceptance_criteria = 0

    for criterion in acceptance_criteria:

        criterion_id = normalize_id(
            get_value(
                criterion,
                "id",
                "acceptance_criteria_id",
                "criterion_id"
            )
        )

        requirement_id = normalize_id(
            get_value(criterion, "requirement_id")
        )

        criterion_mappings = (
            mappings_by_criterion.get(criterion_id, [])
            if criterion_id is not None
            else []
        )

        is_covered = len(criterion_mappings) > 0

        if is_covered:

            covered_acceptance_criteria += 1
            status = "covered"

        else:

            uncovered_acceptance_criteria += 1
            status = "uncovered"

            acceptance_criteria_gaps.append({
                "acceptance_criteria_id": criterion_id,
                "requirement_id": requirement_id,
                "description": get_value(
                    criterion,
                    "description", "title",
                    "acceptance_criteria",
                    default=""
                ),
                "coverage_status": status,
                "recommended_action": (
                    "Create and map at least one valid test case "
                    "to this acceptance criterion."
                )
            })

    # --------------------------------------------------------
    # 8. COVERAGE METRICS
    # --------------------------------------------------------

    total_requirements = len(requirements)
    total_acceptance_criteria = len(acceptance_criteria)
    total_test_cases = len(test_cases)
    total_mappings = len(mappings)

    # Complete coverage: fully covered requirements only
    coverage_percentage = calculate_percentage(
        fully_covered,
        total_requirements
    )

    # Traceability: fully + partially covered requirements
    traceability_percentage = calculate_percentage(
        fully_covered + partially_covered,
        total_requirements
    )

    acceptance_criteria_coverage_percentage = calculate_percentage(
        covered_acceptance_criteria,
        total_acceptance_criteria
    )

    valid_mapping_count = sum(
        len(items)
        for items in mappings_by_requirement.values()
    )

    # --------------------------------------------------------
    # 9. RECOMMENDATIONS
    # --------------------------------------------------------

    recommendations = []

    if uncovered > 0:

        recommendations.append({
            "priority": "high",
            "category": "requirement_coverage",
            "message": (
                f"{uncovered} requirement(s) have no mapped test coverage."
            ),
            "action": (
                "Create test cases and map them to the uncovered requirements."
            )
        })

    if partially_covered > 0:

        recommendations.append({
            "priority": "high",
            "category": "partial_coverage",
            "message": (
                f"{partially_covered} requirement(s) have partial coverage."
            ),
            "action": (
                "Review and map test cases to every acceptance criterion."
            )
        })

    if uncovered_acceptance_criteria > 0:

        recommendations.append({
            "priority": "high",
            "category": "acceptance_criteria",
            "message": (
                f"{uncovered_acceptance_criteria} acceptance "
                "criterion/criteria are not mapped."
            ),
            "action": (
                "Create test cases for all uncovered acceptance criteria."
            )
        })

    if scenario_gaps:

        recommendations.append({
            "priority": "medium",
            "category": "scenario_coverage",
            "message": (
                f"{len(scenario_gaps)} requirement(s) have "
                "recommended missing scenario types."
            ),
            "action": (
                "Review recommended positive, negative, boundary, "
                "API and integration scenarios."
            )
        })

    if duplicate_mappings:

        recommendations.append({
            "priority": "medium",
            "category": "duplicate_mappings",
            "message": (
                f"{len(duplicate_mappings)} duplicate mapping(s) detected."
            ),
            "action": (
                "Review duplicate requirement, criterion and test-case mappings."
            )
        })

    if invalid_mappings:

        recommendations.append({
            "priority": "high",
            "category": "invalid_mappings",
            "message": (
                f"{len(invalid_mappings)} invalid mapping(s) detected."
            ),
            "action": (
                "Correct missing, invalid or cross-project references."
            )
        })

    if suspicious_mappings:

        recommendations.append({
            "priority": "medium",
            "category": "suspicious_mappings",
            "message": (
                f"{len(suspicious_mappings)} suspicious mapping(s) "
                "need manual review."
            ),
            "action": (
                "Verify that each mapped test case validates "
                "the intended requirement or acceptance criterion."
            )
        })

    if not recommendations:

        recommendations.append({
            "priority": "low",
            "category": "coverage",
            "message": "No traceability gaps were detected.",
            "action": (
                "Continue reviewing test quality and execution results."
            )
        })

    # --------------------------------------------------------
    # 10. FINAL RESPONSE
    # --------------------------------------------------------

    return {
        "summary": {
            "total_requirements": total_requirements,
            "fully_covered": fully_covered,
            "partially_covered": partially_covered,
            "uncovered": uncovered,

            "coverage_percentage": coverage_percentage,
            "complete_coverage_percentage": coverage_percentage,
            "traceability_percentage": traceability_percentage,

            "total_acceptance_criteria": total_acceptance_criteria,
            "covered_acceptance_criteria": covered_acceptance_criteria,
            "uncovered_acceptance_criteria": uncovered_acceptance_criteria,
            "acceptance_criteria_coverage_percentage": (
                acceptance_criteria_coverage_percentage
            ),

            "total_test_cases": total_test_cases,
            "total_mappings": total_mappings,
            "valid_mappings": valid_mapping_count,
            "duplicate_mappings": len(duplicate_mappings),
            "invalid_mappings": len(invalid_mappings),
            "suspicious_mappings": len(suspicious_mappings),
            "requirements_with_scenario_gaps": len(scenario_gaps)
        },

        "requirement_gaps": requirement_gaps,
        "acceptance_criteria_gaps": acceptance_criteria_gaps,
        "scenario_gaps": scenario_gaps,
        "suspicious_mappings": suspicious_mappings,
        "duplicate_mappings": duplicate_mappings,
        "invalid_mappings": invalid_mappings,
        "recommendations": recommendations,

        "analysis_method": "rule_based",

        "limitations": [
            (
                "Coverage is based on RTM mappings, not test execution results."
            ),
            (
                "Keyword overlap is a basic heuristic and does not "
                "understand semantic meaning."
            ),
            (
                "Scenario recommendations are suggestions and require "
                "review by a QA engineer."
            ),
            (
                "A valid mapping does not prove that a test case "
                "fully validates its requirement."
            )
        ]
    }
