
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

