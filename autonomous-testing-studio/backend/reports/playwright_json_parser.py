import json
import math
from pathlib import Path
MAX_SUITE_DEPTH = 50
MAX_SUITE_COUNT = 10_000
MAX_TEST_COUNT = 50_000


class InvalidPlaywrightReportError(ValueError):
    """Raised when uploaded Playwright JSON has an invalid structure."""


def validate_report_structure(report):
    """Validate all nested structures consumed by the report parser."""

    def require_list(value, label):
        if not isinstance(value, list):
            raise InvalidPlaywrightReportError(
                f"{label} must be a list."
            )

    def require_optional_string(obj, key, label):
        value = obj.get(key)
        if value is not None and not isinstance(value, str):
            raise InvalidPlaywrightReportError(
                f"{label}.{key} must be a string."
            )

    def require_optional_nonnegative_integer(obj, key, label):
        value = obj.get(key)
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value < 0
            or value > 2_147_483_647
        ):
            raise InvalidPlaywrightReportError(
                f"{label}.{key} must be a non-negative integer "
                "within the supported range."
            )
    suite_count = 0
    test_count = 0

    def validate_suite(suite, depth=1):
        nonlocal suite_count, test_count
        if depth > MAX_SUITE_DEPTH:
            raise InvalidPlaywrightReportError(
            f"Playwright report exceeds the maximum "
            f"suite nesting depth of {MAX_SUITE_DEPTH}."
        )
        if not isinstance(suite, dict):
            raise InvalidPlaywrightReportError(
                "Playwright report contains an invalid suite."
            )

        suite_count += 1

        if suite_count > MAX_SUITE_COUNT:
            raise InvalidPlaywrightReportError(
                f"Playwright report exceeds the maximum "
                f"suite count of {MAX_SUITE_COUNT}."
            )

        require_optional_string(suite, "title", "suite")
        require_optional_string(suite, "file", "suite")

        specs = suite.get("specs", [])
        require_list(specs, "suite.specs")

        for spec in specs:
            if not isinstance(spec, dict):
                raise InvalidPlaywrightReportError(
                    "Playwright report contains an invalid spec."
                )

            require_optional_string(spec, "title", "spec")
            require_optional_string(spec, "file", "spec")
            require_optional_nonnegative_integer(spec, "line", "spec")
            require_optional_nonnegative_integer(spec, "column", "spec")

            tests = spec.get("tests", [])
            require_list(tests, "spec.tests")

            for test in tests:
                if not isinstance(test, dict):
                    raise InvalidPlaywrightReportError(
                        "Playwright report contains an invalid test."
                    )

                test_count += 1

                if test_count > MAX_TEST_COUNT:
                    raise InvalidPlaywrightReportError(
                        f"Playwright report exceeds the maximum "
                        f"test count of {MAX_TEST_COUNT}."
                    )

                require_optional_string(test, "status", "test")

                attempts = test.get("results", [])
                require_list(attempts, "test.results")

                for attempt in attempts:

                    require_optional_string(
                        attempt, "status", "result"
                    )

                    
                    duration = attempt.get("duration", 0)

                    invalid_duration = (
                        isinstance(duration, bool)
                        or not isinstance(duration, (int, float))
                        or duration < 0
                    )

                    if not invalid_duration and isinstance(duration, float):
                        invalid_duration = (
                            not math.isfinite(duration)
                            or not duration.is_integer()
                            or duration >= 2**63
                        )
                    elif not invalid_duration:
                        invalid_duration = duration > 2**63 - 1

                    if invalid_duration:
                        raise InvalidPlaywrightReportError(
                            "Result duration must be a finite, non-negative "
                            "integer number of milliseconds within the supported range."
                        )

                    # Normalize integral floats for SQLite INTEGER storage.
                    attempt["duration"] = int(duration)


                    retry = attempt.get("retry", 0)
                    if (
                        isinstance(retry, bool)
                        or not isinstance(retry, int)
                        or retry < 0
                        or retry > 2_147_483_647
                    ):
                        raise InvalidPlaywrightReportError(
                            "Result retry must be a non-negative integer "
                            "within the supported range."
                        )

                    errors = attempt.get("errors", [])
                    require_list(errors, "result.errors")

                    if not all(
                        isinstance(error, (dict, str))
                        for error in errors
                    ):
                        raise InvalidPlaywrightReportError(
                            "Result errors must contain objects or strings."
                        )

                    for error in errors:
                        if isinstance(error, dict):
                            require_optional_string(
                                error, "message", "error"
                            )
                            require_optional_string(
                                error, "stack", "error"
                            )

                    attachments = attempt.get("attachments", [])
                    require_list(attachments, "result.attachments")

                    if not all(
                        isinstance(item, dict)
                        for item in attachments
                    ):
                        raise InvalidPlaywrightReportError(
                            "Result attachments must contain objects."
                        )

                    for attachment in attachments:
                        require_optional_string(
                            attachment, "name", "attachment"
                        )
                        require_optional_string(
                            attachment, "contentType", "attachment"
                        )
                        require_optional_string(
                            attachment, "path", "attachment"
                        )

        child_suites = suite.get("suites", [])
        require_list(child_suites, "suite.suites")

        for child_suite in child_suites:
            validate_suite(child_suite, depth + 1)

    if not isinstance(report, dict):
        raise InvalidPlaywrightReportError(
            "Playwright report must be a JSON object."
        )

    if "suites" not in report:
        raise InvalidPlaywrightReportError(
            "Playwright report must contain suites."
        )

    suites = report["suites"]
    require_list(suites, "Playwright report suites")

    config = report.get("config", {})
    if not isinstance(config, dict):
        raise InvalidPlaywrightReportError(
            "Playwright report config must be an object."
        )

    require_optional_string(
        config, "version", "config"
    )

    for suite in suites:
        validate_suite(suite)


def normalize_status(status):
    """Convert Playwright result statuses to our common status values."""

    status_map = {
        "passed": "passed",
        "failed": "failed",
        "timedOut": "timed_out",
        "timedout": "timed_out",
        "skipped": "skipped",
        "interrupted": "error",
    }

    return status_map.get(status, "unknown")


def extract_error_messages(errors):
    """Extract readable error messages from Playwright error objects."""

    messages = []

    for error in errors or []:
        if isinstance(error, dict):
            message = error.get("message") or error.get("stack")
        else:
            message = str(error)

        if message:
            messages.append(message)

    return "\n\n".join(messages)


def collect_attachments(attachments):
    """Preserve attachment metadata without reading attachment files."""

    collected = []

    for attachment in attachments or []:
        collected.append({
            "name": attachment.get("name"),
            "content_type": attachment.get("contentType"),
            "path": attachment.get("path"),
        })

    return collected


def parse_suite(suite, parsed_results):
    """Recursively process suites, specs, and individual test results."""

    for spec in suite.get("specs", []):

        for test in spec.get("tests", []):

            attempts = test.get("results", [])
            final_attempt = attempts[-1] if attempts else {}

            raw_status = final_attempt.get("status")

            if not raw_status:
                raw_status = test.get("status", "unknown")

            normalized_status = normalize_status(raw_status)

            previous_failures = any(
                normalize_status(attempt.get("status")) in (
                    "failed",
                    "timed_out",
                    "error",
                )
                for attempt in attempts[:-1]
            )

            flaky = (
                test.get("status") == "flaky"
                or (
                    normalized_status == "passed"
                    and previous_failures
                )
            )

            error_message = extract_error_messages(
                final_attempt.get("errors", [])
            )

            parsed_results.append({
                "test_title": spec.get("title"),
                "suite_title": suite.get("title"),
                "file": spec.get("file") or suite.get("file"),
                "line": spec.get("line"),
                "column": spec.get("column"),

                "status": normalized_status,
                "playwright_status": raw_status,
                "outcome": test.get("status"),

                "duration_ms": final_attempt.get("duration", 0),
                "retry_count": max(
                    (
                        attempt.get("retry", 0)
                        for attempt in attempts
                    ),
                    default=0,
                ),
                "attempt_count": len(attempts),
                "flaky": flaky,

                "error_message": error_message,

                "attachments": collect_attachments(
                    final_attempt.get("attachments", [])
                ),
            })

    for child_suite in suite.get("suites", []):
        parse_suite(child_suite, parsed_results)


def parse_playwright_report(report_path):
    """
    Parse a Playwright Test JSON report.

    Returns normalized test results and execution summary.
    """

    report_path = Path(report_path)

    if not report_path.is_file():
        raise FileNotFoundError(
            f"Playwright report not found: {report_path}"
        )

    try:
        with report_path.open("r", encoding="utf-8-sig") as file:
            report = json.load(file)
    except RecursionError as exc:
        raise InvalidPlaywrightReportError(
            "Playwright report contains excessively nested JSON."
        ) from exc

    validate_report_structure(report)

    parsed_results = []

    for suite in report.get("suites", []):
        parse_suite(suite, parsed_results)

    summary = {
        "total": len(parsed_results),
        "passed": 0,
        "failed": 0,
        "timed_out": 0,
        "error": 0,
        "skipped": 0,
        "unknown": 0,
        "flaky": sum(
            1 for result in parsed_results if result["flaky"]
        ),
        "total_duration_ms": sum(
            result["duration_ms"] or 0
            for result in parsed_results
        ),
    }

    for result in parsed_results:
        status = result["status"]

        if status in summary:
            summary[status] += 1
        else:
            summary["unknown"] += 1

    return {
        "framework": "playwright",
        "engine": "javascript",
        "playwright_version": (
            report.get("config", {}).get("version")
        ),
        "summary": summary,
        "results": parsed_results,
    }

def validate_javascript_report(parsed_report):
    """
    Validate a parsed Playwright report before database ingestion.

    Initial integration supports exactly one test result
    for each approved JavaScript script.
    """

    if not isinstance(parsed_report, dict):
        raise ValueError("Parsed report must be a dictionary.")

    if parsed_report.get("framework") != "playwright":
        raise ValueError("Unsupported test framework.")

    if parsed_report.get("engine") != "javascript":
        raise ValueError("Report must come from the JavaScript engine.")

    summary = parsed_report.get("summary")

    if not isinstance(summary, dict):
        raise ValueError("Report summary is missing or invalid.")

    results = parsed_report.get("results")

    if not isinstance(results, list):
        raise ValueError("Report results must be a list.")

    if len(results) != 1:
        raise ValueError(
            "Exactly one test result is required for this integration."
        )

    result = results[0]

    if not isinstance(result, dict):
        raise ValueError("Test result must be a dictionary.")

    allowed_statuses = {
        "passed",
        "failed",
        "timed_out",
        "error",
        "skipped",
    }

    if result.get("status") not in allowed_statuses:
        raise ValueError("Test result contains an unsupported status.")

    if not result.get("test_title"):
        raise ValueError("Test result title is missing.")

    if summary.get("total") != 1:
        raise ValueError("Report summary total must equal one.")

    if summary.get(result["status"]) != 1:
        raise ValueError(
            "Report summary does not match the test result status."
        )

    return result
