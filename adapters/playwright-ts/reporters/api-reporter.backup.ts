
import type {
  Reporter,
  TestCase,
  TestResult as PlaywrightTestResult
} from "@playwright/test/reporter";

type TestStatus =
  | "passed"
  | "failed"
  | "skipped"
  | "timed_out"
  | "error"
  | "flaky"
  | "unknown";

interface SavedTest {
  test_id: string;
  name: string;
  status: TestStatus;
  duration_ms: number;
  retry_count: number;
  failure_category: string | null;
  error_message: string | null;
  stack_trace: string | null;
  source_file: string | null;
  line_number: number | null;
  column_number: number | null;
  rtm_test_case_key: string | null;
}

interface SourceLocation {
  source_file: string | null;
  line_number: number | null;
  column_number: number | null;
}

function extractSourceLocation(
  stackTrace: string | null,
  test: TestCase
): SourceLocation {
  // Prefer the actual error location from the stack trace.
  if (stackTrace) {
    const locationRegex =
      /(?:\(|\s)((?:[A-Za-z]:\\|\/).*?\.(?:spec|test)\.[cm]?[jt]sx?):(\d+):(\d+)\)?/i;

    const match = stackTrace.match(locationRegex);

    if (match) {
      return {
        source_file: match[1],
        line_number: Number(match[2]),
        column_number: Number(match[3])
      };
    }
  }

  // Fallback: use the Playwright test declaration location.
  return {
    source_file: test.location?.file ?? null,
    line_number: test.location?.line ?? null,
    column_number: test.location?.column ?? null
  };
}

export default class ApiReporter implements Reporter {
  private results = new Map<
    string,
    {
      test: TestCase;
      result: PlaywrightTestResult;
    }
  >();

  onTestEnd(
    test: TestCase,
    result: PlaywrightTestResult
  ): void {
    // Keep only the latest attempt for each test.
    this.results.set(test.id, { test, result });
  }

  async onEnd(): Promise<void> {
    if (this.results.size === 0) {
      console.log(
        "No executed tests found. Skipping QA API submission."
      );
      return;
    }

    const tests: SavedTest[] = [];

    for (const { test, result } of this.results.values()) {
      let status: TestStatus;

      if (test.outcome() === "flaky") {
        status = "flaky";
      } else {
        switch (result.status) {
          case "passed":
            status = "passed";
            break;

          case "failed":
            status = "failed";
            break;

          case "skipped":
            status = "skipped";
            break;

          case "timedOut":
            status = "timed_out";
            break;

          case "interrupted":
            status = "error";
            break;

          default:
            status = "unknown";
        }
      }

      const errorMessage =
        result.error?.message ?? null;

      const stackTrace =
        result.error?.stack ?? null;

      let failureCategory: string | null = null;

      if (status === "timed_out") {
        failureCategory = "timeout";
      } else if (status === "failed") {
        failureCategory =
          /expect|assert/i.test(errorMessage ?? "")
            ? "assertion"
            : "test_failure";
      }

      const sourceLocation = extractSourceLocation(
        stackTrace,
        test
      );

      tests.push({
        test_id: test.id,
        name: test.title,
        status,
        duration_ms: result.duration,
        retry_count: result.retry,
        failure_category: failureCategory,
        error_message: errorMessage,
        stack_trace: stackTrace,
        source_file: sourceLocation.source_file,
        line_number: sourceLocation.line_number,
        column_number: sourceLocation.column_number,
        rtm_test_case_key: null
      });
    }

    const payload = {
      project: "Unified QA Platform",
      run_id: `PW-${Date.now()}`,
      framework: "playwright" as const,
      environment: process.env.TEST_ENV || "local",
      tests
    };

    const apiUrl =
      process.env.QA_API_URL ||
      "http://127.0.0.1:8000/api/test-runs";

    try {
      const response = await fetch(apiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(payload)
      });

      if (!response.ok) {
        console.error(
          `QA API rejected results: HTTP ${response.status}`,
          await response.text()
        );
        return;
      }

      const data = await response.json();

      console.log("QA Platform response:", data);
    } catch (error) {
      console.error(
        "Could not send results to the QA Platform:",
        error
      );
    }
  }
}
