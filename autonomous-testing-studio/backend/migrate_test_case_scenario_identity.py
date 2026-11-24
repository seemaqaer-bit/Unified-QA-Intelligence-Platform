from backend.database import get_connection


def migrate():
    """
    Add stable semantic scenario identity to generated test cases.

    Existing test cases are preserved. Legacy rows retain NULL scenario_key.
    """

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(test_cases)"
            ).fetchall()
        }

        if "scenario_key" not in columns:
            conn.execute("""
                ALTER TABLE test_cases
                ADD COLUMN scenario_key TEXT
            """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_test_cases_scenario_identity
            ON test_cases (
                project_id,
                requirement_id,
                acceptance_criterion_id,
                scenario_key
            )
            WHERE scenario_key IS NOT NULL
        """)

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
