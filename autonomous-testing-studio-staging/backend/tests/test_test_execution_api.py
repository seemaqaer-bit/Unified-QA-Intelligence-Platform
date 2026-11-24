import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.routers.test_execution as test_execution_router
import backend.auth.rate_limit as rate_limit
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "test_execution_api.db"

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
        tmp_path / "javascript_metadata_backup.db",
    )

    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    with TestClient(main.app) as client:
        password = "StrongTestPassword!123"

        with sqlite3.connect(test_db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (
                    email,
                    password_hash,
                    display_name,
                    is_active,
                    is_platform_admin
                )
                VALUES (?, ?, ?, 1, 1)
                """,
                (
                    "execution-admin@example.com",
                    hash_password(password),
                    "Test Execution Admin",
                ),
            )
            conn.commit()

        login_response = client.post(
            "/api/auth/login",
            json={
                "email": "execution-admin@example.com",
                "password": password,
            },
        )
        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]
        client.headers.update({
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        })

        yield client, test_db_path


def create_project(client, name="Execution API Project"):
    response = client.post(
        "/api/projects/",
        json={
            "name": name,
            "application_url": "https://qa.example.net",
            "environment": "test",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def insert_requirement(
    db_path,
    project_id,
    requirement_id=1,
    review_status="approved",
):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO extracted_requirements (
                id,
                project_id,
                requirement_key,
                title,
                description,
                review_status
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                requirement_id,
                project_id,
                f"REQ-{requirement_id:03d}",
                "Login requirement",
                "The user can access the login page.",
                review_status,
            ),
        )


def insert_test_case(
    db_path,
    project_id,
    test_case_id=1,
    requirement_id=1,
    review_status="approved",
    execution_steps=None,
    test_data="qa-user-001",
    expected_result="Login page heading should be visible.",
):
    if execution_steps is None:
        execution_steps = [
            {"action": "navigate", "value": "/login"},
            {"action": "expect_visible", "selector": "h1"},
        ]

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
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
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                test_case_id,
                project_id,
                requirement_id,
                "Verify login page",
                test_data,
                expected_result,
                review_status,
                json.dumps(execution_steps),
            ),
        )


def insert_authorization(
    db_path,
    project,
    status="active",
    expires_at=None,
):
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO project_test_authorizations (
                project_id,
                application_url,
                environment,
                authorized_by,
                authorization_scope,
                status,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project["id"],
                project["application_url"],
                project["environment"],
                "QA Owner",
                "Authorized testing of the test environment.",
                status,
                expires_at,
            ),
        )
        return cursor.lastrowid


def execute_url(project_id, test_case_id):
    return (
        f"/api/projects/{project_id}/test-cases/"
        f"{test_case_id}/execute"
    )


def install_supervisor_spy(monkeypatch, result=None, error=None):
    calls = []

    def fake_supervisor(application_url, execution_steps):
        calls.append({
            "application_url": application_url,
            "execution_steps": execution_steps,
        })

        if error is not None:
            raise error

        return result or {
            "status": "passed",
            "error_message": None,
            "duration_ms": 123,
            "screenshot_path": None,
            "trace_path": None,
            "evidence_suppressed_for_secrets": False,
        }

    monkeypatch.setattr(
        test_execution_router,
        "execute_playwright_supervised",
        fake_supervisor,
    )

    return calls


def test_execution_returns_404_for_missing_project(
    api_client,
    monkeypatch,
):
    client, _ = api_client
    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(999999, 1),
        json={},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Project not found."
    assert calls == []


def test_execution_returns_404_for_missing_test_case(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)
    insert_requirement(db_path, project["id"])
    insert_authorization(db_path, project)
    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 999999),
        json={},
    )

    assert response.status_code == 404
    assert "Test case not found" in response.json()["detail"]
    assert calls == []


def test_execution_rejects_test_case_from_another_project(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project_one = create_project(client, "Project One")
    project_two = create_project(client, "Project Two")

    insert_requirement(db_path, project_one["id"])
    insert_test_case(
        db_path,
        project_one["id"],
        test_case_id=10,
    )
    insert_authorization(db_path, project_two)

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project_two["id"], 10),
        json={},
    )

    assert response.status_code == 404
    assert "Test case not found" in response.json()["detail"]
    assert calls == []


def test_execution_rejects_unapproved_parent_requirement(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(
        db_path,
        project["id"],
        review_status="pending",
    )
    insert_test_case(db_path, project["id"])
    insert_authorization(db_path, project)

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 1),
        json={},
    )

    assert response.status_code == 409
    assert "parent requirement must be approved" in (
        response.json()["detail"].lower()
    )
    assert calls == []


def test_execution_rejects_unapproved_test_case(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(db_path, project["id"])
    insert_test_case(
        db_path,
        project["id"],
        review_status="pending",
    )
    insert_authorization(db_path, project)

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 1),
        json={},
    )

    assert response.status_code == 409
    assert "only approved test cases" in (
        response.json()["detail"].lower()
    )
    assert calls == []


def test_expired_authorization_is_persisted_and_audited(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(db_path, project["id"])
    insert_test_case(db_path, project["id"])

    expired_at = (
        datetime.now(timezone.utc) - timedelta(hours=1)
    ).isoformat(timespec="seconds")

    authorization_id = insert_authorization(
        db_path,
        project,
        expires_at=expired_at,
    )

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 1),
        json={},
    )

    assert response.status_code == 403
    assert "authorization" in response.json()["detail"].lower()
    assert calls == []

    with sqlite3.connect(db_path) as conn:
        authorization = conn.execute(
            """
            SELECT status
            FROM project_test_authorizations
            WHERE id = ?
            """,
            (authorization_id,),
        ).fetchone()

        events = conn.execute(
            """
            SELECT event_type, actor, comment
            FROM project_authorization_events
            WHERE authorization_id = ?
            """,
            (authorization_id,),
        ).fetchall()

        execution_count = conn.execute(
            "SELECT COUNT(*) FROM test_executions"
        ).fetchone()[0]

    assert authorization == ("expired",)
    assert len(events) == 1
    assert events[0][0] == "expired"
    assert events[0][1] == "system"
    assert "before test execution" in events[0][2]
    assert execution_count == 0


def test_readiness_blocker_prevents_browser_execution(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(db_path, project["id"])
    insert_test_case(
        db_path,
        project["id"],
        execution_steps=[],
    )
    insert_authorization(db_path, project)

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 1),
        json={},
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["message"] == (
        "Test case is not ready for browser execution."
    )
    assert detail["blockers"]
    assert calls == []

    with sqlite3.connect(db_path) as conn:
        execution_count = conn.execute(
            "SELECT COUNT(*) FROM test_executions"
        ).fetchone()[0]

    assert execution_count == 0


def test_supervisor_exception_is_persisted_as_error(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(db_path, project["id"])
    insert_test_case(db_path, project["id"])
    authorization_id = insert_authorization(db_path, project)

    calls = install_supervisor_spy(
        monkeypatch,
        error=RuntimeError("internal details must not leak"),
    )

    response = client.post(
        execute_url(project["id"], 1),
        json={"execution_name": "Supervisor failure test"},
    )

    assert response.status_code == 200, response.text
    result = response.json()

    assert result["authorization_id"] == authorization_id
    assert result["status"] == "error"
    assert result["error_message"] == (
        "Execution supervisor failed: RuntimeError"
    )
    assert "internal details" not in response.text
    assert len(calls) == 1

    with sqlite3.connect(db_path) as conn:
        execution = conn.execute(
            """
            SELECT execution_name, status, completed_at
            FROM test_executions
            """
        ).fetchone()

        saved_result = conn.execute(
            """
            SELECT status, error_message
            FROM execution_results
            """
        ).fetchone()

    assert execution[0] == "Supervisor failure test"
    assert execution[1] == "error"
    assert execution[2] is not None
    assert saved_result[0] == "error"
    assert saved_result[1] == (
        "Execution supervisor failed: RuntimeError"
    )


def test_execution_name_max_length_is_validated(
    api_client,
    monkeypatch,
):
    client, db_path = api_client
    project = create_project(client)

    insert_requirement(db_path, project["id"])
    insert_test_case(db_path, project["id"])
    insert_authorization(db_path, project)

    calls = install_supervisor_spy(monkeypatch)

    response = client.post(
        execute_url(project["id"], 1),
        json={"execution_name": "X" * 201},
    )

    assert response.status_code == 422
    assert calls == []
