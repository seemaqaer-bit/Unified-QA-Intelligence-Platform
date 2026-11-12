
import sqlite3
from typing import Any
from pydantic import BaseModel, Field

from adapters.playwright_adapter import PlaywrightAdapter
from adapters.selenium_testng_adapter import SeleniumTestNGAdapter
from adapters.api_testng_adapter import ApiTestNGAdapter
from fastapi import APIRouter, HTTPException

from database import get_connection
from failure_analyzer import analyze_failure
from test_run_models import TestRun, STATUSES


router = APIRouter()
class PlaywrightReportImportRequest(BaseModel):
    project: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    environment: str = Field(min_length=1)

    report_format: str = "json"
    report: Any

class SeleniumTestNGReportImportRequest(BaseModel):
    project: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    environment: str = Field(min_length=1)

    report_format: str = "xml"
    report: Any
class ApiTestNGReportImportRequest(BaseModel):
    project: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    environment: str = Field(min_length=1)

    report_format: str = "xml"
    report: Any

@router.post("/api/test-runs/import/playwright")
def import_playwright_report(
    request: PlaywrightReportImportRequest
):
    try:
        adapter = PlaywrightAdapter()

        metadata = {
            "project": request.project,
            "run_id": request.run_id,
            "environment": request.environment
        }

        # Parse Playwright JSON report
        parsed_data = adapter.parse(
            request.report,
            request.report_format
        )

        # Convert to common report schema
        normalized_run = adapter.normalize(
            parsed_data,
            metadata
        )
        if not normalized_run.tests:
            raise HTTPException(
                status_code=400,
                detail="Playwright report contains no test results."
            )
        # Convert common schema to existing API model
        run = TestRun(**normalized_run.model_dump())

        # Reuse existing database ingestion logic
        return ingest_test_run(run)

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        ) from exc

@router.post("/api/test-runs/import/selenium")
def import_selenium_testng_report(
    request: SeleniumTestNGReportImportRequest
):
    try:
        adapter = SeleniumTestNGAdapter()

        metadata = {
            "project": request.project,
            "run_id": request.run_id,
            "environment": request.environment
        }

        # Parse TestNG XML report.
        parsed_data = adapter.parse(
            request.report,
            request.report_format
        )

        # Convert TestNG data into common report schema.
        normalized_run = adapter.normalize(
            parsed_data,
            metadata
        )

        if not normalized_run.tests:
            raise HTTPException(
                status_code=400,
                detail="Selenium report contains no test results."
            )

        # Convert common schema to existing API model.
        run = TestRun(**normalized_run.model_dump())

        # Reuse existing database ingestion logic.
        return ingest_test_run(run)

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        ) from exc

@router.post("/api/test-runs/import/api")
def import_api_testng_report(request: ApiTestNGReportImportRequest):
    try:
        adapter = ApiTestNGAdapter()

        metadata = {
            "project": request.project,
            "run_id": request.run_id,
            "environment": request.environment
        }

        parsed_data = adapter.parse(
            request.report,
            request.report_format
        )

        normalized_run = adapter.normalize(parsed_data, metadata)

        if not normalized_run.tests:
            raise HTTPException(
                status_code=400,
                detail="API report contains no test results."
            )

        run = TestRun(**normalized_run.model_dump())

        return ingest_test_run(run)

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.post("/api/test-runs")
def ingest_test_run(run: TestRun):

    counts = {
        status: sum(
            1 for test in run.tests
            if test.status == status
        )
        for status in STATUSES
    }

    total_duration = sum(
        test.duration_ms for test in run.tests
    )

    try:
        with get_connection() as conn:

            # Validate RTM test case references when provided.
            for test in run.tests:

                if test.rtm_test_case_key:
                    rtm_test_case = conn.execute("""
                        SELECT id
                        FROM rtm_test_cases
                        WHERE LOWER(TRIM(project)) = LOWER(TRIM(?))
                        AND LOWER(TRIM(test_case_key)) =
                            LOWER(TRIM(?))
                    """, (
                        run.project.strip(),
                        test.rtm_test_case_key.strip()
                    )).fetchone()

                    if not rtm_test_case:
                        raise HTTPException(
                            status_code=400,
                            detail=(
                                f"RTM test case "
                                f"'{test.rtm_test_case_key}' "
                                f"does not exist in project "
                                f"'{run.project}'."
                            )
                        )

            cursor = conn.execute("""
                INSERT INTO test_runs (
                    project, run_id, framework, environment,
                    total_tests, total_duration_ms
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                run.project,
                run.run_id,
                run.framework,
                run.environment,
                len(run.tests),
                total_duration
            ))

            run_db_id = cursor.lastrowid

            # Prepare normalized results using the central Failure Analyzer.
            result_rows = []

            failure_statuses = {
                "failed",
                "timed_out",
                "error",
                "flaky"
            }

            for test in run.tests:

                final_category = test.failure_category

                if (
                    test.status in failure_statuses
                    and (test.error_message or test.stack_trace)
                ):
                    analysis = analyze_failure(
                        error_message=test.error_message,
                        stack_trace=test.stack_trace,
                        framework=run.framework
                    )

                    analyzed_category = analysis.get(
                        "failure_category"
                    )

                    if (
                        analyzed_category
                        and analyzed_category != "unknown"
                    ):
                        final_category = analyzed_category

                result_rows.append((
                    run_db_id,
                    test.test_id,
                    test.name,
                    test.status,
                    test.duration_ms,
                    test.retry_count,
                    final_category,
                    test.error_message,
                    test.stack_trace,
                    test.source_file,
                    test.line_number,
                    test.column_number,
                    test.rtm_test_case_key
                ))

            # Save all normalized test results.
            conn.executemany("""
                INSERT INTO test_results (
                    run_db_id, test_id, name, status,
                    duration_ms, retry_count, failure_category,
                    error_message, stack_trace,
                    source_file, line_number, column_number,
                    rtm_test_case_key
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, result_rows)

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="This run_id already exists for this project."
        )

    return {
        "message": "Test run saved successfully",
        "run_id": run.run_id,
        "framework": run.framework,
        "total_tests": len(run.tests),
        "results": counts,
        "total_duration_ms": total_duration
    }


@router.get("/api/test-runs")
def get_test_runs():

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                tr.environment,
                tr.total_tests,
                tr.total_duration_ms,
                tr.created_at,

                COUNT(res.id) AS result_count,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'passed'
                    THEN 1 ELSE 0 END) AS passed,

                -- Backward-compatible combined failure count
                SUM(CASE WHEN LOWER(TRIM(res.status)) IN ('failed', 'timed_out', 'error')
                    THEN 1 ELSE 0 END) AS failed,

                -- Individual failed test count
                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'failed'
                    THEN 1 ELSE 0 END) AS failed_only,

                -- Explicit combined failure count
                SUM(CASE WHEN LOWER(TRIM(res.status)) IN ('failed', 'timed_out', 'error')
                    THEN 1 ELSE 0 END) AS failed_total,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'skipped'
                    THEN 1 ELSE 0 END) AS skipped,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'flaky'
                    THEN 1 ELSE 0 END) AS flaky,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'timed_out'
                    THEN 1 ELSE 0 END) AS timed_out,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'error'
                    THEN 1 ELSE 0 END) AS error,

                SUM(CASE WHEN LOWER(TRIM(res.status)) = 'unknown'
                    THEN 1 ELSE 0 END) AS unknown

            FROM test_runs tr
            LEFT JOIN test_results res
                ON tr.id = res.run_db_id
            GROUP BY tr.id
            ORDER BY tr.id DESC
        """).fetchall()

    return {"test_runs": [dict(row) for row in rows]}



@router.get("/api/test-runs/{project}/{run_id}/tests")
def get_run_tests(project: str, run_id: str):

    with get_connection() as conn:

        run = conn.execute("""
            SELECT id, framework
            FROM test_runs
            WHERE project = ? AND run_id = ?
        """, (project, run_id)).fetchone()

        if run is None:
            raise HTTPException(
                status_code=404,
                detail="Test run not found"
            )

        rows = conn.execute("""
            SELECT
                test_id,
                name,
                status,
                duration_ms,
                retry_count,
                failure_category,
                error_message,
                stack_trace,
                source_file,
                line_number,
                column_number,
                rtm_test_case_key
            FROM test_results
            WHERE run_db_id = ?
            ORDER BY id
        """, (run["id"],)).fetchall()

    tests = []

    for row in rows:
        test = dict(row)

        status = (test.get("status") or "").strip().lower()

        if (
            status in {"failed", "timed_out", "error", "flaky"}
            and (
                test.get("error_message")
                or test.get("stack_trace")
            )
        ):
            test["failure_analysis"] = analyze_failure(
                error_message=test.get("error_message"),
                stack_trace=test.get("stack_trace"),
                framework=run["framework"]
            )
        else:
            test["failure_analysis"] = None

        tests.append(test)

    return {
        "run_id": run_id,
        "tests": tests
    }


@router.get("/api/summary")
def get_test_summary():

    with get_connection() as conn:

        total_runs = conn.execute(
            "SELECT COUNT(*) FROM test_runs"
        ).fetchone()[0]

        rows = conn.execute("""
            SELECT LOWER(TRIM(status)), COUNT(*)
            FROM test_results
            GROUP BY LOWER(TRIM(status))
        """).fetchall()

    status_counts = dict(rows)

    passed = status_counts.get("passed", 0)

    failed = (
        status_counts.get("failed", 0)
        + status_counts.get("timed_out", 0)
        + status_counts.get("timeout", 0)
        + status_counts.get("timed out", 0)
        + status_counts.get("error", 0)
    )

    skipped = status_counts.get("skipped", 0)
    flaky = status_counts.get("flaky", 0)
    unknown = status_counts.get("unknown", 0)

    total_tests = sum(status_counts.values())

    pass_percentage = (
        round((passed / total_tests) * 100, 2)
        if total_tests > 0
        else 0
    )

    return {
        "total_runs": total_runs,
        "total_tests": total_tests,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "flaky": flaky,
        "unknown": unknown,
        "pass_percentage": pass_percentage,
    }

