
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "autonomous_testing_studio.db"


def migrate():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        conn.execute("BEGIN")

        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(extracted_requirements)"
            ).fetchall()
        }

        if "review_status" not in columns:
            conn.execute("""
                ALTER TABLE extracted_requirements
                ADD COLUMN review_status TEXT NOT NULL DEFAULT 'pending'
                CHECK(review_status IN ('pending', 'approved', 'rejected'))
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS requirement_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                requirement_id INTEGER NOT NULL,
                decision TEXT NOT NULL
                    CHECK(decision IN ('approved', 'rejected')),
                reviewer TEXT NOT NULL,
                comment TEXT,
                reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(requirement_id)
                    REFERENCES extracted_requirements(id)
                    ON DELETE CASCADE
            )
        """)

        conn.commit()

        print("Requirement review migration successful")

        records = conn.execute("""
            SELECT id, requirement_key, review_status
            FROM extracted_requirements
        """).fetchall()

        print("Requirement review statuses:", records)

        history_table = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'requirement_reviews'
        """).fetchone()

        print("Review history table:", history_table)

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
