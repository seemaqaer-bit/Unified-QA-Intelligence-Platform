
from typing import Literal
from pathlib import Path
import sqlite3
from failure_analyzer import analyze_failure

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from failure_fingerprint import generate_failure_fingerprint


app = FastAPI(title="Unified QA Intelligence Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_PATH = Path(__file__).resolve().parent / "qa_platform.db"


class TestResult(BaseModel):
    test_id: str
    name: str
    status: Literal[
        "passed", "failed", "skipped",
        "timed_out", "error", "flaky", "unknown"
    ]
    duration_ms: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)
    failure_category: str | None = None
    error_message: str | None = None
    stack_trace: str | None = None


class TestRun(BaseModel):
    project: str
    run_id: str
    framework: str = Field(min_length=1)
    environment: str
    tests: list[TestResult]
class FailureAnalysisRequest(BaseModel):
    framework: str
    error_message: str
    stack_trace: str | None = None

STATUSES = [
    "passed", "failed", "skipped",
    "timed_out", "error", "flaky", "unknown"
]


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                run_id TEXT NOT NULL,
                framework TEXT NOT NULL,
                environment TEXT NOT NULL,
                total_tests INTEGER NOT NULL,
                total_duration_ms INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(project, run_id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_db_id INTEGER NOT NULL,
                test_id TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                retry_count INTEGER NOT NULL,
                failure_category TEXT,
                FOREIGN KEY(run_db_id)
                    REFERENCES test_runs(id)
                    ON DELETE CASCADE
            )
        """)

        existing_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(test_results)"
            ).fetchall()
        }

        if "error_message" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN error_message TEXT
            """)

        if "stack_trace" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN stack_trace TEXT
            """)


initialize_database()


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/api/test-runs")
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

            conn.executemany("""
                INSERT INTO test_results (
                    run_db_id, test_id, name, status,
                    duration_ms, retry_count, failure_category,
                    error_message, stack_trace
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [
                (
                    run_db_id,
                    test.test_id,
                    test.name,
                    test.status,
                    test.duration_ms,
                    test.retry_count,
                    test.failure_category,
                    test.error_message,
                    test.stack_trace
                )
                for test in run.tests
            ])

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


# Updated endpoint: includes individual status counts
@app.get("/api/test-runs")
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

                SUM(CASE WHEN LOWER(TRIM(res.status)) IN ('failed', 'timed_out', 'error')
                    THEN 1 ELSE 0 END) AS failed,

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


@app.get("/api/test-runs/{project}/{run_id}/tests")
def get_run_tests(project: str, run_id: str):

    with get_connection() as conn:

        run = conn.execute("""
            SELECT id FROM test_runs
            WHERE project = ? AND run_id = ?
        """, (project, run_id)).fetchone()

        if run is None:
            raise HTTPException(
                status_code=404,
                detail="Test run not found"
            )

        rows = conn.execute("""
            SELECT test_id, name, status, duration_ms,
                   retry_count, failure_category,
                   error_message, stack_trace
            FROM test_results
            WHERE run_db_id = ?
            ORDER BY id
        """, (run["id"],)).fetchall()

    return {
        "run_id": run_id,
        "tests": [dict(row) for row in rows]
    }


@app.get("/api/summary")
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
@app.post("/api/analyze-failure")
def analyze_test_failure(request: FailureAnalysisRequest):

    result = analyze_failure(
        error_message=request.error_message,
        stack_trace=request.stack_trace,
        framework=request.framework
    )

    return result

@app.get("/api/test-runs/{project}/{run_id}/analysis")
def analyze_test_run(project: str, run_id: str):

    with get_connection() as conn:

        run = conn.execute("""
            SELECT id, project, run_id, framework
            FROM test_runs
            WHERE project = ? AND run_id = ?
        """, (project, run_id)).fetchone()

        if run is None:
            raise HTTPException(
                status_code=404,
                detail="Test run not found"
            )

        rows = conn.execute("""
            SELECT test_id, name, status,
                   error_message, stack_trace
            FROM test_results
            WHERE run_db_id = ?
            AND status IN ('failed', 'timed_out', 'error', 'flaky')
            ORDER BY id
        """, (run["id"],)).fetchall()

    analyses = []

    for test in rows:

        analysis = analyze_failure(
            error_message=test["error_message"],
            stack_trace=test["stack_trace"],
            framework=run["framework"]
        )

        analyses.append({
            "test_id": test["test_id"],
            "test_name": test["name"],
            "status": test["status"],
            **analysis
        })

    return {
        "project": run["project"],
        "run_id": run["run_id"],
        "framework": run["framework"],
        "total_failures": len(analyses),
        "analyses": analyses
    }

@app.get("/api/failure-groups")
def get_failure_groups():

    with get_connection() as conn:
        rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                res.test_id,
                res.name,
                res.status,
                res.failure_category,
                res.error_message,
                res.stack_trace
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE LOWER(TRIM(res.status))
                IN ('failed', 'error', 'timed_out', 'flaky')
            ORDER BY tr.id DESC
        """).fetchall()

    groups = {}
    incomplete_failures = []

    for row in rows:

        fingerprint_result = generate_failure_fingerprint(
            framework=row["framework"],
            failure_category=row["failure_category"],
            error_message=row["error_message"],
            stack_trace=row["stack_trace"]
        )

        if fingerprint_result is None:
            incomplete_failures.append({
                "project": row["project"],
                "run_id": row["run_id"],
                "test_id": row["test_id"],
                "test_name": row["name"],
                "status": row["status"],
                "reason": "Error details are missing"
            })
            continue

        fingerprint = fingerprint_result["fingerprint"]

        if fingerprint not in groups:
            groups[fingerprint] = {
                "fingerprint": fingerprint,
                "framework": row["framework"],
                "failure_category": row["failure_category"],
                "normalized_error": fingerprint_result["normalized_error"],
                "occurrence_count": 0,
                "runs": []
            }

        groups[fingerprint]["occurrence_count"] += 1

        groups[fingerprint]["runs"].append({
            "project": row["project"],
            "run_id": row["run_id"],
            "test_id": row["test_id"],
            "test_name": row["name"],
            "status": row["status"]
        })

    duplicate_groups = [
        group for group in groups.values()
        if group["occurrence_count"] > 1
    ]

    return {
        "total_failure_records": len(rows),
        "unique_failure_groups": len(groups),
        "duplicate_groups_count": len(duplicate_groups),
        "duplicate_groups": duplicate_groups,
        "incomplete_failures_count": len(incomplete_failures),
        "incomplete_failures": incomplete_failures
    }

@app.get("/api/failure-analytics")
def get_failure_analytics():

    with get_connection() as conn:

        # 1. Overall test status distribution
        status_rows = conn.execute("""
            SELECT LOWER(TRIM(status)) AS status,
                   COUNT(*) AS total
            FROM test_results
            GROUP BY LOWER(TRIM(status))
        """).fetchall()

        status_distribution = {
            row["status"]: row["total"]
            for row in status_rows
        }

        # 2. Failure category distribution
        category_rows = conn.execute("""
            SELECT
                COALESCE(NULLIF(TRIM(failure_category), ''), 'unknown')
                    AS category,
                COUNT(*) AS total
            FROM test_results
            WHERE LOWER(TRIM(status))
                IN ('failed', 'error', 'timed_out', 'flaky')
            GROUP BY category
            ORDER BY total DESC
        """).fetchall()

        category_distribution = [
            {
                "category": row["category"],
                "total": row["total"]
            }
            for row in category_rows
        ]

        # 3. Framework-wise failure distribution
        framework_rows = conn.execute("""
            SELECT
                tr.framework,
                COUNT(*) AS total
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE LOWER(TRIM(res.status))
                IN ('failed', 'error', 'timed_out', 'flaky')
            GROUP BY tr.framework
            ORDER BY total DESC
        """).fetchall()

        framework_distribution = [
            {
                "framework": row["framework"],
                "total": row["total"]
            }
            for row in framework_rows
        ]

        # 4. Daily failure trends
        trend_rows = conn.execute("""
            SELECT
                DATE(tr.created_at) AS run_date,
                COUNT(*) AS total_failures
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE LOWER(TRIM(res.status))
                IN ('failed', 'error', 'timed_out', 'flaky')
            GROUP BY DATE(tr.created_at)
            ORDER BY run_date ASC
        """).fetchall()

        failure_trends = [
            {
                "date": row["run_date"],
                "total_failures": row["total_failures"]
            }
            for row in trend_rows
        ]

        # 5. Retry candidates
        retry_rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                res.test_id,
                res.name,
                res.status,
                res.retry_count,
                res.failure_category
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE COALESCE(res.retry_count, 0) > 0
            ORDER BY res.retry_count DESC
        """).fetchall()

        retry_candidates = [
            {
                "project": row["project"],
                "run_id": row["run_id"],
                "framework": row["framework"],
                "test_id": row["test_id"],
                "test_name": row["name"],
                "status": row["status"],
                "retry_count": row["retry_count"],
                "failure_category": row["failure_category"]
            }
            for row in retry_rows
        ]

        # 6. Frequent failures using existing fingerprint engine
        failure_rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                res.test_id,
                res.name,
                res.status,
                res.failure_category,
                res.error_message,
                res.stack_trace
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE LOWER(TRIM(res.status))
                IN ('failed', 'error', 'timed_out', 'flaky')
            ORDER BY tr.id DESC
        """).fetchall()

    failure_groups = {}

    for row in failure_rows:

        result = generate_failure_fingerprint(
            framework=row["framework"],
            failure_category=row["failure_category"],
            error_message=row["error_message"],
            stack_trace=row["stack_trace"]
        )

        if result is None:
            continue

        fingerprint = result["fingerprint"]

        if fingerprint not in failure_groups:
            failure_groups[fingerprint] = {
                "fingerprint": fingerprint,
                "framework": row["framework"],
                "category": row["failure_category"] or "unknown",
                "error": result["normalized_error"],
                "occurrence_count": 0,
                "tests": []
            }

        failure_groups[fingerprint]["occurrence_count"] += 1

        failure_groups[fingerprint]["tests"].append({
            "project": row["project"],
            "run_id": row["run_id"],
            "test_id": row["test_id"],
            "test_name": row["name"]
        })

    frequent_failures = sorted(
        failure_groups.values(),
        key=lambda item: item["occurrence_count"],
        reverse=True
    )

    return {
        "status_distribution": status_distribution,
        "category_distribution": category_distribution,
        "framework_distribution": framework_distribution,
        "failure_trends": failure_trends,
        "retry_candidates_count": len(retry_candidates),
        "retry_candidates": retry_candidates,
        "frequent_failures": frequent_failures
    }

@app.get("/api/root-cause-intelligence")
def get_root_cause_intelligence(
    project: str | None = None,
    framework: str | None = None
):
    query = """
        SELECT
            tr.project,
            tr.run_id,
            tr.framework,
            tr.created_at,
            res.test_id,
            res.name,
            res.status,
            res.failure_category,
            res.error_message,
            res.stack_trace
        FROM test_runs tr
        JOIN test_results res
            ON tr.id = res.run_db_id
        WHERE LOWER(TRIM(res.status))
            IN ('failed', 'error', 'timed_out', 'flaky')
    """

    params = []

    if project:
        query += " AND LOWER(TRIM(tr.project)) = LOWER(TRIM(?))"
        params.append(project)

    if framework:
        query += " AND LOWER(TRIM(tr.framework)) = LOWER(TRIM(?))"
        params.append(framework)

    query += " ORDER BY tr.created_at DESC, res.id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    root_cause_groups = {}
    category_counts = {}
    incomplete_failures = 0

    for row in rows:
        analysis = analyze_failure(
            error_message=row["error_message"],
            stack_trace=row["stack_trace"],
            framework=row["framework"]
        )

        category = analysis["failure_category"]

        fingerprint_result = generate_failure_fingerprint(
            framework=row["framework"],
            failure_category=category,
            error_message=row["error_message"],
            stack_trace=row["stack_trace"]
        )

        if fingerprint_result is None:
            incomplete_failures += 1
            continue

        fingerprint = fingerprint_result["fingerprint"]

        category_counts[category] = (
            category_counts.get(category, 0) + 1
        )

        if fingerprint not in root_cause_groups:
            root_cause_groups[fingerprint] = {
                "fingerprint": fingerprint,
                "failure_category": category,
                "probable_cause": analysis["probable_cause"],
                "root_cause": analysis["root_cause"],
                "severity": analysis["severity"],
                "confidence": analysis["confidence"],
                "recommendation": analysis["recommendation"],
                "debugging_steps": analysis["debugging_steps"],
                "framework_insight": analysis["framework_insight"],
                "normalized_error": fingerprint_result["normalized_error"],
                "occurrence_count": 0,
                "projects": set(),
                "frameworks": set(),
                "affected_tests": [],
                "runs": []
            }

        group = root_cause_groups[fingerprint]
        group["occurrence_count"] += 1
        group["projects"].add(row["project"])
        group["frameworks"].add(row["framework"])

        group["affected_tests"].append({
            "test_id": row["test_id"],
            "test_name": row["name"]
        })

        group["runs"].append({
            "project": row["project"],
            "run_id": row["run_id"],
            "status": row["status"],
            "created_at": row["created_at"]
        })

    severity_order = {
        "high": 0,
        "medium": 1,
        "low": 2,
        "unknown": 3
    }

    groups = []

    for group in root_cause_groups.values():
        group["projects"] = sorted(group["projects"])
        group["frameworks"] = sorted(group["frameworks"])
        groups.append(group)

    groups.sort(
        key=lambda item: (
            severity_order.get(item["severity"], 3),
            -item["occurrence_count"]
        )
    )

    return {
        "total_failures_analyzed": len(rows),
        "analyzed_failure_groups": len(groups),
        "incomplete_failures": incomplete_failures,
        "category_distribution": category_counts,
        "high_severity_groups": sum(
            1 for group in groups
            if group["severity"] == "high"
        ),
        "root_cause_groups": groups
    }

@app.get("/api/flaky-tests")
def get_flaky_tests(
    min_executions: int = 2,
    project: str | None = None,
    framework: str | None = None
):

    if min_executions < 2 or min_executions > 100:
        raise HTTPException(
            status_code=400,
            detail="min_executions must be between 2 and 100"
        )

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                tr.created_at,
                res.test_id,
                res.name,
                LOWER(TRIM(res.status)) AS status,
                res.retry_count
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
                        WHERE LOWER(TRIM(res.status))
                IN ('passed', 'failed', 'error', 'timed_out')
                AND (
                    ? IS NULL
                    OR LOWER(TRIM(tr.project)) = LOWER(TRIM(?))
                )
                AND (
                    ? IS NULL
                    OR LOWER(TRIM(tr.framework)) = LOWER(TRIM(?))
                )
            ORDER BY tr.created_at DESC, res.id DESC
        """, (
            project, project,
            framework, framework
        )).fetchall()

    test_groups = {}

    for row in rows:

        key = (
            row["project"],
            row["framework"],
            row["test_id"]
        )

        if key not in test_groups:
            test_groups[key] = {
                "project": row["project"],
                "framework": row["framework"],
                "test_id": row["test_id"],
                "test_name": row["name"],
                "total_executions": 0,
                "passed": 0,
                "failed": 0,
                "total_retries": 0,
                "history": []
            }

        group = test_groups[key]

        group["total_executions"] += 1
        group["total_retries"] += row["retry_count"]

        if row["status"] == "passed":
            group["passed"] += 1
        else:
            group["failed"] += 1

        group["history"].append({
            "run_id": row["run_id"],
            "status": row["status"],
            "retry_count": row["retry_count"],
            "created_at": row["created_at"]
        })

    flaky_tests = []

    for group in test_groups.values():

        total = group["total_executions"]
        passed = group["passed"]
        failed = group["failed"]

        if total < min_executions:
            continue

        # Both passing and failing outcomes are required.
        if passed > 0 and failed > 0:

            group["flakiness_percentage"] = round(
                (min(passed, failed) / total) * 200,
                2
            )

            group["classification"] = "flaky"
            group["recommendation"] = (
                "Investigate inconsistent test outcomes, "
                "test data, timing and environment dependencies."
            )

            flaky_tests.append(group)

    flaky_tests.sort(
        key=lambda item: item["flakiness_percentage"],
        reverse=True
    )

    return {
        "total_test_groups_analyzed": len(test_groups),
        "minimum_executions_required": min_executions,
        "flaky_tests_count": len(flaky_tests),
        "flaky_tests": flaky_tests
    }

@app.get("/api/flaky-root-cause-correlation")
def get_flaky_root_cause_correlation(
    min_executions: int = 2,
    project: str | None = None,
    framework: str | None = None
):
    # Get existing flaky test analysis
    flaky_result = get_flaky_tests(
        min_executions=min_executions,
        project=project,
        framework=framework
    )

    flaky_tests = flaky_result["flaky_tests"]

    if not flaky_tests:
        return {
            "total_flaky_tests": 0,
            "correlated_tests_count": 0,
            "incomplete_failures": 0,
            "flaky_tests": []
        }

    # Fetch failed execution details
    query = """
        SELECT
            tr.project,
            tr.run_id,
            tr.framework,
            tr.created_at,
            res.test_id,
            res.name,
            LOWER(TRIM(res.status)) AS status,
            res.error_message,
            res.stack_trace
        FROM test_runs tr
        JOIN test_results res
            ON tr.id = res.run_db_id
        WHERE LOWER(TRIM(res.status))
            IN ('failed', 'error', 'timed_out', 'flaky')
    """

    params = []

    if project:
        query += " AND LOWER(TRIM(tr.project)) = LOWER(TRIM(?))"
        params.append(project)

    if framework:
        query += " AND LOWER(TRIM(tr.framework)) = LOWER(TRIM(?))"
        params.append(framework)

    query += " ORDER BY tr.created_at DESC, res.id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()

    # Group failure analysis by test identity
    failure_lookup = {}
    incomplete_failures = 0

    for row in rows:

        key = (
            row["project"],
            row["framework"].lower(),
            row["test_id"]
        )

        analysis = analyze_failure(
            error_message=row["error_message"],
            stack_trace=row["stack_trace"],
            framework=row["framework"]
        )

        fingerprint_result = generate_failure_fingerprint(
            framework=row["framework"],
            failure_category=analysis["failure_category"],
            error_message=row["error_message"],
            stack_trace=row["stack_trace"]
        )

        if fingerprint_result is None:
            incomplete_failures += 1
            continue

        failure_detail = {
            "run_id": row["run_id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "fingerprint": fingerprint_result["fingerprint"],
            "failure_category": analysis["failure_category"],
            "probable_cause": analysis["probable_cause"],
            "severity": analysis["severity"],
            "confidence": analysis["confidence"],
            "recommendation": analysis["recommendation"],
            "normalized_error": fingerprint_result["normalized_error"]
        }

        failure_lookup.setdefault(key, []).append(failure_detail)

    # Correlate flaky tests with their failed executions
    correlated_tests_count = 0

    for test in flaky_tests:

        key = (
            test["project"],
            test["framework"].lower(),
            test["test_id"]
        )

        test["failure_details"] = failure_lookup.get(key, [])

        if test["failure_details"]:
            correlated_tests_count += 1

    return {
        "total_flaky_tests": len(flaky_tests),
        "correlated_tests_count": correlated_tests_count,
        "incomplete_failures": incomplete_failures,
        "flaky_tests": flaky_tests
    }

@app.get("/api/flaky-test-trends")
def get_flaky_test_trends(
    min_executions: int = 2,
    project: str | None = None,
    framework: str | None = None
):

    if min_executions < 2 or min_executions > 100:
        raise HTTPException(
            status_code=400,
            detail="min_executions must be between 2 and 100"
        )

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                tr.created_at,
                res.test_id,
                res.name,
                LOWER(TRIM(res.status)) AS status,
                res.retry_count,
                res.id AS result_id
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE LOWER(TRIM(res.status))
                IN ('passed', 'failed', 'error', 'timed_out')
                AND (
                    ? IS NULL
                    OR LOWER(TRIM(tr.project)) = LOWER(TRIM(?))
                )
                AND (
                    ? IS NULL
                    OR LOWER(TRIM(tr.framework)) = LOWER(TRIM(?))
                )
                       ORDER BY
                tr.created_at ASC,
                tr.id ASC,
                res.id ASC
        """, (
            project, project,
            framework, framework
        )).fetchall()

    test_groups = {}

    for row in rows:

        key = (
            row["project"],
            row["framework"],
            row["test_id"]
        )

        if key not in test_groups:
            test_groups[key] = {
                "project": row["project"],
                "framework": row["framework"],
                "test_id": row["test_id"],
                "test_name": row["name"],
                "total_executions": 0,
                "passed": 0,
                "failed": 0,
                "trend_points": [],
                "previous_score": None
            }

        group = test_groups[key]

        group["total_executions"] += 1

        if row["status"] == "passed":
            group["passed"] += 1
        else:
            group["failed"] += 1

        total = group["total_executions"]
        passed = group["passed"]
        failed = group["failed"]

        score = None
        direction = "insufficient_data"

        # A score requires at least one pass and one failure.
        if passed > 0 and failed > 0:

            score = round(
                (min(passed, failed) / total) * 200,
                2
            )

            previous_score = group["previous_score"]

            if previous_score is None:
                direction = "baseline"
            elif score < previous_score:
                direction = "improving"
            elif score > previous_score:
                direction = "worsening"
            else:
                direction = "unchanged"

            group["previous_score"] = score

        group["trend_points"].append({
            "run_id": row["run_id"],
            "created_at": row["created_at"],
            "status": row["status"],
            "total_executions": total,
            "passed": passed,
            "failed": failed,
            "flakiness_percentage": score,
            "trend_direction": direction
        })

    test_trends = []

    for group in test_groups.values():

        total = group["total_executions"]

        if total < min_executions:
            continue

        if group["passed"] == 0 or group["failed"] == 0:
            continue

        group["latest_flakiness_percentage"] = (
            group["previous_score"]
        )

        valid_directions = [
            point["trend_direction"]
            for point in group["trend_points"]
            if point["trend_direction"] in (
                "improving",
                "worsening",
                "unchanged"
            )
        ]

        
        group["overall_trend"] = (
            valid_directions[-1]
            if valid_directions
            else "baseline"
        )

        del group["previous_score"]

        test_trends.append(group)

    test_trends.sort(
        key=lambda item: item["latest_flakiness_percentage"],
        reverse=True
    )

    return {
        "total_test_groups_analyzed": len(test_groups),
        "minimum_executions_required": min_executions,
        "tests_with_flaky_history": len(test_trends),
        "test_trends": test_trends
    }

