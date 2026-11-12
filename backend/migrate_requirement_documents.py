import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from database import DB_PATH, get_connection


# Schema version for the initial document-ingestion storage.
SCHEMA_VERSION = "1.0.0"


TABLES = {
    "requirement_document_sources": """
        CREATE TABLE requirement_document_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            relative_path TEXT NOT NULL,
            path_identity_sha256 TEXT NOT NULL,
            file_name TEXT NOT NULL,
            document_format TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,

            FOREIGN KEY (project_id)
                REFERENCES projects(id)
                ON DELETE CASCADE,

            UNIQUE (project_id, path_identity_sha256)
        )
    """,

    "requirement_document_versions": """
        CREATE TABLE requirement_document_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_source_id INTEGER NOT NULL,
            content_sha256 TEXT NOT NULL,
            parser_version TEXT NOT NULL,
            line_count INTEGER NOT NULL DEFAULT 0,
            extraction_status TEXT NOT NULL DEFAULT 'pending',
            extraction_summary_json TEXT NOT NULL DEFAULT '{}',
            warnings_json TEXT NOT NULL DEFAULT '[]',
            extracted_at TEXT NOT NULL,

            FOREIGN KEY (document_source_id)
                REFERENCES requirement_document_sources(id)
                ON DELETE CASCADE,

            UNIQUE (
                document_source_id,
                content_sha256,
                parser_version
            )
        )
    """,

    "requirement_extracted_items": """
        CREATE TABLE requirement_extracted_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_version_id INTEGER NOT NULL,
            item_type TEXT NOT NULL,
            original_item_id TEXT,
            title TEXT,
            description TEXT,
            section TEXT,
            source_line_start INTEGER,
            source_line_end INTEGER,
            source_evidence TEXT,
            fields_json TEXT NOT NULL DEFAULT '{}',
            item_order INTEGER NOT NULL,

            FOREIGN KEY (document_version_id)
                REFERENCES requirement_document_versions(id)
                ON DELETE CASCADE,

            UNIQUE (document_version_id, item_order)
        )
    """,

    "requirement_document_traceability": """
        CREATE TABLE requirement_document_traceability (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_version_id INTEGER NOT NULL,
            source_line_start INTEGER,
            source_line_end INTEGER,
            row_data_json TEXT NOT NULL,
            requirement_reference TEXT,
            acceptance_criteria_reference TEXT,
            test_case_reference TEXT,

            FOREIGN KEY (document_version_id)
                REFERENCES requirement_document_versions(id)
                ON DELETE CASCADE
        )
    """
}


INDEXES = [
    """
    CREATE INDEX IF NOT EXISTS idx_req_doc_sources_project
    ON requirement_document_sources(project_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_req_doc_versions_source
    ON requirement_document_versions(document_source_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_req_extracted_items_version
    ON requirement_extracted_items(document_version_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_req_extracted_items_type
    ON requirement_extracted_items(item_type)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_req_extracted_items_original_id
    ON requirement_extracted_items(original_item_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_req_doc_traceability_version
    ON requirement_document_traceability(document_version_id)
    """
]


EXPECTED_COLUMNS = {
    "requirement_document_sources": {
        "id", "project_id", "relative_path",
        "path_identity_sha256", "file_name",
        "document_format", "status",
        "first_seen_at", "last_seen_at"
    },
    "requirement_document_versions": {
        "id", "document_source_id", "content_sha256",
        "parser_version", "line_count",
        "extraction_status", "extraction_summary_json",
        "warnings_json", "extracted_at"
    },
    "requirement_extracted_items": {
        "id", "document_version_id", "item_type",
        "original_item_id", "title", "description",
        "section", "source_line_start", "source_line_end",
        "source_evidence", "fields_json", "item_order"
    },
    "requirement_document_traceability": {
        "id", "document_version_id",
        "source_line_start", "source_line_end",
        "row_data_json", "requirement_reference",
        "acceptance_criteria_reference", "test_case_reference"
    }
}


def create_database_backup():
    """
    Create a consistent SQLite backup before schema changes.
    Uses SQLite's backup API, which is safe for databases
    using WAL mode.
    """
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"Database does not exist: {DB_PATH}"
        )

    timestamp = datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S"
    )

    backup_path = DB_PATH.with_name(
        f"{DB_PATH.stem}.pre_requirement_docs_{timestamp}"
        f"{DB_PATH.suffix}"
    )

    source = sqlite3.connect(str(DB_PATH))
    destination = sqlite3.connect(str(backup_path))

    try:
        source.backup(destination)

        result = destination.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        if not result or result[0] != "ok":
            raise RuntimeError(
                f"Backup integrity check failed: {result}"
            )

    finally:
        destination.close()
        source.close()

    if not backup_path.exists() or backup_path.stat().st_size == 0:
        raise RuntimeError("Database backup was not created.")

    return backup_path


def validate_existing_tables(conn):
    """
    Detect incompatible tables before migration is committed.
    """
    for table_name, expected in EXPECTED_COLUMNS.items():

        rows = conn.execute(
            f'PRAGMA table_info("{table_name}")'
        ).fetchall()

        actual = {row["name"] for row in rows}

        if actual != expected:
            missing = sorted(expected - actual)
            unexpected = sorted(actual - expected)

            raise RuntimeError(
                f"Incompatible schema for {table_name}. "
                f"Missing columns: {missing}. "
                f"Unexpected columns: {unexpected}."
            )


def validate_foreign_keys(conn):
    violations = conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()

    if violations:
        raise RuntimeError(
            "Foreign-key validation failed: "
            f"{[tuple(row) for row in violations]}"
        )


def migrate():
    """
    Create the four document-ingestion tables and indexes.

    Existing tables and data are not altered.
    Safe to execute repeatedly.
    """
    backup_path = create_database_backup()

    print("DATABASE:", DB_PATH)
    print("BACKUP:", backup_path)

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        # Ensure the referenced project table exists.
        project_table = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'projects'
        """).fetchone()

        if project_table is None:
            raise RuntimeError(
                "Required projects table does not exist."
            )

        # Create only missing tables.
        for table_name, create_sql in TABLES.items():

            existing = conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = ?
            """, (table_name,)).fetchone()

            if existing is None:
                print("CREATING TABLE:", table_name)
                conn.execute(create_sql)
            else:
                print("TABLE ALREADY EXISTS:", table_name)

        # Validate both newly created and pre-existing tables.
        validate_existing_tables(conn)

        # Create indexes without replacing existing indexes.
        for index_sql in INDEXES:
            conn.execute(index_sql)

        validate_foreign_keys(conn)

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()

        if not integrity or integrity[0] != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        conn.commit()

        print("\nMIGRATION COMPLETED SUCCESSFULLY.")
        print("SCHEMA VERSION:", SCHEMA_VERSION)

    except Exception:
        conn.rollback()
        print("\nMIGRATION FAILED. Transaction rolled back.")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
