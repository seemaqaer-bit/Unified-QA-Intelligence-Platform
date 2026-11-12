import re


FAILURE_RULES = [
    {
        "category": "timeout",
        "keywords": ["timeout", "timed out", "timeoutexception"],
        "cause": "The operation did not complete within the expected time.",
        "recommendation": "Check application response time, wait conditions and network delays.",
        "severity": "high",
        "confidence": 0.90,
        "debugging_steps": [
            "Check test execution logs and timeout duration.",
            "Verify application and API response times.",
            "Review explicit wait conditions.",
            "Check network delays and service availability."
        ],
    },
    {
        "category": "locator",
        "keywords": [
            "nosuchelement",
            "element not found",
            "locator not found",
            "strict mode violation",
        ],
        "cause": "The requested UI element could not be located.",
        "recommendation": "Verify the locator, DOM structure and element visibility.",
        "severity": "medium",
        "confidence": 0.90,
        "debugging_steps": [
            "Verify the locator strategy.",
            "Inspect the current DOM structure.",
            "Check element visibility and enabled state.",
            "Review page loading and synchronization."
        ],
    },

        {
        "category": "authentication",
            "keywords": [
        "login error",
        "login failed",
        "login unauthorized",
        "login returned 401",
        "authentication failed",
        "authentication error",
        "unauthenticated",
        "unauthorized",
        "session expired",
        "invalid credentials",
        "access denied",
            ],
        "cause": "The application may have failed to authenticate the user or maintain a valid session.",
        "recommendation": "Verify login credentials, authentication response, session state and authorization.",
        "severity": "high",
        "confidence": 0.88,
        "debugging_steps": [
            "Verify the username and password used by the test.",
            "Check the login API response and HTTP status.",
            "Verify session cookies, tokens and expiration.",
            "Check whether the user has the required permissions.",
            "Reproduce the login flow and inspect browser or API logs."
        ],
    },
    {
        "category": "assertion",
       "keywords": [
                    "assertionerror",
                    "assertion failed",
                    "expected:",
                    "actual:",
                    "received:",
                    "toequal",
                    "tobe",
                ],
        "cause": "The actual result did not match the expected result.",
        "recommendation": "Verify expected values, actual application behavior and test assertions.",
        "severity": "medium",
        "confidence": 0.85,
        "debugging_steps": [
            "Compare expected and actual values.",
            "Verify test data and application response.",
            "Check assertion conditions and test logic.",
            "Reproduce the failure and inspect execution logs."
        ],
    },
    {
        "category": "network",
        "keywords": [
            "connection refused",
            "connectionerror",
            "network error",
            "connection reset",
        ],
        "cause": "The application or service may be unreachable.",
        "recommendation": "Check server availability, network connectivity and service configuration.",
        "severity": "high",
        "confidence": 0.85,
        "debugging_steps": [
            "Check whether the application server is running.",
            "Verify endpoint and network connectivity.",
            "Review server and proxy logs.",
            "Check firewall and service configuration."
        ],
    },
    {
        "category": "api",
        "keywords": [
            "status code",
            "http error",
            "response code",
            "bad request",
            "internal server error",
            
        ],
        "cause": "The API response may not match the expected behavior.",
        "recommendation": "Verify endpoint, request payload, authentication and HTTP response.",
        "severity": "high",
        "confidence": 0.80,
        "debugging_steps": [
            "Verify API endpoint and HTTP method.",
            "Validate request headers and payload.",
            "Check authentication and authorization.",
            "Review response status code and response body."
        ],
    },
]


FRAMEWORK_INSIGHTS = {
    "playwright": "Review Playwright locator auto-waiting, browser trace, page state and assertion details.",
    "selenium": "Review Selenium WebDriver logs, explicit waits, locator strategy and browser console.",
}

import re


def _extract_expected_actual(error_text: str):
    expected_match = re.search(
        r"Expected:\s*(.*?)\s+(?:Received|Actual):",
        error_text,
        re.IGNORECASE | re.DOTALL
    )

    actual_match = re.search(
        r"(?:Received|Actual):\s*(.*?)(?=\s+(?:Timeout:|Call log:)|$)",
        error_text,
        re.IGNORECASE | re.DOTALL
    )

    def clean_value(value):
        if not value:
            return None

        value = value.strip()

        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in ("'", '"')
        ):
            value = value[1:-1]

        return value or None

    expected_value = clean_value(
        expected_match.group(1) if expected_match else None
    )

    actual_value = clean_value(
        actual_match.group(1) if actual_match else None
    )

    return expected_value, actual_value
import re


def _extract_expected_actual(error_text: str):
    expected_match = re.search(
        r"Expected:\s*(.*?)\s+(?:Received|Actual):",
        error_text,
        re.IGNORECASE | re.DOTALL
    )

    actual_match = re.search(
        r"(?:Received|Actual):\s*(.*?)(?=\s+(?:Timeout:|Call log:)|$)",
        error_text,
        re.IGNORECASE | re.DOTALL
    )

    def clean_value(value):
        if not value:
            return None

        value = value.strip()

        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in ("'", '"')
        ):
            value = value[1:-1]

        return value or None

    expected_value = clean_value(
        expected_match.group(1) if expected_match else None
    )

    actual_value = clean_value(
        actual_match.group(1) if actual_match else None
    )

    return expected_value, actual_value

def analyze_failure(
    error_message: str | None,
    stack_trace: str | None = None,
    framework: str | None = None,
):
    raw_error_text = " ".join(
    filter(None, [error_message, stack_trace])
    )

    error_text = raw_error_text.lower()

    expected_value, actual_value = _extract_expected_actual(
        raw_error_text
    )

    framework_name = (framework or "unknown").strip().lower()

    framework_insight = FRAMEWORK_INSIGHTS.get(
        framework_name,
        "Review framework execution logs, test configuration and environment."
    )

    # Priority 1: Assertion mismatch
    assertion_indicators = [
        "assertionerror",
        "assertion failed",
        "expected:",
        "received:",
        "actual:",
        "tohavetitle",
        "toequal",
        "tobe",
        "expect("
    ]

    is_assertion_failure = any(
        indicator in error_text
        for indicator in assertion_indicators
    ) and (
        "failed" in error_text
        or "expected:" in error_text
        or "received:" in error_text
        or "actual:" in error_text
    )

    if is_assertion_failure:
        selected_rule = next(
            (
                rule for rule in FAILURE_RULES
                if rule["category"] == "assertion"
            ),
            None
        )

        if selected_rule:
            return {
                "framework": framework,
                "failure_category": selected_rule["category"],
                "probable_cause": selected_rule["cause"],
                "root_cause": selected_rule["cause"],
                "severity": selected_rule["severity"],
                "recommendation": selected_rule["recommendation"],
                "qa_recommendation": selected_rule["recommendation"],
                "debugging_steps": selected_rule["debugging_steps"],
                "framework_insight": framework_insight,
                "confidence": selected_rule["confidence"],
                "expected_value": expected_value,
                "actual_value": actual_value,
                "analysis_type": "rule_based",
            }

    # Priority 2: Existing classification rules
    for rule in FAILURE_RULES:
        if any(keyword in error_text for keyword in rule["keywords"]):
            return {
                "framework": framework,
                "failure_category": rule["category"],
                "probable_cause": rule["cause"],
                "root_cause": rule["cause"],
                "severity": rule["severity"],
                "recommendation": rule["recommendation"],
                "qa_recommendation": rule["recommendation"],
                "debugging_steps": rule["debugging_steps"],
                "framework_insight": framework_insight,
                "confidence": rule["confidence"],
                "expected_value": expected_value,
                "actual_value": actual_value,
                "analysis_type": "rule_based",
            }

    # Priority 3: Unknown failure fallback
    return {
        "framework": framework,
        "failure_category": "unknown",
        "probable_cause": "Insufficient information to identify the root cause.",
        "root_cause": "Insufficient information to identify the root cause.",
        "severity": "unknown",
        "recommendation": "Review the complete error message, stack trace and execution logs.",
        "qa_recommendation": "Collect more failure details before deciding the next action.",
        "debugging_steps": [
            "Review the complete error message.",
            "Inspect the stack trace and execution logs.",
            "Check test data and environment configuration.",
            "Reproduce the failure to collect more evidence."
        ],
        "framework_insight": framework_insight,
        "confidence": 0.0,
        "analysis_type": "rule_based",
    }

     
    