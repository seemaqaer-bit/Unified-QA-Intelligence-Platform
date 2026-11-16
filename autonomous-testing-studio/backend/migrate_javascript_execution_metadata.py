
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

                FOREIGN KEY (execution_id)
                    REFERENCES test_executions(id),

                FOREIGN KEY (script_id)
                    REFERENCES javascript_test_scripts(id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_js_execution_metadata_script
            ON javascript_execution_metadata(script_id)
        """)

        conn.commit()
        print("Created or verified: javascript_execution_metadata")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()

