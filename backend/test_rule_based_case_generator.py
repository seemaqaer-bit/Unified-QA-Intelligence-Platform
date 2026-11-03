
import pytest

from test_case_generator import generate_test_cases


def test_valid_requirement_generates_test_cases():
    result = generate_test_cases(
        requirement_text="The user can view the dashboard."
    )

    assert result["success"] is True
    assert result["generation_method"] == "rule_based"
    assert result["summary"]["total_test_cases"] > 0
    assert len(result["test_cases"]) > 0


def test_empty_requirement_and_acceptance_criteria():
    with pytest.raises(ValueError, match="Requirement text or acceptance criteria"):
        generate_test_cases("")


def test_acceptance_criteria_only_generates_cases():
    result = generate_test_cases(
        requirement_text="",
        acceptance_criteria="The API endpoint should return valid JSON."
    )

    assert result["success"] is True
    assert result["summary"]["total_test_cases"] > 0


@pytest.mark.parametrize("invalid_limit", [0, -1, 201, True, False, 1.5])
def test_invalid_max_test_cases(invalid_limit):
    with pytest.raises(ValueError, match="max_test_cases"):
        generate_test_cases(
            requirement_text="The user can view the dashboard.",
            max_test_cases=invalid_limit,
        )


def test_invalid_scenario_type_is_rejected():
    with pytest.raises(ValueError, match="Unsupported scenario types"):
        generate_test_cases(
            requirement_text="The API endpoint should return valid JSON.",
            scenario_types=["invalid_type"],
        )


def test_empty_scenario_type_selection_is_rejected():
    with pytest.raises(ValueError, match="At least one valid scenario type"):
        generate_test_cases(
            requirement_text="The user can view the dashboard.",
            scenario_types=[],
        )


def test_positive_and_negative_scenarios_are_generated():
    result = generate_test_cases(
        requirement_text="The user can view the dashboard."
    )

    scenario_types = {
        case["scenario_type"] for case in result["test_cases"]
    }

    assert "positive" in scenario_types
    assert "negative" in scenario_types


def test_boundary_scenario_is_generated():
    result = generate_test_cases(
        requirement_text="The user must enter age between 18 and 60."
    )

    assert any(
        case["scenario_type"] == "boundary"
        for case in result["test_cases"]
    )


def test_api_scenario_is_generated():
    result = generate_test_cases(
        requirement_text="The API endpoint should return a valid response."
    )

    assert any(
        case["scenario_type"] == "api"
        for case in result["test_cases"]
    )


def test_integration_scenario_is_generated():
    result = generate_test_cases(
        requirement_text="The application must integrate with an external service."
    )

    assert any(
        case["scenario_type"] == "integration"
        for case in result["test_cases"]
    )


def test_scenario_type_filtering():
    result = generate_test_cases(
        requirement_text="The API endpoint should return a valid response.",
        scenario_types=["api"],
    )

    assert len(result["test_cases"]) > 0
    assert all(
        case["scenario_type"] == "api"
        for case in result["test_cases"]
    )


def test_maximum_test_case_limit_is_enforced():
    result = generate_test_cases(
        requirement_text=(
            "The user can view the dashboard.\n"
            "The API endpoint should return a valid response.\n"
            "The application must integrate with an external service."
        ),
        max_test_cases=2,
    )

    assert len(result["test_cases"]) <= 2


def test_duplicate_test_cases_are_removed():
    result = generate_test_cases(
        requirement_text=(
            "The user can view the dashboard.\n"
            "The user can view the dashboard."
        )
    )

    duplicate_keys = [
        (case["scenario_type"], case["title"].lower())
        for case in result["test_cases"]
    ]

    assert len(duplicate_keys) == len(set(duplicate_keys))


def test_test_case_ids_are_sequential():
    result = generate_test_cases(
        requirement_text=(
            "The API endpoint should return a valid response.\n"
            "The application must integrate with an external service."
        )
    )

    expected_ids = [
        f"TC-GEN-{index:03d}"
        for index in range(1, len(result["test_cases"]) + 1)
    ]

    actual_ids = [
        case["test_case_id"]
        for case in result["test_cases"]
    ]

    assert actual_ids == expected_ids


def test_summary_distribution_matches_generated_cases():
    result = generate_test_cases(
        requirement_text=(
            "The API endpoint should return a valid response.\n"
            "The application must integrate with an external service."
        )
    )

    cases = result["test_cases"]
    distribution = result["summary"]["scenario_type_distribution"]

    for scenario_type, count in distribution.items():
        actual_count = sum(
            1 for case in cases
            if case["scenario_type"] == scenario_type
        )
        assert count == actual_count

    assert result["summary"]["total_test_cases"] == len(cases)


def test_generated_test_case_structure():
    result = generate_test_cases(
        requirement_text="The API endpoint should return a valid response."
    )

    required_fields = {
        "test_case_id",
        "requirement_reference",
        "title",
        "scenario_type",
        "priority",
        "preconditions",
        "test_steps",
        "test_data",
        "expected_result",
        "status",
        "generation_method",
    }

    for case in result["test_cases"]:
        assert required_fields.issubset(case.keys())
        assert case["status"] == "not_executed"
        assert case["generation_method"] == "rule_based"
