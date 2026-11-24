
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.database as database
import backend.services.invitation_service as invitation_service
import backend.routers.user_management as user_management

import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata

from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password
from backend.auth.session_service import create_session
from backend.startup import initialize_application_database


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    db_path = tmp_path / "user_management_test.db"

    monkeypatch.setattr(database, "DB_PATH", db_path)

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
        tmp_path / "user_management_backup.db",
    )

    test_settings = SimpleNamespace(
        allow_development_invitation_links=True,
        frontend_base_url="http://127.0.0.1:5173",
        session_cookie_name=AUTH_SETTINGS.session_cookie_name,
        csrf_header_name=AUTH_SETTINGS.csrf_header_name,
        cookie_secure=False,
        cookie_samesite="lax",
        session_absolute_hours=AUTH_SETTINGS.session_absolute_hours,
        session_idle_minutes=AUTH_SETTINGS.session_idle_minutes,
    )

    monkeypatch.setattr(
        invitation_service,
        "AUTH_SETTINGS",
        test_settings,
    )

    monkeypatch.setattr(
        user_management,
        "AUTH_SETTINGS",
        test_settings,
    )

    initialize_application_database()

    app = FastAPI()
    app.include_router(user_management.router)

    with TestClient(app) as client:
        yield client, db_path


def create_user(
    db_path,
    email,
    is_platform_admin=False,
    is_active=True,
):
    with closing(sqlite3.connect(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO users (
                email,
                password_hash,
                display_name,
                is_active,
                is_platform_admin
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                email,
                hash_password("StrongTestPassword!123"),
                "Test User",
                int(is_active),
                int(is_platform_admin),
            ),
        )
        conn.commit()
        return cursor.lastrowid


def authenticate_client(client, db_path, user_id):
    session = create_session(
        user_id=user_id,
        user_agent="Invitation API test",
    )

    client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session["session_token"],
    )

    headers = {
        AUTH_SETTINGS.csrf_header_name: session["csrf_token"],
    }

    return headers


def test_admin_can_create_invitation(api_client):
    client, db_path = api_client

    admin_id = create_user(
        db_path,
        "admin@example.com",
        is_platform_admin=True,
    )

    headers = authenticate_client(
        client,
        db_path,
        admin_id,
    )

    response = client.post(
        "/api/users/invitations",
        json={"email": "invitee@example.com"},
        headers=headers,
    )

    assert response.status_code == 201

    body = response.json()

    assert body["invitation"]["email"] == "invitee@example.com"
    assert body["invitation"]["invitation_link"].startswith(
        "http://127.0.0.1:5173/#/accept-invitation?token="
    )
    assert body["invitation"]["expires_at"]

    assert "token" not in body["invitation"]


def test_unauthenticated_user_cannot_create_invitation(api_client):
    client, _ = api_client

    response = client.post(
        "/api/users/invitations",
        json={"email": "invitee@example.com"},
    )

    assert response.status_code == 401


def test_missing_csrf_token_is_rejected(api_client):
    client, db_path = api_client

    admin_id = create_user(
        db_path,
        "admin@example.com",
        is_platform_admin=True,
    )

    session = create_session(
        user_id=admin_id,
        user_agent="Invitation API test",
    )

    client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session["session_token"],
    )

    response = client.post(
        "/api/users/invitations",
        json={"email": "invitee@example.com"},
    )

    assert response.status_code == 403


def test_non_admin_cannot_create_invitation(api_client):
    client, db_path = api_client

    user_id = create_user(
        db_path,
        "qa@example.com",
        is_platform_admin=False,
    )

    headers = authenticate_client(
        client,
        db_path,
        user_id,
    )

    response = client.post(
        "/api/users/invitations",
        json={"email": "invitee@example.com"},
        headers=headers,
    )

    assert response.status_code == 403


def test_public_user_can_accept_valid_invitation(api_client):
    client, db_path = api_client

    admin_id = create_user(
        db_path,
        "admin@example.com",
        is_platform_admin=True,
    )

    invitation = invitation_service.create_invitation(
        admin_id,
        "newuser@example.com",
    )

    response = client.post(
        "/api/users/invitations/accept",
        json={
            "token": invitation["token"],
            "password": "StrongInvitationPassword!123",
            "display_name": "New User",
        },
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "newuser@example.com"

    with closing(sqlite3.connect(db_path)) as conn:
        user = conn.execute(
            """
            SELECT is_active, is_platform_admin
            FROM users
            WHERE email = ?
            """,
            ("newuser@example.com",),
        ).fetchone()

    assert user == (1, 0)


def test_invalid_invitation_is_rejected(api_client):
    client, _ = api_client

    response = client.post(
        "/api/users/invitations/accept",
        json={
            "token": "invalid-token",
            "password": "StrongInvitationPassword!123",
        },
    )

    assert response.status_code == 400


def test_short_password_is_rejected_by_api(api_client):
    client, _ = api_client

    response = client.post(
        "/api/users/invitations/accept",
        json={
            "token": "some-token",
            "password": "short",
        },
    )

    assert response.status_code == 422


def test_production_invitation_creation_is_disabled(
    api_client,
    monkeypatch,
):
    client, db_path = api_client

    admin_id = create_user(
        db_path,
        "admin@example.com",
        is_platform_admin=True,
    )

    headers = authenticate_client(
        client,
        db_path,
        admin_id,
    )

    disabled_settings = SimpleNamespace(
        allow_development_invitation_links=False,
        frontend_base_url="https://example.com",
        session_cookie_name=AUTH_SETTINGS.session_cookie_name,
        csrf_header_name=AUTH_SETTINGS.csrf_header_name,
    )

    monkeypatch.setattr(
        invitation_service,
        "AUTH_SETTINGS",
        disabled_settings,
    )

    monkeypatch.setattr(
        user_management,
        "AUTH_SETTINGS",
        disabled_settings,
    )

    response = client.post(
        "/api/users/invitations",
        json={"email": "production@example.com"},
        headers=headers,
    )

    assert response.status_code == 503

    with closing(sqlite3.connect(db_path)) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM user_invitations"
        ).fetchone()[0]

    assert count == 0
