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
    db_path = tmp_path / "api_test.db"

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

    monkeypatch.setattr(test_runs_api, "get_connection", test_connection)

    return db_path


API_TESTNG_REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<testng-results ignored="0" total="1" passed="1" failed="0" skipped="0">
    <suite name="APIOnlySuite">
        <test name="API Tests">
            <class name="com.orangehrm.test.ApiTest">
                <test-method
                    signature="verifyGetUserAPI()"
                    name="verifyGetUserAPI"
                    duration-ms="2442"
                    status="PASS"/>
            </class>
        </test>
    </suite>
</testng-results>
"""


def make_payload(report=API_TESTNG_REPORT, run_id="API-IMPORT-001"):
    return {
        "project": "Unified QA Platform",
        "run_id": run_id,
        "environment": "QA",
        "report_format": "xml",
        "report": report
    }


def test_import_api_invalid_xml_returns_400(client):
    response = client.post(
        "/api/test-runs/import/api",
        json=make_payload("<testng-results>")
    )

    assert response.status_code == 400
    assert "Invalid TestNG XML" in response.json()["detail"]


def test_import_api_valid_report(client, monkeypatch):
    captured = {}

    def mock_ingest_test_run(run):
        captured["run"] = run

        return {
            "message": "API report imported successfully",
            "run_id": run.run_id,
            "framework": run.framework,
            "total_tests": len(run.tests)
        }

    monkeypatch.setattr(
        test_runs_api,
        "ingest_test_run",
        mock_ingest_test_run
    )

    response = client.post(
        "/api/test-runs/import/api",
        json=make_payload()
    )

    assert response.status_code == 200

    data = response.json()

    assert data["run_id"] == "API-IMPORT-001"
    assert data["framework"] == "api"
    assert data["total_tests"] == 1

    normalized_run = captured["run"]

    assert normalized_run.framework == "api"
    assert normalized_run.tests[0].name.endswith(
        "com.orangehrm.test.ApiTest.verifyGetUserAPI"
    )
    assert normalized_run.tests[0].status == "passed"
    assert normalized_run.tests[0].duration_ms == 2442


def test_import_api_persists_run_and_results(
    client,
    isolated_test_database
):
    response = client.post(
        "/api/test-runs/import/api",
        json=make_payload(run_id="API-PERSIST-001")
    )

    assert response.status_code == 200

    data = response.json()

    assert data["framework"] == "api"
    assert data["total_tests"] == 1
    assert data["total_duration_ms"] == 2442
    assert data["results"]["passed"] == 1

    with sqlite3.connect(isolated_test_database) as conn:
        run = conn.execute("""
            SELECT project, run_id, framework, environment,
                   total_tests, total_duration_ms
            FROM test_runs
            WHERE run_id = ?
        """, ("API-PERSIST-001",)).fetchone()

        result = conn.execute("""
            SELECT test_id, name, status, duration_ms, retry_count
            FROM test_results
            WHERE run_db_id = (
                SELECT id FROM test_runs WHERE run_id = ?
            )
        """, ("API-PERSIST-001",)).fetchone()

    assert run == (
        "Unified QA Platform",
        "API-PERSIST-001",
        "api",
        "QA",
        1,
        2442
    )

    assert result[2] == "passed"
    assert result[3] == 2442
    assert result[4] == 0


def test_duplicate_api_import_returns_409(
    client,
    isolated_test_database
):
    payload = make_payload(run_id="API-DUPLICATE-001")

    first_response = client.post(
        "/api/test-runs/import/api",
        json=payload
    )

    assert first_response.status_code == 200

    second_response = client.post(
        "/api/test-runs/import/api",
        json=payload
    )

    assert second_response.status_code == 409

    assert second_response.json()["detail"] == (
        "This run_id already exists for this project."
    )

    with sqlite3.connect(isolated_test_database) as conn:
        run_count = conn.execute(
            "SELECT COUNT(*) FROM test_runs"
        ).fetchone()[0]

        result_count = conn.execute(
            "SELECT COUNT(*) FROM test_results"
        ).fetchone()[0]

    assert run_count == 1
    assert result_count == 1
