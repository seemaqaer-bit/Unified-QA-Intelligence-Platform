import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.auth.rate_limit as rate_limit
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "execution_readiness_test.db"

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
                    "readiness-admin@example.com",
                    hash_password(password),
                    "Execution Readiness Admin",
                ),
            )
            conn.commit()

        login_response = client.post(
            "/api/auth/login",
            json={
                "email": "readiness-admin@example.com",
                "password": password,
            },
        )
        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]
        client.headers.update({
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        })

        yield client, test_db_path


def create_project(client, name="Readiness Project"):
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


def insert_test_case(db_path, project_id, test_case_id=1, **overrides):
    test_case = {
        "title": "Verify login page",
        "test_data": "qa-user-001",
        "expected_result": "Login page heading should be visible.",
        "review_status": "approved",
        "execution_steps": json.dumps([
            {"action": "navigate", "value": "/login"},
            {"action": "expect_visible", "selector": "h1"},
        ]),
    }
    test_case.update(overrides)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO test_cases (
                id,
                project_id,
                title,
                test_data,
                expected_result,
                review_status,
                execution_steps
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                test_case_id,
                project_id,
                test_case["title"],
                test_case["test_data"],
                test_case["expected_result"],
                test_case["review_status"],
                test_case["execution_steps"],
            ),
        )


def insert_authorization(
    db_path,
    project_id,
    status="active",
    expires_at=None,
    application_url="https://qa.example.net",
    environment="test",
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
                project_id,
                application_url,
                environment,
                "QA Owner",
                "Authorized testing of the test environment.",
                status,
                expires_at,
            ),
        )
        return cursor.lastrowid


def readiness_url(project_id):
    return f"/api/projects/{project_id}/execution-readiness/"


def test_readiness_blocks_test_cases_without_authorization(api_client):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"])

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200, response.text
    result = response.json()

    assert result["authorization_confirmed"] is False
    assert result["authorization_id"] is None
    assert result["total_test_cases"] == 1
    assert result["ready_count"] == 0
    assert result["blocked_count"] == 1

    blocker_codes = {
        item["code"]
        for item in result["test_cases"][0]["blockers"]
    }
    assert "AUTHORIZATION_REQUIRED" in blocker_codes


def test_readiness_accepts_approved_case_with_matching_authorization(api_client):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"])
    authorization_id = insert_authorization(
    db_path,
    project["id"],
    application_url=project["application_url"],
    )

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200, response.text
    result = response.json()

    assert result["authorization_confirmed"] is True
    assert result["authorization_id"] == authorization_id
    assert result["total_test_cases"] == 1
    assert result["ready_count"] == 1
    assert result["blocked_count"] == 0
    assert result["test_cases"][0]["ready"] is True
    assert result["test_cases"][0]["blockers"] == []


@pytest.mark.parametrize(
    ("authorization_status", "authorization_url", "authorization_environment"),
    [
        ("revoked", "https://qa.example.net", "test"),
        ("pending", "https://qa.example.net", "test"),
        ("active", "https://different.example.net", "test"),
        ("active", "https://qa.example.net", "staging"),
    ],
)
def test_readiness_rejects_nonmatching_authorization(
    api_client,
    authorization_status,
    authorization_url,
    authorization_environment,
):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"])
    insert_authorization(
        db_path,
        project["id"],
        status=authorization_status,
        application_url=authorization_url,
        environment=authorization_environment,
    )

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200
    result = response.json()

    assert result["authorization_confirmed"] is False
    assert result["ready_count"] == 0
    assert result["blocked_count"] == 1


def test_expired_active_authorization_is_expired_and_audited(api_client):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"])

    expired_at = (
        datetime.now(timezone.utc) - timedelta(hours=1)
    ).isoformat(timespec="seconds")

    authorization_id = insert_authorization(
        db_path,
        project["id"],
        status="active",
        expires_at=expired_at,
        application_url=project["application_url"],
    )

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200
    result = response.json()

    assert result["authorization_confirmed"] is False
    assert result["ready_count"] == 0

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

    assert authorization == ("expired",)
    assert len(events) == 1
    assert events[0][0] == "expired"
    assert events[0][1] == "system"
    assert "readiness assessment" in events[0][2]

def test_malformed_authorization_expiry_is_expired_and_audited(api_client):
    client, db_path = api_client
    project = create_project(client)

    insert_test_case(db_path, project["id"])

    authorization_id = insert_authorization(
        db_path,
        project["id"],
        status="active",
        expires_at="invalid-timestamp",
        application_url=project["application_url"],
    )

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200, response.text
    result = response.json()

    assert result["authorization_confirmed"] is False
    assert result["authorization_id"] is None
    assert result["ready_count"] == 0
    assert result["blocked_count"] == 1

    blocker_codes = {
        item["code"]
        for item in result["test_cases"][0]["blockers"]
    }
    assert "AUTHORIZATION_REQUIRED" in blocker_codes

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

    assert authorization == ("expired",)
    assert len(events) == 1
    assert events[0][0] == "expired"
    assert events[0][1] == "system"
    assert "readiness assessment" in events[0][2]

def test_readiness_returns_empty_result_for_project_without_test_cases(api_client):
    client, _ = api_client
    project = create_project(client)

    response = client.get(readiness_url(project["id"]))

    assert response.status_code == 200
    result = response.json()

    assert result["total_test_cases"] == 0
    assert result["ready_count"] == 0
    assert result["blocked_count"] == 0
    assert result["test_cases"] == []


def test_readiness_returns_404_for_missing_project(api_client):
    client, _ = api_client

    response = client.get(readiness_url(999999))

    assert response.status_code == 404
