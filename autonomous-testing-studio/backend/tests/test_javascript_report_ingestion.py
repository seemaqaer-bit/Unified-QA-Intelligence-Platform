import hashlib
import json
import sqlite3

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from backend.main import app

import backend.database as database
import backend.auth.rate_limit as rate_limit
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password
import backend.services.javascript_report_ingestion as ingestion

from backend.reports.playwright_json_parser import (
    parse_playwright_report,
    InvalidPlaywrightReportError,
    validate_report_structure,
)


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



@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration", float("nan")),
        ("duration", float("inf")),
        ("duration", -1),
        ("duration", 9_223_372_036_854_775_808),
        ("retry", -1),
        ("retry", 2_147_483_648),
    ],
    ids=[
        "nan-duration",
        "infinite-duration",
        "negative-duration",
        "oversized-duration",
        "negative-retry",
        "oversized-retry",
    ],
)
def test_playwright_parser_rejects_invalid_numeric_values(
    ingestion_context,
    field,
    value,
):
    import json

    report = json.loads(
        ingestion_context["source_report"].read_text(encoding="utf-8")
    )

    attempt = (
        report["suites"][0]
        ["specs"][0]
        ["tests"][0]
        ["results"][-1]
    )

    attempt[field] = value

    invalid_report_path = (
        ingestion_context["source_report"].parent
        / f"invalid-{field}-report.json"
    )

    invalid_report_path.write_text(
        json.dumps(report, allow_nan=True),
        encoding="utf-8",
    )

    with pytest.raises(InvalidPlaywrightReportError):
        parse_playwright_report(invalid_report_path)


def test_parser_normalizes_integral_float_duration():
    report = {
        "suites": [{
            "specs": [{
                "title": "Integral duration test",
                "tests": [{
                    "results": [{
                        "status": "passed",
                        "duration": 321.0,
                        "retry": 0,
                        "errors": [],
                        "attachments": [],
                    }]
                }],
            }]
        }]
    }

    validate_report_structure(report)

    assert (
        report["suites"][0]["specs"][0]
        ["tests"][0]["results"][0]["duration"]
        == 321
    )

    assert isinstance(
        report["suites"][0]["specs"][0]
        ["tests"][0]["results"][0]["duration"],
        int,
    )


def test_parser_rejects_fractional_duration():
    report = {
        "suites": [{
            "specs": [{
                "title": "Fractional duration test",
                "tests": [{
                    "results": [{
                        "status": "passed",
                        "duration": 321.5,
                        "retry": 0,
                        "errors": [],
                        "attachments": [],
                    }]
                }],
            }]
        }]
    }

    with pytest.raises(InvalidPlaywrightReportError):
        validate_report_structure(report)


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

@pytest.fixture
def report_import_api_context(
    ingestion_context,
    monkeypatch,
    tmp_path,
):
    test_db_path = tmp_path / "report_import_api_auth.db"

    monkeypatch.setattr(database, "DB_PATH", test_db_path)

    import backend.migrate_requirement_reviews as requirement_reviews
    import backend.migrate_test_case_reviews as test_case_reviews
    import backend.migrate_test_case_review_history as review_history
    import backend.migrate_test_case_traceability as traceability
    import backend.migrate_javascript_scripts as javascript_scripts
    import backend.migrate_javascript_execution_metadata as javascript_metadata

    for module in (
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    ):
        monkeypatch.setattr(module, "DB_PATH", test_db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "report_import_metadata_backup.db",
    )

    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    password = "StrongTestPassword!123"

    with TestClient(app) as client:
        with sqlite3.connect(test_db_path) as conn:
            users = (
                ("report-admin@example.com", "Report Import Admin", 1),
                ("report-owner@example.com", "Report Import Owner", 0),
                ("report-viewer@example.com", "Report Import Viewer", 0),
            )

            for email, display_name, is_admin in users:
                conn.execute(
                    """
                    INSERT INTO users (
                        email, password_hash, display_name,
                        is_active, is_platform_admin
                    )
                    VALUES (?, ?, ?, 1, ?)
                    """,
                    (
                        email,
                        hash_password(password),
                        display_name,
                        is_admin,
                    ),
                )
            conn.commit()

        def login_as(email):
            client.cookies.clear()
            client.headers.pop(
                AUTH_SETTINGS.csrf_header_name,
                None,
            )

            response = client.post(
                "/api/auth/login",
                json={"email": email, "password": password},
            )
            assert response.status_code == 200, response.text

            client.headers.update({
                AUTH_SETTINGS.csrf_header_name:
                    response.json()["csrf_token"],
            })

        login_as("report-admin@example.com")

        project_response = client.post(
            "/api/projects/",
            json={
                "name": "JavaScript Report Import API Test",
                "application_url": "https://qa.example.net",
                "environment": "staging",
            },
        )
        assert project_response.status_code == 200, project_response.text

        project_id = project_response.json()["id"]
        assert project_id == 1

        with sqlite3.connect(test_db_path) as conn:
            owner_id = conn.execute(
                "SELECT id FROM users WHERE email = ?",
                ("report-owner@example.com",),
            ).fetchone()[0]

            viewer_id = conn.execute(
                "SELECT id FROM users WHERE email = ?",
                ("report-viewer@example.com",),
            ).fetchone()[0]

            conn.executemany(
                """
                INSERT INTO project_memberships (
                    project_id, user_id, role, status
                )
                VALUES (?, ?, ?, 'active')
                """,
                (
                    (project_id, owner_id, "project_owner"),
                    (project_id, viewer_id, "viewer"),
                ),
            )
            conn.commit()

        login_as("report-owner@example.com")

        yield {
            "client": client,
            "ingestion": ingestion_context,
            "project_id": project_id,
            "login_as": login_as,
            "auth_db_path": test_db_path,
        }


def submit_report_import(client, project_id, ingestion):
    report_payload = json.loads(
        ingestion["source_report"].read_text(encoding="utf-8")
    )

    return client.post(
        f"/api/projects/{project_id}/test-cases/10/"
        "javascript-scripts/20/import-report",
        data={"script_version": "1"},
        files={
            "report_file": (
                "playwright-report.json",
                json.dumps(report_payload).encode("utf-8"),
                "application/json",
            )
        },
    )



def submit_raw_report_import(
    client,
    project_id,
    content,
    content_type="application/json",
    filename="playwright-report.json",
):
    return client.post(
        f"/api/projects/{project_id}/test-cases/10/"
        "javascript-scripts/20/import-report",
        data={"script_version": "1"},
        files={
            "report_file": (
                filename,
                content,
                content_type,
            )
        },
    )


def assert_report_import_rejected(api_context, response, expected_status):
    ingestion_context = api_context["ingestion"]

    assert response.status_code == expected_status, response.text

    assert get_record_counts(ingestion_context) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

    assert list(
        ingestion_context["artifacts_dir"].glob("*.json")
    ) == []


def test_report_import_rejects_unsupported_content_type(
    report_import_api_context,
):
    api_context = report_import_api_context

    response = submit_raw_report_import(
        api_context["client"],
        api_context["project_id"],
        b'{"suites": []}',
        content_type="text/plain",
    )

    assert_report_import_rejected(api_context, response, 415)


def test_report_import_rejects_malformed_json(
    report_import_api_context,
):
    api_context = report_import_api_context

    response = submit_raw_report_import(
        api_context["client"],
        api_context["project_id"],
        b'{"suites": [',
    )

    assert_report_import_rejected(api_context, response, 400)


def test_report_import_rejects_invalid_nested_structure(
    report_import_api_context,
):
    api_context = report_import_api_context

    invalid_report = {
        "suites": [
            {
                "title": "Invalid suite",
                "specs": "not-a-list",
            }
        ]
    }

    response = submit_raw_report_import(
        api_context["client"],
        api_context["project_id"],
        json.dumps(invalid_report).encode("utf-8"),
    )

    assert_report_import_rejected(api_context, response, 400)


def test_report_import_rejects_oversized_upload(
    report_import_api_context,
):
    api_context = report_import_api_context

    oversized_content = b" " * (
        10 * 1024 * 1024 + 1
    )

    response = submit_raw_report_import(
        api_context["client"],
        api_context["project_id"],
        oversized_content,
    )

    assert_report_import_rejected(api_context, response, 413)


def test_playwright_report_import_api_end_to_end(
    report_import_api_context,
):
    api_context = report_import_api_context
    ingestion = api_context["ingestion"]

    response = submit_report_import(
        api_context["client"],
        api_context["project_id"],
        ingestion,
    )

    assert response.status_code == 200, response.text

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

    counts = get_record_counts(ingestion)

    assert counts["executions"] == 1
    assert counts["results"] == 1
    assert counts["metadata"] == 1


def test_viewer_cannot_import_javascript_report(
    report_import_api_context,
):
    api_context = report_import_api_context
    ingestion = api_context["ingestion"]

    api_context["login_as"]("report-viewer@example.com")

    response = submit_report_import(
        api_context["client"],
        api_context["project_id"],
        ingestion,
    )

    assert response.status_code == 403
    assert get_record_counts(ingestion) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

def test_inactive_project_owner_cannot_import_report(
    report_import_api_context,
):
    api_context = report_import_api_context
    ingestion = api_context["ingestion"]

    # The fixture has already authenticated this Project Owner.
    # Deactivate membership in the isolated application test DB.
    with sqlite3.connect(api_context["auth_db_path"]) as conn:
        cursor = conn.execute(
            """
            UPDATE project_memberships
            SET status = 'inactive'
            WHERE project_id = ?
              AND user_id = (
                  SELECT id
                  FROM users
                  WHERE email = ?
              )
            """,
            (
                api_context["project_id"],
                "report-owner@example.com",
            ),
        )
        conn.commit()

        assert cursor.rowcount == 1

    # Reuse the existing session: membership is checked on the request.
    response = submit_report_import(
        api_context["client"],
        api_context["project_id"],
        ingestion,
    )

    assert response.status_code == 403
    assert get_record_counts(ingestion) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }


def test_import_rolls_back_and_removes_artifact_when_commit_fails(
    ingestion_context,
    monkeypatch,
):
    context = ingestion_context
    real_connection_factory = context["connection"]

    state = {
        "rollback_called": False,
        "close_called": False,
    }

    class CommitFailingConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, *args, **kwargs):
            return self.connection.execute(*args, **kwargs)

        def commit(self):
            raise sqlite3.OperationalError(
                "Simulated database commit failure"
            )

        def rollback(self):
            state["rollback_called"] = True
            return self.connection.rollback()

        def close(self):
            state["close_called"] = True
            return self.connection.close()

        def __getattr__(self, name):
            return getattr(self.connection, name)

    def failing_connection_factory():
        return CommitFailingConnection(
            real_connection_factory()
        )

    monkeypatch.setattr(
        ingestion,
        "get_connection",
        failing_connection_factory,
    )

    with pytest.raises(
        sqlite3.OperationalError,
        match="Simulated database commit failure",
    ):
        import_report(context)

    assert state["rollback_called"] is True
    assert state["close_called"] is True

    assert get_record_counts(context) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }

    assert list(
        context["artifacts_dir"].glob("*.json")
    ) == []


@pytest.mark.parametrize(
    "role",
    ["qa_engineer", "tester"],
)
def test_roles_without_javascript_execute_permission_cannot_import_report(
    report_import_api_context,
    role,
):
    api_context = report_import_api_context
    ingestion = api_context["ingestion"]

    # Change the existing active Viewer membership to the role under test.
    with sqlite3.connect(api_context["auth_db_path"]) as conn:
        cursor = conn.execute(
            """
            UPDATE project_memberships
            SET role = ?
            WHERE project_id = ?
              AND user_id = (
                  SELECT id
                  FROM users
                  WHERE email = ?
              )
              AND status = 'active'
            """,
            (
                role,
                api_context["project_id"],
                "report-viewer@example.com",
            ),
        )
        conn.commit()

        assert cursor.rowcount == 1

    # Authenticate after the role change.
    api_context["login_as"]("report-viewer@example.com")

    response = submit_report_import(
        api_context["client"],
        api_context["project_id"],
        ingestion,
    )

    assert response.status_code == 403, (
        f"Role {role} should not import JavaScript reports: "
        f"{response.text}"
    )

    assert get_record_counts(ingestion) == {
        "executions": 0,
        "results": 0,
        "metadata": 0,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("line", -1),
        ("column", True),
    ],
    ids=["negative-line", "boolean-column"],
)
def test_parser_rejects_invalid_source_locations(field, value):
    report = {
        "suites": [{
            "specs": [{
                "title": "Source location test",
                field: value,
                "tests": [],
            }]
        }]
    }

    with pytest.raises(InvalidPlaywrightReportError):
        validate_report_structure(report)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("message", 123),
        ("stack", ["invalid-stack"]),
    ],
    ids=["non-string-message", "non-string-stack"],
)
def test_parser_rejects_invalid_error_metadata(field, value):
    report = {
        "suites": [{
            "specs": [{
                "title": "Error metadata test",
                "tests": [{
                    "results": [{
                        "status": "failed",
                        "duration": 10,
                        "retry": 0,
                        "errors": [{field: value}],
                        "attachments": [],
                    }]
                }],
            }]
        }]
    }

    with pytest.raises(InvalidPlaywrightReportError):
        validate_report_structure(report)


def test_parser_rejects_extremely_large_integer_duration():
    report = {
        "suites": [{
            "specs": [{
                "title": "Large duration test",
                "tests": [{
                    "results": [{
                        "status": "passed",
                        "duration": 10 ** 1000,
                        "retry": 0,
                        "errors": [],
                        "attachments": [],
                    }]
                }],
            }]
        }]
    }

    with pytest.raises(InvalidPlaywrightReportError):
        validate_report_structure(report)


def test_parser_accepts_valid_extended_metadata():
    report = {
        "config": {"version": "1.50.0"},
        "suites": [{
            "title": "Valid metadata suite",
            "specs": [{
                "title": "Valid metadata test",
                "line": 12,
                "column": 4,
                "tests": [{
                    "results": [{
                        "status": "passed",
                        "duration": 25,
                        "retry": 0,
                        "errors": [{
                            "message": "Example message",
                            "stack": "Example stack",
                        }],
                        "attachments": [],
                    }]
                }],
            }]
        }]
    }

    validate_report_structure(report)


def test_parser_rejects_suite_depth_over_limit():
    from backend.reports.playwright_json_parser import (
        MAX_SUITE_DEPTH,
    )

    suite = {"title": "Deep suite"}

    for _ in range(MAX_SUITE_DEPTH):
        suite = {
            "title": "Nested suite",
            "suites": [suite],
        }

    report = {"suites": [suite]}

    with pytest.raises(
        InvalidPlaywrightReportError,
        match="maximum suite nesting depth",
    ):
        validate_report_structure(report)


def test_parser_accepts_suite_at_maximum_depth():
    from backend.reports.playwright_json_parser import (
        MAX_SUITE_DEPTH,
    )

    suite = {"title": "Deep suite"}

    for _ in range(MAX_SUITE_DEPTH - 1):
        suite = {
            "title": "Nested suite",
            "suites": [suite],
        }

    report = {"suites": [suite]}

    validate_report_structure(report)



def test_parser_converts_json_recursion_error(
    tmp_path,
    monkeypatch,
):
    from backend.reports import playwright_json_parser

    report_path = tmp_path / "deeply_nested.json"
    report_path.write_text(
        '{"suites":[]}',
        encoding="utf-8",
    )

    def raise_recursion_error(*args, **kwargs):
        raise RecursionError("Simulated JSON recursion error")

    monkeypatch.setattr(
        playwright_json_parser.json,
        "load",
        raise_recursion_error,
    )

    with pytest.raises(
        InvalidPlaywrightReportError,
        match="excessively nested JSON",
    ):
        parse_playwright_report(report_path)


def test_parser_rejects_excessive_suite_count():
    from backend.reports.playwright_json_parser import (
        MAX_SUITE_COUNT,
    )

    report = {
        "suites": [
            {"title": f"Suite {index}"}
            for index in range(MAX_SUITE_COUNT + 1)
        ]
    }

    with pytest.raises(
        InvalidPlaywrightReportError,
        match="maximum suite count",
    ):
        validate_report_structure(report)


def test_parser_rejects_excessive_test_count():
    from backend.reports.playwright_json_parser import (
        MAX_TEST_COUNT,
    )

    report = {
        "suites": [{
            "specs": [{
                "tests": [
                    {"results": []}
                    for _ in range(MAX_TEST_COUNT + 1)
                ]
            }]
        }]
    }

    with pytest.raises(
        InvalidPlaywrightReportError,
        match="maximum test count",
    ):
        validate_report_structure(report)


