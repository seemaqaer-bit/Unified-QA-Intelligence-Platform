
import json
import re
from typing import Any

from common_report_schema import NormalizedTestResult, NormalizedTestRun
from adapters.base_adapter import BaseAdapter

ANSI_ESCAPE_PATTERN = re.compile(
    r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])"
)


def strip_ansi_codes(value: str | None) -> str | None:
    """
    Remove ANSI terminal formatting codes from error messages.
    """
    if value is None:
        return None

    return ANSI_ESCAPE_PATTERN.sub("", str(value))
class PlaywrightAdapter(BaseAdapter):
    """
    Converts Playwright JSON reports into the common QA report schema.
    """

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
            raise ValueError("Invalid Playwright report: 'suites' list is missing.")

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
            if not metadata.get(field):
                raise ValueError(f"Missing required metadata: {field}")

        normalized_tests = []

        def walk_suites(suites: list, parent_titles: list[str]) -> None:
            for suite in suites:
                suite_title = suite.get("title", "")
                current_titles = parent_titles + (
                    [suite_title] if suite_title else []
                )

                for spec in suite.get("specs", []):
                    spec_title = spec.get("title", "Unnamed test")
                    full_name = " > ".join(current_titles + [spec_title])

                    for test in spec.get("tests", []):
                        results = test.get("results", [])
                        project_name = test.get("projectName", "")

                        statuses = [
                            result.get("status", "").lower()
                            for result in results
                        ]

                        retry_count = max(
                            [
                                result.get("retry", 0)
                                for result in results
                            ],
                            default=0
                        )

                        duration_ms = sum(
                            result.get("duration", 0)
                            for result in results
                        )

                        if "passed" in statuses and any(
                            status in ["failed", "timedout", "interrupted"]
                            for status in statuses
                        ):
                            status = "flaky"

                        elif "timedout" in statuses:
                            status = "timed_out"

                        elif "failed" in statuses or "interrupted" in statuses:
                            status = "failed"

                        elif "skipped" in statuses:
                            status = "skipped"

                        elif "passed" in statuses:
                            status = "passed"

                        else:
                            status = "unknown"

                        error_message = None
                        stack_trace = None
                        failure_category = None
                        source_file = None
                        line_number = None
                        column_number = None

                        # Prefer the last failed result for failure details.
                        for result in reversed(results):
                            errors = result.get("errors", [])

                            error = result.get("error")

                            if not error and errors:
                                error = errors[0]

                            if error:
                                location = {}

                                if isinstance(error, dict):
                                    error_message = (
                                        error.get("message")
                                        or error.get("value")
                                    )
                                    stack_trace = error.get("stack")
                                    location = error.get("location") or {}

                                else:
                                    error_message = str(error)

                                if isinstance(location, dict):
                                    source_file = location.get("file")
                                    line_number = location.get("line")
                                    column_number = location.get("column")

                                break

                        error_message = strip_ansi_codes(error_message)
                        stack_trace = strip_ansi_codes(stack_trace)

                        if error_message:
                            message = error_message.lower()
                            if "timeout" in message:
                                failure_category = "timeout"
                            elif "expect" in message or "assert" in message:
                                failure_category = "assertion"
                            elif "locator" in message or "element" in message:
                                failure_category = "element"
                            elif "network" in message or "fetch" in message:
                                failure_category = "network"
                            else:
                                failure_category = "unknown"

                        test_id = (
                            spec.get("id")
                            or f"{spec.get('file', 'playwright')}"
                            f"::{spec_title}"
                        )

                        if project_name:
                            test_id = f"{test_id}::{project_name}"

                        normalized_tests.append(
                            NormalizedTestResult(
                                test_id=str(test_id),
                                name=full_name,
                                status=status,
                                duration_ms=max(0, int(duration_ms)),
                                retry_count=max(0, int(retry_count)),
                                failure_category=failure_category,
                                error_message=error_message,
                                stack_trace=stack_trace,
                                source_file=source_file,
                                line_number=line_number,
                                column_number=column_number,
                                rtm_test_case_key=None
                            )
                        )

                # Playwright reports can contain nested suites.
                walk_suites(
                    suite.get("suites", []),
                    current_titles
                )

        walk_suites(parsed_data.get("suites", []), [])

        return NormalizedTestRun(
            project=metadata["project"],
            run_id=metadata["run_id"],
            framework=self.framework_name,
            environment=metadata["environment"],
            tests=normalized_tests
        )
