import sqlite3

conn = sqlite3.connect("qa_platform.db")
conn.execute("PRAGMA foreign_keys = ON")

query = """
SELECT
    m.id AS mapping_id,
    m.requirement_id AS mapped_requirement,
    ac.requirement_id AS actual_requirement,
    m.acceptance_criteria_id
FROM requirement_test_case_map m
JOIN acceptance_criteria ac
    ON ac.id = m.acceptance_criteria_id
WHERE m.acceptance_criteria_id IS NOT NULL
AND m.requirement_id != ac.requirement_id
"""

results = conn.execute(query).fetchall()

print("\n--- RTM MAPPING CONSISTENCY ---")

if results:
    print("FAIL: Inconsistent mappings found.")

    for row in results:
        print("MISMATCH:", row)
else:
    print("PASS: All acceptance criteria map to their correct requirements.")

conn.close()