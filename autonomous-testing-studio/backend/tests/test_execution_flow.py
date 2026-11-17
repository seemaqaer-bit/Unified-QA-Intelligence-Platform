import json
import sqlite3

from fastapi.testclient import TestClient

from backend.main import app
import backend.routers.test_execution as test_execution_router
import backend.routers.execution_history as execution_history_router



def test_approved_test_case_executes_and_persists_result(
    monkeypatch,
    tmp_path
):
    db_path = tmp_path / "execution_flow.db"

    conn = sqlite3.connect(db_path)

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            application_url TEXT,
            environment TEXT
        );

        CREATE TABLE javascript_execution_metadata (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id INTEGER NOT NULL UNIQUE,
            script_id INTEGER NOT NULL,
            script_version INTEGER NOT NULL,
            report_path TEXT,
            report_sha256 TEXT,
            engine TEXT NOT NULL DEFAULT 'playwright-javascript',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            retry_count INTEGER NOT NULL DEFAULT 0,
            attempt_count INTEGER NOT NULL DEFAULT 1,
            flaky INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE extracted_requirements (
            id INTEGER PRIMARY KEY,
            requirement_key TEXT,
            review_status TEXT
        );

        CREATE TABLE acceptance_criteria (
                id INTEGER PRIMARY KEY,
                requirement_id INTEGER NOT NULL,
                criterion_key TEXT,
                description TEXT
            );

        CREATE TABLE test_cases (
                id INTEGER PRIMARY KEY,
                project_id INTEGER NOT NULL,
                requirement_id INTEGER,
                title TEXT,
                test_data TEXT,
                expected_result TEXT,
                review_status TEXT,
                execution_steps TEXT,
                test_type TEXT,
                priority TEXT,
                acceptance_criterion_id INTEGER
            );

        CREATE TABLE project_test_authorizations (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            application_url TEXT NOT NULL,
            environment TEXT NOT NULL,
            authorized_by TEXT NOT NULL,
            authorization_scope TEXT NOT NULL,
            status TEXT NOT NULL,
            expires_at TEXT
        );

        CREATE TABLE test_executions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            execution_name TEXT,
            application_url TEXT,
            status TEXT DEFAULT 'pending',
            started_at TEXT,
            completed_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE execution_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id INTEGER NOT NULL,
            test_case_id INTEGER,
            status TEXT DEFAULT 'pending',
            error_message TEXT,
            screenshot_path TEXT,
            trace_path TEXT,
            duration_ms INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        INSERT INTO projects (
            id, name, application_url, environment
        )
        VALUES (
            1,
            'Execution Integration Test',
            'https://qa.example.net',
            'staging'
        );

        INSERT INTO extracted_requirements (
            id, requirement_key, review_status
        )
        VALUES (1, 'REQ-001', 'approved');

        INSERT INTO test_cases (
                id,
                project_id,
                requirement_id,
                title,
                test_data,
                expected_result,
                review_status,
                execution_steps
            )
            VALUES (
                10,
                1,
                1,
                'Verify login page',
                'qa-user-001',
                'Login page heading should be visible.',
                'approved',
                '[{"action":"navigate","value":"/login"},{"action":"expect_visible","selector":"h1"}]'
            );

        INSERT INTO project_test_authorizations (
            id,
            project_id,
            application_url,
            environment,
            authorized_by,
            authorization_scope,
            status,
            expires_at
        )
        VALUES (
            100,
            1,
            'https://qa.example.net',
            'staging',
            'QA Admin',
            'Authorized staging test execution',
            'active',
            NULL
        );
    """)

    conn.commit()
    conn.close()

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        test_execution_router,
        "get_connection",
        test_connection
    )

    monkeypatch.setattr(
    execution_history_router,
    "get_connection",
    test_connection
    )

    supervisor_calls = []

    def fake_supervisor(application_url, execution_steps):
        supervisor_calls.append({
            "application_url": application_url,
            "execution_steps": execution_steps
        })

        return {
            "status": "passed",
            "error_message": None,
            "duration_ms": 321,
            "screenshot_path": "artifacts/test-10.png",
            "trace_path": "artifacts/test-10.zip",
            "evidence_suppressed_for_secrets": False
        }

    monkeypatch.setattr(
        test_execution_router,
        "execute_playwright_supervised",
        fake_supervisor
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/1/test-cases/10/execute",
            json={
                "execution_name": "RTM E2E execution test"
            }
        )
        history_response = client.get(
            "/api/projects/1/executions/"
        )

        details_response = client.get(
            "/api/projects/1/executions/1"
        )
        assert history_response.status_code == 200, history_response.text
        history_data = history_response.json()

        assert history_data["total_executions"] == 1
        assert len(history_data["executions"]) == 1

        history_item = history_data["executions"][0]

        assert history_item["execution_id"] == 1
        assert history_item["status"] == "passed"
        assert history_item["total_test_cases"] == 1
        assert history_item["passed_count"] == 1
        assert history_item["retry_count"] == 0
        assert history_item["attempt_count"] == 1
        assert history_item["flaky"] is False

        assert details_response.status_code == 200, details_response.text
        details_data = details_response.json()

        assert details_data["execution"]["execution_id"] == 1
        assert details_data["execution"]["status"] == "passed"
        assert details_data["execution"]["retry_count"] == 0
        assert details_data["execution"]["attempt_count"] == 1
        assert details_data["execution"]["flaky"] is False
        assert details_data["result_count"] == 1

        detail = details_data["results"][0]

        assert detail["test_case_id"] == 10
        assert detail["test_case_title"] == "Verify login page"
        assert detail["requirement_key"] == "REQ-001"
        assert detail["status"] == "passed"
        assert detail["duration_ms"] == 321
        assert detail["screenshot_available"] == 1
        assert detail["trace_available"] == 1

    assert response.status_code == 200, response.text

    data = response.json()

    assert data["project_id"] == 1
    assert data["execution_id"] == 1
    assert data["test_case_id"] == 10
    assert data["authorization_id"] == 100
    assert data["status"] == "passed"
    assert data["duration_ms"] == 321
    assert data["error_message"] is None
    assert data["screenshot_path"] == "artifacts/test-10.png"
    assert data["trace_path"] == "artifacts/test-10.zip"
    assert data["completed_at"] is not None

    assert len(supervisor_calls) == 1
    assert supervisor_calls[0]["application_url"] == (
        "https://qa.example.net"
    )
    assert supervisor_calls[0]["execution_steps"] == [
        {"action": "navigate", "value": "/login"},
        {"action": "expect_visible", "selector": "h1"}
    ]

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    execution = conn.execute("""
        SELECT *
        FROM test_executions
        WHERE id = 1
    """).fetchone()

    result = conn.execute("""
        SELECT *
        FROM execution_results
        WHERE execution_id = 1
    """).fetchone()

    assert execution is not None
    assert execution["status"] == "passed"
    assert execution["started_at"] is not None
    assert execution["completed_at"] is not None

    assert result is not None
    assert result["test_case_id"] == 10
    assert result["status"] == "passed"
    assert result["duration_ms"] == 321
    assert result["screenshot_path"] == "artifacts/test-10.png"
    assert result["trace_path"] == "artifacts/test-10.zip"

    conn.close()
