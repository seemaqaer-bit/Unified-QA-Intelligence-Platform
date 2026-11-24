import sqlite3

import pytest
from fastapi.testclient import TestClient

import backend.database as database
import backend.main as main
import backend.auth.rate_limit as rate_limit
from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "project_authorizations_test.db"

    monkeypatch.setattr(database, "DB_PATH", test_db_path)

    # Keep migrations that use direct database paths isolated.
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
                    "authorization-admin@example.com",
                    hash_password(password),
                    "Project Authorization Admin",
                ),
            )
            conn.commit()

        login_response = client.post(
            "/api/auth/login",
            json={
                "email": "authorization-admin@example.com",
                "password": password,
            },
        )
        assert login_response.status_code == 200, login_response.text

        csrf_token = login_response.json()["csrf_token"]
        client.headers.update({
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        })

        yield client, test_db_path


def create_project(client, name="Authorization Project", environment="test"):
    response = client.post(
        "/api/projects/",
        json={
            "name": name,
            "application_url": "https://example.com",
            "environment": environment,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_authorization(client, project_id, authorized_by="Test Owner"):
    response = client.post(
        f"/api/projects/{project_id}/authorizations/",
        json={
            "authorized_by": authorized_by,
            "authorization_scope": (
                "Authorized read-only testing of the test environment."
            ),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def activate_authorization(
    client,
    project_id,
    authorization_id,
    actor="Test Owner",
    confirm=True,
):
    return client.post(
        f"/api/projects/{project_id}/authorizations/"
        f"{authorization_id}/activate",
        json={
            "actor": actor,
            "confirm_authorization": confirm,
            "comment": "Approved for controlled testing.",
        },
    )


def test_authorization_complete_lifecycle(api_client):
    client, db_path = api_client
    project = create_project(client)
    project_id = project["id"]

    created = create_authorization(client, project_id)

    authorization_id = created["authorization_id"]
    assert created["project_id"] == project_id
    assert created["status"] == "pending"
    assert created["authorized_by"] == "Test Owner"

    listed = client.get(
        f"/api/projects/{project_id}/authorizations/"
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["authorizations"][0]["status"] == "pending"

    activated = activate_authorization(
        client, project_id, authorization_id
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active"
    assert activated.json()["authorized_by"] == "Test Owner"

    history = client.get(
        f"/api/projects/{project_id}/authorizations/"
        f"{authorization_id}/history"
    )
    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["history"][0]["event_type"] == "activated"
    assert history.json()["history"][0]["actor"] == "Test Owner"

    revoked = client.post(
        f"/api/projects/{project_id}/authorizations/"
        f"{authorization_id}/revoke",
        json={
            "actor": "Test Owner",
            "reason": "Testing activity completed.",
        },
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "revoked"
    assert revoked.json()["revoked_by"] == "Test Owner"

    history_after_revoke = client.get(
        f"/api/projects/{project_id}/authorizations/"
        f"{authorization_id}/history"
    )
    assert history_after_revoke.status_code == 200
    assert history_after_revoke.json()["count"] == 2

    event_types = [
        event["event_type"]
        for event in history_after_revoke.json()["history"]
    ]
    assert event_types == ["revoked", "activated"]

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT status, authorized_by, revoked_by, revocation_reason
            FROM project_test_authorizations
            WHERE id = ?
            """,
            (authorization_id,),
        ).fetchone()

    assert row == (
        "revoked",
        "Test Owner",
        "Test Owner",
        "Testing activity completed.",
    )


def test_activation_requires_explicit_confirmation(api_client):
    client, _ = api_client
    project = create_project(client)
    authorization = create_authorization(client, project["id"])

    response = activate_authorization(
        client,
        project["id"],
        authorization["authorization_id"],
        confirm=False,
    )

    assert response.status_code == 422


def test_only_recorded_authorizer_can_activate_or_revoke(api_client):
    client, _ = api_client
    project = create_project(client)
    project_id = project["id"]
    authorization = create_authorization(client, project_id)
    authorization_id = authorization["authorization_id"]

    wrong_activation = activate_authorization(
        client,
        project_id,
        authorization_id,
        actor="Different Person",
    )
    assert wrong_activation.status_code == 403

    correct_activation = activate_authorization(
        client, project_id, authorization_id
    )
    assert correct_activation.status_code == 200

    wrong_revoke = client.post(
        f"/api/projects/{project_id}/authorizations/"
        f"{authorization_id}/revoke",
        json={
            "actor": "Different Person",
            "reason": "Attempted unauthorized revocation.",
        },
    )
    assert wrong_revoke.status_code == 403

    current = client.get(
        f"/api/projects/{project_id}/authorizations/"
    )
    assert current.status_code == 200
    assert current.json()["authorizations"][0]["status"] == "active"


def test_duplicate_active_authorization_is_rejected(api_client):
    client, _ = api_client
    project = create_project(client)
    project_id = project["id"]

    first = create_authorization(client, project_id)
    second = create_authorization(client, project_id)

    first_activation = activate_authorization(
        client, project_id, first["authorization_id"]
    )
    assert first_activation.status_code == 200

    second_activation = activate_authorization(
        client, project_id, second["authorization_id"]
    )
    assert second_activation.status_code == 409


def test_authorization_history_is_scoped_to_project(api_client):
    client, _ = api_client
    first_project = create_project(client, "First Project")
    second_project = create_project(client, "Second Project")

    authorization = create_authorization(
        client, first_project["id"]
    )

    response = client.get(
        f"/api/projects/{second_project['id']}/authorizations/"
        f"{authorization['authorization_id']}/history"
    )

    assert response.status_code == 404


def test_authorization_creation_validates_project_and_expiry(api_client):
    client, _ = api_client

    missing_project = client.post(
        "/api/projects/999999/authorizations/",
        json={
            "authorized_by": "Test Owner",
            "authorization_scope": "Authorized testing scope.",
        },
    )
    assert missing_project.status_code == 404

    unsupported_project = create_project(
        client,
        name="Unsupported Environment Project",
        environment="production",
    )

    unsupported_response = client.post(
        f"/api/projects/{unsupported_project['id']}/authorizations/",
        json={
            "authorized_by": "Test Owner",
            "authorization_scope": "Authorized testing scope.",
        },
    )
    assert unsupported_response.status_code == 409

    valid_project = create_project(client, "Expiry Validation Project")

    naive_expiry = client.post(
        f"/api/projects/{valid_project['id']}/authorizations/",
        json={
            "authorized_by": "Test Owner",
            "authorization_scope": "Authorized testing scope.",
            "expires_at": "2030-01-01T12:00:00",
        },
    )
    assert naive_expiry.status_code == 422

    past_expiry = client.post(
        f"/api/projects/{valid_project['id']}/authorizations/",
        json={
            "authorized_by": "Test Owner",
            "authorization_scope": "Authorized testing scope.",
            "expires_at": "2000-01-01T12:00:00+00:00",
        },
    )
    assert past_expiry.status_code == 422
