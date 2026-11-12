import sqlite3

conn = sqlite3.connect("qa_platform.db")
cursor = conn.cursor()

tables = [
    "requirements",
    "acceptance_criteria",
    "rtm_test_cases",
    "requirement_test_case_map"
]

print("\n========== RTM DATABASE INTEGRITY ==========")

# 1. Record counts
print("\n--- RECORD COUNTS ---")

for table in tables:
    count = cursor.execute(
        f"SELECT COUNT(*) FROM {table}"
    ).fetchone()[0]

    print(f"{table}: {count}")

# 2. Foreign key constraints
print("\n--- FOREIGN KEY CONSTRAINTS ---")

for table in tables:
    print(f"\n{table}")

    foreign_keys = cursor.execute(
        f"PRAGMA foreign_key_list({table})"
    ).fetchall()

    if foreign_keys:
        for fk in foreign_keys:
            print(fk)
    else:
        print("No foreign keys defined")

# 3. Indexes and unique constraints
print("\n--- INDEXES ---")

for table in tables:
    print(f"\n{table}")

    indexes = cursor.execute(
        f"PRAGMA index_list({table})"
    ).fetchall()

    for index in indexes:
        print(index)

# 4. Duplicate requirement keys
print("\n--- DUPLICATE REQUIREMENT KEYS ---")

print(cursor.execute("""
    SELECT project, requirement_key, COUNT(*)
    FROM requirements
    GROUP BY project, requirement_key
    HAVING COUNT(*) > 1
""").fetchall())

# 5. Duplicate test case keys
print("\n--- DUPLICATE TEST CASE KEYS ---")

print(cursor.execute("""
    SELECT project, test_case_key, COUNT(*)
    FROM rtm_test_cases
    GROUP BY project, test_case_key
    HAVING COUNT(*) > 1
""").fetchall())

# 6. Orphan acceptance criteria
print("\n--- ORPHAN ACCEPTANCE CRITERIA ---")

print(cursor.execute("""
    SELECT ac.id, ac.requirement_id
    FROM acceptance_criteria ac
    LEFT JOIN requirements r
        ON ac.requirement_id = r.id
    WHERE r.id IS NULL
""").fetchall())

# 7. Orphan RTM mappings
print("\n--- ORPHAN RTM MAPPINGS ---")

print("Missing requirements:")

print(cursor.execute("""
    SELECT m.id
    FROM requirement_test_case_map m
    LEFT JOIN requirements r
        ON m.requirement_id = r.id
    WHERE r.id IS NULL
""").fetchall())

print("Missing test cases:")

print(cursor.execute("""
    SELECT m.id
    FROM requirement_test_case_map m
    LEFT JOIN rtm_test_cases tc
        ON m.test_case_id = tc.id
    WHERE tc.id IS NULL
""").fetchall())

print("Missing acceptance criteria:")

print(cursor.execute("""
    SELECT m.id
    FROM requirement_test_case_map m
    LEFT JOIN acceptance_criteria ac
        ON m.acceptance_criteria_id = ac.id
    WHERE m.acceptance_criteria_id IS NOT NULL
      AND ac.id IS NULL
""").fetchall())

conn.close()

print("\n========== CHECK COMPLETED ==========")