
import pytest

from requirement_evidence_validator import (
    validate_generated_scenarios,
)


REQUIREMENT = (
    "Users can reset password using registered email address."
)


def make_supported_scenario():
    return {
        "title": "Reset password",
        "description": "Reset password",
        "preconditions": "Registered email",
        "test_steps": ["Reset password"],
        "test_data": "Registered email",
        "expected_result": "Reset password",
    }


def test_empty_requirement_raises_value_error():
    with pytest.raises(ValueError):
        validate_generated_scenarios("", [])


def test_none_requirement_raises_value_error():
    with pytest.raises(ValueError):
        validate_generated_scenarios(None, [])


def test_non_list_scenarios_raises_type_error():
    with pytest.raises(TypeError):
        validate_generated_scenarios(REQUIREMENT, "reset password")


def test_empty_scenario_list_returns_zero_summary():
    result = validate_generated_scenarios(REQUIREMENT, [])

    assert result["summary"]["total_scenarios"] == 0
    assert result["summary"]["supported"] == 0
    assert result["summary"]["approval_recommended"] is False
    assert result["results"] == []


def test_supported_string_scenario():
    result = validate_generated_scenarios(
        REQUIREMENT,
        ["Reset password using registered email address"]
    )

    assert result["results"][0]["status"] == "supported"


def test_supported_dictionary_scenario():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [make_supported_scenario()]
    )

    assert result["results"][0]["status"] == "supported"


def test_unsupported_numeric_constraint():
    result = validate_generated_scenarios(
        REQUIREMENT,
        ["Reset password within 5 minutes"]
    )

    scenario = result["results"][0]

    assert scenario["status"] == "unsupported"
    assert "5" in scenario["unsupported_numbers"]


def test_additional_action_requires_review():
    result = validate_generated_scenarios(
        "Users can reset password.",
        ["Users can reset password and upload documents."]
    )

    scenario = result["results"][0]

    assert scenario["status"] == "needs_review"
    assert "upload" in scenario["additional_actions"]


def test_missing_fields_require_review():
    scenario = {
        "title": "Reset password",
        "description": "Reset password",
    }

    result = validate_generated_scenarios(
        REQUIREMENT,
        [scenario]
    )

    assert result["results"][0]["status"] == "needs_review"


def test_empty_scenario_is_unsupported():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [""]
    )

    scenario = result["results"][0]

    assert scenario["status"] == "unsupported"
    assert scenario["evidence_coverage"] == 0.0


def test_scenario_ids_are_sequential():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [
            "Reset password",
            "Registered email",
            "Reset password using registered email",
        ]
    )

    ids = [
        item["scenario_id"]
        for item in result["results"]
    ]

    assert ids == [1, 2, 3]


def test_summary_counts_match_results():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [
            make_supported_scenario(),
            "",
            "Reset password within 5 minutes",
        ]
    )

    summary = result["summary"]

    assert summary["total_scenarios"] == 3
    assert (
        summary["supported"]
        + summary["needs_review"]
        + summary["unsupported"]
        == 3
    )


def test_approval_recommended_only_when_all_supported():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [make_supported_scenario()]
    )

    assert result["summary"]["approval_recommended"] is True


def test_approval_not_recommended_when_review_required():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [{"title": "Reset password"}]
    )

    assert result["summary"]["approval_recommended"] is False


def test_field_results_include_all_supported_fields():
    result = validate_generated_scenarios(
        REQUIREMENT,
        [make_supported_scenario()]
    )

    fields = result["results"][0]["field_results"]

    expected_fields = {
        "title",
        "description",
        "preconditions",
        "test_steps",
        "test_data",
        "expected_result",
    }

    assert set(fields.keys()) == expected_fields


def test_field_aliases_are_supported():
    scenario = {
        "name": "Reset password",
        "scenario": "Reset password",
        "precondition": "Registered email",
        "steps": ["Reset password"],
        "testdata": "Registered email",
        "expected": "Reset password",
    }

    result = validate_generated_scenarios(
        REQUIREMENT,
        [scenario]
    )

    assert result["results"][0]["status"] == "supported"


def test_result_contains_validation_method():
    result = validate_generated_scenarios(
        REQUIREMENT,
        ["Reset password"]
    )

    assert (
        result["summary"]["validation_method"]
        == "field_level_rule_based_evidence_matching"
    )
