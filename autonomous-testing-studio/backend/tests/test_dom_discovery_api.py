
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.main import app

import backend.database as database
import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata

import backend.auth.rate_limit as rate_limit
import backend.auth.password as password_module
import backend.routers.dom_discovery as dom_discovery_router

from backend.auth.config import AUTH_SETTINGS
from backend.startup import initialize_application_database


TEST_PASSWORD = "StrongTestPassword!123"
TEST_EMAIL = "dom-discovery@example.com"


@pytest.fixture
def api_setup(monkeypatch, tmp_path):
    db_path = tmp_path / "dom_discovery_api.db"

    # Redirect the application database.
    monkeypatch.setattr(database, "DB_PATH", db_path)

    # Redirect migrations that use direct database paths.
    migration_modules = (
        requirement_reviews,
        test_case_reviews,
        review_history,
        traceability,
        javascript_scripts,
        javascript_metadata,
    )

    for module in migration_modules:
        monkeypatch.setattr(module, "DB_PATH", db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "dom_discovery_backup.db",
    )

    # Use a test-only login rate-limit secret.
    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    # Run actual application migrations on the temporary DB.
    initialize_application_database()

    # Create a real user.
    password_hash = password_module.hash_password(TEST_PASSWORD)

    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                email,
                password_hash,
                display_name,
                is_active,
                is_platform_admin
            )
            VALUES (?, ?, ?, 1, 0)
            """,
            (
                TEST_EMAIL,
                password_hash,
                "DOM Discovery Tester",
            ),
        )
        user_id = cursor.lastrowid

        # Create the project.
        cursor = conn.execute(
            """
            INSERT INTO projects (
                name,
                application_url,
                environment
            )
            VALUES (?, ?, ?)
            """,
            (
                "DOM Discovery Test",
                "https://qa.example.net",
                "staging",
            ),
        )
        project_id = cursor.lastrowid

        # Grant active project membership.
        conn.execute(
            """
            INSERT INTO project_memberships (
                project_id,
                user_id,
                role,
                status
            )
            VALUES (?, ?, 'tester', 'active')
            """,
            (project_id, user_id),
        )

        # Create active target authorization.
        conn.execute(
            """
            INSERT INTO project_test_authorizations (
                project_id,
                application_url,
                environment,
                authorized_by,
                authorization_scope,
                status,
                authorized_at,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, 'active', CURRENT_TIMESTAMP, NULL)
            """,
            (
                project_id,
                "https://qa.example.net",
                "staging",
                "QA Admin",
                "Authorized DOM inspection",
            ),
        )

    def test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    # Use the real application and actual login/session flow.
    with TestClient(app) as client:
        login_response = client.post(
            "/api/auth/login",
            json={
                "email": TEST_EMAIL,
                "password": TEST_PASSWORD,
            },
        )

        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]

        csrf_headers = {
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        }

        yield {
            "client": client,
            "db_path": db_path,
            "user_id": user_id,
            "project_id": project_id,
            "test_connection": test_connection,
            "csrf_headers": csrf_headers,
        }


def test_unauthenticated_request_returns_401(api_setup):
    client = api_setup["client"]
    client.cookies.clear()

    response = client.post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 401


def test_missing_csrf_token_returns_403(api_setup):
    client = api_setup["client"]

    response = client.post(
        "/api/projects/1/dom-discovery",
        json={},
    )

    assert response.status_code == 403


def test_invalid_csrf_token_returns_403(api_setup):
    client = api_setup["client"]

    response = client.post(
        "/api/projects/1/dom-discovery",
        json={},
        headers={
            AUTH_SETTINGS.csrf_header_name: "invalid-csrf-token",
        },
    )

    assert response.status_code == 403


def test_missing_project_membership_returns_403(api_setup):
    client = api_setup["client"]
    conn = api_setup["test_connection"]()

    conn.execute(
        """
        DELETE FROM project_memberships
        WHERE project_id = ? AND user_id = ?
        """,
        (api_setup["project_id"], api_setup["user_id"]),
    )
    conn.commit()
    conn.close()

    response = client.post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 403


def test_inactive_project_membership_returns_403(api_setup):
    client = api_setup["client"]
    conn = api_setup["test_connection"]()

    conn.execute(
        """
        UPDATE project_memberships
        SET status = 'inactive'
        WHERE project_id = ? AND user_id = ?
        """,
        (api_setup["project_id"], api_setup["user_id"]),
    )
    conn.commit()
    conn.close()

    response = client.post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 403


def test_authorized_project_runs_dom_discovery(
    api_setup,
    monkeypatch,
):
    calls = []

    def fake_supervisor(application_url, timeout_ms):
        calls.append((application_url, timeout_ms))

        return {
            "status": "success",
            "application_url": application_url,
            "page_title": "QA Login",
            "total_discovered": 3,
            "verified_count": 2,
            "unresolved_count": 1,
            "elements": [],
            "duration_ms": 500,
            "message": "Discovery completed.",
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    client = api_setup["client"]
    project_id = api_setup["project_id"]

    response = client.post(
        f"/api/projects/{project_id}/dom-discovery",
        json={"timeout_ms": 10000},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "success"
    assert len(calls) == 1
    assert calls[0] == ("https://qa.example.net", 10000)

    conn = api_setup["test_connection"]()

    assert conn.execute(
        "SELECT COUNT(*) FROM test_executions"
    ).fetchone()[0] == 0

    assert conn.execute(
        "SELECT COUNT(*) FROM execution_results"
    ).fetchone()[0] == 0

    conn.close()


def test_missing_project_returns_404(
    api_setup,
    monkeypatch,
):
    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run for a missing project.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = api_setup["client"].post(
        "/api/projects/999/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 404


def test_missing_authorization_returns_403(
    api_setup,
    monkeypatch,
):
    conn = api_setup["test_connection"]()

    conn.execute(
        "DELETE FROM project_test_authorizations"
    )
    conn.commit()
    conn.close()

    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run without authorization.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = api_setup["client"].post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 403


def test_expired_authorization_returns_403(
    api_setup,
    monkeypatch,
):
    conn = api_setup["test_connection"]()

    conn.execute(
        """
        UPDATE project_test_authorizations
        SET expires_at = ?
        """,
        ("2000-01-01T00:00:00+00:00",),
    )
    conn.commit()
    conn.close()

    def unexpected_supervisor(*args, **kwargs):
        pytest.fail("Supervisor must not run with expired authorization.")

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        unexpected_supervisor,
    )

    response = api_setup["client"].post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 403


def test_discovery_timeout_returns_504(
    api_setup,
    monkeypatch,
):
    def fake_supervisor(application_url, timeout_ms):
        return {
            "status": "timed_out",
            "error_message": "Discovery timed out.",
            "duration_ms": timeout_ms,
            "elements": [],
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    response = api_setup["client"].post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 504


def test_supervisor_error_returns_500(
    api_setup,
    monkeypatch,
):
    def fake_supervisor(application_url, timeout_ms):
        return {
            "status": "error",
            "error_message": "Internal discovery failure.",
            "duration_ms": 100,
            "elements": [],
        }

    monkeypatch.setattr(
        dom_discovery_router,
        "execute_dom_discovery_supervised",
        fake_supervisor,
    )

    response = api_setup["client"].post(
        f"/api/projects/{api_setup['project_id']}/dom-discovery",
        json={},
        headers=api_setup["csrf_headers"],
    )

    assert response.status_code == 500
