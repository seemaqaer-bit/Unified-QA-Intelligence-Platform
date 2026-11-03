
import re
from typing import Any


STOP_WORDS = {
    "a", "an", "the", "and", "or", "but",
    "is", "are", "was", "were", "be", "been",
    "being", "should", "shall", "must", "will",
    "would", "could", "can", "may", "might",
    "to", "of", "in", "on", "at", "by", "for",
    "from", "with", "without", "using", "through",
    "as", "if", "when", "then", "than",
    "it", "its", "this", "that", "these", "those",
    "they", "them", "their", "there", "here",
    "he", "she", "we", "you", "i", "me", "my",
    "our", "your", "his", "her",
    "system", "application", "app", "user", "users",
    "success", "successful", "successfully",
    "positive", "negative", "boundary",
    "properly", "correctly"
}


GENERIC_TEST_TERMS = {
    "test", "testing", "case", "cases",
    "scenario", "scenarios", "verify", "check",
    "validate", "validation", "confirm",
    "expected", "actual", "result",
    "functional", "requirement",
    "input", "provide", "attempt", "try",
    "perform", "execute", "ensure"
}


# These fields are checked individually.
FIELD_ALIASES = {
    "title": ["title", "name"],
    "description": ["description", "scenario"],
    "preconditions": ["preconditions", "precondition"],
    "test_steps": ["test_steps", "steps"],
    "test_data": ["test_data", "testdata"],
    "expected_result": ["expected_result", "expected"]
}


def _canonical_token(word: str) -> str:
    """Normalize common English word variations."""

    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"

    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]

    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]

    if (
        len(word) > 4
        and word.endswith("es")
        and not word.endswith("sses")
    ):
        return word[:-2]

    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]

    return word


def _tokens(text: str) -> set[str]:
    """Extract normalized meaningful words."""

    words = re.findall(
        r"\b[a-zA-Z][a-zA-Z0-9_-]*\b",
        str(text).lower()
    )

    result = set()

    for word in words:
        word = _canonical_token(word)

        if (
            word not in STOP_WORDS
            and word not in GENERIC_TEST_TERMS
            and len(word) > 1
        ):
            result.add(word)

    return result


def _extract_numbers(text: str) -> set[str]:
    """Extract integer and decimal numeric values."""

    return set(
        re.findall(
            r"\b\d+(?:\.\d+)?\b",
            str(text)
        )
    )


def _extract_field_value(
    scenario: dict,
    aliases: list[str]
) -> Any:
    """Find a scenario field using supported aliases."""

    for alias in aliases:
        if alias in scenario:
            return scenario[alias]

    return None


def _value_to_text(value: Any) -> str:
    """Convert field values into readable text."""

    if value is None:
        return ""

    if isinstance(value, list):
        return " ".join(
            _value_to_text(item)
            for item in value
        )

    if isinstance(value, dict):
        return " ".join(
            _value_to_text(item)
            for item in value.values()
        )

    return str(value).strip()


def _scenario_fields(scenario: Any) -> dict[str, str]:
    """Extract all test case fields."""

    if isinstance(scenario, str):
        return {
            "description": scenario.strip()
        }

    if not isinstance(scenario, dict):
        return {
            "description": str(scenario).strip()
        }

    fields = {}

    for field_name, aliases in FIELD_ALIASES.items():
        value = _extract_field_value(scenario, aliases)

        fields[field_name] = _value_to_text(value)

    return fields


def _scenario_text(scenario: Any) -> str:
    """Combine all meaningful test case fields."""

    fields = _scenario_fields(scenario)

    return " ".join(
        value
        for value in fields.values()
        if value
    ).strip()


def _extract_additional_actions(
    requirement_text: str,
    scenario_text: str
) -> list[str]:
    """
    Identify scenario business actions not present
    in the original requirement.
    """

    try:
        from requirement_rule_engine import extract_actions

        requirement_actions = {
            _canonical_token(str(action).lower())
            for action in extract_actions(requirement_text)
        }

        # Remove procedural test instructions before
        # checking for additional business actions.
        procedural_pattern = (
            r"(?im)(?:^|(?<=[.!?])\s*)"
            r"(?:open|enter|click|submit|verify|check|select|"
            r"navigate|launch|visit|fill|type|press)\b"
            r"[^.!?\n]*[.!?]?"
        )

        business_text = re.sub(
            procedural_pattern,
            " ",
            scenario_text
        )

        scenario_actions = extract_actions(business_text)

        additional_actions = []

        for action in scenario_actions:
            normalized_action = _canonical_token(
                str(action).lower()
            )

            if normalized_action not in requirement_actions:
                additional_actions.append(str(action))

        return sorted(set(additional_actions))

    except Exception:
        return []


def _compare_scenario(
    requirement_text: str,
    scenario_text: str
) -> dict:
    """Compare scenario content against requirement evidence."""

    requirement_tokens = _tokens(requirement_text)
    scenario_tokens = _tokens(scenario_text)

    matched_tokens = sorted(
        requirement_tokens.intersection(scenario_tokens)
    )

    unmatched_tokens = sorted(
        scenario_tokens.difference(requirement_tokens)
    )

    if requirement_tokens:
        evidence_coverage = round(
            len(matched_tokens) / len(requirement_tokens) * 100,
            2
        )
    else:
        evidence_coverage = 0.0

    requirement_numbers = _extract_numbers(requirement_text)
    scenario_numbers = _extract_numbers(scenario_text)

    unsupported_numbers = sorted(
        scenario_numbers.difference(requirement_numbers)
    )

    additional_actions = _extract_additional_actions(
        requirement_text,
        scenario_text
    )

    if unsupported_numbers:
        status = "unsupported"

    elif not matched_tokens:
        status = "unsupported"

    elif unmatched_tokens or additional_actions:
        status = "needs_review"

    else:
        status = "supported"

    return {
        "status": status,
        "evidence_coverage": evidence_coverage,
        "matched_terms": matched_tokens,
        "unmatched_terms": unmatched_tokens,
        "requirement_numbers": sorted(requirement_numbers),
        "scenario_numbers": sorted(scenario_numbers),
        "unsupported_numbers": unsupported_numbers,
        "additional_actions": additional_actions
    }


def _validate_all_fields(
    requirement_text: str,
    scenario: Any
) -> dict:
    """Validate each test case field separately."""

    fields = _scenario_fields(scenario)

    field_results = {}

    for field_name, field_text in fields.items():

        if not field_text:
            field_results[field_name] = {
                "status": "needs_review",
                "message": "Required test case field is empty.",
                "evidence_coverage": 0.0,
                "matched_terms": [],
                "unmatched_terms": [],
                "unsupported_numbers": [],
                "additional_actions": []
            }

            continue

        comparison = _compare_scenario(
            requirement_text,
            field_text
        )

        field_results[field_name] = {
            **comparison,
            "message": (
                "Field is supported by requirement evidence."
                if comparison["status"] == "supported"
                else
                "Field requires manual review."
                if comparison["status"] == "needs_review"
                else
                "Field contains unsupported evidence or assumptions."
            )
        }

    statuses = [
        result["status"]
        for result in field_results.values()
    ]

    if "unsupported" in statuses:
        overall_status = "unsupported"

    elif "needs_review" in statuses:
        overall_status = "needs_review"

    else:
        overall_status = "supported"

    combined_text = _scenario_text(scenario)

    combined_comparison = _compare_scenario(
        requirement_text,
        combined_text
    )

    # The overall status must reflect both field-level
    # checks and the combined evidence check.
    if combined_comparison["status"] == "unsupported":
        overall_status = "unsupported"

    elif (
        combined_comparison["status"] == "needs_review"
        and overall_status == "supported"
    ):
        overall_status = "needs_review"

    return {
        "status": overall_status,
        "field_results": field_results,
        "combined_comparison": combined_comparison
    }


def validate_generated_scenarios(
    requirement: str,
    scenarios: list
) -> dict:
    """
    Validate complete generated test cases.

    Dictionary scenarios are checked field by field.
    String scenarios retain the legacy description-only behavior.

    This is rule-based evidence matching, not semantic approval.
    """

    requirement_text = str(requirement or "").strip()

    if not requirement_text:
        raise ValueError("Requirement cannot be empty.")

    if not isinstance(scenarios, list):
        raise TypeError("Scenarios must be provided as a list.")

    results = []

    for index, scenario in enumerate(scenarios, start=1):

        scenario_text = _scenario_text(scenario)

        if not scenario_text:
            results.append({
                "scenario_id": index,
                "scenario": "",
                "status": "unsupported",
                "evidence_coverage": 0.0,
                "matched_terms": [],
                "unmatched_terms": [],
                "requirement_numbers": sorted(
                    _extract_numbers(requirement_text)
                ),
                "scenario_numbers": [],
                "unsupported_numbers": [],
                "additional_actions": [],
                "field_results": {},
                "message": "Scenario content is empty."
            })

            continue

        validation = _validate_all_fields(
            requirement_text,
            scenario
        )

        comparison = validation["combined_comparison"]

        status = validation["status"]

        if status == "supported":
            message = (
                "All supplied test case fields are supported "
                "by the available requirement evidence."
            )

        elif status == "needs_review":
            message = (
                "One or more test case fields are missing "
                "or require manual requirement review."
            )

        else:
            message = (
                "One or more test case fields contain "
                "unsupported assumptions or numeric constraints."
            )

        results.append({
            "scenario_id": index,
            "scenario": scenario_text,
            **comparison,
            "status": status,
            "field_results": validation["field_results"],
            "message": message
        })
    total = len(results)

    supported = sum(
        1 for item in results
        if item["status"] == "supported"
    )

    needs_review = sum(
        1 for item in results
        if item["status"] == "needs_review"
    )

    unsupported = sum(
        1 for item in results
        if item["status"] == "unsupported"
    )

    approval_recommended = (
        total > 0
        and supported == total
    )

    return {
        "summary": {
            "total_scenarios": total,
            "supported": supported,
            "needs_review": needs_review,
            "unsupported": unsupported,
            "approval_recommended": approval_recommended,
            "validation_method": (
                "field_level_rule_based_evidence_matching"
            )
        },
        "results": results
    }


if __name__ == "__main__":

    import json

    sample_requirement = (
        "The system should allow users to reset their "
        "password using a registered email address."
    )

    sample_scenarios = [
        {
            "title": "Successful password reset",
            "description": (
                "A user successfully resets their password "
                "using a registered email address."
            ),
            "preconditions": (
                "User has a registered email address."
            ),
            "test_steps": [
                "Open the password reset feature.",
                "Enter the registered email address."
            ],
            "test_data": "Registered email address.",
            "expected_result": (
                "User can reset their password."
            )
        },
        {
            "title": "Password length boundary",
            "description": (
                "Verify password length is less than 8 characters."
            ),
            "preconditions": "User is on the password reset page.",
            "test_steps": [
                "Enter a password with 8 characters."
            ],
            "test_data": "Password length: 8 characters.",
            "expected_result": (
                "System rejects the password."
            )
        }
    ]

    result = validate_generated_scenarios(
        sample_requirement,
        sample_scenarios
    )

    print(
        json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        )
    )
