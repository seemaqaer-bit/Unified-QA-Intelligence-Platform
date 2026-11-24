
import sqlite3
import shutil
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "autonomous_testing_studio.db"
BACKUP_PATH = BASE_DIR / "autonomous_testing_studio_pre_js_execution_metadata_backup.db"


def migrate():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    # Preserve the original database before migration.
    if not BACKUP_PATH.exists():
        shutil.copy2(DB_PATH, BACKUP_PATH)
        print(f"Backup created: {BACKUP_PATH}")

    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS javascript_execution_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                execution_id INTEGER NOT NULL UNIQUE,
                script_id INTEGER NOT NULL,
                script_version INTEGER NOT NULL,
                report_path TEXT,
                report_sha256 TEXT,
                engine TEXT NOT NULL DEFAULT 'playwright-javascript',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                retry_count INTEGER NOT NULL DEFAULT 0,
                attempt_count INTEGER NOT NULL DEFAULT 1,
                flaky INTEGER NOT NULL DEFAULT 0,

                FOREIGN KEY (execution_id)
                    REFERENCES test_executions(id),

                FOREIGN KEY (script_id)
                    REFERENCES javascript_test_scripts(id)
            )
        """)

        # Add only missing columns. Existing columns and records remain untouched.
        existing_columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(javascript_execution_metadata)"
            ).fetchall()
        }

        required_columns = {
            "retry_count": "INTEGER NOT NULL DEFAULT 0",
            "attempt_count": "INTEGER NOT NULL DEFAULT 1",
            "flaky": "INTEGER NOT NULL DEFAULT 0",
        }

        for column_name, column_definition in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(
                    f"ALTER TABLE javascript_execution_metadata "
                    f"ADD COLUMN {column_name} {column_definition}"
                )
                print(f"Added column: {column_name}")
            else:
                print(f"Column already exists: {column_name}")

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_js_execution_metadata_script
            ON javascript_execution_metadata(script_id)
        """)

        conn.commit()
        print("Created or verified: javascript_execution_metadata")
        print("Migration completed successfully.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
