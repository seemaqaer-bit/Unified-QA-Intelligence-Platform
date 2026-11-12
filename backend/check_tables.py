import sqlite3

conn = sqlite3.connect("qa_platform.db")
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("\n--- FR-002 EXTRACTED ITEM ---")

cursor.execute("""
SELECT id, original_item_id, item_type, title, document_version_id
FROM requirement_extracted_items
WHERE original_item_id = 'FR-002'
""")

items = cursor.fetchall()

for item in items:
    print(dict(item))

    print("\n--- FR-002 IMPORT RECORD ---")

    cursor.execute("""
    SELECT *
    FROM requirement_rtm_import_records
    WHERE extracted_item_id = ?
    """, (item["id"],))

    records = cursor.fetchall()

    if records:
        for record in records:
            print(dict(record))
    else:
        print("NO IMPORT RECORD FOUND")

if not items:
    print("FR-002 NOT FOUND IN EXTRACTED ITEMS")

conn.close()

import sqlite3

conn = sqlite3.connect("qa_platform.db")
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

print("--- REQUIREMENTS TABLE COLUMNS ---")
cursor.execute("PRAGMA table_info(requirements)")

for row in cursor.fetchall():
    print(tuple(row))

print("\n--- REQUIREMENT RECORD ID 7 ---")
cursor.execute("SELECT * FROM requirements WHERE id = 7")

row = cursor.fetchone()
print(dict(row) if row else "RECORD NOT FOUND")

conn.close()