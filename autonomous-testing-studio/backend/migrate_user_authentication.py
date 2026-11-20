from backend.database import get_connection


def migrate():
    """
    Add the platform authentication and authorization foundation.

    This migration is additive and idempotent.
    Existing application tables and records are not modified.
    """

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        # ---------------------------------------------------------
        # 1. Platform users
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                display_name TEXT,
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                is_platform_admin INTEGER NOT NULL DEFAULT 0
                    CHECK (is_platform_admin IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_login_at TEXT
            )
        """)

        # ---------------------------------------------------------
        # 2. Server-side sessions
        # Raw session tokens and raw CSRF tokens are never stored.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                csrf_token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT,
                revoked_at TEXT,
                user_agent TEXT,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # ---------------------------------------------------------
        # 3. Project-level memberships
        # Admin remains a global account-level role.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_memberships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,

                role TEXT NOT NULL
                    CHECK (
                        role IN (
                            'project_owner',
                            'qa_engineer',
                            'tester',
                            'viewer'
                        )
                    ),

                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'inactive')),

                invited_by_user_id INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE (project_id, user_id),

                FOREIGN KEY (project_id)
                    REFERENCES projects(id) ON DELETE CASCADE,

                FOREIGN KEY (user_id)
                    REFERENCES users(id) ON DELETE CASCADE,

                FOREIGN KEY (invited_by_user_id)
                    REFERENCES users(id) ON DELETE SET NULL
            )
        """)

        # ---------------------------------------------------------
        # 4. User invitations
        # project_id and role must either both be present or absent.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL COLLATE NOCASE,
                token_hash TEXT NOT NULL UNIQUE,
                invited_by_user_id INTEGER NOT NULL,
                project_id INTEGER,
                role TEXT
                    CHECK (
                        role IS NULL OR role IN (
                            'project_owner',
                            'qa_engineer',
                            'tester',
                            'viewer'
                        )
                    ),

                expires_at TEXT NOT NULL,
                accepted_at TEXT,
                revoked_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CHECK (
                    (project_id IS NULL AND role IS NULL)
                    OR
                    (project_id IS NOT NULL AND role IS NOT NULL)
                ),

                FOREIGN KEY (invited_by_user_id)
                    REFERENCES users(id) ON DELETE RESTRICT,

                FOREIGN KEY (project_id)
                    REFERENCES projects(id) ON DELETE CASCADE
            )
        """)

        # ---------------------------------------------------------
        # 5. Central security audit events
        # Do not store passwords, session tokens, CSRF tokens,
        # provider API keys or other secrets in metadata_json.
        # ---------------------------------------------------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS security_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER,
                project_id INTEGER,
                event_type TEXT NOT NULL,
                target_type TEXT,
                target_id TEXT,
                metadata_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (actor_user_id)
                    REFERENCES users(id) ON DELETE SET NULL,

                FOREIGN KEY (project_id)
                    REFERENCES projects(id) ON DELETE SET NULL
            )
        """)

        # ---------------------------------------------------------
        # 6. Indexes
        # ---------------------------------------------------------
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_user_sessions_user_active
            ON user_sessions(user_id, revoked_at, expires_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_project_memberships_user_status
            ON project_memberships(user_id, status)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_project_memberships_project_status
            ON project_memberships(project_id, status)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_user_invitations_email_expiry
            ON user_invitations(email, expires_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_security_audit_actor_created
            ON security_audit_events(actor_user_id, created_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_security_audit_project_created
            ON security_audit_events(project_id, created_at)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_security_audit_event_type
            ON security_audit_events(event_type, created_at)
        """)

        conn.commit()

        print("Authentication migration 009 completed successfully.")
        print("Created or verified: users")
        print("Created or verified: user_sessions")
        print("Created or verified: project_memberships")
        print("Created or verified: user_invitations")
        print("Created or verified: security_audit_events")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
