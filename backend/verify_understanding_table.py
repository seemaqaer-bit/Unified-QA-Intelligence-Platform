from database import get_connection

conn = get_connection()

tables = conn.execute(
    "SELECT name FROM sqlite_master WHERE type = ? AND name = ?",
    ("table", "project_understandings")
).fetchall()

print("Tables:", [row[0] for row in tables])

columns = conn.execute(
    "PRAGMA table_info(project_understandings)"
).fetchall()

print("Columns:", [row[1] for row in columns])

foreign_keys = conn.execute(
    "PRAGMA foreign_key_list(project_understandings)"
).fetchall()

print("Foreign Keys:", [tuple(row) for row in foreign_keys])

conn.close()
