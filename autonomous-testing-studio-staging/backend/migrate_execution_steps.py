from backend.database import get_connection


def migrate():
    conn = get_connection()

    try:
        columns = conn.execute(
            "PRAGMA table_info(test_cases)"
        ).fetchall()

        column_names = [row["name"] for row in columns]

        if "execution_steps" not in column_names:
            conn.execute(
                "ALTER TABLE test_cases ADD COLUMN execution_steps TEXT"
            )
            conn.commit()
            print("execution_steps column added successfully.")
        else:
            print("execution_steps column already exists.")

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
    