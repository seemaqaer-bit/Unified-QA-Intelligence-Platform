
import json
import re
from typing import Any

from common_report_schema import NormalizedTestResult, NormalizedTestRun
from adapters.base_adapter import BaseAdapter



ANSI_ESCAPE_PATTERN = re.compile(
    r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])"
)


def strip_ansi_codes(value: str | None) -> str | None:
    """Remove ANSI terminal formatting codes safely."""
    if value is None:
        return None

    return ANSI_ESCAPE_PATTERN.sub("", str(value))


def classify_failure(
    error_message: str | None,
    stack_trace: str | None
) -> str | None:
    """Classify failures using specific indicators and stable priority."""

    if not error_message and not stack_trace:
        return None

    message = " ".join(
        filter(None, [error_message, stack_trace])
    ).lower()

    # 1. Assertion failures
    assertion_indicators = (
        "assertionerror",
        "assertion failed",
        "expect(",
        "tohave",
        "toequal",
        "tobe",
        "tostrictlyequal",
        "expected:",
        "received:",
        "actual:",
    )

    if any(item in message for item in assertion_indicators):
        return "assertion"

    # 2. Timeout failures
    timeout_indicators = (
        "timeouterror",
        "timed out",
        "timeout exceeded",
        "timeout waiting",
        "timeout",
    )

    if any(item in message for item in timeout_indicators):
        return "timeout"

    # 3. Locator failures
    locator_indicators = (
        "nosuchelement",
        "no such element",
        "element not found",
        "locator not found",
        "strict mode violation",
        "resolved to 0 elements",
        "waiting for selector",
    )

    if any(item in message for item in locator_indicators):
        return "locator"

    # 4. Network failures
    network_indicators = (
    "connection refused",
    "connection reset",
    "network error",
    "net::err_",
    "failed to fetch",
    "fetch failed",
    "econnrefused",
    "enotfound",
    )

    if any(item in message for item in network_indicators):
        return "network"

    # 5. API failures
    api_indicators = (
        "http 400",
        "http 401",
        "http 403",
        "http 404",
        "http 500",
        "internal server error",
        "status code",
    )

    if any(item in message for item in api_indicators):
        return "api"

    return "unknown"



class PlaywrightAdapter(BaseAdapter):
    """Converts Playwright JSON reports into the common QA schema."""

    framework_name = "playwright"
    supported_formats = ["json"]

    def validate(self, report: Any, report_format: str) -> None:
        if report_format.lower() != "json":
            raise ValueError(
                f"Unsupported report format: {report_format}. "
                "PlaywrightAdapter supports JSON only."
            )

        if isinstance(report, str):
            try:
                report = json.loads(report)
            except json.JSONDecodeError as exc:
                raise ValueError("Invalid JSON report.") from exc

        if not isinstance(report, dict):
            raise ValueError("Playwright report must be a JSON object.")

        if not isinstance(report.get("suites"), list):
            raise ValueError(
                "Invalid Playwright report: 'suites' list is missing."
            )

    def parse(self, report: Any, report_format: str) -> dict:
        self.validate(report, report_format)

        if isinstance(report, str):
            return json.loads(report)

        return report

    
    def normalize(
        self,
        parsed_data: Any,
        metadata: dict[str, str]
    ) -> NormalizedTestRun:

        required_fields = ["project", "run_id", "environment"]

        for field in required_fields:
            value = metadata.get(field)

            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Missing required metadata: {field}")

        if not isinstance(parsed_data, dict):
            raise ValueError("Parsed Playwright report must be an object.")

        suites = parsed_data.get("suites")
        if not isinstance(suites, list):
            raise ValueError("Invalid Playwright report: suites must be a list.")

        normalized_tests: list[NormalizedTestResult] = []
        seen_test_ids: set[str] = set()

        def safe_int(value: Any) -> int:
            try:
                return max(0, int(value or 0))
            except (TypeError, ValueError):
                return 0

        def walk_suites(
            suites: list,
            parent_titles: list[str]
        ) -> None:

            for suite in suites:

                if not isinstance(suite, dict):
                    raise ValueError(
                        "Invalid Playwright report: each suite must be an object."
                    )

                suite_title = suite.get("title")

                if isinstance(suite_title, str):
                    suite_title = suite_title.strip()
                else:
                    suite_title = ""

                current_titles = parent_titles + (
                    [suite_title] if suite_title else []
                )

                specs = suite.get("specs", [])

                if not isinstance(specs, list):
                    raise ValueError("Invalid Playwright report: specs must be a list.")

                for spec in specs:

                    if not isinstance(spec, dict):
                        raise ValueError(
                            "Invalid Playwright report: each spec must be an object."
                        )
                    spec_title = spec.get("title")

                    if not isinstance(spec_title, str) or not spec_title.strip():
                        spec_title = "Unnamed test"
                    else:
                        spec_title = spec_title.strip()

                    full_name = " > ".join(
                        current_titles + [spec_title]
                    )

                    tests = spec.get("tests", [])

                    if not isinstance(tests, list):
                        raise ValueError("Invalid Playwright report: tests must be a list.")

                    for test in tests:

                        if not isinstance(test, dict):
                            raise ValueError(
                                "Invalid Playwright report: each test must be an object."
                            )

                        results = test.get("results", [])

                        if not isinstance(results, list):
                            raise ValueError(
                                "Invalid Playwright report: test results must be a list."
                            )

                        if not all(isinstance(result, dict) for result in results):
                            raise ValueError(
                                "Invalid Playwright report: each result must be an object."
                            )

                        # Reject tests without execution results.
                        if not results:
                            raise ValueError(
                                "Invalid Playwright report: test results cannot be empty."
                            )

                        # Validate supported Playwright execution statuses.
                        supported_statuses = {
                            "passed",
                            "failed",
                            "timedout",
                            "skipped",
                            "interrupted"
                        }

                        for result in results:
                            result_status = result.get("status")

                            if not isinstance(result_status, str) or not result_status.strip():
                                raise ValueError(
                                    "Invalid Playwright report: result status is missing."
                                )

                            if result_status.strip().lower() not in supported_statuses:
                                raise ValueError(
                                    f"Invalid Playwright report: unsupported result status '{result_status}'."
                                )
                        project_name = test.get("projectName", "")

                        statuses = [
                            result.get("status", "").strip().lower()
                            for result in results
                        ]

                        retry_count = max(
                            (
                                safe_int(result.get("retry", 0))
                                for result in results
                            ),
                            default=0
                        )

                        duration_ms = sum(
                            safe_int(result.get("duration", 0))
                            for result in results
                        )

                        # Normalize execution status.
                        if (
                            "passed" in statuses
                            and any(
                                status in (
                                    "failed",
                                    "timedout",
                                    "interrupted"
                                )
                                for status in statuses
                            )
                        ):
                            status = "flaky"

                        elif "timedout" in statuses:
                            status = "timed_out"

                        elif (
                            "failed" in statuses
                            or "interrupted" in statuses
                        ):
                            status = "failed"

                        elif "skipped" in statuses:
                            status = "skipped"

                        elif "passed" in statuses:
                            status = "passed"

                        else:
                            status = "unknown"

                        error_message = None
                        stack_trace = None
                        source_file = None
                        line_number = None
                        column_number = None

                        # Extract failure details from latest available failure.
                        for result in reversed(results):

                            error = result.get("error")
                            errors = result.get("errors", [])

                            # Preserve valid non-dictionary error values.
                            if isinstance(error, dict):
                                error_message_value = error.get("message")
                                error_value = error.get("value")
                                error_stack = error.get("stack")

                                has_valid_details = any(
                                    isinstance(value, str) and value.strip()
                                    for value in (
                                        error_message_value,
                                        error_value,
                                        error_stack
                                    )
                                )

                                if not has_valid_details:
                                    error = None

                            if error is None or (
                                isinstance(error, str) and not error.strip()
                            ):
                                if isinstance(errors, list):
                                    for candidate in errors:
                                        if isinstance(candidate, dict):
                                            candidate_values = (
                                                candidate.get("message"),
                                                candidate.get("value"),
                                                candidate.get("stack")
                                            )

                                            if any(
                                                isinstance(value, str) and value.strip()
                                                for value in candidate_values
                                            ):
                                                error = candidate
                                                break

                                        elif isinstance(candidate, str) and candidate.strip():
                                            error = candidate
                                            break

                                elif errors:
                                    # Preserve existing support for dictionary and string values.
                                    error = errors

                            if not error:
                                continue

                            location = {}

                            if isinstance(error, dict):

                                raw_error_message = (
                                    error.get("message")
                                    or error.get("value")
                                )

                                raw_stack_trace = error.get("stack")

                                error_message = (
                                    raw_error_message
                                    if isinstance(raw_error_message, str)
                                    else None
                                )

                                stack_trace = (
                                    raw_stack_trace
                                    if isinstance(raw_stack_trace, str)
                                    else None
                                )
                                location = error.get("location") or {}

                            else:
                                error_message = str(error)

                            if isinstance(location, dict):
                                raw_source_file = location.get("file")

                                if isinstance(raw_source_file, str) and raw_source_file.strip():
                                    source_file = raw_source_file.strip()
                                else:
                                    source_file = None

                                raw_line = location.get("line")
                                raw_column = location.get("column")

                                line_number = (
                                    int(raw_line)
                                    if isinstance(raw_line, (int, str))
                                    and not isinstance(raw_line, bool)
                                    and str(raw_line).isdigit()
                                    else None
                                )

                                column_number = (
                                    int(raw_column)
                                    if isinstance(raw_column, (int, str))
                                    and not isinstance(raw_column, bool)
                                    and str(raw_column).isdigit()
                                    else None
                                )

                            break

                        error_message = strip_ansi_codes(error_message)
                        stack_trace = strip_ansi_codes(stack_trace)

                        failure_category = classify_failure(
                            error_message,
                            stack_trace
                        )

                        raw_test_id = spec.get("id")

                        if isinstance(raw_test_id, str) and raw_test_id.strip():
                            test_id = raw_test_id.strip()
                        else:
                            raw_file = spec.get("file")

                            if isinstance(raw_file, str) and raw_file.strip():
                                file_name = raw_file.strip()
                            else:
                                file_name = "playwright"

                            test_id = f"{file_name}::{spec_title}"

                        if isinstance(project_name, str) and project_name.strip():
                            test_id = f"{test_id}::{project_name.strip()}"
                        if test_id in seen_test_ids:
                            raise ValueError(
                                f"Duplicate test ID detected in Playwright report: {test_id}"
                            )

                        seen_test_ids.add(test_id)
                        
                        # Append every test, including passed and skipped.
                        normalized_tests.append(
                            NormalizedTestResult(
                                test_id=str(test_id),
                                name=full_name,
                                status=status,
                                duration_ms=duration_ms,
                                retry_count=retry_count,
                                failure_category=failure_category,
                                error_message=error_message,
                                stack_trace=stack_trace,
                                source_file=source_file,
                                line_number=line_number,
                                column_number=column_number,
                                rtm_test_case_key=None
                            )
                        )

                # Process nested suites recursively.
                nested_suites = suite.get("suites", [])

                if not isinstance(nested_suites, list):
                    raise ValueError(
                        "Invalid Playwright report: nested suites must be a list."
                    )

                walk_suites(nested_suites, current_titles)

        # Start processing from root suites.
        walk_suites(parsed_data["suites"], [])
        if not normalized_tests:
            raise ValueError(
                "Invalid Playwright report: report contains no tests and no test results."
            )
        return NormalizedTestRun(
            project=metadata["project"],
            run_id=metadata["run_id"],
            framework=self.framework_name,
            environment=metadata["environment"],
            tests=normalized_tests
        )
