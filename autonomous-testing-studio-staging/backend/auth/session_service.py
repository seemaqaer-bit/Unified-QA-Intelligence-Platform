
from datetime import datetime, timedelta, timezone

from backend.auth.config import AUTH_SETTINGS
from backend.auth.sessions import (
    generate_session_token,
    hash_session_token,
    generate_csrf_token,
    hash_csrf_token,
    verify_csrf_token,
)
from backend.database import get_connection


def _utc_now():
    return datetime.now(timezone.utc)


def _to_utc(value):
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def create_session(user_id: int, user_agent: str = None) -> dict:
    """
    Create a server-side session for an active user.

    Only token hashes are persisted.
    Raw tokens are returned once to the caller.
    """
    now = _utc_now()

    absolute_expiry = now + timedelta(
        hours=AUTH_SETTINGS.session_absolute_hours
    )

    session_token = generate_session_token()
    csrf_token = generate_csrf_token()

    token_hash = hash_session_token(session_token)
    csrf_hash = hash_csrf_token(csrf_token)

    if user_agent is not None:
        if not isinstance(user_agent, str):
            raise ValueError("Invalid user agent.")

        user_agent = user_agent[:512]

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        user = conn.execute(
            """
            SELECT id, email, display_name, is_active, is_platform_admin
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()

        if user is None or not user["is_active"]:
            raise ValueError("User account is unavailable.")

        cursor = conn.execute(
            """
            INSERT INTO user_sessions (
                user_id,
                token_hash,
                csrf_token_hash,
                expires_at,
                last_seen_at,
                user_agent
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                token_hash,
                csrf_hash,
                absolute_expiry.isoformat(),
                now.isoformat(),
                user_agent,
            ),
        )

        session_id = cursor.lastrowid

        conn.commit()

        return {
            "session_id": session_id,
            "session_token": session_token,
            "csrf_token": csrf_token,
            "expires_at": absolute_expiry.isoformat(),
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_active_session(session_token: str):
    """
    Validate session token, account status, absolute expiry
    and inactivity timeout.

    Returns safe session information or None.
    """
    if not isinstance(session_token, str) or not session_token:
        return None

    token_hash = hash_session_token(session_token)
    now = _utc_now()

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute(
            """
            SELECT
                s.id AS session_id,
                s.user_id,
                s.expires_at,
                s.created_at,
                s.last_seen_at,
                s.revoked_at,
                u.email,
                u.display_name,
                u.is_active,
                u.is_platform_admin
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()

        if row is None:
            conn.commit()
            return None

        if row["revoked_at"] or not row["is_active"]:
            conn.commit()
            return None

        absolute_expiry = _to_utc(row["expires_at"])

        last_activity = _to_utc(
            row["last_seen_at"] or row["created_at"]
        )

        if absolute_expiry is None or last_activity is None:
            conn.commit()
            return None

        idle_expiry = last_activity + timedelta(
            minutes=AUTH_SETTINGS.session_idle_minutes
        )

        if now >= absolute_expiry or now >= idle_expiry:
            conn.execute(
                """
                UPDATE user_sessions
                SET revoked_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (now.isoformat(), row["session_id"]),
            )
            conn.commit()
            return None

        conn.execute(
            """
            UPDATE user_sessions
            SET last_seen_at = ?
            WHERE id = ?
            """,
            (now.isoformat(), row["session_id"]),
        )

        conn.commit()

        return {
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "is_platform_admin": bool(row["is_platform_admin"]),
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def revoke_session(session_token: str) -> bool:
    """Revoke the session identified by its raw token."""
    if not isinstance(session_token, str) or not session_token:
        return False

    now = _utc_now().isoformat()

    conn = get_connection()

    try:
        cursor = conn.execute(
            """
            UPDATE user_sessions
            SET revoked_at = ?
            WHERE token_hash = ?
              AND revoked_at IS NULL
            """,
            (
                now,
                hash_session_token(session_token),
            ),
        )
        conn.commit()
        return cursor.rowcount == 1

    finally:
        conn.close()


def revoke_all_user_sessions(user_id: int) -> int:
    """Revoke all active sessions belonging to a user."""
    now = _utc_now().isoformat()

    conn = get_connection()

    try:
        cursor = conn.execute(
            """
            UPDATE user_sessions
            SET revoked_at = ?
            WHERE user_id = ?
              AND revoked_at IS NULL
            """,
            (now, user_id),
        )
        conn.commit()
        return cursor.rowcount

    finally:
        conn.close()

def rotate_csrf_token(session_token: str):
    """
    Generate and persist a new CSRF token for an active session.
    Only the token hash is stored in the database.
    Returns the raw token once, or None for an invalid session.
    """
    if not isinstance(session_token, str) or not session_token:
        return None

    new_csrf_token = generate_csrf_token()
    new_csrf_hash = hash_csrf_token(new_csrf_token)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")
        now = _utc_now()

        row = conn.execute(
            """
            SELECT
                s.id AS session_id,
                s.expires_at,
                s.created_at,
                s.last_seen_at,
                s.revoked_at,
                u.is_active
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()

        if row is None or row["revoked_at"] or not row["is_active"]:
            conn.commit()
            return None

        absolute_expiry = _to_utc(row["expires_at"])
        last_activity = _to_utc(
            row["last_seen_at"] or row["created_at"]
        )

        if absolute_expiry is None or last_activity is None:
            conn.commit()
            return None

        idle_expiry = last_activity + timedelta(
            minutes=AUTH_SETTINGS.session_idle_minutes
        )

        if now >= absolute_expiry or now >= idle_expiry:
            conn.execute(
                """
                UPDATE user_sessions
                SET revoked_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (now.isoformat(), row["session_id"]),
            )
            conn.commit()
            return None

        conn.execute(
            """
            UPDATE user_sessions
            SET csrf_token_hash = ?, last_seen_at = ?
            WHERE id = ? AND revoked_at IS NULL
            """,
            (
                new_csrf_hash,
                now.isoformat(),
                row["session_id"],
            ),
        )

        conn.commit()
        return new_csrf_token

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

def validate_csrf_token(session_token: str, csrf_token: str) -> bool:
    """
    Validate a CSRF token against an active server-side session.
    """
    if not isinstance(session_token, str) or not session_token:
        return False

    if not isinstance(csrf_token, str) or not csrf_token:
        return False

    now = _utc_now()

    conn = get_connection()

    try:
        row = conn.execute(
            """
            SELECT
                s.csrf_token_hash,
                s.expires_at,
                s.created_at,
                s.last_seen_at,
                s.revoked_at,
                u.is_active
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (hash_session_token(session_token),),
        ).fetchone()

        if row is None:
            return False

        if row["revoked_at"] or not row["is_active"]:
            return False

        absolute_expiry = _to_utc(row["expires_at"])
        last_activity = _to_utc(
            row["last_seen_at"] or row["created_at"]
        )

        if absolute_expiry is None or last_activity is None:
            return False

        idle_expiry = last_activity + timedelta(
            minutes=AUTH_SETTINGS.session_idle_minutes
        )

        if now >= absolute_expiry or now >= idle_expiry:
            return False

        return verify_csrf_token(
            csrf_token,
            row["csrf_token_hash"],
        )

    finally:
        conn.close()