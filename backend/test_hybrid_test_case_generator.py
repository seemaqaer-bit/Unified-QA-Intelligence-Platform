
import pytest

import hybrid_test_case_generator as hybrid


def make_scenario(
    title="Verify password reset",
    scenario_type="positive",
):
    return {
        "title": title,
        "description": "User resets password using registered email.",
        "scenario_type": scenario_type,
        "priority": "high",
        "preconditions": "User has a registered email.",
        "test_steps": ["Enter registered email", "Submit request"],
        "test_data": "Registered email address",
        "expected_result": "Password reset request is processed.",
    }


def make_evidence(status="supported"):
    return {
        "status": status,
        "field_results": {},
        "matched_terms": ["password", "email"],
        "unmatched_terms": [],
        "unsupported_numbers": [],
        "additional_actions": [],
    }


def setup_hybrid_mocks(
    monkeypatch,
    scenarios=None,
    evidence_statuses=None,
):
    if scenarios is None:
        scenarios = [make_scenario()]

    if evidence_statuses is None:
        evidence_statuses = ["supported"] * len(scenarios)

    monkeypatch.setattr(
        hybrid,
        "get_provider_status",
        lambda: {
            "provider": "ollama",
            "configured": True,
            "model": "test-model",
        },
    )

    monkeypatch.setattr(
        hybrid,
        "generate_json",
        lambda system_prompt, user_prompt: {
            "scenarios": scenarios
        },
    )

    monkeypatch.setattr(
        hybrid,
        "validate_generated_scenarios",
        lambda source, generated: {
            "results": [
                make_evidence(status)
                for status in evidence_statuses
            ],
            "summary": {
                "approval_recommended": True
            },
        },
    )


def test_empty_requirement_is_rejected():
    with pytest.raises(
        ValueError,
        match="Requirement text or acceptance criteria",
    ):
        hybrid.generate_hybrid_test_cases("")


def test_acceptance_criteria_only_is_accepted(monkeypatch):
    setup_hybrid_mocks(monkeypatch)

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="",
        acceptance_criteria="The user can reset the password.",
    )

    assert result["success"] is True
    assert result["test_cases"]


@pytest.mark.parametrize(
    "invalid_limit",
    [0, -1, 11, True, False, 1.5],
)
def test_invalid_max_scenarios(invalid_limit):
    with pytest.raises(
        ValueError,
        match="max_scenarios",
    ):
        hybrid.generate_hybrid_test_cases(
            requirement_text="The user can reset the password.",
            max_scenarios=invalid_limit,
        )


def test_unconfigured_provider_raises_error(monkeypatch):
    monkeypatch.setattr(
        hybrid,
        "get_provider_status",
        lambda: {
            "provider": "ollama",
            "configured": False,
            "model": None,
        },
    )

    with pytest.raises(hybrid.LLMProviderError):
        hybrid.generate_hybrid_test_cases(
            requirement_text="The user can reset the password."
        )


def test_non_ollama_provider_raises_error(monkeypatch):
    monkeypatch.setattr(
        hybrid,
        "get_provider_status",
        lambda: {
            "provider": "openai",
            "configured": True,
            "model": "test-model",
        },
    )

    with pytest.raises(hybrid.LLMProviderError):
        hybrid.generate_hybrid_test_cases(
            requirement_text="The user can reset the password."
        )


def test_successful_hybrid_generation(monkeypatch):
    setup_hybrid_mocks(monkeypatch)

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    assert result["success"] is True
    assert result["generation_method"] == "ollama_hybrid"
    assert result["provider"] == "ollama"
    assert result["model"] == "test-model"
    assert len(result["test_cases"]) == 1


def test_generated_test_case_structure(monkeypatch):
    setup_hybrid_mocks(monkeypatch)

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    case = result["test_cases"][0]

    required_fields = {
        "test_case_id",
        "requirement_reference",
        "title",
        "description",
        "scenario_type",
        "priority",
        "preconditions",
        "test_steps",
        "test_data",
        "expected_result",
        "field_results",
        "matched_terms",
        "unmatched_terms",
        "unsupported_numbers",
        "additional_actions",
        "evidence_status",
        "approval_eligible",
        "approval_status",
        "status",
        "generation_method",
    }

    assert required_fields.issubset(case.keys())
    assert case["test_case_id"] == "TC-HYB-001"
    assert case["evidence_status"] == "supported"
    assert case["approval_eligible"] is True
    assert case["approval_status"] == "eligible_for_review"
    assert case["status"] == "not_executed"


def test_evidence_status_summary(monkeypatch):
    scenarios = [
        make_scenario("Supported scenario"),
        make_scenario("Review scenario", "negative"),
        make_scenario("Unsupported scenario", "boundary"),
    ]

    setup_hybrid_mocks(
        monkeypatch,
        scenarios,
        ["supported", "needs_review", "unsupported"],
    )

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    summary = result["summary"]

    assert summary["total_test_cases"] == 3
    assert summary["supported"] == 1
    assert summary["needs_review"] == 1
    assert summary["unsupported"] == 1
    assert summary["approval_recommended"] is True


def test_unsupported_scenario_requires_manual_review(monkeypatch):
    setup_hybrid_mocks(
        monkeypatch,
        evidence_statuses=["unsupported"],
    )

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    case = result["test_cases"][0]

    assert case["approval_eligible"] is False
    assert case["approval_status"] == "manual_review_required"


def test_empty_llm_scenarios_returns_failure(monkeypatch):
    setup_hybrid_mocks(monkeypatch, scenarios=[])

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    assert result["success"] is False
    assert result["test_cases"] == []
    assert result["validation"] is None


def test_missing_scenarios_list_raises_error(monkeypatch):
    setup_hybrid_mocks(monkeypatch)

    monkeypatch.setattr(
        hybrid,
        "generate_json",
        lambda system_prompt, user_prompt: {},
    )

    with pytest.raises(
        ValueError,
        match="scenarios list",
    ):
        hybrid.generate_hybrid_test_cases(
            requirement_text="The user can reset the password."
        )


def test_invalid_scenarios_are_filtered(monkeypatch):
    scenarios = [
        make_scenario("Valid scenario"),
        {"title": "", "description": "Missing title"},
        make_scenario("Invalid type", "unknown"),
        "not a dictionary",
    ]

    setup_hybrid_mocks(monkeypatch, scenarios)

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    assert len(result["test_cases"]) == 1
    assert result["test_cases"][0]["title"] == "Valid scenario"


def test_invalid_priority_defaults_to_medium(monkeypatch):
    scenario = make_scenario()
    scenario["priority"] = "critical"

    setup_hybrid_mocks(monkeypatch, [scenario])

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password."
    )

    assert result["test_cases"][0]["priority"] == "medium"


def test_scenario_limit_is_enforced(monkeypatch):
    scenarios = [
        make_scenario(f"Scenario {index}")
        for index in range(1, 4)
    ]

    setup_hybrid_mocks(monkeypatch, scenarios)

    result = hybrid.generate_hybrid_test_cases(
        requirement_text="The user can reset the password.",
        max_scenarios=2,
    )

    assert len(result["test_cases"]) == 2
    assert result["test_cases"][0]["test_case_id"] == "TC-HYB-001"
    assert result["test_cases"][1]["test_case_id"] == "TC-HYB-002"


def test_rule_extraction_failure_is_handled(monkeypatch):
    def failing_extraction(text):
        raise RuntimeError("Rule engine failure")

    result = hybrid._safe_rule_extraction(
        failing_extraction,
        "Sample requirement",
    )

    assert result == []


def test_prompt_contains_source_constraints():
    system_prompt, user_prompt = hybrid._build_prompts(
        requirement="The API endpoint should return valid JSON.",
        acceptance_criteria="HTTP status should be 200.",
        rule_analysis={"actions": [], "numeric_constraints": []},
        max_scenarios=3,
    )

    assert "Do not invent business rules" in system_prompt
    assert "API scenarios" in system_prompt
    assert "The API endpoint should return valid JSON." in user_prompt
    assert "Generate no more than 3" in user_prompt
