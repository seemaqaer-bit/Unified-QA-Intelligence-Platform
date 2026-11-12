
import sqlite3
from pathlib import Path


# Keep the existing database location unchanged.
DB_PATH = Path(__file__).resolve().parent / "qa_platform.db"


def get_connection():
    """
    Create a SQLite connection with dictionary-like rows
    and foreign-key enforcement enabled.
    """
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection
