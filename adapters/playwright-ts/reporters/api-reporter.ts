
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
    // Keep the latest attempt for each test.
    this.results.set(test.id, { test, result });
  }

  async onEnd(): Promise<void> {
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

      const errorMessage = result.error?.message ?? null;
      const stackTrace = result.error?.stack ?? null;

      let failureCategory: string | null = null;

      if (status === "timed_out") {
        failureCategory = "timeout";
      } else if (status === "failed") {
        failureCategory =
          /expect|assert/i.test(errorMessage ?? "")
            ? "assertion"
            : "test_failure";
      }

      tests.push({
        test_id: test.id,
        name: test.title,
        status,
        duration_ms: result.duration,
        retry_count: result.retry,
        failure_category: failureCategory,
        error_message: errorMessage,
        stack_trace: stackTrace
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
