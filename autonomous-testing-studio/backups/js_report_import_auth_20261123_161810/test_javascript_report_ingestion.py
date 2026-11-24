import hashlib
import json
import sqlite3

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from backend.main import app
import backend.services.javascript_report_ingestion as ingestion


@pytest.fixture
def ingestion_context(tmp_path, monkeypatch):
    db_path = tmp_path / "javascript_report_ingestion.db"
    artifacts_dir = tmp_path / "artifacts"

    script_content = """
    import { test, expect } from '@playwright/test';

    test('Verify login page', async ({ page }) => {
        await page.goto('/login');
        await expect(page.locator('h1')).toBeVisible();
    });
    """

    script_hash = hashlib.sha256(
        script_content.encode("utf-8")
    ).hexdigest()

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")

    conn.executescript("""
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            application_url TEXT,
            environment TEXT
        );

        CREATE TABLE extracted_requirements (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_key TEXT,
            review_status TEXT
        );

        CREATE TABLE test_cases (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            requirement_id INTEGER,
            title TEXT,
            review_status TEXT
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

        CREATE TABLE project_authorization_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            authorization_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            comment TEXT,
            event_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE javascript_test_scripts (
            id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            test_case_id INTEGER NOT NULL,
            version INTEGER NOT NULL,
            script_content TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            review_status TEXT NOT NULL,
            UNIQUE(test_case_id, version)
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
            duration_ms INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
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

        INSERT INTO projects (
            id, name, application_url, environment
        )
        VALUES (
            1,
            'Ingestion Integration Test',
            'https://qa.example.net',
            'staging'
        );

        INSERT INTO extracted_requirements (
            id, project_id, requirement_key, review_status
        )
        VALUES (
            1, 1, 'REQ-001', 'approved'
        );

        INSERT INTO test_cases (
            id, project_id, requirement_id, title, review_status
        )
        VALUES (
            10, 1, 1, 'Verify login page', 'approved'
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

    conn.execute(
        """
        INSERT INTO javascript_test_scripts (
            id,
            project_id,
            test_case_id,
            version,
            script_content,
            content_sha256,
            review_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            20,
            1,
            10,
            1,
            script_content,
            script_hash,
            "approved",
        ),
    )

    conn.commit()
    conn.close()

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(
        ingestion,
        "get_connection",
        test_connection,
    )

    monkeypatch.setattr(
        ingestion,
        "ARTIFACTS_DIR",
        artifacts_dir,
    )

    report = {
        "config": {
            "version": "1.50.0"
        },
        "suites": [
            {
                "title": "Login Tests",
                "file": "tests/login.spec.js",
                "specs": [
                    {
                        "title": "Verify login page",
                        "file": "tests/login.spec.js",
                        "line": 5,
                        "column": 1,
                        "tests": [
                            {
                                "status": "flaky",
                                "results": [
                                    {
                                        "status": "failed",
                                        "retry": 0,
                                        "duration": 150,
                                        "errors": [
                                            {
                                                "message": "Initial attempt failed"
                                            }
                                        ]
                                    },
                                    {
                                        "status": "passed",
                                        "retry": 1,
                                        "duration": 321,
                                        "errors": []
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ]
    }

    source_report = tmp_path / "external_playwright_report.json"

    source_report.write_text(
        json.dumps(report),
        encoding="utf-8",
    )

    return {
        "db_path": db_path,
        "artifacts_dir": artifacts_dir,
        "source_report": source_report,
        "connection": test_connection,
    }


def import_report(context):
    return ingestion.import_javascript_report(
        project_id=1,
        test_case_id=10,
        script_id=20,
        script_version=1,
        report_source_path=context["source_report"],
    )


def get_record_counts(context):
    conn = context["connection"]()

    try:
        return {
            "executions": conn.execute(
                "SELECT COUNT(*) FROM test_executions"
            ).fetchone()[0],
            "results": conn.execute(
                "SELECT COUNT(*) FROM execution_results"
            ).fetchone()[0],
            "metadata": conn.execute(
                "SELECT COUNT(*) FROM javascript_execution_metadata"
            ).fetchone()[0],
        }
    finally:
        conn.close()


def test_import_playwright_report_persists_retry_metadata(
    ingestion_context,
):
    context = ingestion_context

    result = import_report(context)

    assert result["project_id"] == 1
    assert result["execution_id"] == 1
    assert result["test_case_id"] == 10
    assert result["script_id"] == 20
    assert result["script_version"] == 1
    assert result["authorization_id"] == 100
    assert result["status"] == "passed"
    assert result["retry_count"] == 1
    assert result["flaky"] is True
    assert result["report_source"] == "imported"

    assert "No JavaScript execution was performed" in result["message"]

    conn = context["connection"]()

    try:
        execution = conn.execute(
            "SELECT * FROM test_executions WHERE id = 1"
        ).fetchone()

        execution_result = conn.execute(
            """
            SELECT *
            FROM execution_results
            WHERE execution_id = 1
            """
        ).fetchone()

        metadata = conn.execute(
            """
            SELECT *
            FROM javascript_execution_metadata
            WHERE execution_id = 1
            """
        ).fetchone()

        assert execution is not None
        assert execution["status"] == "passed"

        assert execution_result is not None
        assert execution_result["test_case_id"] == 10
        assert execution_result["status"] == "passed"
        assert execution_result["duration_ms"] == 321

        assert metadata is not None
        assert metadata["script_id"] == 20
        assert metadata["script_version"] == 1
        assert metadata["engine"] == "playwright-javascript"
        assert metadata["retry_count"] == 1
        assert metadata["attempt_count"] == 2
        assert metadata["flaky"] == 1

        stored_report = Path(metadata["report_path"])

        assert stored_report.is_file()
        assert stored_report.parent == context["artifacts_dir"]

        actual_hash = ingestion.calculate_file_hash(stored_report)

        assert actual_hash == metadata["report_sha256"]
        assert actual_hash == result["report_sha256"]

    finally:
        conn.close()


def test_import_rolls_back_when_metadata_insert_fails(
    ingestion_context,
):
    context = ingestion_context

    conn = context["connection"]()

    try:
        conn.execute("""
            CREATE TRIGGER force_metadata_insert_failure
            BEFORE INSERT ON javascript_execution_metadata
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'Forced metadata insertion failure'
                );
            END;
        """)
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(
        sqlite3.IntegrityError,
        match="Forced metadata insertion failure",
    ):
        import_report(context)

    assert get_record_counts(context) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

    assert list(context["artifacts_dir"].glob("*.json")) == []


def test_import_rejects_unauthorized_project(
    ingestion_context,
):
    context = ingestion_context

    conn = context["connection"]()

    try:
        conn.execute("""
            UPDATE project_test_authorizations
            SET status = 'revoked'
            WHERE id = 100
        """)
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError):
        import_report(context)

    assert get_record_counts(context) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

    assert list(context["artifacts_dir"].glob("*.json")) == []


def test_import_rejects_invalid_script_hash(
    ingestion_context,
):
    context = ingestion_context

    conn = context["connection"]()

    try:
        conn.execute("""
            UPDATE javascript_test_scripts
            SET content_sha256 = ?
            WHERE id = 20
        """, ("invalid-script-hash",))
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError):
        import_report(context)

    assert get_record_counts(context) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

    assert list(context["artifacts_dir"].glob("*.json")) == []
def test_playwright_report_import_api_end_to_end(
    ingestion_context,
):
    context = ingestion_context

    report_payload = json.loads(
        context["source_report"].read_text(encoding="utf-8")
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/1/test-cases/10/javascript-scripts/20/import-report",
            data={"script_version": "1"},
            files={
                "report_file": (
                    "playwright-report.json",
                    json.dumps(report_payload).encode("utf-8"),
                    "application/json",
                )
            },
        )

    assert response.status_code == 200

    response_data = response.json()

    assert response_data["project_id"] == 1
    assert response_data["test_case_id"] == 10
    assert response_data["script_id"] == 20
    assert response_data["script_version"] == 1
    assert response_data["authorization_id"] == 100
    assert response_data["status"] == "passed"
    assert response_data["retry_count"] == 1
    assert response_data["flaky"] is True
    assert response_data["report_source"] == "imported"

    counts = get_record_counts(context)

    assert counts["executions"] == 1
    assert counts["results"] == 1
    assert counts["metadata"] == 1