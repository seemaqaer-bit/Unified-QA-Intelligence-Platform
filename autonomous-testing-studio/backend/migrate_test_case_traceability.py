import sqlite3
from backend.database import configured_database_path

DB_PATH = configured_database_path()


def migrate():
    conn = sqlite3.connect(DB_PATH)

    try:
        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(test_cases)"
            ).fetchall()
        }

        if "acceptance_criterion_id" not in columns:
            conn.execute("""
                ALTER TABLE test_cases
                ADD COLUMN acceptance_criterion_id INTEGER
                REFERENCES acceptance_criteria(id)
            """)

            print("Added column: acceptance_criterion_id")
        else:
            print("Column already exists: acceptance_criterion_id")

        conn.commit()
        print("Test case traceability migration completed successfully.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
