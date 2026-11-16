
import json
import os
import re
from urllib.parse import urlparse


SUPPORTED_ACTIONS = {
    "navigate",
    "fill",
    "click",
    "expect_visible",
    "expect_text",
    "expect_url"
}

ASSERTION_ACTIONS = {
    "expect_visible",
    "expect_text",
    "expect_url"
}

PLACEHOLDER_MARKERS = {
    "example.com",
    "example.org",
    "valid test-account password",
    "valid test data as required",
    "placeholder",
    "replace with"
}


def parse_test_steps(raw_steps):
    """Parse stored test steps without executing them."""

    if isinstance(raw_steps, str):
        try:
            raw_steps = json.loads(raw_steps)
        except (TypeError, json.JSONDecodeError):
            return []

    return raw_steps if isinstance(raw_steps, list) else []


def assess_test_case_readiness(
    test_case: dict,
    application_url: str,
    environment: str,
    authorization_confirmed: bool = False
) -> dict:

    blockers = []
    steps = parse_test_steps(test_case.get("execution_steps"))

    # 1. Test case approval
    if test_case.get("review_status") != "approved":
        blockers.append({
            "code": "TEST_CASE_NOT_APPROVED",
            "message": "Only approved test cases can be executed."
        })

    # 2. Environment validation
    if (environment or "").lower() not in {"test", "staging"}:
        blockers.append({
            "code": "UNSUPPORTED_ENVIRONMENT",
            "message": "Execution is restricted to test or staging environments."
        })

    # 3. Application URL validation
    parsed_url = urlparse(application_url or "")

    if (
        parsed_url.scheme not in {"http", "https"}
        or not parsed_url.hostname
        or parsed_url.username
        or parsed_url.password
    ):
        blockers.append({
            "code": "INVALID_APPLICATION_URL",
            "message": "A valid HTTP or HTTPS application URL is required."
        })

    # 4. Explicit authorization
    if authorization_confirmed is not True:
        blockers.append({
            "code": "AUTHORIZATION_REQUIRED",
            "message": (
                "Explicit authorization to test this application "
                "is required before execution."
            )
        })

    # 5. Structured Playwright steps
    if not steps:
        blockers.append({
            "code": "MISSING_EXECUTION_STEPS",
            "message": "Test case has no structured execution steps."
        })

    elif not all(isinstance(step, dict) for step in steps):
        blockers.append({
            "code": "UNSTRUCTURED_EXECUTION_STEPS",
            "message": (
                "Natural-language steps must be converted into "
                "structured actions with selectors."
            )
        })

    else:
        for index, step in enumerate(steps, start=1):

            action = step.get("action")

            if action not in SUPPORTED_ACTIONS:
                blockers.append({
                    "code": "UNSUPPORTED_ACTION",
                    "step": index,
                    "message": f"Unsupported execution action: {action}"
                })
                continue

            if action in {"fill", "click", "expect_visible", "expect_text"}:
                if not isinstance(step.get("selector"), str) or not step["selector"].strip():
                    blockers.append({
                        "code": "MISSING_SELECTOR",
                        "step": index,
                        "message": "This action requires an element selector."
                    })

            if action == "fill":

                value_env = step.get("value_env")
                value = step.get("value")

                if value_env:
                    if not os.environ.get(value_env):
                        blockers.append({
                            "code": "MISSING_RUNTIME_SECRET",
                            "step": index,
                            "message": (
                                f"Required environment variable "
                                f"'{value_env}' is not configured."
                            )
                        })

                elif value is None or not str(value).strip():
                    blockers.append({
                        "code": "MISSING_INPUT_VALUE",
                        "step": index,
                        "message": "Fill action requires an input value."
                    })

                elif re.search(
                    r"password|passwd|secret|token|api[_-]?key",
                    str(step.get("selector", "")),
                    re.IGNORECASE
                ):
                    blockers.append({
                        "code": "SENSITIVE_VALUE_NOT_SECURE",
                        "step": index,
                        "message": (
                            "Sensitive inputs must use environment-variable "
                            "references instead of literal values."
                        )
                    })

            if action == "expect_text":
                if not isinstance(step.get("text"), str) or not step["text"].strip():
                    blockers.append({
                        "code": "MISSING_EXPECTED_TEXT",
                        "step": index,
                        "message": "Text assertion requires expected text."
                    })

            if action in {"navigate", "expect_url"}:
                if not isinstance(step.get("value"), str) or not step["value"].strip():
                    blockers.append({
                        "code": "MISSING_URL_VALUE",
                        "step": index,
                        "message": "This action requires a URL or relative path."
                    })

        if not any(
            isinstance(step, dict)
            and step.get("action") in ASSERTION_ACTIONS
            for step in steps
        ):
            blockers.append({
                "code": "MISSING_ASSERTION",
                "message": "At least one verifiable expected-result assertion is required."
            })

    # 6. Test data validation
    test_data = str(test_case.get("test_data") or "").lower()

    if not test_data.strip() or any(
        marker in test_data for marker in PLACEHOLDER_MARKERS
    ):
        blockers.append({
            "code": "TEST_DATA_NOT_READY",
            "message": (
                "Replace placeholder test data with authorized test data "
                "or secure runtime test-data references."
            )
        })

    # 7. Expected result validation
    if not str(test_case.get("expected_result") or "").strip():
        blockers.append({
            "code": "MISSING_EXPECTED_RESULT",
            "message": "A verifiable expected result is required."
        })

    return {
        "test_case_id": test_case.get("id"),
        "title": test_case.get("title"),
        "ready": len(blockers) == 0,
        "readiness_status": (
            "ready" if not blockers else "needs_configuration"
        ),
        "blocker_count": len(blockers),
        "blockers": blockers
    }
