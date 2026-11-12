import sqlite3

conn = sqlite3.connect("qa_platform.db")
cursor = conn.cursor()

print("\n--- DATABASE TABLES ---")

tables = cursor.execute("""
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
    ORDER BY name
""").fetchall()

for table in tables:
    print(table[0])

print("\n--- REQUIREMENT TABLE SCHEMAS ---")

target_tables = [
    "requirements",
    "acceptance_criteria",
    "rtm_test_cases",
    "requirement_test_case_map"
]

for table in target_tables:
    print(f"\n--- {table} ---")

    columns = cursor.execute(
        f"PRAGMA table_info({table})"
    ).fetchall()

    for column in columns:
        print(column)

conn.close()