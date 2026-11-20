
import hashlib
import json
import re
import secrets
import sqlite3

from datetime import datetime, timedelta, timezone

from argon2.exceptions import HashingError

from backend.auth.config import AUTH_SETTINGS
from backend.auth.password import hash_password
from backend.database import get_connection


INVITATION_TTL_HOURS = 24
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024
MAX_DISPLAY_NAME_LENGTH = 150


class InvitationError(Exception):
    """Base exception for invitation operations."""


class InvitationRejected(InvitationError):
    """Invitation is invalid, expired, revoked or already used."""


class InvitationDeliveryUnavailable(InvitationError):
    """Secure invitation delivery is not configured."""


def _utc_now():
    return datetime.now(timezone.utc)


def _utc_iso(value):
    return value.isoformat(timespec="seconds")


def _normalize_email(email):
    if not isinstance(email, str):
        raise ValueError("Invalid email address.")

    email = email.strip().lower()

    if len(email) > 254 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email,
    ):
        raise ValueError("Invalid email address.")

    return email


def _hash_invitation_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _write_audit_event(
    conn,
    actor_user_id,
    event_type,
    target_id,
    metadata,
):
    conn.execute(
        """
        INSERT INTO security_audit_events (
            actor_user_id,
            project_id,
            event_type,
            target_type,
            target_id,
            metadata_json
        )
        VALUES (?, NULL, ?, 'user_invitation', ?, ?)
        """,
        (
            actor_user_id,
            event_type,
            str(target_id),
            json.dumps(metadata, sort_keys=True),
        ),
    )


def create_invitation(admin_user_id, email):
    """
    Create a global invitation.

    Only development one-time-link mode is supported here.
    Production invitations remain disabled until secure email
    delivery is configured.

    The raw token is returned once to the calling API layer.
    Only its SHA-256 hash is persisted.
    """

    if not AUTH_SETTINGS.allow_development_invitation_links:
        raise InvitationDeliveryUnavailable(
            "Invitation generation is not available."
        )

    email = _normalize_email(email)

    if (
        not isinstance(admin_user_id, int)
        or isinstance(admin_user_id, bool)
        or admin_user_id <= 0
    ):
        raise InvitationRejected("Invitation could not be created.")

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_invitation_token(raw_token)

    now = _utc_now()
    now_text = _utc_iso(now)
    expires_at = _utc_iso(
        now + timedelta(hours=INVITATION_TTL_HOURS)
    )

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        admin = conn.execute(
            """
            SELECT id
            FROM users
            WHERE id = ?
              AND is_active = 1
              AND is_platform_admin = 1
            """,
            (admin_user_id,),
        ).fetchone()

        if admin is None:
            raise InvitationRejected(
                "Invitation could not be created."
            )

        existing_user = conn.execute(
            """
            SELECT id
            FROM users
            WHERE email = ? COLLATE NOCASE
            LIMIT 1
            """,
            (email,),
        ).fetchone()

        if existing_user is not None:
            raise InvitationRejected(
                "An account already exists for this email address."
            )

        previous_invitations = conn.execute(
            """
            SELECT id
            FROM user_invitations
            WHERE email = ? COLLATE NOCASE
              AND accepted_at IS NULL
              AND revoked_at IS NULL
              AND expires_at > ?
            """,
            (email, now_text),
        ).fetchall()

        for previous in previous_invitations:
            conn.execute(
                """
                UPDATE user_invitations
                SET revoked_at = ?
                WHERE id = ?
                  AND accepted_at IS NULL
                  AND revoked_at IS NULL
                """,
                (now_text, previous["id"]),
            )

            _write_audit_event(
                conn,
                admin_user_id,
                "user_invitation_revoked",
                previous["id"],
                {"reason": "superseded"},
            )

        cursor = conn.execute(
            """
            INSERT INTO user_invitations (
                email,
                token_hash,
                invited_by_user_id,
                project_id,
                role,
                expires_at
            )
            VALUES (?, ?, ?, NULL, NULL, ?)
            """,
            (
                email,
                token_hash,
                admin_user_id,
                expires_at,
            ),
        )

        invitation_id = cursor.lastrowid

        _write_audit_event(
            conn,
            admin_user_id,
            "user_invitation_created",
            invitation_id,
            {"delivery_mode": "development_link"},
        )

        conn.commit()

        return {
            "invitation_id": invitation_id,
            "email": email,
            "token": raw_token,
            "expires_at": expires_at,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def accept_invitation(token, password, display_name=None):
    """
    Accept a valid invitation and activate a new account.

    No project membership is created.
    Existing accounts are never overwritten or reactivated.
    """

    if not isinstance(token, str) or not token or len(token) > 256:
        raise InvitationRejected("Invitation is invalid or expired.")

    if not isinstance(password, str):
        raise ValueError("Invalid password.")

    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain {MIN_PASSWORD_LENGTH} to "
            f"{MAX_PASSWORD_LENGTH} characters."
        )

    if display_name is not None:
        if not isinstance(display_name, str):
            raise ValueError("Invalid display name.")

        display_name = display_name.strip() or None

        if (
            display_name is not None
            and len(display_name) > MAX_DISPLAY_NAME_LENGTH
        ):
            raise ValueError("Display name is too long.")

    token_hash = _hash_invitation_token(token)

    conn = get_connection()

    try:
        # First check: reject invalid tokens before expensive hashing.
        preliminary = conn.execute(
            """
            SELECT id, expires_at, accepted_at, revoked_at
            FROM user_invitations
            WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()

        now = _utc_now()
        now_text = _utc_iso(now)

        if (
            preliminary is None
            or preliminary["accepted_at"] is not None
            or preliminary["revoked_at"] is not None
            or preliminary["expires_at"] <= now_text
        ):
            raise InvitationRejected(
                "Invitation is invalid or expired."
            )

        # Hash outside the write transaction to reduce DB lock time.
        password_hash = hash_password(password)

        conn.execute("BEGIN IMMEDIATE")

        # Second check: revalidate under the transaction lock.
        invitation = conn.execute(
            """
            SELECT id, email, expires_at, accepted_at, revoked_at
            FROM user_invitations
            WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()

        now = _utc_now()
        now_text = _utc_iso(now)

        if (
            invitation is None
            or invitation["accepted_at"] is not None
            or invitation["revoked_at"] is not None
            or invitation["expires_at"] <= now_text
        ):
            raise InvitationRejected(
                "Invitation is invalid or expired."
            )

        existing_user = conn.execute(
            """
            SELECT id
            FROM users
            WHERE email = ? COLLATE NOCASE
            LIMIT 1
            """,
            (invitation["email"],),
        ).fetchone()

        if existing_user is not None:
            raise InvitationRejected(
                "An account already exists for this email address."
            )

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
                invitation["email"],
                password_hash,
                display_name,
            ),
        )

        user_id = cursor.lastrowid

        updated = conn.execute(
            """
            UPDATE user_invitations
            SET accepted_at = ?
            WHERE id = ?
              AND accepted_at IS NULL
              AND revoked_at IS NULL
              AND expires_at > ?
            """,
            (
                now_text,
                invitation["id"],
                now_text,
            ),
        )

        if updated.rowcount != 1:
            raise InvitationRejected(
                "Invitation is invalid or expired."
            )

        _write_audit_event(
            conn,
            None,
            "user_invitation_accepted",
            invitation["id"],
            {"created_user_id": user_id},
        )

        conn.commit()

        return {
            "user_id": user_id,
            "email": invitation["email"],
            "display_name": display_name,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
