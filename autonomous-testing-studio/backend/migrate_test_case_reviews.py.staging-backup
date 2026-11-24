import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "autonomous_testing_studio.db"


def migrate():
    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(test_cases)"
            ).fetchall()
        }

        migrations = {
            "test_type": """
                ALTER TABLE test_cases
                ADD COLUMN test_type TEXT DEFAULT 'positive'
            """,
            "priority": """
                ALTER TABLE test_cases
                ADD COLUMN priority TEXT DEFAULT 'medium'
            """,
            "review_status": """
                ALTER TABLE test_cases
                ADD COLUMN review_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (review_status IN ('pending', 'approved', 'rejected'))
            """,
            "reviewer": """
                ALTER TABLE test_cases
                ADD COLUMN reviewer TEXT
            """,
            "review_comment": """
                ALTER TABLE test_cases
                ADD COLUMN review_comment TEXT
            """,
            "reviewed_at": """
                ALTER TABLE test_cases
                ADD COLUMN reviewed_at TEXT
            """
        }

        for column, sql in migrations.items():
            if column not in columns:
                conn.execute(sql)
                print(f"Added column: {column}")
            else:
                print(f"Already exists: {column}")

        conn.commit()
        print("\nTest case migration completed successfully.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()