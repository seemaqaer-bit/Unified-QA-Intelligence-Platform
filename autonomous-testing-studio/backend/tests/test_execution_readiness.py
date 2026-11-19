
import pytest

from backend.services.execution_readiness import (
    assess_test_case_readiness,
)


def valid_test_case():
    return {
        "id": 10,
        "title": "Verify login page",
        "review_status": "approved",
        "execution_steps": [
            {"action": "navigate", "value": "/login"},
            {"action": "expect_visible", "selector": "h1"},
        ],
        "test_data": "qa-user-001",
        "expected_result": "Login page heading should be visible.",
    }


def assess(test_case=None, **overrides):
    data = valid_test_case()
    if test_case:
        data.update(test_case)

    return assess_test_case_readiness(
        test_case=data,
        application_url=overrides.get(
            "application_url", "http://localhost:8010"
        ),
        environment=overrides.get("environment", "test"),
        authorization_confirmed=overrides.get(
            "authorization_confirmed", True
        ),
    )


def test_valid_test_case_is_ready():
    result = assess()

    assert result["ready"] is True
    assert result["blocker_count"] == 0


@pytest.mark.parametrize(
    "review_status",
    ["draft", "pending", "rejected", None],
)
def test_unapproved_test_case_is_blocked(review_status):
    result = assess({"review_status": review_status})

    assert result["ready"] is False
    assert "TEST_CASE_NOT_APPROVED" in {
        item["code"] for item in result["blockers"]
    }


@pytest.mark.parametrize("environment", ["production", "dev", ""])
def test_unsupported_environment_is_blocked(environment):
    result = assess(environment=environment)

    assert "UNSUPPORTED_ENVIRONMENT" in {
        item["code"] for item in result["blockers"]
    }


@pytest.mark.parametrize(
    "url",
    ["", "ftp://localhost", "https://user:pass@example.org"],
)
def test_invalid_application_url_is_blocked(url):
    result = assess(application_url=url)

    assert "INVALID_APPLICATION_URL" in {
        item["code"] for item in result["blockers"]
    }


def test_missing_authorization_is_blocked():
    result = assess(authorization_confirmed=False)

    assert "AUTHORIZATION_REQUIRED" in {
        item["code"] for item in result["blockers"]
    }


def test_missing_execution_steps_is_blocked():
    result = assess({"execution_steps": []})

    assert "MISSING_EXECUTION_STEPS" in {
        item["code"] for item in result["blockers"]
    }


def test_unsupported_execution_action_is_blocked():
    result = assess({
        "execution_steps": [{"action": "delete_database"}]
    })

    assert "UNSUPPORTED_ACTION" in {
        item["code"] for item in result["blockers"]
    }


def test_missing_assertion_is_blocked():
    result = assess({
        "execution_steps": [
            {"action": "navigate", "value": "/login"}
        ]
    })

    assert "MISSING_ASSERTION" in {
        item["code"] for item in result["blockers"]
    }


def test_placeholder_test_data_is_blocked():
    result = assess({"test_data": "replace with valid test data"})

    assert "TEST_DATA_NOT_READY" in {
        item["code"] for item in result["blockers"]
    }


def test_missing_expected_result_is_blocked():
    result = assess({"expected_result": ""})

    assert "MISSING_EXPECTED_RESULT" in {
        item["code"] for item in result["blockers"]
    }


def test_fill_action_requires_selector_and_value():
    result = assess({
        "execution_steps": [
            {"action": "fill", "selector": "", "value": ""},
            {"action": "expect_visible", "selector": "h1"},
        ]
    })

    codes = {item["code"] for item in result["blockers"]}

    assert "MISSING_SELECTOR" in codes
    assert "MISSING_INPUT_VALUE" in codes
@pytest.mark.parametrize(
    "action",
    [
        ["click", "delete"],
        {"unexpected": "value"},
        None,
        123,
    ],
)
def test_malformed_execution_action_is_blocked(action):
    result = assess({
        "execution_steps": [
            {"action": action},
            {"action": "expect_visible", "selector": "h1"},
        ]
    })

    assert result["ready"] is False
    assert "UNSUPPORTED_ACTION" in {
        item["code"] for item in result["blockers"]
    }