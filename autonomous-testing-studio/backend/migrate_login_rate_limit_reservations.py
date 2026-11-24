from backend.database import get_connection


def migrate():
    """
    Restore login rate-limit reservations table.

    Additive and idempotent migration.
    Existing application data is preserved.
    """

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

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

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()