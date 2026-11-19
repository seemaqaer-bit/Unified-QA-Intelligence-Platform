
import pytest

from failure_analyzer import analyze_failure


@pytest.mark.parametrize(
    "error_message, expected_category",
    [
        ("HTTP 500 Internal Server Error", "api"),
        ("ConnectionError: connection refused", "network"),
        ("Unexpected issue occurred while processing test", "unknown"),
        ("TimeoutError: operation timed out", "timeout"),
        ("NoSuchElementException: element not found", "locator"),
        (
            "expect(page).toHaveTitle(expected) failed "
            "Expected: Wrong Received: Correct Timeout: 5000ms",
            "assertion",
        ),
        ("Login failed: invalid credentials", "authentication"),
        ("Authentication failed: session expired", "authentication"),
        ("HTTP 401 Unauthorized", "authentication"),
    ],
)
def test_failure_classification(error_message, expected_category):
    result = analyze_failure(error_message, framework="playwright")
    ("Login failed: invalid credentials", "authentication"),
    ("Authentication failed: session expired", "authentication"),
    ("HTTP 401 Unauthorized", "authentication"),
    "assertion",
    assert isinstance(result, dict)
    assert result["failure_category"] == expected_category
    assert "confidence" in result
    assert "recommendation" in result


def test_assertion_has_priority_over_timeout():
    result = analyze_failure(
        "expect(page).toHaveTitle(expected) failed "
        "Expected: Wrong Received: Correct Timeout: 5000ms",
        framework="playwright",
    )

    assert result["failure_category"] == "assertion"


def test_empty_error_returns_unknown():
    result = analyze_failure("", framework="playwright")

    assert result["failure_category"] == "unknown"


def test_stack_trace_timeout_classification():
    result = analyze_failure(
        "Test execution failed",
        stack_trace="TimeoutError: operation timed out",
        framework="selenium",
    )

    assert result["failure_category"] == "timeout"


def test_framework_insight_is_returned():
    result = analyze_failure(
        "HTTP 500 Internal Server Error",
        framework="playwright",
    )
    assert "Playwright" in result["framework_insight"]

def test_authentication_has_priority_over_api():
    result = analyze_failure(
        "HTTP 401 Unauthorized",
        framework="playwright",
    )

    assert result["failure_category"] == "authentication"
    assert result["severity"] == "high"
    assert result["confidence"] == 0.88
def test_assertion_expected_and_actual_values():
    result = analyze_failure(
        'expect(page).toHaveTitle(expected) failed '
        'Expected: "This title should not exist" '
        'Received: "Fast and reliable end-to-end testing"',
        framework="playwright",
    )

    assert result["failure_category"] == "assertion"
    assert result["expected_value"] == "This title should not exist"
    assert result["actual_value"] == "Fast and reliable end-to-end testing"


def test_non_assertion_has_no_expected_actual_values():
    result = analyze_failure(
        "TimeoutError: operation timed out",
        framework="playwright",
    )

    assert result["expected_value"] is None
    assert result["actual_value"] is None
def test_playwright_assertion_timeout_is_classified_as_assertion():
    result = analyze_failure(
        "expect(page).toHaveTitle(expected) failed "
        "Expected: Home Received: Login Timeout: 5000ms",
        framework="playwright",
    )

    assert result["failure_category"] == "assertion"


def test_explicit_timeout_error_is_classified_as_timeout():
    result = analyze_failure(
        "TimeoutError: locator.click: Timeout 5000ms exceeded",
        framework="playwright",
    )

    assert result["failure_category"] == "timeout"
def test_api_validation_assertion_extracts_expected_and_actual():
    result = analyze_failure(
        "Validation failed: expected Incorrect Expected Name, received Leanne Graham.",
        framework="api",
    )

    assert result["failure_category"] == "assertion"
    assert result["expected_value"] == "Incorrect Expected Name"
    assert result["actual_value"] == "Leanne Graham"
    assert result["confidence"] > 0   