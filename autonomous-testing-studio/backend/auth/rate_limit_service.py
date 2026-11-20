
import secrets

from datetime import datetime, timedelta, timezone

from backend.auth.config import AUTH_SETTINGS
from backend.database import get_connection


# Reservations expire if a login process crashes or stops responding.
RESERVATION_TTL_MINUTES = 2


def _utc_now():
    return datetime.now(timezone.utc)


def _validate_key(key):
    if not isinstance(key, str) or len(key) != 64:
        raise ValueError("Invalid rate-limit key.")

    try:
            decoded = bytes.fromhex(key)
            if len(decoded) != 32:
                raise ValueError
    except ValueError:
            raise ValueError("Invalid rate-limit key.")


def _validate_keys(account_key, ip_key):
    _validate_key(account_key)
    _validate_key(ip_key)


def _window_start(now):
    return (
        now - timedelta(
            minutes=AUTH_SETTINGS.login_rate_window_minutes
        )
    ).isoformat()


def _reservation_expiry(now):
    return (
        now - timedelta(minutes=RESERVATION_TTL_MINUTES)
    ).isoformat()


def _cleanup_expired(conn, now):
    window_start = _window_start(now)
    reservation_expiry = _reservation_expiry(now)

    attempts = conn.execute(
        """
        DELETE FROM login_rate_limit_attempts
        WHERE attempted_at < ?
        """,
        (window_start,),
    ).rowcount

    reservations = conn.execute(
        """
        DELETE FROM login_rate_limit_reservations
        WHERE reserved_at < ?
        """,
        (reservation_expiry,),
    ).rowcount

    return attempts + reservations


def _get_counts(conn, account_key, ip_key, window_start, now,):
    account_failures = conn.execute(
        """
        SELECT COUNT(*)
        FROM login_rate_limit_attempts
        WHERE account_key = ?
          AND attempted_at >= ?
        """,
        (account_key, window_start),
    ).fetchone()[0]

    ip_failures = conn.execute(
        """
        SELECT COUNT(*)
        FROM login_rate_limit_attempts
        WHERE ip_key = ?
          AND attempted_at >= ?
        """,
        (ip_key, window_start),
    ).fetchone()[0]

    account_reservations = conn.execute(
        """
        SELECT COUNT(*)
        FROM login_rate_limit_reservations
        WHERE account_key = ?
          AND reserved_at >= ?
        """,
        (account_key, _reservation_expiry(now)),
    ).fetchone()[0]

    ip_reservations = conn.execute(
        """
        SELECT COUNT(*)
        FROM login_rate_limit_reservations
        WHERE ip_key = ?
          AND reserved_at >= ?
        """,
        (ip_key, _reservation_expiry(now)),
    ).fetchone()[0]

    return (
        account_failures,
        ip_failures,
        account_reservations,
        ip_reservations,
    )


def is_login_rate_limited(account_key: str, ip_key: str) -> bool:
    """
    Check failed attempts and active reservations.

    This is a status check. Login admission must use
    reserve_login_attempt() instead.
    """
    _validate_keys(account_key, ip_key)

    now = _utc_now()
    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        _cleanup_expired(conn, now)

        counts = _get_counts(
            conn,
            account_key,
            ip_key,
            _window_start(now),
             now,
        )

        (
            account_failures,
            ip_failures,
            account_reservations,
            ip_reservations,
        ) = counts

        conn.commit()

        return (
            account_failures + account_reservations
            >= AUTH_SETTINGS.login_account_max_attempts
            or
            ip_failures + ip_reservations
            >= AUTH_SETTINGS.login_ip_max_attempts
        )

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reserve_login_attempt(
    account_key: str,
    ip_key: str,
) -> str | None:
    """
    Atomically reserve a login attempt.

    Returns an opaque reservation ID when allowed.
    Returns None when account or IP limits are reached.

    No password verification is performed inside this transaction.
    """
    _validate_keys(account_key, ip_key)

    now = _utc_now()
    window_start = _window_start(now)

    reservation_id = secrets.token_urlsafe(32)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        _cleanup_expired(conn, now)

        counts = _get_counts(
            conn,
            account_key,
            ip_key,
            window_start,
            now,
        )

        (
            account_failures,
            ip_failures,
            account_reservations,
            ip_reservations,
        ) = counts

        account_limited = (
            account_failures + account_reservations
            >= AUTH_SETTINGS.login_account_max_attempts
        )

        ip_limited = (
            ip_failures + ip_reservations
            >= AUTH_SETTINGS.login_ip_max_attempts
        )

        if account_limited or ip_limited:
            conn.commit()
            return None

        conn.execute(
            """
            INSERT INTO login_rate_limit_reservations (
                id,
                account_key,
                ip_key,
                reserved_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                reservation_id,
                account_key,
                ip_key,
                now.isoformat(),
            ),
        )

        conn.commit()
        return reservation_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def finalize_login_attempt(
    reservation_id: str,
    success: bool,
) -> bool:
    """
    Atomically finalize a previously reserved login attempt.

    Success:
        Remove reservation and clear account failures.

    Failure:
        Remove reservation and record one failed attempt.

    Returns False if the reservation is missing or expired.
    """
    if (
        not isinstance(reservation_id, str)
        or not reservation_id
        or len(reservation_id) > 128
    ):
        raise ValueError("Invalid reservation ID.")

    if not isinstance(success, bool):
        raise ValueError("Success must be a boolean.")

    now = _utc_now()
    now_iso = now.isoformat()
    expiry = _reservation_expiry(now)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        reservation = conn.execute(
            """
            SELECT account_key, ip_key, reserved_at
            FROM login_rate_limit_reservations
            WHERE id = ?
            """,
            (reservation_id,),
        ).fetchone()

        if reservation is None:
            conn.commit()
            return False

        if reservation["reserved_at"] < expiry:
            conn.execute(
                """
                DELETE FROM login_rate_limit_reservations
                WHERE id = ?
                """,
                (reservation_id,),
            )
            conn.commit()
            return False

        account_key = reservation["account_key"]
        ip_key = reservation["ip_key"]

        conn.execute(
            """
            DELETE FROM login_rate_limit_reservations
            WHERE id = ?
            """,
            (reservation_id,),
        )

        if success:
            conn.execute(
                """
                DELETE FROM login_rate_limit_attempts
                WHERE account_key = ?
                """,
                (account_key,),
            )
        else:
            conn.execute(
                """
                INSERT INTO login_rate_limit_attempts (
                    account_key,
                    ip_key,
                    attempted_at
                )
                VALUES (?, ?, ?)
                """,
                (account_key, ip_key, now_iso),
            )

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# -------------------------------------------------------------
# Backward-compatible helpers
# Existing tests and any existing internal references are kept.
# New login endpoint must use reserve/finalize instead.
# -------------------------------------------------------------

def record_failed_login(account_key: str, ip_key: str) -> None:
    _validate_keys(account_key, ip_key)

    now = _utc_now()
    window_start = _window_start(now)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        conn.execute(
            """
            INSERT INTO login_rate_limit_attempts (
                account_key,
                ip_key,
                attempted_at
            )
            VALUES (?, ?, ?)
            """,
            (account_key, ip_key, now.isoformat()),
        )

        conn.execute(
            """
            DELETE FROM login_rate_limit_attempts
            WHERE attempted_at < ?
            """,
            (window_start,),
        )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def clear_account_failures(account_key: str) -> int:
    _validate_key(account_key)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        cursor = conn.execute(
            """
            DELETE FROM login_rate_limit_attempts
            WHERE account_key = ?
            """,
            (account_key,),
        )

        conn.commit()
        return cursor.rowcount

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def cleanup_expired_attempts() -> int:
    now = _utc_now()

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        deleted = _cleanup_expired(conn, now)

        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
