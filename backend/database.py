
import sqlite3
from pathlib import Path


# Keep the existing database location unchanged.
DB_PATH = Path(__file__).resolve().parent / "qa_platform.db"


class ClosingConnection(sqlite3.Connection):
    """SQLite connection that closes after a with-block."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def get_connection():
    """
    Create an independent SQLite connection with:
    - Dictionary-like rows
    - Foreign-key enforcement
    - Explicit lock timeout
    - Automatic closing when used in a with-block
    """
    connection = sqlite3.connect(
        DB_PATH,
        timeout=10.0,
        factory=ClosingConnection
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")

    return connection
