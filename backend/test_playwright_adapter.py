
from adapters.playwright_adapter import PlaywrightAdapter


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
                                            "message": "Expected error message",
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

assert actual_statuses == expected_statuses, (
    f"Status mismatch: {actual_statuses}"
)

assert normalized_run.tests[1].error_message == "Expected error message"
assert normalized_run.tests[1].stack_trace == "Sample stack trace"
assert normalized_run.tests[4].retry_count == 1
assert normalized_run.tests[1].source_file == "tests/login.spec.js"
assert normalized_run.tests[1].line_number == 25
assert normalized_run.tests[1].column_number == 12

print("\nSUCCESS: All adapter tests passed!")
