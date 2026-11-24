
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace

import pytest

import backend.database as database
import backend.services.invitation_service as invitation_service

import backend.migrate_requirement_reviews as requirement_reviews
import backend.migrate_test_case_reviews as test_case_reviews
import backend.migrate_test_case_review_history as review_history
import backend.migrate_test_case_traceability as traceability
import backend.migrate_javascript_scripts as javascript_scripts
import backend.migrate_javascript_execution_metadata as javascript_metadata

from backend.auth.password import verify_password
from backend.auth.sessions import hash_session_token
from backend.startup import initialize_application_database


@pytest.fixture
def invitation_db(monkeypatch, tmp_path):
    db_path = tmp_path / "invitation_test.db"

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
        tmp_path / "invitation_backup.db",
    )

    monkeypatch.setattr(
        invitation_service,
        "AUTH_SETTINGS",
        SimpleNamespace(
            allow_development_invitation_links=True,
            frontend_base_url="http://127.0.0.1:5173",
        ),
    )

    initialize_application_database()

    return db_path


def create_admin(db_path, email="admin@example.com"):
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
            VALUES (?, ?, ?, 1, 1)
            """,
            (
                email,
                "test-admin-hash",
                "Test Admin",
            ),
        )
        conn.commit()
        return cursor.lastrowid


def read_invitation(db_path, invitation_id):
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row

        return conn.execute(
            """
            SELECT *
            FROM user_invitations
            WHERE id = ?
            """,
            (invitation_id,),
        ).fetchone()


def count_users(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]


def test_admin_can_create_global_invitation(invitation_db):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "NewUser@example.com",
    )

    assert result["invitation_id"] > 0
    assert result["email"] == "newuser@example.com"
    assert result["token"]
    assert result["expires_at"]

    row = read_invitation(
        invitation_db,
        result["invitation_id"],
    )

    assert row is not None
    assert row["email"] == "newuser@example.com"
    assert row["project_id"] is None
    assert row["role"] is None
    assert row["accepted_at"] is None
    assert row["revoked_at"] is None


def test_database_stores_only_token_hash(invitation_db):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "secure@example.com",
    )

    expected_hash = invitation_service._hash_invitation_token(
        result["token"]
    )

    row = read_invitation(
        invitation_db,
        result["invitation_id"],
    )

    assert row["token_hash"] == expected_hash
    assert row["token_hash"] != result["token"]

    with closing(sqlite3.connect(invitation_db)) as conn:
        audit_rows = conn.execute(
            """
            SELECT metadata_json
            FROM security_audit_events
            """
        ).fetchall()

    audit_text = json.dumps(audit_rows)

    assert result["token"] not in audit_text
    assert expected_hash not in audit_text


def test_new_invitation_revokes_previous_pending_invitation(
    invitation_db,
):
    admin_id = create_admin(invitation_db)

    first = invitation_service.create_invitation(
        admin_id,
        "replace@example.com",
    )

    second = invitation_service.create_invitation(
        admin_id,
        "replace@example.com",
    )

    old_row = read_invitation(
        invitation_db,
        first["invitation_id"],
    )

    new_row = read_invitation(
        invitation_db,
        second["invitation_id"],
    )

    assert old_row["revoked_at"] is not None
    assert new_row["revoked_at"] is None

    with closing(sqlite3.connect(invitation_db)) as conn:
        revoke_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM security_audit_events
            WHERE event_type = 'user_invitation_revoked'
            """
        ).fetchone()[0]

    assert revoke_count == 1

    with pytest.raises(invitation_service.InvitationRejected):
        invitation_service.accept_invitation(
            first["token"],
            "StrongInvitationPassword!123",
        )


@pytest.mark.parametrize(
    "existing_active",
    [1, 0],
)
def test_existing_accounts_cannot_receive_invitation(
    invitation_db,
    existing_active,
):
    admin_id = create_admin(invitation_db)

    with closing(sqlite3.connect(invitation_db)) as conn:
        conn.execute(
            """
            INSERT INTO users (
                email,
                password_hash,
                display_name,
                is_active,
                is_platform_admin
            )
            VALUES (?, ?, ?, ?, 0)
            """,
            (
                "existing@example.com",
                "existing-password-hash",
                "Existing User",
                existing_active,
            ),
        )
        conn.commit()

    with pytest.raises(invitation_service.InvitationRejected):
        invitation_service.create_invitation(
            admin_id,
            "existing@example.com",
        )


def test_inactive_admin_cannot_create_invitation(invitation_db):
    admin_id = create_admin(invitation_db)

    with closing(sqlite3.connect(invitation_db)) as conn:
        conn.execute(
            "UPDATE users SET is_active = 0 WHERE id = ?",
            (admin_id,),
        )
        conn.commit()

    with pytest.raises(invitation_service.InvitationRejected):
        invitation_service.create_invitation(
            admin_id,
            "new@example.com",
        )


def test_invitation_expires_after_24_hours(
    invitation_db,
    monkeypatch,
):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "expiry@example.com",
    )

    row = read_invitation(
        invitation_db,
        result["invitation_id"],
    )

    created_expiry = invitation_service._utc_now()
    expiry = invitation_service._utc_iso(
        created_expiry + timedelta(hours=24)
    )

    assert row["expires_at"] > created_expiry.isoformat()

    future_time = (
        created_expiry + timedelta(hours=25)
    )

    monkeypatch.setattr(
        invitation_service,
        "_utc_now",
        lambda: future_time,
    )

    with pytest.raises(invitation_service.InvitationRejected):
        invitation_service.accept_invitation(
            result["token"],
            "StrongInvitationPassword!123",
        )

    assert count_users(invitation_db) == 1


def test_valid_invitation_creates_active_non_admin_user(
    invitation_db,
):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "accepted@example.com",
    )

    accepted = invitation_service.accept_invitation(
        result["token"],
        "StrongInvitationPassword!123",
        "Accepted User",
    )

    assert accepted["email"] == "accepted@example.com"
    assert accepted["display_name"] == "Accepted User"

    with closing(sqlite3.connect(invitation_db)) as conn:
        conn.row_factory = sqlite3.Row

        user = conn.execute(
            """
            SELECT *
            FROM users
            WHERE email = ?
            """,
            ("accepted@example.com",),
        ).fetchone()

        membership_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM project_memberships
            WHERE user_id = ?
            """,
            (accepted["user_id"],),
        ).fetchone()[0]

    assert user is not None
    assert user["is_active"] == 1
    assert user["is_platform_admin"] == 0

    assert verify_password(
        user["password_hash"],
        "StrongInvitationPassword!123",
    )

    assert membership_count == 0

    invitation = read_invitation(
        invitation_db,
        result["invitation_id"],
    )

    assert invitation["accepted_at"] is not None


def test_accepted_invitation_cannot_be_reused(invitation_db):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "once@example.com",
    )

    invitation_service.accept_invitation(
        result["token"],
        "StrongInvitationPassword!123",
    )

    with pytest.raises(invitation_service.InvitationRejected):
        invitation_service.accept_invitation(
            result["token"],
            "AnotherStrongPassword!123",
        )

    assert count_users(invitation_db) == 2


def test_concurrent_acceptance_creates_only_one_account(
    invitation_db,
):
    admin_id = create_admin(invitation_db)

    result = invitation_service.create_invitation(
        admin_id,
        "concurrent@example.com",
    )

    def attempt_acceptance():
        try:
            invitation_service.accept_invitation(
                result["token"],
                "StrongInvitationPassword!123",
            )
            return "accepted"

        except invitation_service.InvitationRejected:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(
            executor.map(
                lambda _: attempt_acceptance(),
                range(2),
            )
        )

    assert outcomes.count("accepted") == 1
    assert outcomes.count("rejected") == 1
    assert count_users(invitation_db) == 2


def test_production_link_mode_is_rejected(
    invitation_db,
    monkeypatch,
):
    admin_id = create_admin(invitation_db)

    monkeypatch.setattr(
        invitation_service,
        "AUTH_SETTINGS",
        SimpleNamespace(
            allow_development_invitation_links=False,
            frontend_base_url="https://example.com",
        ),
    )

    with pytest.raises(
        invitation_service.InvitationDeliveryUnavailable
    ):
        invitation_service.create_invitation(
            admin_id,
            "production@example.com",
        )

    with closing(sqlite3.connect(invitation_db)) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM user_invitations"
        ).fetchone()[0]

    assert count == 0
