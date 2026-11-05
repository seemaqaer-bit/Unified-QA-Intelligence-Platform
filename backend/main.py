from project_registry_api import router as project_registry_router
from project_understanding_api import router as project_understanding_router
from typing import Literal, Any
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from requirement_intelligence import analyze_requirements
from rtm_gap_analyzer import analyze_rtm_gaps
from uuid import uuid4
from api_automation_engine import execute_api_test, redact_secrets


from failure_analyzer import analyze_failure
from test_data_intelligence import analyze_test_data
from failure_fingerprint import generate_failure_fingerprint
from test_data_generator import (
    generate_test_data,
    validate_test_data
)
from test_case_generator import generate_test_cases
from requirement_evidence_validator import validate_generated_scenarios


app = FastAPI(title="Unified QA Intelligence Platform")
app.include_router(project_understanding_router)
app.include_router(project_registry_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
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
    source_file: str | None = None
    line_number: int | None = None
    column_number: int | None = None

    # Optional RTM integration
    rtm_test_case_key: str | None = None


class TestRun(BaseModel):
    project: str
    run_id: str
    framework: str = Field(min_length=1)
    environment: str
    tests: list[TestResult]
class APIExecutionRequest(BaseModel):
    project: str = Field(min_length=1)
    environment: str = "QA"

    run_id: str | None = None

    test_id: str = "API-TEST-001"
    name: str = "API Automation Test"

    method: Literal[
        "GET", "POST", "PUT", "PATCH", "DELETE"
    ] = "GET"

    url: str = Field(min_length=1)

    headers: dict[str, str] = Field(default_factory=dict)
    query_params: dict[str, Any] = Field(default_factory=dict)

    auth: dict[str, Any] = Field(default_factory=dict)

    json_body: Any = None
    body: str | None = None

    timeout_seconds: float = Field(
        default=15,
        gt=0,
        le=120
    )

    assertions: list[dict[str, Any]] = Field(
        default_factory=list
    )

    rtm_test_case_key: str | None = None

class FailureAnalysisRequest(BaseModel):
    framework: str
    error_message: str
    stack_trace: str | None = None
class TestDataAnalysisRequest(BaseModel):
    test_data: dict[str, Any]
    required_fields: list[str] = Field(default_factory=list)
    field_rules: dict[str, dict[str, Any]] = Field(
        default_factory=dict
    )
class TestDataGenerationRequest(BaseModel):
    test_type: Literal["valid", "invalid", "boundary", "random"]
    count: int = Field(default=5, ge=1, le=100)
    required_fields: list[str] = Field(default_factory=list)
    field_rules: dict[str, dict[str, Any]] = Field(
        default_factory=dict
    )
class TestDataValidationRequest(BaseModel):
    records: list[dict[str, Any]]
    required_fields: list[str] = Field(default_factory=list)
    field_rules: dict[str, dict[str, Any]] = Field(
        default_factory=dict
    )
class RequirementAnalysisRequest(BaseModel):
    requirement_text: str = Field(min_length=1)
class RequirementCreateRequest(BaseModel):
    project: str = Field(min_length=1)
    requirement_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None
    requirement_type: Literal[
        "epic", "feature", "user_story",
        "pbi", "brd", "frd", "other"
    ] = "user_story"
    priority: Literal[
        "low", "medium", "high", "critical"
    ] = "medium"

class TestCaseGenerationRequest(BaseModel):
    requirement_text: str = ""
    acceptance_criteria: str = ""
    scenario_types: list[str] | None = None
    max_test_cases: int = 50

class AcceptanceCriteriaCreateRequest(BaseModel):
    requirement_id: int = Field(gt=0)
    criterion_key: str = Field(min_length=1)
    description: str = Field(min_length=1)


class RTMTestCaseCreateRequest(BaseModel):
    project: str = Field(min_length=1)
    test_case_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    scenario_type: Literal[
        "positive", "negative", "boundary",
        "api", "integration", "other"
    ] = "positive"
    steps: str | None = None
    expected_result: str | None = None


class RequirementTestCaseMappingRequest(BaseModel):
    requirement_id: int = Field(gt=0)
    acceptance_criteria_id: int | None = Field(default=None, gt=0)
    test_case_id: int = Field(gt=0)

STATUSES = [
    "passed", "failed", "skipped",
    "timed_out", "error", "flaky", "unknown"
]


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Enable foreign key constraints
    conn.execute("PRAGMA foreign_keys = ON")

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
         # RTM Module: Requirements
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requirements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                requirement_key TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                requirement_type TEXT NOT NULL DEFAULT 'user_story',
                priority TEXT NOT NULL DEFAULT 'medium',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(project, requirement_key)
            )
        """)

        # RTM Module: Acceptance Criteria
        conn.execute("""
            CREATE TABLE IF NOT EXISTS acceptance_criteria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                requirement_id INTEGER NOT NULL,
                criterion_key TEXT NOT NULL,
                description TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(requirement_id)
                    REFERENCES requirements(id)
                    ON DELETE CASCADE,
                UNIQUE(requirement_id, criterion_key)
            )
        """)

        # RTM Module: Test Cases
        conn.execute("""
            CREATE TABLE IF NOT EXISTS rtm_test_cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                test_case_key TEXT NOT NULL,
                title TEXT NOT NULL,
                scenario_type TEXT NOT NULL DEFAULT 'positive',
                steps TEXT,
                expected_result TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(project, test_case_key)
            )
        """)

        # RTM Module: Requirement-to-Test Case Mapping
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requirement_test_case_map (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                requirement_id INTEGER NOT NULL,
                acceptance_criteria_id INTEGER,
                test_case_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(requirement_id)
                    REFERENCES requirements(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(acceptance_criteria_id)
                    REFERENCES acceptance_criteria(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(test_case_id)
                    REFERENCES rtm_test_cases(id)
                    ON DELETE CASCADE,
                UNIQUE(requirement_id, acceptance_criteria_id, test_case_id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rtm_requirements_project
            ON requirements(project)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_rtm_test_cases_project
            ON rtm_test_cases(project)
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
        if "rtm_test_case_key" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN rtm_test_case_key TEXT
            """)

        if "source_file" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN source_file TEXT
            """)

        if "line_number" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN line_number INTEGER
            """)

        if "column_number" not in existing_columns:
            conn.execute("""
                ALTER TABLE test_results
                ADD COLUMN column_number INTEGER
            """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_test_results_rtm_key
            ON test_results(rtm_test_case_key)
        """)


initialize_database()


@app.get("/health")
def health():
    return {"status": "healthy"}

@app.post("/api/api-automation/execute")
def execute_api_automation(request: APIExecutionRequest):

    # Generate a unique run ID if not supplied.
    run_id = request.run_id or f"API-RUN-{uuid4().hex[:12]}"

    # Convert request model into engine configuration.
    config = request.dict(exclude_none=True)

    config.pop("project", None)
    config.pop("environment", None)
    config.pop("run_id", None)
    config.pop("rtm_test_case_key", None)

    # Execute API test.
    result = execute_api_test(config)

    # Extra secret masking before returning results.
    def sanitize_output(value):
        if isinstance(value, str):
            return redact_secrets(value, config)

        if isinstance(value, list):
            return [sanitize_output(item) for item in value]

        if isinstance(value, dict):
            return {
                key: sanitize_output(item)
                for key, item in value.items()
            }

        return value

    result = sanitize_output(result)

    # Convert engine output into the existing TestResult model.
    test_result = TestResult(
        test_id=result["test_id"],
        name=result["name"],
        status=result["status"],
        duration_ms=result["duration_ms"],
        retry_count=result["retry_count"],
        failure_category=result["failure_category"],
        error_message=result["error_message"],
        stack_trace=result["stack_trace"],
        rtm_test_case_key=request.rtm_test_case_key
    )

    # Reuse the existing database ingestion endpoint.
    run_payload = TestRun(
        project=request.project,
        run_id=run_id,
        framework="api",
        environment=request.environment,
        tests=[test_result]
    )

    saved_result = ingest_test_run(run_payload)

    return {
        "message": "API test execution completed",
        "execution": result,
        "database": saved_result
    }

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

             # Validate RTM test case references when provided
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

            conn.executemany("""
                INSERT INTO test_results (
                    run_db_id, test_id, name, status,
                    duration_ms, retry_count, failure_category,
                    error_message, stack_trace,
                    source_file, line_number, column_number,
                    rtm_test_case_key
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    test.stack_trace,
                    test.source_file,
                    test.line_number,
                    test.column_number,
                    test.rtm_test_case_key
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

        
              # 5. Retry candidates - grouped by unique test
        retry_rows = conn.execute("""
            SELECT
                tr.project,
                tr.run_id,
                tr.framework,
                tr.created_at,
                res.id AS result_id,
                res.test_id,
                res.name,
                res.status,
                res.duration_ms,
                res.retry_count,
                res.failure_category,
                res.rtm_test_case_key
            FROM test_runs tr
            JOIN test_results res
                ON tr.id = res.run_db_id
            WHERE COALESCE(res.retry_count, 0) > 0
            ORDER BY
                tr.created_at DESC,
                tr.id DESC,
                res.id DESC
        """).fetchall()

        retry_groups = {}

        for row in retry_rows:

            test_key = (
                row["project"],
                row["framework"],
                row["test_id"] or row["name"]
            )

            if test_key not in retry_groups:
                retry_groups[test_key] = {
                    "project": row["project"],
                    "framework": row["framework"],
                    "test_id": row["test_id"],
                    "test_name": row["name"],

                    # Latest execution details
                    "run_id": row["run_id"],
                    "status": row["status"],
                    "duration_ms": row["duration_ms"],
                    "retry_count": row["retry_count"],
                    "failure_category": row["failure_category"],
                    "rtm_test_case_key": row["rtm_test_case_key"],
                    "created_at": row["created_at"],

                    # Aggregated execution details
                    "execution_count": 0,
                    "total_retry_count": 0,
                    "execution_history": []
                }

            candidate = retry_groups[test_key]

            candidate["execution_count"] += 1
            candidate["total_retry_count"] += (
                row["retry_count"] or 0
            )

            candidate["execution_history"].append({
                "run_id": row["run_id"],
                "status": row["status"],
                "duration_ms": row["duration_ms"],
                "retry_count": row["retry_count"],
                "created_at": row["created_at"]
            })

        # Loop completed - convert dictionary into list
        retry_candidates = list(retry_groups.values())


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

        category = analysis.get(
            "failure_category",
            "unknown"
        )

        # Count every failure, including incomplete failures.
        category_counts[category] = (
            category_counts.get(category, 0) + 1
        )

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
                "normalized_error": fingerprint_result[
                    "normalized_error"
                ],

                "occurrence_count": 0,
                "affected_tests": [],
                "runs": [],

                "projects": set(),
                "frameworks": set(),

                # New intelligence fields
                "affected_test_map": {},
                "recurrence_by_project": {},
                "error_examples": [],
                "first_seen": None,
                "last_seen": None
            }

        group = root_cause_groups[fingerprint]

        group["occurrence_count"] += 1

        group["projects"].add(row["project"])
        group["frameworks"].add(row["framework"])

        # Track first and last occurrence.
        created_at = row["created_at"]

        if created_at:
            if (
                group["first_seen"] is None
                or created_at < group["first_seen"]
            ):
                group["first_seen"] = created_at

            if (
                group["last_seen"] is None
                or created_at > group["last_seen"]
            ):
                group["last_seen"] = created_at

        # Unique affected test identification.
        test_key = (
            row["project"],
            row["framework"],
            row["test_id"] or row["name"]
        )

        if test_key not in group["affected_test_map"]:
            group["affected_test_map"][test_key] = {
                "test_id": row["test_id"],
                "test_name": row["name"],
                "project": row["project"],
                "framework": row["framework"],
                "occurrence_count": 0
            }

        group["affected_test_map"][test_key][
            "occurrence_count"
        ] += 1

        # Project-wise recurrence.
        project_name = row["project"] or "Unknown"

        group["recurrence_by_project"][project_name] = (
            group["recurrence_by_project"].get(
                project_name, 0
            ) + 1
        )

        # Preserve execution history.
        group["runs"].append({
            "project": row["project"],
            "run_id": row["run_id"],
            "status": row["status"],
            "created_at": row["created_at"]
        })

        # Keep up to 3 representative error examples.
        if len(group["error_examples"]) < 3:
            error_example = {
                "test_id": row["test_id"],
                "test_name": row["name"],
                "project": row["project"],
                "run_id": row["run_id"],
                "status": row["status"],
                "error_message": row["error_message"],
                "stack_trace": row["stack_trace"],
                "created_at": row["created_at"]
            }

            group["error_examples"].append(error_example)

    severity_order = {
        "high": 0,
        "medium": 1,
        "low": 2,
        "unknown": 3
    }

    groups = []

    for group in root_cause_groups.values():

        # Convert sets into JSON-compatible lists.
        group["projects"] = sorted(
            group["projects"],
            key=lambda value: str(value)
        )

        group["frameworks"] = sorted(
            group["frameworks"],
            key=lambda value: str(value)
        )

        # Convert unique test map into a list.
        group["affected_tests"] = list(
            group["affected_test_map"].values()
        )

        group["affected_test_count"] = len(
            group["affected_tests"]
        )

        # Remove internal processing field.
        del group["affected_test_map"]

        # Recurrence indicator.
        group["recurring"] = (
            group["occurrence_count"] > 1
        )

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

        "recurring_root_cause_groups": sum(
            1 for group in groups
            if group["recurring"]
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
                res.id AS result_id,
                res.test_id,
                res.name,
                LOWER(TRIM(res.status)) AS status,
                COALESCE(res.retry_count, 0) AS retry_count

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
                tr.created_at DESC,
                tr.id DESC,
                res.id DESC

        """, (
            project, project,
            framework, framework
        )).fetchall()

    test_groups = {}

    for row in rows:

        test_key = (
            row["project"],
            row["framework"],
            row["test_id"] or row["name"]
        )

        if test_key not in test_groups:

            test_groups[test_key] = {
                "project": row["project"],
                "framework": row["framework"],
                "test_id": row["test_id"],
                "test_name": row["name"],

                "total_executions": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "timed_out": 0,

                "total_retries": 0,

                "latest_run_id": row["run_id"],
                "latest_status": row["status"],
                "latest_execution": row["created_at"],

                "history": []
            }

        group = test_groups[test_key]

        group["total_executions"] += 1
        group["total_retries"] += row["retry_count"]

        if row["status"] == "passed":
            group["passed"] += 1

        elif row["status"] == "failed":
            group["failed"] += 1

        elif row["status"] == "error":
            group["errors"] += 1

        elif row["status"] == "timed_out":
            group["timed_out"] += 1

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

        unsuccessful = (
            group["failed"]
            + group["errors"]
            + group["timed_out"]
        )

        if total < min_executions:
            continue

        group["pass_rate_percentage"] = round(
            (passed / total) * 100, 2
        )

        group["failure_rate_percentage"] = round(
            (unsuccessful / total) * 100, 2
        )

        group["flakiness_percentage"] = round(
            (min(passed, unsuccessful) / total) * 200, 2
        )

        # Both successful and unsuccessful outcomes are required.
        if passed > 0 and unsuccessful > 0:

            group["classification"] = "flaky"

            group["recommendation"] = (
                "Investigate inconsistent test outcomes, "
                "test data, timing, environment dependencies "
                "and application stability."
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
@app.post("/api/test-data/analyze")
def analyze_test_data_endpoint(
    request: TestDataAnalysisRequest
):
    try:
        result = analyze_test_data(
            test_data=request.test_data,
            required_fields=request.required_fields,
            field_rules=request.field_rules
        )

        return result

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )
@app.post("/api/test-data/generate")
def generate_test_data_endpoint(
    request: TestDataGenerationRequest
):
    try:
        return generate_test_data(
            test_type=request.test_type,
            count=request.count,
            required_fields=request.required_fields,
            field_rules=request.field_rules
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

@app.post("/api/test-data/validate")
def validate_test_data_endpoint(
    request: TestDataValidationRequest
):
    try:
        result = validate_test_data(
            records=request.records,
            required_fields=request.required_fields,
            field_rules=request.field_rules
        )

        return result

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )
@app.post("/api/requirements/analyze")
def analyze_requirements_endpoint(
    request: RequirementAnalysisRequest
):
    try:
        return analyze_requirements(
            requirement_text=request.requirement_text
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

# =====================================================
# RTM MODULE - REQUIREMENT MANAGEMENT
# =====================================================

@app.post("/api/rtm/requirements")
def create_requirement(request: RequirementCreateRequest):

    try:
        with get_connection() as conn:

            cursor = conn.execute("""
                INSERT INTO requirements (
                    project,
                    requirement_key,
                    title,
                    description,
                    requirement_type,
                    priority
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                request.project.strip(),
                request.requirement_key.strip(),
                request.title.strip(),
                request.description,
                request.requirement_type,
                request.priority
            ))

            requirement_id = cursor.lastrowid

            row = conn.execute("""
                SELECT * FROM requirements
                WHERE id = ?
            """, (requirement_id,)).fetchone()

        return {
            "message": "Requirement created successfully",
            "requirement": dict(row)
        }

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Requirement key already exists in this project."
        )


@app.get("/api/rtm/requirements")
def get_requirements(project: str | None = None):

    with get_connection() as conn:

        if project:
            rows = conn.execute("""
                SELECT *
                FROM requirements
                WHERE LOWER(TRIM(project)) = LOWER(TRIM(?))
                ORDER BY id DESC
            """, (project,)).fetchall()

        else:
            rows = conn.execute("""
                SELECT *
                FROM requirements
                ORDER BY id DESC
            """).fetchall()

    return {
        "total_requirements": len(rows),
        "requirements": [dict(row) for row in rows]
    }

# =====================================================
# RTM MODULE - ACCEPTANCE CRITERIA
# =====================================================

@app.post("/api/rtm/acceptance-criteria")
def create_acceptance_criteria(request: AcceptanceCriteriaCreateRequest):

    with get_connection() as conn:

        requirement = conn.execute("""
            SELECT id
            FROM requirements
            WHERE id = ?
        """, (request.requirement_id,)).fetchone()

        if not requirement:
            raise HTTPException(
                status_code=404,
                detail="Requirement not found."
            )

        try:
            cursor = conn.execute("""
                INSERT INTO acceptance_criteria (
                    requirement_id,
                    criterion_key,
                    description
                )
                VALUES (?, ?, ?)
            """, (
                request.requirement_id,
                request.criterion_key.strip(),
                request.description.strip()
            ))

            criterion_id = cursor.lastrowid

            row = conn.execute("""
                SELECT *
                FROM acceptance_criteria
                WHERE id = ?
            """, (criterion_id,)).fetchone()

            return {
                "message": "Acceptance criteria created successfully",
                "acceptance_criteria": dict(row)
            }

        except sqlite3.IntegrityError:
            raise HTTPException(
                status_code=409,
                detail="Acceptance criteria key already exists for this requirement."
            )


@app.get("/api/rtm/acceptance-criteria/{requirement_id}")
def get_acceptance_criteria(requirement_id: int):

    with get_connection() as conn:

        requirement = conn.execute("""
            SELECT id
            FROM requirements
            WHERE id = ?
        """, (requirement_id,)).fetchone()

        if not requirement:
            raise HTTPException(
                status_code=404,
                detail="Requirement not found."
            )

        rows = conn.execute("""
            SELECT *
            FROM acceptance_criteria
            WHERE requirement_id = ?
            ORDER BY id ASC
        """, (requirement_id,)).fetchall()

    return {
        "requirement_id": requirement_id,
        "total_acceptance_criteria": len(rows),
        "acceptance_criteria": [dict(row) for row in rows]
    }

# =====================================================
# RTM MODULE - TEST CASE MANAGEMENT
# =====================================================

@app.post("/api/rtm/test-cases")
def create_rtm_test_case(request: RTMTestCaseCreateRequest):

    try:
        with get_connection() as conn:

            cursor = conn.execute("""
                INSERT INTO rtm_test_cases (
                    project,
                    test_case_key,
                    title,
                    scenario_type,
                    steps,
                    expected_result
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                request.project.strip(),
                request.test_case_key.strip(),
                request.title.strip(),
                request.scenario_type,
                request.steps,
                request.expected_result
            ))

            test_case_id = cursor.lastrowid

            row = conn.execute("""
                SELECT *
                FROM rtm_test_cases
                WHERE id = ?
            """, (test_case_id,)).fetchone()

        return {
            "message": "Test case created successfully",
            "test_case": dict(row)
        }

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Test case key already exists in this project."
        )


@app.get("/api/rtm/test-cases")
def get_rtm_test_cases(project: str | None = None):

    with get_connection() as conn:

        if project:
            rows = conn.execute("""
                SELECT *
                FROM rtm_test_cases
                WHERE LOWER(TRIM(project)) = LOWER(TRIM(?))
                ORDER BY id DESC
            """, (project,)).fetchall()

        else:
            rows = conn.execute("""
                SELECT *
                FROM rtm_test_cases
                ORDER BY id DESC
            """).fetchall()

    return {
        "total_test_cases": len(rows),
        "test_cases": [dict(row) for row in rows]
    }

# =====================================================
# RTM MODULE - REQUIREMENT TEST CASE MAPPING
# =====================================================

@app.post("/api/rtm/mappings")
def create_requirement_test_case_mapping(
    request: RequirementTestCaseMappingRequest
):
    try:
        with get_connection() as conn:

            # 1. Validate requirement
            requirement = conn.execute("""
                SELECT id, project, requirement_key, title
                FROM requirements
                WHERE id = ?
            """, (request.requirement_id,)).fetchone()

            if not requirement:
                raise HTTPException(
                    status_code=404,
                    detail="Requirement not found."
                )

            # 2. Validate test case
            test_case = conn.execute("""
                SELECT id, project, test_case_key, title
                FROM rtm_test_cases
                WHERE id = ?
            """, (request.test_case_id,)).fetchone()

            if not test_case:
                raise HTTPException(
                    status_code=404,
                    detail="Test case not found."
                )

            # 3. Ensure both belong to the same project
            if requirement["project"].strip().lower() != test_case["project"].strip().lower():
                raise HTTPException(
                    status_code=400,
                    detail="Requirement and test case must belong to the same project."
                )

            # 4. Validate acceptance criteria if provided
            if request.acceptance_criteria_id is not None:

                criterion = conn.execute("""
                    SELECT id
                    FROM acceptance_criteria
                    WHERE id = ? AND requirement_id = ?
                """, (
                    request.acceptance_criteria_id,
                    request.requirement_id
                )).fetchone()

                if not criterion:
                    raise HTTPException(
                        status_code=400,
                        detail="Acceptance criteria does not belong to this requirement."
                    )

            # 5. Check duplicate mapping
            if request.acceptance_criteria_id is None:
                existing = conn.execute("""
                    SELECT id
                    FROM requirement_test_case_map
                    WHERE requirement_id = ?
                    AND test_case_id = ?
                    AND acceptance_criteria_id IS NULL
                """, (
                    request.requirement_id,
                    request.test_case_id
                )).fetchone()

            else:
                existing = conn.execute("""
                    SELECT id
                    FROM requirement_test_case_map
                    WHERE requirement_id = ?
                    AND test_case_id = ?
                    AND acceptance_criteria_id = ?
                """, (
                    request.requirement_id,
                    request.test_case_id,
                    request.acceptance_criteria_id
                )).fetchone()

            if existing:
                raise HTTPException(
                    status_code=409,
                    detail="This test case is already mapped to the requirement and acceptance criteria."
                )

            # 6. Create mapping
            cursor = conn.execute("""
                INSERT INTO requirement_test_case_map (
                    requirement_id,
                    acceptance_criteria_id,
                    test_case_id
                )
                VALUES (?, ?, ?)
            """, (
                request.requirement_id,
                request.acceptance_criteria_id,
                request.test_case_id
            ))

            mapping_id = cursor.lastrowid

            mapping = conn.execute("""
                SELECT
                    m.id,
                    m.requirement_id,
                    r.requirement_key,
                    m.acceptance_criteria_id,
                    ac.criterion_key,
                    m.test_case_id,
                    tc.test_case_key,
                    m.created_at
                FROM requirement_test_case_map m
                JOIN requirements r
                    ON r.id = m.requirement_id
                LEFT JOIN acceptance_criteria ac
                    ON ac.id = m.acceptance_criteria_id
                JOIN rtm_test_cases tc
                    ON tc.id = m.test_case_id
                WHERE m.id = ?
            """, (mapping_id,)).fetchone()

        return {
            "message": "Test case mapped to requirement successfully",
            "mapping": dict(mapping)
        }

    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Unable to create mapping due to a database constraint."
        )


@app.get("/api/rtm/mappings")
def get_requirement_test_case_mappings(
    requirement_id: int | None = None
):
    with get_connection() as conn:

        query = """
            SELECT
                m.id,
                m.requirement_id,
                r.requirement_key,
                r.title AS requirement_title,
                m.acceptance_criteria_id,
                ac.criterion_key,
                m.test_case_id,
                tc.test_case_key,
                tc.title AS test_case_title,
                tc.scenario_type,
                m.created_at
            FROM requirement_test_case_map m
            JOIN requirements r
                ON r.id = m.requirement_id
            LEFT JOIN acceptance_criteria ac
                ON ac.id = m.acceptance_criteria_id
            JOIN rtm_test_cases tc
                ON tc.id = m.test_case_id
        """

        if requirement_id is not None:
            query += " WHERE m.requirement_id = ?"
            rows = conn.execute(
                query + " ORDER BY m.id DESC",
                (requirement_id,)
            ).fetchall()
        else:
            rows = conn.execute(
                query + " ORDER BY m.id DESC"
            ).fetchall()

    return {
        "total_mappings": len(rows),
        "mappings": [dict(row) for row in rows]
    }

# =====================================================
# RTM MODULE - REQUIREMENT COVERAGE REPORT
# =====================================================

@app.get("/api/rtm/coverage")
def get_rtm_coverage(project: str | None = None):

    with get_connection() as conn:

        # 1. Fetch requirements
        requirement_query = """
            SELECT *
            FROM requirements
        """
        requirement_params = []

        if project:
            requirement_query += """
                WHERE LOWER(TRIM(project)) = LOWER(TRIM(?))
            """
            requirement_params.append(project)

        requirement_query += " ORDER BY id"

        requirements = conn.execute(
            requirement_query,
            requirement_params
        ).fetchall()

        # 2. Fetch acceptance criteria and their mapped test cases
        criteria_query = """
            SELECT
                ac.id,
                ac.requirement_id,
                ac.criterion_key,
                ac.description,
                COUNT(DISTINCT tc.id) AS mapped_test_cases
            FROM acceptance_criteria ac
            JOIN requirements r
                ON r.id = ac.requirement_id
            LEFT JOIN requirement_test_case_map m
                ON m.acceptance_criteria_id = ac.id
            LEFT JOIN rtm_test_cases tc
                ON tc.id = m.test_case_id
                AND LOWER(TRIM(tc.project)) = LOWER(TRIM(r.project))
            WHERE 1 = 1
        """

        criteria_params = []

        if project:
            criteria_query += """
                AND LOWER(TRIM(r.project)) = LOWER(TRIM(?))
            """
            criteria_params.append(project)

        criteria_query += """
            GROUP BY ac.id
            ORDER BY ac.id
        """

        criteria_rows = conn.execute(
            criteria_query,
            criteria_params
        ).fetchall()

        # 3. Fetch requirement-level mappings
        direct_mapping_query = """
                SELECT
                    m.requirement_id,
                    COUNT(DISTINCT tc.id) AS mapped_test_cases
                FROM requirement_test_case_map m
                JOIN requirements r
                    ON r.id = m.requirement_id
                JOIN rtm_test_cases tc
                    ON tc.id = m.test_case_id
                    AND LOWER(TRIM(tc.project)) = LOWER(TRIM(r.project))
                WHERE m.acceptance_criteria_id IS NULL
            """

        direct_mapping_params = []

        if project:
            direct_mapping_query += """
                AND LOWER(TRIM(r.project)) = LOWER(TRIM(?))
            """
            direct_mapping_params.append(project)

        direct_mapping_query += """
            GROUP BY m.requirement_id
        """

        direct_mapping_rows = conn.execute(
            direct_mapping_query,
            direct_mapping_params
        ).fetchall()

        # 4. Fetch test case statistics
        test_case_query = """
            SELECT
                COUNT(DISTINCT tc.id) AS total_test_cases,
                COUNT(DISTINCT CASE
                    WHEN m.test_case_id IS NOT NULL
                    THEN tc.id
                END) AS mapped_test_cases
            FROM rtm_test_cases tc
            LEFT JOIN requirement_test_case_map m
                ON m.test_case_id = tc.id
            WHERE 1 = 1
        """
        test_case_params = []

        if project:
            test_case_query += """
                AND LOWER(TRIM(tc.project)) = LOWER(TRIM(?))
            """
            test_case_params.append(project)

        test_case_stats = conn.execute(
            test_case_query,
            test_case_params
        ).fetchone()

        # 5. Fetch scenario type distribution
        scenario_query = """
                SELECT
                    tc.scenario_type,
                    COUNT(DISTINCT tc.id) AS total_test_cases,
                    COUNT(DISTINCT CASE
                        WHEN r.id IS NOT NULL THEN tc.id
                    END) AS mapped_test_cases
                FROM rtm_test_cases tc
                LEFT JOIN requirement_test_case_map m
                    ON m.test_case_id = tc.id
                LEFT JOIN requirements r
                    ON r.id = m.requirement_id
                    AND LOWER(TRIM(r.project)) = LOWER(TRIM(tc.project))
                WHERE 1 = 1
            """

        scenario_params = []

        if project:
            scenario_query += """
                AND LOWER(TRIM(tc.project)) = LOWER(TRIM(?))
            """
            scenario_params.append(project)

        scenario_query += """
            GROUP BY tc.scenario_type
            ORDER BY tc.scenario_type
        """

        scenario_rows = conn.execute(
            scenario_query,
            scenario_params
        ).fetchall()

        # 6. Fetch unmapped test cases
        unmapped_query = """
            SELECT
                tc.id,
                tc.project,
                tc.test_case_key,
                tc.title,
                tc.scenario_type
            FROM rtm_test_cases tc
            WHERE NOT EXISTS (
                SELECT 1
                FROM requirement_test_case_map m
                WHERE m.test_case_id = tc.id
            )
        """
        unmapped_params = []

        if project:
                unmapped_query = """
                    SELECT
                        tc.id,
                        tc.project,
                        tc.test_case_key,
                        tc.title,
                        tc.scenario_type
                    FROM rtm_test_cases tc
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM requirement_test_case_map m
                        JOIN requirements r
                            ON r.id = m.requirement_id
                        WHERE m.test_case_id = tc.id
                        AND LOWER(TRIM(r.project)) = LOWER(TRIM(tc.project))
                    )
                """

                unmapped_params = []

                if project:
                    unmapped_query += """
                        AND LOWER(TRIM(tc.project)) = LOWER(TRIM(?))
                    """
                    unmapped_params.append(project)

                unmapped_rows = conn.execute(
                    unmapped_query,
                    unmapped_params
                ).fetchall()

    # 7. Organize acceptance criteria by requirement
    criteria_by_requirement = {}

    for row in criteria_rows:
        criteria_by_requirement.setdefault(
            row["requirement_id"], []
        ).append({
            "acceptance_criteria_id": row["id"],
            "criterion_key": row["criterion_key"],
            "description": row["description"],
            "mapped_test_cases": row["mapped_test_cases"],
            "status": (
                "covered"
                if row["mapped_test_cases"] > 0
                else "uncovered"
            )
        })

    direct_mapping_by_requirement = {
        row["requirement_id"]: row["mapped_test_cases"]
        for row in direct_mapping_rows
    }

    # 8. Calculate requirement coverage
    fully_covered = 0
    partially_covered = 0
    uncovered = 0

    requirement_details = []

    for requirement in requirements:

        requirement_id = requirement["id"]

        criteria = criteria_by_requirement.get(
            requirement_id, []
        )

        total_criteria = len(criteria)

        covered_criteria = sum(
            1 for item in criteria
            if item["status"] == "covered"
        )

        direct_mapped_test_cases = (
            direct_mapping_by_requirement.get(
                requirement_id, 0
            )
        )

        if total_criteria > 0:

            if covered_criteria == total_criteria:
                status = "fully_covered"
                fully_covered += 1

            elif covered_criteria > 0 or direct_mapped_test_cases > 0:
                status = "partially_covered"
                partially_covered += 1

            else:
                status = "uncovered"
                uncovered += 1

        else:

            if direct_mapped_test_cases > 0:
                status = "fully_covered"
                fully_covered += 1
            else:
                status = "uncovered"
                uncovered += 1

        requirement_details.append({
            "requirement_id": requirement_id,
            "requirement_key": requirement["requirement_key"],
            "title": requirement["title"],
            "project": requirement["project"],
            "priority": requirement["priority"],
            "total_acceptance_criteria": total_criteria,
            "covered_acceptance_criteria": covered_criteria,
            "uncovered_acceptance_criteria": (
                total_criteria - covered_criteria
            ),
            "direct_mapped_test_cases": direct_mapped_test_cases,
            "coverage_status": status,
            "acceptance_criteria": criteria
        })

    total_requirements = len(requirements)

    coverage_percentage = (
        round(
            (fully_covered / total_requirements) * 100,
            2
        )
        if total_requirements > 0
        else 0
    )

    total_test_cases = test_case_stats["total_test_cases"] or 0
    mapped_test_cases = test_case_stats["mapped_test_cases"] or 0

    return {
        "project": project or "all_projects",

        "summary": {
            "total_requirements": total_requirements,
            "fully_covered": fully_covered,
            "partially_covered": partially_covered,
            "uncovered": uncovered,
            "coverage_percentage": coverage_percentage,
            "coverage_formula": (
                "Fully covered requirements / "
                "Total requirements * 100"
            )
        },

        "test_case_summary": {
            "total_test_cases": total_test_cases,
            "mapped_test_cases": mapped_test_cases,
            "unmapped_test_cases": len(unmapped_rows)
        },

        "scenario_type_coverage": [
            {
                "scenario_type": row["scenario_type"],
                "total_test_cases": row["total_test_cases"],
                "mapped_test_cases": row["mapped_test_cases"]
            }
            for row in scenario_rows
        ],

        "requirements": requirement_details,

        "unmapped_test_cases": [
            dict(row) for row in unmapped_rows
        ]
    }

# =====================================================
# RTM MODULE - INTELLIGENT GAP ANALYSIS
# =====================================================

@app.get("/api/rtm/gap-analysis")
def get_rtm_gap_analysis(project: str | None = None):

    with get_connection() as conn:

        # 1. Fetch requirements
        requirement_query = """
            SELECT *
            FROM requirements
            WHERE 1 = 1
        """
        requirement_params = []

        if project:
            requirement_query += """
                AND LOWER(TRIM(project)) = LOWER(TRIM(?))
            """
            requirement_params.append(project)

        requirement_query += " ORDER BY id"

        requirements = [
            dict(row)
            for row in conn.execute(
                requirement_query,
                requirement_params
            ).fetchall()
        ]

        # 2. Fetch acceptance criteria
        criteria_query = """
            SELECT ac.*
            FROM acceptance_criteria ac
            JOIN requirements r
                ON r.id = ac.requirement_id
            WHERE 1 = 1
        """
        criteria_params = []

        if project:
            criteria_query += """
                AND LOWER(TRIM(r.project)) = LOWER(TRIM(?))
            """
            criteria_params.append(project)

        criteria_query += " ORDER BY ac.id"

        acceptance_criteria = [
            dict(row)
            for row in conn.execute(
                criteria_query,
                criteria_params
            ).fetchall()
        ]

        # 3. Fetch test cases
        test_case_query = """
            SELECT
                id,
                project,
                test_case_key,
                title,
                scenario_type,
                steps AS description,
                expected_result
            FROM rtm_test_cases
            WHERE 1 = 1
        """
        test_case_params = []

        if project:
            test_case_query += """
                AND LOWER(TRIM(project)) = LOWER(TRIM(?))
            """
            test_case_params.append(project)

        test_case_query += " ORDER BY id"

        test_cases = [
            dict(row)
            for row in conn.execute(
                test_case_query,
                test_case_params
            ).fetchall()
        ]

        # 4. Fetch mappings
        mapping_query = """
            SELECT m.*
            FROM requirement_test_case_map m
            JOIN requirements r
                ON r.id = m.requirement_id
            WHERE 1 = 1
        """
        mapping_params = []

        if project:
            mapping_query += """
                AND LOWER(TRIM(r.project)) = LOWER(TRIM(?))
            """
            mapping_params.append(project)

        mapping_query += " ORDER BY m.id"

        mappings = [
            dict(row)
            for row in conn.execute(
                mapping_query,
                mapping_params
            ).fetchall()
        ]

    # 5. Run RTM Gap Analyzer
    try:
        result = analyze_rtm_gaps(
            requirements=requirements,
            acceptance_criteria=acceptance_criteria,
            test_cases=test_cases,
            mappings=mappings
        )

        return {
            "project": project or "all_projects",
            **result
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"RTM gap analysis failed: {str(error)}"
        )

@app.post("/api/test-cases/generate")
def generate_test_cases_api(request: TestCaseGenerationRequest):

    try:
        # Step 1: Generate test cases
        result = generate_test_cases(
            requirement_text=request.requirement_text,
            acceptance_criteria=request.acceptance_criteria,
            scenario_types=request.scenario_types,
            max_test_cases=request.max_test_cases
        )

        # Step 2: Prepare requirement evidence
        # Include acceptance criteria when requirement text is empty.
        validation_requirement = "\n".join(
            part.strip()
            for part in (
                request.requirement_text,
                request.acceptance_criteria
            )
            if part and part.strip()
        )

        # Step 3: Validate generated test cases
        validation_result = validate_generated_scenarios(
            requirement=validation_requirement,
            scenarios=result.get("test_cases", [])
        )

        # Step 4: Preserve existing response fields
        # and add evidence validation results.
        result["evidence_validation"] = validation_result

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    except TypeError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Test case generation failed: {str(exc)}"
        )

