
from backend.database import get_connection


def migrate():

    conn = get_connection()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS project_test_authorizations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                application_url TEXT NOT NULL,
                environment TEXT NOT NULL
                    CHECK (environment IN ('test', 'staging')),
                authorized_by TEXT NOT NULL,
                authorization_scope TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'active', 'revoked', 'expired')),
                authorized_at TEXT,
                expires_at TEXT,
                revoked_at TEXT,
                revoked_by TEXT,
                revocation_reason TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (project_id)
                    REFERENCES projects(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS
                idx_project_authorizations_project_status
            ON project_test_authorizations(project_id, status);

            CREATE TABLE IF NOT EXISTS project_authorization_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                authorization_id INTEGER NOT NULL,
                event_type TEXT NOT NULL
                    CHECK (event_type IN ('activated', 'revoked', 'expired')),
                actor TEXT NOT NULL,
                comment TEXT,
                event_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (authorization_id)
                    REFERENCES project_test_authorizations(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS
                idx_authorization_events_authorization
            ON project_authorization_events(authorization_id);
        """)

        conn.commit()

        print("Project authorization migration completed.")
        print("Authorization table: created or already exists.")
        print("Authorization audit table: created or already exists.")

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
