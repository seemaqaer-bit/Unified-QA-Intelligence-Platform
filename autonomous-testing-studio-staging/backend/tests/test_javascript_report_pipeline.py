import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.reports.playwright_json_parser import (
    normalize_status,
    extract_error_messages,
    parse_playwright_report,
    validate_javascript_report,
)

from backend.services.javascript_report_ingestion import (
    calculate_file_hash,
    validate_project_url,
    validate_authorization,
    validate_report_test_mapping,
)

from backend.services.javascript_scripts import calculate_script_hash


def make_parsed_report(status="passed", title="Verify login"):
    summary = {
        "total": 1,
        "passed": 0,
        "failed": 0,
        "timed_out": 0,
        "error": 0,
        "skipped": 0,
        "unknown": 0,
        "flaky": 0,
        "total_duration_ms": 100,
    }
    summary[status] = 1

    return {
        "framework": "playwright",
        "engine": "javascript",
        "playwright_version": "1.65.1",
        "summary": summary,
        "results": [
            {
                "test_title": title,
                "status": status,
                "duration_ms": 100,
                "retry_count": 0,
                "attempt_count": 1,
                "flaky": False,
            }
        ],
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("passed", "passed"),
        ("failed", "failed"),
        ("timedOut", "timed_out"),
        ("timedout", "timed_out"),
        ("skipped", "skipped"),
        ("interrupted", "error"),
        ("unexpected-status", "unknown"),
    ],
)
def test_normalize_status(raw, expected):
    assert normalize_status(raw) == expected


def test_extract_error_messages():
    errors = [
        {"message": "Assertion failed"},
        {"stack": "Timeout stack"},
        "Additional error",
    ]

    result = extract_error_messages(errors)

    assert "Assertion failed" in result
    assert "Timeout stack" in result
    assert "Additional error" in result


def test_parse_report_and_detect_flaky_retry(tmp_path):
    source = {
        "config": {"version": "1.65.1"},
        "suites": [
            {
                "title": "Login Suite",
                "file": "tests/login.spec.js",
                "specs": [
                    {
                        "title": "Verify login",
                        "file": "tests/login.spec.js",
                        "line": 10,
                        "column": 1,
                        "tests": [
                            {
                                "status": "flaky",
                                "results": [
                                    {
                                        "status": "failed",
                                        "retry": 0,
                                        "duration": 80,
                                        "errors": [
                                            {"message": "First attempt failed"}
                                        ],
                                    },
                                    {
                                        "status": "passed",
                                        "retry": 1,
                                        "duration": 100,
                                        "errors": [],
                                        "attachments": [
                                            {
                                                "name": "trace",
                                                "contentType": "application/zip",
                                                "path": "trace.zip",
                                            }
                                        ],
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }

    report_path = tmp_path / "playwright-report.json"
    report_path.write_text(json.dumps(source), encoding="utf-8")

    parsed = parse_playwright_report(report_path)

    assert parsed["framework"] == "playwright"
    assert parsed["engine"] == "javascript"
    assert parsed["playwright_version"] == "1.65.1"
    assert parsed["summary"]["total"] == 1
    assert parsed["summary"]["passed"] == 1
    assert parsed["summary"]["flaky"] == 1

    result = parsed["results"][0]

    assert result["status"] == "passed"
    assert result["retry_count"] == 1
    assert result["attempt_count"] == 2
    assert result["flaky"] is True
    assert result["duration_ms"] == 100
    assert result["attachments"][0]["name"] == "trace"


def test_validate_javascript_report_accepts_valid_report():
    report = make_parsed_report()

    result = validate_javascript_report(report)

    assert result["test_title"] == "Verify login"
    assert result["status"] == "passed"


def test_validate_javascript_report_rejects_wrong_framework():
    report = make_parsed_report()
    report["framework"] = "selenium"

    with pytest.raises(ValueError, match="Unsupported test framework"):
        validate_javascript_report(report)


def test_validate_javascript_report_rejects_multiple_results():
    report = make_parsed_report()
    report["results"].append(dict(report["results"][0]))
    report["summary"]["total"] = 2
    report["summary"]["passed"] = 2

    with pytest.raises(ValueError, match="Exactly one test result"):
        validate_javascript_report(report)


def test_validate_javascript_report_rejects_summary_mismatch():
    report = make_parsed_report()
    report["summary"]["passed"] = 0

    with pytest.raises(ValueError, match="summary does not match"):
        validate_javascript_report(report)


def test_report_mapping_accepts_case_and_whitespace_variations():
    result = {"test_title": "  VERIFY   LOGIN "}
    test_case = {"title": "Verify Login"}

    assert validate_report_test_mapping(result, test_case) is True


def test_report_mapping_rejects_different_test_title():
    result = {"test_title": "Verify dashboard"}
    test_case = {"title": "Verify login"}

    with pytest.raises(ValueError, match="does not match"):
        validate_report_test_mapping(result, test_case)


@pytest.mark.parametrize(
    ("url", "environment"),
    [
        ("https://example.org/", "test"),
        ("https://example.org/", "staging"),
        ("http://localhost:8080/", "test"),
    ],
)
def test_validate_project_url_accepts_supported_environment(url, environment):
    validate_project_url(url, environment)


@pytest.mark.parametrize(
    ("url", "environment"),
    [
        ("https://example.org/", "production"),
        ("ftp://example.org/", "test"),
        ("https://user:password@example.org/", "staging"),
        ("", "test"),
    ],
)
def test_validate_project_url_rejects_invalid_configuration(url, environment):
    with pytest.raises(ValueError):
        validate_project_url(url, environment)


def test_script_hash_is_deterministic():
    script = "test('login', async () => {})"

    first = calculate_script_hash(script)
    second = calculate_script_hash(script)

    assert first == second
    assert len(first) == 64


def test_script_hash_changes_when_content_changes():
    first = calculate_script_hash("const value = 1;")
    second = calculate_script_hash("const value = 2;")

    assert first != second


def test_report_file_hash(tmp_path):
    report_path = tmp_path / "report.json"
    report_path.write_text('{"status":"passed"}', encoding="utf-8")

    first = calculate_file_hash(report_path)
    second = calculate_file_hash(report_path)

    assert first == second
    assert len(first) == 64


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    def execute(self, query, parameters=()):
        self.statements.append((query, parameters))

        if "FROM project_test_authorizations" in query:
            return FakeCursor(self.rows)

        return FakeCursor([])


def test_validate_authorization_returns_active_record():
    authorization = {
        "id": 10,
        "expires_at": (
            datetime.now(timezone.utc) + timedelta(hours=1)
        ).isoformat(),
    }

    conn = FakeConnection([authorization])

    project = {
        "id": 2,
        "application_url": "https://example.org/",
        "environment": "staging",
    }

    result = validate_authorization(conn, project)

    assert result == authorization
    assert len(conn.statements) == 1


def test_validate_authorization_rejects_expired_record():
    authorization = {
        "id": 11,
        "expires_at": (
            datetime.now(timezone.utc) - timedelta(hours=1)
        ).isoformat(),
    }

    conn = FakeConnection([authorization])

    project = {
        "id": 2,
        "application_url": "https://example.org/",
        "environment": "staging",
    }

    result = validate_authorization(conn, project)

    assert result is None
    assert len(conn.statements) == 3
    assert any(
        "UPDATE project_test_authorizations" in query
        for query, _ in conn.statements
    )
    assert any(
        "INSERT INTO project_authorization_events" in query
        for query, _ in conn.statements
    )


def test_validate_authorization_rejects_missing_record():
    conn = FakeConnection([])

    project = {
        "id": 2,
        "application_url": "https://example.org/",
        "environment": "staging",
    }

    assert validate_authorization(conn, project) is None
