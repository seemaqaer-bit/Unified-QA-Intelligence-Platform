import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parent / "qa_platform.db"

conn = sqlite3.connect(db_path)

query = """
SELECT id, error_message
FROM test_results
WHERE error_message LIKE ?
ORDER BY id DESC
LIMIT 1
"""

row = conn.execute(query, ("%locator resolved%",)).fetchone()

if row:
    print("Record ID:", row[0])
    print("Stored error message:")
    print(repr(row[1]))

    print("\nEncoding check:")
    print("Contains Ã:", "Ã" in row[1])
    print("Contains â¦:", "â¦" in row[1])
else:
    print("No matching record found.")

conn.close()
