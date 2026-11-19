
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

# Keep these limits aligned with playwright_runner.py.
MAX_EXECUTION_STEPS = 25
MAX_SELECTOR_LENGTH = 1000
MAX_TEXT_LENGTH = 10000
MAX_INPUT_VALUE_LENGTH = 10000
MAX_NAVIGATION_PATH_LENGTH = 2048

ENVIRONMENT_VARIABLE_PATTERN = re.compile(
    r"[A-Z_][A-Z0-9_]*"
)

PLACEHOLDER_MARKERS = {
    "example.com",
    "example.org",
    "valid test-account password",
    "valid test data as required",
    "placeholder",
    "replace with"
}

SENSITIVE_SELECTOR_PATTERN = re.compile(
    r"password|passwd|secret|token|api[_-]?key",
    re.IGNORECASE
)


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
            "message": (
                "Execution is restricted to test or staging environments."
            )
        })

    # 3. Application URL validation
    parsed_url = urlparse(application_url or "")

    if (
        parsed_url.scheme not in {"http", "https"}
        or not parsed_url.hostname
        or parsed_url.username
        or parsed_url.password
        or (
            parsed_url.scheme == "http"
            and parsed_url.hostname not in {
                "localhost",
                "127.0.0.1",
                "::1"
            }
        )
    ):
        blockers.append({
            "code": "INVALID_APPLICATION_URL",
            "message": (
                "HTTPS is required for remote test applications. "
                "HTTP is allowed only for local testing."
            )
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

    elif len(steps) > MAX_EXECUTION_STEPS:
        blockers.append({
            "code": "TOO_MANY_EXECUTION_STEPS",
            "message": (
                f"Maximum {MAX_EXECUTION_STEPS} execution steps are allowed."
            )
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

            if not isinstance(action, str) or action not in SUPPORTED_ACTIONS:
                raise ValueError(
                f"Unsupported execution action at step {index}."
            )

            if not isinstance(action, str) or action not in SUPPORTED_ACTIONS:
                blockers.append({
                    "code": "UNSUPPORTED_ACTION",
                    "step": index,
                    "message": "Unsupported or invalid execution action."
                })
                continue

            # Selector validation
            selector = step.get("selector")
            selector_valid = True

            if action in {
                "fill",
                "click",
                "expect_visible",
                "expect_text"
            }:
                if not isinstance(selector, str) or not selector.strip():
                    selector_valid = False
                    blockers.append({
                        "code": "MISSING_SELECTOR",
                        "step": index,
                        "message": (
                            "This action requires an element selector."
                        )
                    })

                elif len(selector) > MAX_SELECTOR_LENGTH:
                    selector_valid = False
                    blockers.append({
                        "code": "SELECTOR_TOO_LONG",
                        "step": index,
                        "message": (
                            f"Selector cannot exceed "
                            f"{MAX_SELECTOR_LENGTH} characters."
                        )
                    })

            # Fill action validation
            if action == "fill":

                value_env = step.get("value_env")
                value = step.get("value")

                if value_env:

                    if (
                        not isinstance(value_env, str)
                        or not ENVIRONMENT_VARIABLE_PATTERN.fullmatch(
                            value_env
                        )
                    ):
                        blockers.append({
                            "code": "INVALID_RUNTIME_SECRET_REFERENCE",
                            "step": index,
                            "message": (
                                "Runtime secret reference must be a valid "
                                "environment variable name."
                            )
                        })

                    elif not os.environ.get(value_env):
                        blockers.append({
                            "code": "MISSING_RUNTIME_SECRET",
                            "step": index,
                            "message": (
                                "A required runtime environment variable "
                                "is not configured."
                            )
                        })

                elif value is None or not str(value).strip():
                    blockers.append({
                        "code": "MISSING_INPUT_VALUE",
                        "step": index,
                        "message": "Fill action requires an input value."
                    })

                elif len(str(value)) > MAX_INPUT_VALUE_LENGTH:
                    blockers.append({
                        "code": "INPUT_VALUE_TOO_LONG",
                        "step": index,
                        "message": (
                            f"Input value cannot exceed "
                            f"{MAX_INPUT_VALUE_LENGTH} characters."
                        )
                    })

                elif (
                    selector_valid
                    and SENSITIVE_SELECTOR_PATTERN.search(selector)
                ):
                    blockers.append({
                        "code": "SENSITIVE_VALUE_NOT_SECURE",
                        "step": index,
                        "message": (
                            "Sensitive inputs must use environment-variable "
                            "references instead of literal values."
                        )
                    })

            # Expected text validation
            if action == "expect_text":
                expected_text = step.get("text")

                if (
                    not isinstance(expected_text, str)
                    or not expected_text.strip()
                ):
                    blockers.append({
                        "code": "MISSING_EXPECTED_TEXT",
                        "step": index,
                        "message": (
                            "Text assertion requires expected text."
                        )
                    })

                elif len(expected_text) > MAX_TEXT_LENGTH:
                    blockers.append({
                        "code": "EXPECTED_TEXT_TOO_LONG",
                        "step": index,
                        "message": (
                            f"Expected text cannot exceed "
                            f"{MAX_TEXT_LENGTH} characters."
                        )
                    })

            # Navigation and URL assertion validation
            if action in {"navigate", "expect_url"}:
                url_value = step.get("value")

                if (
                    not isinstance(url_value, str)
                    or not url_value.strip()
                ):
                    blockers.append({
                        "code": "MISSING_URL_VALUE",
                        "step": index,
                        "message": (
                            "This action requires a URL or relative path."
                        )
                    })

                elif len(url_value) > MAX_NAVIGATION_PATH_LENGTH:
                    blockers.append({
                        "code": "URL_VALUE_TOO_LONG",
                        "step": index,
                        "message": (
                            f"URL value cannot exceed "
                            f"{MAX_NAVIGATION_PATH_LENGTH} characters."
                        )
                    })

                elif action == "navigate" and (
                    not url_value.startswith("/")
                    or url_value.startswith("//")
                    or "\\" in url_value
                ):
                    blockers.append({
                        "code": "INVALID_NAVIGATION_PATH",
                        "step": index,
                        "message": (
                            "Navigation must use a safe relative path "
                            "on the authorized application origin."
                        )
                    })

        # At least one assertion is required
        if not any(
            isinstance(step, dict)
            and isinstance(step.get("action"), str)
            and step.get("action") in ASSERTION_ACTIONS
            for step in steps
        ):
            blockers.append({
                "code": "MISSING_ASSERTION",
                "message": (
                    "At least one verifiable expected-result assertion "
                    "is required."
                )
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
