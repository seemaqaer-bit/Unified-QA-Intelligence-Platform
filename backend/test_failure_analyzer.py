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
    ],
)
def test_failure_classification(error_message, expected_category):
    result = analyze_failure(
        error_message,
        framework="playwright"
    )

    assert isinstance(result, dict)
    assert result["failure_category"] == expected_category
    assert "confidence" in result
    assert "recommendation" in result


def test_assertion_has_priority_over_timeout():
    result = analyze_failure(
        "expect(page).toHaveTitle(expected) failed "
        "Expected: Wrong Received: Correct Timeout: 5000ms",
        framework="playwright"
    )

    assert result["failure_category"] == "assertion"


def test_empty_error_returns_unknown():
    result = analyze_failure(
        "",
        framework="playwright"
    )

    assert result["failure_category"] == "unknown"


def test_stack_trace_timeout_classification():
    result = analyze_failure(
        "Test execution failed",
        stack_trace="TimeoutError: operation timed out",
        framework="selenium"
    )

    assert result["failure_category"] == "timeout"


def test_framework_insight_is_returned():
    result = analyze_failure(
        "HTTP 500 Internal Server Error",
        framework="playwright"
    )

    assert "Playwright" in result["framework_insight"]
    