import sqlite3
import pytest
from fastapi.testclient import TestClient

import test_runs_api
from main import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def isolated_test_database(tmp_path, monkeypatch):

    db_path = tmp_path / "test_qa_platform.db"

    # Create minimal schema required by ingest_test_run().
    with sqlite3.connect(db_path) as conn:

        conn.execute("""
            CREATE TABLE test_runs (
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
            CREATE TABLE test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_db_id INTEGER NOT NULL,
                test_id TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms INTEGER NOT NULL,
                retry_count INTEGER NOT NULL,
                failure_category TEXT,
                error_message TEXT,
                stack_trace TEXT,
                source_file TEXT,
                line_number INTEGER,
                column_number INTEGER,
                rtm_test_case_key TEXT,
                FOREIGN KEY(run_db_id) REFERENCES test_runs(id)
            )
        """)

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        test_runs_api,
        "get_connection",
        test_connection
    )

    return db_path



def make_payload(report, run_id="PW-API-TEST-001"):
    return {
        "project": "API Test Project",
        "run_id": run_id,
        "environment": "QA",
        "report_format": "json",
        "report": report
    }


# TEST 1: Invalid JSON should return HTTP 400
def test_import_playwright_invalid_json(client):
    payload = make_payload("{invalid json}")

    response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert response.status_code == 400


# TEST 2: Missing suites should return HTTP 400
def test_import_playwright_missing_suites(client):
    payload = make_payload({
        "unexpected": []
    })

    response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert response.status_code == 400


# TEST 3: Empty report should return HTTP 400
def test_import_playwright_empty_report(client):
    payload = make_payload({
        "suites": []
    })

    response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert response.status_code == 400
    assert "no test results" in response.json()["detail"].lower()


# TEST 4: Valid report should import successfully
def test_import_playwright_valid_report(client, monkeypatch):

    captured = {}

    def mock_ingest_test_run(run):
        captured["run"] = run

        return {
            "message": "Playwright report imported successfully",
            "run_id": run.run_id,
            "project": run.project,
            "test_count": len(run.tests)
        }

    monkeypatch.setattr(
        test_runs_api,
        "ingest_test_run",
        mock_ingest_test_run
    )

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Valid Login",
                        "file": "tests/login.spec.js",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 100
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    payload = make_payload(
        report,
        run_id="PW-API-VALID-001"
    )

    response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert response.status_code == 200

    data = response.json()

    assert data["message"] == "Playwright report imported successfully"
    assert data["run_id"] == "PW-API-VALID-001"
    assert data["test_count"] == 1

    assert "run" in captured
    assert captured["run"].run_id == "PW-API-VALID-001"
    assert len(captured["run"].tests) == 1

def test_duplicate_playwright_import_returns_409(
    client,
    isolated_test_database
):

    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Valid Login",
                        "file": "tests/login.spec.js",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "passed",
                                        "duration": 100
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    payload = make_payload(
        report,
        run_id="PW-DUPLICATE-001"
    )

    # First upload should succeed.
    first_response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert first_response.status_code == 200
    first_data = first_response.json()

    assert first_data["run_id"] == "PW-DUPLICATE-001"
    assert first_data["framework"] == "playwright"
    assert first_data["total_tests"] == 1
    assert first_data["total_duration_ms"] == 100

    assert first_data["results"] == {
        "passed": 1,
        "failed": 0,
        "skipped": 0,
        "timed_out": 0,
        "error": 0,
        "flaky": 0,
        "unknown": 0,
    }
    
    first_data = first_response.json()

    assert first_data["run_id"] == "PW-DUPLICATE-001"
    assert first_data["framework"] == "playwright"
    assert first_data["total_tests"] == 1
    assert first_data["results"]["passed"] == 1
    assert first_data["total_duration_ms"] == 100

    # Second upload with the same project and run_id.
    second_response = client.post(
        "/api/test-runs/import/playwright",
        json=payload
    )

    assert second_response.status_code == 409

    assert second_response.json()["detail"] == (
        "This run_id already exists for this project."
    )

    # Verify that the original data remains intact.
    with sqlite3.connect(isolated_test_database) as conn:

        run_count = conn.execute(
            "SELECT COUNT(*) FROM test_runs"
        ).fetchone()[0]

        result_count = conn.execute(
            "SELECT COUNT(*) FROM test_results"
        ).fetchone()[0]

    assert run_count == 1
    assert result_count == 1
def test_import_playwright_persists_run_and_results(
    client,
    isolated_test_database,
):
    report = {
        "suites": [
            {
                "title": "Login Tests",
                "specs": [
                    {
                        "title": "Invalid Login",
                        "id": "TC-PERSIST-001",
                        "file": "tests/login.spec.js",
                        "tests": [
                            {
                                "projectName": "chromium",
                                "results": [
                                    {
                                        "status": "failed",
                                        "duration": 350,
                                        "retry": 1,
                                        "error": {
                                            "message": "Login assertion failed"
                                        },
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }

    payload = make_payload(
        report,
        run_id="PW-PERSIST-001",
    )

    response = client.post(
        "/api/test-runs/import/playwright",
        json=payload,
    )

    assert response.status_code == 200

    with sqlite3.connect(isolated_test_database) as conn:
        run = conn.execute("""
            SELECT project, run_id, framework, environment,
                   total_tests, total_duration_ms
            FROM test_runs
            WHERE run_id = ?
        """, ("PW-PERSIST-001",)).fetchone()

        result = conn.execute("""
            SELECT test_id, name, status, duration_ms,
                   retry_count, error_message
            FROM test_results
            WHERE run_db_id = (
                SELECT id FROM test_runs
                WHERE run_id = ?
            )
        """, ("PW-PERSIST-001",)).fetchone()

    assert run == (
        "API Test Project",
        "PW-PERSIST-001",
        "playwright",
        "QA",
        1,
        350,
    )

    assert result == (
        "TC-PERSIST-001::chromium",
        "Login Tests > Invalid Login",
        "failed",
        350,
        1,
        "Login assertion failed",
    )


