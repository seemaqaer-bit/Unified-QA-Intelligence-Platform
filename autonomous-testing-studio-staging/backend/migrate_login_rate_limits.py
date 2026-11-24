
from backend.database import get_connection


def migrate():
    """
    Create persistent login rate-limit tables.

    This migration is additive and idempotent.
    Existing application data and tables are not modified.
    """

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        # ---------------------------------------------------------
        # 1. Failed login attempts
        # Stores HMAC identifiers only, never raw email or IP.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_rate_limit_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                account_key TEXT NOT NULL
                    CHECK(length(account_key) = 64),

                ip_key TEXT NOT NULL
                    CHECK(length(ip_key) = 64),

                attempted_at TEXT NOT NULL
            )
        """)

        # ---------------------------------------------------------
        # 2. In-flight login reservations
        # Prevents concurrent login requests from bypassing limits.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_rate_limit_reservations (
                id TEXT PRIMARY KEY,

                account_key TEXT NOT NULL
                    CHECK(length(account_key) = 64),

                ip_key TEXT NOT NULL
                    CHECK(length(ip_key) = 64),

                reserved_at TEXT NOT NULL
            )
        """)

        # ---------------------------------------------------------
        # 3. Failed-attempt indexes
        # ---------------------------------------------------------
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_rate_account_time
            ON login_rate_limit_attempts (
                account_key,
                attempted_at
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_rate_ip_time
            ON login_rate_limit_attempts (
                ip_key,
                attempted_at
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_rate_attempted_at
            ON login_rate_limit_attempts (
                attempted_at
            )
        """)

        # ---------------------------------------------------------
        # 4. Reservation indexes
        # ---------------------------------------------------------
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_reservation_account_time
            ON login_rate_limit_reservations (
                account_key,
                reserved_at
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_reservation_ip_time
            ON login_rate_limit_reservations (
                ip_key,
                reserved_at
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_login_reservation_time
            ON login_rate_limit_reservations (
                reserved_at
            )
        """)

        conn.commit()

        print("Login rate-limit migration 010 completed.")
        print("Created or verified: login_rate_limit_attempts")
        print("Created or verified: login_rate_limit_reservations")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
