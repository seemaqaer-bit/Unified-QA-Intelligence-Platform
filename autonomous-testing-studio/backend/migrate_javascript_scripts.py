import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "autonomous_testing_studio.db"


def migrate():
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS javascript_test_scripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                test_case_id INTEGER NOT NULL,
                version INTEGER NOT NULL,
                script_content TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (
                        review_status IN (
                            'pending',
                            'approved',
                            'rejected'
                        )
                    ),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (test_case_id, version),
                FOREIGN KEY (project_id)
                    REFERENCES projects(id),
                FOREIGN KEY (test_case_id)
                    REFERENCES test_cases(id)
            )
        """)

        print("Created or verified: javascript_test_scripts")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS javascript_script_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                script_id INTEGER NOT NULL,
                decision TEXT NOT NULL
                    CHECK (decision IN ('approved', 'rejected')),
                reviewer TEXT NOT NULL,
                comment TEXT,
                reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (script_id)
                    REFERENCES javascript_test_scripts(id)
            )
        """)

        print("Created or verified: javascript_script_reviews")

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_js_scripts_test_case_version
            ON javascript_test_scripts(test_case_id, version)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_js_script_reviews_script
            ON javascript_script_reviews(script_id)
        """)

        conn.commit()
        print("\nJavaScript script-review migration completed successfully.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
