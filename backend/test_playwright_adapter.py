
import pytest

from adapters.playwright_adapter import PlaywrightAdapter
import inspect
from adapters.playwright_adapter import PlaywrightAdapter

print("ADAPTER FILE:", inspect.getfile(PlaywrightAdapter))


report = {
    "suites": [
        {
            "title": "Login Tests",
            "specs": [
                {
                    "title": "Valid Login",
                    "id": "TC-001",
                    "tests": [
                        {
                            "projectName": "chromium",
                            "results": [
                                {"status": "passed", "duration": 1200}
                            ]
                        }
                    ]
                },
                {
                    "title": "Invalid Login",
                    "id": "TC-002",
                    "tests": [
                        {
                            "projectName": "chromium",
                            "results": [
                                {
                                    "status": "failed",
                                    "duration": 900,
                                   "errors": [
                                        {
                                            "message": (
                                                'expect(page).toHaveTitle(expected) failed\n'
                                                'Expected: "Expected title"\n'
                                                'Received: "Actual title"\n'
                                                'Timeout: 5000ms'
                                            ),
                                            "stack": "Sample stack trace",
                                            "location": {
                                                "file": "tests/login.spec.js",
                                                "line": 25,
                                                "column": 12
                                            }
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                },
                {
                    "title": "Skipped Login",
                    "id": "TC-003",
                    "tests": [
                        {
                            "projectName": "chromium",
                            "results": [
                                {"status": "skipped", "duration": 0}
                            ]
                        }
                    ]
                },
                {
                    "title": "Timeout Login",
                    "id": "TC-004",
                    "tests": [
                        {
                            "projectName": "chromium",
                            "results": [
                                {
                                    "status": "timedOut",
                                    "duration": 30000,
                                    "error": {
                                        "message": "Test timeout exceeded"
                                    }
                                }
                            ]
                        }
                    ]
                },
                {
                    "title": "Retry Login",
                    "id": "TC-005",
                    "tests": [
                        {
                            "projectName": "chromium",
                            "results": [
                                {
                                    "status": "failed",
                                    "retry": 0,
                                    "duration": 800
                                },
                                {
                                    "status": "passed",
                                    "retry": 1,
                                    "duration": 1000
                                }
                            ]
                        }
                    ]
                }
            ]
        }
    ]
}


adapter = PlaywrightAdapter()

parsed_data = adapter.parse(report, "json")
print("\n--- DEBUG: PLAYWRIGHT REPORT STRUCTURE ---")

print("Parsed data type:", type(parsed_data))
print("Top-level keys:", parsed_data.keys())

suites = parsed_data.get("suites", [])

print("Total suites:", len(suites))

for suite in suites:
    print("Suite title:", suite.get("title"))
    print("Specs count:", len(suite.get("specs", [])))

    for spec in suite.get("specs", []):
        print(
            "Spec:",
            spec.get("title"),
            "| Tests:",
            len(spec.get("tests", []))
        )

normalized_run = adapter.normalize(
    parsed_data,
    {
        "project": "Unified QA Platform",
        "run_id": "PW-ADAPTER-001",
        "environment": "QA"
    }
)

print("\n--- PLAYWRIGHT ADAPTER TEST RESULTS ---")
print("Framework:", normalized_run.framework)
print("Project:", normalized_run.project)
print("Run ID:", normalized_run.run_id)
print("Environment:", normalized_run.environment)
print("Total Tests:", len(normalized_run.tests))

print("\n--- NORMALIZED TESTS ---")

for test in normalized_run.tests:
    print(
        test.test_id,
        "|",
        test.name,
        "|",
        test.status,
        "| Retry:",
        test.retry_count
    )

expected_statuses = [
    "passed",
    "failed",
    "skipped",
    "timed_out",
    "flaky"
]

actual_statuses = [test.status for test in normalized_run.tests]

# Status validation
#assert actual_statuses == [
#    "passed",
#  "failed",
#   "skipped",
#   "timed_out",
#   "flaky"
#]

# Error extraction validation
assert normalized_run.tests[1].error_message is not None
assert "toHaveTitle" in normalized_run.tests[1].error_message

assert normalized_run.tests[1].stack_trace == "Sample stack trace"

# Source location validation
assert normalized_run.tests[1].source_file == "tests/login.spec.js"
assert normalized_run.tests[1].line_number == 25
assert normalized_run.tests[1].column_number == 12

# Retry validation
assert normalized_run.tests[4].retry_count == 1

# Failure classification validation
assert normalized_run.tests[1].failure_category == "assertion"
assert normalized_run.tests[3].failure_category == "timeout"

print("\nSUCCESS: All adapter tests passed!")
print("SUCCESS: Failure classification verified!")

def test_playwright_report_normalization():
    adapter = PlaywrightAdapter()

    parsed_data = adapter.parse(report, "json")

    normalized_run = adapter.normalize(
        parsed_data,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-ADAPTER-001",
            "environment": "QA"
        }
    )

    assert normalized_run.framework == "playwright"
    assert len(normalized_run.tests) == 5

    assert [test.status for test in normalized_run.tests] == [
        "passed",
        "failed",
        "skipped",
        "timed_out",
        "flaky"
    ]

    assert normalized_run.tests[1].failure_category == "assertion"
    assert normalized_run.tests[1].source_file == "tests/login.spec.js"
    assert normalized_run.tests[1].line_number == 25

    assert normalized_run.tests[4].retry_count == 1

    import pytest


def test_reject_unsupported_report_format():
    adapter = PlaywrightAdapter()

    with pytest.raises(ValueError, match="supports JSON only"):
        adapter.parse({"suites": []}, "xml")


def test_reject_invalid_json():
    adapter = PlaywrightAdapter()

    with pytest.raises(ValueError, match="Invalid JSON report"):
        adapter.parse("{invalid json}", "json")


def test_reject_non_dictionary_report():
    adapter = PlaywrightAdapter()

    with pytest.raises(ValueError, match="must be a JSON object"):
        adapter.parse(["invalid report"], "json")


def test_reject_missing_suites():
    adapter = PlaywrightAdapter()

    with pytest.raises(ValueError, match="suites"):
        adapter.parse({"unexpected": []}, "json")


def test_reject_suites_with_wrong_type():
    adapter = PlaywrightAdapter()

    with pytest.raises(ValueError, match="suites"):
        adapter.parse({"suites": {}}, "json")
def test_reject_invalid_suite_object():
    adapter = PlaywrightAdapter()

    report = {
        "suites": ["invalid suite"]
    }

    with pytest.raises(ValueError, match="suite"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-INVALID-001",
                "environment": "QA"
            }
        )


def test_reject_invalid_spec_object():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": ["invalid spec"]
            }
        ]
    }

    with pytest.raises(ValueError, match="spec"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-INVALID-002",
                "environment": "QA"
            }
        )


def test_reject_invalid_test_object():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Valid Login",
                        "tests": ["invalid test"]
                    }
                ]
            }
        ]
    }

    with pytest.raises(ValueError, match="test"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-INVALID-003",
                "environment": "QA"
            }
        )
def test_reject_empty_results():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [{
            "title": "Login",
            "specs": [{
                "title": "Valid Login",
                "tests": [{"results": []}]
            }]
        }]
    }

    with pytest.raises(ValueError, match="cannot be empty"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-EMPTY-001",
                "environment": "QA"
            }
        )


def test_reject_missing_result_status():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [{
            "title": "Login",
            "specs": [{
                "title": "Valid Login",
                "tests": [{"results": [{"duration": 100}]}]
            }]
        }]
    }

    with pytest.raises(ValueError, match="status is missing"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-STATUS-001",
                "environment": "QA"
            }
        )


def test_reject_unsupported_result_status():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [{
            "title": "Login",
            "specs": [{
                "title": "Valid Login",
                "tests": [{
                    "results": [{"status": "unknown"}]
                }]
            }]
        }]
    }

    with pytest.raises(ValueError, match="unsupported result status"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-STATUS-002",
                "environment": "QA"
            }
        )

def test_normalize_nested_suites():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Authentication",
                "suites": [
                    {
                        "title": "Admin Login",
                        "specs": [
                            {
                                "title": "Valid Admin Login",
                                "id": "TC-NESTED-001",
                                "tests": [
                                    {
                                        "projectName": "chromium",
                                        "results": [
                                            {
                                                "status": "passed",
                                                "duration": 1200
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-NESTED-001",
            "environment": "QA"
        }
    )

    assert len(normalized_run.tests) == 1

    test = normalized_run.tests[0]

    assert test.name == "Authentication > Admin Login > Valid Admin Login"
    assert test.test_id == "TC-NESTED-001::chromium"
    assert test.status == "passed"

def test_normalize_multiple_retry_attempts():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Retry Login",
                        "id": "TC-RETRY-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "retry": 0,
                                        "duration": 500
                                    },
                                    {
                                        "status": "failed",
                                        "retry": 1,
                                        "duration": 600
                                    },
                                    {
                                        "status": "passed",
                                        "retry": 2,
                                        "duration": 700
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-RETRY-001",
            "environment": "QA"
        }
    )

    assert len(normalized_run.tests) == 1

    test = normalized_run.tests[0]

    assert test.status == "flaky"
    assert test.retry_count == 2
    assert test.duration_ms == 1800

def test_reject_invalid_nested_suites_type():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Authentication",
                "suites": "invalid nested suites"
            }
        ]
    }

    with pytest.raises(ValueError, match="nested suites must be a list"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-NESTED-INVALID-001",
                "environment": "QA"
            }
        )

def test_normalize_removes_ansi_codes_from_failure_details():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Invalid Login",
                        "id": "TC-ANSI-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": {
                                            "message": "\x1b[31mAssertionError: Failed\x1b[0m",
                                            "stack": "\x1b[33mSample stack\x1b[0m"
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-ANSI-001",
            "environment": "QA"
        }
    )

    test = normalized_run.tests[0]

    assert test.error_message == "AssertionError: Failed"
    assert test.stack_trace == "Sample stack"
    assert test.failure_category == "assertion"

def test_normalize_same_spec_across_multiple_projects():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-MULTI-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {"status": "passed", "duration": 500}
                                ]
                            },
                            {
                                "projectName": "firefox",
                                "results": [
                                    {"status": "failed", "duration": 700}
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-MULTI-001",
            "environment": "QA"
        }
    )

    assert len(normalized_run.tests) == 2

    tests_by_id = {
        test.test_id: test
        for test in normalized_run.tests
    }

    assert "TC-MULTI-001::chromium" in tests_by_id
    assert "TC-MULTI-001::firefox" in tests_by_id

    assert tests_by_id["TC-MULTI-001::chromium"].status == "passed"
    assert tests_by_id["TC-MULTI-001::firefox"].status == "failed"

def test_duplicate_test_ids_are_detected():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-DUP-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [{"status": "passed"}]
                            }
                        ]
                    },
                    {
                        "title": "Valid Login Duplicate",
                        "id": "TC-DUP-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [{"status": "passed"}]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    with pytest.raises(ValueError, match="Duplicate test ID detected"):
        adapter.normalize(
            report,
            {
                "project": "Unified QA Platform",
                "run_id": "PW-DUP-001",
                "environment": "QA"
            }
        )
@pytest.mark.parametrize(
    "missing_field",
    ["project", "run_id", "environment"]
)
def test_reject_missing_required_metadata(missing_field):
    adapter = PlaywrightAdapter()

    metadata = {
        "project": "Unified QA Platform",
        "run_id": "PW-META-001",
        "environment": "QA"
    }

    metadata.pop(missing_field)

    with pytest.raises(
        ValueError,
        match=f"Missing required metadata: {missing_field}"
    ):
        adapter.normalize({"suites": []}, metadata)
def test_reject_empty_playwright_report():
    adapter = PlaywrightAdapter()

    with pytest.raises(
        ValueError,
        match="report contains no tests"
    ):
        adapter.normalize(
            {"suites": []},
            {
                "project": "Unified QA Platform",
                "run_id": "PW-EMPTY-001",
                "environment": "QA"
            }
        )
def test_normalize_invalid_source_location_values():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Invalid location test",
                        "id": "TC-LOCATION-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "errors": [
                                            {
                                                "message": "Test failed",
                                                "location": {
                                                    "file": "tests/login.spec.js",
                                                    "line": "invalid",
                                                    "column": "12x"
                                                }
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-LOCATION-001",
            "environment": "QA"
        }
    )

    test_result = normalized_run.tests[0]

    assert test_result.source_file == "tests/login.spec.js"
    assert test_result.line_number is None
    assert test_result.column_number is None

def test_normalize_malformed_errors_field():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Malformed error test",
                        "id": "TC-ERROR-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "errors": "Unexpected error format"
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-ERROR-001",
            "environment": "QA"
        }
    )

    test_result = normalized_run.tests[0]

    assert test_result.status == "failed"
    assert test_result.error_message == "Unexpected error format"
@pytest.mark.parametrize(
    "errors_value, expected_message",
    [
        (
            {"message": "Dictionary error message"},
            "Dictionary error message"
        ),
        (None, None)
    ]
)
def test_normalize_non_list_errors_values(errors_value, expected_message):
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Error format test",
                        "id": "TC-ERROR-002",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "errors": errors_value
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-ERROR-002",
            "environment": "QA"
        }
    )

    assert normalized_run.tests[0].error_message == expected_message
def test_normalize_invalid_duration_and_retry_values():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Numeric validation",
                "specs": [
                    {
                        "title": "Invalid numeric values",
                        "id": "TC-NUMERIC-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "duration": "invalid",
                                        "retry": -2
                                    },
                                    {
                                        "status": "passed",
                                        "duration": -500,
                                        "retry": "invalid"
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-NUMERIC-001",
            "environment": "QA"
        }
    )

    test_result = normalized_run.tests[0]

    assert test_result.duration_ms == 0
    assert test_result.retry_count == 0
    assert test_result.status == "flaky"
def test_normalize_interrupted_status_as_failed():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Interrupted Login",
                        "id": "TC-INTERRUPTED-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "interrupted",
                                        "duration": 500
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-INTERRUPTED-001",
            "environment": "QA"
        }
    )

    assert normalized_run.tests[0].status == "failed"
@pytest.mark.parametrize(
    "input_status, expected_status",
    [
        ("PASSED", "passed"),
        ("FAILED", "failed"),
        ("TimedOut", "timed_out"),
        ("SKIPPED", "skipped"),
        ("INTERRUPTED", "failed")
    ]
)
def test_normalize_case_insensitive_status(
    input_status,
    expected_status
):
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Status validation",
                "specs": [
                    {
                        "title": "Case insensitive status",
                        "id": f"TC-CASE-{input_status}",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {"status": input_status}
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-CASE-001",
            "environment": "QA"
        }
    )

    assert normalized_run.tests[0].status == expected_status
def test_normalize_missing_test_id_and_title():
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "file": "tests/login.spec.js",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {"status": "passed"}
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-FALLBACK-001",
            "environment": "QA"
        }
    )

    test_result = normalized_run.tests[0]

    assert test_result.test_id == (
        "tests/login.spec.js::Unnamed test::chromium"
    )
    assert test_result.name == "Authentication > Unnamed test"
    assert test_result.status == "passed"
@pytest.mark.parametrize(
    "title_value",
    ["", None]
)
def test_normalize_empty_or_none_test_title(title_value):
    adapter = PlaywrightAdapter()

    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": title_value,
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {"status": "passed"}
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    normalized_run = adapter.normalize(
        report,
        {
            "project": "Unified QA Platform",
            "run_id": "PW-TITLE-001",
            "environment": "QA"
        }
    )

    assert normalized_run.tests[0].name == (
        "Authentication > Unnamed test"
    )
@pytest.mark.parametrize(
    "suite_title",
    [None, 123, "", "   "]
)
def test_normalize_invalid_suite_title(suite_title):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "suites": [
                    {
                        "title": suite_title,
                        "specs": [
                            {
                                "title": "Valid Login",
                                "id": "TC-SUITE-001",
                                "tests": [
                                    {
                                        "results": [
                                            {
                                                "status": "passed",
                                                "duration": 100
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-SUITE-001",
            "environment": "test"
        }
    )

    assert result.tests[0].name == (
        "Authentication > Valid Login"
    )
@pytest.mark.parametrize(
    "spec_id",
    [123, "", "   "]
)
def test_normalize_invalid_spec_id_uses_fallback(spec_id):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "id": spec_id,
                        "file": "tests/login.spec.js",
                        "title": "Valid Login",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 100
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-INVALID-ID",
            "environment": "test"
        }
    )

    assert result.tests[0].test_id == (
        "tests/login.spec.js::Valid Login"
    )
@pytest.mark.parametrize(
    "project_name",
    [123, None, "   "]
)
def test_normalize_invalid_project_name_is_ignored(project_name):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "file": "tests/login.spec.js",
                        "title": "Valid Login",
                        "tests": [
                            {
                                "projectName": project_name,
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 100
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-PROJECT-NAME",
            "environment": "test"
        }
    )

    assert result.tests[0].test_id == (
        "tests/login.spec.js::Valid Login"
    )
@pytest.mark.parametrize(
    "file_value",
    [123, None, "   "]
)
def test_normalize_invalid_file_uses_fallback(file_value):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "file": file_value,
                        "title": "Valid Login",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 100
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-INVALID-FILE",
            "environment": "test"
        }
    )

    assert result.tests[0].test_id == (
        "playwright::Valid Login"
    )
@pytest.mark.parametrize(
    "file_value",
    [123, None, "   "]
)
def test_normalize_invalid_error_source_file(file_value):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-ERROR-LOCATION",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": {
                                            "message": "AssertionError: Login failed",
                                            "stack": "Test stack trace",
                                            "location": {
                                                "file": file_value,
                                                "line": 10,
                                                "column": 5
                                            }
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-ERROR-LOCATION",
            "environment": "test"
        }
    )

    assert result.tests[0].source_file is None
    assert result.tests[0].line_number == 10
    assert result.tests[0].column_number == 5
def test_normalize_non_string_error_message_and_stack():
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-MALFORMED-ERROR",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": {
                                            "message": {"detail": "Invalid"},
                                            "stack": ["invalid", "stack"]
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-MALFORMED-ERROR",
            "environment": "test"
        }
    )

    assert result.tests[0].error_message is None
    assert result.tests[0].stack_trace is None
@pytest.mark.parametrize(
    "location_value",
    ["invalid location", ["file.js", 10], 123]
)
def test_normalize_malformed_error_location(location_value):
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-MALFORMED-LOCATION",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": {
                                            "message": "AssertionError: Login failed",
                                            "location": location_value
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-MALFORMED-LOCATION",
            "environment": "test"
        }
    )

    assert result.tests[0].source_file is None
    assert result.tests[0].line_number is None
    assert result.tests[0].column_number is None
def test_normalize_uses_error_value_when_message_is_empty():
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-ERROR-VALUE",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": {
                                            "message": "",
                                            "value": "Login assertion failed"
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-ERROR-VALUE",
            "environment": "test"
        }
    )

    assert result.tests[0].error_message == "Login assertion failed"
def test_normalize_skips_malformed_error_and_uses_next_valid_error():
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-MULTIPLE-ERRORS",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "errors": [
                                            {
                                                "message": {
                                                    "invalid": "error"
                                                }
                                            },
                                            {
                                                "message": "Valid assertion failure",
                                                "stack": "Valid stack trace"
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-MULTIPLE-ERRORS",
            "environment": "test"
        }
    )

    assert result.tests[0].error_message == "Valid assertion failure"
    assert result.tests[0].stack_trace == "Valid stack trace"
def test_normalize_uses_errors_list_when_primary_error_is_empty():
    report = {
        "suites": [
            {
                "title": "Authentication",
                "specs": [
                    {
                        "title": "Login",
                        "id": "TC-EMPTY-PRIMARY-ERROR",
                        "tests": [
                            {
                                "results": [
                                    {
                                        "status": "failed",
                                        "error": "",
                                        "errors": [
                                            {
                                                "message": "Fallback assertion failure",
                                                "stack": "Fallback stack trace"
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    adapter = PlaywrightAdapter()

    result = adapter.normalize(
        report,
        {
            "project": "QA Project",
            "run_id": "RUN-EMPTY-PRIMARY-ERROR",
            "environment": "test"
        }
    )

    assert result.tests[0].error_message == "Fallback assertion failure"
    assert result.tests[0].stack_trace == "Fallback stack trace"
@pytest.mark.parametrize(
    "errors_value",
    [
        [],
        None,
        [None, 123, {}],
    ],
)
def test_normalize_handles_empty_or_malformed_errors_list(errors_value):
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Invalid Login",
                        "id": "TC-ERROR-EDGE-001",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "errors": errors_value,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    normalized = adapter.normalize(
        report,
        {
            "project": "QA Platform",
            "run_id": "RUN-ERROR-EDGE-001",
            "environment": "QA",
        },
    )

    test_result = normalized.tests[0]

    assert test_result.status == "failed"
    assert test_result.error_message is None
    assert test_result.stack_trace is None
def test_reject_empty_test_results():
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-EMPTY-RESULTS",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    with pytest.raises(
        ValueError,
        match="test results cannot be empty",
    ):
        adapter.normalize(
            report,
            {
                "project": "QA Platform",
                "run_id": "RUN-EMPTY-RESULTS",
                "environment": "QA",
            },
        )
@pytest.mark.parametrize(
    "results_value",
    [
        None,
        "invalid results",
    ],
)
def test_reject_non_list_test_results(results_value):
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-INVALID-RESULTS",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": results_value,
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    with pytest.raises(
        ValueError,
        match="test results must be a list",
    ):
        adapter.normalize(
            report,
            {
                "project": "QA Platform",
                "run_id": "RUN-INVALID-RESULTS",
                "environment": "QA",
            },
        )
@pytest.mark.parametrize(
    "invalid_result",
    [
        None,
        "failed",
        123,
        [],
    ],
)
def test_reject_non_dictionary_result_entries(invalid_result):
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-INVALID-RESULT-ENTRY",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [invalid_result],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    with pytest.raises(
        ValueError,
        match="each result must be an object",
    ):
        adapter.normalize(
            report,
            {
                "project": "QA Platform",
                "run_id": "RUN-INVALID-RESULT-ENTRY",
                "environment": "QA",
            },
        )
def test_reject_missing_result_status():
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-MISSING-STATUS",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "duration": 500,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    with pytest.raises(
        ValueError,
        match="result status is missing",
    ):
        adapter.normalize(
            report,
            {
                "project": "QA Platform",
                "run_id": "RUN-MISSING-STATUS",
                "environment": "QA",
            },
        )
def test_normalize_result_status_with_whitespace():
    report = {
        "suites": [
            {
                "title": "Login",
                "specs": [
                    {
                        "title": "Valid Login",
                        "id": "TC-STATUS-WHITESPACE",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {"status": " FAILED "}
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    adapter = PlaywrightAdapter()

    normalized = adapter.normalize(
        report,
        {
            "project": "QA Platform",
            "run_id": "RUN-STATUS-WHITESPACE",
            "environment": "QA",
        },
    )

    assert normalized.tests[0].status == "failed"
