
import json
from typing import Any

from llm_provider import (
    generate_json,
    get_provider_status,
    LLMProviderError,
)

from requirement_rule_engine import (
    extract_actions,
    extract_numeric_constraints,
)

from requirement_evidence_validator import (
    validate_generated_scenarios,
)


ALLOWED_SCENARIO_TYPES = {
    "positive",
    "negative",
    "boundary",
    "api",
    "integration",
}


def _safe_rule_extraction(function, text: str) -> Any:
    """Run rule extraction safely."""

    try:
        result = function(text)

        # Ensure the result can be serialized into JSON.
        return json.loads(json.dumps(result, default=str))

    except Exception:
        return []


def _build_rule_analysis(requirement: str) -> dict:
    """Extract requirement evidence using the existing rule engine."""

    return {
        "actions": _safe_rule_extraction(
            extract_actions,
            requirement,
        ),
        "numeric_constraints": _safe_rule_extraction(
            extract_numeric_constraints,
            requirement,
        ),
    }


def _build_prompts(
    requirement: str,
    acceptance_criteria: str,
    rule_analysis: dict,
    max_scenarios: int,
) -> tuple[str, str]:

    system_prompt = """
You are a software QA test scenario generation assistant.

Your task is to generate test scenarios using only the
requirements and acceptance criteria supplied by the user.

STRICT RULES:

1. Do not invent business rules.
2. Do not invent numeric limits or validation constraints.
3. Do not assume fields, buttons, endpoints or workflows
   that are not mentioned in the source.
4. Do not assume a successful outcome unless the requirement
   supports that outcome.
5. Negative scenarios must be based on explicit requirements
   or clearly identified requirement conditions.
6. Boundary scenarios must use numeric or range constraints
   explicitly provided in the source.
7. API scenarios must only be generated when API behavior
   is mentioned.
8. Integration scenarios must only be generated when
   integration behavior is mentioned.
9. If a scenario cannot be supported by the source,
   do not present it as a confirmed requirement.
10. Return valid JSON only.

Use this JSON structure:

{
  "scenarios": [
    {
      "title": "Scenario title",
      "description": "Scenario description",
      "scenario_type": "positive",
      "priority": "high",
      "preconditions": "Preconditions supported by the source",
      "test_steps": [
        "Step 1",
        "Step 2"
      ],
      "test_data": "Data supported by the source",
      "expected_result": "Expected result supported by the source"
    }
  ]
}

Allowed scenario_type values:
positive, negative, boundary, api, integration.

Do not include Markdown or explanations outside JSON.
"""

    user_prompt = f"""
SOURCE REQUIREMENT:

{requirement}

ACCEPTANCE CRITERIA:

{acceptance_criteria or "Not provided."}

RULE ENGINE ANALYSIS:

{json.dumps(rule_analysis, ensure_ascii=False, default=str)}

Generate no more than {max_scenarios} test scenarios.

Prioritize scenarios that are directly supported by the source.

Do not create boundary, API or integration scenarios
unless the source contains relevant evidence.
"""

    return system_prompt, user_prompt


def _normalize_scenarios(
    llm_response: dict,
    max_scenarios: int,
) -> list[dict]:

    raw_scenarios = llm_response.get("scenarios")

    if not isinstance(raw_scenarios, list):
        raise ValueError(
            "LLM response must contain a scenarios list."
        )

    normalized = []

    for item in raw_scenarios:

        if not isinstance(item, dict):
            continue

        title = str(item.get("title", "")).strip()
        description = str(
            item.get("description", "")
        ).strip()

        scenario_type = str(
            item.get("scenario_type", "")
        ).strip().lower()

        if not title or not description:
            continue

        if scenario_type not in ALLOWED_SCENARIO_TYPES:
            continue

        steps = item.get("test_steps", [])

        if not isinstance(steps, list):
            steps = []

        steps = [
            str(step).strip()
            for step in steps
            if str(step).strip()
        ]

        priority = str(
            item.get("priority", "medium")
        ).strip().lower()

        if priority not in ("high", "medium", "low"):
            priority = "medium"

        normalized.append({
            "title": title,
            "description": description,
            "scenario_type": scenario_type,
            "priority": priority,
            "preconditions": str(
                item.get("preconditions", "")
            ).strip(),
            "test_steps": steps,
            "test_data": str(
                item.get("test_data", "")
            ).strip(),
            "expected_result": str(
                item.get("expected_result", "")
            ).strip(),
        })

        if len(normalized) >= max_scenarios:
            break

    return normalized


def generate_hybrid_test_cases(
    requirement_text: str,
    acceptance_criteria: str = "",
    max_scenarios: int = 5,
) -> dict:

    requirement = str(requirement_text or "").strip()
    acceptance = str(acceptance_criteria or "").strip()

    if not requirement and not acceptance:
        raise ValueError(
            "Requirement text or acceptance criteria is required."
        )

    if (
        not isinstance(max_scenarios, int)
        or isinstance(max_scenarios, bool)
        or not 1 <= max_scenarios <= 10
    ):
        raise ValueError(
            "max_scenarios must be between 1 and 10."
        )

    provider_status = get_provider_status()

    if (
        provider_status["provider"] != "ollama"
        or not provider_status["configured"]
    ):
        raise LLMProviderError(
            "Ollama is not configured. "
            "Configure the local Ollama provider first."
        )

    source_text = "\n".join(
        part for part in (requirement, acceptance)
        if part
    )

    # Stage 1: Deterministic requirement analysis.
    rule_analysis = _build_rule_analysis(source_text)

    # Stage 2: Prepare LLM prompts.
    system_prompt, user_prompt = _build_prompts(
        requirement,
        acceptance,
        rule_analysis,
        max_scenarios,
    )

    # Stage 3: Generate scenarios locally.
    llm_response = generate_json(
        system_prompt,
        user_prompt,
    )

    # Stage 4: Validate the LLM response structure.
    scenarios = _normalize_scenarios(
        llm_response,
        max_scenarios,
    )

    if not scenarios:
        return {
            "success": False,
            "generation_method": "ollama_hybrid",
            "message": (
                "Ollama returned no valid test scenarios."
            ),
            "test_cases": [],
            "validation": None,
        }

    # Stage 5: Validate scenario descriptions against
    # the original requirement and acceptance criteria.
    evidence_input = scenarios

    validation = validate_generated_scenarios(
        source_text,
        evidence_input,
    )

    validation_results = validation["results"]

    # Stage 6: Build structured test cases.
    test_cases = []

    for index, scenario in enumerate(scenarios, start=1):

        evidence = validation_results[index - 1]

        status = evidence["status"]

        test_case = {
                "test_case_id": f"TC-HYB-{index:03d}",
                "requirement_reference": source_text[:200],
                **scenario,
                "field_results": evidence["field_results"],
                "matched_terms": evidence["matched_terms"],
                "unmatched_terms": evidence["unmatched_terms"],
                "unsupported_numbers": evidence["unsupported_numbers"],
                "additional_actions": evidence["additional_actions"],
                "evidence_status": status,
                "approval_eligible": status == "supported",
                "approval_status": (
                    "eligible_for_review"
                    if status == "supported"
                    else "manual_review_required"
                ),
                "status": "not_executed",
                "generation_method": "ollama_hybrid",
            }

        test_cases.append(test_case)

    summary = {
        "total_test_cases": len(test_cases),
        "supported": sum(
            1 for case in test_cases
            if case["evidence_status"] == "supported"
        ),
        "needs_review": sum(
            1 for case in test_cases
            if case["evidence_status"] == "needs_review"
        ),
        "unsupported": sum(
            1 for case in test_cases
            if case["evidence_status"] == "unsupported"
        ),
        "approval_recommended": validation[
            "summary"
        ]["approval_recommended"],
    }

    return {
        "success": True,
        "generation_method": "ollama_hybrid",
        "provider": provider_status["provider"],
        "model": provider_status["model"],
        "rule_analysis": rule_analysis,
        "summary": summary,
        "validation": validation["summary"],
        "test_cases": test_cases,
        "message": (
            "Hybrid test case generation completed. "
            "Review evidence status before approving scenarios."
        ),
    }


if __name__ == "__main__":

    sample_requirement = (
        "The system should allow users to reset their "
        "password using a registered email address."
    )

    result = generate_hybrid_test_cases(
        requirement_text=sample_requirement,
        max_scenarios=5,
    )

    print(
        json.dumps(
            result,
            indent=4,
            ensure_ascii=False,
        )
    )
