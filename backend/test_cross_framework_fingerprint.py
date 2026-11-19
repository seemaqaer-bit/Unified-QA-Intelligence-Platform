from failure_fingerprint import (
    generate_failure_fingerprint,
    generate_cross_framework_fingerprint,
    normalize_error
)


def test_same_error_matches_across_frameworks():
    selenium_error = generate_cross_framework_fingerprint(
        "assertion",
        "Expected 200 but received 500"
    )

    playwright_error = generate_cross_framework_fingerprint(
        "assertion",
        " EXPECTED 200   BUT RECEIVED 500 "
    )

    api_error = generate_cross_framework_fingerprint(
        "assertion",
        "Expected 200 but received 500"
    )

    assert selenium_error is not None
    assert selenium_error["fingerprint"] == playwright_error["fingerprint"]
    assert selenium_error["fingerprint"] == api_error["fingerprint"]


def test_different_failure_categories_remain_separate():
    assertion = generate_cross_framework_fingerprint(
        "assertion",
        "Expected 200 but received 500"
    )

    timeout = generate_cross_framework_fingerprint(
        "timeout",
        "Expected 200 but received 500"
    )

    assert assertion["fingerprint"] != timeout["fingerprint"]


def test_different_errors_remain_separate():
    first = generate_cross_framework_fingerprint(
        "assertion",
        "Username is invalid"
    )

    second = generate_cross_framework_fingerprint(
        "assertion",
        "Password is invalid"
    )

    assert first["fingerprint"] != second["fingerprint"]


def test_missing_failure_details_return_none():
    result = generate_cross_framework_fingerprint(
        "assertion",
        None,
        None
    )

    assert result is None


def test_existing_fingerprint_remains_framework_specific():
    selenium = generate_failure_fingerprint(
        "selenium",
        "assertion",
        "Username is invalid"
    )

    playwright = generate_failure_fingerprint(
        "playwright",
        "assertion",
        "Username is invalid"
    )

    assert selenium["fingerprint"] != playwright["fingerprint"]
def test_playwright_timeout_metadata_does_not_change_fingerprint():
    first = normalize_error("""
        Error: expect(page).toHaveTitle(expected) failed
        Expected: "Dashboard"
        Received: "Login"
        timeout: 5000ms
        Call log:
        - expect.toHaveTitle with timeout 5000ms
    """)

    second = normalize_error("""
        Error: expect(page).toHaveTitle(expected) failed
        Expected: "Dashboard"
        Received: "Login"
        timeout: 10000ms
        Call log:
        - expect.toHaveTitle with timeout 10000ms
    """)

    assert first == second


def test_playwright_html_details_do_not_change_fingerprint():
    first = normalize_error("""
        Assertion failed: expected Dashboard
        Received Login
        <html class="page-one">
        <body>First page</body>
        </html>
    """)

    second = normalize_error("""
        Assertion failed: expected Dashboard
        Received Login
        <html class="page-two">
        <body>Second page</body>
        </html>
    """)

    assert first == second


def test_different_expected_and_actual_values_remain_separate():
    first = generate_cross_framework_fingerprint(
        "assertion",
        "Expected Dashboard but received Login"
    )

    second = generate_cross_framework_fingerprint(
        "assertion",
        "Expected Dashboard but received Home"
    )

    assert first["fingerprint"] != second["fingerprint"]
