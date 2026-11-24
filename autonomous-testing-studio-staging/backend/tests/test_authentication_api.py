
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from contextlib import closing

import backend.database as database
import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata

import backend.auth.rate_limit as rate_limit
import backend.routers.authentication as authentication

from backend.startup import initialize_application_database
from backend.auth.password import hash_password
from backend.auth.sessions import (
    hash_session_token,
    hash_csrf_token,
)
from backend.auth.config import AUTH_SETTINGS
from fastapi import Depends

from backend.auth.dependencies import (
    get_current_user,
    require_csrf,
)


@pytest.fixture
def auth_client(monkeypatch, tmp_path):
    test_db_path = tmp_path / "authentication_test.db"

    # Redirect the application database.
    monkeypatch.setattr(database, "DB_PATH", test_db_path)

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
        monkeypatch.setattr(module, "DB_PATH", test_db_path)

    monkeypatch.setattr(
        javascript_metadata,
        "BACKUP_PATH",
        tmp_path / "authentication_backup.db",
    )

    # Use a test-only HMAC secret without changing real settings.
    monkeypatch.setattr(
        rate_limit,
        "_get_secret",
        lambda: b"test-only-login-rate-limit-secret-123456",
    )

    # Initialize migrations only against the temporary database.
    initialize_application_database()

    app = FastAPI()
    app.include_router(authentication.router)

    with TestClient(app) as client:
        yield client, test_db_path



def create_test_user(
    db_path,
    email="tester@example.com",
    password="StrongTestPassword!123",
    is_active=1,
    is_platform_admin=0,
):
    password_hash = hash_password(password)

    conn = sqlite3.connect(db_path)

    try:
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
                password_hash,
                "Test User",
                is_active,
                is_platform_admin,
            ),
        )

        conn.commit()
        return cursor.lastrowid

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()



def test_valid_login_creates_secure_session(auth_client):
    client, db_path = auth_client

    user_id = create_test_user(db_path)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 200, response.text

    body = response.json()

    assert body["message"] == "Login successful."
    assert body["user"]["id"] == user_id
    assert body["user"]["email"] == "tester@example.com"
    assert body["csrf_token"]
    assert body["expires_at"]

    cookie_name = AUTH_SETTINGS.session_cookie_name
    session_token = response.cookies.get(cookie_name)

    assert session_token
    assert "httponly" in response.headers["set-cookie"].lower()

    # Raw session token must not be returned in JSON.
    assert session_token not in response.text

    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            """
            SELECT token_hash, csrf_token_hash, revoked_at
            FROM user_sessions
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    assert row is not None
    assert row[0] == hash_session_token(session_token)
    assert row[0] != session_token
    assert row[1]
    assert row[2] is None


def test_invalid_password_returns_generic_error(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "WrongPassword!123",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."
    assert AUTH_SETTINGS.session_cookie_name not in response.cookies

    with closing(sqlite3.connect(db_path)) as conn:
        session_count = conn.execute(
            "SELECT COUNT(*) FROM user_sessions"
        ).fetchone()[0]

        failure_count = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert session_count == 0
    assert failure_count == 1


def test_unknown_email_returns_generic_error(auth_client):
    client, db_path = auth_client

    response = client.post(
        "/api/auth/login",
        json={
            "email": "unknown@example.com",
            "password": "SomePassword!123",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."
    assert AUTH_SETTINGS.session_cookie_name not in response.cookies

    with closing(sqlite3.connect(db_path)) as conn:
        session_count = conn.execute(
            "SELECT COUNT(*) FROM user_sessions"
        ).fetchone()[0]

        failure_count = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert session_count == 0
    assert failure_count == 1


def test_inactive_user_cannot_login(auth_client):
    client, db_path = auth_client

    create_test_user(
        db_path,
        is_active=0,
    )

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."
    assert AUTH_SETTINGS.session_cookie_name not in response.cookies

    with closing(sqlite3.connect(db_path)) as conn:
        session_count = conn.execute(
            "SELECT COUNT(*) FROM user_sessions"
        ).fetchone()[0]

    assert session_count == 0


def test_login_api_enforces_account_rate_limit(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    for _ in range(5):
        response = client.post(
            "/api/auth/login",
            json={
                "email": "tester@example.com",
                "password": "WrongPassword!123",
            },
        )
        assert response.status_code == 401

    # Correct password must also be rejected while account is limited.
    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."

    with closing(sqlite3.connect(db_path)) as conn:
        session_count = conn.execute(
            "SELECT COUNT(*) FROM user_sessions"
        ).fetchone()[0]

        failure_count = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert session_count == 0
    assert failure_count == 5


def test_successful_login_clears_account_failures(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    for _ in range(2):
        response = client.post(
            "/api/auth/login",
            json={
                "email": "tester@example.com",
                "password": "WrongPassword!123",
            },
        )
        assert response.status_code == 401

    with closing(sqlite3.connect(db_path)) as conn:
        before = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert before == 2

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 200

    with closing(sqlite3.connect(db_path)) as conn:
        after = conn.execute(
            "SELECT COUNT(*) FROM login_rate_limit_attempts"
        ).fetchone()[0]

    assert after == 0


def test_login_does_not_trust_forwarded_for_header(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    for _ in range(2):
        response = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={
                "email": "tester@example.com",
                "password": "WrongPassword!123",
            },
        )
        assert response.status_code == 401

    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT ip_key
            FROM login_rate_limit_attempts
            """
        ).fetchall()

    # Both attempts must use the actual TestClient peer address,
    # not the arbitrary X-Forwarded-For value.
    from backend.auth.rate_limit import create_ip_key

    assert len(rows) == 1
    assert rows[0][0] == create_ip_key("testclient")

from backend.auth.session_service import (
    get_active_session,
    validate_csrf_token,
    revoke_session,
    rotate_csrf_token,
)


def test_valid_csrf_token_is_accepted(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 200

    session_token = response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    csrf_token = response.json()["csrf_token"]

    assert validate_csrf_token(session_token, csrf_token) is True


def test_invalid_csrf_token_is_rejected(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 200

    session_token = response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    assert validate_csrf_token(
        session_token,
        "invalid-csrf-token",
    ) is False


def test_revoked_session_cannot_be_reused(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert response.status_code == 200

    session_token = response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    assert get_active_session(session_token) is not None

    assert revoke_session(session_token) is True

    assert get_active_session(session_token) is None

    # The previously authenticated client must no longer be accepted.
    client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session_token,
    )

    response = client.get("/api/protected-test")

    # This isolated app has no protected route, so verify session
    # invalidation directly rather than asserting an HTTP status.
    assert get_active_session(session_token) is None

def create_protected_test_client():
    app = FastAPI()

    @app.get("/protected")
    def protected_get(
        current_user: dict = Depends(get_current_user),
    ):
        return {
            "message": "Protected GET successful.",
            "user_id": current_user["user_id"],
        }

    @app.post("/protected")
    def protected_post(
        current_user: dict = Depends(require_csrf),
    ):
        return {
            "message": "Protected POST successful.",
            "user_id": current_user["user_id"],
        }

    return TestClient(app)

def test_protected_get_rejects_unauthenticated_user(auth_client):
    protected_client = create_protected_test_client()

    response = protected_client.get("/protected")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required."


def test_protected_get_accepts_valid_session(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    protected_client = create_protected_test_client()
    protected_client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session_token,
    )

    response = protected_client.get("/protected")

    assert response.status_code == 200
    assert response.json()["message"] == "Protected GET successful."


def test_protected_post_rejects_missing_csrf(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    protected_client = create_protected_test_client()
    protected_client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session_token,
    )

    response = protected_client.post("/protected")

    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF validation failed."


def test_protected_post_accepts_valid_csrf(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    csrf_token = login_response.json()["csrf_token"]

    protected_client = create_protected_test_client()
    protected_client.cookies.set(
        AUTH_SETTINGS.session_cookie_name,
        session_token,
    )

    response = protected_client.post(
        "/protected",
        headers={
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        },
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Protected POST successful."

def test_logout_rejects_missing_csrf_token(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    response = client.post("/api/auth/logout")

    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF validation failed."


def test_logout_revokes_session_and_clears_cookie(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    csrf_token = login_response.json()["csrf_token"]

    assert get_active_session(session_token) is not None

    response = client.post(
        "/api/auth/logout",
        headers={
            AUTH_SETTINGS.csrf_header_name: csrf_token,
        },
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Logout successful."

    assert get_active_session(session_token) is None

    cookie_header = response.headers.get("set-cookie", "").lower()

    assert AUTH_SETTINGS.session_cookie_name.lower() in cookie_header
    assert "max-age=0" in cookie_header


def test_logout_rejects_invalid_csrf_token(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    response = client.post(
        "/api/auth/logout",
        headers={
            AUTH_SETTINGS.csrf_header_name: "invalid-token",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "CSRF validation failed."
def test_auth_me_rejects_unauthenticated_user(auth_client):
    client, _ = auth_client

    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required."


def test_auth_me_returns_safe_authenticated_user_profile(auth_client):
    client, db_path = auth_client

    email = "me-test@example.com"
    password = "StrongTestPassword123!"

    user_id = create_test_user(
    db_path,
    email=email,
    password=password,
    )

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login_response.status_code == 200

    response = client.get("/api/auth/me")

    assert response.status_code == 200

    data = response.json()

    assert data["user"] == {
    "id": user_id,
    "email": email,
    "display_name": "Test User",
    "is_platform_admin": False,
    }

    response_text = response.text.lower()

    assert "password_hash" not in response_text
    assert "session_id" not in response_text
    assert "session_token" not in response_text
    assert "csrf_token" not in response_text
    assert "token_hash" not in response_text
    assert "csrf_token_hash" not in response_text

def test_csrf_token_rotation_invalidates_old_token(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    old_csrf_token = login_response.json()["csrf_token"]

    new_csrf_token = rotate_csrf_token(session_token)

    assert new_csrf_token
    assert new_csrf_token != old_csrf_token

    assert validate_csrf_token(
        session_token,
        old_csrf_token,
    ) is False

    assert validate_csrf_token(
        session_token,
        new_csrf_token,
    ) is True

    with closing(sqlite3.connect(db_path)) as conn:
        stored_hash = conn.execute(
            """
            SELECT csrf_token_hash
            FROM user_sessions
            WHERE token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()[0]

    assert stored_hash == hash_csrf_token(new_csrf_token)
    assert stored_hash != new_csrf_token


def test_csrf_rotation_rejects_revoked_session(auth_client):
    client, db_path = auth_client

    create_test_user(db_path)

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )

    assert login_response.status_code == 200

    session_token = login_response.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    assert revoke_session(session_token) is True

    assert rotate_csrf_token(session_token) is None


def test_csrf_rotation_rejects_absolute_expired_session(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    session_token = login.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    expired_at = (
        datetime.now(timezone.utc) - timedelta(minutes=1)
    ).isoformat()

    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            UPDATE user_sessions
            SET expires_at = ?
            WHERE token_hash = ?
            """,
            (expired_at, hash_session_token(session_token)),
        )
        conn.commit()

    assert rotate_csrf_token(session_token) is None

    with closing(sqlite3.connect(db_path)) as conn:
        revoked_at = conn.execute(
            """
            SELECT revoked_at
            FROM user_sessions
            WHERE token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()[0]

    assert revoked_at is not None


def test_csrf_rotation_rejects_idle_expired_session(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    session_token = login.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    idle_expired_at = (
        datetime.now(timezone.utc)
        - timedelta(minutes=AUTH_SETTINGS.session_idle_minutes + 2)
    ).isoformat()

    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            UPDATE user_sessions
            SET last_seen_at = ?
            WHERE token_hash = ?
            """,
            (idle_expired_at, hash_session_token(session_token)),
        )
        conn.commit()

    assert rotate_csrf_token(session_token) is None

    with closing(sqlite3.connect(db_path)) as conn:
        revoked_at = conn.execute(
            """
            SELECT revoked_at
            FROM user_sessions
            WHERE token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()[0]

    assert revoked_at is not None


def test_csrf_rotation_rejects_inactive_user_session(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    session_token = login.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )

    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            UPDATE users
            SET is_active = 0
            WHERE email = ?
            """,
            ("tester@example.com",),
        )
        conn.commit()

    assert rotate_csrf_token(session_token) is None


def test_csrf_recovery_rejects_missing_origin(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    response = client.post("/api/auth/csrf")

    assert response.status_code == 403


def test_csrf_recovery_rejects_wrong_origin(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    response = client.post(
        "/api/auth/csrf",
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403


def test_csrf_recovery_rejects_unauthenticated_request(auth_client):
    client, _ = auth_client

    response = client.post(
        "/api/auth/csrf",
        headers={"Origin": AUTH_SETTINGS.frontend_base_url},
    )

    assert response.status_code == 401


def test_csrf_recovery_rotates_token_and_prevents_caching(auth_client):
    client, db_path = auth_client
    create_test_user(db_path)

    login = client.post(
        "/api/auth/login",
        json={
            "email": "tester@example.com",
            "password": "StrongTestPassword!123",
        },
    )
    assert login.status_code == 200

    session_token = login.cookies.get(
        AUTH_SETTINGS.session_cookie_name
    )
    old_token = login.json()["csrf_token"]

    response = client.post(
        "/api/auth/csrf",
        headers={"Origin": AUTH_SETTINGS.frontend_base_url},
    )

    assert response.status_code == 200

    new_token = response.json()["csrf_token"]

    assert new_token
    assert new_token != old_token

    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"

    assert validate_csrf_token(session_token, old_token) is False
    assert validate_csrf_token(session_token, new_token) is True

    with closing(sqlite3.connect(db_path)) as conn:
        stored_hash = conn.execute(
            """
            SELECT csrf_token_hash
            FROM user_sessions
            WHERE token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()[0]

    assert stored_hash == hash_csrf_token(new_token)
    assert stored_hash != new_token