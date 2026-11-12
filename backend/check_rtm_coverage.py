import sqlite3

conn = sqlite3.connect("qa_platform.db")
conn.execute("PRAGMA foreign_keys = ON")
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("\n========== RTM COVERAGE ANALYSIS ==========")

# 1. Check foreign key enforcement
print("\n--- FOREIGN KEY ENFORCEMENT ---")
print(cursor.execute("PRAGMA foreign_keys").fetchone()[0])

# 2. Requirement-level coverage
print("\n--- REQUIREMENT COVERAGE ---")

query = """
SELECT
    r.id,
    r.project,
    r.requirement_key,
    r.title,
    COUNT(DISTINCT m.test_case_id) AS test_count
FROM requirements r
LEFT JOIN requirement_test_case_map m
    ON r.id = m.requirement_id
GROUP BY r.id
ORDER BY r.requirement_key
"""

for row in cursor.execute(query):
    print(dict(row))

# 3. Acceptance criteria coverage
print("\n--- ACCEPTANCE CRITERIA COVERAGE ---")

query = """
SELECT
    ac.id,
    ac.criterion_key,
    ac.description,
    r.requirement_key,
    COUNT(DISTINCT m.test_case_id) AS test_count
FROM acceptance_criteria ac
JOIN requirements r
    ON ac.requirement_id = r.id
LEFT JOIN requirement_test_case_map m
    ON ac.id = m.acceptance_criteria_id
GROUP BY ac.id
ORDER BY r.requirement_key, ac.criterion_key
"""

for row in cursor.execute(query):
    print(dict(row))

# 4. Test scenario distribution
print("\n--- TEST SCENARIO DISTRIBUTION ---")

query = """
SELECT scenario_type, COUNT(*) AS total
FROM rtm_test_cases
GROUP BY scenario_type
ORDER BY scenario_type
"""

for row in cursor.execute(query):
    print(dict(row))

# 5. Unmapped requirements
print("\n--- UNCOVERED REQUIREMENTS ---")

query = """
SELECT r.requirement_key, r.title
FROM requirements r
LEFT JOIN requirement_test_case_map m
    ON r.id = m.requirement_id
WHERE m.id IS NULL
"""

for row in cursor.execute(query):
    print(dict(row))

# 6. Unmapped acceptance criteria
print("\n--- UNCOVERED ACCEPTANCE CRITERIA ---")

query = """
SELECT
    r.requirement_key,
    ac.criterion_key,
    ac.description
FROM acceptance_criteria ac
JOIN requirements r
    ON ac.requirement_id = r.id
LEFT JOIN requirement_test_case_map m
    ON ac.id = m.acceptance_criteria_id
WHERE m.id IS NULL
"""

for row in cursor.execute(query):
    print(dict(row))

conn.close()

print("\n========== ANALYSIS COMPLETED ==========")